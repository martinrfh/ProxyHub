from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from collector.parser import build_tme_proxy_link
from collector.updater import SourceState
from database.db import Database
from providers.base import MTProtoRecord, ProviderFetchResult, V2RayRecord


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class UserRecord:
    """Persisted Telegram user metadata and single-message menu pointer."""

    id: int
    telegram_id: int
    username: str | None
    menu_chat_id: int | None
    menu_message_id: int | None
    first_seen: str
    last_seen: str
    is_active: bool
    language: str | None = None


@dataclass(frozen=True)
class SourceStatusRecord:
    """Persisted upstream source health and update timestamps."""

    id: int
    name: str
    repository_url: str
    index_url: str | None
    last_etag: str | None
    upstream_updated_at: str | None
    upstream_updated_unix: int | None
    last_checked: str | None
    last_successful_update: str | None
    status: str
    error_message: str | None
    metadata: dict[str, Any]


@dataclass(frozen=True)
class ProxyConfigRecord:
    """Persisted MTProto proxy configuration."""

    id: int
    server: str
    port: int
    secret: str
    proxy_type: str
    category: str
    rank: int | None
    country: str | None
    rtt_ms: int | None
    uptime: float | None
    checks: int | None
    source: str
    last_updated: str
    is_active: bool

    @property
    def tme_link(self) -> str:
        return build_tme_proxy_link(self.server, self.port, self.secret)


@dataclass(frozen=True)
class V2RayConfigRecord:
    """Persisted V2Ray configuration URI."""

    id: int
    uri_hash: str
    configuration_uri: str
    protocol: str
    category: str
    rank: int | None
    country: str | None
    source: str
    last_updated: str
    is_active: bool


@dataclass(frozen=True)
class UpdateHistoryRecord:
    """Audit record for a single collector update attempt."""

    id: int
    source_id: int
    started_at: str
    completed_at: str | None
    status: str
    downloaded_count: int
    inserted_count: int
    skipped_invalid_count: int
    error_message: str | None


@dataclass(frozen=True)
class CleanupStats:
    """Row deletion counts produced by `SQLiteUpdateStore.cleanup`."""

    deleted_history: int
    deleted_updates: int
    deleted_rate_limits: int
    deleted_inactive_configs: int


def row_to_source_status(row: sqlite3.Row) -> SourceStatusRecord:
    """Convert a SQLite `sources` row into `SourceStatusRecord`."""
    raw_meta = row["metadata_json"]
    metadata: dict[str, Any] = {}
    if isinstance(raw_meta, str) and raw_meta.strip():
        try:
            parsed = json.loads(raw_meta)
            if isinstance(parsed, dict):
                metadata = parsed
        except json.JSONDecodeError:
            metadata = {}

    return SourceStatusRecord(
        id=int(row["id"]),
        name=str(row["name"]),
        repository_url=str(row["repository_url"]),
        index_url=row["index_url"],
        last_etag=row["last_etag"],
        upstream_updated_at=row["upstream_updated_at"],
        upstream_updated_unix=row["upstream_updated_unix"],
        last_checked=row["last_checked"],
        last_successful_update=row["last_successful_update"],
        status=str(row["status"]),
        error_message=row["error_message"],
        metadata=metadata,
    )


def row_to_proxy_config(row: sqlite3.Row) -> ProxyConfigRecord:
    """Convert a SQLite `proxy_configs` row into `ProxyConfigRecord`."""
    return ProxyConfigRecord(
        id=int(row["id"]),
        server=str(row["server"]),
        port=int(row["port"]),
        secret=str(row["secret"]),
        proxy_type=str(row["proxy_type"]),
        category=str(row["category"]),
        rank=row["rank"],
        country=row["country"],
        rtt_ms=row["rtt_ms"],
        uptime=row["uptime"],
        checks=row["checks"],
        source=str(row["source"]),
        last_updated=str(row["last_updated"]),
        is_active=bool(row["is_active"]),
    )


def row_to_v2ray_config(row: sqlite3.Row) -> V2RayConfigRecord:
    """Convert a SQLite `v2ray_configs` row into `V2RayConfigRecord`."""
    return V2RayConfigRecord(
        id=int(row["id"]),
        uri_hash=str(row["uri_hash"]),
        configuration_uri=str(row["configuration_uri"]),
        protocol=str(row["protocol"]),
        category=str(row["category"]),
        rank=row["rank"],
        country=row["country"],
        source=str(row["source"]),
        last_updated=str(row["last_updated"]),
        is_active=bool(row["is_active"]),
    )


class SQLiteUpdateStore:
    """Atomic SQLite persistence backend implementing `collector.updater.UpdateStore`."""

    def __init__(self, db: Database) -> None:
        self.db = db

    _SOURCE_TABLES = {
        "mtproto": "proxy_configs",
        "v2ray": "v2ray_configs",
    }

    def _config_table_for_source(self, source_name: str) -> str:
        table = self._SOURCE_TABLES.get(source_name)
        if table is None:
            raise ValueError(f"Unknown source name: {source_name!r}")
        return table

    def _ensure_source_id(self, conn: sqlite3.Connection, source_name: str) -> int:
        row = conn.execute(
            "SELECT id FROM sources WHERE name = ?", (source_name,)
        ).fetchone()
        if row is not None:
            return int(row["id"])
        conn.execute(
            "INSERT INTO sources (name, repository_url) VALUES (?, ?)",
            (source_name, ""),
        )
        created = conn.execute(
            "SELECT id FROM sources WHERE name = ?", (source_name,)
        ).fetchone()
        if created is None:
            raise RuntimeError(f"Failed to create source row for {source_name!r}")
        return int(created["id"])

    def get_source_state(self, source_name: str) -> SourceState:
        table = self._config_table_for_source(source_name)
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT last_etag, upstream_updated_unix FROM sources WHERE name = ?",
                (source_name,),
            ).fetchone()
            has_active_row = conn.execute(
                f"SELECT 1 FROM {table} WHERE source = ? AND is_active = 1 LIMIT 1",
                (source_name,),
            ).fetchone()
        return SourceState(
            source_name=source_name,
            last_etag=row["last_etag"] if row is not None else None,
            last_updated_unix=row["upstream_updated_unix"] if row is not None else None,
            has_active_data=has_active_row is not None,
        )

    def apply_provider_result(self, result: ProviderFetchResult) -> int:
        source_name = result.metadata.source_name
        self._config_table_for_source(source_name)
        now_iso = _utc_now_iso()
        started_at = getattr(result.metadata, "checked_at", None) or now_iso
        metadata_json = json.dumps(result.extra_metadata, separators=(",", ":"))
        inserted_count = 0

        failed_categories = [
            f"{cat_name}: {cat_res.error}"
            for cat_name, cat_res in result.categories.items()
            if cat_res.error is not None
        ]
        is_partial = bool(failed_categories)
        status_label = "partial" if is_partial else "ok"
        error_summary = ("; ".join(failed_categories)[:500]) if is_partial else None

        with self.db.transaction() as conn:
            source_id = self._ensure_source_id(conn, source_name)

            for cat_name, cat_res in result.categories.items():
                if cat_res.error is not None or not cat_res.records:
                    continue

                if source_name == "mtproto":
                    conn.execute(
                        "DELETE FROM proxy_configs WHERE source = ? AND category = ?",
                        (source_name, cat_name),
                    )
                    rows: list[tuple[Any, ...]] = []
                    for rec in cat_res.records:
                        if not isinstance(rec, MTProtoRecord):
                            raise TypeError(
                                f"Expected MTProtoRecord, got {type(rec).__name__}"
                            )
                        rows.append(
                            (
                                rec.server,
                                rec.port,
                                rec.secret,
                                rec.proxy_type,
                                cat_name,
                                rec.rank,
                                rec.country,
                                rec.rtt_ms,
                                rec.uptime,
                                rec.checks,
                                source_name,
                                now_iso,
                                1,
                            )
                        )
                    conn.executemany(
                        """
                        INSERT INTO proxy_configs (
                            server, port, secret, proxy_type, category, rank,
                            country, rtt_ms, uptime, checks, source, last_updated, is_active
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rows,
                    )
                    inserted_count += len(rows)
                else:
                    conn.execute(
                        "DELETE FROM v2ray_configs WHERE source = ? AND category = ?",
                        (source_name, cat_name),
                    )
                    v_rows: list[tuple[Any, ...]] = []
                    for rec in cat_res.records:
                        if not isinstance(rec, V2RayRecord):
                            raise TypeError(
                                f"Expected V2RayRecord, got {type(rec).__name__}"
                            )
                        v_rows.append(
                            (
                                rec.uri_hash,
                                rec.configuration_uri,
                                rec.protocol,
                                cat_name,
                                rec.rank,
                                rec.country,
                                source_name,
                                now_iso,
                                1,
                            )
                        )
                    conn.executemany(
                        """
                        INSERT INTO v2ray_configs (
                            uri_hash, configuration_uri, protocol, category,
                            rank, country, source, last_updated, is_active
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        v_rows,
                    )
                    inserted_count += len(v_rows)

            if is_partial:
                # Preserve last_etag & upstream_updated_unix so the next Cron run retries failed categories.
                conn.execute(
                    """
                    UPDATE sources
                    SET last_checked = ?,
                        last_successful_update = ?,
                        status = 'partial',
                        error_message = ?,
                        metadata_json = ?
                    WHERE id = ?
                    """,
                    (
                        now_iso,
                        now_iso,
                        error_summary,
                        metadata_json,
                        source_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE sources
                    SET last_etag = ?,
                        upstream_updated_at = ?,
                        upstream_updated_unix = ?,
                        last_checked = ?,
                        last_successful_update = ?,
                        status = 'ok',
                        error_message = NULL,
                        metadata_json = ?
                    WHERE id = ?
                    """,
                    (
                        result.metadata.etag,
                        result.metadata.updated_at,
                        result.metadata.updated_unix,
                        now_iso,
                        now_iso,
                        metadata_json,
                        source_id,
                    ),
                )

            conn.execute(
                """
                INSERT INTO update_history (
                    source_id, started_at, completed_at, status,
                    downloaded_count, inserted_count, skipped_invalid_count, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    started_at,
                    now_iso,
                    status_label,
                    result.total_downloaded,
                    inserted_count,
                    result.total_skipped,
                    error_summary,
                ),
            )

        self.db.bump_catalog_version()
        return inserted_count

    def record_unchanged(self, source_name: str, checked_at: str) -> None:
        with self.db.transaction() as conn:
            source_id = self._ensure_source_id(conn, source_name)
            conn.execute(
                """
                UPDATE sources
                SET last_checked = ?,
                    status = 'unchanged',
                    error_message = NULL
                WHERE id = ?
                """,
                (checked_at, source_id),
            )
            conn.execute(
                """
                INSERT INTO update_history (
                    source_id, started_at, completed_at, status,
                    downloaded_count, inserted_count, skipped_invalid_count, error_message
                ) VALUES (?, ?, ?, 'unchanged', 0, 0, 0, NULL)
                """,
                (source_id, checked_at, checked_at),
            )
        self.db.bump_catalog_version()

    def record_error(
        self, source_name: str, checked_at: str, error_message: str
    ) -> None:
        truncated = (error_message or "unknown error")[:500]
        with self.db.transaction() as conn:
            source_id = self._ensure_source_id(conn, source_name)
            conn.execute(
                """
                UPDATE sources
                SET last_checked = ?,
                    status = 'error',
                    error_message = ?
                WHERE id = ?
                """,
                (checked_at, truncated, source_id),
            )
            conn.execute(
                """
                INSERT INTO update_history (
                    source_id, started_at, completed_at, status,
                    downloaded_count, inserted_count, skipped_invalid_count, error_message
                ) VALUES (?, ?, ?, 'error', 0, 0, 0, ?)
                """,
                (source_id, checked_at, checked_at, truncated),
            )
        self.db.bump_catalog_version()

    def cleanup(
        self,
        history_retention_days: int = 14,
        updates_retention_hours: int = 48,
        rate_limit_retention_seconds: int = 3600,
    ) -> CleanupStats:
        """Prune expired operational rows and optimize SQLite query planner stats."""
        now_utc = datetime.now(timezone.utc)
        cutoff_history = (
            now_utc - timedelta(days=max(history_retention_days, 1))
        ).strftime("%Y-%m-%d %H:%M:%S")
        cutoff_updates = (
            now_utc - timedelta(hours=max(updates_retention_hours, 1))
        ).strftime("%Y-%m-%d %H:%M:%S")
        cutoff_rate_ts = int(time.time()) - max(rate_limit_retention_seconds, 0)
        with self.db.transaction() as conn:
            cur_hist = conn.execute(
                "DELETE FROM update_history WHERE rtrim(replace(started_at, 'T', ' '), 'Z') < ?",
                (cutoff_history,),
            )
            cur_upd = conn.execute(
                "DELETE FROM processed_updates WHERE rtrim(replace(processed_at, 'T', ' '), 'Z') < ?",
                (cutoff_updates,),
            )
            cur_rl = conn.execute(
                "DELETE FROM rate_limits WHERE window_start < ?",
                (cutoff_rate_ts,),
            )
            cur_p = conn.execute("DELETE FROM proxy_configs WHERE is_active = 0")
            cur_v = conn.execute("DELETE FROM v2ray_configs WHERE is_active = 0")

            stats = CleanupStats(
                deleted_history=cur_hist.rowcount,
                deleted_updates=cur_upd.rowcount,
                deleted_rate_limits=cur_rl.rowcount,
                deleted_inactive_configs=cur_p.rowcount + cur_v.rowcount,
            )

        with self.db.connection() as conn:
            conn.execute("PRAGMA optimize")

        self.db.bump_catalog_version()
        return stats
