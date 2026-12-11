from __future__ import annotations

import html

from telegram import Update
from telegram.ext import ContextTypes

from bot.i18n import format_relative_time, localize_category, localize_status, t
from bot.keyboards.menus import back_to_main_keyboard
from bot.navigation import (
    edit_or_send_menu,
    enforce_channel_membership,
    enforce_rate_limit,
    get_services,
    get_user_lang,
)
from database.models import SourceStatusRecord
from services.config_service import ConfigService
from services.proxy_service import ProxyService


def _format_source_block(
    label: str,
    status_rec: SourceStatusRecord | None,
    unique_count: int,
    by_cat: dict[str, int],
    lang: str,
) -> str:
    if status_rec is None:
        return (
            f"<b>{html.escape(label)}</b>\n"
            f"<blockquote>"
            f"{t(lang, 'status_state')}: <b>{localize_status('pending', lang)}</b>\n"
            f"{t(lang, 'status_available')}: <b>0</b>"
            f"</blockquote>"
        )

    status_badge = localize_status(status_rec.status, lang)
    last_ok = html.escape(format_relative_time(status_rec.last_successful_update, lang))
    last_chk = html.escape(format_relative_time(status_rec.last_checked, lang))
    card_lines = [
        f"{t(lang, 'status_state')}: <b>{status_badge}</b>",
        f"{t(lang, 'status_available')}: <b>{unique_count}</b>",
        f"{t(lang, 'status_last_ok')}: <code>{last_ok}</code>  ·  {t(lang, 'status_last_chk')}: <code>{last_chk}</code>",
    ]
    if status_rec.status == "error":
        card_lines.append(f"⚠️ <i>{t(lang, 'status_note_delayed')}</i>")
    elif status_rec.status == "partial":
        card_lines.append(f"⚠️ <i>{t(lang, 'status_note_partial')}</i>")

    card_body = "\n".join(card_lines)
    sections = [
        f"<b>{html.escape(label)}</b>",
        f"<blockquote>{card_body}</blockquote>",
    ]
    if by_cat:
        cat_lines = [
            f"• {html.escape(localize_category(k, lang))}: <b>{v}</b>"
            for k, v in sorted(by_cat.items())
        ]
        sections.append(
            f"<blockquote expandable><b>{t(lang, 'status_categories')}</b>\n"
            + "\n".join(cat_lines)
            + "</blockquote>"
        )
    return "\n".join(sections)


def build_status_text(
    proxy_service: ProxyService,
    config_service: ConfigService,
    lang: str = "en",
    force_refresh: bool = False,
) -> str:
    """Render localized update status overview using single-pass snapshots."""
    mt_status, mt_unique, mt_cats = proxy_service.get_status_snapshot(
        force_refresh=force_refresh
    )
    v2_status, v2_unique, v2_cats = config_service.get_status_snapshot(
        force_refresh=force_refresh
    )
    mt_block = _format_source_block(
        t(lang, "status_mtproto"),
        mt_status,
        mt_unique,
        mt_cats,
        lang,
    )
    v2_block = _format_source_block(
        t(lang, "status_v2ray"),
        v2_status,
        v2_unique,
        v2_cats,
        lang,
    )
    return f"<b>{html.escape(t(lang, 'status_title'))}</b>\n\n{mt_block}\n\n{v2_block}"


async def status_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `/status` command."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    services = get_services(context)
    text = build_status_text(
        services["proxy_service"], services["config_service"], lang
    )
    await edit_or_send_menu(
        update=update,
        context=context,
        text=text,
        reply_markup=back_to_main_keyboard(lang, "menu:status:refresh"),
    )


async def status_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `menu:status` (cached) and `menu:status:refresh` (live DB refresh)."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    query = update.callback_query
    is_explicit_refresh = query is not None and query.data == "menu:status:refresh"
    lang = get_user_lang(update, context)
    services = get_services(context)
    text = build_status_text(
        services["proxy_service"],
        services["config_service"],
        lang,
        force_refresh=is_explicit_refresh,
    )
    await edit_or_send_menu(
        update=update,
        context=context,
        text=text,
        reply_markup=back_to_main_keyboard(lang, "menu:status:refresh"),
        answer_callback=True,
        unchanged_toast=t(lang, "already_up_to_date"),
    )
