# Proxy Hub Telegram Bot

<p align="center">
  <img src="assets/proxy_hub_description.gif" alt="Proxy Hub Preview" width="480" />
</p>

A lightweight, production-ready Telegram bot built with **Python**, **python-telegram-bot**, **SQLite**, and **Flask WSGI** for **shared cPanel hosting** — no VPS, Docker, Redis, or persistent background workers required.

Proxy Hub acts strictly as a distribution intermediary for publicly available, upstream-verified **Telegram MTProto proxies** and **V2Ray configurations**:

- **MTProto Source:** [0xRadikal/Free-Telegram-Proxy](https://github.com/0xRadikal/Free-Telegram-Proxy)
- **V2Ray Source:** [0xRadikal/Free-v2ray-Configs](https://github.com/0xRadikal/Free-v2ray-Configs)

> **Disclaimer:** Publicly shared proxies and VPN configurations are operated by third parties. Never send sensitive traffic through public relays. Upstream verification does not guarantee connectivity on every network or ISP.

---

## Features

- **Telegram MTProto Proxies** — Quick random proxy, Top 10, Stable, Fast, and FakeTLS categories with one-tap `https://t.me/proxy?...` connect buttons.
- **V2Ray Configurations** — Verified, Fast, Secure, Top 100, dynamic protocol filtering (`VLESS`, `VMess`, `Trojan`, `Shadowsocks`, `Hysteria2`, `TUIC`), one-tap copy buttons, `.txt` config pack downloads, and upstream subscription URLs (SOCKS5 is strictly excluded).
- **Single-Message Inline UI** — Edits one persistent menu message per user (`edit_message_text`) instead of flooding chats.
- **Bilingual Interface** — Full **English** and **Persian (فارسی)** support with per-user language persistence.
- **Built-in Guide & Status** — Live update timestamps, active config counts, source health, and setup guides for Hiddify, v2rayNG, and MahsaNG.
- **Optional Channel Join Gate** — Configurable required channel membership check (`REQUIRED_CHANNEL`) with cached verification.
- **Resilient Data Collection** — Bounded HTTP timeouts, ETag `304` conditional requests, automatic jsDelivr CDN fallback, atomic SQLite updates (previous valid data is preserved on upstream failure), and non-blocking file locks (`JobLock`) for Cron jobs.
- **Security & Hardening** — `X-Telegram-Bot-Api-Secret-Token` webhook verification, webhook `update_id` deduplication, per-user fixed-window rate limiting, and automatic log redaction for bot tokens, MTProto secrets, and V2Ray URIs.

---

## Project Structure

```text
proxy_hub/
├── assets/                 # Visual assets (bot preview GIF)
├── bot/
│   ├── handlers/           # /start, MTProto, V2Ray, Status, Help handlers
│   ├── keyboards/          # Inline keyboards (menus, pagination, copy/connect buttons)
│   ├── i18n.py             # English & Persian localization
│   ├── navigation.py       # Single-message menu state & editing helpers
│   └── main.py             # Telegram Application builder
├── collector/
│   ├── fetcher.py          # httpx client with ETag, retries, and jsDelivr fallback
│   ├── parser.py           # MTProto & V2Ray validation and normalization
│   ├── locking.py          # Cross-platform non-blocking job lock
│   └── updater.py          # Safe update orchestrator
├── database/
│   ├── migrations/         # SQLite migrations (001_init, 002_user_language, 003_perf_indexes)
│   ├── db.py               # SQLite connection wrapper (WAL with DELETE fallback)
│   └── models.py           # Typed data records
├── jobs/
│   ├── update_mtproto.py   # Cron job: sync MTProto proxies
│   ├── update_v2ray.py     # Cron job: sync V2Ray configs
│   ├── update_all.py       # Run both syncs (supports --dry-run)
│   ├── cleanup.py          # Daily database maintenance & pruning
│   └── set_webhook.py      # Register or inspect Telegram webhook
├── providers/
│   ├── base.py             # Provider interface
│   ├── mtproto.py          # Free-Telegram-Proxy provider
│   └── v2ray.py            # Free-v2ray-Configs provider
├── services/               # Proxy, V2Ray config, user, rate-limit & dedup services
├── web/
│   └── webhook.py          # Flask WSGI webhook (/webhook, /health)
├── tests/                  # Automated unit, integration & hardening test suite
├── config.py               # .env loader & RedactingFormatter
├── passenger_wsgi.py       # Phusion Passenger WSGI entry point
├── wsgi.py                 # WSGI entry point wrapper
├── .htaccess               # Apache rules blocking direct access to sensitive files
├── .env.example            # Environment variable template
├── requirements.txt        # Production dependencies
└── requirements-dev.txt    # Development & test dependencies
```

---

## Configuration

Copy `.env.example` to `.env` and configure the following variables:

| Variable | Default | Description |
|---|---|---|
| `BOT_TOKEN` | *(required)* | Telegram bot token from `@BotFather` |
| `WEBHOOK_URL` | *(required)* | Public HTTPS webhook endpoint (e.g. `https://bot.yourdomain.com/webhook`) |
| `WEBHOOK_SECRET` | *(required)* | Secret token (`A-Za-z0-9_-`) verified via `X-Telegram-Bot-Api-Secret-Token` |
| `DATABASE_PATH` | `data/proxy_hub.db` | Path to SQLite database file |
| `LOG_DIR` | `logs` | Directory for rotating redacted log files |
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `HTTP_TIMEOUT_SECONDS` | `15` | Upstream HTTP request timeout |
| `HTTP_MAX_RETRIES` | `2` | Upstream HTTP retry count |
| `LOCK_DIR` | `data/locks` | Directory for non-blocking Cron lock files |
| `RATE_LIMIT_REQUESTS` | `20` | Max requests per user within the rate-limit window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Fixed rate-limit window duration in seconds |
| `REQUIRED_CHANNEL` | *(optional)* | Channel username/ID users must join (set empty or `off` to disable) |

> **Note:** If `REQUIRED_CHANNEL` is set, add your bot as an **Administrator** of that channel so Telegram permits `getChatMember` verification.

---

## Local Setup & Testing

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

pip install -r requirements-dev.txt
cp .env.example .env
pytest -v
```

Test upstream data collection locally:

```bash
# Dry-run fetch (no SQLite writes)
python jobs/update_all.py --dry-run

# Full sync into local SQLite database
python jobs/update_all.py
```

---

## Shared cPanel Deployment Guide

### 1. Upload Project Outside `public_html`

Place the project in a private directory in your cPanel home folder:

```text
/home/YOUR_CPANEL_USER/proxy_hub
```

Keeping application code, `.env`, `data/`, and `logs/` outside `public_html` prevents direct web exposure of private files.

### 2. Create the Python Application in cPanel

1. Open **cPanel → Setup Python App → Create Application**.
2. **Python version:** `3.10`, `3.11`, or `3.12` (recommended).
3. **Application root:** `proxy_hub` (`/home/YOUR_CPANEL_USER/proxy_hub`).
4. **Application URL:** Your HTTPS domain/subdomain (e.g. `bot.yourdomain.com` → `/`).
5. **Application startup file:** `wsgi.py`
6. **Application Entry point:** `application`
7. Click **Create**, then install dependencies inside the virtual environment:

```bash
source /home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/activate
cd /home/YOUR_CPANEL_USER/proxy_hub
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure `.env` & Generate Webhook Secret

Generate a strong `WEBHOOK_SECRET`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Create `/home/YOUR_CPANEL_USER/proxy_hub/.env`:

```ini
BOT_TOKEN=123456789:REPLACE_WITH_BOTFATHER_TOKEN
WEBHOOK_URL=https://bot.yourdomain.com/webhook
WEBHOOK_SECRET=REPLACE_WITH_GENERATED_SECRET
DATABASE_PATH=/home/YOUR_CPANEL_USER/proxy_hub_data/proxy_hub.db
LOG_DIR=/home/YOUR_CPANEL_USER/proxy_hub_data/logs
LOG_LEVEL=INFO
HTTP_TIMEOUT_SECONDS=15
HTTP_MAX_RETRIES=2
LOCK_DIR=/home/YOUR_CPANEL_USER/proxy_hub_data/locks
RATE_LIMIT_REQUESTS=20
RATE_LIMIT_WINDOW_SECONDS=60
REQUIRED_CHANNEL=
```

*(Never embed `BOT_TOKEN` in `WEBHOOK_URL`.)*

### 4. Set File Permissions

```bash
mkdir -p /home/YOUR_CPANEL_USER/proxy_hub_data/{logs,locks}
chmod 700 /home/YOUR_CPANEL_USER/proxy_hub_data
chmod 600 /home/YOUR_CPANEL_USER/proxy_hub/.env
chmod 644 /home/YOUR_CPANEL_USER/proxy_hub/.htaccess
```

### 5. Initialize Database & Run First Sync

```bash
/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/update_all.py
chmod 600 /home/YOUR_CPANEL_USER/proxy_hub_data/proxy_hub.db*
```

### 6. Restart Passenger & Register Webhook

```bash
mkdir -p /home/YOUR_CPANEL_USER/proxy_hub/tmp
touch /home/YOUR_CPANEL_USER/proxy_hub/tmp/restart.txt
curl -fsS https://bot.yourdomain.com/health

/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/set_webhook.py
/home/YOUR_CPANEL_USER/virtualenv/proxy_hub/3.11/bin/python /home/YOUR_CPANEL_USER/proxy_hub/jobs/set_webhook.py --info
```

### 7. Configure cPanel Cron Jobs

In **cPanel → Cron Jobs**, add three jobs using **absolute paths** to the virtual environment's `python`:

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

---

## Troubleshooting

| Symptom | Check / Fix |
|---|---|
| `/health` returns `500` or `502` | Run `python -c "import passenger_wsgi"` inside the cPanel venv; inspect `stderr.log` and `logs/proxy_hub.log`. |
| Bot does not reply to `/start` | Run `python jobs/set_webhook.py --info` and check `last_error_message`. Verify `WEBHOOK_URL` uses HTTPS and ends with `/webhook`. |
| Webhook returns `403` | `WEBHOOK_SECRET` in `.env` does not match the secret registered with Telegram. Re-run `jobs/set_webhook.py` and touch `tmp/restart.txt`. |
| `sqlite3.OperationalError` on NFS | `Database.connect()` automatically falls back from `WAL` to `DELETE` mode with `busy_timeout=5000`. Keep `DATABASE_PATH` on writable local storage. |
| GitHub unreachable or rate-limited | Collector retries automatically and falls back to `cdn.jsdelivr.net`; existing database records remain intact until a valid update succeeds. |
