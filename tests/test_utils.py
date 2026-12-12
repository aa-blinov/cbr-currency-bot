import pytest

from app.api.cbr import CurrencyRate
from app.utils.text_utils import format_currency_message, get_unit_word


def test_get_unit_word():
    assert get_unit_word(1) == "единицу"
    assert get_unit_word(2) == "единицы"
    assert get_unit_word(3) == "единицы"
    assert get_unit_word(4) == "единицы"
    assert get_unit_word(5) == "единиц"
    assert get_unit_word(11) == "единиц"
    assert get_unit_word(21) == "единицу"
    assert get_unit_word(101) == "единицу"
    assert get_unit_word(111) == "единиц"


def test_format_currency_message_accepts_dict():
    """Тест форматирования сообщения с курсом валюты (старый формат входа)."""
    currency_data = {
        "code": "USD",
        "name": "Доллар США",
        "nominal": 1,
        "value": 92.5678,
    }

    message = format_currency_message(currency_data)

    assert "1 единицу: 92.5678 RUB" in message
    assert "1 USD: 92.5678 RUB" in message
    assert "1 RUB: 0.010803" in message


def test_format_currency_message_accepts_currency_rate():
    rate = CurrencyRate(code="JPY", name="Японских иен", nominal=100, value=61.1234)

    message = format_currency_message(rate)

    assert "Курс JPY (Японских иен)" in message
    assert "за 100 единиц: 61.1234 RUB" in message
    assert "за 1 JPY: 0.6112 RUB" in message


@pytest.mark.parametrize(
    "rate",
    [
        CurrencyRate(code="USD", name="Доллар США", nominal=0, value=90.0),
        CurrencyRate(code="USD", name="Доллар США", nominal=1, value=0.0),
    ],
)
def test_format_currency_message_rejects_non_positive_values(rate):
    with pytest.raises(ValueError):
        format_currency_message(rate)
