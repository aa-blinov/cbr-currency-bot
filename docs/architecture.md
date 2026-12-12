# Architecture

How the CBR currency bot is put together.

## The shape

The bot is one package, `app/`, in five parts: the entry point that builds
the Telegram application, the handlers that answer, the client that reads
the CBR document, the counters, and the helper that formats a reply. Every
string the user sees is written in `app/bot/handlers.py`, except the rate
answer, which comes from `app/utils/text_utils.py`.

| Module | What it is responsible for |
| --- | --- |
| `app/__main__.py` | The entry point. Reads settings, configures logging, builds the application and the shared services, registers three commands and one message handler, and runs the polling loop. |
| `app/__init__.py` | Only a docstring. Importing `app` has no side effects. |
| `app/config.py` | The pydantic settings and the `.env` file. `get_settings()` builds them (cached) when `main()` asks; nothing runs at import time. |
| `app/log_setup.py` | The two loguru sinks: stderr and `logs/bot.log`, configured once from `main()`. |
| `app/bot/handlers.py` | The commands and the message handler. Every reply the user sees except the rate answer is written here. |
| `app/bot/keyboards.py` | The reply keyboard: two currencies per row and one full-width text button. |
| `app/api/cbr.py` | The HTTP call to cbr.ru and the XML parser. |
| `app/stats/service.py` | The SQLite counters, through `aiosqlite`. |
| `app/stats/models.py` | Two plain classes the service returns. |
| `app/utils/text_utils.py` | The rate message format and the Russian plural for "unit". |

Around the package sit the requirements: `requirements.txt` holds every
runtime and test dependency with its version pinned, `pytest.ini` and
`ruff.toml` hold the test and lint settings, and `docker-compose.yml`
defines the two services `currency-bot` and `tests`. The Dockerfile pins
`python:3.14.7-slim`.

## The data flow

```
Telegram update -> handler -> counters -> CBR XML -> parse -> format -> reply
```

A text message arrives at `handle_message`. The handler records the
activity in SQLite, then decides between three paths: the custom-code flag
in `context.user_data` is set, so the message is treated as a code; the
message carries the text of the custom-code button, so the flag is set and
the user is asked for a code; or the message carries a code that is on the
keyboard, so a rate is requested.

A rate request sends the waiting notice, calls `CBRClient.get_currency_rate`,
and formats the answer. The client reuses one `httpx.AsyncClient`. It parses
the whole `https://www.cbr.ru/scripts/XML_daily.asp` document with
`xml.etree.ElementTree` into a `{code: CurrencyRate}` map and caches it in
memory for `CBR_CACHE_TTL_SECONDS` (an hour by default), so most questions
never touch the network. The value arrives with a comma as the decimal
separator and is read with the comma replaced by a dot.

The answer goes back to `format_currency_message`, which writes three
figures and sends them.

A second path runs in the other direction: `post_init` creates the two
tables in `bot_stats.db` and writes to the counters on every message. The
`/stats` command reads them back and formats them with HTML.

## Decisions worth knowing about

### The daily document is downloaded once and cached

The CBR publishes one document per day that carries every currency it
lists, so `CBRClient` downloads and parses it at most once per
`CBR_CACHE_TTL_SECONDS` window (3600 seconds by default; 0 disables the
cache) and answers every question from the parsed map. One
`httpx.AsyncClient` is reused for all fetches and closed on shutdown. A
failed fetch is not cached, so the next question retries; after a failed
refresh the stale map is served rather than nothing.

The cost is that an answer can be up to the TTL older than the document
the CBR currently publishes, which for a once-a-day document is fine. The
benefit is one request and one parse per window instead of per question.

### The settings are built in `main()`, not at import time

Importing `app` only defines things: no settings are validated, no log
directory is created, no sink is added. `main()` calls
`get_settings()` (cached) and `setup_logging()` explicitly. A missing
`TELEGRAM_TOKEN` therefore fails at startup, `pytest` runs without a
token, and the log directory only has to be writable when the bot starts.
`from app.config import settings` still works as a lazy, cached alias for
backwards compatibility.

### A malformed `Valute` entry is skipped

`parse_valute` checks that `CharCode`, `Name`, `Nominal` and `Value`
exist and are usable (positive numbers), and returns `None` for an entry
that is not, logging a warning. `parse_document` keeps every other
currency, so one broken entry no longer loses the whole day.

### The custom-code flag lives in memory

`context.user_data[WAITING_FOR_CUSTOM_CODE]` is the only session the bot
keeps. It is per user, in memory, and it is gone when the process
restarts. A user who asks for a code and the bot restarts in between has to
ask again.

### The counters count lookups, not messages

Every text message and `/start` registers the user as seen today (the
active/new counters). The request counters only grow in
`get_currency_rate`, after the code has been validated and is about to be
looked up in the CBR document. Opening the custom-code dialog or typing a
malformed code does not count as a request.

### The plural for "unit" is computed, not stored

`get_unit_word` picks between "единицу", "единицы" and "единиц" from the
last digit and the last two digits of the nominal, because Russian needs
all three. The CBR publishes a nominal of 1 for the dollar and 100 for the
yen, so the same sentence reads two ways.

### The statistics answer is the only formatted one

`/stats` is sent with `parse_mode="HTML"`, and the four labels are wrapped
in `<b>`. Every other reply is plain text with no parse mode, so Telegram
applies no markup to it. The refusal of a wrong code and the rate answer
carry their own structure in the text instead.

### The compose mounts match the image's `/workspace`

The Dockerfile sets `WORKDIR /workspace` and `PYTHONPATH=/workspace`.
`docker-compose.yml` mounts `./logs:/workspace/logs` and
`./data:/workspace/data`, and sets `DB_PATH=/workspace/data/bot_stats.db`,
so the log file and the database reach the host and the counters survive
the container. The DB lives in a mounted *directory* on purpose: mounting
a single missing file would make Docker create a directory with that name
in an empty checkout.

## Boundaries

- **`app/bot/handlers.py` owns the wording.** The strings the user sees
  live there, except the rate answer, which lives in
  `app/utils/text_utils.py` because it needs the plural helper. A new
  reply goes into one of those two files, and nowhere else.
- **`app/api/cbr.py` does not know about Telegram.** The client returns a
  `CurrencyRate` dataclass with the code, the name, the nominal and the
  value, or `None`. It never formats a message and never imports a handler.
- **`app/utils/text_utils.py` does not know where the data came from.** It
  takes a `CurrencyRate` (or the old plain dict) and returns a string.
- **`app/stats/` does not talk to Telegram.** The service takes IDs, dates
  and counts, and it never reads an update.
- **Services are built once in `__main__` and shared through `bot_data`.**
  Handlers take settings, the CBR client and the stats service from
  `context.bot_data`; nothing in `app/bot/` constructs a client at import
  time. A new setting is a new field on `Settings`, read in `main()`.
