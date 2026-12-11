from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import configure_logging, load_settings  # noqa: E402

_COMMANDS_EN = [
    {"command": "start", "description": "Open Proxy Hub main menu"},
    {"command": "status", "description": "Check proxy & V2Ray update status"},
    {"command": "help", "description": "Connection guide & VPN app downloads"},
    {"command": "lang", "description": "Switch language (English / فارسی)"},
]

_COMMANDS_FA = [
    {"command": "start", "description": "باز کردن منوی اصلی پروکسی هاب"},
    {"command": "status", "description": "مشاهده وضعیت بروزرسانی"},
    {"command": "help", "description": "راهنمای اتصال و دانلود فیلترشکن"},
    {"command": "lang", "description": "تغییر زبان (فارسی / English)"},
]


def _register_bot_commands(client: httpx.Client, base_api: str, logger) -> bool:
    """Register localized Telegram `/` menu commands for default (en) and Persian (fa)."""
    all_ok = True
    for lang_code, commands in ((None, _COMMANDS_EN), ("en", _COMMANDS_EN), ("fa", _COMMANDS_FA)):
        payload: dict[str, object] = {"commands": commands}
        if lang_code is not None:
            payload["language_code"] = lang_code
        resp = client.post(f"{base_api}/setMyCommands", json=payload)
        resp.raise_for_status()
        data = resp.json()
        ok = bool(data.get("ok"))
        logger.info("setMyCommands lang=%s ok=%s", lang_code or "default", ok)
        all_ok = all_ok and ok
    return all_ok


def main(argv: Sequence[str] | None = None) -> int:
    """Register, inspect, or delete the Telegram bot webhook and commands via Bot API."""
    parser = argparse.ArgumentParser(
        description="Configure Telegram Bot webhook and menu commands using .env settings."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--info", action="store_true", help="Inspect current webhook configuration."
    )
    group.add_argument(
        "--delete", action="store_true", help="Remove current Telegram webhook."
    )
    group.add_argument(
        "--commands-only",
        action="store_true",
        help="Register localized Telegram `/` commands without changing webhook.",
    )
    args = parser.parse_args(argv)

    settings = load_settings()
    logger = configure_logging(settings, log_filename="webhook_setup.log")

    if not settings.bot_token:
        logger.error("BOT_TOKEN is required in environment or .env")
        return 1

    base_api = f"https://api.telegram.org/bot{settings.bot_token}"
    try:
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            if args.info:
                resp = client.get(f"{base_api}/getWebhookInfo")
                resp.raise_for_status()
                data = resp.json()
                result = data.get("result", {}) if isinstance(data, dict) else {}
                logger.info(
                    "WebhookInfo: url=%s pending=%s last_error=%s",
                    result.get("url"),
                    result.get("pending_update_count"),
                    result.get("last_error_message"),
                )
                return 0 if data.get("ok") else 1

            if args.delete:
                resp = client.post(
                    f"{base_api}/deleteWebhook", json={"drop_pending_updates": False}
                )
                resp.raise_for_status()
                data = resp.json()
                logger.info("deleteWebhook ok=%s", data.get("ok"))
                return 0 if data.get("ok") else 1

            if args.commands_only:
                return 0 if _register_bot_commands(client, base_api, logger) else 1

            if not settings.webhook_url or not settings.webhook_url.startswith("https://"):
                logger.error("WEBHOOK_URL must be a valid https:// URL")
                return 1
            if not settings.webhook_secret:
                logger.error("WEBHOOK_SECRET must be set for webhook verification")
                return 1

            resp = client.post(
                f"{base_api}/setWebhook",
                json={
                    "url": settings.webhook_url,
                    "secret_token": settings.webhook_secret,
                    "allowed_updates": ["message", "callback_query"],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            logger.info(
                "setWebhook ok=%s description=%s",
                data.get("ok"),
                data.get("description"),
            )
            commands_ok = _register_bot_commands(client, base_api, logger)
            return 0 if (data.get("ok") and commands_ok) else 1
    except Exception as exc:
        logger.error("Telegram webhook API request failed: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
