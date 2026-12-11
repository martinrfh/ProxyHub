from __future__ import annotations

import random
import time

from database.db import Database
from database.models import (
    ProxyConfigRecord,
    SourceStatusRecord,
    row_to_proxy_config,
    row_to_source_status,
)


class ProxyService:
    """Query service for MTProto proxy configurations and source status."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._snapshot_cache: (
            tuple[int, float, tuple[SourceStatusRecord | None, int, dict[str, int]]] | None
        ) = None
        self._id_cache: dict[str, tuple[int, float, list[int]]] = {}

    def _get_active_ids(self, category: str, ttl_seconds: float = 15.0) -> list[int]:
        now = time.monotonic()
        ver = self.db.catalog_version
        cached = self._id_cache.get(category)
        if cached is not None and cached[0] == ver and cached[1] > now:
            return cached[2]
        with self.db.connection() as conn:
            id_rows = conn.execute(
                """
                SELECT id FROM proxy_configs
                WHERE category = ? AND is_active = 1
                """,
                (category,),
            ).fetchall()
        ids = [int(r["id"]) for r in id_rows]
        self._id_cache[category] = (ver, now + ttl_seconds, ids)
        return ids

    def get_random_proxy(
        self, category: str = "resilient"
    ) -> ProxyConfigRecord | None:
        """Return a single active MTProto proxy chosen at random for `category`."""
        ids = self._get_active_ids(category)
        if not ids:
            return None
        chosen_id = random.choice(ids)
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM proxy_configs WHERE id = ?",
                (chosen_id,),
            ).fetchone()
        return row_to_proxy_config(row) if row is not None else None

    def get_top_proxies(self, limit: int = 10) -> list[ProxyConfigRecord]:
        """Return top-ranked active MTProto proxies from the `top100` tier."""
        safe_limit = max(1, min(int(limit), 100))
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM proxy_configs
                WHERE category = 'top100' AND is_active = 1
                ORDER BY rank IS NULL, rank ASC, id ASC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [row_to_proxy_config(row) for row in rows]

    def get_proxies_by_category(
        self, category: str, limit: int = 10, randomized: bool = False
    ) -> list[ProxyConfigRecord]:
        """Return active MTProto proxies for a category using tier-appropriate ordering."""
        safe_limit = max(1, min(int(limit), 100))
        if randomized:
            all_ids = self._get_active_ids(category)
            if not all_ids:
                return []
            sampled_ids = random.sample(all_ids, min(safe_limit, len(all_ids)))
            placeholders = ",".join("?" for _ in sampled_ids)
            with self.db.connection() as conn:
                rows = conn.execute(
                    f"SELECT * FROM proxy_configs WHERE id IN ({placeholders})",
                    sampled_ids,
                ).fetchall()
            by_id = {int(r["id"]): row_to_proxy_config(r) for r in rows}
            return [by_id[i] for i in sampled_ids if i in by_id]

        if category == "fast":
            order_clause = (
                "ORDER BY rtt_ms IS NULL, rtt_ms ASC, "
                "uptime IS NULL, uptime DESC, id ASC"
            )
        elif category == "top100":
            order_clause = "ORDER BY rank IS NULL, rank ASC, id ASC"
        else:
            order_clause = (
                "ORDER BY uptime IS NULL, uptime DESC, "
                "rtt_ms IS NULL, rtt_ms ASC, id ASC"
            )

        with self.db.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM proxy_configs
                WHERE category = ? AND is_active = 1
                {order_clause}
                LIMIT ?
                """,
                (category, safe_limit),
            ).fetchall()
        return [row_to_proxy_config(row) for row in rows]

    def count_unique_active(self) -> int:
        """Count distinct active MTProto `(server, port, secret)` configurations."""
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM (
                    SELECT DISTINCT server, port, secret
                    FROM proxy_configs
                    WHERE is_active = 1
                )
                """
            ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def count_by_category(self) -> dict[str, int]:
        """Return active MTProto proxy counts grouped by category."""
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT category, COUNT(*) AS cnt
                FROM proxy_configs
                WHERE is_active = 1
                GROUP BY category
                ORDER BY category ASC
                """
            ).fetchall()
        return {str(row["category"]): int(row["cnt"]) for row in rows}

    def get_source_status(self) -> SourceStatusRecord | None:
        """Return persisted metadata and update status for the MTProto source."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM sources WHERE name = 'mtproto'"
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
                "SELECT * FROM sources WHERE name = 'mtproto'"
            ).fetchone()
            uniq_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM (
                    SELECT DISTINCT server, port, secret
                    FROM proxy_configs
                    WHERE is_active = 1
                )
                """
            ).fetchone()
            cat_rows = conn.execute(
                """
                SELECT category, COUNT(*) AS cnt
                FROM proxy_configs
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
