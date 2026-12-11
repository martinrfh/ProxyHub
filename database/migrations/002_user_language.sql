-- 002_user_language.sql
-- Persist per-user UI language preference ('en' | 'fa')

ALTER TABLE users ADD COLUMN language TEXT;
