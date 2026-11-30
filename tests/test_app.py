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


@pytest.mark.parametrize(
    "name, value, expected_words",
    [
        ("MAX_POSITION_PCT", "10", "must be at least 0.0001 and at most 1"),
        ("MAX_POSITION_PCT", "nan", "must be at least 0.0001 and at most 1"),
        ("MAX_POSITION_PCT", "ten percent", "must be a number"),
        ("MAX_DAILY_TRADES", "0", "must be at least 1"),
        ("MAX_DAILY_TRADES", "2.5", "must be a whole number"),
        ("SHORT_WINDOW", "twenty", "must be a whole number"),
        ("STARTING_CASH", "-5", "must be at least 1"),
        ("LOG_LEVEL", "LOUD", "must be one of DEBUG, INFO"),
    ],
)
def test_config_explains_a_setting_it_cannot_use(monkeypatch, name, value, expected_words):
    monkeypatch.setenv(name, value)
    try:
        with pytest.raises(ValueError) as caught:
            importlib.reload(config)
        assert name in str(caught.value)
        assert expected_words in str(caught.value)
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_config_uses_the_default_for_an_empty_setting(monkeypatch):
    monkeypatch.setenv("SHORT_WINDOW", "")
    monkeypatch.setenv("MAX_POSITION_PCT", "  ")
    try:
        importlib.reload(config)
        assert config.SHORT_WINDOW == 20
        assert config.MAX_POSITION_PCT == 0.10
    finally:
        monkeypatch.undo()
        importlib.reload(config)
