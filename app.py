
import os
import logging
import requests
from flask import Flask, request, abort, jsonify

logging.basicConfig(level=logging.INFO)
app = Flask(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
NOBITEX_URL = "https://apiv2.nobitex.ir"


def telegram(method, payload):
    if not BOT_TOKEN:
        logging.error("Telegram token is missing")
        return False
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/{method}",
            json=payload,
            timeout=15
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("ok"):
            logging.error("Telegram API error: %s", data)
            return False
        return True
    except requests.RequestException as exc:
        logging.error("Telegram error: %s", exc)
        return False


def send_message(chat_id, text):
    telegram("sendMessage", {"chat_id": chat_id, "text": text})


def get_market_prices():
    response = requests.get(
        f"{NOBITEX_URL}/market/stats",
        params={
            "srcCurrency": "btc,eth,usdt",
            "dstCurrency": "rls"
        },
        timeout=15
    )
    response.raise_for_status()
    data = response.json()

    if data.get("status") != "ok":
        raise ValueError("Nobitex returned an error")

    stats = data.get("stats", {})
    result = {}

    for symbol, name in [
        ("btc-rls", "Bitcoin"),
        ("eth-rls", "Ethereum"),
        ("usdt-rls", "Tether")
    ]:
        item = stats.get(symbol)
        if item and item.get("latest"):
            rial = float(item["latest"])
            result[name] = {
                "rial": rial,
                "toman": rial / 10
            }

    return result


def handle_message(message):
    chat_id = (message.get("chat") or {}).get("id")
    text = (message.get("text") or "").strip()

    if not chat_id or not text:
        return

    command = text.split()[0].split("@")[0].lower()

    if command in ("/start", "/help"):
        send_message(
            chat_id,
            "ربات Nobitex AI Trader روشن است.\n\n"
            "دستورها:\n"
            "/status - وضعیت ربات\n"
            "/markets - قیمت ارزها\n"
            "/signals - وضعیت سیگنال‌ها\n"
            "/risk - قوانین ایمنی\n"
            "/settings - تنظیمات\n"
            "/balance - وضعیت موجودی\n"
            "/stop - توقف"
        )

    elif command == "/status":
        send_message(
            chat_id,
            "وضعیت پنل: روشن\n"
            "اتصال قیمت نوبیتکس: آماده آزمایش\n"
            "معاملات واقعی: خاموش"
        )

    elif command == "/markets":
        try:
            prices = get_market_prices()
            if not prices:
                send_message(chat_id, "قیمت‌ها دریافت نشدند.")
                return

            lines = ["قیمت‌های نوبیتکس:\n"]
            for name, price in prices.items():
                lines.append(
                    f"{name}\n"
                    f"ریال: {price['rial']:,.0f}\n"
                    f"تومان: {price['toman']:,.0f}\n"
                )
            send_message(chat_id, "\n".join(lines))

        except (requests.RequestException, ValueError, KeyError) as exc:
            logging.error("Market error: %s", exc)
            send_message(
                chat_id,
                "دریافت قیمت ناموفق بود. بعداً دوباره امتحان کن."
            )

    elif command == "/signals":
        send_message(
            chat_id,
            "سیگنال هوشمند هنوز فعال نشده است.\n"
            "ابتدا باید داده‌ها آزمایش شوند."
        )

    elif command == "/risk":
        send_message(
            chat_id,
            "قوانین ایمنی:\n"
            "معاملات واقعی خاموش هستند.\n"
            "هیچ سفارش خرید یا فروشی ثبت نمی‌شود."
        )

    elif command == "/settings":
        send_message(
            chat_id,
            "تنظیمات ربات:\n"
            "حالت فعلی: فقط نمایش اطلاعات\n"
            "معاملات واقعی: خاموش\n"
            "تغییر تنظیمات معامله فعلاً غیرفعال است."
        )

    elif command == "/balance":
        send_message(
            chat_id,
            "برای نمایش موجودی، اتصال امن API فقط‌خواندنی نوبیتکس لازم است.\n"
            "فعلاً اطلاعات حساب دریافت نمی‌شود."
        )

    elif command == "/stop":
        send_message(
            chat_id,
            "توقف تأیید شد.\n"
            "معاملات واقعی خاموش هستند و هیچ سفارشی ثبت نمی‌شود."
        )

    else:
        send_message(chat_id, "برای راهنما /start را بفرست.")


@app.get("/")
def health():
    return jsonify({
        "ok": True,
        "service": "Nobitex Telegram Bot",
        "mode": "read_only"
    })


@app.post("/telegram/<path_secret>")
def webhook(path_secret):
    if not WEBHOOK_SECRET or path_secret != WEBHOOK_SECRET:
        abort(404)

    if request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    ) != WEBHOOK_SECRET:
        abort(403)

    update = request.get_json(silent=True) or {}
    message = update.get("message") or {}
    handle_message(message)

    return jsonify({"ok": True})


@app.get("/setup-webhook")
def setup_webhook():
    if not WEBHOOK_SECRET:
        abort(404)

    if request.args.get("key", "") != WEBHOOK_SECRET:
        abort(404)

    if not BOT_TOKEN or not BASE_URL:
        return jsonify({
            "ok": False,
            "error": "Missing environment variables"
        }), 400

    webhook_url = f"{BASE_URL}/telegram/{WEBHOOK_SECRET}"

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
            json={
                "url": webhook_url,
                "secret_token": WEBHOOK_SECRET,
                "allowed_updates": ["message"]
            },
            timeout=20
        )
        data = response.json()
        return jsonify(data), (200 if data.get("ok") else 502)

    except requests.RequestException as exc:
        logging.error("Webhook setup error: %s", exc)
        return jsonify({
            "ok": False,
            "error": "Telegram connection failed"
        }), 502
