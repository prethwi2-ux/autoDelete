from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database import add_user, add_group
from utils.decorators import ban_check
from utils.helpers import is_owner
from config import OWNER_ID


HELP_TEXT = """
🤖 *Bot Commands*

*General:*
/start — Start the bot
/help — Show this help message

*Group/Channel Admin:*
/autodelete <seconds|off> — Set auto-delete timer
/autodelete status — Show current setting
/settings — Open settings panel

*Bot Owner Only:*
/admin — Admin control panel
/stats — Full bot statistics
/broadcast — Start a broadcast
/ban <user\\_id> — Ban a user
/unban <user\\_id> — Unban a user
/logs — View last 10 broadcasts
/addgroup <chat\\_id> — Force-add a group

💡 *Tip:* Add the bot as admin in your group to enable auto-delete!
"""


@ban_check
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat

    # Register user
    await add_user(user.id, user.username, user.full_name)

    # Register group/channel if applicable
    if chat.type in ("group", "supergroup", "channel"):
        await add_group(chat.id, chat.title or "Unknown", chat.type)

    if chat.type == "private":
        base_keyboard = [
            [
                InlineKeyboardButton("➕ Add to Group", url=f"https://t.me/{context.bot.username}?startgroup=true"),
                InlineKeyboardButton("📢 Channel", url="https://t.me/your_channel"),
            ],
            [
                InlineKeyboardButton("🆘 Help", callback_data="help"),
                InlineKeyboardButton("📊 Stats", callback_data="stats"),
            ],
        ]

        # Owner-only secret row — invisible to regular users
        if user.id == OWNER_ID:
            base_keyboard.append([
                InlineKeyboardButton("🛡️ Owner Panel", callback_data="owner_panel"),
                InlineKeyboardButton("🔨 GBan Panel", callback_data="owner_gban"),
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


@ban_check
async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(HELP_TEXT, parse_mode="Markdown")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "help":
        await query.message.reply_text(HELP_TEXT, parse_mode="Markdown")
    elif query.data == "stats":
        from database import get_stats
        from utils.helpers import format_stats
        data = await get_stats()
        await query.message.reply_text(format_stats(data), parse_mode="Markdown")
    elif query.data == "owner_panel":
        # Open admin panel directly from /start owner button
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
        # Open gban guide from /start owner button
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
        elif new_status in ("kicked", "left"):
            from database import remove_group
            await remove_group(chat.id)
