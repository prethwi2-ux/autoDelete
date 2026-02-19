import asyncio
import logging
import traceback

from telegram import Update
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ChatMemberHandler, filters,
)
from config import BOT_TOKEN
from database import init_db
from handlers.start import start, help_cmd, button_callback, track_chat_member
from handlers.admin import (
    admin_panel, stats_cmd, ban_cmd, unban_cmd,
    logs_cmd, addgroup_cmd, admin_callback, ban_action_callback,
)
from handlers.broadcast import get_broadcast_conversation
from handlers.autodelete import autodelete_cmd, auto_delete_message
from handlers.settings import settings_cmd, settings_callback, handle_custom_delay
from handlers.gban import get_gban_handlers

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
# Quieten noisy libraries in production
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


async def error_handler(update: object, context) -> None:
    """Global error handler — logs full traceback without crashing the bot."""
    logger.error("Exception while handling an update:", exc_info=context.error)
    tb = "".join(traceback.format_exception(type(context.error), context.error, context.error.__traceback__))
    # Truncate for log readability
    logger.debug("Full traceback:\n%s", tb[:3000])


async def post_init(application):
    await init_db()
    logger.info("✅ Database initialised (WAL mode).")
    bot_info = await application.bot.get_me()
    logger.info(f"✅ Bot started: @{bot_info.username}")


def main():
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        # ── Concurrency & connection pool tuning ──────────────────────────────
        # True = updates processed in parallel coroutines (no blocking queue)
        .concurrent_updates(True)
        # Larger HTTP connection pool for high-traffic bursts
        .connection_pool_size(16)
        # Longer read timeout for stable long-polling
        .read_timeout(30)
        .write_timeout(30)
        .connect_timeout(30)
        .pool_timeout(10)
        .build()
    )

    # ── Error handler (must come first) ──
    app.add_error_handler(error_handler)

    # ── Broadcast conversation (registered before generic handlers) ──
    app.add_handler(get_broadcast_conversation())

    # ── GBan (owner-only) ──
    for h in get_gban_handlers():
        app.add_handler(h)

    # ── Start / help ──
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))

    # ── Admin commands ──
    app.add_handler(CommandHandler("admin", admin_panel))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("ban", ban_cmd))
    app.add_handler(CommandHandler("unban", unban_cmd))
    app.add_handler(CommandHandler("logs", logs_cmd))
    app.add_handler(CommandHandler("addgroup", addgroup_cmd))

    # ── Auto-delete ──
    app.add_handler(CommandHandler("autodelete", autodelete_cmd))

    # ── Settings ──
    app.add_handler(CommandHandler("settings", settings_cmd))

    # ── Inline button callbacks (ordered specific→generic) ──
    app.add_handler(CallbackQueryHandler(admin_callback, pattern="^adm_"))
    app.add_handler(CallbackQueryHandler(settings_callback, pattern="^cfg_"))
    app.add_handler(CallbackQueryHandler(ban_action_callback, pattern=r"^(ban_do:|unban_do:|ban_cancel)"))
    app.add_handler(CallbackQueryHandler(button_callback))

    # ── Track bot joins/removals ──
    app.add_handler(ChatMemberHandler(track_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

    # ── Auto-delete: listen to all group messages ──
    app.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & ~filters.COMMAND,
            auto_delete_message,
        )
    )

    # ── Custom delay reply ──
    app.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND,
            handle_custom_delay,
        )
    )

    logger.info("🚀 Polling started — concurrent_updates=True, pool_size=16 …")
    app.run_polling(
        drop_pending_updates=True,
        allowed_updates=Update.ALL_TYPES,
        # Long-polling timeout (seconds the server holds the connection open)
        poll_interval=0,           # no artificial delay between polls
    )


if __name__ == "__main__":
    main()
