-- 001_init.sql
-- Initial schema for Proxy Hub Telegram Bot

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id      INTEGER NOT NULL UNIQUE,
    username         TEXT,
    menu_chat_id     INTEGER,
    menu_message_id  INTEGER,
    first_seen       TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen        TEXT NOT NULL DEFAULT (datetime('now')),
    is_active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS sources (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    name                   TEXT NOT NULL UNIQUE,
    repository_url         TEXT NOT NULL,
    index_url              TEXT,
    last_etag              TEXT,
    upstream_updated_at    TEXT,
    upstream_updated_unix  INTEGER,
    last_checked           TEXT,
    last_successful_update TEXT,
    status                 TEXT NOT NULL DEFAULT 'pending',
    error_message          TEXT,
    metadata_json          TEXT
);

CREATE TABLE IF NOT EXISTS proxy_configs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    server        TEXT NOT NULL,
    port          INTEGER NOT NULL,
    secret        TEXT NOT NULL,
    proxy_type    TEXT NOT NULL DEFAULT 'unknown',
    category      TEXT NOT NULL,
    rank          INTEGER,
    country       TEXT,
    rtt_ms        INTEGER,
    uptime        REAL,
    checks        INTEGER,
    source        TEXT NOT NULL DEFAULT 'mtproto',
    last_updated  TEXT NOT NULL DEFAULT (datetime('now')),
    is_active     INTEGER NOT NULL DEFAULT 1,
    UNIQUE (server, port, secret, category)
);

CREATE INDEX IF NOT EXISTS idx_proxy_cat_active_rank
    ON proxy_configs (category, is_active, rank, rtt_ms);

CREATE TABLE IF NOT EXISTS v2ray_configs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    uri_hash           TEXT NOT NULL,
    configuration_uri  TEXT NOT NULL,
    protocol           TEXT NOT NULL,
    category           TEXT NOT NULL,
    rank               INTEGER,
    country            TEXT,
    source             TEXT NOT NULL DEFAULT 'v2ray',
    last_updated       TEXT NOT NULL DEFAULT (datetime('now')),
    is_active          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (uri_hash, category)
);

CREATE INDEX IF NOT EXISTS idx_v2ray_cat_active_rank
    ON v2ray_configs (category, is_active, rank);

CREATE INDEX IF NOT EXISTS idx_v2ray_proto_active
    ON v2ray_configs (protocol, is_active, category);

CREATE TABLE IF NOT EXISTS update_history (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id             INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    started_at            TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at          TEXT,
    status                TEXT NOT NULL DEFAULT 'running',
    downloaded_count      INTEGER NOT NULL DEFAULT 0,
    inserted_count        INTEGER NOT NULL DEFAULT 0,
    skipped_invalid_count INTEGER NOT NULL DEFAULT 0,
    error_message         TEXT
);

CREATE INDEX IF NOT EXISTS idx_update_history_source_started
    ON update_history (source_id, started_at DESC);

CREATE TABLE IF NOT EXISTS processed_updates (
    update_id    INTEGER PRIMARY KEY,
    processed_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS rate_limits (
    telegram_id   INTEGER PRIMARY KEY,
    window_start  INTEGER NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 0
);
