import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from utils.decorators import owner_only
from database import (
    get_stats, ban_user, get_broadcast_logs, add_group,
    get_gban_count, get_all_group_ids, set_setting, get_setting,
    get_all_groups_info,
    add_bot_admin, remove_bot_admin, list_bot_admins,
)
from utils.helpers import format_stats, get_uptime
from utils.cache import invalidate_ban
from utils.logger import log_event, _user_line
from telegram.error import BadRequest, Forbidden


def _admin_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 Stats", callback_data="adm_stats"),
            InlineKeyboardButton("📜 Logs", callback_data="adm_logs"),
        ],
        [
            InlineKeyboardButton("📢 Broadcast", callback_data="adm_broadcast"),
            InlineKeyboardButton("🔄 Refresh", callback_data="adm_refresh"),
        ],
        [
            InlineKeyboardButton("🔨 GBan Panel", callback_data="adm_gban"),
            InlineKeyboardButton("📋 GBan List", callback_data="adm_gbanlist"),
        ],
    ])


@owner_only
async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = await get_stats()
    gbanned = await get_gban_count()
    text = (
        "╔══════════════════════╗\n"
        "       🛡️ *ADMIN PANEL*\n"
        "╚══════════════════════╝\n\n"
        f"👥 Users: `{data['total_users']}`  🏘️ Groups: `{data['total_groups']}`\n"
        f"🗑️ Deleted: `{data['deleted']}`  ⏱️ Uptime: `{get_uptime()}`\n"
        f"🔨 GBanned: `{gbanned}`\n\n"
        "Use the buttons below or:\n"
        "/stats — Full stats\n"
        "/broadcast — Start broadcast\n"
        "/logs — Broadcast history\n"
        "/gban <id> • /gunban <id> • /gbanlist\n"
        "/ban <id> • /unban <id>\n"
        "/setchannel <url> — Set channel button link"
    )
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=_admin_keyboard())


@owner_only
async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = await get_stats()
    await update.effective_message.reply_text(format_stats(data), parse_mode="Markdown")


@owner_only
async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ban user from bot AND kick from all groups/channels.
    Usage: /ban <user_id> [reason]  OR  reply to a message + /ban [reason]
    """
    msg = update.effective_message

    # Resolve target
    user_id = None
    reason = "No reason provided"
    display = ""

    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        user_id = u.id
        display = u.mention_markdown()
        reason = " ".join(context.args) if context.args else reason
    elif context.args:
        try:
            user_id = int(context.args[0])
            display = f"`{user_id}`"
            reason = " ".join(context.args[1:]) if len(context.args) > 1 else reason
        except ValueError:
            await msg.reply_text("❌ Invalid user ID. Usage: `/ban <user_id> [reason]`", parse_mode="Markdown")
            return

    if not user_id:
        await msg.reply_text(
            "📖 *Ban — Usage*\n\n"
            "• Reply to a message: `/ban [reason]`\n"
            "• By ID: `/ban 123456789 reason`\n\n"
            "Bans the user from the bot *and* kicks them from all groups/channels I admin.",
            parse_mode="Markdown",
        )
        return

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirm Ban", callback_data=f"ban_do:{user_id}:{reason[:50]}"),
        InlineKeyboardButton("❌ Cancel", callback_data="ban_cancel"),
    ]])
    await msg.reply_text(
        f"🚫 *Ban Confirmation*\n\n"
        f"👤 User: {display}\n"
        f"🆔 ID: `{user_id}`\n"
        f"📝 Reason: _{reason}_\n\n"
        "This will ban them from the bot *and* kick from all groups.",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


@owner_only
async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Unban a user. Usage: /unban <user_id>"""
    msg = update.effective_message
    user_id = None

    if msg.reply_to_message and msg.reply_to_message.from_user:
        user_id = msg.reply_to_message.from_user.id
    elif context.args:
        try:
            user_id = int(context.args[0])
        except ValueError:
            await msg.reply_text("❌ Invalid user ID.", parse_mode="Markdown")
            return

    if not user_id:
        await msg.reply_text("Usage: `/unban <user_id>`  or reply to a message.", parse_mode="Markdown")
        return

    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Confirm Unban", callback_data=f"unban_do:{user_id}"),
        InlineKeyboardButton("❌ Cancel", callback_data="ban_cancel"),
    ]])
    await msg.reply_text(
        f"🔓 *Unban Confirmation*\n\n"
        f"🆔 ID: `{user_id}`\n\n"
        "This will restore their access to the bot.",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


@owner_only
async def logs_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logs = await get_broadcast_logs(10)
    if not logs:
        await update.message.reply_text("📭 No broadcasts yet.")
        return
    lines = ["📜 *Last 10 Broadcasts:*\n"]
    for i, row in enumerate(logs, 1):
        sent_at, bc_type, target, success, failed, blocked = row
        lines.append(
            f"*{i}.* `{sent_at}`\n"
            f"   Type: `{bc_type}` | Target: `{target}`\n"
            f"   ✅ {success} | ❌ {failed} | 🚫 {blocked}\n"
        )
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def _build_mychats_text() -> str:
    """Build a formatted list of all connected groups & channels."""
    chats = await get_all_groups_info()
    if not chats:
        return (
            "📋 *Connected Groups & Channels*\n\n"
            "No groups or channels connected yet.\n"
            "_Add the bot as admin to a group or channel first._"
        )
    type_icon = {
        "group": "👥",
        "supergroup": "👥",
        "channel": "📣",
    }
    groups = [(cid, t, ct) for cid, t, ct in chats if ct in ("group", "supergroup")]
    channels = [(cid, t, ct) for cid, t, ct in chats if ct == "channel"]

    lines = [f"📋 *Connected Chats* — {len(chats)} total\n"]

    if channels:
        lines.append(f"📣 *Channels ({len(channels)}):*")
        for cid, title, ct in channels:
            lines.append(f"  • {title} — `{cid}`")
        lines.append("")

    if groups:
        lines.append(f"👥 *Groups ({len(groups)}):*")
        for cid, title, ct in groups:
            lines.append(f"  • {title} — `{cid}`")

    return "\n".join(lines)


@owner_only
async def mychats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """List all connected groups and channels."""
    text = await _build_mychats_text()
    await update.effective_message.reply_text(text, parse_mode="Markdown")


@owner_only
async def addgroup_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /addgroup <chat_id>")
        return
    try:
        chat_id = int(context.args[0])
        chat = await context.bot.get_chat(chat_id)
        await add_group(chat_id, chat.title or "Unknown", chat.type)
        await update.message.reply_text(f"✅ Added `{chat.title}` (`{chat_id}`) to DB.", parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")


@owner_only
async def setchannel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Set the Channel button URL shown to users on /start.
    Usage: /setchannel https://t.me/yourchannel
    """
    msg = update.effective_message
    if not context.args:
        current = await get_setting("channel_url", "Not set")
        await msg.reply_text(
            f"📢 *Channel Button URL*\n\n"
            f"Current: `{current}`\n\n"
            "Usage: `/setchannel https://t.me/yourchannel`",
            parse_mode="Markdown",
        )
        return
    url = context.args[0].strip()
    if not url.startswith(("http://", "https://", "tg://")):
        await msg.reply_text("❌ Invalid URL. Must start with `https://` or `tg://`.", parse_mode="Markdown")
        return
    await set_setting("channel_url", url)
    await msg.reply_text(f"✅ Channel button URL updated to:\n`{url}`", parse_mode="Markdown")
    # Log the change
    owner = update.effective_user
    await log_event(
        context.bot,
        f"⚙️ *Channel URL Updated*\n"
        f"👑 Owner: {_user_line(owner)}\n"
        f"🔗 New URL: `{url}`"
    )


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "adm_stats":
        data = await get_stats()
        await query.message.reply_text(format_stats(data), parse_mode="Markdown")

    elif query.data == "adm_logs":
        logs = await get_broadcast_logs(10)
        if not logs:
            await query.message.reply_text("📭 No broadcasts yet.")
            return
        lines = ["📜 *Last 10 Broadcasts:*\n"]
        for i, row in enumerate(logs, 1):
            sent_at, bc_type, target, success, failed, blocked = row
            lines.append(
                f"*{i}.* `{sent_at}`\n"
                f"   Type: `{bc_type}` | Target: `{target}`\n"
                f"   ✅ {success} | ❌ {failed} | 🚫 {blocked}\n"
            )
        await query.message.reply_text("\n".join(lines), parse_mode="Markdown")

    elif query.data == "adm_broadcast":
        await query.message.reply_text(
            "📢 Use /broadcast to start the broadcast wizard."
        )

    elif query.data == "adm_refresh":
        data = await get_stats()
        gbanned = await get_gban_count()
        text = (
            "╔══════════════════════╗\n"
            "       🛡️ *ADMIN PANEL*\n"
            "╚══════════════════════╝\n\n"
            f"👥 Users: `{data['total_users']}`  🏘️ Groups: `{data['total_groups']}`\n"
            f"🗑️ Deleted: `{data['deleted']}`  ⏱️ Uptime: `{get_uptime()}`\n"
            f"🔨 GBanned: `{gbanned}`\n\n"
            "Use the buttons below or:\n"
            "/stats — Full stats\n"
            "/broadcast — Start broadcast\n"
            "/logs — Broadcast history\n"
            "/gban <id> • /gunban <id> • /gbanlist\n"
            "/ban <id> • /unban <id>\n"
            "/setchannel <url> — Set channel button link"
        )
        try:
            await query.message.edit_text(text, parse_mode="Markdown", reply_markup=_admin_keyboard())
        except Exception:
            pass

    elif query.data == "adm_gban":
        await query.message.reply_text(
            "🔨 *Global Ban — Quick Guide*\n\n"
            "*GBan a user (owner only):*\n"
            "• Reply to their message: `/gban [reason]`\n"
            "• By ID: `/gban 123456789 spammer`\n\n"
            "*GUnban a user:*\n"
            "• Reply: `/gunban`\n"
            "• By ID: `/gunban 123456789`\n\n"
            "*View gban list:*\n"
            "• `/gbanlist` — paginated inline list\n\n"
            "_All gban notifications auto-delete after 30s._",
            parse_mode="Markdown",
        )

    elif query.data == "adm_gbanlist":
        from handlers.gban import _show_gbanlist
        await _show_gbanlist(query.message, page=0, edit=False)


async def _auto_delete(msg, delay: int = 30):
    async def _del():
        await asyncio.sleep(delay)
        try:
            await msg.delete()
        except Exception:
            pass
    asyncio.create_task(_del())


async def ban_action_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles ban_do / unban_do / ban_cancel inline button callbacks."""
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "ban_cancel":
        await query.message.edit_text("❌ Action cancelled.")
        return

    if data.startswith("ban_do:"):
        parts = data.split(":", 2)
        user_id = int(parts[1])
        reason = parts[2] if len(parts) > 2 else "No reason provided"

        # Ban in DB
        await ban_user(user_id, ban=True)
        await invalidate_ban(user_id)  # bust cache

        # Kick from all groups/channels concurrently (max 30 parallel)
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

        await asyncio.gather(*[_kick(cid) for cid in group_ids], return_exceptions=True)
        kicked = len(group_ids)

        result = await query.message.edit_text(
            f"🚫 *Ban Successful*\n\n"
            f"🆔 User `{user_id}` has been banned.\n"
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
            f"🚫 *User Banned*\n"
            f"👑 By: {_user_line(owner)}\n"
            f"🆔 Target: `{user_id}`\n"
            f"📝 Reason: _{reason}_\n"
            f"🏘️ Kicked from `{kicked}` group(s)"
        )

    elif data.startswith("unban_do:"):
        user_id = int(data.split(":")[1])
        await ban_user(user_id, ban=False)
        await invalidate_ban(user_id)  # bust cache

        result = await query.message.edit_text(
            f"🔓 *Unban Successful*\n\n"
            f"🆔 User `{user_id}` has been unbanned.\n\n"
            f"_This message will self-destruct in 30s._",
            parse_mode="Markdown",
        )
        await _auto_delete(result, delay=30)

        # Log to channel
        owner = query.from_user
        await log_event(
            context.bot,
            f"🔓 *User Unbanned*\n"
            f"👑 By: {_user_line(owner)}\n"
            f"🆔 Target: `{user_id}`"
        )


# ── Hidden / Whitelisted admin management ───────────────────────────────────────

@owner_only
async def addadmin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """➕ Whitelist a user as a bot admin (handles hidden/anonymous admins).
    Usage:
      /addadmin <chat_id> <user_id>   — for a specific group/channel
      /addadmin 0 <user_id>           — global (any chat)
    """
    msg = update.effective_message
    if len(context.args) != 2:
        await msg.reply_text(
            "➕ *Add Bot Admin — Usage*\n\n"
            "`/addadmin <chat_id> <user_id>`\n"
            "`/addadmin 0 <user_id>` — global (works in any chat)\n\n"
            "This whitelists the user so they can use admin-only bot commands "
            "even if Telegram hides their admin status.",
            parse_mode="Markdown",
        )
        return
    try:
        chat_id = int(context.args[0])
        user_id = int(context.args[1])
    except ValueError:
        await msg.reply_text("❌ Both `chat_id` and `user_id` must be integers.", parse_mode="Markdown")
        return

    await add_bot_admin(chat_id, user_id)
    scope = "`global`" if chat_id == 0 else f"`{chat_id}`"
    await msg.reply_text(
        f"✅ *Bot Admin Added*\n\n"
        f"👤 User ID: `{user_id}`\n"
        f"💬 Scope: {scope}\n\n"
        f"_They can now use admin commands in the specified chat(s)._",
        parse_mode="Markdown",
    )
    await log_event(
        context.bot,
        f"➕ *Bot Admin Added*\n"
        f"👑 By: {_user_line(update.effective_user)}\n"
        f"👤 User: `{user_id}`  Scope: {scope}"
    )


@owner_only
async def removeadmin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """➖ Remove a whitelisted bot admin.
    Usage:
      /removeadmin <chat_id> <user_id>
      /removeadmin 0 <user_id>   — remove global
    """
    msg = update.effective_message
    if len(context.args) != 2:
        await msg.reply_text(
            "➖ *Remove Bot Admin — Usage*\n\n"
            "`/removeadmin <chat_id> <user_id>`\n"
            "`/removeadmin 0 <user_id>` — remove global entry",
            parse_mode="Markdown",
        )
        return
    try:
        chat_id = int(context.args[0])
        user_id = int(context.args[1])
    except ValueError:
        await msg.reply_text("❌ Both arguments must be integers.", parse_mode="Markdown")
        return

    removed = await remove_bot_admin(chat_id, user_id)
    scope = "`global`" if chat_id == 0 else f"`{chat_id}`"
    if removed:
        await msg.reply_text(
            f"✅ *Bot Admin Removed*\n\n"
            f"👤 User `{user_id}` removed from scope {scope}.",
            parse_mode="Markdown",
        )
        await log_event(
            context.bot,
            f"➖ *Bot Admin Removed*\n"
            f"👑 By: {_user_line(update.effective_user)}\n"
            f"👤 User: `{user_id}`  Scope: {scope}"
        )
    else:
        await msg.reply_text(
            f"ℹ️ No entry found for user `{user_id}` in scope {scope}.",
            parse_mode="Markdown",
        )


@owner_only
async def listadmins_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """📋 List all whitelisted bot admins for a chat.
    Usage: /listadmins <chat_id>   (use 0 for global list)
    """
    msg = update.effective_message
    if not context.args:
        await msg.reply_text(
            "📋 *List Bot Admins — Usage*\n\n"
            "`/listadmins <chat_id>`\n"
            "`/listadmins 0` — global whitelist",
            parse_mode="Markdown",
        )
        return
    try:
        chat_id = int(context.args[0])
    except ValueError:
        await msg.reply_text("❌ `chat_id` must be an integer.", parse_mode="Markdown")
        return

    admins = await list_bot_admins(chat_id)
    scope = "global (all chats)" if chat_id == 0 else f"chat `{chat_id}`"
    if not admins:
        await msg.reply_text(
            f"📋 *Bot Admins for {scope}*\n\n_No whitelisted admins yet._\n"
            f"Use `/addadmin {chat_id} <user_id>` to add one.",
            parse_mode="Markdown",
        )
        return
    lines = [f"📋 *Bot Admins for {scope}:*\n"]
    for uid in admins:
        lines.append(f"  • `{uid}`")
    await msg.reply_text("\n".join(lines), parse_mode="Markdown")
