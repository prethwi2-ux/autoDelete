# 🤖 Telegram Auto-Delete & Broadcast Bot

A powerful, feature-rich Telegram bot built with **Python** and `python-telegram-bot v20`.

---

## ✨ Features

| Feature | Description |
|---|---|
| 🗑️ **Auto-Delete** | Automatically delete messages in groups/channels after a configurable timer |
| 📢 **All-Type Broadcast** | Text, Photo, Video, Audio, Voice, Document, Sticker, Poll, Forward |
| 🔗 **Inline URL Buttons** | Add up to 5 clickable buttons to every broadcast |
| 🛡️ **Owner Admin Panel** | Full stats, ban/unban, broadcast history |
| ⚙️ **Group Settings Panel** | Interactive inline keyboard for group admins |
| 📊 **Bot Statistics** | Users, groups, uptime, messages deleted, last broadcast |

---

## 🚀 Setup

### 1. Get a Bot Token
Create a bot via [@BotFather](https://t.me/BotFather) and copy the token.

### 2. Get Your Telegram User ID
Forward any message to [@userinfobot](https://t.me/userinfobot) and note your User ID.

### 3. Configure Environment
```bash
cp .env.example .env
```
Edit `.env`:
```env
BOT_TOKEN=your_bot_token_here
OWNER_ID=123456789
LOG_CHANNEL=-100123456789   # optional
```

### 4. Install Dependencies
```bash
pip install -r requirements.txt
```

### 5. Run the Bot
```bash
python main.py
```

---

## 📖 Command Reference

### General (Anyone)
| Command | Description |
|---|---|
| `/start` | Start the bot & show welcome |
| `/help` | Show all commands |

### Group / Channel Admins
| Command | Description |
|---|---|
| `/autodelete <seconds\|off>` | Enable/disable auto-delete with delay |
| `/autodelete status` | Show current auto-delete config |
| `/settings` | Open interactive settings panel |

### Bot Owner Only
| Command | Description |
|---|---|
| `/admin` | Open owner admin panel |
| `/stats` | Show full bot statistics |
| `/broadcast` | Launch broadcast wizard |
| `/ban <user_id>` | Ban a user |
| `/unban <user_id>` | Unban a user |
| `/logs` | Show last 10 broadcasts |
| `/addgroup <chat_id>` | Force-add a group to database |

---

## 📢 Broadcast Guide

1. Send `/broadcast` (owner only)
2. Choose **target**: Users / Groups / All
3. Choose **type**: Text | Photo | Video | Audio | Voice | Document | Sticker | Poll | Forward
4. Send the content
5. Add **inline URL buttons** (format: `Label | https://url`) — or skip
6. Confirm → Bot sends with a live progress bar

---

## 🗑️ Auto-Delete Guide

1. Add the bot as **admin** with *Delete Messages* permission
2. In the group, send: `/autodelete 60` (delete after 60 seconds)
3. Optionally use `/settings` for a visual panel with presets

---

## 🏗️ Project Structure

```
bot/
├── main.py                # Entry point
├── config.py              # Configuration from .env
├── database.py            # SQLite async DB layer
├── requirements.txt
├── .env.example
├── handlers/
│   ├── start.py           # /start, /help
│   ├── admin.py           # Owner admin panel
│   ├── broadcast.py       # All broadcast types
│   ├── autodelete.py      # Auto-delete logic
│   └── settings.py        # Group settings panel
└── utils/
    ├── helpers.py          # Shared utilities
    └── decorators.py       # owner_only, group_admin_only, ban_check
```

---

## ⚙️ Requirements
- Python 3.11+
- `python-telegram-bot[job-queue]==20.7`
- `aiosqlite==0.19.0`
- `python-dotenv==1.0.0`
