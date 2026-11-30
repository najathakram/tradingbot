"""Tests for the app as a whole: main.py, config.py and the placeholders."""

import importlib
import logging

import pytest

from src import backtester, config, daily_summary, logger, main, risk_manager, strategy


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
    "placeholder, arguments",
    [
        (strategy.add_moving_averages, (None, 20, 50)),
        (strategy.generate_signals, (None,)),
        (backtester.run_backtest, (None, 10000)),
        (risk_manager.calculate_position_size, (10000, 100, 0.10)),
        (risk_manager.stop_loss_triggered, (100, 90, 0.05)),
        (risk_manager.daily_loss_limit_reached, (10000, 9700, 0.02)),
        (logger.log_trade, ("2024-01-02", "SPY", "BUY", 10, 470.25)),
        (daily_summary.build_daily_summary, ([], 10000, "2024-01-02")),
        (daily_summary.save_daily_summary, ("text", "2024-01-02")),
    ],
)
def test_placeholders_say_they_are_not_built_yet(placeholder, arguments):
    with pytest.raises(NotImplementedError, match="has not been built yet"):
        placeholder(*arguments)
