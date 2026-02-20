from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CallbackQueryHandler
from database import get_autodelete, set_autodelete, update_whitelist, is_bot_admin
from utils.decorators import group_admin_only
from utils.helpers import is_owner, human_time

DELAY_OPTIONS = [
    ("5s", 5), ("30s", 30), ("1m", 60), ("5m", 300),
    ("10m", 600), ("30m", 1800), ("1h", 3600), ("Custom", -1),
]


def _settings_keyboard(enabled: bool, delay: int):
    toggle_label = "✅ Enabled — Click to Disable" if enabled else "❌ Disabled — Click to Enable"
    rows = [
        [InlineKeyboardButton(toggle_label, callback_data="cfg_toggle")],
        [
            InlineKeyboardButton(label, callback_data=f"cfg_delay_{secs}")
            for label, secs in DELAY_OPTIONS[:4]
        ],
        [
            InlineKeyboardButton(label, callback_data=f"cfg_delay_{secs}")
            for label, secs in DELAY_OPTIONS[4:]
        ],
        [
            InlineKeyboardButton("🔒 Close", callback_data="cfg_close"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


@group_admin_only
async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if chat.type not in ("group", "supergroup", "channel"):
        await update.message.reply_text("⚠️ This command only works in groups and channels.")
        return

    cfg = await get_autodelete(chat.id)
    await update.message.reply_text(
        f"⚙️ *Settings for* `{chat.title}`\n\n"
        f"Auto-Delete: {'✅ On' if cfg['enabled'] else '❌ Off'}\n"
        f"Delay: `{human_time(cfg['delay'])}`\n"
        f"Deleted so far: `{cfg['count']}`\n\n"
        "🕐 *Choose a delay preset:*",
        parse_mode="Markdown",
        reply_markup=_settings_keyboard(cfg["enabled"], cfg["delay"]),
    )


async def settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    chat = query.message.chat
    uid = query.from_user.id

    # Allow owner, bot-admin whitelist, and Telegram-visible admins
    authorized = False
    if is_owner(uid):
        authorized = True
    elif await is_bot_admin(chat.id, uid):
        # Hidden/anonymous admin in our whitelist
        authorized = True
    else:
        try:
            member = await context.bot.get_chat_member(chat.id, uid)
            authorized = member.status in ("administrator", "creator")
        except Exception:
            pass

    if not authorized:
        await query.answer("⛔ Only admins can change settings.", show_alert=True)
        return

    await query.answer()
    cfg = await get_autodelete(chat.id)

    if query.data == "cfg_toggle":
        new_state = not cfg["enabled"]
        await set_autodelete(chat.id, enabled=new_state, delay=cfg["delay"])
        cfg["enabled"] = new_state

    elif query.data.startswith("cfg_delay_"):
        secs = int(query.data.replace("cfg_delay_", ""))
        if secs == -1:
            await query.message.reply_text(
                "✏️ Send the custom delay in seconds (e.g. `120` for 2 minutes):",
                parse_mode="Markdown",
            )
            context.chat_data["awaiting_custom_delay"] = True
            return
        await set_autodelete(chat.id, enabled=cfg["enabled"], delay=secs)
        cfg["delay"] = secs

    elif query.data == "cfg_close":
        await query.message.delete()
        return

    # Refresh panel
    cfg = await get_autodelete(chat.id)
    try:
        await query.message.edit_text(
            f"⚙️ *Settings for* `{chat.title}`\n\n"
            f"Auto-Delete: {'✅ On' if cfg['enabled'] else '❌ Off'}\n"
            f"Delay: `{human_time(cfg['delay'])}`\n"
            f"Deleted so far: `{cfg['count']}`\n\n"
            "🕐 *Choose a delay preset:*",
            parse_mode="Markdown",
            reply_markup=_settings_keyboard(cfg["enabled"], cfg["delay"]),
        )
    except Exception:
        pass


async def handle_custom_delay(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Catch a custom delay reply after user clicked 'Custom'."""
    if not context.chat_data.get("awaiting_custom_delay"):
        return
    try:
        secs = int(update.message.text.strip())
        if secs < 5 or secs > 86400:
            await update.message.reply_text("⚠️ Must be between 5 and 86400 seconds.")
            return
        chat = update.effective_chat
        cfg = await get_autodelete(chat.id)
        await set_autodelete(chat.id, enabled=cfg["enabled"], delay=secs)
        context.chat_data["awaiting_custom_delay"] = False
        await update.message.reply_text(
            f"✅ Custom delay set to *{human_time(secs)}*.", parse_mode="Markdown"
        )
    except ValueError:
        await update.message.reply_text("❌ Please send a number.")
