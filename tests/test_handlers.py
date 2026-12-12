from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio

from app.api.cbr import CBRClient
from app.bot.handlers import handle_message, help_command, start_command, stats_command
from app.config import Settings
from app.stats.service import StatsService

XML_OK = """<ValCurs Date="20.04.2025">
<Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Name>Доллар США</Name><Value>92,5678</Value></Valute>
<Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Name>Евро</Name><Value>99,8765</Value></Valute>
</ValCurs>"""


@pytest_asyncio.fixture
async def env(tmp_path):
    settings = Settings(
        _env_file=None,
        telegram_token="123456789:AAtest-token",
        base_currencies=["USD", "EUR"],
        db_path=tmp_path / "bot_stats.db",
    )
    stats_service = StatsService(db_path=settings.db_path)
    await stats_service.initialize()

    def handler(request):
        return httpx.Response(200, text=XML_OK)

    cbr_client = CBRClient(
        api_url="https://example.test/XML_daily.asp",
        transport=httpx.MockTransport(handler),
    )
    context = SimpleNamespace(
        bot_data={
            "settings": settings,
            "stats_service": stats_service,
            "cbr_client": cbr_client,
        },
        user_data={},
    )
    yield settings, stats_service, context
    await cbr_client.close()


def make_update(text, user_id=42):
    message = SimpleNamespace(text=text, reply_text=AsyncMock())
    user = SimpleNamespace(id=user_id, username="ann", first_name="Ann")
    return SimpleNamespace(
        message=message,
        effective_message=message,
        effective_user=user,
    )


def replied_texts(update):
    return [call.args[0] for call in update.message.reply_text.await_args_list if call.args]


@pytest.mark.asyncio
async def test_start_registers_user_without_counting_a_request(env):
    _settings, stats_service, context = env
    update = make_update("/start")

    await start_command(update, context)

    assert "Привет, ann!" in replied_texts(update)[0]
    today = await stats_service.get_daily_stats()
    assert (today.active_users, today.new_users, today.total_requests) == (1, 1, 0)


@pytest.mark.asyncio
async def test_typed_base_currency_returns_rate_and_counts_one_request(env):
    _settings, stats_service, context = env
    update = make_update("usd")

    await handle_message(update, context)

    texts = replied_texts(update)
    assert any("Курс USD (Доллар США)" in text for text in texts)
    today = await stats_service.get_daily_stats()
    assert (today.active_users, today.total_requests) == (1, 1)


@pytest.mark.asyncio
async def test_custom_code_button_then_valid_code(env):
    _settings, stats_service, context = env

    await handle_message(make_update("Ввести свой код"), context)
    assert (await stats_service.get_daily_stats()).total_requests == 0

    update = make_update("eur")
    await handle_message(update, context)

    assert any("Курс EUR (Евро)" in text for text in replied_texts(update))
    assert (await stats_service.get_daily_stats()).total_requests == 1


@pytest.mark.asyncio
async def test_custom_code_with_bad_format_is_refused_and_not_counted(env):
    _settings, stats_service, context = env

    await handle_message(make_update("Ввести свой код"), context)
    update = make_update("US1")
    await handle_message(update, context)

    assert any("Некорректный формат" in text for text in replied_texts(update))
    assert (await stats_service.get_daily_stats()).total_requests == 0
    # The waiting flag is cleared even after a bad code.
    assert "waiting_for_custom_code" not in context.user_data


@pytest.mark.asyncio
async def test_unknown_text_gets_keyboard_hint_and_is_not_counted(env):
    _settings, stats_service, context = env
    update = make_update("привет")

    await handle_message(update, context)

    assert any("выберите валюту" in text for text in replied_texts(update))
    assert (await stats_service.get_daily_stats()).total_requests == 0


@pytest.mark.asyncio
async def test_help_registers_user_without_counting_a_request(env):
    _settings, stats_service, context = env
    update = make_update("/help")

    await help_command(update, context)

    assert "Выберите валюту" in replied_texts(update)[0]
    today = await stats_service.get_daily_stats()
    assert (today.active_users, today.new_users, today.total_requests) == (1, 1, 0)
    assert (await stats_service.get_total_users()) == 1


@pytest.mark.asyncio
async def test_stats_whitelist_blocks_strangers(env):
    settings, stats_service, context = env
    settings.stats_whitelist = [999]
    update = make_update("/stats", user_id=42)

    await stats_command(update, context)

    assert replied_texts(update) == ["❌ У вас нет доступа к этой команде."]
    # Refused or not, asking /stats still registers the user as seen.
    today = await stats_service.get_daily_stats()
    assert (today.active_users, today.new_users, today.total_requests) == (1, 1, 0)


@pytest.mark.asyncio
async def test_stats_whitelist_allows_listed_user(env):
    settings, stats_service, context = env
    settings.stats_whitelist = [42]
    await stats_service.record_user_activity(user_id=42, first_name="Ann", count_request=True)
    update = make_update("/stats", user_id=42)

    await stats_command(update, context)

    text = replied_texts(update)[0]
    assert "Всего пользователей" in text
    assert "Запросов: 1" in text
