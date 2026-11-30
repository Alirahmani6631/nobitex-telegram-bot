# -*- coding: utf-8 -*-
import os
import time
import logging
import threading
import xml.etree.ElementTree as ET

import requests
from flask import Flask, jsonify

logging.basicConfig(level=logging.INFO)
app = Flask(__name__)

TOKEN = os.getenv("BALE_BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN", "")
BALE_API = "https://tapi.bale.ai/bot" + TOKEN
NOBITEX_API = "https://apiv2.nobitex.ir"

HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "NobitexReadOnlyBot/1.0"})

ASSETS = [
    ("بیت‌کوین", "btc", "BTCUSDT"),
    ("اتریوم", "eth", "ETHUSDT"),
    ("بایننس کوین", "bnb", "BNBUSDT"),
    ("دکسی", "dexe", "DEXEUSDT"),
    ("تون", "ton", "TONUSDT"),
    ("داگز", "dogs", "DOGSUSDT"),
    ("نات‌کوین", "not", "NOTUSDT"),
    ("همستر", "hmstr", "HMSTRUSDT"),
    ("سولانا", "sol", "SOLUSDT"),
    ("ریپل", "xrp", "XRPUSDT"),
    ("ترون", "trx", "TRXUSDT"),
    ("تتر", "usdt", "USDTIRT"),
]

NAME_MAP = {}
for fa, key, pair in ASSETS:
    NAME_MAP[key] = (fa, pair)
    NAME_MAP[fa.lower()] = (fa, pair)

NAME_MAP.update({
    "دکسی": ("دکسی", "DEXEUSDT"),
    "بیت کوین": ("بیت‌کوین", "BTCUSDT"),
    "اتریوم": ("اتریوم", "ETHUSDT"),
    "تون کوین": ("تون", "TONUSDT"),
    "نات کوین": ("نات‌کوین", "NOTUSDT"),
    "همستر": ("همستر", "HMSTRUSDT"),
})

KEYBOARD = {
    "keyboard": [
        [{"text": "🚀 شروع"}, {"text": "💰 قیمت‌ها"}],
        [{"text": "📊 سیگنال دکسی"}, {"text": "📈 سیگنال بیت‌کوین"}],
        [{"text": "📰 اخبار بازار"}, {"text": "ℹ️ راهنما"}]
    ],
    "resize_keyboard": True
}


def bale_call(method, payload=None):
    if not TOKEN:
        logging.error("BALE_BOT_TOKEN is not configured")
        return {}

    try:
        response = HTTP.post(
            f"{BALE_API}/{method}",
            json=payload or {},
            timeout=20
        )
        response.raise_for_status()
        return response.json()
    except Exception:
        logging.exception("Bale API request failed")
        return {}


def send_message(chat_id, text):
    return bale_call("sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "reply_markup": KEYBOARD
    })


def get_stats():
    try:
        response = HTTP.get(
            NOBITEX_API + "/market/stats",
            timeout=20
        )
        response.raise_for_status()
        data = response.json()
        return data.get("stats", {})
    except Exception:
        logging.exception("Nobitex stats failed")
        return {}


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def find_stat(stats, pair):
    pair = pair.lower()

    if pair == "usdtirt":
        return (
            stats.get("usdt-rls")
            or stats.get("usdt-irt")
            or {}
        )

    key = pair.replace("usdt", "-usdt")
    return stats.get(key) or stats.get(pair) or {}


def get_prices_text():
    stats = get_stats()

    usdt_stat = (
        stats.get("usdt-rls")
        or stats.get("usdt-irt")
        or {}
    )

    usdt_rial = number(usdt_stat.get("latest"))
    usdt_toman = usdt_rial / 10 if usdt_rial else None

    lines = [
        "💰 قیمت بازار",
        "منبع قیمت رمزارزها: نوبیتکس",
        ""
    ]

    for fa, key, pair in ASSETS:
        stat = find_stat(stats, pair)
        price = number(stat.get("latest")) if stat else None

        if key == "usdt":
            usd = 1.0
            toman = usdt_toman
        else:
            usd = price
            toman = (
                price * usdt_toman
                if price is not None and usdt_toman
                else None
            )

        if usd is None:
            lines.append(
                f"• {fa}: اطلاعات بازار پیدا نشد"
            )
        else:
            usd_text = (
                "۱ دلار"
                if key == "usdt"
                else f"${usd:,.6g}"
            )

            toman_text = (
                f"{toman:,.0f} تومان"
                if toman is not None
                else "تومان: ناموجود"
            )

            lines.append(
                f"• {fa}: {usd_text} | {toman_text}"
            )

    lines.append("")
    lines.append(
        "قیمت طلا، نفت و دلار آزاد در این نسخه ارائه نمی‌شود؛ "
        "برای آن‌ها بازار معتبر نوبیتکس در دسترس نیست."
    )

    return "\n".join(lines)


def get_candles(symbol, resolution="240", count=100):
    try:
        now = int(time.time())

        if resolution == "D":
            start = now - count * 86400
        else:
            start = now - count * int(resolution) * 60

        response = HTTP.get(
            NOBITEX_API + "/market/udf/history",
            params={
                "symbol": symbol,
                "resolution": resolution,
                "from": start,
                "to": now
            },
            timeout=20
        )

        response.raise_for_status()
        data = response.json()

        if data.get("s") != "ok":
            return []

        return [
            float(value)
            for value in data.get("c", [])
        ]

    except Exception:
        logging.exception("Candle request failed")
        return []


def ema(values, period):
    if len(values) < period:
        return None

    alpha = 2 / (period + 1)
    result = sum(values[:period]) / period

    for value in values[period:]:
        result = (
            value * alpha
            + result * (1 - alpha)
        )

    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    recent = changes[-period:]

    gains = [max(x, 0) for x in recent]
    losses = [max(-x, 0) for x in recent]

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss

    return 100 - (100 / (1 + rs))


def signal_text(key):
    item = NAME_MAP.get(key.lower())

    if not item:
        return (
            "نام ارز را نشناختم.\n"
            "مثال: سیگنال دکسی\n"
            "یا: /signal dexe"
        )

    fa, symbol = item

    values = get_candles(symbol, "240", 100)

    if len(values) < 30:
        alternate = symbol.replace(
            "USDT", "-USDT"
        ).lower()

        values = get_candles(
            alternate,
            "240",
            100
        )

    if len(values) < 30:
        return (
            f"📊 تحلیل {fa}\n"
            "داده کندلی ۴ ساعته از نوبیتکس دریافت نشد.\n"
            "فعلاً سیگنال صادر نمی‌کنم."
        )

    fast = ema(values, 9)
    slow = ema(values, 21)
    strength = rsi(values)

    if fast is None or slow is None or strength is None:
        return "داده کافی برای تحلیل وجود ندارد."

    price = values[-1]

    if fast > slow and strength < 70:
        direction = "تمایل صعودی (لانگ)"
    elif fast < slow and strength > 30:
        direction = "تمایل نزولی (شورت)"
    else:
        direction = "خنثی؛ بهتر است فعلاً صبر کنی"

    return (
        f"📊 تحلیل {fa}\n"
        f"تایم‌فریم: ۴ ساعته\n\n"
        f"قیمت آخرین کندل: {price:,.6g}\n"
        f"EMA9: {fast:,.6g}\n"
        f"EMA21: {slow:,.6g}\n"
        f"RSI14: {strength:.1f}\n\n"
        f"نتیجه: {direction}\n\n"
        "این تحلیل ساده تکنیکال است و تضمین سود نیست. "
        "برای ورود، حد ضرر و حد سود باید شرایط بازار "
        "بیشتر بررسی شود.\n"
        "ربات هیچ معامله‌ای ثبت نمی‌کند."
    )


FEEDS = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed"
]


def latest_news(limit=5):
    found = []

    for url in FEEDS:
        try:
            response = HTTP.get(url, timeout=15)
            response.raise_for_status()

            root = ET.fromstring(response.content)

            for item in root.findall(".//item"):
                title = (
                    item.findtext("title") or ""
                ).strip()

                link = (
                    item.findtext("link") or ""
                ).strip()

                pub = (
                    item.findtext("pubDate") or ""
                ).strip()

                if title and link:
                    found.append((pub, title, link))

        except Exception:
            logging.warning(
                "News feed unavailable: %s",
                url
            )

    return found[:limit]


def news_text():
    items = latest_news()

    if not items:
        return (
            "فعلاً خبر تازه دریافت نشد. "
            "ممکن است دسترسی به منابع خبری برقرار نباشد."
        )

    lines = [
        "📰 تازه‌ترین خبرهای بازار",
        ""
    ]

    for index, (pub, title, link) in enumerate(
        items, 1
    ):
        lines.append(
            f"{index}) {title}\n"
            f"زمان انتشار: {pub or 'نامشخص'}\n"
            f"{link}\n"
        )

    return "\n".join(lines)


def handle_message(message):
    chat = message.get("chat", {})
    chat_id = chat.get("id")

    text = (
        message.get("text") or ""
    ).strip()

    if not chat_id:
        return

    low = text.lower().replace("/", "").strip()

    if low in (
        "start",
        "شروع",
        "🚀 شروع",
        "سلام"
    ):
        send_message(
            chat_id,
            "سلام! ربات دیده‌بان بازار نوبیتکس آماده است.\n"
            "از دکمه‌های زیر استفاده کن.\n"
            "این ربات فقط اطلاعات می‌خواند و معامله نمی‌کند."
        )

    elif low in (
        "قیمت",
        "قیمت ها",
        "قیمت‌ها",
        "💰 قیمت‌ها",
        "prices"
    ):
        send_message(
            chat_id,
            get_prices_text()
        )

    elif low in (
        "اخبار",
        "اخبار بازار",
        "📰 اخبار بازار",
        "news"
    ):
        send_message(
            chat_id,
            news_text()
        )

    elif low in (
        "راهنما",
        "ℹ️ راهنما",
        "help"
    ):
        send_message(
            chat_id,
            "دستورها:\n"
            "قیمت‌ها\n"
            "سیگنال دکسی\n"
            "سیگنال بیت‌کوین\n"
            "/signal dexe\n"
            "/signal btc\n"
            "اخبار بازار"
        )

    elif low.startswith("signal "):
        name = low.split(None, 1)[1]
        send_message(
            chat_id,
            signal_text(name)
        )

    elif low.startswith("سیگنال"):
        name = low.replace(
            "سیگنال",
            "",
            1
        ).strip()

        if name:
            send_message(
                chat_id,
                signal_text(name)
            )
        else:
            send_message(
                chat_id,
                "نام ارز را هم بنویس؛ مثلاً: سیگنال دکسی"
            )

    elif "دکسی" in low:
        send_message(
            chat_id,
            signal_text("dexe")
        )

    elif "بیت" in low:
        send_message(
            chat_id,
            signal_text("btc")
        )

    else:
        send_message(
            chat_id,
            "متوجه نشدم. از دکمه‌ها استفاده کن "
            "یا بنویس: سیگنال دکسی"
        )


def poll_bale():
    offset = None

    while True:
        try:
            params = {"timeout": 25}

            if offset is not None:
                params["offset"] = offset

            response = HTTP.get(
                f"{BALE_API}/getUpdates",
                params=params,
                timeout=35
            )

            response.raise_for_status()
            data = response.json()

            for update in data.get("result", []):
                offset = update.get("update_id", 0) + 1

                message = (
                    update.get("message")
                    or update.get("edited_message")
                )

                if message:
                    handle_message(message)

        except Exception:
            logging.exception("Bale polling error")
            time.sleep(5)


@app.get("/")
def home():
    return jsonify({
        "ok": True,
        "service": "Nobitex Bale Market Bot",
        "mode": "read_only"
    })


@app.get("/health")
def health():
    return jsonify({
        "ok": True,
        "token_configured": bool(TOKEN),
        "mode": "read_only"
    })


_started = False


def start_background_tasks():
    global _started

    if _started or not TOKEN:
        return

    _started = True

    thread = threading.Thread(
        target=poll_bale,
        daemon=True
    )

    thread.start()


start_background_tasks()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000"))
    )