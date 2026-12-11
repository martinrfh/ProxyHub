from __future__ import annotations

import logging
from pathlib import Path

import httpx

from collector.fetcher import HttpFetcher
from collector.locking import JobLock
from collector.parser import parse_v2ray_lines
from collector.updater import run_provider_update
from config import RedactingFormatter
from database.db import Database
from database.models import SQLiteUpdateStore
from providers.mtproto import MTProtoProvider
from providers.v2ray import V2RayProvider
from services.config_service import ConfigService


class _MockFetcher(HttpFetcher):
    def __init__(self, handler, **kwargs) -> None:
        super().__init__(**kwargs)
        self._handler = handler

    def __enter__(self) -> _MockFetcher:
        self._client = httpx.Client(
            transport=httpx.MockTransport(self._handler),
            timeout=self.timeout,
            follow_redirects=True,
        )
        return self


def test_sqlite_survives_github_outage_invalid_json_and_empty_files(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr("collector.fetcher.time.sleep", lambda _: None)
    db = Database(tmp_path / "hardening.db")
    db.initialize()
    store = SQLiteUpdateStore(db)
    lock_dir = tmp_path / "locks"

    base = "https://raw.githubusercontent.com/0xRadikal/Free-Telegram-Proxy/main"
    secret = "ee" + "a" * 32 + "63646e2e6578616d706c652e636f6d"
    mode = {"state": "ok"}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if mode["state"] == "outage":
            return httpx.Response(503)
        if mode["state"] == "bad_json":
            return httpx.Response(200, text="<<<not-json>>>")
        if mode["state"] == "empty":
            if url.endswith("/index.json"):
                return httpx.Response(
                    200,
                    json={"updated_unix": 200, "tiers": {}, "top100": f"{base}/top100.txt"},
                )
            return httpx.Response(200, text="")

        if url.endswith("/index.json"):
            return httpx.Response(
                200,
                json={
                    "updated": "2026-12-02T16:00:00Z",
                    "updated_unix": 100,
                    "tiers": {
                        "resilient": {"files": {"proxies.json": f"{base}/resilient/proxies.json"}},
                        "stable": {"files": {"proxies.json": f"{base}/stable/proxies.json"}},
                        "fast": {"files": {"proxies.json": f"{base}/fast/proxies.json"}},
                        "faketls": {"files": {"proxies.json": f"{base}/faketls/proxies.json"}},
                    },
                    "top100": f"{base}/top100.txt",
                },
                headers={"ETag": '"ok-1"'},
            )
        if url.endswith("/proxies.json"):
            return httpx.Response(
                200,
                json=[{"server": "1.2.3.4", "port": 443, "secret": secret, "type": "faketls"}],
            )
        return httpx.Response(
            200, text=f"tg://proxy?server=1.2.3.4&port=443&secret={secret}\n"
        )

    provider = MTProtoProvider()
    with _MockFetcher(handler, max_retries=0) as fetcher:
        assert run_provider_update(provider, fetcher, store, lock_dir).status == "ok"
        assert store.get_source_state("mtproto").has_active_data is True

        for bad_mode in ("outage", "bad_json", "empty"):
            mode["state"] = bad_mode
            out = run_provider_update(provider, fetcher, store, lock_dir, force=True)
            assert out.status == "error"
            with db.connection() as conn:
                cnt = conn.execute(
                    "SELECT COUNT(*) AS c FROM proxy_configs WHERE is_active = 1"
                ).fetchone()["c"]
            assert cnt == 5  # All 5 tiers preserved intact


def test_large_v2ray_dataset_round_trip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("collector.fetcher.time.sleep", lambda _: None)
    db = Database(tmp_path / "large.db")
    db.initialize()
    store = SQLiteUpdateStore(db)
    lock_dir = tmp_path / "locks"

    # Generate 2,000 unique V2Ray URIs + 500 duplicates + 50 SOCKS5 entries
    lines = ["#profile-title: Large Test"]
    for i in range(2000):
        octet3 = (i // 250) + 1
        octet4 = (i % 250) + 1
        lines.append(f"vless://uuid-{i}@10.20.{octet3}.{octet4}:443?security=tls#US")
    lines.extend(lines[1:501])
    lines.extend(f"socks5://10.30.1.{i}:1080#DE" for i in range(1, 51))
    big_text = "\n".join(lines)

    records, skipped = parse_v2ray_lines(big_text, category="verified")
    assert len(records) == 2000
    assert skipped == 50

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/index.json"):
            return httpx.Response(
                200,
                json={"updated_at": "2026-12-02T16:00:00Z", "updated_at_unix": 500},
                headers={"ETag": '"big"'},
            )
        return httpx.Response(200, text=big_text)

    with _MockFetcher(handler, max_retries=0) as fetcher:
        out = run_provider_update(V2RayProvider(), fetcher, store, lock_dir)
        assert out.status == "ok"
        assert out.category_counts["verified"] == 2000

    svc = ConfigService(db)
    assert svc.get_available_protocols("verified") == [("vless", 2000)]
    assert len(svc.get_configs_by_category("top100", limit=100)) == 100


def test_concurrent_cron_lock_and_traceback_redaction(tmp_path: Path) -> None:
    db = Database(tmp_path / "lock.db")
    db.initialize()
    store = SQLiteUpdateStore(db)
    lock_dir = tmp_path / "locks"

    with JobLock(lock_dir, "update_mtproto"):
        with HttpFetcher() as fetcher:
            out = run_provider_update(MTProtoProvider(), fetcher, store, lock_dir)
            assert out.status == "locked"

    formatter = RedactingFormatter(secrets=("wh_secret_9999",))
    try:
        raise ValueError(
            "failed token=9876543:AAHabcdefSecretToken123456 uri=trojan://pw@1.2.3.4:443"
        )
    except ValueError:
        import sys

        rec = logging.LogRecord(
            name="proxy_hub",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="secret=wh_secret_9999",
            args=(),
            exc_info=sys.exc_info(),
        )
        rendered = formatter.format(rec)
    assert "AAHabcdefSecretToken123456" not in rendered
    assert "trojan://" not in rendered
    assert "wh_secret_9999" not in rendered
