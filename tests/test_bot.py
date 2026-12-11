from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.error import BadRequest, TelegramError

from bot.handlers.help import help_callback, help_command, vpn_app_callback
from bot.handlers.start import (
    check_membership_callback,
    language_menu_callback,
    language_select_callback,
    main_menu_callback,
    stale_callback_handler,
    start_command,
)
from bot.handlers.status import status_callback, status_command
from bot.handlers.telegram_proxy import mtproto_action_callback, mtproto_menu_callback
from bot.handlers.v2ray import v2ray_action_callback, v2ray_menu_callback
from bot.main import _error_handler, build_application
from config import Settings
from database.db import Database
from database.models import SQLiteUpdateStore
from providers.base import (
    CategoryFetchResult,
    MTProtoRecord,
    ProviderFetchResult,
    SourceMetadata,
    V2RayRecord,
)
from services.config_service import ConfigService
from services.proxy_service import ProxyService
from services.user_service import UserService


@dataclass
class _FakeBot:
    sent_messages: list[dict[str, Any]] = field(default_factory=list)
    sent_documents: list[dict[str, Any]] = field(default_factory=list)
    deleted_messages: list[tuple[int, int]] = field(default_factory=list)
    chat_actions: list[tuple[int, str]] = field(default_factory=list)
    member_status: str = "member"
    member_is_member: bool = True
    raise_chat_member_error: bool = False
    get_chat_member_calls: int = 0
    _next_msg_id: int = 100

    async def send_message(self, **kwargs: Any) -> SimpleNamespace:
        self._next_msg_id += 1
        self.sent_messages.append(kwargs)
        return SimpleNamespace(chat_id=kwargs["chat_id"], message_id=self._next_msg_id)

    async def send_document(self, **kwargs: Any) -> SimpleNamespace:
        self._next_msg_id += 1
        self.sent_documents.append(kwargs)
        return SimpleNamespace(chat_id=kwargs["chat_id"], message_id=self._next_msg_id)

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        self.chat_actions.append((chat_id, str(action)))

    async def delete_message(self, chat_id: int, message_id: int) -> None:
        self.deleted_messages.append((chat_id, message_id))

    async def get_chat_member(self, chat_id: str, user_id: int) -> SimpleNamespace:
        self.get_chat_member_calls += 1
        if self.raise_chat_member_error:
            raise TelegramError("Chat not found")
        return SimpleNamespace(
            status=self.member_status, is_member=self.member_is_member
        )


class _FakeQuery:
    def __init__(self, data: str, chat_id: int = 1001, message_id: int = 101) -> None:
        self.data = data
        self.message = SimpleNamespace(chat_id=chat_id, message_id=message_id)
        self.answers: list[tuple[str | None, bool]] = []
        self.edits: list[dict[str, Any]] = []
        self.raise_not_modified = False

    async def answer(self, text: str | None = None, show_alert: bool = False) -> None:
        self.answers.append((text, show_alert))

    async def edit_message_text(self, **kwargs: Any) -> None:
        if self.raise_not_modified:
            raise BadRequest("Message is not modified")
        self.edits.append(kwargs)


def _settings(
    tmp_path: Path, rate_limit: int = 20, required_channel: str = ""
) -> Settings:
    return Settings(
        base_dir=tmp_path,
        bot_token="1234567:ABCDEFGHIJKLMNOPQRSTUVWX",
        webhook_url="https://example.com/webhook",
        webhook_secret="secret-token-1234",
        database_path=tmp_path / "bot.db",
        log_dir=tmp_path / "logs",
        log_level="INFO",
        http_timeout_seconds=10.0,
        http_max_retries=1,
        lock_dir=tmp_path / "locks",
        rate_limit_requests=rate_limit,
        rate_limit_window_seconds=60,
        required_channel=required_channel,
    )


def _seed_services(
    tmp_path: Path,
    populate: bool = True,
    rate_limit: int = 20,
    required_channel: str = "",
):
    settings = _settings(
        tmp_path, rate_limit=rate_limit, required_channel=required_channel
    )
    db = Database(settings.database_path)
    db.initialize()
    if populate:
        store = SQLiteUpdateStore(db)
        top_records = [
            MTProtoRecord(
                f"2.2.2.{i}",
                443,
                "ee" + f"{i:02d}" * 16,
                "faketls",
                "top100",
                i,
                "NL" if i % 2 else "DE",
                50 + i * 5,
                0.99,
                96,
            )
            for i in range(1, 8)
        ]
        store.apply_provider_result(
            ProviderFetchResult(
                metadata=SourceMetadata("mtproto", '"m"', "2026-12-02T16:00:00Z", 100),
                categories={
                    "resilient": CategoryFetchResult(
                        "resilient",
                        [MTProtoRecord("1.1.1.1", 443, "a" * 32, "classic", "resilient", None, "DE", 120, 0.99, 96)],
                        1,
                        0,
                    ),
                    "top100": CategoryFetchResult("top100", top_records, len(top_records), 0),
                    "stable": CategoryFetchResult(
                        "stable",
                        [MTProtoRecord("2.2.2.1", 443, "ee" + "01" * 16, "faketls", "stable", None, "NL", 90, 1.0, 96)],
                        1,
                        0,
                    ),
                    "fast": CategoryFetchResult(
                        "fast",
                        [MTProtoRecord("3.3.3.3", 8443, "dd" + "c" * 32, "secure", "fast", None, "FI", 55, 0.96, 48)],
                        1,
                        0,
                    ),
                    "faketls": CategoryFetchResult(
                        "faketls",
                        [MTProtoRecord("2.2.2.1", 443, "ee" + "01" * 16, "faketls", "faketls", None, "NL", 90, 1.0, 96)],
                        1,
                        0,
                    ),
                },
            )
        )
        long_vmess = "vmess://" + ("A" * 300) + "#NL"
        v_rows = [
            V2RayRecord(
                hashlib.sha256(b"vless://u@1.2.3.4:443#DE").hexdigest(),
                "vless://u@1.2.3.4:443#DE",
                "vless",
                "verified",
                None,
                "DE",
            ),
            V2RayRecord(
                hashlib.sha256(long_vmess.encode()).hexdigest(),
                long_vmess,
                "vmess",
                "verified",
                None,
                "NL",
            ),
        ]
        top_rows = [
            V2RayRecord(
                hashlib.sha256(b"vless://u@1.2.3.4:443#DE").hexdigest(),
                "vless://u@1.2.3.4:443#DE",
                "vless",
                "top100",
                1,
                "DE",
            )
        ]
        store.apply_provider_result(
            ProviderFetchResult(
                metadata=SourceMetadata("v2ray", '"v"', "2026-12-02T16:00:00Z", 200),
                categories={
                    "verified": CategoryFetchResult("verified", v_rows, 2, 0),
                    "fast": CategoryFetchResult("fast", v_rows[:1], 1, 0),
                    "secure": CategoryFetchResult("secure", v_rows[:1], 1, 0),
                    "top100": CategoryFetchResult("top100", top_rows, 1, 0),
                },
            )
        )

    bot = _FakeBot()
    bot_data = {
        "settings": settings,
        "db": db,
        "proxy_service": ProxyService(db),
        "config_service": ConfigService(db),
        "user_service": UserService(db),
    }
    ctx = SimpleNamespace(
        bot=bot,
        user_data={},
        application=SimpleNamespace(bot_data=bot_data),
    )
    return settings, db, bot, ctx


def _cmd_update(
    user_id: int = 500, chat_id: int = 500, text: str = "/start"
) -> SimpleNamespace:
    replies: list[str] = []

    async def reply_text(msg_text: str) -> None:
        replies.append(msg_text)

    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, username="tester"),
        effective_chat=SimpleNamespace(id=chat_id),
        effective_message=SimpleNamespace(text=text, reply_text=reply_text, replies=replies),
        callback_query=None,
    )


def _cb_update(
    data: str, user_id: int = 500, chat_id: int = 500, message_id: int = 101
) -> SimpleNamespace:
    q = _FakeQuery(data=data, chat_id=chat_id, message_id=message_id)
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=user_id, username="tester"),
        effective_chat=SimpleNamespace(id=chat_id),
        effective_message=None,
        callback_query=q,
    )


def test_bilingual_inline_onboarding_and_single_menu_cleanup(tmp_path: Path) -> None:
    _, db, bot, ctx = _seed_services(tmp_path)
    user_svc = UserService(db)

    async def scenario() -> None:
        # 1. First visit shows 2-button English / Persian language selector
        await start_command(_cmd_update(), ctx)
        assert len(bot.sent_messages) == 1
        first_markup = bot.sent_messages[0]["reply_markup"]
        assert isinstance(first_markup, InlineKeyboardMarkup)
        cb_vals = [b.callback_data for row in first_markup.inline_keyboard for b in row]
        assert cb_vals == ["lang:en", "lang:fa"]

        # 2. Selecting Persian persists language and edits in place with FA Main Menu + styled primary CTAs
        u_fa = _cb_update("lang:fa", message_id=101)
        await language_select_callback(u_fa, ctx)
        assert user_svc.get_user_language(500) == "fa"
        fa_edit = u_fa.callback_query.edits[0]
        assert "پروکسی هاب" in fa_edit["text"]
        assert "توجه:" not in fa_edit["text"]
        assert "Notice:" not in fa_edit["text"]
        top_row = fa_edit["reply_markup"].inline_keyboard[0]
        assert top_row[0].to_dict().get("style") == "primary"
        assert top_row[1].to_dict().get("style") == "primary"
        assert len(bot.sent_messages) == 1
        assert not any(
            isinstance(m.get("reply_markup"), ReplyKeyboardMarkup)
            for m in bot.sent_messages
        )

        # 3. Opening language selector from menu shows active checkmark + Back button
        u_lang_menu = _cb_update("menu:lang", message_id=101)
        await language_menu_callback(u_lang_menu, ctx)
        lang_btns = [
            b for row in u_lang_menu.callback_query.edits[0]["reply_markup"].inline_keyboard for b in row
        ]
        assert any("✓" in b.text and b.callback_data == "lang:fa" for b in lang_btns)
        assert any(b.callback_data == "menu:main" for b in lang_btns)

        # 4. Switching back to English updates language and UI cleanly
        u_en = _cb_update("lang:en", message_id=101)
        await language_select_callback(u_en, ctx)
        assert user_svc.get_user_language(500) == "en"
        assert "Proxy Hub" in u_en.callback_query.edits[0]["text"]
        assert len(bot.sent_messages) == 1

        # 5. Delivery quick-actions ("v2ray:new_cat:..." & "menu:new_main") send fresh menu and retire previous menu
        u_new_cat = _cb_update("v2ray:new_cat:verified", message_id=200)
        await v2ray_action_callback(u_new_cat, ctx)
        assert u_new_cat.callback_query.edits == []
        assert len(bot.sent_messages) == 2
        assert "Verified Configs" in bot.sent_messages[-1]["text"]
        assert (500, 101) in bot.deleted_messages

        u_new_main = _cb_update("menu:new_main", message_id=200)
        await main_menu_callback(u_new_main, ctx)
        assert u_new_main.callback_query.edits == []
        assert len(bot.sent_messages) == 3
        assert "Proxy Hub" in bot.sent_messages[-1]["text"]
        assert (500, 102) in bot.deleted_messages

        # 6. Content-hash fast-path: re-rendering identical content on same message skips editMessageText (0 wasted API calls)
        u_same = _cb_update("menu:main", message_id=103)
        await main_menu_callback(u_same, ctx)
        assert u_same.callback_query.edits == []
        assert len(u_same.callback_query.answers) == 1

        # 7. Stale/unknown callback on a submenu edits back to Main Menu with toast
        u_mt_sub = _cb_update("menu:mtproto", message_id=103)
        await mtproto_menu_callback(u_mt_sub, ctx)
        assert len(u_mt_sub.callback_query.edits) == 1

        u_stale = _cb_update("legacy:removed_action", message_id=103)
        await stale_callback_handler(u_stale, ctx)
        assert "Proxy Hub" in u_stale.callback_query.edits[0]["text"]
        assert u_stale.callback_query.answers[-1][0] is not None

    asyncio.run(scenario())


def test_required_channel_membership_gate(tmp_path: Path) -> None:
    _, db, bot, ctx = _seed_services(tmp_path, required_channel="@deadbutterflly")
    bot.member_status = "left"

    async def scenario() -> None:
        # 1. Brand-new unjoined user running /start sees concise bilingual join gate without channel name
        await start_command(_cmd_update(), ctx)
        assert len(bot.sent_messages) == 1
        gate_msg = bot.sent_messages[0]
        assert "@deadbutterflly" not in gate_msg["text"]
        assert "Please join our channel below" in gate_msg["text"]
        assert "در کانال زیر عضو شوید" in gate_msg["text"]
        gate_btns = [b for row in gate_msg["reply_markup"].inline_keyboard for b in row]
        join_btn = next(b for b in gate_btns if b.url == "https://t.me/deadbutterflly")
        verify_btn = next(b for b in gate_btns if b.callback_data == "check:membership")
        assert join_btn.to_dict().get("style") == "primary"
        assert verify_btn.to_dict().get("style") == "success"

        # 2. Clicking Verify while still not joined triggers alert
        u_verify_fail = _cb_update("check:membership", message_id=101)
        await check_membership_callback(u_verify_fail, ctx)
        assert u_verify_fail.callback_query.answers[-1][1] is True

        # 3. Once new user joins and taps Verify -> sees EN/FA language picker, then FA Main Menu
        bot.member_status = "member"
        u_verify_new = _cb_update("check:membership", message_id=101)
        await check_membership_callback(u_verify_new, ctx)
        assert u_verify_new.callback_query.answers[-1][1] is False
        lang_btns = [
            b.callback_data
            for row in u_verify_new.callback_query.edits[0]["reply_markup"].inline_keyboard
            for b in row
        ]
        assert lang_btns == ["lang:en", "lang:fa"]

        u_fa = _cb_update("lang:fa", message_id=101)
        await language_select_callback(u_fa, ctx)
        assert "پروکسی هاب" in u_fa.callback_query.edits[0]["text"]

        # 4. If user later leaves channel, /start and all feature callbacks block them in FA
        bot.member_status = "left"
        await start_command(_cmd_update(), ctx)
        assert "در کانال زیر عضو شوید" in bot.sent_messages[-1]["text"]
        assert "@deadbutterflly" not in bot.sent_messages[-1]["text"]

        for idx, cb in enumerate(("mtproto:random", "v2ray:one:verified", "menu:status", "menu:help"), start=201):
            u = _cb_update(cb, message_id=idx)
            if cb.startswith("mtproto:"):
                await mtproto_action_callback(u, ctx)
            elif cb.startswith("v2ray:"):
                await v2ray_action_callback(u, ctx)
            elif cb == "menu:status":
                await status_callback(u, ctx)
            else:
                await help_callback(u, ctx)
            assert "در کانال زیر عضو شوید" in u.callback_query.edits[0]["text"]
            assert "https://t.me/proxy?" not in u.callback_query.edits[0]["text"]

        # 5. Telegram API failure fails closed cleanly
        bot.raise_chat_member_error = True
        u_err = _cb_update("mtproto:random", message_id=210)
        await mtproto_action_callback(u_err, ctx)
        assert "در کانال زیر عضو شوید" in u_err.callback_query.edits[0]["text"]
        bot.raise_chat_member_error = False

        # 6. Rejoining and verifying unlocks Main Menu & features immediately
        bot.member_status = "member"
        u_verify_ok = _cb_update("check:membership", message_id=102)
        await check_membership_callback(u_verify_ok, ctx)
        assert u_verify_ok.callback_query.answers[-1][1] is False
        assert "پروکسی هاب" in u_verify_ok.callback_query.edits[0]["text"]

        u_mt = _cb_update("mtproto:random", message_id=102)
        await mtproto_action_callback(u_mt, ctx)
        mt_btns = [
            b for row in u_mt.callback_query.edits[0]["reply_markup"].inline_keyboard for b in row
        ]
        assert any(b.url and b.url.startswith("https://t.me/proxy?") for b in mt_btns)

    asyncio.run(scenario())


def test_mtproto_and_v2ray_delivery_and_validation(tmp_path: Path) -> None:
    _, db, bot, ctx = _seed_services(tmp_path, rate_limit=50)
    UserService(db).set_user_language(500, "en")

    async def scenario() -> None:
        u_mt = _cb_update("menu:mtproto")
        await mtproto_menu_callback(u_mt, ctx)
        assert "Telegram MTProto Proxies" in u_mt.callback_query.edits[0]["text"]

        # MTProto single random card + native success Connect button
        u_rand = _cb_update("mtproto:random")
        await mtproto_action_callback(u_rand, ctx)
        rand_edit = u_rand.callback_query.edits[0]
        assert "99%" in rand_edit["text"]
        rand_btns = [b for row in rand_edit["reply_markup"].inline_keyboard for b in row]
        connect_btn = next(b for b in rand_btns if b.url and b.url.startswith("https://t.me/proxy?"))
        assert connect_btn.to_dict().get("style") == "success"

        # MTProto paginated top10 (7 seeded -> 2 pages: 5 on p1, 2 on p2)
        u_top1 = _cb_update("mtproto:top10")
        await mtproto_action_callback(u_top1, ctx)
        top1_edit = u_top1.callback_query.edits[0]
        assert "1/2" in top1_edit["text"]
        top1_url_btns = [
            b for row in top1_edit["reply_markup"].inline_keyboard for b in row if b.url
        ]
        assert len(top1_url_btns) == 5
        assert all(b.url.startswith("https://t.me/proxy?") for b in top1_url_btns)

        u_top2 = _cb_update("mtproto:top10:p2")
        await mtproto_action_callback(u_top2, ctx)
        top2_edit = u_top2.callback_query.edits[0]
        assert "2/2" in top2_edit["text"]
        top2_url_btns = [
            b for row in top2_edit["reply_markup"].inline_keyboard for b in row if b.url
        ]
        assert len(top2_url_btns) == 2

        for action in ("stable", "fast", "faketls"):
            u = _cb_update(f"mtproto:{action}")
            await mtproto_action_callback(u, ctx)
            url_btns = [
                b for row in u.callback_query.edits[0]["reply_markup"].inline_keyboard for b in row if b.url
            ]
            assert any(b.url.startswith("https://t.me/proxy?") for b in url_btns)

        # V2Ray submenu, category, in-place single URI + CopyTextButton guard, pack file
        u_v2 = _cb_update("menu:v2ray")
        await v2ray_menu_callback(u_v2, ctx)
        assert "V2Ray Configurations" in u_v2.callback_query.edits[0]["text"]

        u_cat = _cb_update("v2ray:cat:verified")
        await v2ray_action_callback(u_cat, ctx)
        assert "Available: <b>2</b>" in u_cat.callback_query.edits[0]["text"]

        # Short URI (vless <= 256 chars) edits IN-PLACE with CopyTextButton
        u_one_short = _cb_update("v2ray:proto_one:vless")
        await v2ray_action_callback(u_one_short, ctx)
        assert len(bot.sent_messages) == 0
        short_edit = u_one_short.callback_query.edits[0]
        assert "vless://" in short_edit["text"]
        short_dicts = [
            b.to_dict() for row in short_edit["reply_markup"].inline_keyboard for b in row
        ]
        copy_btn = next((d for d in short_dicts if "copy_text" in d), None)
        assert copy_btn is not None
        assert copy_btn["copy_text"]["text"] == "vless://u@1.2.3.4:443#DE"
        assert copy_btn.get("style") == "success"

        # Long URI (vmess > 256 chars) edits IN-PLACE WITHOUT CopyTextButton (prevents Telegram 400)
        u_one_long = _cb_update("v2ray:proto_one:vmess")
        await v2ray_action_callback(u_one_long, ctx)
        long_edit = u_one_long.callback_query.edits[0]
        assert "vmess://" in long_edit["text"]
        long_dicts = [
            b.to_dict() for row in long_edit["reply_markup"].inline_keyboard for b in row
        ]
        assert not any("copy_text" in d for d in long_dicts)

        # Pack document delivery emits upload_document action
        u_file = _cb_update("v2ray:file:top100")
        await v2ray_action_callback(u_file, ctx)
        assert len(bot.sent_documents) == 1
        assert bot.sent_documents[0]["reply_markup"] is not None
        assert any("upload_document" in act for _, act in bot.chat_actions)

        u_protos = _cb_update("v2ray:protocols")
        await v2ray_action_callback(u_protos, ctx)
        markup = u_protos.callback_query.edits[0]["reply_markup"]
        cb_values = [btn.callback_data for row in markup.inline_keyboard for btn in row]
        assert "v2ray:proto:vless" in cb_values
        assert "v2ray:proto:vmess" in cb_values
        assert not any("socks" in c for c in cb_values)

        # Tampered SOCKS callback blocked
        u_socks = _cb_update("v2ray:proto:socks5")
        await v2ray_action_callback(u_socks, ctx)
        assert u_socks.callback_query.answers[-1][1] is True

        # Subscription screen has 4 plain one-tap CopyTextButton buttons (no B64)
        u_sub = _cb_update("v2ray:sub")
        await v2ray_action_callback(u_sub, ctx)
        sub_edit = u_sub.callback_query.edits[0]
        assert "configs.txt" in sub_edit["text"]
        assert "configs_base64.txt" not in sub_edit["text"]
        sub_copy_btns = [
            b.to_dict()
            for row in sub_edit["reply_markup"].inline_keyboard
            for b in row
            if "copy_text" in b.to_dict()
        ]
        assert len(sub_copy_btns) == 4
        assert [d["text"] for d in sub_copy_btns] == [
            "Verified",
            "Fast",
            "Secure",
            "Top 100",
        ]
        assert all(len(d["copy_text"]["text"]) <= 256 for d in sub_copy_btns)

        # Status page + toast feedback on unchanged refresh
        u_st = _cb_update("menu:status")
        await status_callback(u_st, ctx)
        assert "Active unique: <b>9</b>" in u_st.callback_query.edits[0]["text"]
        assert "🟢 Healthy" in u_st.callback_query.edits[0]["text"]

        u_st_same = _cb_update("menu:status")
        u_st_same.callback_query.raise_not_modified = True
        await status_callback(u_st_same, ctx)
        assert "Already up to date" in (u_st_same.callback_query.answers[-1][0] or "")

        # Help / Guide & direct 1-tap VPN download buttons + Safety Notice
        u_hp = _cb_update("menu:help")
        await help_callback(u_hp, ctx)
        hp_edit = u_hp.callback_query.edits[0]
        assert "Guide &amp; VPN Apps" in hp_edit["text"]
        assert "Safety &amp; Privacy Notice" in hp_edit["text"]
        hp_urls = {
            b.url: b.to_dict().get("style")
            for row in hp_edit["reply_markup"].inline_keyboard
            for b in row
            if b.url
        }
        assert hp_urls["https://github.com/hiddify/hiddify-app/releases"] == "success"
        assert hp_urls["https://github.com/2dust/v2rayNG/releases"] == "success"
        assert (
            hp_urls[
                "https://play.google.com/store/apps/details?id=com.MahsaNet.MahsaNG&pcampaignid=web_share"
            ]
            == "success"
        )

        # Persian status, help & backward-compatible legacy vpn:* callback
        UserService(db).set_user_language(500, "fa")
        ctx.application.bot_data.pop("lang_cache", None)
        await status_command(_cmd_update(), ctx)
        assert "وضعیت بروزرسانی" in bot.sent_messages[-1]["text"]
        await help_command(_cmd_update(), ctx)
        assert "راهنما و دانلود فیلترشکن" in bot.sent_messages[-1]["text"]

        u_legacy_vpn = _cb_update("vpn:hiddify")
        await vpn_app_callback(u_legacy_vpn, ctx)
        assert "Hiddify" in u_legacy_vpn.callback_query.edits[0]["text"]

    asyncio.run(scenario())


def test_empty_dataset_graceful_and_rate_limit(tmp_path: Path) -> None:
    _, _, _, ctx = _seed_services(tmp_path, populate=False, rate_limit=3)

    async def scenario() -> None:
        u1 = _cb_update("mtproto:random")
        await mtproto_action_callback(u1, ctx)
        assert "No valid MTProto proxies" in u1.callback_query.edits[0]["text"]
        assert "https://t.me/proxy?" not in u1.callback_query.edits[0]["text"]

        # Empty V2Ray category hides dead delivery buttons and offers Status instead
        u_empty_v2 = _cb_update("v2ray:cat:verified")
        await v2ray_action_callback(u_empty_v2, ctx)
        empty_cbs = [
            b.callback_data
            for row in u_empty_v2.callback_query.edits[0]["reply_markup"].inline_keyboard
            for b in row
        ]
        assert "v2ray:one:verified" not in empty_cbs
        assert "menu:status" in empty_cbs

        u2 = _cb_update("menu:status")
        await status_callback(u2, ctx)

        # 4th request exceeds limit of 3
        u3 = _cb_update("menu:help")
        await help_callback(u3, ctx)
        assert u3.callback_query.edits == []
        assert u3.callback_query.answers[-1][1] is True
        assert "Too many requests" in (u3.callback_query.answers[-1][0] or "")

    asyncio.run(scenario())


def test_build_application_registers_handlers_and_http_keepalive(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    db = Database(settings.database_path)
    app = build_application(settings=settings, db=db)
    assert app.updater is None
    assert len(app.handlers[0]) == 16  # 4 commands + 11 callbacks + 1 catch-all stale handler
    # Verify extended HTTPX keepalive_expiry & HTTP/2 multiplexing when h2 is installed
    req0 = app.bot._request[0]
    limits = req0._client_kwargs["limits"]
    assert limits.keepalive_expiry == 120.0
    assert req0._http_version == "2"

    bad_settings = Settings(**{**settings.__dict__, "bot_token": ""})
    with pytest.raises(ValueError):
        build_application(settings=bad_settings, db=db)


def test_channel_membership_persistent_cache_and_force_refresh(tmp_path: Path) -> None:
    _, db, bot, ctx = _seed_services(tmp_path, required_channel="@deadbutterflly")
    UserService(db).set_user_language(500, "en")
    bot.member_status = "member"

    async def scenario() -> None:
        # 1st callback checks Telegram once and caches positive membership in RAM + SQLite
        await mtproto_menu_callback(_cb_update("menu:mtproto"), ctx)
        assert bot.get_chat_member_calls == 1

        # Subsequent callbacks use L1 RAM cache
        await mtproto_action_callback(_cb_update("mtproto:random"), ctx)
        await status_callback(_cb_update("menu:status"), ctx)
        assert bot.get_chat_member_calls == 1

        # Simulate Passenger worker restart (clear RAM cache) -> L2 SQLite cache still avoids getChatMember!
        ctx.application.bot_data.pop("membership_cache", None)
        await mtproto_action_callback(_cb_update("mtproto:random"), ctx)
        assert bot.get_chat_member_calls == 1

        # /start forces a fresh check; if user left, BOTH RAM & SQLite caches are evicted
        bot.member_status = "left"
        await start_command(_cmd_update(), ctx)
        assert bot.get_chat_member_calls == 2
        assert "Please join our channel below" in bot.sent_messages[-1]["text"]
        assert "@deadbutterflly" not in bot.sent_messages[-1]["text"]

        u_blocked = _cb_update("mtproto:random", message_id=99)
        await mtproto_action_callback(u_blocked, ctx)
        assert bot.get_chat_member_calls == 3
        assert "Please join our channel below" in u_blocked.callback_query.edits[0]["text"]

    asyncio.run(scenario())


def test_error_handler_answers_stuck_callback() -> None:
    from telegram import Update

    fake_q = _FakeQuery("menu:main")
    fake_update = SimpleNamespace(update_id=99, callback_query=fake_q)
    # Use a real Update subclass check via monkeypatch-free minimal check:
    # Verify non-Update doesn't crash and real Update callback gets answered.
    ctx = SimpleNamespace(error=RuntimeError("boom"), user_data={"lang": "en"})
    asyncio.run(_error_handler(fake_update, ctx))

    called: list[dict[str, Any]] = []

    class _AnswerBot:
        async def answer_callback_query(self, **kwargs: Any) -> bool:
            called.append(kwargs)
            return True

    real_update = Update.de_json(
        {
            "update_id": 100,
            "callback_query": {
                "id": "cb-1",
                "from": {"id": 1, "is_bot": False, "first_name": "A"},
                "chat_instance": "ci-1",
                "data": "menu:main",
            },
        },
        bot=_AnswerBot(),  # type: ignore[arg-type]
    )
    assert real_update is not None
    asyncio.run(_error_handler(real_update, ctx))
    assert len(called) == 1
    assert called[0]["callback_query_id"] == "cb-1"
    assert called[0]["text"] is not None


def test_html_escaped_long_v2ray_uri_falls_back_to_document(tmp_path: Path) -> None:
    _, db, bot, ctx = _seed_services(tmp_path, populate=False)
    UserService(db).set_user_language(500, "en")
    # 1,500 '&' chars expand to 7,500 chars after html.escape(), exceeding Telegram's 4096 limit
    amp_uri = "vless://u@1.2.3.4:443?" + ("&a=1" * 900) + "#DE"
    assert len(amp_uri) > 3400 or len(amp_uri) <= 4096
    SQLiteUpdateStore(db).apply_provider_result(
        ProviderFetchResult(
            metadata=SourceMetadata("v2ray", '"v"', "2026-12-02T16:00:00Z", 200),
            categories={
                "verified": CategoryFetchResult(
                    "verified",
                    [
                        V2RayRecord(
                            hashlib.sha256(amp_uri.encode()).hexdigest(),
                            amp_uri,
                            "vless",
                            "verified",
                            None,
                            "DE",
                        )
                    ],
                    1,
                    0,
                )
            },
        )
    )

    async def scenario() -> None:
        u = _cb_update("v2ray:one:verified")
        await v2ray_action_callback(u, ctx)
        assert u.callback_query.edits == []
        assert len(bot.sent_documents) == 1
        btn_texts = [
            b.text
            for row in bot.sent_documents[0]["reply_markup"].inline_keyboard
            for b in row
        ]
        assert any("Another" in txt for txt in btn_texts)

    asyncio.run(scenario())

