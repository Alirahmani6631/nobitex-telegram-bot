
import os
import time
import logging
import threading
import requests
from datetime import datetime

from flask import Flask, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN")
NOBITEX_URL = "https://apiv2.nobitex.ir"
BALE_URL = "https://tapi.bale.ai/bot"

CAPITAL_USD = 100
RISK_PERCENT = 2
offset = 0

session = requests.Session()
session.headers.update({"User-Agent": "NobitexBaleBot/1.0"})

COINS = {
    "btc": "بیت‌کوین",
    "eth": "اتریوم",
    "dexe": "دکسی"
}


def fa_number(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def fmt(value):
    try:
        return fa_number(f"{float(value):,.4f}".rstrip("0").rstrip("."))
    except (ValueError, TypeError):
        return str(value)


def bale_call(method, data=None):
    url = f"{BALE_URL}{BALE_TOKEN}/{method}"
    response = session.post(url, json=data or {}, timeout=35)
    response.raise_for_status()
    return response.json()


def send_message(chat_id, text):
    return bale_call("sendMessage", {
        "chat_id": chat_id,
        "text": text
    })


def get_price(currency):
    response = session.get(
        f"{NOBITEX_URL}/market/stats",
        params={
            "srcCurrency": currency.lower(),
            "dstCurrency": "usdt"
        },
        timeout=20
    )
    response.raise_for_status()
    data = response.json()

    key = f"{currency.lower()}-usdt"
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

    candles = []
    for i in range(len(data.get("c", []))):
        candles.append({
            "close": float(data["c"][i]),
            "high": float(data["h"][i]),
            "low": float(data["l"][i])
        })

    # حذف کندل احتمالا ناتمام
    if len(candles) > 1:
        candles = candles[:-1]

    return candles


def ema(values, period):
    if len(values) < period:
        return None

    result = sum(values[:period]) / period
    multiplier = 2 / (period + 1)

    for value in values[period:]:
        result = (value * multiplier) + (
            result * (1 - multiplier)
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

    if None in (fast, slow, current_rsi, current_atr):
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
                currency, resolution
            )
        except Exception:
            logging.exception("Candle analysis failed")

    if any(value is None for value in results.values()):
        return (
            "اطلاعات کندل کافی دریافت نشد.\n"
            "لطفاً کمی بعد دوباره امتحان کن."
        )

    directions = [
        item["direction"] for item in results.values()
    ]

    bullish = directions.count("صعودی")
    bearish = directions.count("نزولی")

    if bullish >= 2 and results["۴ ساعت"]["direction"] == "صعودی":
        direction = "لانگ (خرید)"

    elif bearish >= 2 and results["۴ ساعت"]["direction"] == "نزولی":
        direction = "شورت (فروش)"

    else:
        return (
            "⚠️ فعلاً سیگنال معتبر نداریم.\n\n"
            "سه تایم‌فریم هم‌جهت نیستند.\n"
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
        target = entry + (distance * 2)
    else:
        stop = entry + distance
        target = entry - (distance * 2)

    return (
        f"📊 تحلیل {currency.upper()}/USDT\n\n"
        f"جهت احتمالی: {direction}\n"
        f"قیمت ورود مرجع: {fmt(entry)}\n"
        f"حد ضرر پیشنهادی: {fmt(stop)}\n"
        f"حد سود پیشنهادی: {fmt(target)}\n"
        f"نسبت سود به ضرر: ۲ به ۱\n"
        f"سرمایه مبنا: {fmt(CAPITAL_USD)} دلار\n"
        f"ریسک فرضی هر معامله: {fmt(risk_usd)} دلار\n\n"
        "وضعیت تایم‌فریم‌ها:\n"
        + "\n".join(
            f"{name}: {item['direction']} | RSI: {fmt(item['rsi'])}"
            for name, item in results.items()
        )
        + "\n\n⚠️ این تحلیل تضمین سود نیست."
        "\nقیمت ورود، قیمت مرجع زمان تحلیل است."
        "\nمعامله واقعی انجام نشده است."
    )


def handle_message(message):
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip().lower()

    text = text.replace("،", " ")
    parts = text.split()

    if not parts:
        return

    command = parts[0].split("@")[0]

    if command in ["/start", "شروع"]:
        send_message(
            chat_id,
            "سلام! 👋 به ربات هوشمند نوبیتکس خوش آمدی.\n\n"
            "دستورات:\n"
            "/price btc - قیمت بیت‌کوین\n"
            "/price eth - قیمت اتریوم\n"
            "/price dexe - قیمت دکسی\n"
            "/signal dexe - تحلیل سه تایم‌فریم\n"
            "/help - راهنما\n\n"
            "همچنین می‌توانی بنویسی:\n"
            "قیمت btc\n"
            "سیگنال dexe"
        )

    elif command in ["/help", "راهنما"]:
        send_message(
            chat_id,
            "📌 راهنمای ربات\n\n"
            "قیمت btc\n"
            "قیمت eth\n"
            "قیمت dexe\n\n"
            "سیگنال dexe\n"
            "سیگنال btc\n\n"
            "تحلیل بر اساس ۱۵ دقیقه، ۱ ساعت و ۴ ساعت است."
        )

    elif command in ["/price", "قیمت"]:
        currency = parts[1] if len(parts) > 1 else "btc"

        if currency not in COINS:
            send_message(chat_id, "ارز موردنظر پشتیبانی نمی‌شود.")
            return

        stats = get_price(currency)

        if not stats:
            send_message(chat_id, "اطلاعات قیمت پیدا نشد.")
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

    elif command in ["/signal", "سیگنال"]:
        currency = parts[1] if len(parts) > 1 else "dexe"

        if currency not in COINS:
            send_message(chat_id, "ارز موردنظر پشتیبانی نمی‌شود.")
            return

        send_message(chat_id, "در حال بررسی سه تایم‌فریم... ⏳")

        result = make_signal(currency)
        send_message(chat_id, result)

    else:
        send_message(
            chat_id,
            "دستور را متوجه نشدم.\n"
            "برای راهنما /help را بفرست."
        )


def polling():
    global offset

    while True:
        try:
            if not BALE_TOKEN:
                logging.error("BALE_BOT_TOKEN is missing")
                time.sleep(10)
                continue

            data = bale_call("getUpdates", {
                "offset": offset,
                "timeout": 25
            })

            if not data.get("ok"):
                logging.error("Bale API error: %s", data)
                time.sleep(5)
                continue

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
                                "خطا در پردازش درخواست. کمی بعد دوباره امتحان کن."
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
    thread = threading.Thread(target=polling, daemon=True)
    thread.start()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
