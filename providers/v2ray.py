from __future__ import annotations

from typing import Any

from collector.fetcher import FetchError, HttpFetcher
from collector.parser import parse_v2ray_lines
from providers.base import (
    BaseProvider,
    CategoryFetchResult,
    ProviderError,
    ProviderFetchResult,
    SourceMetadata,
)

_PRIMARY_BASE = "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main"
_DEFAULT_MIRROR_BASE = (
    "https://cdn.jsdelivr.net/gh/0xRadikal/Free-v2ray-Configs@main"
)
_CASCADE_CATEGORIES: tuple[str, ...] = ("verified", "fast", "secure")


class V2RayProvider(BaseProvider):
    """Data provider consuming pre-verified V2Ray configs from 0xRadikal/Free-v2ray-Configs."""

    @property
    def source_name(self) -> str:
        return "v2ray"

    @property
    def repository_url(self) -> str:
        return "https://github.com/0xRadikal/Free-v2ray-Configs"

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
            raise ProviderError("V2Ray index.json must be a JSON object")

        raw_unix = data.get("updated_at_unix")
        updated_unix: int | None = None
        if isinstance(raw_unix, (int, float)) and not isinstance(raw_unix, bool):
            updated_unix = int(raw_unix)

        updated_at = data.get("updated_at")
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

    def _resolve_cascade_urls(
        self, raw_index: dict[str, Any], category: str, mirror_base: str
    ) -> tuple[str, str]:
        cascade = raw_index.get("cascade_categories")
        primary: str | None = None
        mirror: str | None = None
        if isinstance(cascade, dict):
            cat_info = cascade.get(category)
            if isinstance(cat_info, dict):
                files = cat_info.get("files")
                if isinstance(files, dict):
                    if isinstance(files.get("configs_txt"), str):
                        primary = files["configs_txt"].strip()
                    if isinstance(files.get("configs_txt_mirror"), str):
                        mirror = files["configs_txt_mirror"].strip()
        return (
            primary or f"{_PRIMARY_BASE}/{category}/configs.txt",
            mirror or f"{mirror_base}/{category}/configs.txt",
        )

    def _resolve_top100_urls(
        self, raw_index: dict[str, Any], mirror_base: str
    ) -> tuple[str, str]:
        top_info = raw_index.get("top100")
        primary: str | None = None
        mirror: str | None = None
        if isinstance(top_info, dict):
            if isinstance(top_info.get("url"), str):
                primary = top_info["url"].strip()
            if isinstance(top_info.get("url_mirror"), str):
                mirror = top_info["url_mirror"].strip()
        elif isinstance(top_info, str):
            primary = top_info.strip()
        return (
            primary or f"{_PRIMARY_BASE}/top100.txt",
            mirror or f"{mirror_base}/top100.txt",
        )

    def _extract_subscriptions(
        self, raw_index: dict[str, Any], mirror_base: str
    ) -> dict[str, dict[str, str]]:
        subscriptions: dict[str, dict[str, str]] = {}
        cascade = raw_index.get("cascade_categories")
        for category in _CASCADE_CATEGORIES:
            files: dict[str, Any] = {}
            if isinstance(cascade, dict) and isinstance(cascade.get(category), dict):
                maybe_files = cascade[category].get("files")
                if isinstance(maybe_files, dict):
                    files = maybe_files
            subscriptions[category] = {
                "configs_txt": str(
                    files.get("configs_txt") or f"{_PRIMARY_BASE}/{category}/configs.txt"
                ),
                "configs_base64": str(
                    files.get("configs_base64")
                    or f"{_PRIMARY_BASE}/{category}/configs_base64.txt"
                ),
                "configs_txt_mirror": str(
                    files.get("configs_txt_mirror")
                    or f"{mirror_base}/{category}/configs.txt"
                ),
                "configs_base64_mirror": str(
                    files.get("configs_base64_mirror")
                    or f"{mirror_base}/{category}/configs_base64.txt"
                ),
            }

        top_primary, top_mirror = self._resolve_top100_urls(raw_index, mirror_base)
        subscriptions["top100"] = {
            "configs_txt": top_primary,
            "configs_txt_mirror": top_mirror,
        }
        return subscriptions

    def fetch_all(
        self, fetcher: HttpFetcher, metadata: SourceMetadata
    ) -> ProviderFetchResult:
        raw_index = metadata.raw_index
        raw_mirror = raw_index.get("mirror_base") or raw_index.get("cdn_base")
        mirror_base = (
            raw_mirror.strip().rstrip("/")
            if isinstance(raw_mirror, str) and raw_mirror.strip()
            else _DEFAULT_MIRROR_BASE
        )

        targets: list[tuple[str, str, str, bool]] = []
        for category in _CASCADE_CATEGORIES:
            primary_url, mirror_url = self._resolve_cascade_urls(
                raw_index, category, mirror_base
            )
            targets.append((category, primary_url, mirror_url, False))

        top_primary, top_mirror = self._resolve_top100_urls(raw_index, mirror_base)
        targets.append(("top100", top_primary, top_mirror, True))

        categories: dict[str, CategoryFetchResult] = {}
        for category, primary_url, mirror_url, ranked in targets:
            try:
                response = fetcher.get_text(primary_url, mirror_url=mirror_url)
                non_empty = sum(
                    1
                    for ln in response.text.splitlines()
                    if ln.strip() and not ln.lstrip().startswith(("#", "//"))
                )
                records, skipped = parse_v2ray_lines(
                    response.text, category=category, ranked=ranked
                )
                categories[category] = CategoryFetchResult(
                    category=category,
                    records=records,
                    downloaded_count=non_empty,
                    skipped_invalid_count=skipped,
                )
            except (FetchError, ProviderError, ValueError, TypeError) as exc:
                categories[category] = CategoryFetchResult(
                    category=category,
                    records=[],
                    downloaded_count=0,
                    skipped_invalid_count=0,
                    error=str(exc),
                )

        extra_metadata: dict[str, Any] = {
            "subscriptions": self._extract_subscriptions(raw_index, mirror_base)
        }
        if isinstance(raw_index.get("freshness"), dict):
            extra_metadata["freshness"] = raw_index["freshness"]

        return ProviderFetchResult(
            metadata=metadata,
            categories=categories,
            extra_metadata=extra_metadata,
        )
