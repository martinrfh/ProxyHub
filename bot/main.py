from __future__ import annotations

import asyncio
import importlib.util
import logging

import httpx
from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)
from telegram.request import HTTPXRequest

from bot.handlers.help import help_callback, help_command, vpn_app_callback
from bot.handlers.start import (
    check_membership_callback,
    language_command,
    language_menu_callback,
    language_select_callback,
    main_menu_callback,
    stale_callback_handler,
    start_command,
)
from bot.handlers.status import status_callback, status_command
from bot.handlers.telegram_proxy import (
    mtproto_action_callback,
    mtproto_menu_callback,
)
from bot.handlers.v2ray import v2ray_action_callback, v2ray_menu_callback
from bot.i18n import t
from config import Settings, configure_logging, load_settings
from database.db import Database
from services.config_service import ConfigService
from services.proxy_service import ProxyService
from services.user_service import UserService

logger = logging.getLogger("proxy_hub.bot")

_TELEGRAM_POOL_SIZE = 16
_TELEGRAM_KEEPALIVE_EXPIRY_SECONDS = 120.0
_CONCURRENT_UPDATES = 4
_HTTP_VERSION = "2" if importlib.util.find_spec("h2") is not None else "1.1"


async def _error_handler(
    update: object, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Log unhandled bot errors cleanly and answer stuck callbacks if present."""
    update_id = update.update_id if isinstance(update, Update) else None
    logger.error(
        "Unhandled exception processing update_id=%s: %s",
        update_id,
        context.error,
        exc_info=context.error,
    )
    if isinstance(update, Update) and update.callback_query is not None:
        user_data = getattr(context, "user_data", None)
        lang = user_data.get("lang", "en") if isinstance(user_data, dict) else "en"
        try:
            await update.callback_query.answer(
                text=t(lang, "error_try_again"), show_alert=False
            )
        except Exception:
            pass


def _build_telegram_request(pool_size: int = _TELEGRAM_POOL_SIZE) -> HTTPXRequest:
    """Build a cPanel-tuned HTTPXRequest with HTTP/2 multiplexing & extended keep-alive."""
    return HTTPXRequest(
        connection_pool_size=pool_size,
        connect_timeout=5.0,
        read_timeout=10.0,
        write_timeout=10.0,
        pool_timeout=5.0,
        http_version=_HTTP_VERSION,
        httpx_kwargs={
            "limits": httpx.Limits(
                max_connections=pool_size,
                max_keepalive_connections=pool_size,
                keepalive_expiry=_TELEGRAM_KEEPALIVE_EXPIRY_SECONDS,
            )
        },
    )


def build_application(
    settings: Settings | None = None,
    db: Database | None = None,
    enable_polling: bool = False,
) -> Application:
    """Build a python-telegram-bot `Application` (webhook mode by default)."""
    resolved_settings = settings or load_settings()
    if not resolved_settings.bot_token:
        raise ValueError("BOT_TOKEN must be configured before starting the bot.")

    resolved_db = db or Database(resolved_settings.database_path)
    resolved_db.initialize()

    request = _build_telegram_request(_TELEGRAM_POOL_SIZE)
    builder = (
        Application.builder()
        .token(resolved_settings.bot_token)
        .request(request)
        .concurrent_updates(_CONCURRENT_UPDATES)
    )
    if not enable_polling:
        builder = builder.updater(None).get_updates_request(_build_telegram_request(1))
    app = builder.build()

    app.bot_data["settings"] = resolved_settings
    app.bot_data["db"] = resolved_db
    app.bot_data["proxy_service"] = ProxyService(resolved_db)
    app.bot_data["config_service"] = ConfigService(resolved_db)
    app.bot_data["user_service"] = UserService(resolved_db)

    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("lang", language_command))

    app.add_handler(
        CallbackQueryHandler(main_menu_callback, pattern=r"^menu:(main|new_main)$")
    )
    app.add_handler(
        CallbackQueryHandler(mtproto_menu_callback, pattern=r"^menu:mtproto$")
    )
    app.add_handler(CallbackQueryHandler(v2ray_menu_callback, pattern=r"^menu:v2ray$"))
    app.add_handler(
        CallbackQueryHandler(status_callback, pattern=r"^menu:status(:refresh)?$")
    )
    app.add_handler(CallbackQueryHandler(help_callback, pattern=r"^menu:help$"))
    app.add_handler(
        CallbackQueryHandler(language_menu_callback, pattern=r"^menu:lang$")
    )
    app.add_handler(
        CallbackQueryHandler(language_select_callback, pattern=r"^lang:(en|fa)$")
    )
    app.add_handler(
        CallbackQueryHandler(check_membership_callback, pattern=r"^check:membership$")
    )

    app.add_handler(
        CallbackQueryHandler(mtproto_action_callback, pattern=r"^mtproto:")
    )
    app.add_handler(CallbackQueryHandler(v2ray_action_callback, pattern=r"^v2ray:"))
    app.add_handler(CallbackQueryHandler(vpn_app_callback, pattern=r"^vpn:"))
    app.add_handler(CallbackQueryHandler(stale_callback_handler))
    app.add_error_handler(_error_handler)

    return app


def _run_local_polling() -> int:
    """Start long polling for local development testing only."""
    cfg = load_settings()
    configure_logging(cfg)
    if not cfg.bot_token:
        print(
            "BOT_TOKEN is not set. Create .env from .env.example and set "
            "BOT_TOKEN=<token from @BotFather>, then re-run: python -m bot.main"
        )
        return 1

    logger.info(
        "Starting local development polling (production cPanel uses passenger_wsgi.py webhooks)..."
    )
    app = build_application(settings=cfg, enable_polling=True)
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling(
        allowed_updates=["message", "callback_query"],
        drop_pending_updates=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_run_local_polling())
