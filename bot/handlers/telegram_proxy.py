from __future__ import annotations

import html
import math

from telegram import Update
from telegram.ext import ContextTypes

from bot.i18n import bidi_ltr, country_flag, localize_proxy_type, t
from bot.keyboards.menus import (
    mtproto_list_keyboard,
    mtproto_menu_keyboard,
    mtproto_result_keyboard,
    mtproto_single_proxy_keyboard,
)
from bot.navigation import (
    edit_or_send_menu,
    enforce_channel_membership,
    enforce_rate_limit,
    get_services,
    get_user_lang,
    safe_answer_callback,
)
from database.models import ProxyConfigRecord
from services.proxy_service import ProxyService

_VALID_ACTIONS = frozenset({"random", "top10", "stable", "fast", "faketls"})
_PAGE_SIZE = 5


def build_mtproto_menu_text(lang: str) -> str:
    """Render localized MTProto menu description."""
    return t(lang, "mtproto_menu_text")


def _parse_mtproto_callback(data: str) -> tuple[str, int]:
    """Parse `mtproto:<action>` or `mtproto:<action>:p<N>` into `(action, page)`."""
    parts = data.split(":")
    action = parts[1].strip().lower() if len(parts) > 1 else ""
    page = 1
    if len(parts) > 2 and parts[2].startswith("p"):
        try:
            page = max(1, int(parts[2][1:]))
        except ValueError:
            page = 1
    return action, page


def _format_single_proxy_card(
    title: str, proxy: ProxyConfigRecord, lang: str
) -> str:
    flag = country_flag(proxy.country)
    cc = (proxy.country or "").strip().upper()
    country_text = f"{flag} {bidi_ltr(cc)}" if cc else f"{flag} {t(lang, 'mtproto_na')}"
    ptype = localize_proxy_type(proxy.proxy_type, lang)
    ping = bidi_ltr(f"{proxy.rtt_ms}ms") if proxy.rtt_ms is not None else t(lang, "mtproto_na")
    if proxy.uptime is not None:
        pct = int(round(proxy.uptime * 100)) if proxy.uptime <= 1.0 else int(round(proxy.uptime))
        uptime = bidi_ltr(f"{pct}%")
    else:
        uptime = t(lang, "mtproto_na")

    return t(
        lang,
        "mtproto_single_card",
        title=html.escape(title),
        country=html.escape(country_text),
        ptype=html.escape(ptype),
        ping=html.escape(ping),
        uptime=html.escape(uptime),
    )


async def mtproto_menu_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Render the Telegram Proxy submenu."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=build_mtproto_menu_text(lang),
        reply_markup=mtproto_menu_keyboard(lang),
        answer_callback=True,
    )


async def mtproto_action_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Deliver 1-tap MTProto proxy connect buttons for the selected category."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return

    query = update.callback_query
    if query is None or not query.data:
        return
    lang = get_user_lang(update, context)
    action, page = _parse_mtproto_callback(query.data)
    if action not in _VALID_ACTIONS:
        await safe_answer_callback(
            query, t(lang, "mtproto_unknown"), show_alert=True
        )
        return

    proxy_service: ProxyService = get_services(context)["proxy_service"]
    title = t(lang, f"mtproto_title_{action}")

    if action == "random":
        proxy = proxy_service.get_random_proxy("resilient")
        if proxy is None:
            text = f"<b>{html.escape(title)}</b>\n\n{t(lang, 'mtproto_empty')}"
            await edit_or_send_menu(
                update=update,
                context=context,
                text=text,
                reply_markup=mtproto_result_keyboard(action, lang),
                answer_callback=True,
            )
            return

        text = _format_single_proxy_card(title, proxy, lang)
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=mtproto_single_proxy_keyboard(proxy, lang),
            answer_callback=True,
            unchanged_toast=t(lang, "already_up_to_date"),
        )
        return

    if action == "top10":
        proxies = proxy_service.get_top_proxies(limit=10)
    elif action == "fast":
        proxies = proxy_service.get_proxies_by_category(
            "fast", limit=10, randomized=False
        )
    elif action == "stable":
        proxies = proxy_service.get_proxies_by_category(
            "stable", limit=10, randomized=True
        )
    else:
        proxies = proxy_service.get_proxies_by_category(
            "faketls", limit=10, randomized=True
        )

    if not proxies:
        text = f"<b>{html.escape(title)}</b>\n\n{t(lang, 'mtproto_empty')}"
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=mtproto_result_keyboard(action, lang),
            answer_callback=True,
        )
        return

    total_pages = max(1, math.ceil(len(proxies) / _PAGE_SIZE))
    safe_page = min(page, total_pages)
    start_idx = (safe_page - 1) * _PAGE_SIZE
    page_items = proxies[start_idx : start_idx + _PAGE_SIZE]

    text = t(
        lang,
        "mtproto_list_header",
        title=html.escape(title),
        page=safe_page,
        total_pages=total_pages,
        total=len(proxies),
    )
    await edit_or_send_menu(
        update=update,
        context=context,
        text=text,
        reply_markup=mtproto_list_keyboard(
            action=action,
            proxies=page_items,
            page=safe_page,
            total_pages=total_pages,
            start_index=start_idx + 1,
            lang=lang,
        ),
        answer_callback=True,
        unchanged_toast=t(lang, "already_up_to_date"),
    )
