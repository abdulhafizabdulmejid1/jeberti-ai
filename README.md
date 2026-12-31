# Aljeberti Grade 8 — AI Farewell Project Secretary (`@aljeberti8bot`)

Production-ready Python Telegram bot for the **Aljeberti Grade 8 Farewell Project & Hawassa Trip** (`https://t.me/aljeberti8`), deployable on **SillyDev**.

## Features
- **Grounded AI Engine (Gemini API)**: Provider abstraction with configurable model + automatic fallbacks (`gemini-2.5-flash` → `gemini-2.0-flash` → `gemini-1.5-flash`). Understands Amharic, English, Latin-transliterated Amharic, and mixed text.
- **Knowledge Priority & Conflict Tracking**: SQLite + FTS5 full-text search with statuses (`CONFIRMED`, `DISPUTED`, `UNCONFIRMED`, `PROPOSED`, `HISTORICAL`, `SUPERSEDED`) and full version history (`fact_history`).
- **Personality & Humor Boundaries**: Recognizes greetings, jokes, serious questions, financial complaints, and escalation triggers. Never jokes on serious/financial/safety/personal topics.
- **Live Google Sheets Integration**: Built around the real 4 tabs (`ዋና ማጠቃለያ`, `የተማሪዎች መዝገብ`, `የክፍያ መዝገብ`, `ሪፖርቶች`). Supports **Service Account API** and **public viewer CSV fallback** automatically. Detects tab discrepancies and formula errors.
- **Duplicate-Safe Automatic Payment Announcements**: Verifies student exists, valid amount/week, and `ተረጋግጧል` status before announcing. Persists `payment_id` + record hash in SQLite so restarts or unrelated edits never duplicate announcements. Edits after announcement are flagged for admin review. Private TXN refs (Column H) are **never** stored or published.
- **Security & Privacy**: Zero hardcoded secrets, `.env` ignored by git, secret-redacting log filter, numeric Telegram user ID RBAC for admin commands, authenticated webhook secret (`X-Webhook-Secret`), and anti-bot-loop cooldowns.

---

## Deploying on SillyDev

1. **Upload** the contents of `aljeberti amir bot` (or upload and extract `aljeberti amir bot.zip`) into your SillyDev Python container.
2. **Startup Command**: `python main.py` (also configured in `Procfile`).
3. **Install Dependencies**: SillyDev automatically runs:
   ```bash
   pip install -r requirements.txt
   ```
4. **Configure Environment Variables** in SillyDev (copy from `.env.example`):
   - `TELEGRAM_BOT_TOKEN` — your `@aljeberti8bot` token from BotFather
   - `GEMINI_API_KEY` — your Gemini API key
   - `TELEGRAM_GROUP_CHAT_ID` — `@aljeberti8` (or numeric group ID `-100...`)
   - `ADMIN_USER_IDS` — comma-separated verified numeric Telegram user IDs
   - `OWNER_USER_ID` — project owner's numeric Telegram user ID
   - `GOOGLE_SHEET_ID` — `1ZkHyATVOShWuoLXkwKyAmrib1-Q6AoIn1e2890IUwC0`
   - `WEBHOOK_SECRET` — strong random secret for Apps Script webhook
   - `WEB_PORT` — SillyDev assigned port (auto-detects `PORT` / `SERVER_PORT`)
5. **Security Reminder**: If any token was ever pasted into chat/logs, rotate it via `@BotFather` (`/revoke`) and Google AI Studio before going live.

---

## Google Sheets Real-Time Webhook (Apps Script)
1. Open the spreadsheet → **Extensions → Apps Script**.
2. Paste [`scripts/google_apps_script.js`](scripts/google_apps_script.js).
3. In **Project Settings → Script Properties**, set `WEBHOOK_URL` (`https://<your-host>/webhook/payment`) and `WEBHOOK_SECRET` (matching `.env`).
4. Add an **installable `On edit` trigger** for `onPaymentSheetEdit`.
5. Even without Apps Script, the bot automatically polls/reconciles Google Sheets every `SHEETS_SYNC_INTERVAL_SECONDS` (default 120s).

---

## Useful CLI Scripts
```bash
# Import a full Telegram Desktop JSON or HTML export
python scripts/import_export.py data/imports/result.json

# Seed/update initial structured knowledge facts
python scripts/seed_knowledge.py

# Backup or restore SQLite database
python scripts/backup_db.py
python scripts/backup_db.py restore data/backups/aljeberti_YYYYMMDD_HHMMSS.db

# Run automated verification suite
python tests/test_suite.py
```

## Commands
- **Public**: `/start`, `/help`, `/about`, `/rules`, `/trip`, `/payment`, `/organizers`, `/report`, `/ask <question>`
- **Admin-only**: `/status`, `/refresh`, `/pending`, `/broadcast <text>`, `/broadcast_confirm`, `/reindex`, `/pause_announce`, `/resume_announce`, `/retry_failed`, `/approve <FACT-ID>`, `/toggle_bot on|off`
