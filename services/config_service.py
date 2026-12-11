from __future__ import annotations

import random
import time
from typing import Any

from database.db import Database
from database.models import (
    SourceStatusRecord,
    V2RayConfigRecord,
    row_to_source_status,
    row_to_v2ray_config,
)

_RAW_V2RAY_BASE = "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main"
_DEFAULT_SUBSCRIPTIONS: dict[str, dict[str, str]] = {
    "verified": {
        "configs_txt": f"{_RAW_V2RAY_BASE}/verified/configs.txt",
        "configs_base64": f"{_RAW_V2RAY_BASE}/verified/configs_base64.txt",
    },
    "fast": {
        "configs_txt": f"{_RAW_V2RAY_BASE}/fast/configs.txt",
        "configs_base64": f"{_RAW_V2RAY_BASE}/fast/configs_base64.txt",
    },
    "secure": {
        "configs_txt": f"{_RAW_V2RAY_BASE}/secure/configs.txt",
        "configs_base64": f"{_RAW_V2RAY_BASE}/secure/configs_base64.txt",
    },
    "top100": {
        "configs_txt": f"{_RAW_V2RAY_BASE}/top100.txt",
    },
}
_EXCLUDED_SOCKS_PROTOCOLS = ("socks", "socks4", "socks4a", "socks5", "socks5h")


class ConfigService:
    """Query service for V2Ray configurations, protocols, and subscription URLs."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._snapshot_cache: (
            tuple[int, float, tuple[SourceStatusRecord | None, int, dict[str, int]]] | None
        ) = None
        self._id_cache: dict[tuple[str, str], tuple[int, float, list[int]]] = {}
        self._protocols_cache: dict[str, tuple[int, float, list[tuple[str, int]]]] = {}
        self._subs_cache: tuple[int, float, dict[str, dict[str, str]]] | None = None

    def _get_active_ids(
        self, category: str, protocol: str | None = None, ttl_seconds: float = 15.0
    ) -> list[int]:
        clean_proto = protocol.strip().lower() if protocol else ""
        key = (category, clean_proto)
        now = time.monotonic()
        ver = self.db.catalog_version
        cached = self._id_cache.get(key)
        if cached is not None and cached[0] == ver and cached[1] > now:
            return cached[2]

        params: list[Any] = [category]
        proto_clause = ""
        if clean_proto:
            proto_clause = "AND protocol = ?"
            params.append(clean_proto)
        with self.db.connection() as conn:
            id_rows = conn.execute(
                f"""
                SELECT id FROM v2ray_configs
                WHERE category = ? AND is_active = 1 {proto_clause}
                """,
                params,
            ).fetchall()
        ids = [int(r["id"]) for r in id_rows]
        self._id_cache[key] = (ver, now + ttl_seconds, ids)
        return ids

    def get_random_config(
        self, category: str = "verified", protocol: str | None = None
    ) -> V2RayConfigRecord | None:
        """Return a random active V2Ray configuration optionally filtered by protocol."""
        ids = self._get_active_ids(category, protocol)
        if not ids:
            return None
        chosen_id = random.choice(ids)
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM v2ray_configs WHERE id = ?",
                (chosen_id,),
            ).fetchone()
        return row_to_v2ray_config(row) if row is not None else None

    def get_configs_by_category(
        self,
        category: str,
        limit: int = 10,
        protocol: str | None = None,
        randomized: bool = False,
    ) -> list[V2RayConfigRecord]:
        """Return active V2Ray configurations for a category and optional protocol."""
        safe_limit = max(1, min(int(limit), 100))
        params: list[Any] = [category]
        proto_clause = ""
        if protocol:
            proto_clause = "AND protocol = ?"
            params.append(protocol.strip().lower())

        if randomized:
            all_ids = self._get_active_ids(category, protocol)
            if not all_ids:
                return []
            sampled_ids = random.sample(all_ids, min(safe_limit, len(all_ids)))
            placeholders = ",".join("?" for _ in sampled_ids)
            with self.db.connection() as conn:
                rows = conn.execute(
                    f"SELECT * FROM v2ray_configs WHERE id IN ({placeholders})",
                    sampled_ids,
                ).fetchall()
            by_id = {int(r["id"]): row_to_v2ray_config(r) for r in rows}
            return [by_id[i] for i in sampled_ids if i in by_id]

        params.append(safe_limit)
        with self.db.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM v2ray_configs
                WHERE category = ? AND is_active = 1 {proto_clause}
                ORDER BY rank IS NULL, rank ASC, id ASC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [row_to_v2ray_config(row) for row in rows]

    def get_available_protocols(
        self, category: str = "verified"
    ) -> list[tuple[str, int]]:
        """Return `(protocol, count)` pairs available in `category`, excluding SOCKS."""
        now = time.monotonic()
        ver = self.db.catalog_version
        cached = self._protocols_cache.get(category)
        if cached is not None and cached[0] == ver and cached[1] > now:
            return list(cached[2])

        placeholders = ",".join("?" for _ in _EXCLUDED_SOCKS_PROTOCOLS)
        params: list[Any] = [category, *_EXCLUDED_SOCKS_PROTOCOLS]
        with self.db.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT protocol, COUNT(*) AS cnt
                FROM v2ray_configs
                WHERE category = ?
                  AND is_active = 1
                  AND protocol NOT IN ({placeholders})
                GROUP BY protocol
                HAVING cnt > 0
                ORDER BY cnt DESC, protocol ASC
                """,
                params,
            ).fetchall()
        result = [(str(row["protocol"]), int(row["cnt"])) for row in rows]
        self._protocols_cache[category] = (ver, now + 15.0, result)
        return list(result)

    def get_subscription_urls(self) -> dict[str, dict[str, str]]:
        """Return upstream V2Ray subscription URLs cached in source metadata or defaults."""
        now = time.monotonic()
        ver = self.db.catalog_version
        if (
            self._subs_cache is not None
            and self._subs_cache[0] == ver
            and self._subs_cache[1] > now
        ):
            return {k: dict(v) for k, v in self._subs_cache[2].items()}

        status = self.get_source_status()
        merged: dict[str, dict[str, str]] = {
            k: dict(v) for k, v in _DEFAULT_SUBSCRIPTIONS.items()
        }
        if status is not None:
            subs = status.metadata.get("subscriptions")
            if isinstance(subs, dict):
                for category, urls in subs.items():
                    if not isinstance(urls, dict):
                        continue
                    target = merged.setdefault(str(category), {})
                    for key, value in urls.items():
                        if isinstance(value, str) and value.strip():
                            target[str(key)] = value.strip()
        self._subs_cache = (ver, now + 15.0, {k: dict(v) for k, v in merged.items()})
        return merged

    def count_unique_active(self) -> int:
        """Count distinct active V2Ray configurations by SHA-256 `uri_hash`."""
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(DISTINCT uri_hash) AS cnt
                FROM v2ray_configs
                WHERE is_active = 1
                """
            ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def count_by_category(self) -> dict[str, int]:
        """Return active V2Ray configuration counts grouped by category."""
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT category, COUNT(*) AS cnt
                FROM v2ray_configs
                WHERE is_active = 1
                GROUP BY category
                ORDER BY category ASC
                """
            ).fetchall()
        return {str(row["category"]): int(row["cnt"]) for row in rows}

    def get_source_status(self) -> SourceStatusRecord | None:
        """Return persisted metadata and update status for the V2Ray source."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM sources WHERE name = 'v2ray'"
            ).fetchone()
        return row_to_source_status(row) if row is not None else None

    def get_status_snapshot(
        self, ttl_seconds: float = 15.0, force_refresh: bool = False
    ) -> tuple[SourceStatusRecord | None, int, dict[str, int]]:
        """Fetch `(source_status, unique_active_count, counts_by_category)` in one pass."""
        now = time.monotonic()
        ver = self.db.catalog_version
        if (
            not force_refresh
            and ttl_seconds > 0
            and self._snapshot_cache is not None
            and self._snapshot_cache[0] == ver
            and self._snapshot_cache[1] > now
        ):
            return self._snapshot_cache[2]

        with self.db.connection() as conn:
            src_row = conn.execute(
                "SELECT * FROM sources WHERE name = 'v2ray'"
            ).fetchone()
            uniq_row = conn.execute(
                """
                SELECT COUNT(DISTINCT uri_hash) AS cnt
                FROM v2ray_configs
                WHERE is_active = 1
                """
            ).fetchone()
            cat_rows = conn.execute(
                """
                SELECT category, COUNT(*) AS cnt
                FROM v2ray_configs
                WHERE is_active = 1
                GROUP BY category
                ORDER BY category ASC
                """
            ).fetchall()

        result = (
            row_to_source_status(src_row) if src_row is not None else None,
            int(uniq_row["cnt"]) if uniq_row is not None else 0,
            {str(r["category"]): int(r["cnt"]) for r in cat_rows},
        )
        if ttl_seconds > 0:
            self._snapshot_cache = (ver, now + ttl_seconds, result)
        return result
