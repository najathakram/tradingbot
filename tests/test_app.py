"""Tests for the app as a whole: main.py, config.py and the message logger."""

import importlib
import logging

import pytest

from src import config, logger, main


def test_main_prints_the_ready_message(capsys):
    main.main()

    assert capsys.readouterr().out == "Beginner trading bot project is ready.\n"


def test_config_refuses_anything_but_paper_trading(monkeypatch):
    monkeypatch.setenv("TRADING_MODE", "live")
    try:
        with pytest.raises(ValueError, match="only supports paper trading"):
            importlib.reload(config)
    finally:
        # Put config back the way it was for the other tests.
        monkeypatch.setenv("TRADING_MODE", "paper")
        importlib.reload(config)

    assert config.TRADING_MODE == "paper"


def test_get_logger_writes_to_a_log_file_and_sets_up_only_once(monkeypatch, tmp_path):
    # Start from a logger with no handlers, and send its file to a temp folder.
    bot_logger = logging.getLogger("trading_bot")
    monkeypatch.setattr(bot_logger, "handlers", [])
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")

    first = logger.get_logger()
    second = logger.get_logger()
    first.info("hello from the test")
    for handler in first.handlers:
        handler.close()

    assert first is second
    assert len(first.handlers) == 2  # one for the screen, one for the file
    log_text = (tmp_path / "logs" / "trading_bot.log").read_text()
    assert log_text.endswith("INFO hello from the test\n")
