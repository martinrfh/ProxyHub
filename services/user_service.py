from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timedelta, timezone

from database.db import Database
from database.models import UserRecord


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_to_user(row: sqlite3.Row) -> UserRecord:
    keys = row.keys()
    return UserRecord(
        id=int(row["id"]),
        telegram_id=int(row["telegram_id"]),
        username=row["username"],
        menu_chat_id=row["menu_chat_id"],
        menu_message_id=row["menu_message_id"],
        first_seen=str(row["first_seen"]),
        last_seen=str(row["last_seen"]),
        is_active=bool(row["is_active"]),
        language=row["language"] if "language" in keys else None,
    )


class UserService:
    """Service for user tracking, single-message menu state, rate limiting, and dedup."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def touch_user(
        self, telegram_id: int, username: str | None = None
    ) -> UserRecord:
        """Upsert user activity timestamps without leaking unnecessary personal data."""
        now_iso = _utc_now_iso()
        clean_username = username.strip() if isinstance(username, str) and username.strip() else None
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (telegram_id, username, first_seen, last_seen, is_active)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username = COALESCE(excluded.username, users.username),
                    last_seen = excluded.last_seen,
                    is_active = 1
                """,
                (telegram_id, clean_username, now_iso, now_iso),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
        assert row is not None
        return _row_to_user(row)

    def get_menu_message(self, telegram_id: int) -> tuple[int, int] | None:
        """Return `(chat_id, message_id)` for the user's active persistent menu."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT menu_chat_id, menu_message_id FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        if row is None:
            return None
        chat_id = row["menu_chat_id"]
        message_id = row["menu_message_id"]
        if chat_id is None or message_id is None:
            return None
        return int(chat_id), int(message_id)

    def set_menu_message(
        self, telegram_id: int, chat_id: int, message_id: int
    ) -> None:
        """Persist the single active menu `(chat_id, message_id)` for `telegram_id`."""
        now_iso = _utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    telegram_id, menu_chat_id, menu_message_id, first_seen, last_seen, is_active
                ) VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    menu_chat_id = excluded.menu_chat_id,
                    menu_message_id = excluded.menu_message_id,
                    last_seen = excluded.last_seen,
                    is_active = 1
                """,
                (telegram_id, chat_id, message_id, now_iso, now_iso),
            )

    def get_user_language(self, telegram_id: int) -> str | None:
        """Return saved language code ('en' or 'fa') for user, or None if unset."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT language FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
        if row is None:
            return None
        lang = row["language"]
        if isinstance(lang, str) and lang in {"en", "fa"}:
            return lang
        return None

    def set_user_language(self, telegram_id: int, language: str) -> None:
        """Persist user's chosen UI language ('en' or 'fa')."""
        clean = language.strip().lower()
        if clean not in {"en", "fa"}:
            raise ValueError(f"Unsupported language: {language}")
        now_iso = _utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    telegram_id, language, first_seen, last_seen, is_active
                ) VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    language = excluded.language,
                    last_seen = excluded.last_seen,
                    is_active = 1
                """,
                (telegram_id, clean, now_iso, now_iso),
            )

    def check_and_increment_rate_limit(
        self,
        telegram_id: int,
        max_requests: int,
        window_seconds: int,
        now_ts: int | None = None,
    ) -> tuple[bool, int]:
        """Atomically enforce a fixed-window per-user rate limit.

        Returns `(allowed, retry_after_seconds)`.
        """
        current_ts = int(time.time()) if now_ts is None else int(now_ts)
        safe_max = max(1, int(max_requests))
        safe_window = max(1, int(window_seconds))

        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT window_start, request_count FROM rate_limits WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()

            if row is None or (current_ts - int(row["window_start"])) >= safe_window:
                conn.execute(
                    """
                    INSERT INTO rate_limits (telegram_id, window_start, request_count)
                    VALUES (?, ?, 1)
                    ON CONFLICT(telegram_id) DO UPDATE SET
                        window_start = excluded.window_start,
                        request_count = 1
                    """,
                    (telegram_id, current_ts),
                )
                return True, 0

            window_start = int(row["window_start"])
            count = int(row["request_count"])
            if count >= safe_max:
                retry_after = max(1, safe_window - (current_ts - window_start))
                return False, retry_after

            conn.execute(
                "UPDATE rate_limits SET request_count = request_count + 1 WHERE telegram_id = ?",
                (telegram_id,),
            )
            return True, 0

    def record_activity_and_check_rate_limit(
        self,
        telegram_id: int,
        username: str | None,
        max_requests: int,
        window_seconds: int,
        now_ts: int | None = None,
    ) -> tuple[bool, int, str | None]:
        """Touch user (throttled), read saved language, and check rate limit in one txn."""
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        stale_cutoff_iso = (now_dt - timedelta(seconds=300)).strftime("%Y-%m-%dT%H:%M:%SZ")
        clean_username = (
            username.strip() if isinstance(username, str) and username.strip() else None
        )
        current_ts = int(time.time()) if now_ts is None else int(now_ts)
        safe_max = max(1, int(max_requests))
        safe_window = max(1, int(window_seconds))

        with self.db.transaction() as conn:
            user_row = conn.execute(
                "SELECT username, language, last_seen FROM users WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()
            if user_row is None:
                conn.execute(
                    """
                    INSERT INTO users (telegram_id, username, first_seen, last_seen, is_active)
                    VALUES (?, ?, ?, ?, 1)
                    """,
                    (telegram_id, clean_username, now_iso, now_iso),
                )
                saved_lang = None
            else:
                raw_lang = user_row["language"]
                saved_lang = (
                    raw_lang
                    if isinstance(raw_lang, str) and raw_lang in {"en", "fa"}
                    else None
                )
                prev_seen = str(user_row["last_seen"] or "")
                username_changed = (
                    clean_username is not None and clean_username != user_row["username"]
                )
                if username_changed or prev_seen < stale_cutoff_iso:
                    conn.execute(
                        """
                        UPDATE users
                        SET username = COALESCE(?, username),
                            last_seen = ?,
                            is_active = 1
                        WHERE telegram_id = ?
                        """,
                        (clean_username, now_iso, telegram_id),
                    )

            rate_row = conn.execute(
                "SELECT window_start, request_count FROM rate_limits WHERE telegram_id = ?",
                (telegram_id,),
            ).fetchone()

            if rate_row is None or (current_ts - int(rate_row["window_start"])) >= safe_window:
                conn.execute(
                    """
                    INSERT INTO rate_limits (telegram_id, window_start, request_count)
                    VALUES (?, ?, 1)
                    ON CONFLICT(telegram_id) DO UPDATE SET
                        window_start = excluded.window_start,
                        request_count = 1
                    """,
                    (telegram_id, current_ts),
                )
                return True, 0, saved_lang

            window_start = int(rate_row["window_start"])
            count = int(rate_row["request_count"])
            if count >= safe_max:
                retry_after = max(1, safe_window - (current_ts - window_start))
                return False, retry_after, saved_lang

            conn.execute(
                "UPDATE rate_limits SET request_count = request_count + 1 WHERE telegram_id = ?",
                (telegram_id,),
            )
            return True, 0, saved_lang

    def is_channel_verified_recently(
        self,
        telegram_id: int,
        channel: str,
        ttl_seconds: float,
        now_ts: int | None = None,
    ) -> bool:
        """Check persisted SQLite channel membership cache (survives worker restarts)."""
        clean_channel = channel.strip().lower()
        if not clean_channel:
            return True
        current_ts = int(time.time()) if now_ts is None else int(now_ts)
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT channel_verified_channel, channel_verified_at
                FROM users
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            ).fetchone()
        if row is None:
            return False
        verified_channel = str(row["channel_verified_channel"] or "").strip().lower()
        verified_at = row["channel_verified_at"]
        if verified_channel != clean_channel or verified_at is None:
            return False
        return (current_ts - int(verified_at)) < int(ttl_seconds)

    def set_channel_verified(
        self, telegram_id: int, channel: str, now_ts: int | None = None
    ) -> None:
        """Persist verified channel membership timestamp for `telegram_id`."""
        clean_channel = channel.strip().lower()
        current_ts = int(time.time()) if now_ts is None else int(now_ts)
        now_iso = _utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    telegram_id, first_seen, last_seen, is_active,
                    channel_verified_channel, channel_verified_at
                ) VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    channel_verified_channel = excluded.channel_verified_channel,
                    channel_verified_at = excluded.channel_verified_at,
                    is_active = 1
                """,
                (telegram_id, now_iso, now_iso, clean_channel, current_ts),
            )

    def clear_channel_verified(self, telegram_id: int) -> None:
        """Invalidate persisted channel membership cache for `telegram_id`."""
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE users
                SET channel_verified_channel = NULL,
                    channel_verified_at = NULL
                WHERE telegram_id = ?
                """,
                (telegram_id,),
            )

    def mark_update_processed(self, update_id: int) -> bool:
        """Record a Telegram `update_id`; return True if new, False if duplicate."""
        now_iso = _utc_now_iso()
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO processed_updates (update_id, processed_at)
                VALUES (?, ?)
                """,
                (update_id, now_iso),
            )
        return cur.rowcount > 0

    def unmark_update_processed(self, update_id: int) -> None:
        """Remove `update_id` after a transient 500 error so Telegram retries succeed."""
        with self.db.transaction() as conn:
            conn.execute(
                "DELETE FROM processed_updates WHERE update_id = ?",
                (update_id,),
            )
