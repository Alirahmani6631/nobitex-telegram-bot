
import os
import time
import logging
import threading
import requests
from flask import Flask, jsonify

# ==================================================
# تنظیمات
# ==================================================

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN")
BALE_URL = "https://tapi.bale.ai/bot"
NOBITEX_URL = "https://apiv2.nobitex.ir"

NEWS_KEY = os.getenv("CRYPTOPANIC_API_KEY")
NEWS_PLAN = os.getenv("CRYPTOPANIC_PLAN", "developer")

AI_KEY = os.getenv("OPENROUTER_API_KEY")
AI_MODEL_1 = os.getenv("OPENROUTER_MODEL_1", "")
AI_MODEL_2 = os.getenv("OPENROUTER_MODEL_2", "")

session = requests.Session()
session.headers.update({
    "User-Agent": "Nobitex-Bale-ReadOnly-Bot/4.0"
})

offset = 0
polling_started = False
polling_lock = threading.Lock()

# ==================================================
# ارزها و نام‌ها
# ==================================================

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

ALIASES = {}

for symbol, name in COINS.items():
    ALIASES[symbol] = symbol
    ALIASES[name] = symbol

ALIASES.update({
    "بیتکوین": "btc",
    "bitcoin": "btc",
    "دکس": "dexe",
    "تون کوین": "ton",
    "نات": "not",
    "بایننس": "bnb",
    "دوج": "doge",
    "دلار": "usdt",
    "تتر گلد": "xaut"
})

SIGNAL_COINS = [
    "btc", "eth", "dexe", "dogs", "ton", "not",
    "bnb", "doge", "sol", "xrp", "trx", "ada",
    "ltc", "avax"
]

KEYBOARD = {
    "keyboard": [
        [{"text": "بیت کوین"}, {"text": "اتریوم"}],
        [{"text": "دکسی"}, {"text": "داگز"}],
        [{"text": "تون"}, {"text": "نات کوین"}],
        [{"text": "بی ان بی"}, {"text": "دوج کوین"}],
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

# ==================================================
# ابزارهای عمومی
# ==================================================

def normalize(value):
    value = str(value).lower().strip()
    value = value.replace("ي", "ی").replace("ك", "ک")
    value = value.replace("‌", " ").replace("\u200c", " ")
    value = value.replace("/", " ")
    return " ".join(value.split())


def fa_number(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def fmt(value, digits=4):
    try:
        result = f"{float(value):,.{digits}f}"
        result = result.rstrip("0").rstrip(".")
        return fa_number(result)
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
        "text": str(message)[:3900]
    }

    if keyboard:
        data["reply_markup"] = KEYBOARD

    return bale_call("sendMessage", data)


# ==================================================
# قیمت‌های نوبیتکس
# ==================================================

def get_stats(currency, destination="usdt"):
    data = safe_get(
        f"{NOBITEX_URL}/market/stats",
        {
            "srcCurrency": currency,
            "dstCurrency": destination
        }
    )
    return data.get("stats", {}).get(
        f"{currency}-{destination}"
    )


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
            "قیمت معتبر این دارایی در بازار نوبیتکس "
            "دریافت نشد."
        )

    try:
        result = get_price(currency)

        if not result:
            return f"قیمت {name} در نوبیتکس پیدا نشد."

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
            lines.append("نرخ تبدیل تتر به تومان موجود نیست.")

        if result.get("change") is not None:
            lines.append(
                f"تغییر ۲۴ ساعته: "
                f"{fmt(result['change'], 2)} درصد"
            )

        lines.append("منبع: نوبیتکس")
        return "\n".join(lines)

    except Exception:
        logging.exception("Price error")
        return "خطا در دریافت قیمت. کمی بعد دوباره امتحان کن."


def all_prices_report():
    lines = ["📊 قیمت ارزها", ""]

    for currency in COINS:
        if currency in ("gold", "oil"):
            continue

        try:
            result = get_price(currency)
            if not result:
                continue

            price = result["usd"]
            lines.append(
                f"{COINS[currency]}: {fmt(price, 8)} دلار"
            )
        except Exception:
            continue

    toman = get_usdt_toman()
    if toman:
        lines.extend([
            "",
            f"قیمت هر تتر: {fmt(toman, 0)} تومان"
        ])

    lines.append("\nمنبع: نوبیتکس")

    return "\n".join(lines)


# ==================================================
# کندل‌ها و اندیکاتورها
# ==================================================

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

    keys = ["o", "h", "l", "c", "v"]
    if any(key not in data for key in keys):
        return None

    length = min(len(data[key]) for key in keys)
    if length < 40:
        return None

    candles = []

    for i in range(length):
        candles.append({
            "open": float(data["o"][i]),
            "high": float(data["h"][i]),
            "low": float(data["l"][i]),
            "close": float(data["c"][i]),
            "volume": float(data["v"][i])
        })

    # حذف کندل در حال تشکیل
    return candles[:-1]


def ema(values, period):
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

    if not candles or len(candles) < 60:
        return None

    closes = [x["close"] for x in candles]
    volumes = [x["volume"] for x in candles]

    fast = ema(closes, 9)
    medium = ema(closes, 21)
    slow = ema(closes, 50)
    current_rsi = rsi(closes)
    current_atr = atr(candles)

    if any(x is None for x in [
        fast, medium, slow, current_rsi, current_atr
    ]):
        return None

    macd_value = ema(closes, 12) - ema(closes, 26)

    direction = "خنثی"
    if fast > medium > slow and macd_value > 0:
        direction = "صعودی"
    elif fast < medium < slow and macd_value < 0:
        direction = "نزولی"

    avg_volume = sum(volumes[-21:-1]) / 20
    volume_ratio = (
        volumes[-1] / avg_volume
        if avg_volume > 0 else None
    )

    recent = candles[-20:]

    return {
        "direction": direction,
        "price": closes[-1],
        "rsi": current_rsi,
        "macd": macd_value,
        "atr": current_atr,
        "ema9": fast,
        "ema21": medium,
        "ema50": slow,
        "volume_ratio": volume_ratio,
        "support": min(x["low"] for x in recent),
        "resistance": max(x["high"] for x in recent)
    }


# ==================================================
# دفتر سفارشات
# ==================================================

def get_orderbook(currency):
    for suffix in ("USDT", "IRT"):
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

            return {
                "symbol": symbol,
                "buy": bid_value / total * 100,
                "sell": ask_value / total * 100
            }

        except Exception:
            logging.exception("Orderbook error: %s", symbol)

    return None


# ==================================================
# اخبار
# ==================================================

def get_news(currency):
    if not NEWS_KEY:
        return None

    try:
        data = safe_get(
            f"https://cryptopanic.com/api/{NEWS_PLAN}/v2/posts/",
            {
                "auth_token": NEWS_KEY,
                "currencies": currency.upper(),
                "public": "true"
            }
        )

        news = []

        for item in data.get("results", [])[:4]:
            if item.get("title"):
                news.append({
                    "title": item["title"],
                    "url": item.get("url", ""),
                    "date": item.get("published_at", ""),
                    "source": item.get("domain", "")
                })

        return news

    except Exception:
        logging.exception("News error")
        return None


# ==================================================
# هوش مصنوعی از طریق OpenRouter
# ==================================================

def ask_ai(model, prompt):
    if not AI_KEY or not model:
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
                            "You are a cautious cryptocurrency analyst. "
                            "Use only the supplied data. Never invent "
                            "prices, news or indicators. State uncertainty. "
                            "Never place trades."
                        )
                    },
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.2,
                "max_tokens": 450
            },
            timeout=45
        )

        response.raise_for_status()
        result = response.json()

        return result["choices"][0]["message"]["content"]

    except Exception:
        logging.exception("AI error: %s", model)
        return None


# ==================================================
# تحلیل جامع
# ==================================================

def make_analysis(currency):
    if currency not in SIGNAL_COINS:
        return "برای این دارایی فعلاً تحلیل تکنیکال فعال نیست."

    name = COINS[currency]

    timeframes = {
        "۱۵ دقیقه": 15,
        "۱ ساعت": 60,
        "۴ ساعت": 240
    }

    results = {}

    for label, resolution in timeframes.items():
        try:
            results[label] = analyze_timeframe(
                currency, resolution
            )
        except Exception:
            logging.exception("Analysis error")
            results[label] = None

    lines = [
        f"🔎 تحلیل {name}",
        "",
        "۱) تحلیل تکنیکال"
    ]

    valid = [
        item for item in results.values()
        if item is not None
    ]

    for label, item in results.items():
        if not item:
            lines.append(f"{label}: داده کافی دریافت نشد.")
            continue

        lines.append(
            f"{label}: {item['direction']}"
        )
        lines.append(
            f"RSI: {fmt(item['rsi'], 1)} | "
            f"MACD: {fmt(item['macd'], 6)}"
        )
        lines.append(
            f"حمایت: {fmt(item['support'], 6)}"
        )
        lines.append(
            f"مقاومت: {fmt(item['resistance'], 6)}"
        )

        if item["volume_ratio"] is not None:
            lines.append(
                f"حجم نسبت به میانگین: "
                f"{fmt(item['volume_ratio'], 2)} برابر"
            )

    # دفتر سفارشات
    lines.extend(["", "۲) دفتر سفارشات"])

    orderbook = get_orderbook(currency)

    if orderbook:
        lines.append(f"بازار: {orderbook['symbol']}")
        lines.append(
            f"فشار خرید: {fmt(orderbook['buy'], 1)}٪"
        )
        lines.append(
            f"فشار فروش: {fmt(orderbook['sell'], 1)}٪"
        )
        lines.append(
            "توجه: سفارش‌ها ممکن است لغو شوند."
        )
    else:
        lines.append("اطلاعات دفتر سفارشات در دسترس نیست.")

    # جمع‌بندی جهت
    directions = [x["direction"] for x in valid]
    bullish = directions.count("صعودی")
    bearish = directions.count("نزولی")

    direction = "نامشخص"

    if len(valid) == 3:
        four_hour = results["۴ ساعت"]["direction"]

        if bullish >= 2 and four_hour == "صعودی":
            direction = "تمایل صعودی"
        elif bearish >= 2 and four_hour == "نزولی":
            direction = "تمایل نزولی"
        else:
            direction = "خنثی یا دارای اختلاف"

    lines.extend([
        "",
        "۳) جمع‌بندی اولیه",
        direction
    ])

    # حد ضرر و هدف صرفاً تخمینی
    if len(valid) == 3:
        base = results["۴ ساعت"]
        distance = base["atr"] * 1.5

        if direction == "تمایل صعودی" and distance > 0:
            lines.append(
                f"حد ضرر تخمینی: "
                f"{fmt(base['price'] - distance, 8)}"
            )
            lines.append(
                f"هدف تخمینی: "
                f"{fmt(base['price'] + distance * 2, 8)}"
            )

        elif direction == "تمایل نزولی" and distance > 0:
            lines.append(
                f"حد ضرر تخمینی: "
                f"{fmt(base['price'] + distance, 8)}"
            )
            lines.append(
                f"هدف تخمینی: "
                f"{fmt(base['price'] - distance * 2, 8)}"
            )

    # اخبار
    lines.extend(["", "۴) اخبار بازار"])

    news = get_news(currency)

    if news:
        for item in news:
            lines.append("• " + item["title"][:180])
            lines.append(
                f"منبع: {item['source']} | "
                f"زمان: {item['date']}"
            )
            if item["url"]:
                lines.append(item["url"])
    else:
        lines.append(
            "اخبار دریافت نشد؛ کلید اخبار تنظیم نشده "
            "یا سرویس پاسخ نداده است."
        )

    # فعالیت نهنگ‌ها
    lines.extend([
        "",
        "۵) فعالیت نهنگ‌ها",
        "این بخش هنوز به منبع معتبر و تأییدشده متصل نیست."
    ])

    # هوش مصنوعی
    lines.extend(["", "۶) بررسی هوش مصنوعی"])

    evidence = "\n".join(lines)

    if AI_KEY and AI_MODEL_1 and AI_MODEL_2:
        prompt = (
            "داده‌های زیر را مستقل بررسی کن. "
            "چیزی را حدس نزن. ریسک‌ها و اختلاف نظر را "
            "واضح بیان کن. هیچ معامله‌ای انجام نده.\n\n"
            + evidence
        )

        ai1 = ask_ai(AI_MODEL_1, prompt)
        ai2 = ask_ai(AI_MODEL_2, prompt)

        lines.append(f"مدل اول ({AI_MODEL_1}):")
        lines.append(ai1 or "پاسخ دریافت نشد.")

        lines.append(f"مدل دوم ({AI_MODEL_2}):")
        lines.append(ai2 or "پاسخ دریافت نشد.")

    else:
        lines.append(
            "برای فعال شدن دو مدل هوش مصنوعی، "
            "کلید OpenRouter و نام دو مدل معتبر لازم است."
        )

    lines.extend([
        "",
        "⚠️ این گزارش توصیه قطعی خرید یا فروش نیست.",
        "ربات هیچ معامله‌ای انجام نمی‌دهد.",
        "تصمیم نهایی و ورود به معامله با خودت است."
    ])

    return "\n".join(lines)


# ==================================================
# راهنمای ربات
# ==================================================

def help_text():
    return (
        "🤖 راهنمای ربات تحلیل بازار\n\n"
        "برای قیمت یک ارز، نام آن را بفرست.\n"
        "مثال: بیت کوین یا دکسی\n\n"
        "برای تحلیل:\n"
        "/signal btc\n"
        "/signal dexe\n"
        "/signal eth\n\n"
        "برای همه قیمت‌ها:\n"
        "نمایش همه قیمت‌ها\n\n"
        "این ربات فقط تحلیل و هشدار می‌دهد "
        "و معامله انجام نمی‌دهد."
    )


# ==================================================
# پردازش پیام‌های بله
# ==================================================

def handle_message(chat_id, text):
    original = str(text).strip()
    normalized = normalize(original)

    if normalized in ("/start", "شروع", "منو", "menu"):
        send_message(
            chat_id,
            "سلام! 👋\nربات تحلیل و قیمت بازار آماده است.\n"
            "یک ارز را انتخاب کن یا نامش را بنویس.",
        )
        return

    if normalized in ("/help", "راهنما", "کمک"):
        send_message(chat_id, help_text())
        return

    if normalized in (
        "نمایش همه قیمت ها",
        "همه قیمت ها",
        "قیمت ها",
        "قیمت همه ارزها"
    ):
        send_message(chat_id, all_prices_report())
        return

    # دستور تحلیل با /signal یا سیگنال فارسی
    parts = normalize