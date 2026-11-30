
import os
import time
import logging
import threading
import requests

from flask import Flask, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# =========================
# تنظیمات اصلی
# =========================

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN")
NOBITEX_URL = "https://apiv2.nobitex.ir"
BALE_URL = "https://tapi.bale.ai/bot"

NEWS_KEY = os.getenv("CRYPTOPANIC_API_KEY")
NEWS_PLAN = os.getenv("CRYPTOPANIC_PLAN", "developer")

AI_KEY = os.getenv("OPENROUTER_API_KEY")
AI_MODEL_1 = os.getenv(
    "OPENROUTER_MODEL_1",
    "openai/gpt-4o-mini"
)
AI_MODEL_2 = os.getenv(
    "OPENROUTER_MODEL_2",
    "anthropic/claude-3.5-haiku"
)

WHALE_KEY = os.getenv("WHALE_ALERT_API_KEY")

CAPITAL_USD = 100
RISK_PERCENT = 1
WATCH_CHAT_ID = None
LAST_AUTO_SIGNAL = {}
offset = 0

session = requests.Session()
session.headers.update({
    "User-Agent": "Nobitex-Bale-Research-Bot/3.0"
})

COINS = {
    "btc": "بیت کوین",
    "eth": "اتریوم",
    "dexe": "دکسی",
    "dogs": "داگز",
    "ton": "تون",
    "not": "نات کوین",
    "bnb": "بی ان بی",
    "doge": "دوج کوین",
    "usdt": "تتر",
    "hmstr": "همستر",
    "gram": "گرام",
    "xaut": "تترگلد",
    "sol": "سولانا",
    "xrp": "ریپل",
    "trx": "ترون",
    "ada": "کاردانو",
    "ltc": "لایت کوین",
    "avax": "آوالانچ",
    "gold": "طلا",
    "oil": "نفت"
}

SIGNAL_COINS = [
    "btc", "eth", "dexe", "dogs", "ton",
    "not", "bnb", "doge", "sol", "xrp",
    "trx", "ada", "ltc", "avax"
]

ALIASES = {
    "بیت کوین": "btc", "بیتکوین": "btc",
    "bitcoin": "btc", "btc": "btc",
    "اتریوم": "eth", "ethereum": "eth", "eth": "eth",
    "دکسی": "dexe", "دکس": "dexe", "dexe": "dexe",
    "داگز": "dogs", "dogs": "dogs",
    "تون": "ton", "تون کوین": "ton", "ton": "ton",
    "نات": "not", "نات کوین": "not", "not": "not",
    "بی ان بی": "bnb", "بایننس": "bnb", "bnb": "bnb",
    "دوج": "doge", "دوج کوین": "doge", "doge": "doge",
    "تتر": "usdt", "دلار": "usdt", "usdt": "usdt",
    "همستر": "hmstr", "hmstr": "hmstr",
    "گرام": "gram", "gram": "gram",
    "تترگلد": "xaut", "تتر گلد": "xaut", "xaut": "xaut",
    "طلا": "gold", "gold": "gold",
    "نفت": "oil", "oil": "oil",
    "سولانا": "sol", "sol": "sol",
    "ریپل": "xrp", "xrp": "xrp",
    "ترون": "trx", "trx": "trx",
    "کاردانو": "ada", "ada": "ada",
    "لایت کوین": "ltc", "ltc": "ltc",
    "آوالانچ": "avax", "avax": "avax"
}

KEYBOARD = {
    "keyboard": [
        [{"text": "بیت کوین"}, {"text": "اتریوم"}],
        [{"text": "دکسی"}, {"text": "داگز"}],
        [{"text": "تون"}, {"text": "نات کوین"}],
        [{"text": "بی ان بی"}, {"text": "دوج"}],
        [{"text": "تتر"}, {"text": "سولانا"}],
        [{"text": "ریپل"}, {"text": "ترون"}],
        [{"text": "همستر"}, {"text": "گرام"}],
        [{"text": "تترگلد"}, {"text": "طلا"}],
        [{"text": "نفت"}, {"text": "نمایش همه قیمت‌ها"}],
        [{"text": "راهنما"}]
    ],
    "resize_keyboard": True,
    "is_persistent": True
}


# =========================
# ابزارهای عمومی
# =========================

def normalize(value):
    value = str(value).lower().strip()
    value = value.replace("ي", "ی").replace("ك", "ک")
    value = value.replace("‌", " ").replace("\u200c", " ")
    value = value.replace("/", " ").replace(".", " ")
    return " ".join(value.split())


def fa_number(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def fmt(value, digits=4):
    try:
        number = f"{float(value):,.{digits}f}"
        number = number.rstrip("0").rstrip(".")
        return fa_number(number)
    except Exception:
        return "نامشخص"


def safe_get(url, params=None, timeout=20):
    response = session.get(
        url, params=params, timeout=timeout
    )
    response.raise_for_status()
    return response.json()


def bale_call(method, data=None):
    if not BALE_TOKEN:
        raise RuntimeError("BALE_BOT_TOKEN تنظیم نشده است")

    url = f"{BALE_URL}{BALE_TOKEN}/{method}"
    response = session.post(
        url, json=data or {}, timeout=35
    )
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return result


def send_message(chat_id, message, keyboard=True):
    data = {
        "chat_id": chat_id,
        "text": message
    }

    if keyboard:
        data["reply_markup"] = KEYBOARD

    return bale_call("sendMessage", data)


# =========================
# قیمت نوبیتکس
# =========================

def get_stats(currency, destination="usdt"):
    data = safe_get(
        f"{NOBITEX_URL}/market/stats",
        {
            "srcCurrency": currency,
            "dstCurrency": destination
        }
    )

    stats = data.get("stats", {})
    return stats.get(f"{currency}-{destination}")


def get_usdt_toman():
    try:
        stats = get_stats("usdt", "rls")
        if stats and stats.get("latest"):
            return float(stats["latest"]) / 10
    except Exception:
        logging.exception("USDT price error")
    return None


def get_price(currency):
    if currency == "usdt":
        return {"usd": 1.0, "change": None}

    stats = get_stats(currency, "usdt")

    if not stats or stats.get("latest") is None:
        return None

    return {
        "usd": float(stats["latest"]),
        "change": stats.get("dayChange")
    }


def price_report(currency):
    name = COINS.get(currency, currency.upper())

    if currency in ("gold", "oil"):
        return (
            f"📊 {name}\n"
            "قیمت معتبر این دارایی از بازار نوبیتکس دریافت نشد."
        )

    try:
        result = get_price(currency)

        if not result:
            return f"قیمت {name} در بازار قابل دریافت پیدا نشد."

        usd = result["usd"]
        toman_rate = get_usdt_toman()

        lines = [
            f"📊 قیمت {name}",
            f"💵 دلار: {fmt(usd, 8)}"
        ]

        if toman_rate:
            lines.append(
                f"💰 تومان: {fmt(usd * toman_rate, 0)}"
            )
        else:
            lines.append("نرخ تبدیل تتر به تومان در دسترس نیست.")

        if result.get("change") is not None:
            lines.append(
                f"تغییر ۲۴ ساعته: {fmt(result['change'], 2)} درصد"
            )

        lines.append("منبع: نوبیتکس")
        return "\n".join(lines)

    except Exception:
        logging.exception("Price error")
        return "خطا در دریافت قیمت؛ کمی بعد دوباره امتحان کن."


# =========================
# کندل و اندیکاتورها
# =========================

def get_candles(currency, resolution):
    symbol = currency.upper() + "USDT"

    data = safe_get(
        f"{NOBITEX_URL}/market/udf/history",
        {
            "symbol": symbol,
            "resolution": str(resolution),
            "countback": 150,
            "to": int(time.time())
        }
    )

    if data.get("s") != "ok":
        return None

    required = ["o", "h", "l", "c", "v"]

    if any(key not in data for key in required):
        return None

    if not data["c"]:
        return None

    candles = []

    for i in range(len(data["c"])):
        candles.append({
            "open": float(data["o"][i]),
            "high": float(data["h"][i]),
            "low": float(data["l"][i]),
            "close": float(data["c"][i]),
            "volume": float(data["v"][i])
        })

    # حذف کندل در حال تشکیل
    if len(candles) > 1:
        candles = candles[:-1]

    return candles


def ema(values, period):
    if len(values) < period:
        return None

    result = sum(values[:period]) / period
    multiplier = 2 / (period + 1)

    for value in values[period:]:
        result = value * multiplier + result * (1 - multiplier)

    return result


def rsi(values, period=14):
    if len(values) < period + 1:
        return None

    changes = [
        values[i] - values[i - 1]
        for i in range(1, len(values))
    ]

    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]

    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        return 100

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd(values):
    if len(values) < 35:
        return None

    fast = ema(values, 12)
    slow = ema(values, 26)

    if fast is None or slow is None:
        return None

    return fast - slow


def atr(candles, period=14):
    if len(candles) < period + 1:
        return None

    ranges = []

    for i in range(1, len(candles)):
        current = candles[i]
        previous = candles[i - 1]

        tr = max(
            current["high"] - current["low"],
            abs(current["high"] - previous["close"]),
            abs(current["low"] - previous["close"])
        )
        ranges.append(tr)

    return sum(ranges[-period:]) / period


def analyze_timeframe(currency, resolution):
    candles = get_candles(currency, resolution)

    if not candles or len(candles) < 40:
        return None

    closes = [x["close"] for x in candles]
    volumes = [x["volume"] for x in candles]

    fast = ema(closes, 9)
    medium = ema(closes, 21)
    slow = ema(closes, 50)
    current_rsi = rsi(closes)
    current_macd = macd(closes)
    current_atr = atr(candles)

    if any(x is None for x in [
        fast, medium, slow, current_rsi,
        current_macd, current_atr
    ]):
        return None

    direction = "خنثی"

    if fast > medium > slow and current_macd > 0:
        direction = "صعودی"

    elif fast < medium < slow and current_macd < 0:
        direction = "نزولی"

    avg_volume = (
        sum(volumes[-21:-1]) / 20
        if len(volumes) >= 21 else 0
    )

    volume_ratio = (
        volumes[-1] / avg_volume
        if avg_volume > 0 else None
    )

    recent = candles[-20:]
    support = min(x["low"] for x in recent)
    resistance = max(x["high"] for x in recent)

    return {
        "direction": direction,
        "price": closes[-1],
        "rsi": current_rsi,
        "macd": current_macd,
        "atr": current_atr,
        "ema9": fast,
        "ema21": medium,
        "ema50": slow,
        "volume_ratio": volume_ratio,
        "support": support,
        "resistance": resistance
    }


# =========================
# دفتر سفارشات و نقدینگی
# =========================

def get_orderbook(currency):
    # ابتدا بازار تتر و سپس بازار ریالی
    for suffix in ["USDT", "IRT"]:
        symbol = currency.upper() + suffix

        try:
            data = safe_get(
                f"{NOBITEX_URL}/v3/orderbook/{symbol}"
            )

            if data.get("status") != "ok":
                continue

            bids = data.get("bids", [])
            asks = data.get("asks", [])

            if not bids or not asks:
                continue

            bid_value = sum(
                float(x[0]) * float(x[1])
                for x in bids[:20]
            )

            ask_value = sum(
                float(x[0]) * float(x[1])
                for x in asks[:20]
            )

            total = bid_value + ask_value

            if total <= 0:
                continue

            buy_percent = bid_value / total * 100
            sell_percent = ask_value / total * 100

            return {
                "symbol": symbol,
                "buy_percent": buy_percent,
                "sell_percent": sell_percent,
                "bid_value": bid_value,
                "ask_value": ask_value,
                "last_price": float(
                    data.get("lastTradePrice", 0)
                )
            }

        except Exception:
            logging.exception(
                "Orderbook unavailable: %s", symbol
            )

    return None


# =========================
# اخبار CryptoPanic
# =========================

def get_news(currency):
    if not NEWS_KEY:
        return None, "کلید اخبار تنظیم نشده است."

    try:
        data = safe_get(
            f"https://cryptopanic.com/api/{NEWS_PLAN}/v2/posts/",
            {
                "auth_token": NEWS_KEY,
                "currencies": currency.upper(),
                "public": "true"
            }
        )

        results = data.get("results", [])
        news = []

        for item in results[:5]:
            title = item.get("title", "")
            url = item.get("url", "")
            published = item.get("published_at", "")
            source = item.get("domain", "")

            if title:
                news.append({
                    "title": title[:250],
                    "url": url,
                    "date": published,
                    "source": source
                })

        return news, None

    except Exception:
        logging.exception("News service error")
        return None, "دریافت اخبار با خطا مواجه شد."


# =========================
# بررسی نهنگ‌ها
# =========================

def get_whale_activity(currency):
    if not WHALE_KEY:
        return None, "کلید سرویس نهنگ‌ها تنظیم نشده است."

    # این سرویس فقط برای زنجیره‌های پشتیبانی‌شده
    chains = {
        "btc": "bitcoin",
        "eth": "ethereum",
        "doge": "dogecoin",
        "trx": "tron"
    }

    chain = chains.get(currency)

    if not chain:
        return None, "زنجیره این ارز در این بررسی پشتیبانی نمی‌شود."

    try:
        status = safe_get(
            f"https://leviathan.whale-alert.io/{chain}/status",
            {"api_key": WHALE_KEY}
        )

        end_height = int(status["end_height"])

        data = safe_get(
            f"https://leviathan.whale-alert.io/{chain}/transactions",
            {
                "api_key": WHALE_KEY,
                "start_height": max(0, end_height - 3),
                "end_height": end_height,
                "limit": 30,
                "order": "desc"
            }
        )

        transactions = data.get("transactions", [])

        return transactions[:5], None

    except Exception:
        logging.exception("Whale service error")
        return None, "اطلاعات نهنگ‌ها قابل دریافت نیست."


# =========================
# مشورت دو مدل هوش مصنوعی
# =========================

def ask_ai(model, prompt):
    if not AI_KEY:
        return None

    try:
        response = session.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {AI_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a cautious crypto market analyst. "
                            "Use only supplied evidence. Never invent "
                            "prices, news, whale movements or indicators. "
                            "Clearly state uncertainty. Do not execute "
                            "or recommend automatic trading."
                        )
                    },
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.2,
                "max_tokens": 500
            },
            timeout=45
        )

        response.raise_for_status()
        data = response.json()

        return data["choices"][0]["message"]["content"]

    except Exception:
        logging.exception("AI request failed: %s", model)
        return None


# =========================
# ساخت گزارش جامع
# =========================

def make_analysis(currency):
    name = COINS.get(currency, currency.upper())

    timeframes = {
        "۱۵ دقیقه": 15,
        "۱ ساعت": 60,
        "۴ ساعت": 240
    }

    results = {}

    for name_tf, resolution in timeframes.items():
        try:
            results[name_tf] = analyze_timeframe(
                currency, resolution
            )
        except Exception:
            logging.exception("Timeframe error")
            results[name_tf] = None

    lines = [
        f"🔎 گزارش جامع تحلیل {name}",
        "",
        "۱. تحلیل تکنیکال"
    ]

    valid = [
        x for x in results.values()
        if x is not None
    ]

    for tf, item in results.items():
        if item is None:
            lines.append(f"{tf}: داده کافی در دسترس نیست.")
            continue

        lines.append(
            f"{tf}: {item['direction']} | "
            f"RSI: {fmt(item['rsi'], 1)} | "
            f"MACD: {fmt(item['macd'], 6)}"
        )

        lines.append(
            f"حمایت تقریبی: {fmt(item['support'], 6)} | "
            f"مقاومت تقریبی: {fmt(item['resistance'], 6)}"
        )

        if item["volume_ratio"] is not None:
            lines.append(
                f"حجم نسبت به میانگین: "
                f"{fmt(item['volume_ratio'], 2)} برابر"
            )

    # دفتر سفارشات
    lines.extend(["", "۲. نقدینگی و دفتر سفارشات"])

    orderbook = get_orderbook(currency)

    if orderbook:
        lines.append(
            f"بازار بررسی‌شده: {orderbook['symbol']}"
        )
        lines.append(
            f"فشار خرید: {fmt(orderbook['buy_percent'], 1)}٪"
        )
        lines.append(
            f"فشار فروش: {fmt(orderbook['sell_percent'], 1)}٪"
        )
        lines.append(
            "توجه: سفارش‌های دفتر سفارشات ممکن است لغو شوند."
        )
    else:
        lines.append("اطلاعات دفتر سفارشات در دسترس نیست.")

    # اخبار
    lines.extend(["", "۳. اخبار بازار"])

    news, news_error = get_news(currency)

    if news:
        for item in news:
            lines.append("• " + item["title"])
            lines.append(
                f"منبع: {item['source']} | زمان: {item['date']}"
            )
            if item["url"]:
                lines.append(item["url"])
    else:
        lines.append(news_error or "اخبار در دسترس نیست.")

    # نهنگ‌ها
    lines.extend(["", "۴. فعالیت نهنگ‌ها"])

    whales, whale_error = get_whale_activity(currency)

    if whales:
        lines.append(
            f"تعداد تراکنش‌های قابل بررسی: {len(whales)}"
        )
        for tx in whales[:3]:
            lines.append(
                f"تراکنش: {tx.get('hash', 'شناسه نامشخص')}"
            )
    else:
        lines.append(whale_error)

    # نتیجه اولیه
    directions = [
        item["direction"] for item in valid
    ]

    bullish = directions.count("صعودی")
    bearish = directions.count("نزولی")

    if len(valid) < 3:
        direction = "نامشخص؛ داده سه تایم‌فریم کامل نیست."
    elif bullish >= 2 and results["۴ ساعت"]["direction"] == "صعودی":
        direction = "تمایل صعودی"
    elif bearish >= 2 and results["۴ ساعت"]["direction"] == "نزولی":
        direction = "تمایل نزولی"
    else:
        direction = "خنثی یا دارای اختلاف تایم‌فریم"

    lines.extend([
        "",
        "۵. جمع‌بندی اولیه",
        direction
    ])

    # حد ضرر و حد سود صرفاً تخمینی
    if len(valid) == 3:
        base = results["۴ ساعت"]
        distance = base["atr"] * 1.5

        if distance > 0 and direction == "تمایل صعودی":
            lines.append(
                f"حد ضرر تخمینی: {fmt(base['price'] - distance, 8)}"
            )
            lines.append(
                f"هدف تخمینی: {fmt(base['price'] + distance * 2, 8)}"
            )

        elif distance > 0 and direction == "تمایل نزولی":
            lines.append(
                f"حد ضرر تخمینی: {fmt(base['price'] + distance, 8)}"
            )
            lines.append(
                f"هدف تخمینی: {fmt(base['price'] - distance * 2, 8)}"
            )

    # هوش مصنوعی
    lines.extend(["", "۶. بررسی هوش مصنوعی"])

    evidence = "\n".join(lines)

    if AI_KEY:
        prompt = (
            "این داده‌های واقعی دریافت‌شده از بازار هستند. "
            "تحلیل مستقل انجام بده. اطلاعاتی که در داده نیست "
            "را حدس نزن. اختلاف نظر و ریسک‌ها را بیان کن.\n\n"
            + evidence
        )

        ai1 = ask_ai(AI_MODEL_1, prompt)
        ai2 = ask_ai(AI_MODEL_2, prompt)

        lines.append(f"مدل اول ({AI_MODEL_1}):")
        lines.append(ai1 or "پاسخ دریافت نشد.")

        lines.append("