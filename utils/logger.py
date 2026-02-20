"""
utils/logger.py — Centralized activity logger for the log channel.

Usage:
    from utils.logger import log_event
    await log_event(context.bot, "🔔 Something happened")
"""

import logging
from config import LOG_CHANNEL

_logger = logging.getLogger(__name__)


async def log_event(bot, text: str) -> None:
    """Send an activity log message to LOG_CHANNEL. Silently ignores errors."""
    if not LOG_CHANNEL:
        return
    try:
        await bot.send_message(
            chat_id=LOG_CHANNEL,
            text=text,
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )
    except Exception as e:
        _logger.warning("Failed to send log to channel: %s", e)


def _user_line(user) -> str:
    """Format a Telegram User object into a readable string."""
    name = user.full_name or "Unknown"
    uname = f"@{user.username}" if user.username else "no username"
    return f"[{name}](tg://user?id={user.id}) (`{user.id}` · {uname})"
