from functools import wraps
from telegram import Update
from telegram.ext import ContextTypes
from utils.helpers import is_owner
from database import is_bot_admin as _is_bot_admin


def owner_only(func):
    """Decorator: only bot owner can use this command."""
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        if not user or not is_owner(user.id):
            await update.effective_message.reply_text(
                "⛔ This command is reserved for the bot owner only."
            )
            return
        return await func(update, context, *args, **kwargs)
    return wrapper


def group_admin_only(func):
    """Decorator: only group/channel admins (or owner, or bot-admin whitelist) can use this command.

    This correctly handles *hidden* (anonymous) admins: Telegram's API returns
    'member' for them, so we fall back to our own bot_admins whitelist before
    rejecting the request.
    """
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        chat = update.effective_chat
        if not user or not chat:
            return

        # Bot owner always passes
        if is_owner(user.id):
            return await func(update, context, *args, **kwargs)

        # Bot-admin whitelist (covers hidden/anonymous admins)
        if await _is_bot_admin(chat.id, user.id):
            return await func(update, context, *args, **kwargs)

        # Fall back to Telegram's own admin status check
        try:
            member = await context.bot.get_chat_member(chat.id, user.id)
            if member.status not in ("administrator", "creator"):
                await update.effective_message.reply_text(
                    "⛔ Only group administrators can use this command."
                )
                return
        except Exception:
            await update.effective_message.reply_text("⚠️ Could not verify your admin status.")
            return

        return await func(update, context, *args, **kwargs)
    return wrapper


def ban_check(func):
    """Decorator: reject banned users."""
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        from database import is_banned
        user = update.effective_user
        if user and await is_banned(user.id):
            await update.effective_message.reply_text("🚫 You are banned from using this bot.")
            return
        return await func(update, context, *args, **kwargs)
    return wrapper
