import re
from typing import Optional

from loguru import logger
from telegram import Update
from telegram.ext import ContextTypes

from app.api.cbr import CBRClient
from app.bot.keyboards import CUSTOM_CODE_BUTTON, create_currencies_keyboard
from app.config import Settings
from app.stats.service import StatsService
from app.utils.text_utils import format_currency_message

WAITING_FOR_CUSTOM_CODE = "waiting_for_custom_code"

# Keys under which __main__ stores the shared services in bot_data.
BOT_DATA_SETTINGS = "settings"
BOT_DATA_CBR_CLIENT = "cbr_client"
BOT_DATA_STATS_SERVICE = "stats_service"

CURRENCY_CODE_PATTERN = re.compile(r"^[A-Za-z]{3}$")


def _settings(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.bot_data[BOT_DATA_SETTINGS]


def _cbr_client(context: ContextTypes.DEFAULT_TYPE) -> CBRClient:
    return context.bot_data[BOT_DATA_CBR_CLIENT]


def _stats_service(context: ContextTypes.DEFAULT_TYPE) -> StatsService:
    return context.bot_data[BOT_DATA_STATS_SERVICE]


def _display_name(user) -> str:
    return user.username or user.first_name


async def _record_seen(update: Update, context: ContextTypes.DEFAULT_TYPE, *, count_request: bool = False) -> None:
    user = update.effective_user
    if user is None:
        return
    await _stats_service(context).record_user_activity(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name,
        count_request=count_request,
    )


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the /start command."""
    user = update.effective_user
    if user is None or update.message is None:
        logger.error("Failed to retrieve user or message information")
        return

    username = _display_name(user)
    logger.info(f"Пользователь {username} (ID: {user.id}) запустил бота")

    await _record_seen(update, context)

    keyboard = create_currencies_keyboard(_settings(context).base_currencies)

    await update.message.reply_text(
        f"Привет, {username}! Я помогу вам узнать курс ЦБ РФ на сегодня.\n\n"
        f"Выберите валюту из списка или нажмите 'Ввести свой код' "
        f"для проверки своей валюты (потребуется ввести трехбуквенный код, например, AED).",
        reply_markup=keyboard,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the /help command."""
    if update.message is None:
        logger.error("Failed to retrieve message information from update")
        return

    await _record_seen(update, context)

    await update.message.reply_text(
        "🔹 Выберите валюту из кнопок для получения курса.\n"
        "🔹 Нажмите 'Ввести свой код' для проверки любой валюты по коду.\n"
        "🔹 Используйте команду /start для перезапуска бота.\n"
        "🔹 Данные предоставлены Центральным Банком России."
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles incoming text messages: buttons, typed codes, custom codes."""
    user = update.effective_user
    if user is None or update.message is None or not update.message.text:
        logger.error("Failed to retrieve user or message information from update")
        return

    message_text = update.message.text.strip()
    logger.debug(f"Получено сообщение от {user.id}: {message_text}")

    # Each path below records the user exactly once: rate lookups inside
    # get_currency_rate (count_request=True), everything else right here
    # as a plain sighting. One DB write per message, either way.
    if context.user_data.get(WAITING_FOR_CUSTOM_CODE):
        await handle_custom_currency(update, context, message_text)
        return

    if message_text.casefold() == CUSTOM_CODE_BUTTON.casefold():
        await _record_seen(update, context)
        context.user_data[WAITING_FOR_CUSTOM_CODE] = True
        logger.info(f"User {user.id} requested currency code input")
        await update.message.reply_text("Введите международный код валюты (например, USD, EUR, GBP):")
        return

    currency_code = message_text.upper()
    if currency_code in _settings(context).base_currencies:
        await get_currency_rate(update, context, currency_code)
    else:
        await _record_seen(update, context)
        await update.message.reply_text("Пожалуйста, выберите валюту из кнопок или нажмите 'Ввести свой код'.")


async def handle_custom_currency(update: Update, context: ContextTypes.DEFAULT_TYPE, message_text: str) -> None:
    """Handles the custom currency code input by the user."""
    if update.effective_message is None or update.effective_user is None:
        logger.error("Failed to retrieve message information from update")
        return

    user_id = update.effective_user.id
    currency_code = message_text.strip().upper()

    # Сброс состояния ожидания: в каком бы виде код ни пришёл.
    context.user_data.pop(WAITING_FOR_CUSTOM_CODE, None)

    if not CURRENCY_CODE_PATTERN.match(currency_code):
        await _record_seen(update, context)
        logger.warning(f"Пользователь {user_id} ввел некорректный код валюты: {currency_code}")
        await update.effective_message.reply_text(
            "❌ Некорректный формат кода валюты. Пожалуйста, введите трехбуквенный код (например, USD)."
        )
        return

    await get_currency_rate(update, context, currency_code)


async def get_currency_rate(update: Update, context: ContextTypes.DEFAULT_TYPE, currency_code: str) -> None:
    """Fetch the rate for a validated code, count the request, and reply."""
    user = update.effective_user
    if user is None or update.message is None:
        logger.error("Failed to retrieve user or message information from update")
        return

    logger.info(f"Пользователь {user.id} запросил курс валюты: {currency_code}")

    # This is the one place where a request is counted: the code is valid
    # and we are about to look it up in the CBR document.
    await _record_seen(update, context, count_request=True)

    await update.message.reply_text("⏳ Получаю данные...")

    currency_data = await _cbr_client(context).get_currency_rate(currency_code)

    if currency_data is not None:
        logger.info(f"Successfully sent the rate in {currency_code} to the user {user.id}")
        await update.message.reply_text(format_currency_message(currency_data))
    else:
        logger.warning(f"Failed to find the exchange rate {currency_code} for user {user.id}")
        await update.message.reply_text(
            f"❌ Не удалось получить курс валюты {currency_code}.\n"
            f"Проверьте правильность кода валюты или попробуйте позже."
        )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles the /stats command - shows bot statistics."""
    if update.message is None:
        logger.error("Failed to retrieve message information from update")
        return

    user = update.effective_user
    if user is None:
        logger.error("Failed to retrieve user information")
        return

    settings = _settings(context)
    stats_service = _stats_service(context)

    # A /stats attempt is a sighting like any other message, even when the
    # whitelist then refuses the answer.
    await _record_seen(update, context)

    whitelist: Optional[list[int]] = settings.stats_whitelist
    if whitelist is not None and user.id not in whitelist:
        logger.info(f"User {user.id} attempted to access /stats but is not in whitelist")
        await update.message.reply_text("❌ У вас нет доступа к этой команде.")
        return

    try:
        total_users = await stats_service.get_total_users()
        today_stats = await stats_service.get_daily_stats()
        recent_stats = await stats_service.get_recent_stats(days=7)

        weekly_active = sum(stat.active_users for stat in recent_stats)
        weekly_requests = sum(stat.total_requests for stat in recent_stats)
        weekly_new = sum(stat.new_users for stat in recent_stats)

        message = (
            "📊 <b>Статистика бота</b>\n\n"
            f"👥 <b>Всего пользователей:</b> {total_users}\n\n"
            f"📅 <b>Сегодня ({today_stats.date.strftime('%d.%m.%Y')}):</b>\n"
            f"   • Активных: {today_stats.active_users}\n"
            f"   • Запросов: {today_stats.total_requests}\n"
            f"   • Новых: {today_stats.new_users}\n\n"
            f"📈 <b>За последние 7 дней:</b>\n"
            f"   • Активных: {weekly_active}\n"
            f"   • Запросов: {weekly_requests}\n"
            f"   • Новых: {weekly_new}\n"
        )

        await update.message.reply_text(message, parse_mode="HTML")
    except Exception:
        logger.exception("Error getting statistics")
        await update.message.reply_text("❌ Ошибка при получении статистики. Попробуйте позже.")
