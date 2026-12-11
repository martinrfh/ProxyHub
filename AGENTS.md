- Use opus-orchestrator for planning and delegate all coding tasks to Opus 5.5 and tell me if there is something wrong with this

# Project: Proxy Hub Telegram Bot

## 1. Project Overview

Build a lightweight Telegram bot called **Proxy Hub** that provides users with publicly available, pre-validated Telegram MTProto proxies and V2Ray configurations.

The bot acts strictly as an intermediary between users and two existing GitHub repositories.

We do NOT build our own proxy servers, proxy collection infrastructure, or proxy validation engines.

We consume the already-published and validated data from these repositories:

**Source 1 — Telegram MTProto Proxies**
https://github.com/0xRadikal/Free-Telegram-Proxy

**Source 2 — V2Ray Configurations**
https://github.com/0xRadikal/Free-v2ray-Configs

The primary objective is to create a reliable, lightweight, easy-to-maintain Telegram bot that can run entirely on shared cPanel hosting.

---

## 2. Important Architectural Decisions

These decisions are final and must be respected throughout development.

- Supported services: MTProto and V2Ray.
- SOCKS5 is explicitly excluded.
- Backend language: Python.
- Telegram framework: python-telegram-bot.
- Database: SQLite.
- Hosting: Shared cPanel hosting only.
- Deployment must NOT require a VPS, Docker, Redis, Node.js, or an external backend server.
- Data collection must use public GitHub raw files and repository metadata.
- Proxy validation is delegated to the upstream repositories.
- The bot only distributes configurations; it does not operate proxy servers.
- Configuration delivery happens only when requested by the user.
- Automatic scheduled data updates are required.
- No web administration panel is needed for the MVP.

Do not introduce unnecessary infrastructure or dependencies.

---

## 3. Source Integration

### 3.1 MTProto Provider

Repository:
https://github.com/0xRadikal/Free-Telegram-Proxy

Use the repository's published output files.

Investigate the actual repository structure and identify the best output files for:

- Resilient proxies.
- Stable proxies.
- Fast proxies.
- FakeTLS proxies.
- Top 100 proxies.
- Repository update metadata.

Preferred initial data source:

`resilient/proxies.json`

Other useful outputs include:

- `stable/proxies.json`
- `fast/proxies.json`
- `verified/proxies.json`
- `top100.txt`
- `index.json`

Important:

Do not assume these paths or their JSON schemas are permanent.

Inspect the actual repository before implementation. Verify all paths, formats, fields, and availability.

The application should gracefully handle changes in repository output formats.

### 3.2 V2Ray Provider

Repository:
https://github.com/0xRadikal/Free-v2ray-Configs

Investigate the repository and identify the correct published files for:

- Verified configurations.
- Fast configurations.
- Secure configurations.
- Top 100 configurations.
- Protocol-specific configurations.
- Subscription files.
- Repository update metadata.

Investigate supported protocols, including:

- VLESS
- VMess
- Trojan
- Shadowsocks
- Other protocols actually supported by the repository.

Do not assume all protocols are available in every output category.

Inspect the actual repository structure before implementing the provider.

### 3.3 Provider Architecture

Implement independent provider modules:

- `MTProtoProvider`
- `V2RayProvider`

Both providers must expose a consistent interface for fetching, parsing, and returning configuration data.

The bot must not depend directly on raw GitHub response structures.

This separation should make it possible to replace or add data sources later without rewriting bot handlers.

---

## 4. Data Collection and Update System

Create a scheduled data collection system.

Responsibilities:

1. Fetch source metadata.
2. Check the latest published update information.
3. Download the required source files.
4. Parse and normalize the data.
5. Remove duplicate configurations.
6. Validate basic configuration structure.
7. Update the local database or cache.
8. Preserve the previous valid dataset if an update fails.

### Important Reliability Rules

- Never delete valid existing data because a GitHub request failed.
- Never replace a valid dataset with an empty or malformed response.
- Use HTTP timeouts.
- Handle GitHub rate limits and temporary network failures.
- Use atomic database updates where appropriate.
- Avoid downloading unchanged files unnecessarily.
- Log update results without exposing sensitive configuration details.
- Keep the latest successful update timestamp for each provider.

Use GitHub's published validation metadata where available.

Do not perform independent network connection tests against proxy servers in the MVP.

The upstream projects are responsible for proxy validation.

### Update Frequency

Use cPanel Cron Jobs.

Recommended initial schedule:

- MTProto updates: every 15 minutes.
- V2Ray updates: every 15 minutes.
- Database cleanup: once daily.

Avoid overlapping executions using a locking mechanism.

Do not rely exclusively on a hardcoded update interval. Use source metadata to determine whether new data is available.

---

## 5. Database Design

Use SQLite.

Keep the schema simple and suitable for shared hosting.

Suggested tables:

### users

- id
- telegram_id
- username
- first_seen
- last_seen
- is_active

### sources

- id
- name
- repository_url
- last_checked
- last_successful_update
- status
- error_message

### proxy_configs

For MTProto configurations:

- id
- server
- port
- secret
- category
- source
- last_updated
- is_active

### v2ray_configs

- id
- configuration_uri
- protocol
- category
- source
- last_updated
- is_active

### update_history

- id
- source_id
- started_at
- completed_at
- status
- downloaded_count
- inserted_count
- error_message

The schema can be improved after inspecting the actual source data.

Avoid storing unnecessary copies of large configuration datasets.

Use appropriate indexes and prevent duplicate records.

Store secrets and configuration URIs carefully. Never expose them in application logs.

---

## 6. Telegram Bot Features

The bot must use a clean, simple, button-based interface.

### Main Menu

The main menu should contain:

1. Telegram Proxy
2. V2Ray Configs
3. Update Status
4. Help

### Telegram Proxy Menu

Options:

- Get Random Proxy
- Top 10 Proxies
- Stable Proxies
- Fast Proxies
- FakeTLS Proxies
- Back to Main Menu

Each proxy should be delivered as a clickable Telegram proxy link whenever possible.

For example:

`https://t.me/proxy?server=SERVER&port=PORT&secret=SECRET`

Use URL encoding where necessary.

If no valid proxies are available, show a clear message instead of sending broken links.

### V2Ray Menu

Options:

- Verified Configurations
- Fast Configurations
- Secure Configurations
- Top 100 Configurations
- Select Protocol
- Subscription
- Back to Main Menu

### Protocol Selection

Allow users to filter configurations by supported protocol.

Only display protocol options that actually exist in the downloaded dataset.

### V2Ray Delivery

Support these delivery methods where appropriate:

1. Send an individual configuration URI.
2. Send a small group of configurations as a text file.
3. Provide a subscription URL pointing to a suitable upstream subscription file.

Do not create a subscription URL pointing to the bot's own server unless the cPanel environment can reliably serve the required file.

Prefer using upstream subscription URLs when appropriate.

Explain to users that they need a compatible client such as v2rayNG, Hiddify, or another supported application.

### Update Status

Display:

- Last successful MTProto update.
- Last successful V2Ray update.
- Number of available MTProto proxies.
- Number of available V2Ray configurations.
- Current source status.

### Help

Provide simple instructions for:

- Connecting to an MTProto proxy.
- Importing a V2Ray configuration.
- Using subscription links.
- Understanding supported clients.

---

## 7. User Interface and Navigation

IMPORTANT: The bot must maintain a single active menu message per user.

Do not create multiple menu messages every time the user navigates between sections.

Use Telegram Inline Keyboards and `edit_message_text` / `edit_message_reply_markup` where appropriate.

Requirements:

- One persistent menu message per user.
- Navigation should edit the existing message.
- Every submenu must have a Back button.
- Every relevant page must provide a Main Menu button.
- Avoid unnecessary new messages.
- Configuration delivery messages are allowed, but navigation messages should not accumulate.
- Handle cases where Telegram cannot edit a message because its content has not changed.

Use appropriate callback query handling and acknowledge callback queries promptly.

The interface should be clean, intuitive, and easy to navigate.

---

## 8. Hosting and Deployment Requirements

The entire application must be deployable on shared cPanel hosting.

Expected hosting capabilities:

- Python Application support.
- HTTPS support.
- cPanel Cron Jobs.
- Outbound HTTPS requests.
- SQLite filesystem access.
- Telegram webhook support.

### Telegram Updates

Use Telegram Webhooks instead of long-running polling.

The webhook endpoint must:

- Validate incoming Telegram requests.
- Process updates safely.
- Handle duplicate update delivery.
- Respond efficiently.
- Avoid exposing bot tokens in URLs or logs where possible.

Use Telegram's webhook secret-token verification.

### Cron Jobs

Provide separate executable scripts for:

- Updating MTProto data.
- Updating V2Ray data.
- Running both updates.
- Database cleanup.

Cron scripts must not depend on the Telegram bot process being active.

Ensure cron executions use the correct Python virtual environment and absolute filesystem paths.

Do not assume cPanel supports persistent background workers.

### File Permissions

Protect:

- SQLite database files.
- Environment files.
- Application configuration.
- Logs.

The webhook endpoint must be publicly accessible over HTTPS, but private files must not be publicly accessible.

---

## 9. Security and Reliability

Implement:

- Environment variables for secrets.
- Telegram webhook secret verification.
- Input validation.
- Per-user request rate limits.
- Error handling.
- Safe database transactions.
- Logging with sensitive information redacted.
- Protection against duplicate callback processing.
- HTTP request timeouts.
- Graceful handling of unavailable GitHub sources.

Do not store or log unnecessary personal user information.

Add a clear disclaimer that publicly shared proxies and VPN configurations are operated by third parties and should not be trusted with sensitive traffic.

Do not promise that an upstream-validated configuration will work for every user or network.

---

## 10. Suggested Project Structure

Use a modular structure similar to:

```text
proxy-hub/
│
├── bot/
│   ├── handlers/
│   │   ├── start.py
│   │   ├── telegram_proxy.py
│   │   ├── v2ray.py
│   │   ├── status.py
│   │   └── help.py
│   │
│   ├── keyboards/
│   │   └── menus.py
│   │
│   └── main.py
│
├── providers/
│   ├── base.py
│   ├── mtproto.py
│   └── v2ray.py
│
├── collector/
│   ├── fetcher.py
│   ├── parser.py
│   └── updater.py
│
├── services/
│   ├── proxy_service.py
│   ├── config_service.py
│   └── user_service.py
│
├── database/
│   ├── models.py
│   ├── db.py
│   └── migrations/
│
├── jobs/
│   ├── update_mtproto.py
│   ├── update_v2ray.py
│   ├── update_all.py
│   └── cleanup.py
│
├── web/
│   └── webhook.py
│
├── tests/
│
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

You may adjust this structure when necessary, but keep the architecture modular and avoid unnecessary complexity.

---

# 11. Development Workflow

Work in the following phases.

Do not attempt to implement everything in one step.

Complete each phase, test it, and report its results before moving to the next phase.

### Phase 1 — Repository Research and Technical Planning

- Inspect both GitHub repositories.
- Examine actual file structures and output formats.
- Identify reliable download URLs.
- Identify metadata fields and update timestamps.
- Determine the best categories for each service.
- Design the provider interfaces.
- Finalize the SQLite schema.
- Identify any cPanel compatibility concerns.

Deliverables:

- Technical research report.
- Source mapping document.
- Database schema.
- Implementation plan.

Do not start building the complete bot during this phase.

### Phase 2 — Provider and Collector Implementation

- Implement MTProto provider.
- Implement V2Ray provider.
- Implement HTTP fetching.
- Implement parsing and normalization.
- Implement duplicate detection.
- Implement safe updates.
- Implement error recovery.
- Implement Cron-compatible scripts.

Test each provider independently.

### Phase 3 — Database and Services

- Implement SQLite models.
- Implement database initialization.
- Implement repositories and service layers.
- Implement configuration filtering.
- Implement random selection.
- Implement category and protocol filtering.

### Phase 4 — Telegram Bot

- Implement the main menu.
- Implement single-message navigation.
- Implement MTProto delivery.
- Implement V2Ray delivery.
- Implement protocol selection.
- Implement status page.
- Implement help section.
- Implement rate limiting.

### Phase 5 — Testing and Hardening

Test:

- GitHub unavailable.
- Invalid JSON.
- Empty configuration files.
- Duplicate configurations.
- Missing fields.
- Malformed MTProto links.
- Malformed V2Ray URIs.
- Telegram API errors.
- Duplicate webhook updates.
- Concurrent Cron execution.
- Database update failures.
- Large configuration lists.

Ensure previous valid data remains available after failed updates.

### Phase 6 — cPanel Deployment

Prepare:

- Python virtual environment setup.
- Application configuration.
- Webhook setup instructions.
- Cron Job commands.
- Database initialization.
- File permission instructions.
- Troubleshooting guide.

The final deployment must work without Docker, VPS, or additional hosting services.

---

## 12. Important Agent Rules

1. Inspect existing repository documentation before making implementation decisions.
2. Never invent GitHub file paths or data schemas.
3. Do not assume the repositories maintain backward-compatible output formats.
4. Keep MTProto and V2Ray providers independent.
5. Do not implement SOCKS5.
6. Do not build a custom proxy validation engine.
7. Do not add a VPS dependency.
8. Do not add an admin dashboard to the MVP.
9. Do not over-engineer the project.
10. Prioritize reliability, low resource consumption, and cPanel compatibility.
11. Preserve existing code and naming conventions when modifying an existing project.
12. Never claim a deployment or test succeeded unless it was actually executed and verified.

## Final Objective

Deliver a production-ready, lightweight Telegram bot that:

- Provides MTProto Telegram proxies.
- Provides V2Ray configurations.
- Uses the two specified GitHub repositories as its primary data providers.
- Automatically updates its local data.
- Offers a simple single-message navigation experience.
- Runs entirely on shared cPanel hosting.
- Requires no VPS or external backend infrastructure.

Start with **Phase 1 only**.

Inspect both repositories carefully and report your findings before writing the implementation.
