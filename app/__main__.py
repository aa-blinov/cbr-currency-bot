import sys

from loguru import logger
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters

from app.api.cbr import CBRClient
from app.bot.handlers import (
    BOT_DATA_CBR_CLIENT,
    BOT_DATA_SETTINGS,
    BOT_DATA_STATS_SERVICE,
    handle_message,
    help_command,
    start_command,
    stats_command,
)
from app.config import Settings, get_settings
from app.log_setup import setup_logging
from app.stats.service import StatsService


async def post_init(application: Application) -> None:
    """Create the shared services once and expose them via bot_data."""
    settings: Settings = application.bot_data[BOT_DATA_SETTINGS]

    stats_service = StatsService(db_path=settings.db_path)
    await stats_service.initialize()

    application.bot_data[BOT_DATA_STATS_SERVICE] = stats_service
    application.bot_data[BOT_DATA_CBR_CLIENT] = CBRClient(
        api_url=settings.cbr_api_url,
        timeout=settings.cbr_timeout_seconds,
        cache_ttl_seconds=settings.cbr_cache_ttl_seconds,
    )
    logger.info("Services initialized")


async def post_shutdown(application: Application) -> None:
    """Close the shared HTTP client when polling stops."""
    client: CBRClient | None = application.bot_data.get(BOT_DATA_CBR_CLIENT)
    if client is not None:
        await client.close()


def build_application(settings: Settings) -> Application:
    """Build the PTB application with all handlers (no polling started)."""
    application = (
        Application.builder().token(settings.telegram_token).post_init(post_init).post_shutdown(post_shutdown).build()
    )
    application.bot_data[BOT_DATA_SETTINGS] = settings

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return application


__all__ = ["build_application", "main", "post_init", "post_shutdown"]


def main() -> None:
    """Entry point: settings, logging, then polling."""
    settings = get_settings()
    setup_logging(settings)

    logger.info("Launching a Telegram bot for exchange rates")

    application = build_application(settings)
    logger.info("The bot has been successfully launched and is ready to work")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        logger.info("The bot was stopped")
    except Exception:
        logger.opt(exception=True).critical("Unexpected error while running the bot")
        sys.exit(1)
