
import os
import time
import logging
import threading
import requests

from flask import Flask, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN")
NOBITEX_URL = "https://apiv2.nobitex.ir"
BALE_URL = "https://tapi.bale.ai/bot"

CAPITAL_USD = 100
RISK_PERCENT = 2
WATCH_CHAT_ID = None
LAST_AUTO_SIGNAL = {}
offset = 0

session = requests.Session()
session.headers.update({"User-Agent": "NobitexBaleBot/2.0"})

COINS = {
    "dexe": "دکسی",
    "btc": "بیت‌کوین",
    "eth": "اتریوم",
    "dogs": "داگز",
    "ton": "تون‌کوین",
    "not": "نات‌کوین",
    "bnb": "بایننس‌کوین",
    "doge": "دوج‌کوین",
    "usdt": "تتر",
    "hmstr": "همستر",
    "gram": "گرام",
    "xaut": "تترگلد",
    "gold": "طلا",
    "oil": "نفت"
}

SIGNAL_COINS = [
    "dexe", "btc", "eth", "dogs",
    "ton", "not", "bnb", "doge"
]

KEYBOARD = {
    "keyboard": [
        [{"text": "دکسی"}, {"text": "بیت کوین"}],
        [{"text": "اتریوم"}, {"text": "داگز"}],
        [{"text": "تون"}, {"text": "نات کوین"}],
        [{"text": "بی ان بی"}, {"text": "دوج"}],
        [{"text": "تتر"}, {"text": "دلار"}],
        [{"text": "همستر"}, {"text": "گرام"}],
        [{"text": "طلا"}, {"text": "نفت"}],
        [{"text": "تترگلد"}, {"text": "نمایش همه قیمت‌ها"}],
        [{"text": "راهنما"}]
    ],
    "resize_keyboard": True,
    "is_persistent": True
}


def normalize(value):
    value = str(value).lower().strip()
    value = value.replace("ي", "ی").replace("ك", "ک")
    value = value.replace("‌", " ").replace("\u200c", " ")
    value = value.replace("ـ", "")
    value = value.replace("،", " ").replace(",", " ")
    value = value.replace(".", " ")
    value = value.replace("/", " ")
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
    except (ValueError, TypeError):
        return "نامشخص"


def bale_call(method, data=None):
    if not BALE_TOKEN:
        raise RuntimeError("BALE_BOT_TOKEN تنظیم نشده است")

    url = f"{BALE_URL}{BALE_TOKEN}/{method}"
    response = session.post(url, json=data or {}, timeout=35)
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return result


def send_message(chat_id, text, keyboard=True):
    data = {
        "chat_id": chat_id,
        "text": text
    }

    if keyboard:
        data["reply_markup"] = KEYBOARD

    return bale_call("sendMessage", data)


def get_stats(currency, destination="usdt"):
    response = session.get(
        f"{NOBITEX_URL}/market/stats",
        params={
            "srcCurrency": currency,
            "dstCurrency": destination
        },
        timeout=20
    )
    response.raise_for_status()
    data = response.json()
    stats = data.get("stats", {})

    key = f"{currency}-{destination}"
    result = stats.get(key)

    if result:
        return result

    for item in stats.values():
        if isinstance(item, dict) and item.get("latest") is not None:
            return item

    return None


def get_usdt_toman():
    try:
        stats = get_stats("usdt", "rls")
        if stats and stats.get("latest"):
            # قیمت بازار ریالی است؛ تبدیل ریال به تومان
            return float(stats["latest"]) / 10
    except Exception:
        logging.exception("USDT conversion price failed")

    return None


def get_price(currency):
    if currency == "usdt":
        return {
            "usd": 1.0,
            "change": None
        }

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
            f"📊 {name}\n\n"
            "قیمت زنده این دارایی از منبع معتبر در دسترس نیست.\n"
            "برای جلوگیری از نمایش قیمت اشتباه، عددی نمایش نمی‌دهیم."
        )

    try:
        result = get_price(currency)

        if not result:
            return (
                f"📊 {name}\n\n"
                "قیمت این دارایی در بازار قابل‌دریافت نوبیتکس پیدا نشد."
            )

        usd = result["usd"]
        usdt_toman = get_usdt_toman()

        lines = [
            f"📊 قیمت {name}",
            "",
            f"💵 قیمت دلاری: {fmt(usd, 8)} دلار"
        ]

        if usdt_toman:
            toman = usd * usdt_toman
            lines.append(f"💰 قیمت تومانی: {fmt(toman, 0)} تومان")
        else:
            lines.append("💰 قیمت تومانی: نرخ تبدیل تتر در دسترس نیست.")

        if result.get("change") is not None:
            lines.append(
                f"📈 تغییر ۲۴ ساعته: {fmt(result['change'], 2)} درصد"
            )

        lines.extend([
            "",
            "منبع قیمت: بازار نوبیتکس",
            "قیمت‌ها هنگام درخواست دریافت شده‌اند."
        ])

        return "\n".join(lines)

    except Exception:
        logging.exception("Price request failed: %s", currency)
        return (
            f"دریافت قیمت {name} با خطا روبه‌رو شد.\n"
            "لطفاً کمی بعد دوباره امتحان کن."
        )


def get_candles(currency, resolution):
    symbol = currency.upper() + "USDT"

    response = session.get(
        f"{NOBITEX_URL}/market/udf/history",
        params={
            "symbol": symbol,
            "resolution": str(resolution),
            "countback": 100,
            "to": int(time.time())
        },
        timeout=25
    )

    response.raise_for_status()
    data = response.json()

    if data.get("s") != "ok":
        return None

    closes = data.get("c", [])
    highs = data.get("h", [])
    lows = data.get("l", [])

    if not closes or len(closes) != len(highs) or len(closes) != len(lows):
        return None

    candles = []

    for i in range(len(closes)):
        candles.append({
            "close": float(closes[i]),
            "high": float(highs[i]),
            "low": float(lows[i])
        })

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

    if not candles or len(candles) < 35:
        return None

    closes = [x["close"] for x in candles]

    fast = ema(closes, 9)
    slow = ema(closes, 21)
    current_rsi = rsi(closes)
    current_atr = atr(candles)

    if any(x is None for x in [fast, slow, current_rsi, current_atr]):
        return None

    direction = "خنثی"

    if fast > slow and 50 < current_rsi < 70:
        direction = "صعودی"
    elif fast < slow and 30 < current_rsi < 50:
        direction = "نزولی"

    return {
        "direction": direction,
        "rsi": current_rsi,
        "atr": current_atr,
        "price": closes[-1]
    }


def make_signal(currency):
    timeframes = {
        "۱۵ دقیقه": 15,
        "۱ ساعت": 60,
        "۴ ساعت": 240
    }

    results = {}

    for name, resolution in timeframes.items():
        try:
            results[name] = analyze_timeframe(currency, resolution)
        except Exception:
            logging.exception("Analysis failed: %s", name)
            results[name] = None

    if any(x is None for x in results.values()):
        return (
            "⚠️ سیگنال معتبر وجود ندارد.\n"
            "اطلاعات کافی برای تحلیل سه تایم‌فریم دریافت نشد."
        )

    directions = [item["direction"] for item in results.values()]
    bullish = directions.count("صعودی")
    bearish = directions.count("نزولی")

    if bullish >= 2 and results["۴ ساعت"]["direction"] == "صعودی":
        direction = "لانگ (خرید)"
    elif bearish >= 2 and results["۴ ساعت"]["direction"] == "نزولی":
        direction = "شورت (فروش)"
    else:
        return (
            "⚠️ سیگنال معتبر وجود ندارد.\n"
            "سه تایم‌فریم هماهنگی کافی ندارند."
        )

    base = results["۴ ساعت"]
    entry = base["price"]
    distance = base["atr"] * 1.5

    if distance <= 0:
        return "⚠️ سیگنال معتبر وجود ندارد؛ محاسبه حد ضرر ممکن نشد."

    risk_usd = CAPITAL_USD * RISK_PERCENT / 100

    if direction.startswith("لانگ"):
        stop = entry - distance
        target = entry + distance * 2
    else:
        stop = entry + distance
        target = entry - distance * 2

    lines = [
        f"📈 تحلیل {currency.upper()}/USDT",
        "",
        f"جهت احتمالی: {direction}",
        f"قیمت ورود مرجع: {fmt(entry, 8)} دلار",
        f"حد ضرر: {fmt(stop, 8)} دلار",
        f"حد سود: {fmt(target, 8)} دلار",
        "نسبت سود به ضرر: ۲ به ۱",
        f"سرمایه مبنا: {fmt(CAPITAL_USD)} دلار",
        f"ریسک فرضی: {fmt(risk_usd)} دلار",
        "",
        "وضعیت تایم‌فریم‌ها:"
    ]

    for name, item in results.items():
        lines.append(
            f"{name}: {item['direction']} | RSI: {fmt(item['rsi'], 2)}"
        )

    lines.extend([
        "",
        "⚠️ این تحلیل تضمین سود نیست.",
        "معامله واقعی انجام نشده است."
    ])

    return "\n".join(lines)


ALIASES = {
    "dexe": "dexe",
    "دکسی": "dexe",
    "دکس": "dexe",

    "btc": "btc",
    "bitcoin": "btc",
    "بیت کوین": "btc",
    "بیتکوین": "btc",
    "بیت کویین": "btc",
    "بیت": "btc",

    "eth": "eth",
    "ethereum": "eth",
    "اتریوم": "eth",

    "dogs": "dogs",
    "داگز": "dogs",
    "داگ": "dogs",

    "ton": "ton",
    "toncoin": "ton",
    "تون": "ton",
    "تون کوین": "ton",
    "تون کویین": "ton",

    "not": "not",
    "notcoin": "not",
    "نات": "not",
    "نات کوین": "not",
    "نات کویین": "not",

    "bnb": "bnb",
    "binance coin": "bnb",
    "بی ان بی": "bnb",
    "بایننس": "bnb",

    "doge": "doge",
    "dogecoin": "doge",
    "دوج": "doge",
    "دوج کوین": "doge",
    "دوج کویین": "doge",

    "usdt": "usdt",
    "tether": "usdt",
    "تتر": "usdt",
    "دلار": "usdt",
    "دلار آمریکا": "usdt",
    "usd": "usdt",

    "hmstr": "hmstr",
    "hamster": "hmstr",
    "همستر": "hmstr",

    "gram": "gram",
    "گرام": "gram",

    "xaut": "xaut",
    "tether gold": "xaut",
    "تترگلد": "xaut",
    "تتر گلد": "xaut",

    "gold": "gold",
    "طلا": "gold",

    "oil": "oil",
    "نفت": "oil"
}


def find_currency(text):
    text = normalize(text)

    if text in ALIASES:
        return ALIASES[text]

    # اول عبارت‌های چندکلمه‌ای را بررسی می‌کنیم
    for phrase in sorted(ALIASES, key=len, reverse=True):
        if phrase in text:
            return ALIASES[phrase]

    return None


def all_prices_report():
    lines = ["📊 نمایش قیمت دارایی‌ها", ""]

    for currency in COINS:
        lines.append(price_report(currency))
        lines.append("\n--------------------\n")

    return "\n".join(lines)


def handle_message(message):
    global WATCH_CHAT_ID

    chat_id = message["chat"]["id"]
    WATCH_CHAT_ID = chat_id

    raw_text = message.get("text", "")
    text = normalize(raw_text)

    if not text:
        return

    if text in ["/start", "شروع", "/start@bot"]:
        send_message(
            chat_id,
            "سلام! 👋\n"
            "ربات قیمت و تحلیل بازار آماده است.\n\n"
            "از دکمه‌های پایین استفاده کن یا نام ارز را فارسی یا انگلیسی بنویس.\n\n"
            "مثلاً فقط بنویس: دکسی\n"
            "قیمت دلار و تومان و تحلیل آن نمایش داده می‌شود.\n\n"
            "برای دیدن قیمت همه دارایی‌ها دکمه «نمایش همه قیمت‌ها» را بزن.",
            True
        )
        return

    if text in ["/help", "راهنما"]:
        send_message(
            chat_id,
            "📌 راهنمای ربات\n\n"
            "فقط نام ارز را بنویس؛ مثلاً:\n"
            "دکسی یا DEXE\n"
            "بیت کوین یا BTC\n"
            "اتریوم یا ETH\n"
            "داگز یا DOGS\n\n"
            "قیمت به دلار و تومان و تحلیل در یک پیام می‌آید.\n"
            "اگر شرایط بازار مناسب نباشد، پیام «سیگنال معتبر وجود ندارد» نمایش داده می‌شود.\n\n"
            "برای دیدن همه قیمت‌ها دکمه نمایش همه قیمت‌ها را بزن.",
            True
        )
        return

    if text in ["/prices", "نمایش همه قیمت ها", "همه قیمت ها", "قیمت همه"]:
        send_message(chat_id, all_prices_report(), True)
        return

    currency = None
    action = "both"

    parts = text.split()

    if parts and parts[0] == "/price":
        action = "price"
        currency = find_currency(" ".join(parts[1:]))

    elif parts and parts[0] == "/signal":
        action = "signal"
        currency = find_currency(" ".join(parts[1:]))

    else:
        currency = find_currency(text)

    if not currency:
        send_message(
            chat_id,
            "نام دارایی را متوجه نشدم.\n"
            "نام فارسی یا انگلیسی آن را بنویس یا از دکمه‌های پایین استفاده کن.",
            True
        )
        return

    name = COINS.get(currency, currency.upper())

    if action == "price":
        send_message(chat_id, price_report(currency), True)
        return

    if action == "signal":
        if currency not in SIGNAL_COINS:
            result = "⚠️ سیگنال معتبر وجود ندارد.\nاطلاعات نموداری کافی برای این دارایی در دسترس نیست."
        else:
            result = make_signal(currency)

        send_message(chat_id, result, True)
        return

    # درخواست عادی: قیمت و سیگنال با هم
    send_message(
        chat_id,
        price_report(currency) + "\n\n⏳ در حال بررسی سیگنال...",
        True
    )

    if currency not in SIGNAL_COINS:
        signal = (
            "⚠️ سیگنال معتبر وجود ندارد.\n"
            "اطلاعات نموداری کافی برای تحلیل این دارایی در دسترس نیست."
        )
    else:
        try:
            signal = make_signal(currency)
        except Exception:
            logging.exception("Signal failed: %s", currency)
            signal = "⚠️ سیگنال معتبر وجود ندارد."

    send_message(
        chat_id,
        f"📊 نتیجه تحلیل {name}\n\n{signal}",
        True
    )


def auto_monitor():
    global WATCH_CHAT_ID

    while True:
        time.sleep(900)

        chat_id = WATCH_CHAT_ID

        if not chat_id:
            continue

        for currency in ["btc", "eth", "dexe"]:
            try:
                result = make_signal(currency)

                if "جهت احتمالی: لانگ" in result:
                    direction = "LONG"
                elif "جهت احتمالی: شورت" in result:
                    direction = "SHORT"
                else:
                    LAST_AUTO_SIGNAL.pop(currency, None)
                    continue

                if LAST_AUTO_SIGNAL.get(currency) == direction:
                    continue

                send_message(
                    chat_id,
                    "🔔 سیگنال جدید بازار\n\n" + result,
                    True
                )

                LAST_AUTO_SIGNAL[currency] = direction

            except Exception:
                logging.exception("Automatic monitoring failed: %s", currency)


def polling():
    global offset

    while True:
        try:
            data = bale_call(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 25
                }
            )

            for update in data.get("result", []):
                offset = update["update_id"] + 1
                message = update.get("message")

                if message and message.get("text"):
                    try:
                        handle_message(message)
                    except Exception:
                        logging.exception("Message handling failed")
                        try:
                            send_message(
                                message["chat"]["id"],
                                "خطا در اجرای درخواست. دوباره تلاش کن.",
                                True
                            )
                        except Exception:
                            logging.exception("Error reply failed")

        except Exception:
            logging.exception("Bale polling error")
            time.sleep(5)


@app.route("/")
def home():
    return jsonify({
        "ok": True,
        "service": "Nobitex Bale Bot",
        "mode": "read_only"
    })


@app.route("/health")
def health():
    return jsonify({"ok": True})


if BALE_TOKEN:
    threading.Thread(target=polling, daemon=True).start()
    threading.Thread(target=auto_monitor, daemon=True).start()
else:
    logging.error("BALE_BOT_TOKEN is not configured")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
