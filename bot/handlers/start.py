from __future__ import annotations

import html

from telegram import Update
from telegram.ext import ContextTypes

from bot.i18n import LANGUAGE_PROMPT_TEXT, format_relative_time, t
from bot.keyboards.menus import (
    channel_join_keyboard,
    language_select_keyboard,
    main_menu_keyboard,
)
from bot.navigation import (
    edit_or_send_menu,
    enforce_channel_membership,
    enforce_rate_limit,
    get_saved_user_lang,
    get_services,
    get_user_lang,
    is_channel_member,
    safe_answer_callback,
    set_cached_user_lang,
)
from services.config_service import ConfigService
from services.proxy_service import ProxyService
from services.user_service import UserService


def build_main_menu_text(
    lang: str,
    proxy_service: ProxyService | None = None,
    config_service: ConfigService | None = None,
) -> str:
    """Render localized main menu with live cached proxy/config counts and freshness."""
    mt_count = 0
    v2_count = 0
    latest_ts: str | None = None

    if proxy_service is not None:
        mt_status, mt_count, _ = proxy_service.get_status_snapshot()
        if mt_status and mt_status.last_successful_update:
            latest_ts = mt_status.last_successful_update
    if config_service is not None:
        v2_status, v2_count, _ = config_service.get_status_snapshot()
        if v2_status and v2_status.last_successful_update:
            if latest_ts is None or v2_status.last_successful_update > latest_ts:
                latest_ts = v2_status.last_successful_update

    updated_label = format_relative_time(latest_ts, lang)
    return t(
        lang,
        "main_menu_text",
        mt_count=mt_count,
        v2_count=v2_count,
        updated=html.escape(updated_label),
    )


def _main_menu_text_for_context(lang: str, context: ContextTypes.DEFAULT_TYPE) -> str:
    services = get_services(context)
    return build_main_menu_text(
        lang,
        proxy_service=services.get("proxy_service"),
        config_service=services.get("config_service"),
    )


async def start_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `/start`: check channel membership first, then language & main menu."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context, force_refresh=True):
        return

    saved_lang = get_saved_user_lang(update, context)
    if saved_lang is None:
        await edit_or_send_menu(
            update=update,
            context=context,
            text=LANGUAGE_PROMPT_TEXT,
            reply_markup=language_select_keyboard(),
        )
        return

    await edit_or_send_menu(
        update=update,
        context=context,
        text=_main_menu_text_for_context(saved_lang, context),
        reply_markup=main_menu_keyboard(saved_lang),
    )


async def main_menu_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `menu:main` (in-place) and `menu:new_main` (fresh bottom menu)."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    query = update.callback_query
    lang = get_user_lang(update, context)
    force_new = query is not None and query.data == "menu:new_main"
    await edit_or_send_menu(
        update=update,
        context=context,
        text=_main_menu_text_for_context(lang, context),
        reply_markup=main_menu_keyboard(lang),
        force_new=force_new,
        answer_callback=True,
    )


async def language_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `/lang` command to switch between English and Persian."""
    if not await enforce_rate_limit(update, context):
        return
    saved_lang = get_saved_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=LANGUAGE_PROMPT_TEXT,
        reply_markup=language_select_keyboard(
            current_lang=saved_lang, show_back=(saved_lang is not None)
        ),
    )


async def language_menu_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `menu:lang` callback to display the language selector."""
    if not await enforce_rate_limit(update, context):
        return
    saved_lang = get_saved_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=LANGUAGE_PROMPT_TEXT,
        reply_markup=language_select_keyboard(
            current_lang=saved_lang, show_back=(saved_lang is not None)
        ),
        answer_callback=True,
    )


async def language_select_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Persist chosen language (`lang:en` / `lang:fa`), then check channel join."""
    if not await enforce_rate_limit(update, context):
        return

    query = update.callback_query
    user = update.effective_user
    if query is None or not query.data or user is None:
        return

    chosen = query.data.split(":", 1)[1].strip().lower()
    if chosen not in {"en", "fa"}:
        lang = get_user_lang(update, context)
        await safe_answer_callback(query, t(lang, "unsupported_lang"), show_alert=True)
        return

    user_service: UserService = get_services(context)["user_service"]
    user_service.set_user_language(user.id, chosen)
    set_cached_user_lang(context, user.id, chosen)

    if not await is_channel_member(update, context):
        channel = get_services(context)["settings"].required_channel
        await edit_or_send_menu(
            update=update,
            context=context,
            text=t(chosen, "channel_join_required", channel=html.escape(channel)),
            reply_markup=channel_join_keyboard(channel, chosen),
            answer_callback=True,
            answer_text=t(chosen, "lang_saved"),
        )
        return

    await edit_or_send_menu(
        update=update,
        context=context,
        text=_main_menu_text_for_context(chosen, context),
        reply_markup=main_menu_keyboard(chosen),
        answer_callback=True,
        answer_text=t(chosen, "lang_saved"),
    )


async def check_membership_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle `check:membership` when user taps Verify after joining the channel."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(
        update, context, alert_if_unjoined=True, force_refresh=True
    ):
        return

    saved_lang = get_saved_user_lang(update, context)
    if saved_lang is None:
        await edit_or_send_menu(
            update=update,
            context=context,
            text=LANGUAGE_PROMPT_TEXT,
            reply_markup=language_select_keyboard(),
            answer_callback=True,
            answer_text=t("en", "channel_joined_ok"),
        )
        return

    await edit_or_send_menu(
        update=update,
        context=context,
        text=_main_menu_text_for_context(saved_lang, context),
        reply_markup=main_menu_keyboard(saved_lang),
        answer_callback=True,
        answer_text=t(saved_lang, "channel_joined_ok"),
    )


async def stale_callback_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Catch-all for unrecognized/legacy callback buttons so buttons never hang."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=_main_menu_text_for_context(lang, context),
        reply_markup=main_menu_keyboard(lang),
        answer_callback=True,
        answer_text=t(lang, "stale_button_refreshed"),
    )
