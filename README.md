# Kairox Trigger — Daily Gaming News Bot (₹0/month, Laptop OFF Safe!)

Runs every morning at **9:00 AM IST** on **GitHub Actions (Public Repo = Unlimited Free)** and sends the **Top 5 Mainstream Gaming News + Free Game Alerts + Hinglish Reel Hooks** directly to your **Telegram**.

## 3-Step One-Time Setup (5 minutes)

1. **Create Telegram Bot (`₹0`)**
   - Telegram par `@BotFather` search karo → `/newbot` bhejo → naam do (e.g. `Kairox News Bot`).
   - Milega: `TELEGRAM_BOT_TOKEN`.
   - Apne naye bot ko `/start` bhejo, phir browser mein `https://api.telegram.org/bot<TOKEN>/getUpdates` khol kar apna `chat.id` copy karo (`TELEGRAM_CHAT_ID`).

2. **Push this folder to a Public GitHub Repo (`₹0`)**
   - GitHub par naya **Public** repo banao (e.g. `kairox-daily-news-bot`).
   - Is folder ki saari files (`.github/workflows/daily_news.yml` + `fetch_and_send.py`) upload/push kar do.

3. **Add Secrets (Encrypted — kisi ko nahi dikhenge!)**
   - Repo → **Settings → Secrets and variables → Actions → New repository secret**:
     - `TELEGRAM_BOT_TOKEN`
     - `TELEGRAM_CHAT_ID`
   - **Actions** tab mein jaake **Daily Kairox Gaming News (9 AM IST)** → **Run workflow** dabao test karne ke liye!

Uske baad laptop band ho ya chalu — har roz subah **9:00 AM IST** Telegram par report aa jayegi!
