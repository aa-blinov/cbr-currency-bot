import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.config import Settings


def make_settings(monkeypatch, **env):
    monkeypatch.setenv("TELEGRAM_TOKEN", "123456789:AAtest-token")
    for key in ("BASE_CURRENCIES", "STATS_WHITELIST"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    # _env_file=None keeps a developer's real .env out of the test.
    return Settings(_env_file=None)


def test_defaults(monkeypatch):
    settings = make_settings(monkeypatch)
    assert settings.base_currencies == ["USD", "EUR", "CNY", "KZT", "KGS", "BYN"]
    assert settings.stats_whitelist is None


def test_base_currencies_accepts_comma_separated(monkeypatch):
    settings = make_settings(monkeypatch, BASE_CURRENCIES="usd, eur ,GBP")
    assert settings.base_currencies == ["USD", "EUR", "GBP"]


def test_base_currencies_accepts_json_array(monkeypatch):
    settings = make_settings(monkeypatch, BASE_CURRENCIES='["USD", "EUR"]')
    assert settings.base_currencies == ["USD", "EUR"]


def test_base_currencies_rejects_invalid_codes(monkeypatch):
    with pytest.raises(ValidationError):
        make_settings(monkeypatch, BASE_CURRENCIES="US,TOOLONG")


def test_stats_whitelist_accepts_comma_separated(monkeypatch):
    settings = make_settings(monkeypatch, STATS_WHITELIST="111, 222")
    assert settings.stats_whitelist == [111, 222]


def test_stats_whitelist_empty_means_open(monkeypatch):
    settings = make_settings(monkeypatch, STATS_WHITELIST="")
    assert settings.stats_whitelist is None


def test_missing_token_fails_only_when_settings_are_read(monkeypatch):
    """Importing the package must work without a token; reading settings must not."""
    monkeypatch.delenv("TELEGRAM_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_importing_app_needs_no_token():
    env = {k: v for k, v in os.environ.items() if k != "TELEGRAM_TOKEN"}
    result = subprocess.run(
        [sys.executable, "-c", "import app, app.config, app.bot.handlers; print('ok')"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
