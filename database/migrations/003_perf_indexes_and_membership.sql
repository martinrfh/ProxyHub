-- 003_perf_indexes_and_membership.sql
-- Composite indexes for fast lookups/cleanup and persistent channel membership cache

ALTER TABLE users ADD COLUMN channel_verified_channel TEXT;
ALTER TABLE users ADD COLUMN channel_verified_at INTEGER;

CREATE INDEX IF NOT EXISTS idx_v2ray_cat_active_proto
    ON v2ray_configs (category, is_active, protocol);

CREATE INDEX IF NOT EXISTS idx_v2ray_active_hash
    ON v2ray_configs (is_active, uri_hash);

CREATE INDEX IF NOT EXISTS idx_proxy_active_endpoint
    ON proxy_configs (is_active, server, port, secret);

CREATE INDEX IF NOT EXISTS idx_processed_updates_at
    ON processed_updates (processed_at);

CREATE INDEX IF NOT EXISTS idx_rate_limits_window
    ON rate_limits (window_start);
