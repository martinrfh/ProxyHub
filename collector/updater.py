from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from collector.fetcher import FetchError, HttpFetcher
from collector.locking import JobLock
from providers.base import BaseProvider, ProviderError, ProviderFetchResult

logger = logging.getLogger("proxy_hub.updater")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class SourceState:
    """Persisted freshness state for a single upstream provider."""

    source_name: str
    last_etag: str | None = None
    last_updated_unix: int | None = None
    has_active_data: bool = False


@dataclass(frozen=True)
class UpdateOutcome:
    """Result summary emitted by `run_provider_update`."""

    source_name: str
    status: str  # 'ok' | 'unchanged' | 'locked' | 'error'
    downloaded_count: int = 0
    inserted_count: int = 0
    skipped_invalid_count: int = 0
    category_counts: dict[str, int] = field(default_factory=dict)
    error_message: str | None = None


class UpdateStore(Protocol):
    """Persistence contract separating collector orchestration from storage backend."""

    def get_source_state(self, source_name: str) -> SourceState:
        ...

    def apply_provider_result(self, result: ProviderFetchResult) -> int:
        ...

    def record_unchanged(self, source_name: str, checked_at: str) -> None:
        ...

    def record_error(
        self, source_name: str, checked_at: str, error_message: str
    ) -> None:
        ...


class InMemoryUpdateStore:
    """In-memory UpdateStore for unit testing and `--dry-run` Cron checks."""

    def __init__(self) -> None:
        self.states: dict[str, SourceState] = {}
        self.data: dict[str, dict[str, list[Any]]] = {}
        self.extra_metadata: dict[str, dict[str, Any]] = {}
        self.last_checked: dict[str, str] = {}
        self.last_errors: dict[str, str | None] = {}

    def get_source_state(self, source_name: str) -> SourceState:
        return self.states.get(source_name, SourceState(source_name=source_name))

    def apply_provider_result(self, result: ProviderFetchResult) -> int:
        name = result.metadata.source_name
        existing_cats = self.data.setdefault(name, {})
        total_inserted = 0

        for cat_name, cat_res in result.categories.items():
            if cat_res.error is None and cat_res.records:
                existing_cats[cat_name] = list(cat_res.records)
                total_inserted += len(cat_res.records)

        has_active = any(bool(rows) for rows in existing_cats.values())
        self.states[name] = SourceState(
            source_name=name,
            last_etag=result.metadata.etag,
            last_updated_unix=result.metadata.updated_unix,
            has_active_data=has_active,
        )
        self.extra_metadata[name] = dict(result.extra_metadata)
        self.last_checked[name] = _utc_now_iso()
        self.last_errors[name] = None
        return total_inserted

    def record_unchanged(self, source_name: str, checked_at: str) -> None:
        self.last_checked[source_name] = checked_at
        self.last_errors[source_name] = None

    def record_error(
        self, source_name: str, checked_at: str, error_message: str
    ) -> None:
        self.last_checked[source_name] = checked_at
        self.last_errors[source_name] = error_message


def run_provider_update(
    provider: BaseProvider,
    fetcher: HttpFetcher,
    store: UpdateStore,
    lock_dir: Path,
    force: bool = False,
) -> UpdateOutcome:
    """Safely fetch and apply updates for a single provider with file locking."""
    source = provider.source_name
    lock = JobLock(lock_dir=lock_dir, name=f"update_{source}")

    with lock:
        if not lock.acquired:
            logger.info("Skipping %s update: another run holds the lock", source)
            return UpdateOutcome(source_name=source, status="locked")

        checked_at = _utc_now_iso()
        state = store.get_source_state(source)
        etag = None if (force or not state.has_active_data) else state.last_etag
        last_unix = (
            None if (force or not state.has_active_data) else state.last_updated_unix
        )

        try:
            metadata = provider.check_metadata(
                fetcher, last_etag=etag, last_updated_unix=last_unix
            )
            if metadata is None:
                if state.has_active_data and not force:
                    store.record_unchanged(source, checked_at)
                    logger.info("%s upstream unchanged; skipping download", source)
                    return UpdateOutcome(source_name=source, status="unchanged")
                # Safety fallback if metadata returned None without active local data
                metadata = provider.check_metadata(
                    fetcher, last_etag=None, last_updated_unix=None
                )
                if metadata is None:
                    msg = "upstream metadata unavailable (304 without cached data)"
                    store.record_error(source, checked_at, msg)
                    logger.error("%s update failed: %s", source, msg)
                    return UpdateOutcome(
                        source_name=source, status="error", error_message=msg
                    )

            result = provider.fetch_all(fetcher, metadata)
            if result.total_valid == 0:
                cat_errors = [
                    f"{name}: {cat.error}"
                    for name, cat in result.categories.items()
                    if cat.error
                ]
                msg = (
                    "; ".join(cat_errors)
                    if cat_errors
                    else "all fetched categories yielded 0 valid records"
                )
                store.record_error(source, checked_at, msg)
                logger.error(
                    "%s update rejected (0 valid records; previous data preserved): %s",
                    source,
                    msg,
                )
                return UpdateOutcome(
                    source_name=source,
                    status="error",
                    downloaded_count=result.total_downloaded,
                    skipped_invalid_count=result.total_skipped,
                    error_message=msg,
                )

            inserted = store.apply_provider_result(result)
            cat_counts = {
                name: len(cat.records) for name, cat in result.categories.items()
            }
            for name, cat in result.categories.items():
                if cat.error:
                    logger.warning(
                        "%s category '%s' failed (%s); preserved previous data for that category",
                        source,
                        name,
                        cat.error,
                    )

            logger.info(
                "%s update complete: downloaded=%d inserted=%d skipped=%d categories=%s",
                source,
                result.total_downloaded,
                inserted,
                result.total_skipped,
                cat_counts,
            )
            return UpdateOutcome(
                source_name=source,
                status="ok",
                downloaded_count=result.total_downloaded,
                inserted_count=inserted,
                skipped_invalid_count=result.total_skipped,
                category_counts=cat_counts,
            )
        except (FetchError, ProviderError, Exception) as exc:
            msg = str(exc)
            store.record_error(source, checked_at, msg)
            logger.error(
                "%s update failed (previous data preserved): %s", source, msg
            )
            return UpdateOutcome(
                source_name=source, status="error", error_message=msg
            )
