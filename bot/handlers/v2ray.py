from __future__ import annotations

import asyncio
import html
import io

from telegram import InputFile, Update
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from bot.i18n import bidi_ltr, country_flag, t
from bot.keyboards.menus import (
    MAX_COPY_TEXT_LEN,
    format_protocol_label,
    v2ray_category_keyboard,
    v2ray_delivery_keyboard,
    v2ray_menu_keyboard,
    v2ray_protocol_actions_keyboard,
    v2ray_protocols_keyboard,
    v2ray_single_config_keyboard,
    v2ray_sub_keyboard,
)
from bot.navigation import (
    edit_or_send_menu,
    enforce_channel_membership,
    enforce_rate_limit,
    get_services,
    get_user_lang,
    safe_answer_callback,
)
from database.models import V2RayConfigRecord
from services.config_service import ConfigService

_VALID_CATEGORIES = frozenset({"verified", "fast", "secure", "top100"})
_ALLOWED_PROTOCOLS = frozenset(
    {"vless", "vmess", "trojan", "shadowsocks", "hysteria2", "tuic"}
)


def build_v2ray_menu_text(lang: str) -> str:
    """Render localized V2Ray menu description."""
    return t(lang, "v2ray_menu_text")


async def _send_upload_action(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int
) -> None:
    send_action = getattr(context.bot, "send_chat_action", None)
    if callable(send_action):
        try:
            await send_action(chat_id=chat_id, action=ChatAction.UPLOAD_DOCUMENT)
        except TelegramError:
            pass


async def _deliver_single_config(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    config: V2RayConfigRecord,
    label: str,
    lang: str,
    another_callback: str,
    file_callback: str,
    back_callback: str,
    file_back_callback: str,
) -> None:
    """Render single V2Ray config in-place (with 1-tap Copy when <=256 chars), or `.txt` if huge."""
    chat = update.effective_chat
    if chat is None:
        return

    uri = config.configuration_uri
    safe_label = html.escape(label)
    safe_proto = html.escape(format_protocol_label(config.protocol))
    country_badge = (
        f" · {country_flag(config.country)} {bidi_ltr(html.escape(config.country.upper()))}"
        if config.country
        else ""
    )

    can_copy_btn = 1 <= len(uri) <= MAX_COPY_TEXT_LEN
    hint = t(lang, "v2ray_single_hint_copy" if can_copy_btn else "v2ray_single_hint")
    msg = t(
        lang,
        "v2ray_single_card",
        label=safe_label,
        proto=safe_proto,
        country=country_badge,
        uri=html.escape(uri),
        hint=hint,
    )

    if len(msg) <= 4096:
        reply_markup = v2ray_single_config_keyboard(
            uri=uri,
            lang=lang,
            another_callback=another_callback,
            file_callback=file_callback,
            back_callback=back_callback,
        )
        tapped_doc = (
            getattr(getattr(update.callback_query, "message", None), "document", None)
            is not None
        )
        await edit_or_send_menu(
            update=update,
            context=context,
            text=msg,
            reply_markup=reply_markup,
            force_new=tapped_doc,
            answer_callback=True,
            unchanged_toast=t(lang, "already_up_to_date"),
        )
        return

    query = update.callback_query
    await asyncio.gather(
        safe_answer_callback(query, t(lang, "v2ray_sending_pack")),
        _send_upload_action(context, chat.id),
    )
    payload = io.BytesIO((uri + "\n").encode("utf-8"))
    await context.bot.send_document(
        chat_id=chat.id,
        document=InputFile(payload, filename=f"{config.category}_{config.protocol}.txt"),
        caption=t(
            lang,
            "v2ray_single_file_caption",
            title=label,
            proto=format_protocol_label(config.protocol),
        ),
        reply_markup=v2ray_delivery_keyboard(
            lang, another_callback, file_back_callback, is_pack=False
        ),
    )


async def _send_config_pack_document(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    configs: list[V2RayConfigRecord],
    filename: str,
    title: str,
    lang: str,
    another_callback: str,
    back_callback: str,
) -> None:
    chat = update.effective_chat
    if chat is None:
        return

    content = "\n".join(cfg.configuration_uri for cfg in configs) + "\n"
    payload = io.BytesIO(content.encode("utf-8"))
    await asyncio.gather(
        _send_upload_action(context, chat.id),
        context.bot.send_document(
            chat_id=chat.id,
            document=InputFile(payload, filename=filename),
            caption=t(lang, "v2ray_file_caption", title=title, count=len(configs)),
            reply_markup=v2ray_delivery_keyboard(lang, another_callback, back_callback),
        ),
    )


async def v2ray_menu_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Render the V2Ray main submenu."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return
    lang = get_user_lang(update, context)
    await edit_or_send_menu(
        update=update,
        context=context,
        text=build_v2ray_menu_text(lang),
        reply_markup=v2ray_menu_keyboard(lang),
        answer_callback=True,
    )


async def v2ray_action_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle V2Ray category, protocol, single-URI, pack, and subscription callbacks."""
    if not await enforce_rate_limit(update, context):
        return
    if not await enforce_channel_membership(update, context):
        return

    query = update.callback_query
    if query is None or not query.data:
        return

    lang = get_user_lang(update, context)
    parts = query.data.split(":", 2)
    action = parts[1] if len(parts) > 1 else ""
    arg = parts[2].strip().lower() if len(parts) > 2 else ""

    config_service: ConfigService = get_services(context)["config_service"]

    if action in ("cat", "new_cat"):
        if arg not in _VALID_CATEGORIES:
            await safe_answer_callback(
                query, t(lang, "v2ray_invalid_cat"), show_alert=True
            )
            return
        _, _, counts = config_service.get_status_snapshot()
        count = counts.get(arg, 0)
        body_key = "v2ray_cat_body" if count > 0 else "v2ray_cat_empty_body"
        text = t(
            lang,
            body_key,
            title=t(lang, f"v2ray_title_{arg}"),
            desc=t(lang, f"v2ray_desc_{arg}"),
            count=count,
        )
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=v2ray_category_keyboard(arg, lang, has_configs=(count > 0)),
            force_new=(action == "new_cat"),
            answer_callback=True,
        )
        return

    if action == "one":
        if arg not in _VALID_CATEGORIES:
            await safe_answer_callback(
                query, t(lang, "v2ray_invalid_cat"), show_alert=True
            )
            return
        cfg = config_service.get_random_config(category=arg)
        if cfg is None:
            await safe_answer_callback(
                query, t(lang, "v2ray_empty_cat"), show_alert=True
            )
            return
        await _deliver_single_config(
            update=update,
            context=context,
            config=cfg,
            label=t(lang, f"v2ray_title_{arg}"),
            lang=lang,
            another_callback=f"v2ray:one:{arg}",
            file_callback=f"v2ray:file:{arg}",
            back_callback=f"v2ray:cat:{arg}",
            file_back_callback=f"v2ray:new_cat:{arg}",
        )
        return

    if action == "file":
        if arg not in _VALID_CATEGORIES:
            await safe_answer_callback(
                query, t(lang, "v2ray_invalid_cat"), show_alert=True
            )
            return
        limit = 100 if arg == "top100" else 15
        randomized = arg != "top100"
        configs = config_service.get_configs_by_category(
            category=arg, limit=limit, randomized=randomized
        )
        if not configs:
            await safe_answer_callback(
                query, t(lang, "v2ray_empty_cat"), show_alert=True
            )
            return
        await asyncio.gather(
            safe_answer_callback(query, t(lang, "v2ray_sending_pack")),
            _send_config_pack_document(
                update,
                context,
                configs,
                filename=f"proxy_hub_{arg}.txt",
                title=t(lang, f"v2ray_title_{arg}"),
                lang=lang,
                another_callback=f"v2ray:file:{arg}",
                back_callback=f"v2ray:new_cat:{arg}",
            ),
        )
        return

    if action == "protocols":
        protocols = config_service.get_available_protocols(category="verified")
        text = t(lang, "v2ray_protocols_body" if protocols else "v2ray_protocols_empty")
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=v2ray_protocols_keyboard(protocols, lang),
            answer_callback=True,
        )
        return

    if action in ("proto", "new_proto"):
        if arg not in _ALLOWED_PROTOCOLS:
            await safe_answer_callback(
                query, t(lang, "v2ray_unsupported_proto"), show_alert=True
            )
            return
        available = dict(config_service.get_available_protocols(category="verified"))
        count = available.get(arg, 0)
        if count <= 0:
            await safe_answer_callback(
                query, t(lang, "v2ray_empty_proto"), show_alert=True
            )
            return
        label = html.escape(format_protocol_label(arg))
        text = t(
            lang,
            "v2ray_proto_body",
            label=label,
            count=count,
        )
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=v2ray_protocol_actions_keyboard(arg, lang),
            force_new=(action == "new_proto"),
            answer_callback=True,
        )
        return

    if action == "proto_one":
        if arg not in _ALLOWED_PROTOCOLS:
            await safe_answer_callback(
                query, t(lang, "v2ray_unsupported_proto"), show_alert=True
            )
            return
        cfg = config_service.get_random_config(category="verified", protocol=arg)
        if cfg is None:
            await safe_answer_callback(
                query, t(lang, "v2ray_empty_proto"), show_alert=True
            )
            return
        label = t(lang, "v2ray_verified_proto", label=format_protocol_label(arg))
        await _deliver_single_config(
            update=update,
            context=context,
            config=cfg,
            label=label,
            lang=lang,
            another_callback=f"v2ray:proto_one:{arg}",
            file_callback=f"v2ray:proto_file:{arg}",
            back_callback=f"v2ray:proto:{arg}",
            file_back_callback=f"v2ray:new_proto:{arg}",
        )
        return

    if action == "proto_file":
        if arg not in _ALLOWED_PROTOCOLS:
            await safe_answer_callback(
                query, t(lang, "v2ray_unsupported_proto"), show_alert=True
            )
            return
        configs = config_service.get_configs_by_category(
            category="verified", limit=15, protocol=arg, randomized=True
        )
        if not configs:
            await safe_answer_callback(
                query, t(lang, "v2ray_empty_proto"), show_alert=True
            )
            return
        title = t(lang, "v2ray_verified_proto", label=format_protocol_label(arg))
        await asyncio.gather(
            safe_answer_callback(query, t(lang, "v2ray_sending_pack")),
            _send_config_pack_document(
                update,
                context,
                configs,
                filename=f"proxy_hub_{arg}.txt",
                title=title,
                lang=lang,
                another_callback=f"v2ray:proto_file:{arg}",
                back_callback=f"v2ray:new_proto:{arg}",
            ),
        )
        return

    if action == "sub":
        subs = config_service.get_subscription_urls()
        blocks: list[str] = []
        for cat_key in ("verified", "fast", "secure", "top100"):
            urls = subs.get(cat_key, {})
            if urls.get("configs_txt"):
                blocks.append(
                    f"<b>{t(lang, f'v2ray_title_{cat_key}')}</b>\n"
                    f"<code>{html.escape(urls['configs_txt'])}</code>"
                )

        text = t(
            lang,
            "v2ray_sub_body",
            blocks="\n\n".join(blocks),
        )
        await edit_or_send_menu(
            update=update,
            context=context,
            text=text,
            reply_markup=v2ray_sub_keyboard(lang, subs=subs),
            answer_callback=True,
        )
        return

    await safe_answer_callback(
        query, t(lang, "v2ray_unknown_action"), show_alert=True
    )
