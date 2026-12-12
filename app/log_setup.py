"""Logging setup, applied once from the entry point (app/__main__.py)."""

import sys

from loguru import logger

from app.config import Settings

LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"


def setup_logging(settings: Settings) -> None:
    """Send loguru to stderr and to a rotating file under settings.log_dir."""
    settings.log_dir.mkdir(parents=True, exist_ok=True)

    logger.remove()
    logger.add(sys.stderr, level=settings.log_level, format=LOG_FORMAT)
    logger.add(
        settings.log_dir / "bot.log",
        level=settings.log_level,
        format=LOG_FORMAT,
        rotation=settings.log_rotation,
        retention="10 days",
    )
