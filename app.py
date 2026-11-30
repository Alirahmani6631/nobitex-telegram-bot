
import os
import time
import logging
import threading
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN")
NOBITEX_URL = "https://apiv2.nobitex.ir"
BALE_URL = "https://tapi.bale.ai/bot"

offset = 0

def bale_call(method, data=None):
    url = f"{BALE_URL}{BALE_TOKEN}/{method}"
    response = requests.post(url, json=data or {}, timeout=35)
    response.raise_for_status()
    return response.json()

def send_message(chat_id, text):
    return bale_call("sendMessage", {
        "chat_id": chat_id,
        "text": text
    })

def get_price(currency="btc", market="usdt"):
    response = requests.get(
        f"{NOBITEX_URL}/market/stats",
        params={
            "srcCurrency": currency.lower(),
            "dstCurrency": market.lower()
        },
        timeout=20
    )
    response.raise_for_status()
    data = response.json()

    key = f"{currency.lower()}-{market.lower()}"
    stats = data.get("stats", {}).get(key)

    if not stats:
        return None

    return stats

def handle_message(message):
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip().lower()

    if text in ["/start", "شروع"]:
        send_message(
            chat_id,
            "سلام! به ربات هوشمند نوبیتکس خوش آمدی.\n\n"
            "دستورات:\n"
            "/price btc - قیمت بیت کوین\n"
            "/price eth - قیمت اتریوم\n"
            "/price dexe - قیمت دکسی\n"
            "/help - راهنما"
        )

    elif text in ["/help", "راهنما"]:
        send_message(
            chat_id,
            "برای مشاهده قیمت بنویس:\n"
            "/price btc\n"
            "/price eth\n"
            "/price dexe\n\n"
            "اطلاعات از بازار نوبیتکس دریافت می‌شود."
        )

    elif text.startswith("/price"):
        parts = text.split()
        currency = parts[1] if len(parts) > 1 else "btc"

        stats = get_price(currency, "usdt")

        if not stats:
            send_message(chat_id, "این بازار پیدا نشد.")
            return

        price = stats.get("latest", "نامشخص")
        change = stats.get("dayChange", "نامشخص")
        high = stats.get("dayHigh", "نامشخص")
        low = stats.get("dayLow", "نامشخص")

        send_message(
            chat_id,
            f"📊 بازار {currency.upper()}/USDT\n\n"
            f"💰 آخرین قیمت: {price}\n"
            f"📈 تغییر روزانه: {change}%\n"
            f"🔺 بالاترین: {high}\n"
            f"🔻 پایین‌ترین: {low}\n\n"
            "منبع: نوبیتکس"
        )

    else:
        send_message(
            chat_id,
            "دستور نامعتبر است.\nبرای راهنما /help را بفرست."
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
