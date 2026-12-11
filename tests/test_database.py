from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest

from database.db import Database
from database.models import SQLiteUpdateStore
from providers.base import (
    CategoryFetchResult,
    MTProtoRecord,
    ProviderFetchResult,
    SourceMetadata,
    V2RayRecord,
)


def _mtproto_result(unix_ts: int, include_fast_error: bool = False) -> ProviderFetchResult:
    categories = {
        "resilient": CategoryFetchResult(
            category="resilient",
            records=[
                MTProtoRecord(
                    server="1.1.1.1",
                    port=443,
                    secret="a" * 32,
                    proxy_type="classic",
                    category="resilient",
                    country="DE",
                    rtt_ms=110,
                    uptime=0.98,
                    checks=96,
                )
            ],
            downloaded_count=1,
            skipped_invalid_count=0,
        ),
        "fast": CategoryFetchResult(
            category="fast",
            records=[]
            if include_fast_error
            else [
                MTProtoRecord(
                    server="2.2.2.2",
                    port=443,
                    secret="b" * 32,
                    proxy_type="classic",
                    category="fast",
                    country="NL",
                    rtt_ms=75,
                    uptime=1.0,
                    checks=96,
                )
            ],
            downloaded_count=0 if include_fast_error else 1,
            skipped_invalid_count=0,
            error="HTTP 502" if include_fast_error else None,
        ),
    }
    return ProviderFetchResult(
        metadata=SourceMetadata(
            source_name="mtproto",
            etag=f'"etag-{unix_ts}"',
            updated_at="2026-12-02T16:00:00Z",
            updated_unix=unix_ts,
        ),
        categories=categories,
        extra_metadata={"funnel": {"verified_links": 1}},
    )


def test_initialize_is_idempotent_and_seeds_sources(tmp_path: Path) -> None:
    db = Database(tmp_path / "hub.db")
    db.initialize()
    db.initialize()

    with db.connection() as conn:
        sources = {
            row["name"] for row in conn.execute("SELECT name FROM sources").fetchall()
        }
        migrations = [
            row["version"]
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        ]
    assert sources == {"mtproto", "v2ray"}
    assert "001_init.sql" in migrations
    assert "002_user_language.sql" in migrations


def test_sqlite_store_atomic_apply_partial_preserve_unchanged_and_error(
    tmp_path: Path,
) -> None:
    db = Database(tmp_path / "hub.db")
    db.initialize()
    store = SQLiteUpdateStore(db)

    # Initial apply
    inserted = store.apply_provider_result(_mtproto_result(100))
    assert inserted == 2
    state = store.get_source_state("mtproto")
    assert state.has_active_data is True
    assert state.last_etag == '"etag-100"'
    assert state.last_updated_unix == 100

    with db.connection() as conn:
        src1 = conn.execute("SELECT * FROM sources WHERE name = 'mtproto'").fetchone()
    assert src1["status"] == "ok"
    first_success = src1["last_successful_update"]
    assert first_success is not None

    # Unchanged preserves last_successful_update
    store.record_unchanged("mtproto", "2026-12-02T16:15:00Z")
    with db.connection() as conn:
        src2 = conn.execute("SELECT * FROM sources WHERE name = 'mtproto'").fetchone()
    assert src2["status"] == "unchanged"
    assert src2["last_successful_update"] == first_success

    # Error preserves last_successful_update and all config rows
    store.record_error("mtproto", "2026-12-02T16:30:00Z", "GitHub timeout")
    with db.connection() as conn:
        src3 = conn.execute("SELECT * FROM sources WHERE name = 'mtproto'").fetchone()
        cnt_before = conn.execute("SELECT COUNT(*) AS c FROM proxy_configs").fetchone()["c"]
    assert src3["status"] == "error"
    assert src3["error_message"] == "GitHub timeout"
    assert src3["last_successful_update"] == first_success
    assert cnt_before == 2

    # Partial failure updates resilient while preserving previous 'fast' rows
    # AND preserves prior last_etag/upstream_updated_unix with status='partial'
    store.apply_provider_result(_mtproto_result(200, include_fast_error=True))
    with db.connection() as conn:
        fast_rows = conn.execute(
            "SELECT * FROM proxy_configs WHERE category = 'fast'"
        ).fetchall()
        src4 = conn.execute("SELECT * FROM sources WHERE name = 'mtproto'").fetchone()
    assert len(fast_rows) == 1
    assert fast_rows[0]["server"] == "2.2.2.2"
    assert src4["status"] == "partial"
    assert src4["last_etag"] == '"etag-100"'
    assert src4["upstream_updated_unix"] == 100


def test_transaction_rolls_back_on_exception(tmp_path: Path) -> None:
    db = Database(tmp_path / "hub.db")
    db.initialize()

    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO processed_updates (update_id, processed_at) VALUES (999, datetime('now'))"
            )
            raise RuntimeError("boom")

    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM processed_updates WHERE update_id = 999"
        ).fetchone()
    assert row is None


def test_cleanup_prunes_expired_rows(tmp_path: Path) -> None:
    db = Database(tmp_path / "hub.db")
    db.initialize()
    store = SQLiteUpdateStore(db)

    uri = "vless://u@1.2.3.4:443#DE"
    h = hashlib.sha256(uri.encode()).hexdigest()
    store.apply_provider_result(
        ProviderFetchResult(
            metadata=SourceMetadata("v2ray", '"e"', "2026-12-02T16:00:00Z", 500),
            categories={
                "verified": CategoryFetchResult(
                    category="verified",
                    records=[V2RayRecord(h, uri, "vless", "verified", None, "DE")],
                    downloaded_count=1,
                    skipped_invalid_count=0,
                )
            },
        )
    )

    old_ts = int(time.time()) - 7200
    with db.transaction() as conn:
        src_id = conn.execute(
            "SELECT id FROM sources WHERE name = 'v2ray'"
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO update_history (source_id, started_at, completed_at, status)
            VALUES (?, datetime('now', '-30 days'), datetime('now', '-30 days'), 'ok')
            """,
            (src_id,),
        )
        conn.execute(
            "INSERT INTO processed_updates (update_id, processed_at) VALUES (1, datetime('now', '-72 hours'))"
        )
        conn.execute(
            "INSERT INTO rate_limits (telegram_id, window_start, request_count) VALUES (42, ?, 5)",
            (old_ts,),
        )
        conn.execute("UPDATE v2ray_configs SET is_active = 0")

    stats = store.cleanup(
        history_retention_days=14,
        updates_retention_hours=48,
        rate_limit_retention_seconds=3600,
    )
    assert stats.deleted_history == 1
    assert stats.deleted_updates == 1
    assert stats.deleted_rate_limits == 1
    assert stats.deleted_inactive_configs == 1


def test_cross_thread_database_close_releases_handles(tmp_path: Path) -> None:
    import threading

    db_file = tmp_path / "mt_close.db"
    db = Database(db_file)
    db.initialize()

    def worker() -> None:
        with db.connection() as conn:
            conn.execute("SELECT 1").fetchone()

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=5.0)
    db.close()
    # Must succeed cleanly on Windows once all cross-thread connections are closed
    db_file.unlink()
    assert not db_file.exists()
