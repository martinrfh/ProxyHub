from __future__ import annotations

from datetime import datetime, timezone

SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "fa")

LANGUAGE_PROMPT_TEXT = (
    "🌐 <b>Choose your language / زبان خود را انتخاب کنید</b>\n\n"
    "Please select your preferred language for Proxy Hub:\n"
    "لطفاً زبان مورد نظر خود را برای پروکسی هاب انتخاب کنید:"
)

CHANNEL_JOIN_BILINGUAL_TEXT = (
    "Please join our channel below to use the bot.\n"
    "برای استفاده از ربات لطفا در کانال زیر عضو شوید."
)

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "rate_limit": "⏳ Too many requests. Please wait {seconds}s and try again.",
        "lang_saved": "✅ Language set to English.",
        "already_up_to_date": "✓ Already up to date",
        "error_try_again": "⚠️ Temporary error. Please try again.",
        "stale_button_refreshed": "🔄 Menu refreshed",
        "channel_join_required": "Please join our channel below to use the bot.",
        "btn_join_channel": "📢 Join Channel",
        "btn_check_membership": "✅ I Joined · Verify",
        "channel_not_joined_alert": "You have not joined the channel yet. Please join first and tap Verify.",
        "channel_joined_ok": "✅ Membership verified! Welcome to Proxy Hub.",
        "main_menu_text": (
            "🌐 <b>Proxy Hub</b>\n\n"
            "<blockquote>"
            "✈️ MTProto: <b>{mt_count}</b>  ·  🛡️ V2Ray: <b>{v2_count}</b>\n"
            "🕒 Updated: {updated}"
            "</blockquote>\n\n"
            "Choose a service below:"
        ),
        # Buttons (compact mobile-safe labels)
        "btn_telegram_proxy": "✈️ Telegram Proxy",
        "btn_v2ray_configs": "🛡️ V2Ray Configs",
        "btn_update_status": "📊 Status",
        "btn_help": "📘 Guide & Apps",
        "btn_vpn_open_link": "📥 Download {name}",
        "vpn_unknown": "Unknown VPN app.",
        "btn_language": "🌐 Language / زبان",
        "btn_back": "⬅️ Back",
        "btn_main_menu": "🏠 Home",
        "btn_back_main": "🏠 Main Menu",
        "btn_refresh": "🔄 Refresh",
        "btn_try_another": "🎲 Try Another",
        "btn_connect_telegram": "⚡ Connect in Telegram",
        "btn_mtproto_random": "🎲 Quick Random Proxy",
        "btn_mtproto_top10": "🏆 Top 10",
        "btn_mtproto_stable": "🟢 Stable",
        "btn_mtproto_fast": "⚡ Fast",
        "btn_mtproto_faketls": "🔒 FakeTLS",
        "btn_prev_page": "◀️ Prev",
        "btn_next_page": "Next ▶️",
        "btn_v2ray_quick": "🎲 Quick Random Config",
        "btn_v2ray_verified": "✅ Verified",
        "btn_v2ray_fast": "⚡ Fast",
        "btn_v2ray_secure": "🔒 Secure",
        "btn_v2ray_top100": "🏆 Top 100",
        "btn_v2ray_protocols": "🧩 Protocols",
        "btn_v2ray_sub": "🔗 Subscriptions",
        "btn_v2ray_one": "🎲 Random Config",
        "btn_v2ray_file": "📄 Pack (.txt)",
        "btn_v2ray_another": "🎲 Another",
        "btn_v2ray_new_pack": "🎲 New Pack",
        "btn_v2ray_copy": "📋 Copy Config",
        "btn_sub_verified_txt": "Verified",
        "btn_sub_fast_txt": "Fast",
        "btn_sub_secure_txt": "Secure",
        "btn_sub_top100_txt": "Top 100",
        # MTProto
        "mtproto_menu_text": (
            "✈️ <b>Telegram MTProto Proxies</b>\n\n"
            "Tap a category below for 1-tap Telegram connect buttons:\n\n"
            "<blockquote expandable>"
            "• <b>Quick Random</b> — instant verified resilient proxy\n"
            "• <b>Top 10</b> — highest uptime &amp; lowest ping\n"
            "• <b>Fast</b> — lowest measured latency\n"
            "• <b>Stable</b> — ≥90% historical uptime\n"
            "• <b>FakeTLS</b> — TLS-obfuscated (<code>ee...</code>) for restricted networks"
            "</blockquote>"
        ),
        "mtproto_title_random": "🎲 Random MTProto Proxy",
        "mtproto_title_top10": "🏆 Top 10 MTProto Proxies",
        "mtproto_title_stable": "🟢 Stable MTProto Proxies",
        "mtproto_title_fast": "⚡ Fast MTProto Proxies",
        "mtproto_title_faketls": "🔒 FakeTLS MTProto Proxies",
        "mtproto_single_card": (
            "<b>{title}</b>\n\n"
            "<blockquote>"
            "🌍 Region: <b>{country}</b>\n"
            "🔐 Type: <b>{ptype}</b>\n"
            "⚡ Ping: <b>{ping}</b>  ·  🟢 Uptime: <b>{uptime}</b>"
            "</blockquote>\n\n"
            "Tap the button below to connect directly in Telegram:"
        ),
        "mtproto_list_header": (
            "<b>{title}</b>\n\n"
            "Tap any server button below to connect in Telegram "
            "(Page <b>{page}/{total_pages}</b> · <b>{total}</b> proxies):"
        ),
        "mtproto_empty": (
            "No valid MTProto proxies are currently available for this category. "
            "Please check Status or try again shortly."
        ),
        "mtproto_unknown": "Unknown proxy option.",
        "mtproto_verified_fallback": "Verified",
        "mtproto_na": "N/A",
        # V2Ray
        "v2ray_menu_text": (
            "🛡️ <b>V2Ray Configurations</b>\n\n"
            "Upstream-verified configs for <b>v2rayNG</b>, <b>Hiddify</b>, "
            "<b>NekoBox</b>, and <b>v2rayN</b>.\n\n"
            "Pick a quick random config, browse categories, filter by protocol, or copy a subscription:"
        ),
        "v2ray_title_verified": "Verified Configs",
        "v2ray_desc_verified": "Passed real proxied connectivity checks in all upstream test rounds.",
        "v2ray_title_fast": "Fast Configs",
        "v2ray_desc_fast": "Verified configurations with low median round-trip latency.",
        "v2ray_title_secure": "Secure Configs",
        "v2ray_desc_secure": "Verified TLS / REALITY / QUIC configurations with valid certificates.",
        "v2ray_title_top100": "Top 100 Configs",
        "v2ray_desc_top100": "Fastest 100 verified configurations ranked by median delay.",
        "v2ray_cat_body": (
            "🛡️ <b>{title}</b>\n\n"
            "{desc}\n\n"
            "<blockquote>📦 Available: <b>{count}</b></blockquote>\n\n"
            "Import using <b>v2rayNG</b>, <b>Hiddify</b>, or a compatible client."
        ),
        "v2ray_cat_empty_body": (
            "🛡️ <b>{title}</b>\n\n"
            "{desc}\n\n"
            "<blockquote>📦 Available: <b>0</b></blockquote>\n\n"
            "No active configs right now — check Status or try again shortly."
        ),
        "v2ray_single_card": (
            "🛡️ <b>{label}</b> · <code>{proto}</code>{country}\n\n"
            "<blockquote expandable><code>{uri}</code></blockquote>\n\n"
            "{hint}"
        ),
        "v2ray_single_hint_copy": "Tap <b>Copy Config</b> below (or tap the code block), then import from clipboard in <b>Hiddify</b> or <b>v2rayNG</b>.",
        "v2ray_single_hint": "Tap the code block above to copy, then import from clipboard in <b>v2rayNG</b>, <b>Hiddify</b>, or a compatible client.",
        "v2ray_file_caption": "📄 {title}: {count} configurations.\nImport into v2rayNG, Hiddify, NekoBox, or v2rayN.",
        "v2ray_single_file_caption": "📄 {title} ({proto}). Import into v2rayNG, Hiddify, or a compatible client.",
        "v2ray_protocols_empty": (
            "🧩 <b>Select V2Ray Protocol</b>\n\n"
            "No verified configurations are currently available. "
            "Please check Status or try again shortly."
        ),
        "v2ray_protocols_body": (
            "🧩 <b>Select V2Ray Protocol</b>\n\n"
            "Choose from protocols currently available in the verified dataset:"
        ),
        "v2ray_proto_body": (
            "🧩 <b>{label} Configurations</b>\n\n"
            "<blockquote>📦 Available verified {label}: <b>{count}</b></blockquote>\n\n"
            "Import using <b>v2rayNG</b>, <b>Hiddify</b>, or a compatible client."
        ),
        "v2ray_verified_proto": "Verified {label}",
        "v2ray_sub_body": (
            "🔗 <b>V2Ray Subscription Links</b>\n\n"
            "Tap any button below to <b>copy the subscription URL in one tap</b>, "
            "then add it in <b>Hiddify</b>, <b>v2rayNG</b>, or <b>NekoBox</b>.\n\n"
            "<blockquote expandable>{blocks}</blockquote>"
        ),
        "v2ray_sub_plain": "Plain",
        "v2ray_sub_base64": "Base64",
        "v2ray_empty_cat": "No valid configurations available in this category right now.",
        "v2ray_empty_proto": "No configurations currently available for this protocol.",
        "v2ray_invalid_cat": "Invalid category.",
        "v2ray_unsupported_proto": "Unsupported protocol.",
        "v2ray_unknown_action": "Unknown V2Ray action.",
        "v2ray_sending_pack": "Uploading pack file...",
        # Status
        "status_title": "📊 Update Status",
        "status_mtproto": "✈️ Telegram MTProto",
        "status_v2ray": "🛡️ V2Ray Configs",
        "status_state": "Status",
        "status_last_ok": "Updated",
        "status_last_chk": "Checked",
        "status_available": "Active unique",
        "status_categories": "Breakdown",
        "status_note": "Note",
        "status_note_delayed": "Upstream refresh delayed; serving last verified dataset.",
        "status_note_partial": "Some upstream tiers were skipped; prior valid rows preserved.",
        "status_never": "Never",
        "status_val_ok": "🟢 Healthy",
        "status_val_unchanged": "🟢 Up to date",
        "status_val_partial": "🟡 Partial",
        "status_val_error": "🔴 Delayed",
        "status_val_pending": "⚪ Pending",
        # Help / Guide & VPN Apps
        "help_text": (
            "📘 <b>Guide &amp; VPN Apps</b>\n\n"
            "<blockquote expandable>"
            "<b>✈️ Connecting to Telegram Proxy (MTProto)</b>\n"
            "1. Open <b>Telegram Proxy</b> and choose a category.\n"
            "2. Tap any server button and confirm <b>Connect Proxy</b> inside Telegram."
            "</blockquote>\n\n"
            "<blockquote expandable>"
            "<b>🛡️ Using V2Ray Configs &amp; Subscriptions</b>\n"
            "1. Install <b>Hiddify</b>, <b>v2rayNG</b>, or <b>MahsaNG</b> below.\n"
            "2. Copy a single config or a 1-tap Subscription link.\n"
            "3. In your VPN app, tap <b>+</b> → <b>Import from Clipboard</b> (or Add Subscription)."
            "</blockquote>\n\n"
            "<blockquote expandable>"
            "<b>⚠️ Safety &amp; Privacy Notice</b>\n"
            "Public proxies and VPN configs are operated by third parties. "
            "Do not send sensitive personal or financial traffic through public servers; "
            "upstream validation does not guarantee reachability on every ISP."
            "</blockquote>\n\n"
            "Tap an official app below to download:"
        ),
        "vpn_download_text": (
            "📥 <b>{name}</b>\n\n"
            "Download <b>{name}</b> from its official page below:\n"
            "<code>{url}</code>"
        ),
        "unsupported_lang": "Unsupported language.",
    },
    "fa": {
        "rate_limit": "⏳ تعداد درخواست‌ها زیاد است. لطفاً {seconds} ثانیه صبر کنید و دوباره تلاش کنید.",
        "lang_saved": "✅ زبان ربات به فارسی تغییر یافت.",
        "already_up_to_date": "✓ اطلاعات به‌روز است",
        "error_try_again": "⚠️ خطای موقت رخ داد. لطفاً دوباره تلاش کنید.",
        "stale_button_refreshed": "🔄 منو بروزرسانی شد",
        "channel_join_required": "برای استفاده از ربات لطفا در کانال زیر عضو شوید.",
        "btn_join_channel": "📢 عضویت در کانال",
        "btn_check_membership": "✅ عضو شدم · بررسی",
        "channel_not_joined_alert": "هنوز در کانال عضو نشده‌اید. ابتدا عضو شوید و دوباره بررسی کنید.",
        "channel_joined_ok": "✅ عضویت شما تایید شد! خوش آمدید.",
        "main_menu_text": (
            "🌐 <b>پروکسی هاب</b>\n\n"
            "<blockquote>"
            "✈️ پروکسی تلگرام: <b>{mt_count}</b>  ·  🛡️ V2Ray: <b>{v2_count}</b>\n"
            "🕒 آخرین بروزرسانی: {updated}"
            "</blockquote>\n\n"
            "سرویس مورد نظر خود را انتخاب کنید:"
        ),
        # Buttons (compact mobile-safe labels)
        "btn_telegram_proxy": "✈️ پروکسی تلگرام",
        "btn_v2ray_configs": "🛡️ کانفیگ V2Ray",
        "btn_update_status": "📊 وضعیت",
        "btn_help": "📘 راهنما و اپ‌ها",
        "btn_vpn_open_link": "📥 دانلود {name}",
        "vpn_unknown": "اپلیکیشن نامعتبر است.",
        "btn_language": "🌐 زبان / Language",
        "btn_back": "⬅️ بازگشت",
        "btn_main_menu": "🏠 خانه",
        "btn_back_main": "🏠 منوی اصلی",
        "btn_refresh": "🔄 بروزرسانی",
        "btn_try_another": "🎲 یکی دیگر",
        "btn_connect_telegram": "⚡ اتصال در تلگرام",
        "btn_mtproto_random": "🎲 پروکسی سریع تصادفی",
        "btn_mtproto_top10": "🏆 ۱۰ برتر",
        "btn_mtproto_stable": "🟢 پایدار",
        "btn_mtproto_fast": "⚡ سریع",
        "btn_mtproto_faketls": "🔒 FakeTLS",
        "btn_prev_page": "◀️ قبلی",
        "btn_next_page": "بعدی ▶️",
        "btn_v2ray_quick": "🎲 کانفیگ سریع تصادفی",
        "btn_v2ray_verified": "✅ تاییدشده",
        "btn_v2ray_fast": "⚡ سریع",
        "btn_v2ray_secure": "🔒 امن",
        "btn_v2ray_top100": "🏆 ۱۰۰ برتر",
        "btn_v2ray_protocols": "🧩 پروتکل‌ها",
        "btn_v2ray_sub": "🔗 اشتراک",
        "btn_v2ray_one": "🎲 ۱ کانفیگ",
        "btn_v2ray_file": "📄 فایل (.txt)",
        "btn_v2ray_another": "🎲 یکی دیگر",
        "btn_v2ray_new_pack": "🎲 فایل جدید",
        "btn_v2ray_copy": "📋 کپی کانفیگ",
        "btn_sub_verified_txt": "تاییدشده",
        "btn_sub_fast_txt": "سریع",
        "btn_sub_secure_txt": "امن",
        "btn_sub_top100_txt": "۱۰۰ برتر",
        # MTProto
        "mtproto_menu_text": (
            "✈️ <b>پروکسی‌های تلگرام (MTProto)</b>\n\n"
            "یک دسته را انتخاب کنید تا دکمه‌های اتصال تک‌لمسی تلگرام نمایش داده شود:\n\n"
            "<blockquote expandable>"
            "• <b>پروکسی سریع تصادفی</b> — یک پروکسی تاییدشده و پایدار\n"
            "• <b>۱۰ برتر</b> — بهترین پایداری و کمترین پینگ\n"
            "• <b>سریع</b> — کمترین تأخیر اندازه‌گیری‌شده\n"
            "• <b>پایدار</b> — آپتایم تاریخی بالای ۹۰٪\n"
            "• <b>FakeTLS</b> — مناسب شبکه‌های محدودشده (<code>ee...</code>)"
            "</blockquote>"
        ),
        "mtproto_title_random": "🎲 پروکسی MTProto تصادفی",
        "mtproto_title_top10": "🏆 ۱۰ پروکسی برتر MTProto",
        "mtproto_title_stable": "🟢 پروکسی‌های پایدار MTProto",
        "mtproto_title_fast": "⚡ پروکسی‌های سریع MTProto",
        "mtproto_title_faketls": "🔒 پروکسی‌های FakeTLS",
        "mtproto_single_card": (
            "<b>{title}</b>\n\n"
            "<blockquote>"
            "🌍 کشور: <b>{country}</b>\n"
            "🔐 نوع: <b>{ptype}</b>\n"
            "⚡ پینگ: <b>{ping}</b>  ·  🟢 پایداری: <b>{uptime}</b>"
            "</blockquote>\n\n"
            "برای اتصال مستقیم در تلگرام دکمه زیر را لمس کنید:"
        ),
        "mtproto_list_header": (
            "<b>{title}</b>\n\n"
            "برای اتصال مستقیم در تلگرام روی هر سرور بزنید "
            "(صفحه <b>{page}/{total_pages}</b> · <b>{total}</b> پروکسی):"
        ),
        "mtproto_empty": (
            "در حال حاضر پروکسی معتبری در این دسته موجود نیست. "
            "لطفاً وضعیت را بررسی کنید یا کمی بعد دوباره تلاش کنید."
        ),
        "mtproto_unknown": "گزینه پروکسی نامعتبر است.",
        "mtproto_verified_fallback": "تاییدشده",
        "mtproto_na": "نامشخص",
        # V2Ray
        "v2ray_menu_text": (
            "🛡️ <b>کانفیگ‌های V2Ray</b>\n\n"
            "کانفیگ‌های بررسی‌شده و سازگار با <b>v2rayNG</b>، <b>Hiddify</b>، "
            "<b>NekoBox</b> و <b>v2rayN</b>.\n\n"
            "کانفیگ تصادفی بگیرید، دسته یا پروتکل را انتخاب کنید یا لینک اشتراک کپی کنید:"
        ),
        "v2ray_title_verified": "کانفیگ‌های تاییدشده",
        "v2ray_desc_verified": "در تمام تست‌های واقعی اتصال در منبع با موفقیت عبور کرده‌اند.",
        "v2ray_title_fast": "کانفیگ‌های سریع",
        "v2ray_desc_fast": "کانفیگ‌های تاییدشده با تأخیر میانه پایین.",
        "v2ray_title_secure": "کانفیگ‌های امن",
        "v2ray_desc_secure": "کانفیگ‌های دارای TLS / REALITY / QUIC با گواهی معتبر.",
        "v2ray_title_top100": "۱۰۰ کانفیگ برتر",
        "v2ray_desc_top100": "سریع‌ترین ۱۰۰ کانفیگ تاییدشده بر اساس تأخیر.",
        "v2ray_cat_body": (
            "🛡️ <b>{title}</b>\n\n"
            "{desc}\n\n"
            "<blockquote>📦 تعداد موجود: <b>{count}</b></blockquote>\n\n"
            "برای اتصال در <b>v2rayNG</b>، <b>Hiddify</b> یا کلاینت‌های مشابه وارد کنید."
        ),
        "v2ray_cat_empty_body": (
            "🛡️ <b>{title}</b>\n\n"
            "{desc}\n\n"
            "<blockquote>📦 تعداد موجود: <b>0</b></blockquote>\n\n"
            "در حال حاضر کانفیگی موجود نیست؛ وضعیت را بررسی کنید."
        ),
        "v2ray_single_card": (
            "🛡️ <b>{label}</b> · <code>{proto}</code>{country}\n\n"
            "<blockquote expandable><code>{uri}</code></blockquote>\n\n"
            "{hint}"
        ),
        "v2ray_single_hint_copy": "دکمه <b>کپی کانفیگ</b> را بزنید (یا روی کد بالا لمس کنید) و در <b>Hiddify</b> یا <b>v2rayNG</b> از کلیپ‌بورد وارد کنید.",
        "v2ray_single_hint": "روی کد بالا بزنید تا کپی شود و در <b>v2rayNG</b>، <b>Hiddify</b> یا کلاینت مشابه وارد کنید.",
        "v2ray_file_caption": "📄 {title}: {count} کانفیگ.\nفایل را در v2rayNG، Hiddify یا NekoBox وارد کنید.",
        "v2ray_single_file_caption": "📄 {title} ({proto}). فایل را در v2rayNG یا Hiddify وارد کنید.",
        "v2ray_protocols_empty": (
            "🧩 <b>انتخاب پروتکل V2Ray</b>\n\n"
            "در حال حاضر کانفیگ تاییدشده‌ای موجود نیست. "
            "لطفاً وضعیت را بررسی کنید."
        ),
        "v2ray_protocols_body": (
            "🧩 <b>انتخاب پروتکل V2Ray</b>\n\n"
            "از میان پروتکل‌های موجود در دیتاست تاییدشده انتخاب کنید:"
        ),
        "v2ray_proto_body": (
            "🧩 <b>کانفیگ‌های {label}</b>\n\n"
            "<blockquote>📦 تعداد تاییدشده {label}: <b>{count}</b></blockquote>\n\n"
            "برای اتصال از <b>v2rayNG</b>، <b>Hiddify</b> یا کلاینت سازگار استفاده کنید."
        ),
        "v2ray_verified_proto": "{label} تاییدشده",
        "v2ray_sub_body": (
            "🔗 <b>لینک‌های اشتراک (Subscription)</b>\n\n"
            "روی هر دکمه بزنید تا <b>لینک اشتراک با یک لمس کپی شود</b>، "
            "سپس در <b>Hiddify</b>، <b>v2rayNG</b> یا <b>NekoBox</b> اضافه کنید.\n\n"
            "<blockquote expandable>{blocks}</blockquote>"
        ),
        "v2ray_sub_plain": "ساده (Plain)",
        "v2ray_sub_base64": "Base64",
        "v2ray_empty_cat": "در حال حاضر کانفیگ معتبری در این دسته موجود نیست.",
        "v2ray_empty_proto": "در حال حاضر کانفیگی برای این پروتکل موجود نیست.",
        "v2ray_invalid_cat": "دسته نامعتبر است.",
        "v2ray_unsupported_proto": "پروتکل پشتیبانی نمی‌شود.",
        "v2ray_unknown_action": "عملیات نامعتبر است.",
        "v2ray_sending_pack": "در حال ارسال فایل...",
        # Status
        "status_title": "📊 وضعیت بروزرسانی",
        "status_mtproto": "✈️ پروکسی تلگرام (MTProto)",
        "status_v2ray": "🛡️ کانفیگ‌های V2Ray",
        "status_state": "وضعیت",
        "status_last_ok": "بروزرسانی",
        "status_last_chk": "بررسی",
        "status_available": "تعداد یکتای فعال",
        "status_categories": "جزئیات دسته‌ها",
        "status_note": "توضیح",
        "status_note_delayed": "بروزرسانی منبع با تاخیر مواجه شده؛ آخرین دیتاست معتبر در دسترس است.",
        "status_note_partial": "برخی دسته‌ها به‌روز نشدند؛ داده‌های معتبر قبلی حفظ شده‌اند.",
        "status_never": "هرگز",
        "status_val_ok": "🟢 فعال",
        "status_val_unchanged": "🟢 به‌روز",
        "status_val_partial": "🟡 ناقص",
        "status_val_error": "🔴 خطا",
        "status_val_pending": "⚪ در انتظار",
        # Help / Guide & VPN Apps
        "help_text": (
            "📘 <b>راهنما و دانلود فیلترشکن</b>\n\n"
            "<blockquote expandable>"
            "<b>✈️ اتصال به پروکسی تلگرام (MTProto)</b>\n"
            "۱. وارد بخش <b>پروکسی تلگرام</b> شوید و یک دسته را انتخاب کنید.\n"
            "۲. روی دکمه هر سرور بزنید و گزینه <b>Connect Proxy</b> را تایید کنید."
            "</blockquote>\n\n"
            "<blockquote expandable>"
            "<b>🛡️ استفاده از کانفیگ و لینک اشتراک V2Ray</b>\n"
            "۱. یکی از برنامه‌های <b>Hiddify</b>، <b>v2rayNG</b> یا <b>MahsaNG</b> را از زیر دانلود کنید.\n"
            "۲. کانفیگ یا لینک اشتراک را با یک لمس کپی کنید.\n"
            "۳. در برنامه روی <b>+</b> بزنید و گزینه <b>Import from Clipboard</b> را انتخاب کنید."
            "</blockquote>\n\n"
            "<blockquote expandable>"
            "<b>⚠️ نکات امنیتی</b>\n"
            "پروکسی‌ها و کانفیگ‌های عمومی توسط اشخاص ثالث اداره می‌شوند. "
            "از ارسال اطلاعات حساس مالی یا شخصی خودداری کنید؛ عملکرد روی هر اپراتور ممکن است متفاوت باشد."
            "</blockquote>\n\n"
            "برای دانلود مستقیم نسخه رسمی، یکی از برنامه‌های زیر را انتخاب کنید:"
        ),
        "vpn_download_text": (
            "📥 <b>{name}</b>\n\n"
            "اپلیکیشن <b>{name}</b> را می‌توانید به‌طور مستقیم از طریق لینک زیر دانلود کنید:\n"
            "<code>{url}</code>"
        ),
        "unsupported_lang": "زبان پشتیبانی نمی‌شود.",
    },
}

_CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "resilient": "Resilient",
        "top100": "Top 100",
        "stable": "Stable",
        "fast": "Fast",
        "faketls": "FakeTLS",
        "verified": "Verified",
        "secure": "Secure",
    },
    "fa": {
        "resilient": "مقاوم",
        "top100": "۱۰۰ برتر",
        "stable": "پایدار",
        "fast": "سریع",
        "faketls": "FakeTLS",
        "verified": "تاییدشده",
        "secure": "امن",
    },
}

_PROXY_TYPE_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "faketls": "FakeTLS",
        "secure": "Secure",
        "classic": "Classic",
    },
    "fa": {
        "faketls": "FakeTLS",
        "secure": "امن (dd)",
        "classic": "کلاسیک",
    },
}


def normalize_lang(lang: str | None) -> str:
    """Return 'en' or 'fa', defaulting to 'en'."""
    if isinstance(lang, str):
        cleaned = lang.strip().lower()
        if cleaned in SUPPORTED_LANGUAGES:
            return cleaned
    return "en"


def t(lang: str | None, key: str, **kwargs: object) -> str:
    """Look up a localized template string and format optional placeholders."""
    code = normalize_lang(lang)
    table = _STRINGS[code]
    template = table.get(key) or _STRINGS["en"][key]
    if kwargs:
        return template.format(**kwargs)
    return template


def bidi_ltr(text: str) -> str:
    """Wrap LTR badges/numbers in Unicode LRI..PDI isolates for clean Persian RTL."""
    return f"\u2066{text}\u2069"


def country_flag(code: str | None) -> str:
    """Convert an ISO-3166 alpha-2 country code (e.g. 'DE') into its flag emoji."""
    if not code or len(code.strip()) != 2:
        return "🌐"
    clean = code.strip().upper()
    if not (clean[0].isascii() and clean[0].isalpha() and clean[1].isascii() and clean[1].isalpha()):
        return "🌐"
    return chr(0x1F1E6 + ord(clean[0]) - ord("A")) + chr(0x1F1E6 + ord(clean[1]) - ord("A"))


def localize_status(status: str | None, lang: str = "en") -> str:
    """Return a localized health badge for a source status string."""
    key = (status or "pending").strip().lower()
    str_key = f"status_val_{key}"
    code = normalize_lang(lang)
    if str_key in _STRINGS[code]:
        return _STRINGS[code][str_key]
    return _STRINGS[code]["status_val_pending"]


def localize_category(category: str, lang: str = "en") -> str:
    """Return a human-friendly localized category label."""
    code = normalize_lang(lang)
    key = category.strip().lower()
    return _CATEGORY_LABELS[code].get(key, category)


def localize_proxy_type(proxy_type: str | None, lang: str = "en") -> str:
    """Return a localized display name for an MTProto proxy type."""
    code = normalize_lang(lang)
    key = (proxy_type or "").strip().lower()
    if key in _PROXY_TYPE_LABELS[code]:
        return _PROXY_TYPE_LABELS[code][key]
    return t(code, "mtproto_verified_fallback")


def format_relative_time(iso_ts: str | None, lang: str = "en") -> str:
    """Format an ISO-8601 UTC timestamp as human-friendly relative time."""
    code = normalize_lang(lang)
    if not iso_ts:
        return t(code, "status_never")
    raw = iso_ts.strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        delta_sec = int((datetime.now(timezone.utc) - parsed).total_seconds())
    except ValueError:
        return raw

    if delta_sec < 0:
        return "لحظاتی پیش" if code == "fa" else "Just now"
    if delta_sec < 60:
        return "لحظاتی پیش" if code == "fa" else "Just now"
    if delta_sec < 3600:
        mins = delta_sec // 60
        if code == "fa":
            return f"{str(mins).translate(_PERSIAN_DIGITS)} دقیقه پیش"
        return f"{mins}m ago"
    if delta_sec < 86400:
        hours = delta_sec // 3600
        if code == "fa":
            return f"{str(hours).translate(_PERSIAN_DIGITS)} ساعت پیش"
        return f"{hours}h ago"
    days = delta_sec // 86400
    if code == "fa":
        return f"{str(days).translate(_PERSIAN_DIGITS)} روز پیش"
    return f"{days}d ago"
