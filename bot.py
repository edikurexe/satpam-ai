"""bot.py
Entry point satpam-ai.
"""

import logging
import asyncio
import signal
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters
)

from config import BOT_TOKEN
from db import init_db, close_db
import handlers as h

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


async def error_handler(update, context):
    """Global error handler — log error tanpa crash."""
    logger.error(f"Update {update} caused error: {context.error}", exc_info=context.error)
    # Coba notify user kalau bisa
    if update and update.effective_message:
        try:
            await update.effective_message.reply_text("Terjadi error. Coba lagi nanti.")
        except Exception:
            pass


async def _post_init(app: Application):
    await init_db()
    logger.info("DB initialized, bot ready")


async def _post_shutdown(app: Application):
    await close_db()
    logger.info("DB closed, bot shutdown")


def build_app() -> Application:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN kosong. Pastikan file .env ada dan benar.")

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )

    # Error handler
    app.add_error_handler(error_handler)

    # Basic
    app.add_handler(CommandHandler("start", h.cmd_start))
    app.add_handler(CommandHandler("help", h.cmd_help))

    # Settings
    app.add_handler(CommandHandler("settings", h.cmd_settings))
    app.add_handler(CommandHandler("setwarn", h.cmd_setwarn))
    app.add_handler(CommandHandler("toggleusername", h.cmd_toggleusername))
    app.add_handler(CommandHandler("toggleai", h.cmd_toggleai))
    app.add_handler(CommandHandler("toggle", h.cmd_toggle))
    app.add_handler(CommandHandler("setlog", h.cmd_setlog))

    # Moderation
    app.add_handler(CommandHandler("warn", h.cmd_warn))
    app.add_handler(CommandHandler("unwarn", h.cmd_unwarn))
    app.add_handler(CommandHandler("warnings", h.cmd_warnings))
    app.add_handler(CommandHandler("mute", h.cmd_mute))
    app.add_handler(CommandHandler("unmute", h.cmd_unmute))
    app.add_handler(CommandHandler("ban", h.cmd_ban))
    app.add_handler(CommandHandler("unban", h.cmd_unban))
    app.add_handler(CommandHandler("kick", h.cmd_kick))

    # New members
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS, h.on_new_members
    ))

    # Messages (text, non-command)
    app.add_handler(MessageHandler(
        filters.TEXT & (~filters.COMMAND), h.on_message
    ))

    return app


def main():
    app = build_app()
    logger.info("Starting satpam-ai polling...")
    app.run_polling(allowed_updates=["message", "chat_member"])


if __name__ == "__main__":
    main()
