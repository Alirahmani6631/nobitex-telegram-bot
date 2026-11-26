import os
import logging
import requests
from flask import Flask, request, abort, jsonify

logging.basicConfig(level=logging.INFO)
app = Flask(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "").strip()
BASE_URL = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")

def telegram(method, payload):
    if not BOT_TOKEN:
        logging.error("TELEGRAM_BOT_TOKEN is not configured")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    try:
        response = requests.post(url, json=payload, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        logging.error("Telegram API request failed: %s", exc)

def send_message(chat_id, text):
    telegram("sendMessage", {"chat_id": chat_id, "text": text})

def menu_text():
    return (
        "🤖 ربات Nobitex AI Trader روشن شد.\n\n"
        "نسخه فعلی فقط پنل آزمایشی است و هنوز معامله واقعی یا سیگنال زنده انجام نمی‌دهد.\n\n"
        "دستورها:\n"
        "/status - وضعیت ربات\n"
        "/markets - وضعیت اتصال بازار (فعلاً در حال آماده‌سازی)\n"
        "/signals - سیگنال‌ها (فعلاً غیرفعال)\n"
        "/risk - توضیح مدیریت ریسک\n"
        "/pause - توقف حالت آزمایشی"
    )

def handle_message(message):
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = (message.get("text") or "").strip().split()
    if not chat_id or not text:
        return

    command = text[0].split("@")[0].lower()

    if command in ("/start", "/help"):
        send_message(chat_id, menu_text())
    elif command == "/status":
        send_message(
            chat_id,
            "وضعیت: پنل تلگرام متصل است ✅\n"
            "معاملات واقعی: خاموش 🔒\n"
            "تحلیل زنده بازار: هنوز متصل نشده\n"
            "حالت فعلی: راه‌اندازی اولیه"
        )
    elif command == "/markets":
        send_message(
            chat_id,
            "اتصال قیمت‌های نوبیتکس هنوز به این نسخه اضافه نشده است.\n"
            "فعلاً هیچ قیمت یا وضعیت بازاری را حدس نمی‌زنم."
        )
    elif command == "/signals":
        send_message(
            chat_id,
            "هنوز سیگنال زنده تولید نمی‌شود.\n"
            "ابتدا باید داده بازار متصل و روش تحلیل در حالت آزمایشی بررسی شود."
        )
    elif command == "/risk":
        send_message(
            chat_id,
            "قواعد ایمنی نسخه آزمایشی:\n"
            "• معامله واقعی خاموش است.\n"
            "• اهرم و حجم معامله تا زمان آزمون تعیین نمی‌شود.\n"
            "• قبل از هر اتصال واقعی، حد ضرر و سقف زیان روزانه باید مشخص شود."
        )
    elif command == "/pause":
        send_message(chat_id, "حالت آزمایشی متوقف شد. در این نسخه هنوز سفارش واقعی ثبت نمی‌شود.")
    else:
        send_message(chat_id, "دستور را نشناختم. برای دیدن راهنما /start را بفرست.")

@app.get("/")
def health():
    return jsonify({"ok": True, "service": "Nobitex Telegram Bot", "mode": "setup_only"})

@app.post("/telegram/<path_secret>")
def webhook(path_secret):
    if not WEBHOOK_SECRET or path_secret != WEBHOOK_SECRET:
        abort(404)
    if request.headers.get("X-Telegram-Bot-Api-Secret-Token", "") != WEBHOOK_SECRET:
        abort(403)
    update = request.get_json(silent=True) or {}
    message = update.get("message") or update.get("edited_message") or {}
    handle_message(message)
    return jsonify({"ok": True})

@app.get("/setup-webhook")
def setup_webhook():
    # Call manually after deployment by visiting /setup-webhook?key=YOUR_WEBHOOK_SECRET
    if not WEBHOOK_SECRET or request.args.get("key", "") != WEBHOOK_SECRET:
        abort(404)
    if not BOT_TOKEN or not BASE_URL:
        return jsonify({"ok": False, "error": "Missing TELEGRAM_BOT_TOKEN or RENDER_EXTERNAL_URL"}), 400
    webhook_url = f"{BASE_URL}/telegram/{WEBHOOK_SECRET}"
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook",
            json={
                "url": webhook_url,
                "secret_token": WEBHOOK_SECRET,
                "allowed_updates": ["message"]
            },
            timeout=20
        )
        data = r.json()
        return jsonify(data), (200 if data.get("ok") else 502)
    except requests.RequestException:
        return jsonify({"ok": False, "error": "Could not reach Telegram API"}), 502
