import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters,
)
from telegram.error import Forbidden, BadRequest
from utils.decorators import owner_only
from utils.helpers import parse_inline_buttons
from utils.logger import log_event, _user_line
from database import get_all_user_ids, get_all_group_ids, log_broadcast
from config import BROADCAST_DELAY

# ConversationHandler states
(
    BC_CHOOSE_TARGET,
    BC_CHOOSE_TYPE,
    BC_GET_CONTENT,
    BC_GET_BUTTONS,
    BC_CONFIRM,
) = range(5)


def _type_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📝 Text", callback_data="bc_type_text"),
            InlineKeyboardButton("🖼️ Photo", callback_data="bc_type_photo"),
            InlineKeyboardButton("🎥 Video", callback_data="bc_type_video"),
        ],
        [
            InlineKeyboardButton("🎵 Audio", callback_data="bc_type_audio"),
            InlineKeyboardButton("🎤 Voice", callback_data="bc_type_voice"),
            InlineKeyboardButton("📄 Document", callback_data="bc_type_document"),
        ],
        [
            InlineKeyboardButton("🎭 Sticker", callback_data="bc_type_sticker"),
            InlineKeyboardButton("📊 Poll", callback_data="bc_type_poll"),
            InlineKeyboardButton("↩️ Forward", callback_data="bc_type_forward"),
        ],
        [InlineKeyboardButton("❌ Cancel", callback_data="bc_cancel")],
    ])


def _target_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("👥 Users Only", callback_data="bc_target_users"),
            InlineKeyboardButton("🏘️ Groups Only", callback_data="bc_target_groups"),
        ],
        [InlineKeyboardButton("🌐 All (Users + Groups)", callback_data="bc_target_all")],
        [InlineKeyboardButton("❌ Cancel", callback_data="bc_cancel")],
    ])


def _confirm_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Send Now", callback_data="bc_send"),
            InlineKeyboardButton("❌ Cancel", callback_data="bc_cancel"),
        ]
    ])


@owner_only
async def broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "📢 *Broadcast Wizard*\n\nStep 1: Choose who to broadcast to:",
        parse_mode="Markdown",
        reply_markup=_target_keyboard(),
    )
    return BC_CHOOSE_TARGET


async def bc_choose_target(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "bc_cancel":
        await query.message.edit_text("❌ Broadcast cancelled.")
        return ConversationHandler.END

    target_map = {
        "bc_target_users": "users",
        "bc_target_groups": "groups",
        "bc_target_all": "all",
    }
    context.user_data["bc_target"] = target_map.get(query.data, "all")
    await query.message.edit_text(
        "📢 *Broadcast Wizard*\n\nStep 2: Choose the broadcast type:",
        parse_mode="Markdown",
        reply_markup=_type_keyboard(),
    )
    return BC_CHOOSE_TYPE


async def bc_choose_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "bc_cancel":
        await query.message.edit_text("❌ Broadcast cancelled.")
        return ConversationHandler.END

    bc_type = query.data.replace("bc_type_", "")
    context.user_data["bc_type"] = bc_type

    instructions = {
        "text": "✏️ Send the *text* you want to broadcast (Markdown supported):",
        "photo": "🖼️ Send the *photo* you want to broadcast (you can add a caption):",
        "video": "🎥 Send the *video* you want to broadcast (you can add a caption):",
        "audio": "🎵 Send the *audio file* you want to broadcast:",
        "voice": "🎤 Send the *voice message* you want to broadcast:",
        "document": "📄 Send the *document* you want to broadcast:",
        "sticker": "🎭 Send the *sticker* you want to broadcast:",
        "poll": "📊 Send a *poll* message — I'll forward your poll to everyone:",
        "forward": "↩️ Forward any *message* to me — I'll forward it to everyone:",
    }
    await query.message.edit_text(
        f"📢 *Broadcast Wizard*\n\nStep 3: {instructions.get(bc_type, 'Send content:')}\n\n"
        "_Send /cancel to abort._",
        parse_mode="Markdown",
    )
    return BC_GET_CONTENT


async def bc_get_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    bc_type = context.user_data.get("bc_type", "text")
    context.user_data["bc_message_id"] = msg.message_id
    context.user_data["bc_chat_id"] = msg.chat_id

    # Store the actual content object id
    context.user_data["bc_content_msg"] = msg

    # Skip button step for sticker/poll/forward (can't add buttons to these natively)
    if bc_type in ("sticker", "poll", "forward"):
        await msg.reply_text(
            "👁️ *Preview ready!* This will be forwarded as-is.\n\nConfirm?",
            parse_mode="Markdown",
            reply_markup=_confirm_keyboard(),
        )
        context.user_data["bc_buttons"] = None
        return BC_CONFIRM

    await msg.reply_text(
        "🔗 *Step 4: Add inline buttons?*\n\n"
        "Format each button on a new line:\n"
        "`Button Label | https://link`\n\n"
        "Example:\n"
        "`Visit Website | https://example.com`\n"
        "`Join Channel | https://t.me/mychannel`\n\n"
        "_Send `-` or `skip` to add no buttons._",
        parse_mode="Markdown",
    )
    return BC_GET_BUTTONS


async def bc_get_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or "-"
    markup = parse_inline_buttons(text)
    context.user_data["bc_buttons"] = markup

    btn_info = f"📎 {len(markup.inline_keyboard)} button row(s) added." if markup else "No buttons added."
    bc_type = context.user_data.get("bc_type", "text")
    target = context.user_data.get("bc_target", "all")

    await update.message.reply_text(
        f"✅ *Step 5: Confirm Broadcast*\n\n"
        f"• Type: `{bc_type}`\n"
        f"• Target: `{target}`\n"
        f"• {btn_info}\n\n"
        "Ready to send?",
        parse_mode="Markdown",
        reply_markup=_confirm_keyboard(),
    )
    return BC_CONFIRM


async def bc_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "bc_cancel":
        await query.message.edit_text("❌ Broadcast cancelled.")
        context.user_data.clear()
        return ConversationHandler.END

    # Start broadcast
    await query.message.edit_text("📤 Sending broadcast… please wait.")
    bc_type = context.user_data["bc_type"]
    target = context.user_data["bc_target"]
    markup = context.user_data.get("bc_buttons")
    content_msg = context.user_data["bc_content_msg"]

    # Build recipient list
    recipients = []
    if target in ("users", "all"):
        recipients += await get_all_user_ids()
    if target in ("groups", "all"):
        recipients += await get_all_group_ids()

    success = failed = blocked = 0
    total = len(recipients)

    progress_msg = await query.message.reply_text(f"⏳ Progress: 0/{total}")

    for i, chat_id in enumerate(recipients, 1):
        try:
            await _send_broadcast(context, chat_id, bc_type, content_msg, markup)
            success += 1
        except Forbidden:
            blocked += 1
        except Exception:
            failed += 1

        if i % 25 == 0 or i == total:
            try:
                pct = int((i / total) * 100)
                bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
                await progress_msg.edit_text(
                    f"⏳ [{bar}] {pct}%\n✅ {success} | ❌ {failed} | 🚫 {blocked}"
                )
            except Exception:
                pass

        await asyncio.sleep(BROADCAST_DELAY)

    # Log broadcast
    await log_broadcast(bc_type, target, success, failed, blocked)

    # Log to channel
    sender = query.from_user
    await log_event(
        context.bot,
        f"📢 *Broadcast Sent*\n"
        f"👑 By: {_user_line(sender)}\n"
        f"📌 Type: `{bc_type}` | Target: `{target}`\n"
        f"✅ Delivered: `{success}` | ❌ Failed: `{failed}` | 🚫 Blocked: `{blocked}`"
    )

    await progress_msg.edit_text(
        f"📢 *Broadcast Complete!*\n\n"
        f"✅ Delivered: `{success}`\n"
        f"❌ Failed: `{failed}`\n"
        f"🚫 Blocked/Left: `{blocked}`\n"
        f"📊 Total: `{total}`",
        parse_mode="Markdown",
    )
    context.user_data.clear()
    return ConversationHandler.END


async def _send_broadcast(context, chat_id, bc_type, msg, markup):
    """Dispatch the right send method based on broadcast type."""
    bot = context.bot
    kwargs = {"reply_markup": markup} if markup else {}

    if bc_type == "text":
        await bot.send_message(chat_id, msg.text or msg.caption or "", parse_mode="Markdown", **kwargs)
    elif bc_type == "photo":
        await bot.send_photo(chat_id, msg.photo[-1].file_id, caption=msg.caption, **kwargs)
    elif bc_type == "video":
        await bot.send_video(chat_id, msg.video.file_id, caption=msg.caption, **kwargs)
    elif bc_type == "audio":
        await bot.send_audio(chat_id, msg.audio.file_id, caption=msg.caption, **kwargs)
    elif bc_type == "voice":
        await bot.send_voice(chat_id, msg.voice.file_id, caption=msg.caption, **kwargs)
    elif bc_type == "document":
        await bot.send_document(chat_id, msg.document.file_id, caption=msg.caption, **kwargs)
    elif bc_type == "sticker":
        await bot.send_sticker(chat_id, msg.sticker.file_id)
    elif bc_type in ("poll", "forward"):
        await bot.forward_message(chat_id, msg.chat_id, msg.message_id)


async def bc_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("❌ Broadcast cancelled.")
    return ConversationHandler.END


def get_broadcast_conversation() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("broadcast", broadcast_start)],
        states={
            BC_CHOOSE_TARGET: [CallbackQueryHandler(bc_choose_target, pattern="^bc_target|bc_cancel$")],
            BC_CHOOSE_TYPE: [CallbackQueryHandler(bc_choose_type, pattern="^bc_type|bc_cancel$")],
            BC_GET_CONTENT: [
                MessageHandler(
                    filters.TEXT | filters.PHOTO | filters.VIDEO | filters.AUDIO |
                    filters.VOICE | filters.Document.ALL | filters.Sticker.ALL |
                    filters.FORWARDED | filters.POLL,
                    bc_get_content,
                ),
                CommandHandler("cancel", bc_cancel),
            ],
            BC_GET_BUTTONS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, bc_get_buttons),
                CommandHandler("cancel", bc_cancel),
            ],
            BC_CONFIRM: [CallbackQueryHandler(bc_confirm, pattern="^bc_send|bc_cancel$")],
        },
        fallbacks=[CommandHandler("cancel", bc_cancel)],
        per_chat=True,
        per_user=True,
    )
