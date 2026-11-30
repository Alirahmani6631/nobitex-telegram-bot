
import os
import time
import json
import html
import logging
import threading
import xml.etree.ElementTree as ET

import requests
from flask import Flask, jsonify

# ==================================================
# 1. SETTINGS
# ==================================================

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("market-bot")

BALE_TOKEN = (
    os.getenv("BALE_BOT_TOKEN")
    or os.getenv("TELEGRAM_BOT_TOKEN")
    or ""
).strip()

BALE_API = f"https://tapi.bale.ai/bot{BALE_TOKEN}"
NOBITEX_API = "https://apiv2.nobitex.ir"

HTTP = requests.Session()
HTTP.headers.update({
    "User-Agent": "Nobitex-ReadOnly-Bot/1.0"
})

SUBSCRIBERS = set()
SEEN_NEWS = set()
UPDATE_OFFSET = 0
POLLING_STARTED = False
START_LOCK = threading.Lock()

CHAT_FILE = "/tmp/nobitex_bale_subscribers.json"

# ==================================================
# 2. ASSETS
# ==================================================

ASSETS = [
    ("BTC", "بیت‌کوین"),
    ("ETH", "اتریوم"),
    ("BNB", "بایننس‌کوین"),
    ("USDT", "تتر"),
    ("TON", "تون"),
    ("DOGS", "داگز"),
    ("NOT", "نات‌کوین"),
    ("DEXE", "دکسی"),
    ("HMSTR", "همستر"),
    ("TRX", "ترون"),
    ("XRP", "ریپل"),
    ("SOL", "سولانا"),
    ("DOGE", "دوج‌کوین"),
    ("LTC", "لایت‌کوین"),
    ("LINK", "چین‌لینک"),
    ("AVAX", "آوالانچ"),
    ("ADA", "کاردانو"),
    ("SHIB", "شیبا"),
    ("POL", "پالیگان")
]

NAME_TO_SYMBOL = {}

for symbol, name in ASSETS:
    NAME_TO_SYMBOL[symbol.lower()] = symbol
    NAME_TO_SYMBOL[name.lower()] = symbol

NAME_TO_SYMBOL.update({
    "بیت کوین": "BTC",
    "بیتکوین": "BTC",
    "بیت‌کوین": "BTC",
    "اتریوم": "ETH",
    "بایننس": "BNB",
    "بایننس کوین": "BNB",
    "تون کوین": "TON",
    "تون": "TON",
    "داگز": "DOGS",
    "نات": "NOT",
    "نات کوین": "NOT",
    "دکسی": "DEXE",
    "دکس": "DEXE",
    "همستر": "HMSTR",
    "تتر": "USDT",
    "ترون": "TRX",
    "ریپل": "XRP",
    "دوج": "DOGE",
    "دوج کوین": "DOGE",
    "سولانا": "SOL"
})

# ==================================================
# 3. NEWS SOURCES
# ==================================================

NEWS_FEEDS = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed"
]

IMPORTANT_WORDS = [
    "bitcoin", "ethereum", "crypto",
    "cryptocurrency", "sec", "etf",
    "federal reserve", "interest rate",
    "rate cut", "rate hike", "hack",
    "hacked", "exploit", "binance",
    "coinbase", "regulation", "ban",
    "approval", "war", "sanction",
    "inflation", "liquidation",
    "نوبیتکس", "بیت کوین", "اتریوم",
    "تحریم", "هک", "جنگ", "نرخ بهره",
    "تورم", "صندوق"
]

# ==================================================
# 4. GENERAL FUNCTIONS
# ==================================================

def fmt(value, digits=4):
    try:
        n = float(value)
        if abs(n) >= 1000:
            return f"{n:,.0f}"
        return f"{n:,.{digits}f}".rstrip("0").rstrip(".")
    except Exception:
        return "نامشخص"


def get_json(url, params=None, timeout=20):
    try:
        response = HTTP.get(
            url,
            params=params,
            timeout=timeout
        )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        log.warning("HTTP error: %s", exc)
        return None


def load_subscribers():
    global SUBSCRIBERS
    try:
        with open(CHAT_FILE, "r", encoding="utf-8") as f:
            SUBSCRIBERS = set(
                str(x) for x in json.load(f)
            )
    except Exception:
        SUBSCRIBERS = set()


def save_subscribers():
    try:
        with open(CHAT_FILE, "w", encoding="utf-8") as f:
            json.dump(
                list(SUBSCRIBERS),
                f,
                ensure_ascii=False
            )
    except Exception as exc:
        log.warning("Save subscribers error: %s", exc)


# ==================================================
# 5. BALE BOT
# ==================================================

def bale_call(method, payload=None, timeout=30):
    if not BALE_TOKEN:
        return {"ok": False}

    try:
        response = HTTP.post(
            f"{BALE_API}/{method}",
            json=payload or {},
            timeout=timeout
        )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        log.warning("Bale API error: %s", exc)
        return {"ok": False}


def send_message(chat_id, message, keyboard=True):
    payload = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True
    }

    if keyboard:
        payload["reply_markup"] = {
            "keyboard": [
                [
                    {"text": "🚀 شروع"},
                    {"text": "📊 قیمت ارزها"}
                ],
                [
                    {"text": "📈 سیگنال بازار"},
                    {"text": "📰 اخبار بازار"}
                ],
                [
                    {"text": "📈 سیگنال دکسی"},
                    {"text": "📈 سیگنال بیت‌کوین"}
                ],
                [
                    {"text": "📈 سیگنال اتریوم"},
                    {"text": "🔔 هشدار اخبار"}
                ],
                [
                    {"text": "🤖 وضعیت ربات"},
                    {"text": "ℹ️ راهنما"}
                ]
            ],
            "resize_keyboard": True,
            "is_persistent": True
        }

    return bale_call("sendMessage", payload)


# ==================================================
# 6. NOBITEX MARKET DATA
# ==================================================

def get_market_stats():
    data = get_json(
        NOBITEX_API + "/market/stats"
    )

    if not isinstance(data, dict):
        return {}

    stats = data.get("stats", {})
    return stats if isinstance(stats, dict) else {}


def find_market(stats, symbol):
    symbol = symbol.lower()

    for quote in ("usdt", "rls"):
        wanted = f"{symbol}-{quote}"

        for key, value in stats.items():
            normalized = (
                str(key).lower().replace("_", "-")
            )

            if normalized == wanted:
                if isinstance(value, dict):
                    return normalized, value

    return None, None


def get_usdt_toman(stats):
    _, market = find_market(stats, "usdt")

    if not market:
        return None

    try:
        return float(market["latest"]) / 10
    except Exception:
        return None


def get_coin_price(stats, symbol, usdt_toman):
    key, market = find_market(stats, symbol)

    if not market:
        return None

    try:
        latest = float(market["latest"])

        if key.endswith("-usdt"):
            usd = latest
            toman = (
                latest * usdt_toman
                if usdt_toman is not None
                else None
            )

        elif key.endswith("-rls"):
            toman = latest / 10

            _, usdt_market = find_market(stats, "usdt")

            if usdt_market:
                usdt_rial = float(usdt_market["latest"])
                usd = (
                    latest / usdt_rial
                    if usdt_rial
                    else None
                )
            else:
                usd = None

        else:
            return None

        return {
            "usd": usd,
            "toman": toman,
            "change": market.get("dayChange")
        }

    except Exception:
        return None


def one_price_message(symbol):
    stats = get_market_stats()

    if not stats:
        return "اتصال به بازار نوبیتکس برقرار نشد."

    name = next(
        (n for s, n in ASSETS if s == symbol),
        symbol
    )

    usdt_toman = get_usdt_toman(stats)
    price = get_coin_price(
        stats,
        symbol,
        usdt_toman
    )

    if not price:
        return (
            f"قیمت {name} در بازارهای قابل دریافت "
            "نوبیتکس پیدا نشد."
        )

    try:
        change = f"{float(price['change']):+.2f}%"
    except Exception:
        change = "نامشخص"

    return (
        f"📊 قیمت {name} ({symbol})\n\n"
        f"💲 دلار: ${fmt(price['usd'])}\n"
        f"💵 تومان: {fmt(price['toman'])}\n"
        f"📉 تغییر روزانه: {change}\n\n"
        "منبع: نوبیتکس"
    )


def prices_message():
    stats = get_market_stats()

    if not stats:
        return "دریافت قیمت از نوبیتکس ناموفق بود. بعداً امتحان کن."

    usdt_toman = get_usdt_toman(stats)

    lines = [
        "📊 قیمت دارایی‌ها در نوبیتکس",
        ""
    ]

    if usdt_toman is not None:
        lines.append(
            f"💵 تتر: {fmt(usdt_toman)} تومان"
        )
        lines.append(
            "شاخص تقریبی دلار بر اساس قیمت تتر نوبیتکس"
        )
    else:
        lines.append("قیمت تتر دریافت نشد.")

    lines.append("")

    for symbol, name in ASSETS:
        if symbol == "USDT":
            continue

        price = get_coin_price(
            stats,
            symbol,
            usdt_toman
        )

        if not price:
            lines.append(
                f"• {name}: بازار قابل دریافت پیدا نشد"
            )
            continue

        try:
            change = f"{float(price['change']):+.2f}%"
        except Exception:
            change = "نامشخص"

        lines.append(
            f"• {name} ({symbol})\n"
            f"  دلار: ${fmt(price['usd'])}\n"
            f"  تومان: {fmt(price['toman'])}\n"
            f"  تغییر روزانه: {change}"
        )

    lines.extend([
        "",
        "🟡 طلا و نفت: قیمت قابل استناد آن‌ها در "
        "بازار نوبیتکس پیدا نشده است.",
        "",
        "⚠️ نرخ دلار، برآورد بازار تتر است و نرخ رسمی نیست."
    ])

    return "\n".join(lines)


# ==================================================
# 7. TECHNICAL ANALYSIS
# ==================================================

def get_candles(symbol, resolution):
    now = int(time.time())

    if resolution == "D":
        interval = 86400
    elif resolution == "240":
        interval = 14400
    else:
        interval = 3600

    start = now - 120 * interval

    for suffix in ("IRT", "USDT"):
        market_symbol = symbol.upper() + suffix

        data = get_json(
            NOBITEX_API + "/market/udf/history",
            params={
                "symbol": market_symbol,
                "resolution": resolution,
                "from": start,
                "to": now
            }
        )

        if not isinstance(data, dict):
            continue

        if data.get("s") != "ok":
            continue

        try:
            closes = [
                float(x)
                for x in data.get("c", [])
                if x is not None
            ]

            if len(closes) >= 25:
                return closes

        except Exception:
            continue

    return []


def calculate_ema(values, period):
    if len(values) < period:
        return None

    result = sum(values[:period]) / period
    multiplier = 2 / (period + 1)

    for value in values[period:]:
        result = (
            value * multiplier
            + result * (1 - multiplier)
        )

    return result


def calculate_rsi(values, period=14):
    if len(values) <= period:
        return None

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def analyze_timeframe(symbol, resolution, label):
    closes = get_candles(symbol, resolution)

    if len(closes) < 25:
        return None

    fast = calculate_ema(closes, 9)
    slow = calculate_ema(closes, 21)
    strength = calculate_rsi(closes)

    if fast is None or slow is None or strength is None:
        return None

    if fast > slow and strength >= 50:
        direction = "LONG"
    elif fast < slow and strength <= 50:
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    return {
        "label": label,
        "direction": direction,
        "price": closes[-1],
        "rsi": strength
    }


def analyze_symbol(symbol):
    name = next(
        (n for s, n in ASSETS if s == symbol),
        symbol
    )

    frames = [
        ("60", "۱ ساعته"),
        ("240", "۴ ساعته"),
        ("D", "روزانه")
    ]

    results = []

    for resolution, label in frames:
        result = analyze_timeframe(
            symbol,
            resolution,
            label
        )

        if result:
            results.append(result)

    if len(results) < 2:
        return (
            f"📈 تحلیل {name}\n\n"
            "داده کندلی معتبر از نوبیتکس کافی نیست. "
            "فعلاً سیگنال صادر نمی‌شود."
        )

    long_count = sum(
        1 for x in results
        if x["direction"] == "LONG"
    )

    short_count = sum(
        1 for x in results
        if x["direction"] == "SHORT"
    )

    current = results[-1]["price"]

    lines = [
        f"📈 تحلیل تکنیکال {name} ({symbol})",
        ""
    ]

    for item in results:
        direction = {
            "LONG": "صعودی",
            "SHORT": "نزولی",
            "NEUTRAL": "خنثی"
        }[item["direction"]]

        lines.append(
            f"• {item['label']}: {direction} "
            f"| RSI: {item['rsi']:.1f}"
        )

    lines.append("")
    lines.append(
        f"قیمت آخرین کندل: {fmt(current, 8)}"
    )

    if long_count >= 2 and long_count > short_count:
        lines.extend([
            "",
            "🟢 تمایل تکنیکال: لانگ / صعودی",
            f"محدوده بررسی ورود: نزدیک {fmt(current, 8)}",
            f"حد ضرر تخمینی: {fmt(current * 0.975, 8)}",
            f"هدف اول: {fmt(current * 1.03, 8)}",
            f"هدف دوم: {fmt(current * 1.06, 8)}"
        ])

    elif short_count >= 2 and short_count > long_count:
        lines.extend([
            "",
            "🔴 تمایل تکنیکال: شورت / نزولی",
            f"محدوده بررسی ورود: نزدیک {fmt(current, 8)}",
            f"حد ضرر تخمینی: {fmt(current * 1.025, 8)}",
            f"هدف اول: {fmt(current * 0.97, 8)}",
            f"هدف دوم: {fmt(current * 0.94, 8)}"
        ])

    else:
        lines.extend([
            "",
            "🟡 وضعیت بازار: خنثی یا متناقض",
            "فعلاً ورود پیشنهاد نمی‌شود."
        ])

    lines.extend([
        "",
        "روش تحلیل: EMA 9، EMA 21 و RSI 14",
        "⚠️ این خروجی پیش‌بینی قطعی یا توصیه مالی نیست.",
        "🔒 ربات هیچ معامله یا سفارشی ثبت نمی‌کند."
    ])

    return "\n".join(lines)


# ==================================================
# 8. NEWS
# ==================================================

def read_feed(url):
    try:
        response = HTTP.get(
            url,
            timeout=20
        )
        response.raise_for_status()

        root = ET.fromstring(response.content)
        items = []

        for item in root.findall(".//item")[:12]:
            title = item.findtext(
                "title",
                default=""
            ).strip()

            link = item.findtext(
                "link",
                default=""
            ).strip()

            date = item.findtext(
                "pubDate",
                default=""
            ).strip()

            if title and link:
                items.append({
                    "title": title,
                    "link": link,
                    "date": date
                })

        if not items:
            ns = {
                "a": "http://www.w3.org/2005/Atom"
            }

            for entry in root.findall(".//a:entry", ns)[:12]:
                title = entry.findtext(
                    "a:title",
                    default="",
                    namespaces=ns
                ).strip()

                link_element = entry.find(
                    "a:link",
                    ns
                )

                link = (
                    link_element.attrib.get("href", "")
                    if link_element is not None
                    else ""
                )

                date = entry.findtext(
                    "a:published",
                    default="",
                    namespaces=ns
                )

                if title and link:
                    items.append({
                        "title": title,
                        "link": link,
                        "date": date or ""
                    })

        return items

    except Exception as exc:
        log.warning("RSS error: %s", exc)
        return []


def get_news():
    result = []
    used = set()

    for feed in NEWS_FEEDS:
        for item in read_feed(feed):
            if item["link"] not in used:
                used.add(item["link"])
                result.append(item)

    return result[:20]


def is_important(item):
    text = (
        item["title"] + " " + item["link"]
    ).lower()

    return any(
        word in text
        for word in IMPORTANT_WORDS
    )


def news_message():
    items = get_news()

    if not items:
        return (
            "فعلاً خبر تازه‌ای دریافت نشد یا اتصال "
            "به منابع خبری برقرار نیست."
        )

    lines = [
        "📰 آخرین خبرهای بازار رمزارز",
        ""
    ]

    for item in items[:8]:
        title = item["title"]
        link = item["link"]
        date = item["date"] or "زمان انتشار اعلام نشده"

        lines.append(title)
        lines.append(date)
        lines.append(link)
        lines.append("")

    lines.append(
        "منابع: CoinDesk، Cointelegraph و Decrypt"
    )

    return "\n".join(lines)


def news_monitor():
    log.info("NEWS MONITOR STARTED")

    while True:
        try:
            items = get_news()

            for item in items:
                link = item["link"]

                if link in SEEN_NEWS:
                    continue

                SEEN_NEWS.add(link)

                if is_important(item):
                    message = (
                        "🔔 هشدار خبر مهم احتمالی بازار\n\n"
                        + item["title"]
                        + "\n"
                        + (item["date"] or "")
                        + "\n"
                        + link
                        + "\n\n"
                        "این هشدار با بررسی کلیدواژه‌ها ساخته شده "
                        "و به معنی تأیید اثر خبر بر قیمت نیست."
                    )

                    for chat_id in list(SUBSCRIBERS):
                        send_message(chat_id, message)

            if len(SEEN_NEWS) > 1000:
                SEEN_NEWS.clear()

        except Exception:
            log.exception("News monitor failed")

        time.sleep(300)


# ==================================================
# 9. COMMAND HANDLER
# ==================================================

def normalize(text):
    text = (text or "").strip().lower()

    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("\u200c", " ")

    return " ".join(text.split())


def handle_message(chat_id, raw_text):
    text = normalize(raw_text)

    SUBSCRIBERS.add(str(chat_id))
    save_subscribers()

    if text in (
        "/start",
        "start",
        "شروع",
        "🚀 شروع",
        "سلام"
    ):
        send_message(
            chat_id,
            "سلام! 👋\n\n"
            "ربات پایش بازار نوبیتکس آماده است.\n"
            "از دکمه‌های منو استفاده کن.\n\n"
            "🔒 ربات فقط خواندنی است و معامله انجام نمی‌دهد."
        )
        return

    if text in (
        "/help",
        "راهنما",
        "ℹ️ راهنما"
    ):
        send_message(
            chat_id,
     