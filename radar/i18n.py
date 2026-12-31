"""Язык интерфейса бота.

Русский по умолчанию, английский по выбору. Выбор хранится у пользователя
и спрашивается один раз: при первом запуске у новых, при первом обращении
после обновления — у тех, кто пользовался ботом раньше.

Как это устроено и почему именно так:

* строки лежат в одном словаре, а не рядом с кодом. Тексты были разбросаны
  по модулям, и перевод «по месту» гарантированно оставил бы половину
  интерфейса на русском — незаметно, потому что каждый отдельный экран
  выглядел бы переведённым;
* отсутствующий перевод возвращает русский вариант, а не ключ и не пустоту.
  Английский появляется постепенно, и человек в худшем случае увидит
  русскую строку среди английских — это неприятно, но понятно, в отличие
  от `menu.title.short` посреди сообщения;
* сообщения об опасности переводятся в первую очередь: если система
  умеет говорить по-английски, то начинать надо с того, ради чего она
  существует, а не с настроек.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("radar.i18n")

RU = "ru"
EN = "en"
UK = "uk"
FA = "fa"
ZH = "zh"
# Языки интерфейса — те же, что в приложении HydraVPN (с 5.9.6).
LANGUAGES = (RU, EN, UK, FA, ZH)
DEFAULT = RU

TITLES = {
    RU: "🇷🇺 Русский", EN: "🇬🇧 English", UK: "🇺🇦 Українська",
    FA: "🇮🇷 فارسی", ZH: "🇨🇳 简体中文",
}

# Словарь. Ключ — короткое имя строки, значение — перевод на английский.
# Русский текст живёт в самих вызовах как запасной вариант: так его видно
# при чтении кода, и ни одна строка не может «потеряться» без перевода.
EN_STRINGS: dict[str, str] = {
    # --- выбор языка ---
    "lang.ask": "Choose your language / Выберите язык",
    "lang.saved": "Language set to English.",
    "lang.button": "🌍 Language",

    # --- главное меню ---
    "menu.locations": "📍 My locations",
    "menu.weather": "🌤 Weather",
    "menu.alerts": "⚙️ Notifications",
    "menu.suggest": "📢 Suggest a source",
    "menu.invite": "🔗 Invite",
    "menu.digest": "📰 Branch archive",
    "menu.sos": "🆘 SOS",
    "menu.assistant": "🧠 AI assistant",
    "menu.manage": "🛠 Management",
    "menu.about": "ℹ️ About",
    "menu.history": "📖 History",
    "menu.media": "🎬 Download video",
    "menu.partners": "🤝 Partner projects",
    "menu.groups": "💬 S.H.I.E.L.D. channels",
    "groups.title": "💬 <b>Our channels</b>",
    "groups.hint": "Tap a channel to open it. Some of them admit by request — "
                   "the channel administrators approve it.",
    "groups.empty": "There are no channels to join yet.",
    "menu.home": "🏠 Main menu",
    "menu.back": "◀️ Back",

    # --- проверка ссылок ---
    "linkcheck.off": "Link checking is disabled.",
    "linkcheck.usage": "🔍 Send a link after the command:\n"
                       "<code>/check https://example.com/page</code>",
    "linkcheck.working": "⏳ Checking the link…",
    "linkcheck.slow_down": "⚠️ Too many checks in a row. Wait a minute.",
    "linkcheck.limit": "🔒 The daily limit of checks is used up "
                       "(200 per day).\n\nA subscription removes the "
                       "limit. Danger alerts are free always and do not "
                       "depend on it.",
    "linkcheck.left": "Left today",
    "linkcheck.unlimited": "Checks without a daily limit — with the subscription.",
    "linkcheck.section": "🔍 <b>Link checking</b>\n\n"
                         "Analyses an address for fraud signs: homoglyphs "
                         "imitating a brand, someone else's domain, "
                         "redirects, domain age, Safe Browsing lists.",
    "menu.linkcheck": "🔍 H.Y.D.R.A. link scanner",
    "menu.music": "🎵 Music",
    "menu.sub_button": "💳 Subscription — unlimited checks",
    "help.cmd_linkcheck": "/check &lt;link&gt; — H.Y.D.R.A. SCANNER: check a link for scam signs",
    "help.cmd_music": "/mymusic — my music and playlists",
    "help.cmd_findmusic": "/findmusic &lt;query&gt; — search the music catalog\n"
                         "/catalog — music catalog",
    "manage.subscription": "💳 Subscription",
    "settings.tz.label": "🕓 Time zone",

    # --- VPN (5.0) ---
    "menu.vpn": "🔐 VPN",
    "vpn.title": "🔐 <b>VPN</b>",
    "vpn.unavailable": "The administrator hasn't set this section up yet.",
    "vpn.link_button": "📋 Subscription link",
    "vpn.gone": "The account is missing from the panel — request access again.",
    "vpn.ask_button": "📨 Request access",
    "vpn.devices_limit": "📱 Devices per subscription: up to {n}",
    "vpn.app_button": "📱 Connect an app",
    "vpn.app_nothing": "You need issued access first.",
    "vpn.app_title": "📱 <b>Connecting an app</b>",
    "vpn.app_code": "Code: <code>{code}</code>\nOne-time, valid for 5 minutes. Enter it in HydraVPN (\"Bot account\") together with the server address.",
    "vpn.app_server": "Server address: <code>{url}</code>",
    "vpn.app_devices": "Connected devices: {n}",
    "vpn.app_revoke": "🔌 Disconnect all devices",
    "vpn.app_revoked": "Devices disconnected: {n}",
    "vpn.pending": "⏳ Your request has been sent and awaits an administrator.",
    "vpn.denied": "Your previous request was declined. You can send a new one.",
    "vpn.intro": "VPN access is granted by an administrator. "
                 "Send a request — the answer will arrive here.",
    "vpn.sent": "Request sent.",
    "vpn.link_title": "🔐 <b>Your subscription link</b>",
    "vpn.setup_steps": "<b>How to connect:</b>\n"
                       "1. Install a client that supports subscriptions: "
                       "HydraVPN or v2rayNG on Android, Streisand or Happ "
                       "on iPhone, Hiddify or v2rayN on a computer.\n"
                       "2. Add the subscription using the link above — "
                       "\"import from clipboard\" or \"add subscription\".\n"
                       "3. Refresh the subscription and pick a server.\n\n"
                       "The link is your key: don't forward it. The same "
                       "link works on all of your devices.",
    "vpn.key_title": "🔐 <b>Your key</b>",
    "vpn.config_title": "🔐 <b>Your settings link</b>",
    "vpn.key_steps": "<b>How to connect:</b>\n"
                     "1. Install Outline Client or any Shadowsocks client.\n"
                     "2. Copy the key above and add it to the client.\n\n"
                     "The key is your access: don't forward it.",
    "vpn.config_steps": "<b>How to connect:</b>\n"
                        "1. Install WireGuard (or AmneziaWG).\n"
                        "2. Open the link above and download the settings "
                        "file — the link is <b>one-time</b>, it won't open "
                        "a second time.\n"
                        "3. Import the file into the app.\n\n"
                        "Need it again? Tap the button once more and the "
                        "bot will issue a new link.",
    "vpn.hydra_button": "⬇️ HydraVPN for Android",
    "vpn.no_access": "Access hasn't been granted.",
    "vpn.denied_note": "🔐 Your VPN request was declined by an administrator.",
    "vpn.until": "Valid until {until} ({left} days left)",
    "vpn.forever": "Valid: no expiry",
    "vpn.traffic": "Traffic: {used} of {limit}",
    "vpn.traffic_free": "Traffic: {used}, unlimited",
    "vpn.disabled": "⛔ Access is disabled",
    "vpn.buy_button": "💳 Buy access",
    "vpn.external_buy_button": "💳 Buy VPN subscription in the bot",
    "vpn.plans_title": "💳 <b>VPN plans</b>\n\nRenewal keeps the same key "
                       "and adds the days to what you have left.",
    "vpn.order_title": "🧾 <b>Order</b> <code>{id}</code>",
    "vpn.order_pay": "Pay the invoice with the button below, then tap \"I've paid\".",
    "vpn.pay_button": "💳 Pay",
    "vpn.paid_button": "✅ I've paid",
    "vpn.order_manual": "Payment is confirmed by an administrator. Access will "
                        "arrive here right after confirmation.",
    "vpn.cancel_order": "✖️ Cancel order",
    "vpn.order_done": "✅ Payment received, access is open.",
    "vpn.not_paid": "The payment hasn't arrived yet. Try again in a minute.",
    "link.button": "🔗 Linked networks",
    "link.title": "🔗 <b>Linked networks</b>",
    "link.intro": "One account in every network: addresses and settings are shared, "
                  "alerts arrive there too. You can link VK, MAX and Discord.",
    "link.linked": "linked",
    "link.unlink": "✖️ Unlink",
    "link.get_code": "🔑 Get a code",
    "link.unlinked": "Unlinked.",
    "link.unavailable": "Linking is not available right now.",
    "link.code_any": "Your code: {code}\nSend it to the bot in another network — in "
                     "Telegram as /link {code}, in VK, MAX or Discord just the code. "
                     "The code is valid for 10 minutes.",
    "link.enter_hint": "<i>Got a code in another network? Send it here as</i> "
                       "<code>/link CODE</code>.",
    "link.confirm": "Link this account with the account that has {nets}?\n\n"
                    "Addresses and settings become shared and alerts arrive in all "
                    "linked networks. If someone else sent you this code, decline: "
                    "they would get access to your addresses.",
    "link.answer": "Reply \"yes\" or \"no\".",
    "link.yes": "✅ Link",
    "link.no": "✖️ Decline",
    "link.done": "✅ Accounts linked. Addresses and settings are now shared, alerts "
                 "arrive in all linked networks. To unlink — /unlink.",
    "link.declined": "OK, the accounts are not linked.",
    "link.notice": "🔗 {net} has been linked to your account. If it wasn't you, "
                   "unlink it: /unlink in that network or \"Linked networks\" in the "
                   "Telegram bot settings.",
    "link.unlinked_net": "Unlinked: this account is no longer connected to the others.",
    "link.not_linked": "This account is not linked to anything.",
    "text.about": "Radar watches city threats and utility outages at your addresses "
                  "and sends only what concerns them.",
    "text.has_addresses": "Addresses are set — alerts for them arrive here.",
    "text.no_addresses": "No addresses yet. Add the first one: /address street, house, "
                         "city — or send a geolocation.",
    "text.commands": "/address street, house, city — add an address\n"
                     "/addresses — my addresses, /remove N — delete\n"
                     "/link — link with Telegram, VK, MAX or Discord\n"
                     "/unlink — unlink this account\n"
                     "/status — is monitoring running\n"
                     "/panel — web panel sign-in code (moderators)\n"
                     "/lang ru — по-русски",
    "text.disclaimer": "The system does not replace official warning channels.",
    "text.status_ok": "✅ Monitoring is running.",
    "text.status_bad": "🚨 Monitoring has been silent for about {minutes} min. "
                       "The administrators have been notified.",
    "text.already": "ℹ️ This address is already saved: {name}.",
    "text.confirm_address": "Found: {place}\nSave this address? Reply \"yes\" or \"no\". "
                            "If it's wrong, be more specific: /address street, house, city.",
    "text.limit": "❌ Address limit reached ({limit}).",
    "text.saved": "🏠 Address saved: {name}. Alerts for it will arrive here.",
    "text.no_street": "⚠️ The street was not determined — utility outage alerts for "
                      "the address may be inaccurate.",
    "text.empty": "No addresses yet. /address street, house, city",
    "text.list": "Your addresses:",
    "text.remove_hint": "Delete: /remove N",
    "text.geo_failed": "Could not determine the address. Try again later.",
    "text.not_saved": "OK, not saved.",
    "text.not_found": "Address not found. Be more specific: street, house, city — or send "
                      "a geolocation.",
    "text.no_such": "No such number. /addresses — the list.",
    "text.removed": "Deleted: {name}.",
    "text.lang_set": "Reply language: English.",
    "panel.off": "The web panel is turned off.",
    "panel.denied": "The web panel is for moderators and above.",
    "panel.code": "Web panel sign-in code: {code}\nOne-time, valid for 5 minutes. Enter it "
                  "on the panel's sign-in page. If you didn't request it, do nothing.",
    "panel.notice": "🔐 A web panel sign-in code was requested from {net}. If it wasn't "
                    "you, unlink that network (/unlink).",
    "vpn.gb": "GB",
    "vpn.mb": "MB",

    # --- RustDesk ---
    "menu.rustdesk": "🖥 RustDesk",
    "rustdesk.title": "🖥 <b>RustDesk</b>",
    "rustdesk.info_button": "📋 Address and key",
    "rustdesk.conn_button": "🔌 Connections right now",
    "rustdesk.info_title": "📋 <b>Connection details</b>",
    "rustdesk.no_subscription": "⭐️ <b>Address and key — with a subscription</b>\n\n"
                                "The subscription unlocks your own RustDesk "
                                "server, unlimited video downloads, and all "
                                "digest topics. Danger alerts stay free "
                                "always.",
    "manage.chats": "🛡 Chats",
    "rustdesk.setup_steps": "<b>How to add a device:</b>\n"
                            "1. Install RustDesk (button below).\n"
                            "2. Tap ⚙️ → \"Network\" → \"ID/Relay Server\".\n"
                            "3. Paste the ID Server, Relay Server and Key "
                            "from this message.\n"
                            "4. Save — do this on both devices: the one "
                            "you connect from and the one you connect to.",

    # --- оповещения: самое важное ---
    "alert.danger": "DANGER",
    "alert.utility": "Utilities and outages",
    "alert.all_clear": "All clear",
    "alert.matched": "Matched locations",
    "alert.citywide": "citywide",
    "alert.whitelist.title": "Mobile internet",
    "alert.whitelist.body": (
        "During an air threat operators switch to allow-lists: only "
        "government services, banks, maps and taxi keep working. "
        "Messengers and social networks may not open. Home wired internet "
        "and Wi-Fi usually keep working. For urgent contact use calls and SMS."
    ),
    "alert.not_official": "This system does not replace official warning channels.",
    "alert.read_source": "Read the source",
    "alert.no_ai": "(no AI)",

    # --- партнёрские проекты ---
    "partners.empty": "The list is empty for now.",
    "partners.promo": "🎁 Get a promo code",
    "partners.promo.issued": "Issued",
    "partners.promo.kept": "The code is yours: pressing again shows the same one.",

    # --- медиа ---
    "media.title": "🎬 Video download",
    "media.prompt": "Send a link — I will offer quality options and send the file.",
    "media.limit": "Sending limit",
    "media.quota.left": "Downloads left today",
    "media.quota.spent": "Daily limit reached",
    "media.quota.unlimited": "Unlimited until",
    "media.quota.buy": "⭐️ Unlimited for a month",
    "media.too_big": "The file is larger than the limit.",
    "media.looking": "🔎 <b>Looking at the link…</b>",
    "media.slow_probe": "❌ The site did not answer within 120 seconds.",
    "media.pick_quality": "🎯 <b>Choose a quality:</b>",
    "media.pick_note": "<i>Sending limit is {limit} MB. Options marked ⚠️ will not fit.</i>",
    "media.btn_text": "📝 Description text",
    "media.btn_cancel": "❌ Cancel",
    "media.cancelled": "Download cancelled.",
    "media.busy": "⏳ Another download is already running. Please wait — "
                  "simultaneous downloads overload the server.",
    "media.no_file": "❌ The file was not created.",
    "media.sending": "📤 <b>Sending to Telegram…</b>",
    "img.downloading": "🖼 <b>Downloading the image…</b>",
    "img.looking": "🖼 <b>Looking for images in the post…</b>",
    "img.none_found": "🖼 No images were found in this post.\n"
                      "<i>A private post will not show them to a browser without "
                      "logging in either.</i>",
    "img.in_post": "Images in the post",
    "img.not_sent": "❌ The image was downloaded but could not be sent.",
    "zip.too_long": "📏 <b>The video is longer than can be sent as a file "
                    "({limit} MB), and there is nothing to compress it with.</b>",
    "zip.full_note": "Full version by link — up to {gb} GB, lives {hours} h.",
    "zip.offer": "🗜 <b>The video will not fit: {size} MB with a limit of "
                 "{limit} MB.</b>",
    "zip.free_line": "Free: compress to {height}p — roughly {limit} MB, takes "
                     "<b>{time}</b> — the single-board computer's CPU is weak, and "
                     "compression runs at low priority so alerts are not delayed.",
    "zip.btn_zip": "🗜 Compress to {height}p ({time}) — free",
    "zip.btn_full": "⭐️ Full version by link — up to {gb} GB",
    "zip.btn_other": "◀️ Choose another quality",
    "zip.running": "🗜 <b>Compressing to {height}p</b>",
    "zip.running_pct": "🗜 <b>Compressing to {height}p</b> — {pct}%",
    "zip.time_note": "Takes {time}. Alerts run as usual meanwhile.",
    "sub.needed_title": "⭐️ <b>The full version comes with the subscription</b>",
    "sub.needed_line": "The whole file, {label} quality, by a link — up to "
                       "{gb} GB for {hours} h.",
    "sub.needed_note": "The subscription opens this, video downloads without "
                       "a daily cap, and all news digest topics. Danger alerts "
                       "are free always.",
    "sub.btn": "💳 Subscribe",
    "linkcheck.choice": "🔗 <b>What should I do with the link?</b>",
    "linkcheck.btn_check": "🔍 Check it",
    "linkcheck.btn_video": "🎬 Download video",
    "linkcheck.btn_images": "🖼 Images from the post",
    "linkcheck.btn_nothing": "❌ Nothing",
    "drop.preparing": "🔗 <b>Preparing the download link…</b>",
    "drop.ready_size": "Size",
    "drop.ready_note": "larger than the Telegram limit, so the file is given "
                       "as a link.",
    "drop.download": "⬇️ Download the file",
    "drop.ttl": "<i>The link lives {hours} h, after that the file is deleted "
                "from the server.</i>",
    "drop.too_large": "⚠️ The file is over {gb} GB — such files are not shared "
                      "by link. Choose a lower quality.",
    "drop.over_limit": "⚠️ <b>The file is over the Telegram limit.</b>",

    # --- подборки ---
    "digest.title": "News digests",
    "digest.buy": "⭐️ Subscribe",
    "digest.sources": "Sources",

    "digest.staff": "🛠 <b>Staff access</b> — all topics are open, no payment.",
    "digest.extra_days": "Paid days on top of that",
    "digest.paid": "Subscription active, days left",
    "digest.covers_media": "It also lifts the daily video download limit.",
    "digest.free": "Topics available for free",
    "digest.upsell": "A subscription opens all of them.",
    "digest.topics": "Your topics",
    "digest.no_topics": "No topics selected — the digest will not arrive.",
    "digest.times": "Delivery time",
    "digest.free_always": (
        "Danger alerts, utilities, weather and SOS stay free at all times "
        "and do not depend on the subscription."
    ),

    # --- названия тематик ---
    "topic.city": "City and government",
    "topic.incidents": "Incidents",
    "topic.utilities": "Utilities and infrastructure",
    "topic.transport": "Transport",
    "topic.health": "Health",
    "topic.education": "Education",
    "topic.social": "Social",
    "topic.economy": "Economy and business",
    "topic.culture": "Culture and leisure",
    "topic.weather_nature": "Weather and nature",
    "topic.region": "Region",
    "topic.federal": "National",
    "topic.it": "IT and games",
    "topic.science": "Science and tech",
    "topic.sport": "Sport",
    "topic.hobby": "Hobbies and cars",
    "topic.cinema": "Films and series",
    "topic.finance": "Money and markets",

    # --- погода ---
    "weather.feels": "feels like",
    "weather.wind": "wind",
    "weather.humidity": "humidity",
    "weather.sunrise": "sunrise",
    "weather.sunset": "sunset",
    "weather.now": "now",
    "weather.today": "today",
    "weather.tomorrow": "tomorrow",
    "weather.hour_suffix": "h",
    "weather.error.no_coords": "no coordinates — send your location again",
    "weather.error.bad_status": "the weather service returned code",
    "weather.error.fetch_failed": "failed to get the weather",
    "weather.error.no_data": "no weather data",

    # --- погода: описания кодов WMO ---
    "weather.wmo.0": "clear sky",
    "weather.wmo.1": "mostly clear",
    "weather.wmo.2": "partly cloudy",
    "weather.wmo.3": "overcast",
    "weather.wmo.45": "fog",
    "weather.wmo.48": "depositing rime fog",
    "weather.wmo.51": "light drizzle",
    "weather.wmo.53": "drizzle",
    "weather.wmo.55": "dense drizzle",
    "weather.wmo.56": "light freezing drizzle",
    "weather.wmo.57": "dense freezing drizzle",
    "weather.wmo.61": "slight rain",
    "weather.wmo.63": "rain",
    "weather.wmo.65": "heavy rain",
    "weather.wmo.66": "light freezing rain",
    "weather.wmo.67": "heavy freezing rain",
    "weather.wmo.71": "slight snow",
    "weather.wmo.73": "snow",
    "weather.wmo.75": "heavy snow",
    "weather.wmo.77": "snow grains",
    "weather.wmo.80": "slight rain showers",
    "weather.wmo.81": "rain showers",
    "weather.wmo.82": "violent rain showers",
    "weather.wmo.85": "slight snow showers",
    "weather.wmo.86": "heavy snow showers",
    "weather.wmo.95": "thunderstorm",
    "weather.wmo.96": "thunderstorm with slight hail",
    "weather.wmo.99": "thunderstorm with heavy hail",

    # --- погода картинкой ---
    "weather.image.title": "Weather",
    "weather.image.feels_like": "feels like",
    "weather.image.gusts_to": "gusts up to",
    "weather.image.humidity": "humidity",
    "weather.image.mmhg": "mmHg",
    "weather.image.ms": "m/s",
    "weather.image.now": "now",
    "weather.sky.night": "night",
    "weather.sky.dawn": "dawn",
    "weather.sky.day": "day",
    "weather.sky.dusk": "dusk",

    # --- роза ветров ---
    "wind.n": "northerly",
    "wind.ne": "north-easterly",
    "wind.e": "easterly",
    "wind.se": "south-easterly",
    "wind.s": "southerly",
    "wind.sw": "south-westerly",
    "wind.w": "westerly",
    "wind.nw": "north-westerly",

    # --- сила ветра ---
    "wind.calm": "calm",
    "wind.light": "light",
    "wind.moderate": "moderate",
    "wind.fresh": "fresh",
    "wind.strong": "strong",
    "wind.storm": "stormy",

    # --- фазы луны ---
    "moon.new": "new moon",
    "moon.waxing_crescent": "waxing crescent",
    "moon.first_quarter": "first quarter",
    "moon.waxing_gibbous": "waxing gibbous",
    "moon.full": "full moon",
    "moon.waning_gibbous": "waning gibbous",
    "moon.last_quarter": "last quarter",
    "moon.waning_crescent": "waning crescent",

    # --- SOS ---
    "sos.overview": "🆘 Emergency help",
    "sos.no_contacts": (
        "No trusted contacts yet. Add someone who will receive your location "
        "if you press the SOS button."
    ),
    "sos.contacts": "Trusted contacts",
    "sos.ready": "ready to receive the signal",
    "sos.pending": "not confirmed — has not opened the bot",
    "sos.none_confirmed": (
        "⚠️ No contact is confirmed. Telegram does not let a bot write first — "
        "the contact must open the bot via your link. Until then the signal "
        "goes to the system administrators."
    ),
    "sos.add": "➕ Add a contact",
    "sos.fire": "🆘 Send the signal",
    "sos.title": "🆘 SOS",
    "sos.send": "🆘 Send an alert",
    "sos.stop": "✅ Cancel the alert",
    "sos.sent": "Alert sent to your contacts.",

    # --- журнал ---
    "history.title": "📖 History",
    "history.empty": "Nothing was sent to you in the last 30 days.",
    "history.note": (
        "That does not mean the bot was idle: it means nothing happened "
        "near your locations."
    ),
    "history.trimmed": "Showing the most recent entries.",

    # --- настройки ---
    "settings.title": "⚙️ Notifications",
    "settings.prompt": "Choose which events to receive and the weather mode.",
    "settings.quiet": "Quiet hours",
    "settings.weather_mode": "Weather mode",
    "settings.weather_view": "Weather view",

    # --- общее ---
    "common.cancelled": "✅ Cancelled.",
    "common.only_superadmin": "⛔️ Superadministrator only.",
    "common.error": "Something went wrong — try again later.",
    "common.insufficient_rights": "Insufficient permissions.",

    # --- справка (/help) ---
    "help.title": "How it works",
    "help.step1": (
        "1. Send your location (paperclip → Location) — this adds a location. "
        "You can add as many as you like."
    ),
    "help.step2": (
        "2. Military threats (drones, missile danger) arrive as one citywide "
        "message covering all your locations in it."
    ),
    "help.step3": "3. Utility outages are searched by address — street and house number.",
    "help.step4": "4. Locations closer than 1 km to each other are merged into one summary.",
    "help.commands_title": "Commands",
    "help.cmd_basic": "/menu — menu - /id — your ID and role - /cancel — reset input",
    "help.cmd_partner": "/partner — partner project",
    "help.cmd_assistant": "/ai &lt;question&gt; — ZOLA ANALYTICS: AI assistant - /aireset — clear context",
    "help.cmd_quota": "/quota — Gemini quota usage",
    "help.cmd_admin1": "/stats — system statistics - /models — Gemini models",
    "help.cmd_admin2": "/digest — BRANCH ARCHIVE: news digests - /sos — SOS button",
    "help.cmd_admin3": "/media — download video by link - /panel — web panel",
    "help.cmd_super1": (
        "/features — system features\n"
        "/logs — logs - /logtail — recent lines - /logclear — clear"
    ),
    "help.cmd_super2": "/perf — cycle time and resources - /bench — AI provider comparison",
    "help.cmd_super3": (
        "/keys — keys and settings - /provider — choose provider\n"
        "/network — network and proxy - /backup — backup"
    ),

    # --- приветствие и общие подписи ---
    "app.title": "Radar",
    "shield.header": "S.H.I.E.L.D. // RADAR CITY INTELLIGENCE",
    "shield.access": "CLEARANCE",
    "shield.codename": "HELICARRIER ONLINE",
    "shield.branch": "MULTIVERSE BRANCH",
    "help.protocols_title": "S.H.I.E.L.D. PROTOCOLS",
    "help.protocols_note": "H.Y.D.R.A. never sleeps: verify sources and links with the protocols below.",
    "greeting.assistant": (
        "🧠 <i>The AI assistant is active: write a question in the chat "
        "or use /ai.</i>"
    ),
    "greeting.no_key": (
        "⚠️ <i>GEMINI_API_KEY is not set — heuristic analysis is running "
        "without AI.</i>"
    ),
    "restart.missed": (
        "🛠 <b>The bot was down for maintenance</b>\n\n"
        "Your message arrived while it was restarting and was not processed "
        "— please send it again.\n\n"
        "<i>Danger alerts were not lost: the bot re-reads its sources after "
        "every restart.</i>"
    ),
    "common.your_id": "🆔 Your ID",
    "common.role": "Role",
    "common.pinned_buttons": (
        "The <b>Menu</b> and <b>HydraSite</b> buttons are pinned below the "
        "input field."
    ),

    # --- роли ---
    "role.user": "👤 User",
    "role.moderator": "🛡 Moderator",
    "role.admin": "👑 Administrator",
    "role.superadmin": "⭐️ Superadministrator",

    # --- категории оповещений ---
    "category.bpla": "Drones / missile danger",
    "category.mchs": "Emergency service alerts",
    "category.jkh": "Utilities and network failures",
    "category.whitelist": "Warn about allow-lists",

    # --- настройки: погода ---
    "settings.weather_button": "🌤 Weather",
    "settings.weather_mode.title": "⏱ <b>Weather mode</b>",
    "settings.weather_mode.prompt": "Choose an interval or set your own value.",
    "settings.weather.off": "off",
    "settings.weather.every": "every",
    "settings.weather.at": "at",
    "settings.weather.minutes": "min",
    "settings.weather.hours_short": "h",
    "settings.weather.hour": "hourly",
    "settings.weather.hours3": "every 3 hours",
    "settings.weather.hours6": "every 6 hours",
    "settings.weather.disable": "Turn off",
    "settings.weather.own_interval": "Own interval",
    "settings.weather.fixed_time": "At a fixed time",
    "settings.weather.disabled": "Weather turned off",
    "settings.weather.interval_set": "Interval",
    "settings.weather.ask_time": (
        "⏰ Enter the time in <code>HH:MM</code> format (for example, 08:30):"
    ),
    "settings.weather.ask_interval": (
        "⏱ Enter an interval: <code>45</code> (minutes) or <code>2h</code> (hours):"
    ),
    "settings.weather.bad_time": (
        "❌ Wrong format. Example: <code>08:30</code>. /cancel to abort."
    ),
    "settings.weather.bad_interval": (
        "❌ Enter a number of minutes, or something like <code>2h</code>."
    ),
    "settings.weather.range": "❌ The interval must be between 15 minutes and 24 hours.",
    "settings.weather.daily_at": "✅ Weather will arrive daily at",
    "settings.weather.interval_ok": "✅ Interval",

    # --- настройки: вид погоды ---
    "settings.wformat.title": "🖼 <b>Weather summary format</b>",
    "settings.wformat.now": "Currently",
    "settings.wformat.text": "text",
    "settings.wformat.image": "image",
    "settings.wformat.image_all": "image (for everyone)",
    "settings.wformat.as_text": "📄 As text",
    "settings.wformat.as_image": "🖼 As an image",
    "settings.wformat.forced": (
        "Personal choice is temporarily unavailable. When the administration "
        "lifts the global setting, your previous choice comes back."
    ),
    "settings.wformat.why": (
        "An image is clearer, but it will not load under mobile-internet "
        "restrictions — which is exactly the situation this system exists "
        "for. Text always gets through."
    ),
    "settings.wformat.off": "Weather as an image is turned off.",
    "settings.wformat.label": "🖼 Weather format",

    # --- настройки: виджет погоды ---
    "settings.wwidget.label": "📱 Weather widget",
    "settings.wwidget.on": "on",
    "settings.wwidget.off": "off",
    "settings.wwidget.enabled": "📱 Weather widget enabled",
    "settings.wwidget.disabled": "📄 Weather widget disabled — forecasts arrive as messages",

    # --- настройки: тихие часы ---
    "settings.quiet.title": "🌙 <b>Quiet hours</b>",
    "settings.quiet.label": "🌙 Quiet hours",
    "settings.quiet.prompt": (
        "Send an interval, for example <code>23:00-07:00</code>.\n"
        "A \"-\" turns quiet hours off."
    ),
    "settings.quiet.always": (
        "<b>Military threats and emergency alerts always get through</b> — "
        "only utilities and weather are held back."
    ),
    "settings.quiet.bad_format": (
        "❌ Format: <code>23:00-07:00</code>. A \"-\" turns it off. /cancel to abort."
    ),
    "settings.quiet.cleared": "✅ Quiet hours turned off.",
    "settings.quiet.set": "✅ Quiet hours",
    "settings.quiet.note": (
        "<i>Military threats and emergency alerts will arrive at any time.</i>"
    ),
    "settings.quiet.disabled": "Quiet hours are turned off.",
    "settings.quiet.none": "off",

    # --- предложение источника ---
    "suggest.title": "📢 <b>Suggest a source</b>",
    "suggest.prompt": (
        "Send the username of a public channel, for example "
        "<code>saratovzhkh</code>, or a link to it."
    ),
    "suggest.thematic": (
        "<i>Topic channels work too — gaming, sport, science: they go into "
        "the news digests.</i>"
    ),
    "suggest.closed": (
        "Suggestions are closed at the moment — the source list is curated "
        "by the administration."
    ),
    "suggest.sent": "✅ Channel @{channel} has been sent to the moderators.",
    "suggest.already": "ℹ️ The source is already in the list or in the queue.",
    "suggest.bad": "❌ Invalid channel username.",

    # --- общее (продолжение) ---
    "common.on": "Enabled",
    "common.off": "Disabled",
    "common.user_not_found": "User not found.",
    "common.cancel": "Cancel",
    "common.back": "◀️ Back",
    "common.cancel_x": "❌ Cancel",
    "common.yes": "✅ Yes",

    # --- экраны модератора: пользователи (с 4.9.9.3) ---
    "users.no_rights": "Not enough rights.",
    "users.not_found": "User not found.",
    "users.list_title": "👥 <b>Users</b> — {total} in total (page {page}/{pages})",
    "users.locations_count": "locations: {count}",
    "users.open_hint": "Tap a user to open their card.",
    "users.none": "none",
    "users.card_title": "👤 <b>User</b>",
    "users.nick": "Username",
    "users.role": "Role",
    "users.locations": "Locations",
    "users.categories": "Alert categories",
    "users.weather": "Weather",
    "users.settings_title": "⚙️ <b>User's alerts</b>",
    "users.self_role": "You cannot change your own role.",
    "users.role_denied": "Not enough rights for this role.",
    "users.role_changed": "Role changed: {role}",
    "users.role_notice": "ℹ️ Your role in Radar has been changed to {role}.",
    "users.delete_admins": "Deleting is available to administrators.",
    "users.delete_ask": "⚠️ Delete user {id} ({role}) together with all their locations?",
    "users.deleted_short": "User deleted",
    "users.deleted": "✅ User {id} deleted.",
    "users.invite_title": "🔗 <b>Invite link</b>",
    "users.invite_hint": "Whoever follows it gets the «User» role: their own "
                         "locations and alerts. Only the administration can "
                         "raise the role.",
    "users.default_city": "The default city is {city}.",
    "users.add_loc_title": "➕ <b>Location for</b>",
    "users.add_loc_prompt": "Send an address as text, for example "
                            "<code>Chapaeva street, 12</code>.",
    "users.add_loc_geo": "You can also forward or send a location — it will be "
                         "added to this user.",
    "users.cancel_hint": "/cancel — cancel.",
    "users.loc_added_notice": "📍 An administrator added a location for you: {name}.\n"
                              "Alerts for it are already on — you can manage it "
                              "under «My locations».",
    "users.loc_added": "✅ Location {name} added to user {id}.",
    "users.no_street": "The street was not determined — address-level utility "
                       "alerts may be inaccurate.",
    "users.back_to_user": "◀️ Back to the user",
    "users.gone_or_denied": "User not found or not enough rights.",
    "users.address_not_found": "Address not found. Be more specific — for example, "
                               "<code>Saratov, Chapaeva street, 12</code>. "
                               "/cancel — cancel.",
    "users.variants": "🔎 <b>Matches found: {count}</b>",
    "users.pick_one": "Pick the right one.",
    "users.list_stale": "The list is out of date, start again.",
    "users.adding": "Adding…",

    # --- клавиатуры модератора (с 4.9.9.3) ---
    "ucard.locs": "📍 Locations",
    "ucard.alerts": "⚙️ Alerts",
    "ucard.add_loc": "➕ Add a location",
    "ucard.weather": "🌤 User's weather",
    "ucard.delete": "🔨 Delete user",
    "ucard.back": "◀️ Back to the list",
    "ucard.locs_short": "loc.",
    "mod.queue": "📥 Source queue",
    "mod.list": "📋 Source list",
    "mod.check": "🔍 Check availability",
    "mod.add_channel": "➕ Add a channel",
    "mod.add_rss": "🌐 Add a news RSS feed",
    "mod.export": "⬇️ Download the list",
    "mod.import": "⬆️ Upload a list",
    "mod.back": "◀️ Back to management",
    "mod.approve": "✅ Accept",
    "mod.reject": "❌ Reject",

    # --- чаты под модерацией, часть администрации (с 4.9.9.3) ---
    "chats.title": "🛡 <b>Chats under moderation</b>",
    "chats.mod_on": "moderation on",
    "chats.mod_off": "moderation off",
    "chats.tap_hint": "Tap a group to open it.",
    "chats.mod_disabled": "Moderation is off — turn it on under «Features».",
    "chats.admins_only": "For the administration only.",
    "chats.add_hint": (
        "🛡 <b>Chats under moderation</b>\n\n"
        "No groups yet.\n\n"
        "<b>How to add the bot:</b>\n"
        "1. Open the group → «Members» → «Add».\n"
        "2. Find the bot by name and add it.\n"
        "3. Make it an administrator there and enable "
        "<b>«Delete messages»</b> and <b>«Ban users»</b>.\n"
        "4. Send <code>/modon</code> in the group — the chat will appear here.\n\n"
        "<b>Is the bot already in the group?</b> Then nothing needs adding: "
        "check that it is an administrator with these rights and send "
        "<code>/modon</code> in the group. Groups the bot was added to "
        "earlier do not announce themselves — Telegram only tells the bot "
        "about changes.\n\n"
        "<i>There is no need to change the privacy mode in @BotFather: an "
        "administrator receives all messages anyway. The bot writes nothing "
        "to those already in the group — the check is only for those who "
        "join after it is turned on.</i>"
    ),

    # --- экраны модератора: источники (с 4.9.9.3) ---
    "src.menu_text": "📡 <b>Sources</b>\n\nChannels and feeds are added here, "
                     "their availability is checked and user suggestions are "
                     "reviewed.",
    "src.queue_empty": "📥 The queue is empty.",
    "src.queue_item": "📥 <b>Queue: {count}</b>\nReviewing: {channel}",
    "src.approved": "Accepted",
    "src.rejected": "Rejected",
    "src.empty": "— empty —",
    "src.list_channels": "📋 <b>Telegram channels</b>",
    "src.list_feeds": "🌐 <b>RSS feeds</b>",
    "src.add_prompt": "➕ Send a channel username. Several at once — separated "
                      "by commas or new lines.",
    "src.added": "✅ Added: ",
    "src.skipped": "⚠️ Skipped: ",
    "src.nothing_added": "Nothing added",
    "src.rss_prompt": "🌐 Send the address of a news or official RSS feed "
                      "(for example <code>https://example.ru/rss</code>).",
    "src.feeds_added": "✅ Feeds added:",
    "src.no_valid": "⚠️ No valid addresses found.",
    "src.export_off": "Source export is disabled.",
    "src.preparing": "Preparing the file…",
    "src.import_off": "Source import is disabled.",
    "src.import_admins": "Importing is available to administrators.",
    "src.import_denied": "⛔️ Importing sources is available to administrators.",
    "src.none": "There are no sources.",
    "src.check_start": "Starting the check…",
    "src.checking": "🔍 Checking sources: <b>{total}</b>…",
    "src.check_denied": "⛔️ Checking sources is available to moderators and above.",
    "src.drop_hint": "Unavailable ones can be removed with the button below.",
    "src.drop_button": "🗑 Remove unavailable ({count})",
    "src.stale": "The list is out of date — run the check again.",
    "src.removed_short": "Sources removed: {count}",
    "src.removed": "🗑 Unavailable sources removed: <b>{removed}</b>.\n"
                   "Left: channels {channels}, feeds {feeds}.",

    # --- раздел «Управление» ---
    "manage.sources": "📡 Sources / S.H.I.E.L.D. channels",
    "manage.users": "👥 Users",
    "manage.stats": "📊 Statistics",
    "manage.metrics": "🩺 Metrics and health",
    "manage.links": "🔗 Links",
    "manage.features": "⚙️ Features",
    "manage.keys": "🔑 Access keys",
    "manage.ai": "🧠 AI management",
    "manage.backups": "💾 Backups",
    "manage.network": "🌐 Network access",
    "manage.logs": "📋 Logs",
    "manage.panel": "🖥 Web panel",
    "manage.role_line": "Your role",
    "manage.all_sections": "All sections are available, including access keys and logs.",
    "manage.admin_sections": "Sources, users, statistics, links and invites are available.",
    "manage.mod_sections": "Sources and user settings editing are available.",

    # --- ключи, которые код использовал, а словарь не содержал (с 5.9.6) ---
    "img.too_slow": "🖼 The site did not give the images within two minutes — "
                    "stopped.\n<i>This happens when the post is closed or the "
                    "site slows down unfamiliar visitors. Try again later.</i>",
    "settings.back": "◀️ To settings",
    "settings.tz.whole": "◀️ Whole hours",
    "settings.tz.fractional": "⏱ Half-hour zones",
    "settings.tz.bad": "Could not parse the zone.",
    "settings.tz.now": "Now",
    "settings.tz.saved": "Time zone",
    "settings.tz.title": "🕓 <b>Time zone</b>",
    "settings.tz.prompt": "Offsets are counted from UTC. Quiet hours, the weather "
                          "time and digest delivery all follow the zone you pick here.",

    # --- музыка: личная библиотека ---
    "mus.find_in_catalog": "🔍 Find a track in the catalog",
    "mus.my_tracks": "▶️ My tracks",
    "mus.new_playlist": "➕ New playlist",
    "mus.smart": "🎛 Build a mix",
    "mus.play": "▶️ Play",
    "mus.similar_btn": "✨ Similar from my tracks",
    "mus.compress_btn": "🗜 Compress without audible loss",
    "mus.delete": "🗑 Delete",
    "mus.to_music": "◀️ To music",
    "mus.to_track": "◀️ To the track",
    "mus.section": (
        "🎵 <b>Music</b>\n\n"
        "{describe}\n\n"
        "Send an audio file as a message — it will appear in your tracks.\n"
        "Formats: mp3, m4a, ogg, opus, flac, wav; up to {max_mb} MB.\n\n"
        "<i>Files you upload are available only to you. The external catalog "
        "and its public playlists are a separate section.</i>"
    ),
    "mus.disabled": "🎵 Music is disabled.",
    "mus.personal_disabled": "🎵 Personal music is disabled.",
    "mus.off_alert": "Music is disabled.",
    "mus.bad_format": "❌ Format not supported. The Telegram player understands: "
                      "{exts}.",
    "mus.too_big": "❌ The file is larger than {max_mb} MB — too big for a song "
                   "in a messenger.",
    "mus.storage_full": "❌ Storage is full.",
    "mus.free_limit": "🔒 Free — {free} tracks. A subscription expands storage "
                      "to {subscribed}.",
    "mus.download_failed": "❌ Could not download the file. Try again.",
    "mus.untitled": "Untitled",
    "mus.not_saved": "❌ Storage is full — the track was not saved.",
    "mus.added": "✅ Track added: <b>{label}</b>",
    "mus.in_cloud": "<i>Stored in the cloud.</i>",
    "mus.cloud_fallback": "<i>⚠️ Could not upload to the cloud ({note}) — "
                          "stored on the device.</i>",
    "mus.track_not_found": "Track not found.",
    "mus.file_lost": "Track file is lost — upload it again.",
    "mus.track": "Track",
    "mus.deleted": "🗑 Track deleted.",
    "mus.my_tracks_title": "🎵 <b>My tracks</b>",
    "mus.size_line": "\nSize: {size}",
    "mus.file_line": "File: {name}{ext}",
    "mus.no_similar": "No similar tracks: too few tags or tracks.",
    "mus.similar_head": "based on the track",
    "mus.add_all_similar": "➕ All to «{name}»",
    "mus.similar_title": "✨ <b>Similar to «{head}»</b>\n"
                         "<i>Matched by tags of your tracks — no external services.</i>",
    "mus.stale": "Request is outdated.",
    "mus.playlist_not_found": "Playlist not found.",
    "mus.no_similar_short": "No similar tracks found.",
    "mus.added_count": "Added: {n}",
    "mus.compressing": "🗜 <b>Compressing the track…</b>\n"
                       "<i>Takes a couple of minutes, alerts arrive as usual.</i>",
    "mus.complaint": "ℹ️ {text}.",
    "mus.compressed": "✅ Track compressed: now {size}{saved}.\n"
                      "Quality — opus at the source bitrate: no audible difference.",
    "mus.compressed_was": ", was {size}",
    "mus.shuffled_alert": "Shuffled",
    "mus.shuffle_again": "🎲 Again",
    "mus.shuffled_title": "🎲 <b>«{name}» shuffled</b>",
    "mus.added_to_playlist": "Added to playlist.",
    "mus.removed_from_playlist": "Removed from playlist.",
    "mus.playlist_empty": "🎵 Playlist «{name}» is empty.",
    "mus.shuffle": "🎲 Shuffle",
    "mus.playlist_title": "🎵 <b>Playlist «{name}»</b>",
    "mus.new_playlist_prompt": "➕ <b>New playlist</b>\n\n"
                               "Send its name in one message.\n"
                               "<i>/cancel — cancel.</i>",
    "mus.cancel": "◀️ Cancel",
    "mus.create_failed": "❌ Failed: playlist limit reached or the name is taken.",
    "mus.created": "✅ Playlist «{name}» created.",
    "mus.smart_title": "🎛 <b>Build a mix</b>\n\n"
                       "A playlist will be built from your tracks with this genre "
                       "or artist. Pressing again rebuilds it — new tracks are added.",
    "mus.list_changed": "The list has changed — open it again.",
    "mus.smart_alert": "Mix «{name}» built.",
    "mus.smart_done": "✅ Mix «{name}» built.\n\n{describe}",

    # --- музыка: внешний каталог ---
    "msc.top": "🏆 Top",
    "msc.favorites": "⭐ Favorites",
    "msc.search": "🔍 Search",
    "msc.playlists": "🎵 Playlists",
    "msc.playlists_count": "🎵 Playlists ({n})",
    "msc.history": "🕘 History",
    "msc.random": "🎲 Random",
    "msc.top_playlists": "🏆 Top playlists",
    "msc.profile": "👤 Profile",
    "msc.help": "ℹ️ Help",
    "msc.to_my_music": "◀️ To my music",
    "msc.catalog": "◀️ Catalog",
    "msc.back": "◀️ Back",
    "msc.cancel": "◀️ Cancel",
    "msc.menu_text": (
        "🎧 <b>Music catalog</b>\n\n"
        "Search free SoundCloud recordings; YouTube is used as a fallback. "
        "Tap a track to listen to it in Telegram."
    ),
    "msc.track_unavailable": "🎵 <b>Track unavailable</b>",
    "msc.listen": "▶️ Listen",
    "msc.remove_fav": "⭐ Remove",
    "msc.add_fav": "⭐ Add to favorites",
    "msc.add_playlist": "➕ To playlist",
    "msc.local_playlist": "{mark} «{name}» (my tracks)",
    "msc.already_local": "✅ Already in «My tracks»",
    "msc.save_local": "💾 Save to my tracks",
    "msc.listen_next": "▶️ Listen to next",
    "msc.share": "✈️ Share",
    "msc.page": "Page {page}",
    "msc.catalog_unavailable": "❌ The catalog is unavailable right now. "
                               "Try again a little later.",
    "msc.not_found": "😔 Nothing found for «{query}».",
    "msc.disabled_admin": "🎧 Music search is disabled by the administrator.",
    "msc.disabled_alert": "Music search is disabled.",
    "msc.new_query": "✏️ New query",
    "msc.search_prompt": "🔍 <b>Search</b>\n\n"
                         "Tap a recent query or enter a new one.",
    "msc.stale_query": "The query is outdated — enter a new one.",
    "msc.type_query": "🔍 Enter the artist and the track title:",
    "msc.query_cancelled": "Search cancelled.",
    "msc.enter_query": "Enter the search text.",
    "msc.stale_retry": "The query is outdated. Search for a track again.",
    "msc.last_track": "This is the last track in the results.",
    "msc.meta_stale": "Metadata is outdated, try searching again.",
    "msc.track_not_found": "Track not found. Try searching again.",
    "msc.picking_audio": "⏳ Picking an audio track…",
    "msc.slow_download": "⏱ The download took too long. Try again later.",
    "msc.download_failed": "❌ Could not get a full free recording. "
                           "Possible DRM, a premium preview or a source restriction.",
    "msc.subscription_only": "Saving to your personal library requires a subscription.",
    "msc.storage_full": "Storage is full ({n} tracks).",
    "msc.saving": "Saving…",
    "msc.saving_local": "⏳ Saving the track to your personal library…",
    "msc.save_failed": "❌ Could not save: the source is unavailable.",
    "msc.not_saved": "❌ Storage is full — the track was not saved.",
    "msc.saved_local": "✅ Saved to «My tracks»: <b>{label}</b>\n{describe}",
    "msc.save_first": "First save the track to «My tracks».",
    "msc.favorites_title": "⭐ <b>Favorites</b> ({n})\n\n{empty}",
    "msc.empty": "Nothing here yet.",
    "msc.play_all": "▶️ Play all",
    "msc.removed_fav": "Removed from favorites",
    "msc.clear_history": "🗑 Clear history",
    "msc.history_title": "🕘 <b>History of the last 30 days</b> ({n})\n\n{empty}",
    "msc.removed_history": "Removed from history",
    "msc.history_cleared": "History cleared",
    "msc.stale_list": "The list is outdated — open it again.",
    "msc.catalog_empty": "The catalog is empty — run a search first.",
    "msc.privacy": "📄 Privacy policy",
    "msc.terms": "📄 Terms of use",
    "msc.about": (
        "ℹ️ <b>About the catalog</b>\n\n"
        "Sources: free public recordings from SoundCloud and YouTube. "
        "DRM, SoundCloud Go+ and short previews cannot be downloaded.\n\n"
        "The bot stores only Telegram file_id, titles, links and your settings. "
        "Audio files are not kept on the server permanently. History is deleted "
        "after 30 days. Use the content in line with the source rules and "
        "Radar's terms of use."
    ),
    "msc.inline_desc": "Listen to the track in the bot — then it will be sent as a file",
    "msc.inline_hint": (
        "To send this track as an MP3 file, first listen to it in the bot "
        "(the «Listen» button), then «Share» will send the file."
    ),
    "msc.listen_in_bot": "▶️ Listen in the bot",
    "msc.inline_playlist_desc": "Playlist · {count} tracks · 👍 {likes}",
    "msc.inline_playlist_text": "🎶 <b>{name}</b>\nMusic catalog playlist",
    "msc.open_playlist": "🎶 Open playlist",
    "msc.switch_pm": "Find music",
    "msc.search_head": "🔍 <b>{query}</b>",
    "msc.playlist_header": "🎶 <b>{name}</b>",

    # --- музыка: соцмеханика каталога ---
    "mss.like_on": "Liked",
    "mss.like_off": "Like removed",
    "mss.dislike_on": "Disliked",
    "mss.dislike_off": "Dislike removed",
    "mss.fav_limit": "Favorites limit: {n}.",
    "mss.fav_on": "Added to favorites",
    "mss.new_playlist": "➕ New playlist",
    "mss.choose_playlist": "Choose a playlist:",
    "mss.no_playlists": "You have no playlists yet. Enter a name — the playlist "
                        "will be created and the track added to it right away.",
    "mss.no_access": "No access or the playlist is full.",
    "mss.track_added": "Track added",
    "mss.track_removed": "Track removed",
    "mss.my_playlists": "📚 <b>My playlists</b>",
    "mss.public_playlists": "🏆 Public playlists",
    "mss.ask_name": "Enter the name of the new public playlist (up to 60 characters):",
    "mss.create_cancelled": "Playlist creation cancelled.",
    "mss.limit_reached": "❌ Playlist limit reached.",
    "mss.created": "✅ Playlist «{name}» created.",
    "mss.unavailable": "Playlist unavailable.",
    "mss.prev": "◀️ Previous",
    "mss.next": "Next ▶️",
    "mss.clear_playlist": "🗑 Clear playlist",
    "mss.delete_playlist": "🗑 Delete playlist",
    "mss.playlist_line": "Tracks: {count} · 👁 {views} · 👍 {likes}",
    "mss.no_tracks": "No available tracks yet.",
    "mss.playlist_empty": "There are no tracks in the playlist.",
    "mss.owner_remove": "Only the owner can remove a track.",
    "mss.track_removed_from": "Track removed from playlist",
    "mss.track_added_to": "Track added to playlist",
    "mss.owner_clear": "Only the owner can clear the playlist.",
    "mss.cleared": "Playlist cleared",
    "mss.owner_delete": "Only the owner can delete the playlist.",
    "mss.deleted": "Playlist deleted",
    "mss.deleted_msg": "🗑 Playlist deleted.",
    "mss.top_tracks": "🏆 <b>Top tracks</b>\n\n{empty}",
    "mss.no_plays": "No plays yet.",
    "mss.top_playlists": "🏆 <b>Public playlists</b>",
    "mss.profile": "👤 <b>Music profile</b>\n\n"
                   "Played: {played}\nLikes: {likes}\n"
                   "Favorites: {saved}\nPlaylists: {playlists}\n"
                   "Visibility: {visibility}\nAbout: {about}",
    "mss.hidden": "hidden",
    "mss.visible": "visible",
    "mss.not_filled": "not filled",
    "mss.edit_about": "✏️ About",
    "mss.show_profile": "🙈 Show profile",
    "mss.hide_profile": "🙈 Hide profile",
    "mss.saved": "Setting saved",
    "mss.ask_about": "Enter your «About» text (up to 500 characters):",
    "mss.about_cancelled": "Profile update cancelled.",
    "mss.about_updated": "✅ Profile updated.",
}

# Таблицы остальных языков лежат в отдельных файлах: словарь каждого — сотни
# строк, и в одном модуле они заслонили бы логику. Ключи — те же, что выше.
from .i18n_fa import STRINGS as FA_STRINGS  # noqa: E402
from .i18n_uk import STRINGS as UK_STRINGS  # noqa: E402
from .i18n_zh import STRINGS as ZH_STRINGS  # noqa: E402

TABLES: dict[str, dict[str, str]] = {
    EN: EN_STRINGS, UK: UK_STRINGS, FA: FA_STRINGS, ZH: ZH_STRINGS,
}
# Чего не нашли в таблице языка, берём отсюда. Украинцу русская строка
# понятнее английской; персу и китайцу — наоборот.
FALLBACK_TO_EN = (FA, ZH)


def normalize(value: Any) -> str:
    """Приводит что угодно к коду языка. Неизвестное — русский."""
    code = str(value or "").strip().lower()[:2]
    return code if code in LANGUAGES else DEFAULT


def language_of(user: dict[str, Any] | None) -> str:
    return normalize((user or {}).get("lang"))


def needs_choice(user: dict[str, Any] | None) -> bool:
    """Спрашивали ли уже про язык.

    Пустое поле означает «не спрашивали»: и у нового человека, и у того,
    кто пользовался ботом до появления выбора. Различать их незачем —
    вопрос одинаковый.
    """
    return not (user or {}).get("lang")


def t(key: str, lang: str, fallback: str) -> str:
    """Строка на нужном языке.

    fallback — русский текст, он же значение по умолчанию. Если перевода
    нет, вернётся он (а для персидского и китайского — английский): строка
    на другом языке понятнее, чем служебный ключ.
    """
    code = normalize(lang)
    if code == RU:
        return fallback
    found = TABLES.get(code, {}).get(key)
    if found is not None:
        return found
    if code in FALLBACK_TO_EN:
        return EN_STRINGS.get(key, fallback)
    return fallback


# --------------------------------------------------------------------------
#  Перевод пользовательского содержимого (с 4.7.3.2)
# --------------------------------------------------------------------------
#
# Описания партнёрских проектов, условия промокодов, тексты оповещений
# из городских каналов — всё это пишут люди по-русски, и в словарь их
# не положить: они меняются без пересборки.
#
# Такие тексты переводит модель, по запросу и с кэшем. Решения, которые
# здесь важны:
#
#   * кэш обязателен. Без него каждое открытие раздела стоило бы запроса
#     к модели, а описания меняются раз в месяц — платить за это квотой,
#     которая нужна оповещениям об опасности, нельзя;
#   * при недоступности модели возвращается исходный текст, а не заглушка
#     и не пустота: русское описание английскому читателю понятнее, чем
#     «перевод недоступен»;
#   * оповещения об опасности НЕ переводятся на лету. Они срочные, а
#     обращение к модели добавляет секунды и может не вернуться вовсе.
#     Для них переводится каркас — заголовки и пояснения из словаря выше, —
#     а текст первоисточника идёт как есть. Лучше понятная наполовину
#     тревога сейчас, чем полностью переведённая через минуту.

_CACHE: dict[tuple[str, str], str] = {}
_CACHE_LIMIT = 500

TRANSLATE_SYSTEM = (
    "You are a translator. Translate the given text to {target}. "
    "Keep the meaning exactly, keep any HTML tags and links unchanged, "
    "keep the tone. Return only the translation, nothing else."
)

TARGET_NAMES = {EN: "English", UK: "Ukrainian", FA: "Persian", ZH: "Simplified Chinese"}


def cache_key(text: str, lang: str) -> tuple[str, str]:
    return (text.strip()[:400], normalize(lang))


async def translate(text: str, lang: str) -> str:
    """Перевести текст, написанный человеком. Ошибка — вернуть как есть."""
    text = (text or "").strip()
    lang = normalize(lang)
    if not text or lang == DEFAULT:
        return text

    key = cache_key(text, lang)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    from . import ai

    if not getattr(ai, "ENABLED", False):
        return text

    try:
        result = (await ai.generate(
            text[:1500],
            system=TRANSLATE_SYSTEM.format(target=TARGET_NAMES.get(lang, "English")),
            max_tokens=600,
            temperature=0.2,
            role=ai.ANALYSIS,
            priority=False,        # перевод уступает квоту оповещениям
        )).strip()
    except Exception as exc:  # noqa: BLE001
        log.info("Перевод не удался, отдаю исходный текст: %s", exc)
        return text

    if not result:
        return text

    if len(_CACHE) >= _CACHE_LIMIT:
        # Простое усечение вместо LRU: записей мало, обращения редкие,
        # и сложный вытеснитель здесь дороже пользы.
        _CACHE.clear()
    _CACHE[key] = result
    return result


def forget_translations() -> None:
    """Сбросить кэш — после правки описаний и в тестах."""
    _CACHE.clear()
