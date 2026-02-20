from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database import add_user, add_group, get_setting
from utils.decorators import ban_check
from utils.helpers import is_owner
from utils.logger import log_event, _user_line
from config import OWNER_ID


PUBLIC_HELP = """
🤖 *Bot Commands*

*General:*
/start — Start the bot
/help — Show this help message

*Group/Channel Admin:*
/autodelete <seconds|off> — Set auto-delete timer
/autodelete status — Show current setting
/settings — Open settings panel

💡 *Tip:* Add the bot as admin in your group to enable auto-delete!
"""

OWNER_HELP = PUBLIC_HELP + """
👑 *Bot Owner Commands:*
/admin — Admin control panel
/stats — Full bot statistics
/broadcast — Start a broadcast
/ban <user\_id> — Ban a user
/unban <user\_id> — Unban a user
/logs — View last 10 broadcasts
/gban <user\_id> — Global-ban a user
/gunban <user\_id> — Remove a global ban
/gbanlist — List all globally banned users
/addgroup <chat\_id> — Force-add a group
/setchannel <url> — Set channel button URL
"""


@ban_check
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    # Register user
    is_new = False
    from database import get_user
    existing = await get_user(user.id)
    if not existing:
        is_new = True
    await add_user(user.id, user.username, user.full_name)

    # Register group/channel if applicable
    if chat.type in ("group", "supergroup", "channel"):
        await add_group(chat.id, chat.title or "Unknown", chat.type)

    if chat.type == "private":
        # Load channel URL from DB (owner can update via /setchannel)
        channel_url = await get_setting("channel_url", "https://t.me/your_channel")

        base_keyboard = [
            [
                InlineKeyboardButton("➕ Add to Group", url=f"https://t.me/{context.bot.username}?startgroup=true"),
                InlineKeyboardButton("📣 Add to Channel", url=f"https://t.me/{context.bot.username}?startchannel=true"),
            ],
            [
                InlineKeyboardButton("🆘 Help", callback_data="help"),
                InlineKeyboardButton("📢 Channel", url=channel_url),
            ],
        ]

        # Owner-only rows — invisible to regular users
        if user.id == OWNER_ID:
            base_keyboard.append([
                InlineKeyboardButton("🛡️ Owner Panel", callback_data="owner_panel"),
                InlineKeyboardButton("🔨 GBan Panel", callback_data="owner_gban"),
            ])
            base_keyboard.append([
                InlineKeyboardButton("📊 Stats", callback_data="stats"),
                InlineKeyboardButton("📋 My Chats", callback_data="mychats"),
            ])

        keyboard = InlineKeyboardMarkup(base_keyboard)

        owner_label = " 👑 *[Owner]*" if user.id == OWNER_ID else ""
        await update.message.reply_text(
            f"👋 Hello, *{user.first_name}*!{owner_label}\n\n"
            "I'm an advanced *Auto-Delete & Broadcast Bot*.\n\n"
            "✅ Add me as *admin* to your group/channel and I'll:\n"
            "  • 🗑️ Auto-delete messages on a timer\n"
            "  • 📢 Send targeted broadcasts to all users/groups\n"
            "  • 🛡️ Keep your group clean & organized\n\n"
            "Use /help to see all commands.",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )

        # Log to channel
        new_tag = "🆕 *New User*" if is_new else "🔁 *Returning User*"
        await log_event(
            context.bot,
            f"{new_tag} started the bot\n"
            f"👤 {_user_line(user)}"
        )


@ban_check
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = OWNER_HELP if user and user.id == OWNER_ID else PUBLIC_HELP
    await update.effective_message.reply_text(text, parse_mode="Markdown")

    # Log /help usage for non-owners
    if user and user.id != OWNER_ID:
        await log_event(
            context.bot,
            f"📖 *Help Requested*\n"
            f"👤 {_user_line(user)}"
        )


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "help":
        text = OWNER_HELP if query.from_user.id == OWNER_ID else PUBLIC_HELP
        await query.message.reply_text(text, parse_mode="Markdown")
    elif query.data == "stats":
        from database import get_stats
        from utils.helpers import format_stats
        data = await get_stats()
        await query.message.reply_text(format_stats(data), parse_mode="Markdown")
    elif query.data == "mychats":
        if not is_owner(query.from_user.id):
            await query.answer("⛔ Owner only.", show_alert=True)
            return
        from handlers.admin import _build_mychats_text
        text = await _build_mychats_text()
        await query.message.reply_text(text, parse_mode="Markdown")
    elif query.data == "owner_panel":
        if not is_owner(query.from_user.id):
            await query.answer("⛔ Owner only.", show_alert=True)
            return
        from database import get_stats, get_gban_count
        from utils.helpers import get_uptime
        from handlers.admin import _admin_keyboard
        data = await get_stats()
        gbanned = await get_gban_count()
        text = (
            "╔══════════════════════╗\n"
            "       🛡️ *ADMIN PANEL*\n"
            "╚══════════════════════╝\n\n"
            f"👥 Users: `{data['total_users']}`  🏘️ Groups: `{data['total_groups']}`\n"
            f"🗑️ Deleted: `{data['deleted']}`  ⏱️ Uptime: `{get_uptime()}`\n"
            f"🔨 GBanned: `{gbanned}`\n\n"
            "Use the buttons below or type /admin"
        )
        await query.message.reply_text(text, parse_mode="Markdown", reply_markup=_admin_keyboard())
    elif query.data == "owner_gban":
        if not is_owner(query.from_user.id):
            await query.answer("⛔ Owner only.", show_alert=True)
            return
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


async def track_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Track bot being added to or removed from groups."""
    result = update.my_chat_member
    if not result:
        return
    chat = result.chat
    new_status = result.new_chat_member.status

    if chat.type in ("group", "supergroup", "channel"):
        if new_status in ("member", "administrator"):
            await add_group(chat.id, chat.title or "Unknown", chat.type)
            # Log bot added to group
            added_by = result.from_user
            await log_event(
                context.bot,
                f"➕ *Bot Added to {chat.type.title()}*\n"
                f"🏘️ Chat: *{chat.title}* (`{chat.id}`)\n"
                f"👤 By: {_user_line(added_by)}\n"
                f"📌 Status: `{new_status}`"
            )
        elif new_status in ("kicked", "left"):
            from database import remove_group
            await remove_group(chat.id)
            # Log bot removed from group
            removed_by = result.from_user
            await log_event(
                context.bot,
                f"➖ *Bot Removed from {chat.type.title()}*\n"
                f"🏘️ Chat: *{chat.title}* (`{chat.id}`)\n"
                f"👤 By: {_user_line(removed_by)}"
            )
