from __future__ import annotations

import html

from telegram import Update
from telegram.ext import ContextTypes

from bot.i18n import t
from bot.keyboards.menus import VPN_APPS, download_vpn_keyboard, vpn_app_detail_keyboard
from bot.navigation import (
    edit_or_send_menu,
    enforce_channel_membership,
    enforce_rate_limit,
    get_user_lang,
    safe_answer_callback,
)

_VPN_APPS = VPN_APPS


def build_help_text(lang: str = "en") -> str:
    """Render localized Guide & VPN Apps screen with expandable instructions."""
    return t(lang, "help_text")


async def help_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `/help` command by showing Guide & direct VPN download links."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=build_help_text(lang),
        reply_markup=download_vpn_keyboard(lang),
    )


async def help_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `menu:help` callback by showing Guide & direct VPN download links."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=build_help_text(lang),
        reply_markup=download_vpn_keyboard(lang),
        answer_callback=True,
    )


async def vpn_app_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Backward-compatible handler for legacy `vpn:<app>` callback buttons."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return

    query = update.callback_query
    if query is None or not query.data:
        return
    lang = get_user_lang(update, context)
    key = query.data.split(":", 1)[1].strip().lower() if ":" in query.data else ""
    app_info = _VPN_APPS.get(key)
    if app_info is None:
        await safe_answer_callback(query, t(lang, "vpn_unknown"), show_alert=True)
        return

    name, url = app_info
    text = t(
        lang,
        "vpn_download_text",
        name=html.escape(name),
        url=html.escape(url),
    )
    await edit_or_send_menu(
        update=update,
        context=context,
        text=text,
        reply_markup=vpn_app_detail_keyboard(name, url, lang),
        answer_callback=True,
    )
