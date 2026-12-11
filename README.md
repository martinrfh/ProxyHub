# Proxy Hub Telegram Bot

A lightweight Telegram bot built with Python, `python-telegram-bot`, SQLite, and Flask WSGI for **shared cPanel hosting** (no VPS, Docker, Redis, or background polling workers required).

Proxy Hub distributes publicly available, upstream-verified Telegram **MTProto** proxies and **V2Ray** configurations from:

- MTProto source: `https://github.com/0xRadikal/Free-Telegram-Proxy`
- V2Ray source: `https://github.com/0xRadikal/Free-v2ray-Configs`

> **Disclaimer:** Publicly shared proxies and VPN configurations are operated by third parties. Never send sensitive traffic through public relays. Upstream verification does not guarantee connectivity on every user network or ISP.

---

## Architecture & Project Layout

- `config.py` — `.env` settings loader and `RedactingFormatter` (masks bot tokens, MTProto secrets, and V2Ray URIs from logs).
- `providers/` — Independent `MTProtoProvider` and `V2RayProvider` modules consuming upstream `index.json` metadata and curated verified outputs (SOCKS5 is strictly excluded).
- `collector/` — Bounded-timeout `httpx` fetcher (ETag `304`, retries, jsDelivr mirror fallback), validators/parsers, cross-platform file locking (`JobLock`), and safe update orchestrator.
- `database/` — SQLite schema (`migrations/001_init.sql`), WAL/DELETE fallback connection wrapper, and atomic `SQLiteUpdateStore` (prior valid datasets are preserved if upstream fetches fail).
- `services/` — Query, user menu tracking, fixed-window rate limiting, and webhook `update_id` deduplication services.
- `bot/` — Single-message inline-keyboard UI (`edit_message_text`), MTProto clickable `https://t.me/proxy?...` delivery, V2Ray single-URI / `.txt` pack / upstream subscription delivery, status, and help.
- `web/webhook.py` & `passenger_wsgi.py` — Flask WSGI webhook endpoint for cPanel Phusion Passenger with `X-Telegram-Bot-Api-Secret-Token` validation.
- `jobs/` — Standalone cPanel Cron scripts (`update_mtproto.py`, `update_v2ray.py`, `update_all.py`, `cleanup.py`, `set_webhook.py`).

---

## Local Setup & Testing

```bash
python -m venv .venv
# Linux / macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
cp .env.example .env
pytest -v
```

Run a dry-run fetch without writing to SQLite, or run a real local SQLite sync:

```bash
python jobs/update_all.py --dry-run
python jobs/update_all.py
```

---

## Shared cPanel Deployment Guide

### 1. Upload Project Outside `public_html`

Upload the repository to a private folder in your home directory, for example:

```text
/home/YOUR_CPANEL_USER/proxy_hub
```

Keeping application code, `.env`, `data/`, and `logs/` outside `public_html` ensures private files are never exposed directly over HTTP.

### 2. Create the Python Application in cPanel

1. Open **cPanel → Setup Python App → Create Application**.
2. **Python version**: `3.10`, `3.11`, or `3.12` (recommended).
3. **Application root**: `proxy_hub` (`/home/YOUR_CPANEL_USER/proxy_hub`).
4. **Application URL**: Choose your HTTPS domain/subdomain or mount path (e.g. `bot.yourdomain.com` -> `/`).
5. **Application startup file**: `wsgi.py`
6. **Application Entry point**: `application`
7. Click **Create**, then enter the virtual environment via cPanel Terminal (or SSH):

```bash
source /home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/activate
cd /home/YOUR_CPANEL_USER/proxy_hub
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure `.env`

Create `/home/YOUR_CPANEL_USER/proxy_hub/.env` from `.env.example`:

```ini
BOT_TOKEN=123456789:REPLACE_WITH_BOTFATHER_TOKEN
WEBHOOK_URL=https://bot.yourdomain.com/webhook
WEBHOOK_SECRET=REPLACE_WITH_LONG_RANDOM_SECRET
DATABASE_PATH=/home/YOUR_CPANEL_USER/proxy_hub_data/proxy_hub.db
LOG_DIR=/home/YOUR_CPANEL_USER/proxy_hub_data/logs
LOG_LEVEL=INFO
HTTP_TIMEOUT_SECONDS=15
HTTP_MAX_RETRIES=2
LOCK_DIR=/home/YOUR_CPANEL_USER/proxy_hub_data/locks
RATE_LIMIT_REQUESTS=20
RATE_LIMIT_WINDOW_SECONDS=60
REQUIRED_CHANNEL=@deadbutterflly
```

> **Important:** Add your bot as an **Administrator** of `REQUIRED_CHANNEL` (`@deadbutterflly`) so Telegram allows `getChatMember` membership verification (set `REQUIRED_CHANNEL=` to disable the join gate).

Generate a strong `WEBHOOK_SECRET` (only `A-Za-z0-9_-` allowed by Telegram):

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. File Permissions

Lock down secrets, SQLite files, and logs:

```bash
mkdir -p /home/YOUR_CPANEL_USER/proxy_hub_data/{logs,locks}
chmod 700 /home/YOUR_CPANEL_USER/proxy_hub_data
chmod 600 /home/YOUR_CPANEL_USER/proxy_hub/.env
chmod 644 /home/YOUR_CPANEL_USER/proxy_hub/.htaccess
```

### 5. Initialize Database & Run First Data Sync

```bash
/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/update_all.py
```

Confirm both `mtproto` and `v2ray` report `status=ok`, then tighten DB file permissions:

```bash
chmod 600 /home/YOUR_CPANEL_USER/proxy_hub_data/proxy_hub.db*
```

### 6. Restart Passenger & Register Telegram Webhook

Restart the Python App in cPanel (or touch `tmp/restart.txt`), verify `/health` returns `{"status":"ok"}`, and register the webhook:

```bash
mkdir -p /home/YOUR_CPANEL_USER/proxy_hub/tmp
touch /home/YOUR_CPANEL_USER/proxy_hub/tmp/restart.txt
curl -fsS https://bot.yourdomain.com/health

/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/set_webhook.py
/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/set_webhook.py --info
```

*(Never pass `BOT_TOKEN` inside `WEBHOOK_URL`.)*

### 7. Configure cPanel Cron Jobs

Open **cPanel → Cron Jobs** and add three independent jobs using **absolute paths** to the virtual environment's `python`:

- **MTProto update (every 15 minutes):**
  ```text
  */15 * * * * /home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/update_mtproto.py >/dev/null 2>&1
  ```
- **V2Ray update (every 15 minutes, offset by 3 min):**
  ```text
  3,18,33,48 * * * * /home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/update_v2ray.py >/dev/null 2>&1
  ```
- **Daily SQLite cleanup (03:15 daily):**
  ```text
  15 3 * * * /home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/cleanup.py >/dev/null 2>&1
  ```

Each script acquires a non-blocking `fcntl.flock` lock so overlapping runs exit cleanly.

---

## Troubleshooting

| Symptom | Check / Fix |
|---|---|
| `/health` returns 500 or 502 | Run `python -c "import passenger_wsgi"` inside the cPanel venv; check `stderr.log` in the app root and `webhook.log`. |
| Bot does not reply to `/start` | Run `python jobs/set_webhook.py --info` and check `last_error_message`. Ensure `WEBHOOK_URL` uses valid HTTPS and ends with `/webhook`. |
| Webhook returns `403` | `WEBHOOK_SECRET` in `.env` does not match the `secret_token` registered with `setWebhook`. Re-run `jobs/set_webhook.py` and touch `tmp/restart.txt`. |
| `sqlite3.OperationalError` on shared NFS | `Database.connect()` automatically falls back from `WAL` to `DELETE` journal mode and waits up to 5s (`busy_timeout=5000`). Ensure `DATABASE_PATH` is on a writable local disk directory. |
| GitHub unreachable or rate-limited | Collector automatically retries and falls back to `cdn.jsdelivr.net`; existing database records remain intact until a valid update succeeds. |
