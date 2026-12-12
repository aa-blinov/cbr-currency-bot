import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode

BASE_DIR = Path(__file__).resolve().parent.parent

DEFAULT_CURRENCIES: list[str] = ["USD", "EUR", "CNY", "KZT", "KGS", "BYN"]


def _parse_list_value(value: object) -> list | None:
    """Parse a list setting given as JSON array or comma-separated string.

    Returns None when the value already is a list (pydantic validates items),
    or an empty string was given (caller decides the fallback).
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("Expected a JSON array")
            return parsed
        return [item.strip() for item in stripped.split(",") if item.strip()]
    return None


class Settings(BaseSettings):
    """Application settings, read from the environment and a .env file.

    Importing this module has no side effects: nothing is validated and no
    directory is created until :func:`get_settings` is called explicitly.
    """

    telegram_token: str = Field(..., description="Bot token from @BotFather")

    # NoDecode stops pydantic-settings from JSON-decoding the environment
    # value before our validators run, so the comma-separated form works.
    base_currencies: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_CURRENCIES),
        description="Currencies on the keyboard: JSON array or comma-separated",
    )

    stats_whitelist: Annotated[Optional[List[int]], NoDecode] = Field(
        default=None,
        description="Telegram user IDs allowed to run /stats; empty means open to everyone",
    )

    log_level: str = "INFO"
    log_dir: Path = Field(default=BASE_DIR / "logs")
    log_rotation: str = "5 MB"

    db_path: Path = Field(default=BASE_DIR / "bot_stats.db", description="SQLite statistics file")

    cbr_api_url: str = "https://www.cbr.ru/scripts/XML_daily.asp"
    cbr_timeout_seconds: float = Field(default=10.0, gt=0)
    cbr_cache_ttl_seconds: int = Field(
        default=3600,
        ge=0,
        description="How long the parsed daily CBR document is reused before refetching",
    )

    model_config = {
        "env_file": BASE_DIR / ".env",
        "env_file_encoding": "utf-8",
    }

    @field_validator("base_currencies", mode="before")
    @classmethod
    def parse_base_currencies(cls, value: object) -> object:
        parsed = _parse_list_value(value)
        if parsed is None:
            return value
        if not parsed:
            return list(DEFAULT_CURRENCIES)
        currencies = [str(item).strip().upper() for item in parsed]
        invalid = [code for code in currencies if len(code) != 3 or not code.isalpha()]
        if invalid:
            raise ValueError(f"Invalid currency codes in BASE_CURRENCIES: {invalid}")
        # Deduplicate while keeping the configured order.
        return list(dict.fromkeys(currencies))

    @field_validator("stats_whitelist", mode="before")
    @classmethod
    def parse_stats_whitelist(cls, value: object) -> object:
        if value is None:
            return None
        parsed = _parse_list_value(value)
        if parsed is None:
            return value
        if not parsed:
            return None
        return [int(item) for item in parsed]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build settings once per process; call this from the entry point only."""
    return Settings()


def clear_settings_cache() -> None:
    """Drop the cached settings (used by tests after changing the environment)."""
    get_settings.cache_clear()


def __getattr__(name: str) -> object:
    # Backwards-compatible lazy alias: `from app.config import settings`
    # still works, but merely importing the module no longer requires a token.
    if name == "settings":
        return get_settings()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
