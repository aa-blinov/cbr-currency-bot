# Changelog

All notable changes to cbr-currency-bot. Versions are ordered newest first.

<!--
  The format is Keep a Changelog. Each entry says what changed and why it
  was worth changing.

  The traps do not go here. They go in AGENTS.md, because the changelog is
  read by the people who use the software and the traps are read by whoever
  works on the code next.
-->

## [Unreleased]

### Added

- Nothing yet.

## 0.1.0 — 2026-12-12

The first public release: a Telegram bot that answers with the Central
Bank of Russia rate for today. Tap a currency on the keyboard, or send any
three-letter code, and the bot replies with the rate for the published
nominal, for one unit, and for one ruble.

### Added

- In-memory cache of the parsed daily CBR document (`CBR_CACHE_TTL_SECONDS`, one hour by default), so a question no longer downloads the whole document.
- `DB_PATH` setting for the SQLite statistics file.
- Test suite for settings parsing, the CBR parser and cache, the statistics counters, and the handler flow.
- CI that installs dependencies, lints, tests and builds the Docker image, and a tag-triggered release workflow that publishes the image as an artefact.

### Changed

- Importing the package no longer builds settings or configures logging; both happen in `main()`, so the tests run without a token.
- Statistics request counters now count currency lookups, not every message.
- Docker mounts now match the image's `/workspace` and persist the database in `./data`.

### Fixed

- A malformed `Valute` entry is skipped instead of losing the whole CBR document, and a CBR timeout is reported as a timeout.
- When HTTPS to cbr.ru is unreachable (some networks reset TLS to that host), the client retries the same document over HTTP instead of failing every question.
- `BASE_CURRENCIES` accepts a comma-separated list as well as a JSON array.
