import pytest
import pytest_asyncio

from app.stats.service import StatsService


@pytest_asyncio.fixture
async def stats_service(tmp_path):
    service = StatsService(db_path=tmp_path / "nested" / "bot_stats.db")
    await service.initialize()
    return service


@pytest.mark.asyncio
async def test_initialize_creates_database_in_nested_directory(stats_service):
    assert stats_service.db_path.exists()
    assert (await stats_service.get_total_users()) == 0


@pytest.mark.asyncio
async def test_sighting_without_request_does_not_count_as_request(stats_service):
    await stats_service.record_user_activity(user_id=1, username="ann", first_name="Ann")

    today = await stats_service.get_daily_stats()
    assert today.active_users == 1
    assert today.new_users == 1
    assert today.total_requests == 0


@pytest.mark.asyncio
async def test_currency_request_increments_only_the_request_counter(stats_service):
    await stats_service.record_user_activity(user_id=1, username="ann", first_name="Ann")
    await stats_service.record_user_activity(user_id=1, username="ann", first_name="Ann", count_request=True)
    await stats_service.record_user_activity(user_id=1, username="ann", first_name="Ann", count_request=True)

    today = await stats_service.get_daily_stats()
    assert today.active_users == 1
    assert today.new_users == 1
    assert today.total_requests == 2
    assert (await stats_service.get_total_users()) == 1


@pytest.mark.asyncio
async def test_second_user_is_new_and_active(stats_service):
    await stats_service.record_user_activity(user_id=1, first_name="Ann", count_request=True)
    await stats_service.record_user_activity(user_id=2, first_name="Bob")

    today = await stats_service.get_daily_stats()
    assert today.active_users == 2
    assert today.new_users == 2
    assert today.total_requests == 1
    assert (await stats_service.get_total_users()) == 2
