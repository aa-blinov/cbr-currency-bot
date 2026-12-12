"""Telegram bot answering with Central Bank of Russia exchange rates.

Importing this package must stay free of side effects: no settings are
built and no logging is configured here. The entry point
(:func:`app.__main__.main`) does both explicitly via
:func:`app.config.get_settings` and :func:`app.log_setup.setup_logging`.
"""
