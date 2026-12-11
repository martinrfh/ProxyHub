from __future__ import annotations

import logging
from pathlib import Path

from collector.fetcher import FetchError, HttpFetcher
from collector.locking import JobLock
from collector.updater import InMemoryUpdateStore, run_provider_update
from config import RedactingFormatter
from providers.base import (
    BaseProvider,
    CategoryFetchResult,
    MTProtoRecord,
    ProviderFetchResult,
    SourceMetadata,
)


class _StubProvider(BaseProvider):
    def __init__(self) -> None:
        self.mode = "ok"
        self.unix = 100

    @property
    def source_name(self) -> str:
        return "mtproto"

    @property
    def repository_url(self) -> str:
        return "https://example.test/repo"

    @property
    def index_url(self) -> str:
        return "https://example.test/index.json"

    def check_metadata(self, fetcher, last_etag=None, last_updated_unix=None):
        if self.mode == "network_fail":
            raise FetchError("GitHub unavailable", url=self.index_url, status_code=503)
        if last_updated_unix is not None and self.unix <= last_updated_unix:
            return None
        return SourceMetadata(
            source_name=self.source_name,
            etag=f'"e{self.unix}"',
            updated_at="2026-12-02T16:00:00Z",
            updated_unix=self.unix,
        )

    def fetch_all(self, fetcher, metadata):
        if self.mode == "empty":
            return ProviderFetchResult(
                metadata=metadata,
                categories={
                    "resilient": CategoryFetchResult(
                        category="resilient",
                        records=[],
                        downloaded_count=0,
                        skipped_invalid_count=0,
                    )
                },
            )
        rec_a = MTProtoRecord(
            server="1.1.1.1",
            port=443,
            secret="a" * 32,
            proxy_type="classic",
            category="resilient",
        )
        if self.mode == "partial_fail":
            return ProviderFetchResult(
                metadata=metadata,
                categories={
                    "resilient": CategoryFetchResult(
                        category="resilient",
                        records=[rec_a],
                        downloaded_count=1,
                        skipped_invalid_count=0,
                    ),
                    "fast": CategoryFetchResult(
                        category="fast",
                        records=[],
                        downloaded_count=0,
                        skipped_invalid_count=0,
                        error="HTTP 502",
                    ),
                },
            )
        rec_fast = MTProtoRecord(
            server="2.2.2.2",
            port=443,
            secret="b" * 32,
            proxy_type="classic",
            category="fast",
        )
        return ProviderFetchResult(
            metadata=metadata,
            categories={
                "resilient": CategoryFetchResult(
                    category="resilient",
                    records=[rec_a],
                    downloaded_count=1,
                    skipped_invalid_count=0,
                ),
                "fast": CategoryFetchResult(
                    category="fast",
                    records=[rec_fast],
                    downloaded_count=1,
                    skipped_invalid_count=0,
                ),
            },
        )


def test_safe_update_preserves_prior_data_on_errors(tmp_path: Path) -> None:
    store = InMemoryUpdateStore()
    provider = _StubProvider()
    lock_dir = tmp_path / "locks"

    with HttpFetcher() as fetcher:
        # 1. Initial successful update
        out1 = run_provider_update(provider, fetcher, store, lock_dir)
        assert out1.status == "ok"
        assert len(store.data["mtproto"]["resilient"]) == 1
        assert len(store.data["mtproto"]["fast"]) == 1

        # 2. Unchanged skip
        out2 = run_provider_update(provider, fetcher, store, lock_dir)
        assert out2.status == "unchanged"

        # 3. Network failure preserves existing data
        provider.mode = "network_fail"
        out3 = run_provider_update(provider, fetcher, store, lock_dir)
        assert out3.status == "error"
        assert len(store.data["mtproto"]["resilient"]) == 1

        # 4. Empty dataset rejected without wiping existing data
        provider.mode = "empty"
        provider.unix = 200
        out4 = run_provider_update(provider, fetcher, store, lock_dir)
        assert out4.status == "error"
        assert len(store.data["mtproto"]["resilient"]) == 1
        assert store.get_source_state("mtproto").last_updated_unix == 100

        # 5. Partial category failure preserves failed category's prior rows
        provider.mode = "partial_fail"
        provider.unix = 300
        out5 = run_provider_update(provider, fetcher, store, lock_dir)
        assert out5.status == "ok"
        assert len(store.data["mtproto"]["resilient"]) == 1
        assert len(store.data["mtproto"]["fast"]) == 1


def test_job_lock_blocks_concurrent_acquisition(tmp_path: Path) -> None:
    lock_dir = tmp_path / "locks"
    with JobLock(lock_dir, "update_mtproto") as first:
        assert first.acquired is True
        with JobLock(lock_dir, "update_mtproto") as second:
            assert second.acquired is False

    # Released after exiting `with`
    with JobLock(lock_dir, "update_mtproto") as third:
        assert third.acquired is True


def test_redacting_formatter_masks_all_sensitive_data() -> None:
    formatter = RedactingFormatter(
        fmt="%(levelname)s %(message)s",
        secrets=("super_webhook_secret_1234",),
    )
    record = logging.LogRecord(
        name="proxy_hub",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "bot=123456789:AAHxyzSecretTokenValue987654321 "
            "link=https://t.me/proxy?server=1.2.3.4&port=443&secret=ee1122334455 "
            "cfg=vless://uuid@1.2.3.4:443?security=tls#US "
            "wh=super_webhook_secret_1234"
        ),
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)
    assert "AAHxyzSecretTokenValue" not in rendered
    assert "ee1122334455" not in rendered
    assert "vless://" not in rendered
    assert "super_webhook_secret_1234" not in rendered
    assert "[REDACTED_TOKEN]" in rendered
    assert "secret=[REDACTED]" in rendered
    assert "[REDACTED_URI]" in rendered
