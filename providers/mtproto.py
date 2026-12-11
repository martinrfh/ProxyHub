from __future__ import annotations

from typing import Any

from collector.fetcher import FetchError, HttpFetcher
from collector.parser import parse_mtproto_json, parse_mtproto_link_lines
from providers.base import (
    BaseProvider,
    CategoryFetchResult,
    MTProtoRecord,
    ProviderError,
    ProviderFetchResult,
    SourceMetadata,
)

_PRIMARY_BASE = "https://raw.githubusercontent.com/0xRadikal/Free-Telegram-Proxy/main"
_DEFAULT_MIRROR_BASE = (
    "https://cdn.jsdelivr.net/gh/0xRadikal/Free-Telegram-Proxy@main"
)
_JSON_TIERS: tuple[str, ...] = ("resilient", "stable", "fast", "faketls")


class MTProtoProvider(BaseProvider):
    """Data provider consuming pre-verified MTProto proxies from 0xRadikal/Free-Telegram-Proxy."""

    @property
    def source_name(self) -> str:
        return "mtproto"

    @property
    def repository_url(self) -> str:
        return "https://github.com/0xRadikal/Free-Telegram-Proxy"

    @property
    def index_url(self) -> str:
        return f"{_PRIMARY_BASE}/index.json"

    @property
    def mirror_index_url(self) -> str:
        return f"{_DEFAULT_MIRROR_BASE}/index.json"

    def check_metadata(
        self,
        fetcher: HttpFetcher,
        last_etag: str | None = None,
        last_updated_unix: int | None = None,
    ) -> SourceMetadata | None:
        data, response = fetcher.get_json(
            self.index_url, etag=last_etag, mirror_url=self.mirror_index_url
        )
        if response.not_modified or data is None:
            return None
        if not isinstance(data, dict):
            raise ProviderError("MTProto index.json must be a JSON object")

        raw_unix = data.get("updated_unix")
        updated_unix: int | None = None
        if isinstance(raw_unix, (int, float)) and not isinstance(raw_unix, bool):
            updated_unix = int(raw_unix)

        updated_at = data.get("updated")
        updated_at_str = str(updated_at) if isinstance(updated_at, str) else None

        if (
            last_updated_unix is not None
            and updated_unix is not None
            and updated_unix <= last_updated_unix
        ):
            return None

        return SourceMetadata(
            source_name=self.source_name,
            etag=response.etag,
            updated_at=updated_at_str,
            updated_unix=updated_unix,
            raw_index=data,
        )

    def _resolve_tier_urls(
        self, raw_index: dict[str, Any], tier: str, mirror_base: str
    ) -> tuple[str, str]:
        tiers = raw_index.get("tiers")
        primary: str | None = None
        if isinstance(tiers, dict):
            tier_info = tiers.get(tier)
            if isinstance(tier_info, dict):
                files = tier_info.get("files")
                if isinstance(files, dict) and isinstance(files.get("proxies.json"), str):
                    primary = files["proxies.json"].strip()
        if not primary:
            primary = f"{_PRIMARY_BASE}/{tier}/proxies.json"
        mirror = f"{mirror_base}/{tier}/proxies.json"
        return primary, mirror

    def _resolve_top100_urls(
        self, raw_index: dict[str, Any], mirror_base: str
    ) -> tuple[str, str]:
        top100_url = raw_index.get("top100")
        primary = (
            top100_url.strip()
            if isinstance(top100_url, str) and top100_url.strip()
            else f"{_PRIMARY_BASE}/top100.txt"
        )
        mirror = f"{mirror_base}/top100.txt"
        return primary, mirror

    def fetch_all(
        self, fetcher: HttpFetcher, metadata: SourceMetadata
    ) -> ProviderFetchResult:
        raw_index = metadata.raw_index
        raw_mirror = raw_index.get("mirror_prefix")
        mirror_base = (
            raw_mirror.strip().rstrip("/")
            if isinstance(raw_mirror, str) and raw_mirror.strip()
            else _DEFAULT_MIRROR_BASE
        )

        categories: dict[str, CategoryFetchResult] = {}
        enrichment_map: dict[tuple[str, int, str], MTProtoRecord] = {}

        for tier in _JSON_TIERS:
            primary_url, mirror_url = self._resolve_tier_urls(
                raw_index, tier, mirror_base
            )
            try:
                payload, _ = fetcher.get_json(primary_url, mirror_url=mirror_url)
                raw_count = (
                    len(payload)
                    if isinstance(payload, list)
                    else len(payload.get("proxies", []))
                    if isinstance(payload, dict) and isinstance(payload.get("proxies"), list)
                    else 0
                )
                records, skipped = parse_mtproto_json(payload, category=tier)
                categories[tier] = CategoryFetchResult(
                    category=tier,
                    records=records,
                    downloaded_count=raw_count,
                    skipped_invalid_count=skipped,
                )
                if tier == "resilient":
                    for rec in records:
                        enrichment_map[(rec.server.lower(), rec.port, rec.secret)] = rec
            except (FetchError, ProviderError, ValueError, TypeError) as exc:
                categories[tier] = CategoryFetchResult(
                    category=tier,
                    records=[],
                    downloaded_count=0,
                    skipped_invalid_count=0,
                    error=str(exc),
                )

        top_primary, top_mirror = self._resolve_top100_urls(raw_index, mirror_base)
        try:
            top_resp = fetcher.get_text(top_primary, mirror_url=top_mirror)
            non_empty_lines = sum(
                1
                for ln in top_resp.text.splitlines()
                if ln.strip() and not ln.lstrip().startswith(("#", "//"))
            )
            top_records, top_skipped = parse_mtproto_link_lines(
                top_resp.text,
                category="top100",
                enrichment_map=enrichment_map or None,
            )
            categories["top100"] = CategoryFetchResult(
                category="top100",
                records=top_records,
                downloaded_count=non_empty_lines,
                skipped_invalid_count=top_skipped,
            )
        except (FetchError, ProviderError, ValueError, TypeError) as exc:
            categories["top100"] = CategoryFetchResult(
                category="top100",
                records=[],
                downloaded_count=0,
                skipped_invalid_count=0,
                error=str(exc),
            )

        extra_metadata: dict[str, Any] = {}
        if isinstance(raw_index.get("funnel"), dict):
            extra_metadata["funnel"] = raw_index["funnel"]

        return ProviderFetchResult(
            metadata=metadata,
            categories=categories,
            extra_metadata=extra_metadata,
        )
