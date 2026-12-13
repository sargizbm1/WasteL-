# Telegram Control Center

A dark, responsive starter dashboard for managing a personal Telegram account and Telegram bots.

## Included
- Password-protected dashboard
- Personal Telegram sign-in using Telegram API ID/hash (login code and optional 2FA)
- Bot API message sending using a server-side bot token
- One-time and recurring message scheduler
- Saved bot destinations/chat IDs
- Keyword automation rule builder (rules are stored; incoming-message execution is not enabled yet)
- Activity log
- Responsive desktop/mobile layout

## Requirements
- Python 3.10+
- A Telegram API ID and API hash from https://my.telegram.org for personal-account access
- A bot token from @BotFather for bot access

## Run locally
1. Unzip the project and open a terminal in this folder.
2. Create and activate a virtual environment:
   - macOS/Linux: `python3 -m venv .venv && source .venv/bin/activate`
   - Windows PowerShell: `py -m venv .venv; .venv\Scripts\Activate.ps1`
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and fill in your credentials.
5. Set a strong `ADMIN_PASSWORD` and `FLASK_SECRET_KEY`.
6. Start: `python app.py`
7. Open http://127.0.0.1:5000 and sign in with `ADMIN_PASSWORD`.

The scheduler runs in the Flask process. Keep the process running for scheduled messages to send.

## Online deployment
Deploy the same project to a private VPS or container host. Set environment variables in the host's secret manager; do not upload `.env` or session files to source control. Use HTTPS, set `COOKIE_SECURE=1`, use a strong unique `FLASK_SECRET_KEY` and `ADMIN_PASSWORD`, restrict inbound access, and run only one app worker/process (the scheduler is in-process). Back up the SQLite database and Telegram session file securely.

For a production deployment, add a reverse proxy with HTTPS and preferably VPN/IP allowlisting. The built-in password login is a starter gate, not a substitute for a hardened multi-user identity system. Do not expose this service publicly without additional hardening, CSRF protection, rate limiting, and secure secret/session storage.

## Connecting your personal account
1. Add `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` to `.env`.
2. Restart the app.
3. In Accounts & bots, enter your phone number in international format and request a code.
4. Enter the code sent by Telegram. If prompted, enter your 2-step verification password in the dashboard.
5. The Telethon session is stored in `telegram_user.session` on the server. Treat it like a password; anyone who obtains it may access your Telegram account. Keep it private and back it up securely.

## Connecting a bot
1. Create a bot with @BotFather.
2. Set `TELEGRAM_BOT_TOKEN` in `.env` and restart.
3. Add a destination chat ID in Destinations or enter it directly when sending/scheduling.
4. A bot can message a user only after the user has started the bot, or where Telegram otherwise permits the bot to message that chat.

## Scheduler notes
- Schedule times are interpreted in the browser's local timezone and converted to UTC.
- Recurrence options are hourly, daily, weekly, and every 30 days.
- Failed deliveries are marked as errors and are not automatically retried.
- Respect Telegram rate limits, recipient consent, and platform rules. Avoid unsolicited bulk messaging.

## Current limitations
- This is a working starter project, not a hosted/connected account. You must add your own Telegram API credentials and bot token.
- The automation page currently stores keyword/reply rules only. It does not yet listen to incoming updates or execute auto-replies.
- The app sends messages and schedules them, but does not yet support reading message history, deleting messages, managing group members, or creating bots programmatically.
- Personal-account access uses Telethon, a third-party Python library. Review Telegram's terms and API documentation before use.

## Security
Never send your Telegram login code, 2FA password, bot token, API hash, or session file to anyone. Keep `.env`, `*.session`, and `control_center.db` private.
