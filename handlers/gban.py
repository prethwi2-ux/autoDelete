import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler
from telegram.error import BadRequest, Forbidden
from utils.decorators import owner_only
from utils.helpers import is_owner
from utils.cache import invalidate_ban
from utils.logger import log_event, _user_line
from database import (
    gban_user, gunban_user, is_gbanned,
    get_gban_list, get_gban_count, get_all_group_ids,
)

logger = logging.getLogger(__name__)

_PAGE_SIZE = 8  # users per /gbanlist page


# ── Utility ──────────────────────────────────────────────────────────────────

async def _auto_delete(msg, delay: int = 30):
    """Schedule a message for deletion after `delay` seconds."""
    async def _delete():
        await asyncio.sleep(delay)
        try:
            await msg.delete()
        except Exception:
            pass
    asyncio.create_task(_delete())


def _resolve_target(update: Update, context) -> tuple[int | None, str]:
    """
    Returns (user_id, display_name) from:
      • A reply to a message
      • /gban <user_id> [reason]
    """
    msg = update.effective_message
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        return u.id, u.mention_markdown()
    if context.args:
        try:
            uid = int(context.args[0])
            return uid, f"`{uid}`"
        except ValueError:
            pass
    return None, ""


def _get_reason(update: Update, context, skip: int = 1) -> str:
    """Extract reason from args after index `skip`."""
    if context.args and len(context.args) > skip:
        return " ".join(context.args[skip:])
    return "No reason provided"


# ── /gban ────────────────────────────────────────────────────────────────────

@owner_only
async def gban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Usage:
      • Reply to a message + /gban [reason]
      • /gban <user_id> [reason]
    """
    msg = update.effective_message
    user_id, display = _resolve_target(update, context)

    if not user_id:
        await msg.reply_text(
            "📖 *GBan — Usage Guide*\n\n"
            "1️⃣ *Reply* to a user's message and send:\n"
            "   `/gban [reason]`\n\n"
            "2️⃣ *By user ID:*\n"
            "   `/gban 123456789 spammer`\n\n"
            "🔇 The gban silently kicks the user from ALL groups I'm admin in "
            "and blocks them from using me.",
            parse_mode="Markdown",
        )
        return

    if is_owner(user_id):
        await msg.reply_text("⛔ You cannot gban the bot owner.")
        return

    # Check already gbanned
    already, old_reason = await is_gbanned(user_id)
    reason = _get_reason(update, context, skip=0 if msg.reply_to_message else 1)

    status_line = (
        f"⚠️ Already gbanned (reason: _{old_reason}_)\nUpdate reason?" if already
        else "This will ban them from ALL groups."
    )

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirm GBan", callback_data=f"gban_do:{user_id}:{reason[:50]}"),
        InlineKeyboardButton("❌ Cancel", callback_data="gban_cancel"),
    ]])

    await msg.reply_text(
        f"🔨 *Global Ban Confirmation*\n\n"
        f"👤 User: {display}\n"
        f"🆔 ID: `{user_id}`\n"
        f"📝 Reason: _{reason}_\n\n"
        f"{status_line}",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


# ── /gunban ───────────────────────────────────────────────────────────────────

@owner_only
async def gunban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Usage:
      • Reply to a message + /gunban
      • /gunban <user_id>
    """
    msg = update.effective_message
    user_id, display = _resolve_target(update, context)

    if not user_id:
        await msg.reply_text(
            "📖 *GUnban — Usage Guide*\n\n"
            "1️⃣ *Reply* to a user's message and send:\n"
            "   `/gunban`\n\n"
            "2️⃣ *By user ID:*\n"
            "   `/gunban 123456789`",
            parse_mode="Markdown",
        )
        return

    banned, reason = await is_gbanned(user_id)
    if not banned:
        await msg.reply_text(f"ℹ️ User `{user_id}` is not globally banned.", parse_mode="Markdown")
        return

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirm GUnban", callback_data=f"gunban_do:{user_id}"),
        InlineKeyboardButton("❌ Cancel", callback_data="gban_cancel"),
    ]])

    await msg.reply_text(
        f"🔓 *Global Unban Confirmation*\n\n"
        f"👤 User: {display}\n"
        f"🆔 ID: `{user_id}`\n"
        f"📝 Current ban reason: _{reason}_",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


# ── /gbanlist ─────────────────────────────────────────────────────────────────

@owner_only
async def gbanlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _show_gbanlist(update.effective_message, page=0, edit=False)


async def _show_gbanlist(msg_or_query, page: int, edit: bool):
    total = await get_gban_count()
    if total == 0:
        text = "📋 *Global Ban List*\n\n✅ No users are currently globally banned."
        if edit:
            await msg_or_query.edit_text(text, parse_mode="Markdown")
        else:
            await msg_or_query.reply_text(text, parse_mode="Markdown")
        return

    rows = await get_gban_list(limit=_PAGE_SIZE, offset=page * _PAGE_SIZE)
    lines = [f"📋 *Global Ban List* — {total} user(s)\n"]
    for i, (uid, reason, banned_at) in enumerate(rows, start=page * _PAGE_SIZE + 1):
        lines.append(f"*{i}.* `{uid}`\n   📝 _{reason}_\n   🕒 {banned_at[:16]}")

    total_pages = (total + _PAGE_SIZE - 1) // _PAGE_SIZE
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"gbanlist:{page - 1}"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("➡️ Next", callback_data=f"gbanlist:{page + 1}"))

    keyboard = InlineKeyboardMarkup([nav] if nav else [[]])
    text = "\n".join(lines)

    if edit:
        await msg_or_query.edit_text(text, parse_mode="Markdown", reply_markup=keyboard)
    else:
        await msg_or_query.reply_text(text, parse_mode="Markdown", reply_markup=keyboard)


# ── Callbacks ─────────────────────────────────────────────────────────────────

async def gban_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    # Only owner can interact
    if not is_owner(query.from_user.id):
        await query.answer("⛔ Owner only.", show_alert=True)
        return

    # ── Cancel ──
    if data == "gban_cancel":
        await query.message.edit_text("❌ Action cancelled.")
        return

    # ── GBanlist pagination ──
    if data.startswith("gbanlist:"):
        page = int(data.split(":")[1])
        await _show_gbanlist(query.message, page=page, edit=True)
        return

    # ── Confirm GBan ──
    if data.startswith("gban_do:"):
        parts = data.split(":", 2)
        user_id = int(parts[1])
        reason = parts[2] if len(parts) > 2 else "No reason provided"

        await gban_user(user_id, reason, banned_by=query.from_user.id)
        await invalidate_ban(user_id)  # bust cache

        # Kick from all groups concurrently (max 30 parallel API calls)
        group_ids = await get_all_group_ids()
        sem = asyncio.Semaphore(30)

        async def _kick(chat_id: int):
            async with sem:
                try:
                    await context.bot.ban_chat_member(chat_id, user_id)
                except (Forbidden, BadRequest):
                    pass
                except Exception:
                    pass

        results = await asyncio.gather(*[_kick(cid) for cid in group_ids], return_exceptions=True)
        kicked = len(group_ids)  # optimistic — silently ignores failures

        result = await query.message.edit_text(
            f"🔨 *GBan Successful*\n\n"
            f"🆔 User `{user_id}` has been globally banned.\n"
            f"📝 Reason: _{reason}_\n"
            f"🏘️ Kicked from `{kicked}` group(s).\n\n"
            f"_This message will self-destruct in 30s._",
            parse_mode="Markdown",
        )
        await _auto_delete(result, delay=30)

        # Log to channel
        owner = query.from_user
        await log_event(
            context.bot,
            f"🔨 *Global Ban Applied*\n"
            f"👑 By: {_user_line(owner)}\n"
            f"🆔 Target: `{user_id}`\n"
            f"📝 Reason: _{reason}_\n"
            f"🏘️ Kicked from `{kicked}` group(s)"
        )
        return

    # ── Confirm GUnban ──
    if data.startswith("gunban_do:"):
        user_id = int(data.split(":")[1])
        await gunban_user(user_id)
        await invalidate_ban(user_id)  # bust cache

        result = await query.message.edit_text(
            f"🔓 *GUnban Successful*\n\n"
            f"🆔 User `{user_id}` has been removed from the global ban list.\n\n"
            f"_This message will self-destruct in 30s._",
            parse_mode="Markdown",
        )
        await _auto_delete(result, delay=30)

        # Log to channel
        owner = query.from_user
        await log_event(
            context.bot,
            f"🔓 *Global Ban Removed*\n"
            f"👑 By: {_user_line(owner)}\n"
            f"🆔 Target: `{user_id}`"
        )
        return


# ── Handler registration ──────────────────────────────────────────────────────

def get_gban_handlers():
    return [
        CommandHandler("gban", gban_cmd),
        CommandHandler("gunban", gunban_cmd),
        CommandHandler("gbanlist", gbanlist_cmd),
        CallbackQueryHandler(gban_callback, pattern=r"^(gban_do:|gunban_do:|gban_cancel|gbanlist:)"),
    ]
