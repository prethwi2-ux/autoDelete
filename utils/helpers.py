import datetime
from config import OWNER_ID, START_TIME
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def is_owner(user_id: int) -> bool:
    return user_id == OWNER_ID


def human_time(seconds: int) -> str:
    """Convert seconds to a human-readable string."""
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}m {s}s" if s else f"{m}m"
    else:
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h}h {m}m" if m else f"{h}h"


def get_uptime() -> str:
    delta = datetime.datetime.utcnow() - START_TIME
    total = int(delta.total_seconds())
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m {s}s"


def parse_inline_buttons(text: str) -> InlineKeyboardMarkup | None:
    """
    Parse lines of 'Button Text | https://url' into an InlineKeyboardMarkup.
    Returns None if text is empty or invalid.
    """
    if not text or text.strip().lower() in ("no", "skip", "-"):
        return None
    keyboard = []
    for line in text.strip().splitlines():
        parts = line.split("|", 1)
        if len(parts) == 2:
            label = parts[0].strip()
            url = parts[1].strip()
            if label and url.startswith(("http://", "https://", "tg://")):
                keyboard.append([InlineKeyboardButton(label, url=url)])
    return InlineKeyboardMarkup(keyboard) if keyboard else None


def format_stats(data: dict) -> str:
    last = data["last_bc"]
    last_bc_str = (
        f"📨 *Last Broadcast*\n"
        f"  • Sent: `{last[0]}`\n"
        f"  • Type: `{last[1]}`  Target: `{last[2]}`\n"
        f"  • ✅ {last[3]} | ❌ {last[4]}"
        if last
        else "  No broadcasts yet."
    )
    return (
        "╔══════════════════════╗\n"
        "       📊 *BOT STATISTICS*\n"
        "╚══════════════════════╝\n\n"
        f"👥 *Users*\n"
        f"  • Total: `{data['total_users']}`\n"
        f"  • New Today: `{data['new_today']}`\n"
        f"  • New This Week: `{data['new_week']}`\n\n"
        f"🏘️ *Groups / Channels*: `{data['total_groups']}`\n\n"
        f"🗑️ *Messages Auto-deleted*: `{data['deleted']}`\n\n"
        f"⏱️ *Bot Uptime*: `{get_uptime()}`\n\n"
        f"{last_bc_str}"
    )
