# Nobitex AI Trader — Telegram starter

This is only a safe Telegram control-panel starter. It does NOT connect to Nobitex,
fetch prices, create signals, or place trades. Real trading is deliberately disabled.

## Files
- `app.py`: Telegram webhook app
- `requirements.txt`: Python dependencies

## Render settings
- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`

Add these environment variables in Render:
- `TELEGRAM_BOT_TOKEN`: your BotFather token (keep private)
- `WEBHOOK_SECRET`: a long random string containing only letters, numbers, `_` or `-`
- `RENDER_EXTERNAL_URL`: Render normally supplies this automatically; if not, set it to your service URL, e.g. `https://your-service.onrender.com`

After deploy, open:
`https://YOUR-SERVICE.onrender.com/setup-webhook?key=YOUR_WEBHOOK_SECRET`

Then open your Telegram bot and send `/start`.

IMPORTANT:
- Never paste your BotFather token or Nobitex API keys into chats, GitHub, or source files.
- Do not add a Nobitex API key to this starter. It has no trading code.
- Render free services can sleep after 15 minutes without inbound traffic. This is for testing only, not 24/7 autonomous trading.
