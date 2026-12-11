from __future__ import annotations

import atexit
import sqlite3
import threading
import weakref
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def _close_tracked_connections(
    conns: set[sqlite3.Connection], lock: threading.Lock
) -> None:
    with lock:
        items = list(conns)
        conns.clear()
    for conn in items:
        try:
            conn.close()
        except Exception:
            pass


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split a migration SQL file into executable statements safely."""
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql_text.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buffer.append(line)
        candidate = "".join(buffer).strip()
        if sqlite3.complete_statement(candidate):
            statements.append(candidate)
            buffer.clear()
    remainder = "".join(buffer).strip()
    if remainder:
        statements.append(remainder)
    return statements


class Database:
    """Thin SQLite wrapper with thread-local connection reuse, transactions, and migrations."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._conns_lock = threading.Lock()
        self._conns: set[sqlite3.Connection] = set()
        self._init_lock = threading.Lock()
        self._initialized = False
        self._catalog_version = 0
        self._finalizer = weakref.finalize(
            self, _close_tracked_connections, self._conns, self._conns_lock
        )
        atexit.register(self._finalizer)

    def _open_connection(self) -> sqlite3.Connection:
        # Strict thread-local isolation is enforced by `_get_thread_connection`;
        # `check_same_thread=False` allows deterministic cross-thread `close()` on shutdown.
        conn = sqlite3.connect(
            str(self.db_path), isolation_level=None, check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA cache_size = -4000")
        return conn

    def _get_thread_connection(self) -> sqlite3.Connection:
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                conn.in_transaction  # raises ProgrammingError if closed
                return conn
            except sqlite3.ProgrammingError:
                with self._conns_lock:
                    self._conns.discard(conn)
                self._local.conn = None

        conn = self._open_connection()
        self._local.conn = conn
        with self._conns_lock:
            self._conns.add(conn)
        return conn

    @property
    def catalog_version(self) -> int:
        """Monotonic in-process counter bumped on catalog/source writes."""
        return self._catalog_version

    def bump_catalog_version(self) -> None:
        """Invalidate in-process read caches after catalog or source mutations."""
        self._catalog_version += 1

    def connect(self) -> sqlite3.Connection:
        """Open and return a fresh configured SQLite connection (caller owns close)."""
        return self._open_connection()

    def close(self) -> None:
        """Close all thread-local connections held by this Database instance."""
        self._local.conn = None
        _close_tracked_connections(self._conns, self._conns_lock)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield the thread-local reusable SQLite connection."""
        yield self._get_thread_connection()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run an atomic `BEGIN IMMEDIATE` transaction on the thread-local connection."""
        conn = self._get_thread_connection()
        if conn.in_transaction:
            yield conn
            return
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            if conn.in_transaction:
                conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise

    def initialize(self) -> None:
        """Configure WAL once, apply pending migrations atomically, and seed sources."""
        if self._initialized:
            return

        with self._init_lock:
            if self._initialized:
                return

            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            migrations_dir = Path(__file__).parent / "migrations"
            migrations_dir.mkdir(parents=True, exist_ok=True)

            conn = self._get_thread_connection()

            # Configure WAL once per database lifecycle; never revert on transient lock error.
            try:
                row = conn.execute("PRAGMA journal_mode = WAL").fetchone()
                mode = str(row[0]).lower() if row is not None else ""
                if mode != "wal":
                    conn.execute("PRAGMA journal_mode = DELETE")
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    try:
                        conn.execute("PRAGMA journal_mode = DELETE")
                    except sqlite3.OperationalError:
                        pass

            with self.transaction() as tx:
                tx.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY,
                        applied_at TEXT NOT NULL DEFAULT (datetime('now'))
                    )
                    """
                )
                applied = {
                    row["version"]
                    for row in tx.execute("SELECT version FROM schema_migrations")
                }

                for path in sorted(migrations_dir.glob("*.sql")):
                    if path.name in applied:
                        continue
                    sql_text = path.read_text(encoding="utf-8")
                    for stmt in _split_sql_statements(sql_text):
                        if stmt.upper().startswith("PRAGMA "):
                            continue
                        try:
                            tx.execute(stmt)
                        except sqlite3.OperationalError as exc:
                            # Make ALTER TABLE ADD COLUMN idempotent across worker races.
                            if "duplicate column name" in str(exc).lower():
                                continue
                            raise
                    tx.execute(
                        "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                        (path.name,),
                    )

                tx.executemany(
                    """
                    INSERT OR IGNORE INTO sources (name, repository_url, index_url)
                    VALUES (?, ?, ?)
                    """,
                    [
                        (
                            "mtproto",
                            "https://github.com/0xRadikal/Free-Telegram-Proxy",
                            "https://raw.githubusercontent.com/0xRadikal/Free-Telegram-Proxy/main/index.json",
                        ),
                        (
                            "v2ray",
                            "https://github.com/0xRadikal/Free-v2ray-Configs",
                            "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main/index.json",
                        ),
                    ],
                )

            self._initialized = True
