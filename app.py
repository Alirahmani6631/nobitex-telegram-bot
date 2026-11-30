
import os
import time
import logging
import threading
import requests
from flask import Flask, jsonify

# ---------------- CONFIG ----------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    force=True
)

app = Flask(__name__)

BALE_TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()
BALE_API = "https://tapi.bale.ai/bot"
NOBITEX_API = "https://apiv2.nobitex.ir"

offset = 0
polling_started = False
polling_lock = threading.Lock()

HTTP = requests.Session()
HTTP.headers.update({"User-Agent": "Nobitex-ReadOnly-Bot/1.0"})

# ---------------- ASSETS ----------------

ASSETS = {
    "btc": ("بیت کوین", "btc"),
    "bitcoin": ("بیت کوین", "btc"),
    "بیت کوین": ("بیت کوین", "btc"),
    "eth": ("اتریوم", "eth"),
    "ethereum": ("اتریوم", "eth"),
    "اتریوم": ("اتریوم", "eth"),
    "bnb": ("بایننس کوین", "bnb"),
    "بایننس": ("بایننس کوین", "bnb"),
    "ton": ("تون", "ton"),
    "تون": ("تون", "ton"),
    "dogs": ("داگز", "dogs"),
    "داگز": ("داگز", "dogs"),
    "not": ("نات کوین", "not"),
    "نات": ("نات کوین", "not"),
    "نات کوین": ("نات کوین", "not"),
    "dexe": ("دکسی", "dexe"),
    "دکسی": ("دکسی", "dexe"),
    "دکسی‌": ("دکسی", "dexe"),
    "hmstr": ("همستر", "hmstr"),
    "همستر": ("همستر", "hmstr"),
    "trx": ("ترون", "trx"),
    "ترون": ("ترون", "trx"),
    "xrp": ("ریپل", "xrp"),
    "ریپل": ("ریپل", "xrp"),
    "sol": ("سولانا", "sol"),
    "سولانا": ("سولانا", "sol"),
    "ada": ("کاردانو", "ada"),
    "کاردانو": ("کاردانو", "ada"),
    "doge": ("دوج کوین", "doge"),
    "دوج": ("دوج کوین", "doge"),
}

PRICE_ASSETS = [
    ("بیت کوین", "btc"),
    ("اتریوم", "eth"),
    ("بایننس کوین", "bnb"),
    ("تون", "ton"),
    ("داگز", "dogs"),
    ("نات کوین", "not"),
    ("دکسی", "dexe"),
    ("همستر", "hmstr"),
    ("ترون", "trx"),
    ("ریپل", "xrp"),
    ("سولانا", "sol"),
    ("دوج کوین", "doge"),
]

# ---------------- BALE API ----------------

def bale_call(method, data=None, timeout=30):
    if not BALE_TOKEN:
        raise RuntimeError("BALE_BOT_TOKEN تنظیم نشده است")

    url = f"{BALE_API}{BALE_TOKEN}/{method}"
    response = HTTP.post(url, json=data or {}, timeout=timeout)
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return result


def send_message(chat_id, message, keyboard=True):
    data = {
        "chat_id": chat_id,
        "text": message,
    }

    if keyboard:
        data["reply_markup"] = {
            "keyboard": [
                [{"text": "🚀 شروع"}, {"text": "📊 قیمت ارزها"}],
                [{"text": "📈 سیگنال دکسی"}, {"text": "📈 سیگنال بیت کوین"}],
                [{"text": "📈 سیگنال اتریوم"}, {"text": "📰 اخبار بازار"}],
                [{"text": "🤖 وضعیت هوش مصنوعی"}, {"text": "راهنما"}],
            ],
            "resize_keyboard": True,
            "is_persistent": True,
        }

    try:
        return bale_call("sendMessage", data)
    except Exception:
        logging.exception("Bale sendMessage failed")
        return None


# ---------------- NOBITEX DATA ----------------

def get_market_price(symbol):
    try:
        response = HTTP.get(
            f"{NOBITEX_API}/market/stats",
            params={
                "srcCurrency": symbol,
                "dstCurrency": "usdt"
            },
            timeout=15
        )
        response.raise_for_status()
        data = response.json()

        stats = data.get("stats", {})
        if not stats:
            return None

        item = stats.get(f"{symbol}usdt") or stats.get(f"{symbol}-usdt")

        if not item and len(stats) == 1:
            item = list(stats.values())[0]

        if not item:
            return None

        value = item.get("latest") or item.get("latestPrice")
        return float(value) if value else None

    except Exception:
        logging.exception("Nobitex price error: %s", symbol)
        return None


def get_usdt_irt():
    try:
        response = HTTP.get(
            f"{NOBITEX_API}/market/stats",
            params={
                "srcCurrency": "usdt",
                "dstCurrency": "rls"
            },
            timeout=15
        )
        response.raise_for_status()
        stats = response.json().get("stats", {})
        item = stats.get("usdtrl") or stats.get("usdt-rls")

        if not item and len(stats) == 1:
            item = list(stats.values())[0]

        if item and item.get("latest"):
            # ریال به تومان تبدیل می‌شود
            return float(item["latest"]) / 10

    except Exception:
        logging.exception("USDT/IRT price error")

    return None


def format_number(value):
    if value is None:
        return "ناموجود"
    if value >= 100:
        return f"{value:,.2f}"
    if value >= 1:
        return f"{value:,.4f}"
    return f"{value:.8f}"


def all_prices():
    rate = get_usdt_irt()
    lines = ["📊 قیمت ارزها در نوبیتکس", ""]

    if rate:
        lines.append(f"💵 هر تتر: {format_number(rate)} تومان")
    else:
        lines.append("💵 نرخ تبدیل تتر به تومان: ناموجود")

    lines.append("")

    for name, symbol in PRICE_ASSETS:
        price = get_market_price(symbol)

        if price is None:
            lines.append(f"▪️ {name}: داده در دسترس نیست")
            continue

        toman = price * rate if rate else None
        line = f"▪️ {name}: ${format_number(price)}"

        if toman is not None:
            line += f" | {format_number(toman)} تومان"

        lines.append(line)

    lines += [
        "",
        "منبع قیمت: بازار نوبیتکس",
        "⚠️ قیمت‌ها ممکن است با تأخیر یا اختلاف همراه باشند."
    ]

    return "\n".join(lines)


# ---------------- SIGNALS ----------------

def get_signal(symbol, name):
    price = get_market_price(symbol)

    if price is None:
        return (
            f"📈 تحلیل {name}\n\n"
            "❌ قیمت معتبر از نوبیتکس دریافت نشد.\n"
            "در حال حاضر سیگنال صادر نمی‌شود."
        )

    # تا زمانی که داده کندلی معتبر دریافت و بررسی نشده،
    # از ساختن سیگنال جعلی خودداری می‌کنیم.
    return (
        f"📈 بررسی {name}\n\n"
        f"قیمت فعلی: ${format_number(price)}\n\n"
        "⚠️ داده کندلی و اندیکاتورها هنوز تأیید نشده‌اند.\n"
        "بنابراین فعلاً سیگنال خرید یا فروش قطعی صادر نمی‌شود.\n\n"
        "جهت معامله: نامشخص\n"
        "حد ورود: نامشخص\n"
        "حد ضرر: نامشخص\n"
        "حد سود: نامشخص\n\n"
        "این ربات فقط تحلیل و هشدار می‌دهد؛ معامله باید دستی انجام شود."
    )


def signal_from_text(text):
    value = text.lower().replace("/", "").strip()

    for alias, item in ASSETS.items():
        if alias in value:
            return item

    return None


# ---------------- BOT COMMANDS ----------------

def welcome():
    return (
        "سلام! 👋 به ربات تحلیل بازار خوش آمدی.\n\n"
        "از دکمه‌های پایین استفاده کن:\n"
        "📊 قیمت ارزها\n"
        "📈 سیگنال ارزها\n"
        "📰 اخبار بازار\n"
        "🤖 وضعیت هوش مصنوعی\n\n"
        "⚠️ ربات فقط اطلاعات و تحلیل ارائه می‌کند و هیچ معامله‌ای انجام نمی‌دهد."
    )


def handle_message(chat_id, text):
    original = (text or "").strip()
    value = original.lower().strip()

    if not original:
        return

    logging.info("Bale message received: %s", original[:100])

    if value in ["/start", "شروع", "🚀 شروع", "منو", "menu"]:
        send_message(chat_id, welcome())
        return

    if value in ["/help", "راهنما", "کمک"]:
        send_message(
            chat_id,
            "راهنمای ربات:\n\n"
            "قیمت ارزها\n"
            "سیگنال دکسی\n"
            "سیگنال بیت کوین\n"
            "سیگنال اتریوم\n\n"
            "همچنین می‌توانی بنویسی:\n"
            "/signal dexe\n"
            "/signal btc\n"
            "/signal eth\n\n"
            "ربات معامله انجام نمی‌دهد."
        )
        return

    if value in ["قیمت ارزها", "قیمت", "قیمت ها", "قیمت‌ها", "/prices"]:
        send_message(chat_id, "⏳ در حال دریافت قیمت‌ها...")
        send_message(chat_id, all_prices())
        return

    if value in ["اخبار بازار", "اخبار", "/news"]:
        send_message(
            chat_id,
            "📰 اخبار زنده هنوز به منبع خبری متصل نشده است.\n"
            "برای جلوگیری از نمایش خبر ساختگی، فعلاً خبری ارائه نمی‌شود."
        )
        return

    if value in ["وضعیت هوش مصنوعی", "هوش مصنوعی", "/ai"]:
        configured = bool(os.getenv("OPENROUTER_API_KEY"))
        send_message(
            chat_id,
            "🤖 وضعیت هوش مصنوعی:\n"
            + (
                "کلید OpenRouter تنظیم شده است؛ اتصال و پاسخ مدل هنوز باید آزمایش شود."
                if configured else
                "کلید OpenRouter تنظیم نشده است؛ تحلیل هوش مصنوعی فعال نیست."
            )
        )
        return

    if value.startswith("/signal"):
        parts = value.split()
        if len(parts) < 2:
            send_message(chat_id, "نمونه دستور:\n/signal dexe")
            return

        found = signal_from_text(parts[1])
        if found:
            send_message(chat_id, get_signal(found[1], found[0]))
        else:
            send_message(chat_id, "این ارز در فهرست ربات نیست.")
        return

    if "سیگنال" in value:
        found = signal_from_text(value)
        if found:
            send_message(chat_id, get_signal(found[1], found[0]))
        else:
            send_message(chat_id, "نام ارز را مشخص کن؛ مثلاً سیگنال دکسی")
        return

    if value in ["دفتر سفارشات", "نهنگ ها", "نهنگ‌ها"]:
        send_message(
            chat_id,
            "اطلاعات معتبر دفتر سفارشات و رصد نهنگ‌ها هنوز متصل نشده است."
        )
        return

    send_message(
        chat_id,
        "دستور را متوجه نشدم.\n"
        "از دکمه‌های منو استفاده کن یا بنویس: راهنما"
    )


# ---------------- BALE POLLING ----------------

def polling_loop():
    global offset

    logging.info("BALE POLLING LOOP STARTED")

    try:
        me = bale_call("getMe", timeout=15)
        logging.info("Bale bot connected: %s", me.get("result", {}).get("username", "unknown"))
    except Exception:
        logging.exception("Bale getMe failed")

    while True:
        try:
            result = bale_call(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 20,
                    "allowed_updates": ["message"]
                },
                timeout=35
            )

            for update in result.get("result", []):
                offset = update["update_id"] + 1

                message = update.get("message", {})
                chat = message.get("chat", {})
                chat_id = chat.get("id")
                message_text = message.get("text", "")

                if chat_id and message_text:
                    try:
                        handle_message(chat_id, message_text)
                    except Exception:
                        logging.exception("Message handling failed")

        except Exception:
            logging.exception("Bale polling error")
            time.sleep(5)


def start_polling():
    global polling_started

    with polling_lock:
        if polling_started:
            logging.info("Bale polling already started")
            return

        if not BALE_TOKEN:
            logging.error("BALE_BOT_TOKEN IS MISSING")
            return

        polling_started = True

        thread = threading.Thread(
            target=polling_loop,
            name="bale-polling",
            daemon=True
        )
        thread.start()

        logging.info("BALE POLLING THREAD START REQUESTED")


# ---------------- WEB SERVER ----------------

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
        "ok": True,
        "bale_token_configured": bool(BALE_TOKEN),
        "polling_started": polling_started,
        "mode": "read_only"
    })


logging.info("APP MODULE LOADED")
start_polling()
