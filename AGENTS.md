# AGENTS.md — agent context for `cbr-currency-bot`

A Telegram bot that answers with the Central Bank of Russia exchange rates. It polls Telegram, downloads the daily XML document from cbr.ru (cached in memory, see below), and keeps its counters in a SQLite file.

This file is what you need to work on the project without reading all of it.

## Run / build / test

```bash
pip install -r requirements.txt   # install
python -m app                     # run the bot (needs TELEGRAM_TOKEN in env or .env)
pytest                            # the tests; no token needed
ruff check .                      # the lint
```

Importing the package has no side effects: settings are only built when `main()` calls `get_settings()`, and logging is configured there too (`app/log_setup.py`). A missing `TELEGRAM_TOKEN` therefore fails at startup, not at import, and `pytest` runs without a token.

Docker:

```bash
docker compose up -d currency-bot    # build the image and run the bot
docker compose logs -f currency-bot  # follow the log
docker compose run --rm tests        # the tests in the same image
docker compose down                  # stop
```

The image pins `python:3.14.7-slim` (see `Dockerfile`). There is no build step and no package manifest: `requirements.txt` is the whole dependency list, every version pinned, the two test packages included.

## Where things live

| Path | What it holds |
| --- | --- |
| `app/__init__.py` | Only a docstring. Importing `app` must stay side-effect free. |
| `app/__main__.py` | The entry point: builds settings, logging, the application and the shared services (`post_init` puts them in `bot_data`), registers the four handlers, polls. |
| `app/config.py` | `Settings` and `get_settings()` (cached). Nothing is validated or created at import time; `settings` remains importable as a lazy alias. |
| `app/log_setup.py` | The two loguru sinks; called once from `main()`. |
| `app/bot/handlers.py` | The commands and the message handler. Every string the user sees is written here. Dependencies come from `context.bot_data`, never module-level clients. |
| `app/bot/keyboards.py` | The reply keyboard: two currencies per row and the custom-code button. |
| `app/api/cbr.py` | The HTTP client, the in-memory cache of the parsed daily document, and the XML parser (`CurrencyRate` dataclass). |
| `app/stats/service.py` | The SQLite counters. Takes `db_path` in the constructor. |
| `app/stats/models.py` | The two dataclasses the service returns. |
| `app/utils/text_utils.py` | The message format and the Russian plural for "unit". |
| `tests/` | Tests for config, CBR parsing/cache, statistics, handlers and formatting, plus the captured CBR document in `tests/data/`. |
| `Dockerfile`, `docker-compose.yml` | The image (`WORKDIR /workspace`), and the two services `currency-bot` and `tests`. |
| `data/` | Host directory holding `bot_stats.db` under Docker (`DB_PATH=/workspace/data/bot_stats.db`). |

## Traps

- **Settings are cached.** `get_settings()` is `lru_cache`d. Tests that change the environment must call `clear_settings_cache()` or construct `Settings(_env_file=None, ...)` directly, as `tests/test_config.py` does. Otherwise a developer's real `.env` leaks into the test.
- **List settings need `NoDecode`.** `base_currencies` and `stats_whitelist` are `Annotated[..., NoDecode]` so pydantic-settings hands the raw string to the validators, which accept a JSON array or a comma-separated list. Without `NoDecode`, a comma-separated `BASE_CURRENCIES` fails JSON decoding before any validator runs.
- **The compose mounts must match `WORKDIR`.** The image works in `/workspace`; compose mounts `./logs:/workspace/logs` and `./data:/workspace/data`, and sets `DB_PATH` inside the data mount. Mounting the single DB *file* would make Docker create a directory with that name in an empty checkout, so the mount is the directory and the file is created inside it.
- **The database is created on the first successful start.** `StatsService.initialize()` runs in `post_init`, which python-telegram-bot calls from `run_polling` after the token has been accepted. A bot that dies with `InvalidToken` leaves no database behind.
- **The daily document is cached for an hour by default.** `CBRClient` downloads and parses `XML_daily.asp` at most once per `CBR_CACHE_TTL_SECONDS` window (0 disables the cache) and answers every question from memory. After a failed refresh it serves the stale document; a failed *first* fetch is not cached, so the next question retries.
- **HTTPS to cbr.ru may be reset by the network.** On the development machine TLS connections to `www.cbr.ru` hang and reset, while the same document over HTTP answers instantly. `CBRClient` therefore falls back to `http://` on the same host when the HTTPS attempt fails; the document is identical, only the transport changes. Do not "fix" this by switching the default config URL to HTTP: on hosts where TLS works, HTTPS stays mandatory.
- **The timeout clause must stay first in `app/api/cbr.py`.** `httpx.TimeoutException` is a subclass of `httpx.RequestError`; putting the `RequestError` clause first would misreport timeouts as generic network errors.
- **A malformed `Valute` element is skipped, not fatal.** `parse_valute` returns `None` (logged) for missing fields or non-numeric/non-positive values, and `parse_document` keeps the remaining currencies.
- **The counters count lookups, not messages.** `record_user_activity(..., count_request=True)` is only called from `get_currency_rate` in the handlers, after the code has been validated. Sightings (new/active users) are recorded for every message and `/start`.
- **The interface is Russian and the code is mixed.** The strings the user sees are Russian, the currency names come from the CBR in Russian, and the docstrings and comments are in both languages. Keep the interface Russian and leave the surrounding code the way it is.

## Style / safety rails

- **No emoji in the repository's files.** The house style bans them and the checker fails the build. The bot's own replies carry them, because the interface uses them as markers, and that is the one exception.
- **Comments explain why, never what.**
- **Do not add a dependency without the reason next to it.** `requirements.txt` pins every version, the two test packages included.
- **Do not change the interface language.** The users are Russian speakers, and the CBR publishes the currency names in Russian.
- **Do not remove functionality that looks intentional; ask first.** The custom-code path, the whitelist and the counters are all deliberate.

## Where the product truth lives

`PRODUCT.md` holds it. Read it before changing the behaviour of the bot, and write the change there when the behaviour changes.
