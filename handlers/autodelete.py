import asyncio
from telegram import Update
from telegram.ext import ContextTypes
from database import get_autodelete, set_autodelete, increment_delete_count
from utils.decorators import group_admin_only
from utils.helpers import human_time
from utils.cache import get_cached_autodelete, set_cached_autodelete, invalidate_autodelete


@group_admin_only
async def autodelete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup", "channel"):
        await update.message.reply_text("⚠️ This command only works in groups and channels.")
        return

    if not context.args:
        await update.message.reply_text(
            "Usage:\n"
            "  /autodelete <seconds> — Set timer (e.g. `/autodelete 30`)\n"
            "  /autodelete off — Disable auto-delete\n"
            "  /autodelete status — Show current setting",
            parse_mode="Markdown",
        )
        return

    arg = context.args[0].lower()

    if arg == "status":
        cfg = await get_autodelete(chat.id)
        state = "✅ Enabled" if cfg["enabled"] else "❌ Disabled"
        delay = human_time(cfg["delay"])
        deleted = cfg["count"]
        await update.message.reply_text(
            f"🗑️ *Auto-Delete Status*\n\n"
            f"Status: {state}\n"
            f"Delay: `{delay}`\n"
            f"Messages deleted: `{deleted}`",
            parse_mode="Markdown",
        )
        return

    if arg == "off":
        await set_autodelete(chat.id, enabled=False)
        await update.message.reply_text("✅ Auto-delete has been *disabled*.", parse_mode="Markdown")
        return

    try:
        seconds = int(arg)
        if seconds < 5:
            await update.message.reply_text("⚠️ Minimum delay is 5 seconds.")
            return
        if seconds > 86400:
            await update.message.reply_text("⚠️ Maximum delay is 86400 seconds (24 hours).")
            return
        await set_autodelete(chat.id, enabled=True, delay=seconds)
        await invalidate_autodelete(chat.id)  # bust cache
        await update.message.reply_text(
            f"✅ Auto-delete enabled: messages will be deleted after *{human_time(seconds)}*.",
            parse_mode="Markdown",
        )
    except ValueError:
        await update.message.reply_text("❌ Invalid value. Use a number of seconds or `off`.")


async def _get_autodelete_cached(chat_id: int) -> dict:
    """Return autodelete config from cache (60s TTL), fallback DB."""
    cfg = await get_cached_autodelete(chat_id)
    if cfg is None:
        cfg = await get_autodelete(chat_id)
        await set_cached_autodelete(chat_id, cfg, ttl=60)
    return cfg


async def auto_delete_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Called on every new message in a group — schedules deletion if enabled."""
    msg = update.effective_message
    chat = update.effective_chat

    if not msg or not chat:
        return
    if chat.type not in ("group", "supergroup", "channel"):
        return

    cfg = await _get_autodelete_cached(chat.id)
    if not cfg["enabled"]:
        return

    # Check whitelist
    user = update.effective_user
    if user and user.id in cfg["wl_users"]:
        return

    # Check command whitelist
    if msg.text and msg.text.startswith("/"):
        cmd = msg.text.split()[0].split("@")[0][1:]
        if cmd in cfg["wl_cmds"]:
            return

    delay = cfg["delay"]
    message_id = msg.message_id
    chat_id = chat.id

    async def _delete_later():
        await asyncio.sleep(delay)
        try:
            await context.bot.delete_message(chat_id, message_id)
            await increment_delete_count(chat_id)
        except Exception:
            pass  # Message may already be deleted

    asyncio.create_task(_delete_later())
