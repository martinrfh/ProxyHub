from __future__ import annotations

from typing import Any, Sequence

from telegram import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import InlineKeyboardButtonLimit

from bot.i18n import country_flag, localize_proxy_type, t
from database.models import ProxyConfigRecord

_VALID_BUTTON_STYLES = frozenset({"primary", "success", "danger"})
MAX_COPY_TEXT_LEN: int = int(InlineKeyboardButtonLimit.MAX_COPY_TEXT)

_PROTOCOL_LABELS: dict[str, str] = {
    "vless": "VLESS",
    "vmess": "VMess",
    "trojan": "Trojan",
    "shadowsocks": "Shadowsocks",
    "hysteria2": "Hysteria2",
    "tuic": "TUIC",
}

VPN_APPS: dict[str, tuple[str, str]] = {
    "hiddify": ("Hiddify", "https://github.com/hiddify/hiddify-app/releases"),
    "v2rayng": ("v2rayNG", "https://github.com/2dust/v2rayNG/releases"),
    "mahsang": (
        "MahsaNG",
        "https://play.google.com/store/apps/details?id=com.MahsaNet.MahsaNG&pcampaignid=web_share",
    ),
}


def _btn(
    text: str,
    *,
    style: str | None = None,
    **kwargs: Any,
) -> InlineKeyboardButton:
    """Create an `InlineKeyboardButton` with optional Bot API 9.4 semantic `style`."""
    if style is not None:
        if style not in _VALID_BUTTON_STYLES:
            raise ValueError(f"Unsupported Telegram button style: {style!r}")
        existing_kwargs = dict(kwargs.pop("api_kwargs", None) or {})
        existing_kwargs["style"] = style
        kwargs["api_kwargs"] = existing_kwargs
    return InlineKeyboardButton(text=text, **kwargs)


def _copy_btn(
    text: str,
    copy_text: str,
    *,
    style: str | None = None,
) -> InlineKeyboardButton:
    """Create a Bot API 7.11 one-tap `CopyTextButton` inline button."""
    return _btn(text, style=style, copy_text=CopyTextButton(text=copy_text))


def format_protocol_label(protocol: str) -> str:
    """Return a user-friendly display name for a normalized V2Ray protocol."""
    key = protocol.strip().lower()
    return _PROTOCOL_LABELS.get(key, key.upper())


def language_select_keyboard(
    current_lang: str | None = None,
    show_back: bool = False,
) -> InlineKeyboardMarkup:
    """Inline keyboard for choosing English or Persian, with optional active checkmark & Back."""
    en_label = "🇬🇧 English ✓" if current_lang == "en" else "🇬🇧 English"
    fa_label = "🇮🇷 فارسی ✓" if current_lang == "fa" else "🇮🇷 فارسی"
    rows: list[list[InlineKeyboardButton]] = [
        [
            _btn(en_label, callback_data="lang:en", style="primary" if current_lang == "en" else None),
            _btn(fa_label, callback_data="lang:fa", style="primary" if current_lang == "fa" else None),
        ]
    ]
    if show_back:
        rows.append([_btn(t(current_lang or "en", "btn_back"), callback_data="menu:main")])
    return InlineKeyboardMarkup(rows)


def channel_join_keyboard(channel: str, lang: str = "en") -> InlineKeyboardMarkup:
    """Inline keyboard prompting the user to join the required channel and verify."""
    slug = channel.lstrip("@")
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_join_channel", channel=channel),
                    url=f"https://t.me/{slug}",
                    style="primary",
                )
            ],
            [
                _btn(
                    t(lang, "btn_check_membership"),
                    callback_data="check:membership",
                    style="success",
                )
            ],
        ]
    )


def main_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Localized top-level inline navigation keyboard with semantic primary CTAs."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_telegram_proxy"),
                    callback_data="menu:mtproto",
                    style="primary",
                ),
                _btn(
                    t(lang, "btn_v2ray_configs"),
                    callback_data="menu:v2ray",
                    style="primary",
                ),
            ],
            [
                _btn(t(lang, "btn_update_status"), callback_data="menu:status"),
                _btn(t(lang, "btn_help"), callback_data="menu:help"),
            ],
            [
                _btn(t(lang, "btn_language"), callback_data="menu:lang"),
            ],
        ]
    )


def mtproto_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Localized Telegram MTProto proxy category keyboard."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_mtproto_random"),
                    callback_data="mtproto:random",
                    style="primary",
                ),
            ],
            [
                _btn(t(lang, "btn_mtproto_top10"), callback_data="mtproto:top10"),
                _btn(t(lang, "btn_mtproto_fast"), callback_data="mtproto:fast"),
            ],
            [
                _btn(t(lang, "btn_mtproto_stable"), callback_data="mtproto:stable"),
                _btn(t(lang, "btn_mtproto_faketls"), callback_data="mtproto:faketls"),
            ],
            [
                _btn(t(lang, "btn_back_main"), callback_data="menu:main"),
            ],
        ]
    )


def mtproto_single_proxy_keyboard(
    proxy: ProxyConfigRecord, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Hero 1-tap connect button for a single random MTProto proxy."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_connect_telegram"),
                    url=proxy.tme_link,
                    style="success",
                )
            ],
            [
                _btn(
                    t(lang, "btn_try_another"),
                    callback_data="mtproto:random",
                    style="primary",
                ),
                _btn(t(lang, "btn_back"), callback_data="menu:mtproto"),
            ],
            [
                _btn(t(lang, "btn_back_main"), callback_data="menu:main"),
            ],
        ]
    )


def _format_proxy_button_label(
    rank_num: int, proxy: ProxyConfigRecord, lang: str
) -> str:
    flag = country_flag(proxy.country)
    cc = (proxy.country or "").strip().upper()
    parts = [f"⚡ #{rank_num}", f"{flag} {cc}".strip()]
    if proxy.rtt_ms is not None:
        parts.append(f"{proxy.rtt_ms}ms")
    if proxy.uptime is not None:
        pct = int(round(proxy.uptime * 100)) if proxy.uptime <= 1.0 else int(round(proxy.uptime))
        parts.append(f"{pct}%")
    if proxy.proxy_type and proxy.proxy_type != "unknown":
        parts.append(localize_proxy_type(proxy.proxy_type, lang))
    return " · ".join(parts)


def mtproto_list_keyboard(
    action: str,
    proxies: Sequence[ProxyConfigRecord],
    page: int,
    total_pages: int,
    start_index: int,
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Paginated native 1-tap connect buttons (up to 5 per page) + navigation."""
    rows: list[list[InlineKeyboardButton]] = []
    for offset, proxy in enumerate(proxies):
        label = _format_proxy_button_label(start_index + offset, proxy, lang)
        rows.append([_btn(label, url=proxy.tme_link, style="success")])

    ctrl_row: list[InlineKeyboardButton] = []
    if page > 1:
        ctrl_row.append(
            _btn(t(lang, "btn_prev_page"), callback_data=f"mtproto:{action}:p{page - 1}")
        )
    ctrl_row.append(
        _btn(
            f"{t(lang, 'btn_refresh')} ({page}/{total_pages})"
            if total_pages > 1
            else t(lang, "btn_refresh"),
            callback_data=f"mtproto:{action}:p{page}",
        )
    )
    if page < total_pages:
        ctrl_row.append(
            _btn(t(lang, "btn_next_page"), callback_data=f"mtproto:{action}:p{page + 1}")
        )
    rows.append(ctrl_row)

    rows.append(
        [
            _btn(t(lang, "btn_back"), callback_data="menu:mtproto"),
            _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def mtproto_result_keyboard(
    action: str, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Localized fallback keyboard for empty MTProto results."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(t(lang, "btn_refresh"), callback_data=f"mtproto:{action}"),
            ],
            [
                _btn(t(lang, "btn_back"), callback_data="menu:mtproto"),
                _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
            ],
        ]
    )


def v2ray_menu_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Localized V2Ray configuration menu keyboard with Quick Random CTA."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_v2ray_quick"),
                    callback_data="v2ray:one:verified",
                    style="primary",
                ),
            ],
            [
                _btn(t(lang, "btn_v2ray_verified"), callback_data="v2ray:cat:verified"),
                _btn(t(lang, "btn_v2ray_fast"), callback_data="v2ray:cat:fast"),
            ],
            [
                _btn(t(lang, "btn_v2ray_secure"), callback_data="v2ray:cat:secure"),
                _btn(t(lang, "btn_v2ray_top100"), callback_data="v2ray:cat:top100"),
            ],
            [
                _btn(t(lang, "btn_v2ray_protocols"), callback_data="v2ray:protocols"),
                _btn(t(lang, "btn_v2ray_sub"), callback_data="v2ray:sub"),
            ],
            [
                _btn(t(lang, "btn_back_main"), callback_data="menu:main"),
            ],
        ]
    )


def v2ray_category_keyboard(
    category: str, lang: str = "en", has_configs: bool = True
) -> InlineKeyboardMarkup:
    """Localized delivery options keyboard for a specific V2Ray category."""
    rows: list[list[InlineKeyboardButton]] = []
    if has_configs:
        rows.append(
            [
                _btn(
                    t(lang, "btn_v2ray_one"),
                    callback_data=f"v2ray:one:{category}",
                    style="primary",
                ),
                _btn(
                    t(lang, "btn_v2ray_file"),
                    callback_data=f"v2ray:file:{category}",
                ),
            ]
        )
    else:
        rows.append([_btn(t(lang, "btn_update_status"), callback_data="menu:status")])

    rows.append(
        [
            _btn(t(lang, "btn_back"), callback_data="menu:v2ray"),
            _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def v2ray_protocols_keyboard(
    protocols: list[tuple[str, int]],
    lang: str = "en",
) -> InlineKeyboardMarkup:
    """Dynamic protocol selection keyboard built strictly from DB-present protocols."""
    rows: list[list[InlineKeyboardButton]] = []
    current_row: list[InlineKeyboardButton] = []
    for proto, count in protocols:
        label = f"{format_protocol_label(proto)} ({count})"
        current_row.append(_btn(label, callback_data=f"v2ray:proto:{proto}"))
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)

    rows.append(
        [
            _btn(t(lang, "btn_back"), callback_data="menu:v2ray"),
            _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def v2ray_protocol_actions_keyboard(
    protocol: str, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Localized delivery options keyboard for a selected V2Ray protocol."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_v2ray_one"),
                    callback_data=f"v2ray:proto_one:{protocol}",
                    style="primary",
                ),
                _btn(
                    t(lang, "btn_v2ray_file"),
                    callback_data=f"v2ray:proto_file:{protocol}",
                ),
            ],
            [
                _btn(t(lang, "btn_back"), callback_data="v2ray:protocols"),
                _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
            ],
        ]
    )


def v2ray_single_config_keyboard(
    uri: str,
    lang: str,
    another_callback: str,
    file_callback: str,
    back_callback: str,
) -> InlineKeyboardMarkup:
    """In-place single V2Ray config keyboard with length-guarded one-tap CopyTextButton."""
    rows: list[list[InlineKeyboardButton]] = []
    if 1 <= len(uri) <= MAX_COPY_TEXT_LEN:
        rows.append(
            [_copy_btn(t(lang, "btn_v2ray_copy"), uri, style="success")]
        )
    rows.append(
        [
            _btn(t(lang, "btn_v2ray_another"), callback_data=another_callback, style="primary"),
            _btn(t(lang, "btn_v2ray_file"), callback_data=file_callback),
        ]
    )
    rows.append(
        [
            _btn(t(lang, "btn_back"), callback_data=back_callback),
            _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def v2ray_delivery_keyboard(
    lang: str,
    another_callback: str,
    back_callback: str,
    is_pack: bool = True,
) -> InlineKeyboardMarkup:
    """Quick-action buttons attached to delivered `.txt` pack/large-config documents."""
    another_key = "btn_v2ray_new_pack" if is_pack else "btn_v2ray_another"
    return InlineKeyboardMarkup(
        [
            [
                _btn(t(lang, another_key), callback_data=another_callback, style="primary"),
                _btn(t(lang, "btn_back"), callback_data=back_callback),
            ],
            [
                _btn(t(lang, "btn_back_main"), callback_data="menu:new_main"),
            ],
        ]
    )


def v2ray_sub_keyboard(
    lang: str = "en",
    subs: dict[str, dict[str, str]] | None = None,
) -> InlineKeyboardMarkup:
    """One-tap `CopyTextButton` 2x2 grid for plain upstream V2Ray subscription URLs."""
    rows: list[list[InlineKeyboardButton]] = []
    if subs:
        grid_specs = (
            (
                ("verified", "btn_sub_verified_txt", "primary"),
                ("fast", "btn_sub_fast_txt", "primary"),
            ),
            (
                ("secure", "btn_sub_secure_txt", None),
                ("top100", "btn_sub_top100_txt", None),
            ),
        )
        for pair in grid_specs:
            row: list[InlineKeyboardButton] = []
            for cat_key, label_key, style in pair:
                url = subs.get(cat_key, {}).get("configs_txt", "")
                if url and len(url) <= MAX_COPY_TEXT_LEN:
                    row.append(_copy_btn(t(lang, label_key), url, style=style))
            if row:
                rows.append(row)

    rows.append(
        [
            _btn(t(lang, "btn_back"), callback_data="menu:v2ray"),
            _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def download_vpn_keyboard(lang: str = "en") -> InlineKeyboardMarkup:
    """Direct 1-tap official VPN download links (Hiddify, v2rayNG, MahsaNG)."""
    hiddify_name, hiddify_url = VPN_APPS["hiddify"]
    v2rayng_name, v2rayng_url = VPN_APPS["v2rayng"]
    mahsang_name, mahsang_url = VPN_APPS["mahsang"]
    return InlineKeyboardMarkup(
        [
            [
                _btn(f"📥 {hiddify_name}", url=hiddify_url, style="success"),
                _btn(f"📥 {v2rayng_name}", url=v2rayng_url, style="success"),
            ],
            [
                _btn(f"📥 {mahsang_name}", url=mahsang_url, style="success"),
            ],
            [
                _btn(t(lang, "btn_back_main"), callback_data="menu:main"),
            ],
        ]
    )


def vpn_app_detail_keyboard(
    name: str, url: str, lang: str = "en"
) -> InlineKeyboardMarkup:
    """Backward-compatible direct download button and navigation for legacy `vpn:*` callbacks."""
    return InlineKeyboardMarkup(
        [
            [
                _btn(
                    t(lang, "btn_vpn_open_link", name=name),
                    url=url,
                    style="success",
                )
            ],
            [
                _btn(t(lang, "btn_back"), callback_data="menu:help"),
                _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
            ],
        ]
    )


def back_to_main_keyboard(
    lang: str = "en", refresh_callback: str | None = None
) -> InlineKeyboardMarkup:
    """Localized navigation keyboard with optional Refresh plus Main Menu."""
    if refresh_callback:
        return InlineKeyboardMarkup(
            [
                [
                    _btn(t(lang, "btn_refresh"), callback_data=refresh_callback),
                    _btn(t(lang, "btn_main_menu"), callback_data="menu:main"),
                ]
            ]
        )
    return InlineKeyboardMarkup(
        [[_btn(t(lang, "btn_back_main"), callback_data="menu:main")]]
    )
