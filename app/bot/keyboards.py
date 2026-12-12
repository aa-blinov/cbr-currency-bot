from telegram import ReplyKeyboardMarkup

CUSTOM_CODE_BUTTON = "Ввести свой код"


def create_currencies_keyboard(currencies: list[str]) -> ReplyKeyboardMarkup:
    """Reply keyboard: currencies two per row, plus the custom-code button."""
    keyboard = [currencies[i : i + 2] for i in range(0, len(currencies), 2)]
    keyboard.append([CUSTOM_CODE_BUTTON])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
