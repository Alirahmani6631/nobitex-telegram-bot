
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
session.headers.update({"User-Agent": "NobitexBaleBot/1.0"})

COINS = {
    "btc": "بیت‌کوین",
    "eth": "اتریوم",
    "dexe": "دکسی"
}


def normalize(text):
    text = text.lower().strip()
    text = text.replace("ي", "ی")
    text = text.replace("ك", "ک")
    text = text.replace("\u200c", " ")
    text = text.replace("‌", " ")
    text = text.replace("،", " ")
    text = text.replace(",", " ")
    text = text.replace(".", " ")
    return " ".join(text.split())


def fa_number(value):
    return str(value).translate(
        str.maketrans(
            "0123456789",
            "۰۱۲۳۴۵۶۷۸۹"
        )
    )


def fmt(value):
    try:
        number = f"{float(value):,.4f}"
        number = number.rstrip("0").rstrip(".")
        return fa_number(number)
    except (ValueError, TypeError):
        return "نامشخص"


def bale_call(method, data=None):
    if not BALE_TOKEN:
        raise RuntimeError("BALE_BOT_TOKEN is missing")

    url = f"{BALE_URL}{BALE_TOKEN}/{method}"

    response = session.post(
        url,
        json=data or {},
        timeout=35
    )
    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return result


def send_message(chat_id, text):
    return bale_call("sendMessage", {
        "chat_id": chat_id,
        "text": text
    })


def get_price(currency):
    response = session.get(
        f"{NOBITEX_URL}/market/stats",
        params={
            "srcCurrency": currency,
            "dstCurrency": "usdt"
        },
        timeout=20
    )

    response.raise_for_status()
    data = response.json()

    key = f"{currency}-usdt"

    return data.get("stats", {}).get(key)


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

    if not closes or len(closes) != len(highs):
        return None

    if len(closes) != len(lows):
        return None

    candles = []

    for i in range(len(closes)):
        candles.append({
            "close": float(closes[i]),
            "high": float(highs[i]),
            "low": float(lows[i])
        })

    # حذف آخرین کندل برای کاهش خطای کندل ناتمام
    if len(candles) > 1:
        candles = candles[:-1]

    return candles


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

    if not candles or len(candles) < 35:
        return None

    closes = [x["close"] for x in candles]

    fast = ema(closes, 9)
    slow = ema(closes, 21)
    current_rsi = rsi(closes)
    current_atr = atr(candles)

    if any(
        x is None
        for x in [fast, slow, current_rsi, current_atr]
    ):
        return None

    direction = "خنثی"

    if fast > slow and 50 < current_rsi < 70:
        direction = "صعودی"

    elif fast < slow and 30 < current_rsi < 50:
        direction = "نزولی"

    return {
        "direction": direction,
        "rsi": current_rsi,
        "ema9": fast,
        "ema21": slow,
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
            results[name] = analyze_timeframe(
                currency,
                resolution
            )
        except Exception:
            logging.exception(
                "Analysis failed: %s",
                name
            )
            results[name] = None

    if any(x is None for x in results.values()):
        return (
            "⚠️ اطلاعات کافی از کندل‌های بازار دریافت نشد.\n"
            "ممکن است بازار این ارز در نوبیتکس موجود نباشد.\n"
            "لطفاً بعداً دوباره امتحان کن."
        )

    directions = [
        item["direction"]
        for item in results.values()
    ]

    bullish = directions.count("صعودی")
    bearish = directions.count("نزولی")

    if (
        bullish >= 2
        and results["۴ ساعت"]["direction"] == "صعودی"
    ):
        direction = "لانگ (خرید)"

    elif (
        bearish >= 2
        and results["۴ ساعت"]["direction"] == "نزولی"
    ):
        direction = "شورت (فروش)"

    else:
        return (
            "⚠️ فعلاً سیگنال معتبر نداریم.\n\n"
            "سه تایم‌فریم هماهنگی کافی ندارند.\n"
            "بهتر است منتظر بمانیم."
        )

    base = results["۴ ساعت"]
    entry = base["price"]
    distance = base["atr"] * 1.5

    if distance <= 0:
        return "محاسبه حد ضرر ممکن نشد."

    risk_usd = CAPITAL_USD * RISK_PERCENT / 100

    if direction.startswith("لانگ"):
        stop = entry - distance
        target = entry + distance * 2
    else:
        stop = entry + distance
        target = entry - distance * 2

    report = [
        f"📊 تحلیل {currency.upper()}/USDT",
        "",
        f"جهت احتمالی: {direction}",
        f"قیمت ورود مرجع: {fmt(entry)}",
        f"حد ضرر پیشنهادی: {fmt(stop)}",
        f"حد سود پیشنهادی: {fmt(target)}",
        "نسبت سود به ضرر: ۲ به ۱",
        f"سرمایه مبنا: {fmt(CAPITAL_USD)} دلار",
        f"ریسک فرضی: {fmt(risk_usd)} دلار",
        "",
        "وضعیت تایم‌فریم‌ها:"
    ]

    for name, item in results.items():
        report.append(
            f"{name}: {item['direction']} | "
            f"RSI: {fmt(item['rsi'])}"
        )

    report.extend([
        "",
        "⚠️ تحلیل تضمین سود نیست.",
        "معامله واقعی انجام نشده است.",
        "قیمت ورود، قیمت مرجع زمان تحلیل است."
    ])

    return "\n".join(report)


def find_currency(text):
    aliases = {
        "btc": "btc",
        "bitcoin": "btc",
        "بیت کوین": "btc",
        "بیت کویین": "btc",
        "بیتکوین": "btc",
        "بیت کویین": "btc",
        "بیت": "btc",

        "eth": "eth",
        "ethereum": "eth",
        "اتریوم": "eth",

        "dexe": "dexe",
        "دکسی": "dexe",
        "دکس": "dexe"
    }

    text = normalize(text)

    if text in aliases:
        return aliases[text]

    words = text.split()

    for phrase, currency in aliases.items():
        if phrase in words:
            return currency

    return None


def handle_message(message):
    global WATCH_CHAT_ID

    chat_id = message["chat"]["id"]
    WATCH_CHAT_ID = chat_id

    raw_text = message.get("text", "")
    text = normalize(raw_text)

    if not text:
        return

    parts = text.split()
    command = parts[0].split("@")[0]

    # شروع ربات
    if command in ["/start", "شروع"]:
        send_message(
            chat_id,
            "سلام! 👋 به ربات هوشمند نوبیتکس خوش آمدی.\n\n"
            "📌 دستورات فارسی:\n\n"
            "قیمت بیت کوین\n"
            "قیمت اتریوم\n"
            "قیمت دکسی\n\n"
            "سیگنال بیت کوین\n"
            "سیگنال اتریوم\n"
            "سیگنال دکسی\n\n"
            "📌 دستورات انگلیسی:\n"
            "/price btc\n"
            "/price eth\n"
            "/price dexe\n"
            "/signal btc\n"
            "/signal eth\n"
            "/signal dexe\n\n"
            "برای راهنما بنویس: راهنما"
        )
        return

    if command in ["/help", "راهنما"]:
        send_message(
            chat_id,
            "📌 راهنمای ربات\n\n"
            "قیمت بیت کوین\n"
            "قیمت اتریوم\n"
            "قیمت دکسی\n\n"
            "سیگنال بیت کوین\n"
            "سیگنال اتریوم\n"
            "سیگنال دکسی\n\n"
            "همچنین دستورهای انگلیسی /price و /signal فعال هستند."
        )
        return

    # تشخیص نوع درخواست
    if command == "/price":
        action = "price"
        currency_text = " ".join(parts[1:])

    elif command == "/signal":
        action = "signal"
        currency_text = " ".join(parts[1:])

    elif parts[0] == "قیمت":
        action = "price"
        currency_text = " ".join(parts[1:])

    elif parts[0] == "سیگنال":
        action = "signal"
        currency_text = " ".join(parts[1:])

    else:
        send_message(
            chat_id,
            "دستور را متوجه نشدم.\n"
            "مثلاً بنویس: قیمت بیت کوین\n"
            "یا: سیگنال دکسی"
        )
        return

    currency = find_currency(currency_text)

    if not currency:
        send_message(
            chat_id,
            "نام ارز را درست وارد کن.\n"
            "بیت کوین، اتریوم یا دکسی"
        )
        return

    # دریافت قیمت
    if action == "price":
        try:
            stats = get_price(currency)

            if not stats:
                send_message(
                    chat_id,
                    "قیمت این ارز در نوبیتکس پیدا نشد."
                )
                return

            send_message(
                chat_id,
                f"📊 قیمت {COINS[currency]}\n\n"
                f"💰 آخرین قیمت: {fmt(stats.get('latest'))} تتر\n"
                f"📈 تغییر روزانه: {fmt(stats.get('dayChange'))} درصد\n"
                f"🔺 بالاترین قیمت: {fmt(stats.get('dayHigh'))}\n"
                f"🔻 پایین‌ترین قیمت: {fmt(stats.get('dayLow'))}\n\n"
                "منبع: نوبیتکس"
            )

        except Exception:
            logging.exception("Price request failed")
            send_message(
                chat_id,
                "خطا در دریافت قیمت. دوباره تلاش کن."
            )

    # تحلیل بازار
    elif action == "signal":
        send_message(
            chat_id,
            "در حال بررسی بازار و سه تایم‌فریم... ⏳"
        )

        try:
            result = make_signal(currency)
            send_message(chat_id, result)

        except Exception:
            logging.exception("Signal request failed")
            send_message(
                chat_id,
                "خطا در تحلیل بازار. کمی بعد دوباره امتحان کن."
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
                    "🔔 سیگنال جدید بازار\n\n" + result
                )

                LAST_AUTO_SIGNAL[currency] = direction

            except Exception:
                logging.exception(
                    "Automatic monitoring failed: %s",
                    currency
                )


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
                        logging.exception(
                            "Message handling failed"
                        )

                        try:
                            send_message(
                                message["chat"]["id"],
                                "خطا در اجرای درخواست. دوباره تلاش کن."
                            )
                        except Exception:
                            logging.exception(
                                "Error reply failed"
                            )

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
    return jsonify({
        "ok": True
    })


if BALE_TOKEN:
    threading.Thread(
        target=polling,
        daemon=True
    ).start()

    threading.Thread(
        target=auto_monitor,
        daemon=True
    ).start()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=8000
    )
