from __future__ import annotations

import asyncio
import html
import logging
import time
from typing import Any

from telegram import CallbackQuery, InlineKeyboardMarkup, LinkPreviewOptions, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from bot.i18n import CHANNEL_JOIN_BILINGUAL_TEXT, normalize_lang, t
from bot.keyboards.menus import channel_join_keyboard
from config import Settings
from services.user_service import UserService

logger = logging.getLogger("proxy_hub.bot")

MEMBERSHIP_CACHE_TTL_SECONDS = 900.0
_MAX_CACHE_ENTRIES = 2000
_NO_LINK_PREVIEW = LinkPreviewOptions(is_disabled=True)


def get_services(context: ContextTypes.DEFAULT_TYPE) -> dict[str, Any]:
    """Retrieve shared services stored on `application.bot_data`."""
    return context.application.bot_data


def set_cached_user_lang(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, lang: str | None
) -> None:
    """Cache the user's saved language in RAM (`bot_data` and `user_data`)."""
    bot_data = get_services(context)
    lang_cache: dict[int, str | None] = bot_data.setdefault("lang_cache", {})
    if len(lang_cache) >= _MAX_CACHE_ENTRIES:
        lang_cache.clear()
    lang_cache[user_id] = lang
    user_data = getattr(context, "user_data", None)
    if isinstance(user_data, dict):
        user_data["lang"] = normalize_lang(lang)
        user_data["saved_lang"] = lang


def get_saved_user_lang(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str | None:
    """Return user's saved language (`'en'`, `'fa'`, or `None` if unset), using RAM cache first."""
    user = update.effective_user
    if user is None:
        return None
    bot_data = get_services(context)
    lang_cache: dict[int, str | None] = bot_data.setdefault("lang_cache", {})
    if user.id in lang_cache:
        return lang_cache[user.id]
    user_service: UserService = bot_data["user_service"]
    saved = user_service.get_user_language(user.id)
    set_cached_user_lang(context, user.id, saved)
    return saved


def get_user_lang(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Return the user's saved language ('en' or 'fa'), defaulting to 'en'."""
    return normalize_lang(get_saved_user_lang(update, context))


async def safe_answer_callback(
    query: CallbackQuery | None,
    text: str | None = None,
    show_alert: bool = False,
) -> None:
    """Acknowledge a callback query promptly, ignoring expired-query BadRequest."""
    if query is None:
        return
    try:
        await query.answer(text=text, show_alert=show_alert)
    except BadRequest as exc:
        logger.debug("Callback answer ignored: %s", exc)
    except TelegramError as exc:
        logger.warning("Failed to answer callback query: %s", exc)


async def enforce_rate_limit(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Touch user and enforce per-user rate limit; notify politely if exceeded."""
    user = update.effective_user
    if user is None:
        return True

    data = get_services(context)
    user_service: UserService = data["user_service"]
    settings: Settings = data["settings"]

    allowed, retry_after, saved_lang = user_service.record_activity_and_check_rate_limit(
        telegram_id=user.id,
        username=user.username,
        max_requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
    set_cached_user_lang(context, user.id, saved_lang)
    if allowed:
        return True

    lang = normalize_lang(saved_lang)
    notice = t(lang, "rate_limit", seconds=retry_after)
    if update.callback_query is not None:
        await safe_answer_callback(
            update.callback_query, text=notice, show_alert=True
        )
    elif update.effective_message is not None:
        try:
            await update.effective_message.reply_text(notice)
        except TelegramError as exc:
            logger.warning("Failed to send rate-limit notice: %s", exc)
    return False


async def edit_or_send_menu(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: InlineKeyboardMarkup,
    force_new: bool = False,
    answer_callback: bool = False,
    answer_text: str | None = None,
    answer_alert: bool = False,
    unchanged_toast: str | None = None,
    cleanup_previous: bool = True,
) -> bool:
    """Edit the tapped inline menu in place, or send a fresh menu and retire the old one.

    Returns True if the message was updated/sent, False if Telegram reported unmodified.
    """
    user = update.effective_user
    chat = update.effective_chat

    def _get_prev_menu_ref() -> tuple[int, int] | None:
        if user is None:
            return None
        bot_data = get_services(context)
        menu_cache: dict[int, tuple[int, int]] = bot_data.setdefault(
            "menu_msg_cache", {}
        )
        if user.id in menu_cache:
            return menu_cache[user.id]
        user_service: UserService = bot_data["user_service"]
        ref = user_service.get_menu_message(user.id)
        if ref is not None:
            menu_cache[user.id] = ref
        return ref

    def _persist_menu_ref(chat_id: int, message_id: int) -> None:
        if user is None:
            return
        bot_data = get_services(context)
        menu_cache: dict[int, tuple[int, int]] = bot_data.setdefault(
            "menu_msg_cache", {}
        )
        ref = (chat_id, message_id)
        if menu_cache.get(user.id) == ref:
            return
        if len(menu_cache) >= _MAX_CACHE_ENTRIES:
            menu_cache.clear()
        menu_cache[user.id] = ref
        user_service: UserService = bot_data["user_service"]
        user_service.set_menu_message(user.id, chat_id, message_id)

    def _content_signature() -> int:
        return hash((text, reply_markup.to_json()))

    def _get_content_cache() -> dict[tuple[int, int], int]:
        cache: dict[tuple[int, int], int] = get_services(context).setdefault(
            "menu_content_hash", {}
        )
        if len(cache) >= _MAX_CACHE_ENTRIES:
            cache.clear()
        return cache

    def _record_content_hash(chat_id: int, message_id: int, sig: int) -> None:
        _get_content_cache()[(chat_id, message_id)] = sig

    async def _retire_previous_menu(
        prev_ref: tuple[int, int] | None, new_ref: tuple[int, int] | None = None
    ) -> None:
        if not cleanup_previous or prev_ref is None or prev_ref == new_ref:
            return
        old_chat_id, old_msg_id = prev_ref
        _get_content_cache().pop(prev_ref, None)
        try:
            await context.bot.delete_message(chat_id=old_chat_id, message_id=old_msg_id)
        except TelegramError:
            edit_markup = getattr(context.bot, "edit_message_reply_markup", None)
            if callable(edit_markup):
                try:
                    await edit_markup(
                        chat_id=old_chat_id,
                        message_id=old_msg_id,
                        reply_markup=None,
                    )
                except TelegramError:
                    pass

    content_sig = _content_signature()

    # Fast-path: if editing in-place and exact rendered content is already on screen,
    # skip the redundant editMessageText round trip completely and emit the toast in 1 RTT.
    if update.callback_query is not None and not force_new:
        query = update.callback_query
        msg = query.message
        if msg is not None:
            ref = (msg.chat_id, msg.message_id)
            if _get_content_cache().get(ref) == content_sig:
                _persist_menu_ref(*ref)
                if answer_callback:
                    await safe_answer_callback(
                        query,
                        text=unchanged_toast if unchanged_toast is not None else answer_text,
                        show_alert=answer_alert,
                    )
                return False

    async def _render_menu() -> bool:
        if chat is None:
            return False
        if update.callback_query is not None and not force_new:
            query = update.callback_query
            msg = query.message
            try:
                await query.edit_message_text(
                    text=text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                    link_preview_options=_NO_LINK_PREVIEW,
                )
                if msg is not None:
                    _persist_menu_ref(msg.chat_id, msg.message_id)
                    _record_content_hash(msg.chat_id, msg.message_id, content_sig)
                return True
            except BadRequest as exc:
                if "message is not modified" in str(exc).lower():
                    if msg is not None:
                        _persist_menu_ref(msg.chat_id, msg.message_id)
                        _record_content_hash(msg.chat_id, msg.message_id, content_sig)
                    return False
                logger.warning("Could not edit menu message (%s); sending fresh menu", exc)
            except TelegramError as exc:
                logger.warning("Telegram error editing menu (%s); sending fresh menu", exc)

        prev_ref = _get_prev_menu_ref()
        send_coro = context.bot.send_message(
            chat_id=chat.id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
            link_preview_options=_NO_LINK_PREVIEW,
        )
        if cleanup_previous and prev_ref is not None:
            sent, _ = await asyncio.gather(
                send_coro,
                _retire_previous_menu(prev_ref),
            )
        else:
            sent = await send_coro
        new_ref = (sent.chat_id, sent.message_id)
        _persist_menu_ref(*new_ref)
        _record_content_hash(*new_ref, content_sig)
        return True

    if answer_callback and update.callback_query is not None:
        # Always run answerCallbackQuery + edit/send in parallel (1 single RTT, instant spinner clear).
        # Unchanged-content taps already hit the hash fast-path above in 1 RTT without editMessageText.
        _, modified = await asyncio.gather(
            safe_answer_callback(
                update.callback_query, text=answer_text, show_alert=answer_alert
            ),
            _render_menu(),
        )
        return modified

    return await _render_menu()


async def is_channel_member(
    update: Update, context: ContextTypes.DEFAULT_TYPE, force_refresh: bool = False
) -> bool:
    """Verify whether the effective user is a member of `settings.required_channel`.

    Uses L1 RAM cache + L2 SQLite persistent cache (survives Passenger restarts),
    bypassing both when `force_refresh=True`.
    """
    bot_data = get_services(context)
    settings: Settings = bot_data["settings"]
    channel = settings.required_channel
    if not channel:
        return True
    user = update.effective_user
    if user is None:
        return False

    user_service: UserService = bot_data["user_service"]
    cache: dict[tuple[str, int], float] = bot_data.setdefault("membership_cache", {})
    key = (channel.lower(), user.id)
    now = time.monotonic()

    if not force_refresh:
        if cache.get(key, 0.0) > now:
            return True
        if user_service.is_channel_verified_recently(
            user.id, channel, MEMBERSHIP_CACHE_TTL_SECONDS
        ):
            cache[key] = now + MEMBERSHIP_CACHE_TTL_SECONDS
            return True

    try:
        member = await context.bot.get_chat_member(chat_id=channel, user_id=user.id)
    except TelegramError as exc:
        cache.pop(key, None)
        user_service.clear_channel_verified(user.id)
        logger.warning(
            "Could not check membership in %s (ensure bot is channel admin): %s",
            channel,
            exc,
        )
        return False

    status = str(getattr(member, "status", "")).lower()
    joined = status in {"creator", "administrator", "member"} or (
        status == "restricted" and bool(getattr(member, "is_member", False))
    )
    if joined:
        if len(cache) >= _MAX_CACHE_ENTRIES:
            expired = [k for k, exp in cache.items() if exp <= now]
            for k in expired:
                cache.pop(k, None)
            if len(cache) >= _MAX_CACHE_ENTRIES:
                cache.clear()
        cache[key] = now + MEMBERSHIP_CACHE_TTL_SECONDS
        user_service.set_channel_verified(user.id, channel)
        return True

    cache.pop(key, None)
    user_service.clear_channel_verified(user.id)
    return False


async def enforce_channel_membership(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    alert_if_unjoined: bool = False,
    force_refresh: bool = False,
) -> bool:
    """Require channel membership before proceeding; prompt user to join if missing."""
    if await is_channel_member(update, context, force_refresh=force_refresh):
        return True

    channel = get_services(context)["settings"].required_channel
    saved_lang = get_saved_user_lang(update, context)
    lang = normalize_lang(saved_lang)

    alert_text = (
        t(lang, "channel_not_joined_alert", channel=channel)
        if (update.callback_query is not None and alert_if_unjoined)
        else None
    )

    prompt_text = (
        CHANNEL_JOIN_BILINGUAL_TEXT.format(channel=html.escape(channel))
        if saved_lang is None
        else t(lang, "channel_join_required", channel=html.escape(channel))
    )

    await edit_or_send_menu(
        update=update,
        context=context,
        text=prompt_text,
        reply_markup=channel_join_keyboard(channel, lang),
        answer_callback=(update.callback_query is not None),
        answer_text=alert_text,
        answer_alert=alert_if_unjoined,
    )
    return False
