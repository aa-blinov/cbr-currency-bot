"""Formatting of the rate answer and the Russian plural for the nominal."""

from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from app.api.cbr import CurrencyRate

RateLike = Union["CurrencyRate", dict]


def get_unit_word(nominal: int) -> str:
    """Pick the form of "единица" that agrees with the nominal."""
    if nominal < 0:
        raise ValueError("nominal must not be negative")
    last_digit = nominal % 10
    last_two_digits = nominal % 100

    if last_digit == 1 and last_two_digits != 11:
        return "единицу"
    if 2 <= last_digit <= 4 and (last_two_digits < 10 or last_two_digits >= 20):
        return "единицы"
    return "единиц"


def _field(currency_data: RateLike, name: str) -> str | int | float:
    """Read one field from a CurrencyRate dataclass or a plain dict."""
    if isinstance(currency_data, dict):
        return currency_data[name]
    return getattr(currency_data, name)


def format_currency_message(currency_data: RateLike) -> str:
    """Format a rate as the three-line answer the bot has always sent.

    Accepts the typed CurrencyRate or, for backwards compatibility, the
    plain dict the old CBR client returned.
    """
    code = str(_field(currency_data, "code"))
    name = str(_field(currency_data, "name"))
    nominal = int(_field(currency_data, "nominal"))
    value = float(_field(currency_data, "value"))

    if nominal <= 0:
        raise ValueError("nominal must be positive")
    if value <= 0:
        raise ValueError("value must be positive")

    unit_word = get_unit_word(nominal)

    return (
        f"Курс {code} ({name})\n\n"
        f"→ за {nominal} {unit_word}: {value:.4f} RUB\n"
        f"→ за 1 {code}: {value / nominal:.4f} RUB\n"
        f"→ за 1 RUB: {nominal / value:.6f} {code}"
    )
