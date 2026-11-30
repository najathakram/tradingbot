"""Tests for the app as a whole: main.py, config.py and the message logger."""

import importlib
import logging

import pytest

from src import config, logger, main


def reload_config_with(monkeypatch, **settings):
    """Load config.py again as if these settings were in the .env file."""
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    return importlib.reload(config)


@pytest.fixture(autouse=True)
def restore_config(monkeypatch):
    """Put config.py back the way it was after each test."""
    yield
    monkeypatch.undo()
    importlib.reload(config)


# --- main.py ---


def test_main_prints_the_ready_message_and_starts_the_monitor_by_default(monkeypatch, capsys):
    started = []
    monkeypatch.setattr(main.monitor, "run_monitor", lambda: started.append("monitor"))
    monkeypatch.setattr(main.config, "MODE", "monitor")

    main.main()

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Beginner trading bot project is ready."
    assert lines[1] == "Mode: monitor. Paper trading only. Orders need your approval."
    assert started == ["monitor"]


def test_main_in_once_mode_checks_one_time_and_writes_the_summary(monkeypatch, tmp_path, capsys):
    checked = []
    monkeypatch.setattr(main.monitor, "check_once", lambda: checked.append("check") or "hold")
    monkeypatch.setattr(main.monitor, "run_monitor", lambda: pytest.fail("the loop must not start"))
    monkeypatch.setattr(main.config, "MODE", "once")
    monkeypatch.setattr(main.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(main.config, "REPORTS_DIR", tmp_path / "reports")

    main.main()

    assert checked == ["check"]
    assert (tmp_path / "reports" / "daily_summary.md").exists()
    assert "Daily summary written to" in capsys.readouterr().out


def test_main_in_once_mode_reports_a_failed_check(monkeypatch, tmp_path, capsys):
    def failing_check():
        raise RuntimeError("Could not download data for SPY from Yahoo Finance.")

    monkeypatch.setattr(main.monitor, "check_once", failing_check)
    monkeypatch.setattr(main.config, "MODE", "once")
    monkeypatch.setattr(main.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(main.config, "REPORTS_DIR", tmp_path / "reports")

    main.main()

    assert "The check failed:" in capsys.readouterr().out
    assert "The single check failed" in (tmp_path / "logs" / "errors.log").read_text()


def test_main_in_backtest_mode_runs_a_backtest(monkeypatch, tmp_path, capsys):
    import pandas as pd

    dates = pd.bdate_range(end="2024-03-01", periods=80, name="Date")
    closes = [100 + (day % 20) for day in range(80)]
    prices = pd.DataFrame({"Close": [float(c) for c in closes]}, index=dates)
    monkeypatch.setattr(main.data_loader, "download_market_data", lambda ticker, start, end: prices)
    monkeypatch.setattr(main.monitor, "run_monitor", lambda: pytest.fail("the loop must not start"))
    monkeypatch.setattr(main.config, "MODE", "backtest")
    monkeypatch.setattr(main.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(main.config, "REPORTS_DIR", tmp_path / "reports")

    main.main()

    assert "========== Backtest summary ==========" in capsys.readouterr().out
    assert (tmp_path / "reports" / "backtest_report.md").exists()


def test_main_has_no_way_to_send_an_order():
    source = (config.PROJECT_ROOT / "src" / "main.py").read_text()

    assert "submit_paper_order" not in source
    assert "approve_trade" not in source.replace("approve_trade.py", "")


# --- config.py: the defaults ---


def test_the_defaults_are_the_documented_ones(monkeypatch):
    for name in [
        "TICKER", "SHORT_WINDOW", "LONG_WINDOW", "MAX_POSITION_PERCENT", "MAX_POSITION_PCT", "MAX_DAILY_TRADES",
        "MODE", "REQUIRE_APPROVAL", "ALLOW_SELL_SIGNALS", "POLL_INTERVAL_SECONDS", "DATA_INTERVAL",
        "DATA_PERIOD", "MARKET_HOURS_ONLY", "PREVENT_DUPLICATE_SIGNALS", "TRADING_MODE",
    ]:
        monkeypatch.delenv(name, raising=False)
    fresh = importlib.reload(config)

    assert fresh.TICKER == "SPY"
    assert fresh.SHORT_WINDOW == 20
    assert fresh.LONG_WINDOW == 50
    assert fresh.MAX_POSITION_PERCENT == 0.10
    assert fresh.MAX_DAILY_TRADES == 3
    assert fresh.MODE == "monitor"
    assert fresh.REQUIRE_APPROVAL is True
    assert fresh.ALLOW_SELL_SIGNALS is False
    assert fresh.POLL_INTERVAL_SECONDS == 300
    assert fresh.DATA_INTERVAL == "5m"
    assert fresh.DATA_PERIOD == "5d"
    assert fresh.MARKET_HOURS_ONLY is True
    assert fresh.PREVENT_DUPLICATE_SIGNALS is True
    assert fresh.TRADING_MODE == "paper"


def test_settings_can_be_changed_in_the_env_file(monkeypatch):
    fresh = reload_config_with(
        monkeypatch, TICKER=" aapl ", MODE="Once", ALLOW_SELL_SIGNALS="yes", POLL_INTERVAL_SECONDS="60",
        DATA_INTERVAL="15m", MARKET_HOURS_ONLY="0",
    )

    assert fresh.TICKER == "AAPL"
    assert fresh.MODE == "once"
    assert fresh.ALLOW_SELL_SIGNALS is True
    assert fresh.POLL_INTERVAL_SECONDS == 60
    assert fresh.DATA_INTERVAL == "15m"
    assert fresh.MARKET_HOURS_ONLY is False


def test_an_empty_setting_uses_the_default(monkeypatch):
    fresh = reload_config_with(monkeypatch, SHORT_WINDOW="", MAX_POSITION_PERCENT="  ", MODE="", TICKER="")

    assert (fresh.SHORT_WINDOW, fresh.MAX_POSITION_PERCENT, fresh.MODE, fresh.TICKER) == (20, 0.10, "monitor", "SPY")


def test_the_old_name_for_the_position_limit_still_works(monkeypatch):
    monkeypatch.delenv("MAX_POSITION_PERCENT", raising=False)

    assert reload_config_with(monkeypatch, MAX_POSITION_PCT="0.05").MAX_POSITION_PERCENT == 0.05


# --- config.py: the safety rules ---


@pytest.mark.parametrize("mode", ["live", "real", "auto", "trade", "production", "paper"])
def test_there_is_no_live_or_automatic_trading_mode(monkeypatch, mode):
    with pytest.raises(ValueError, match="There is no live or real-money mode"):
        reload_config_with(monkeypatch, MODE=mode)


def test_the_only_modes_are_monitor_once_and_backtest():
    assert config.MODES == ["monitor", "once", "backtest"]


@pytest.mark.parametrize("value", ["false", "False", "no", "0", "off"])
def test_approval_cannot_be_turned_off(monkeypatch, value):
    with pytest.raises(ValueError, match="REQUIRE_APPROVAL cannot be turned off"):
        reload_config_with(monkeypatch, REQUIRE_APPROVAL=value)


def test_real_money_trading_mode_is_refused(monkeypatch):
    with pytest.raises(ValueError, match="only supports paper trading"):
        reload_config_with(monkeypatch, TRADING_MODE="live")


def test_config_holds_no_api_keys(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "PKTESTKEY1234567890")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")
    monkeypatch.setenv("NTFY_TOPIC", "my-paper-bot-7f3k9x2q8m")
    fresh = importlib.reload(config)

    # No setting in config.py holds a key, whatever its name.
    values = [str(value) for name, value in vars(fresh).items() if name.isupper()]
    for secret in ["PKTESTKEY1234567890", "verysecretvalue987654321", "my-paper-bot-7f3k9x2q8m"]:
        assert not any(secret in value for value in values)
    source = (fresh.PROJECT_ROOT / "src" / "config.py").read_text()
    assert 'getenv("ALPACA' not in source
    assert "_read_text(\"ALPACA" not in source


@pytest.mark.parametrize(
    "name, value, expected_words",
    [
        ("MAX_POSITION_PERCENT", "10", "must be at least 0.0001 and at most 1"),
        ("MAX_POSITION_PERCENT", "nan", "must be at least 0.0001 and at most 1"),
        ("MAX_POSITION_PERCENT", "ten percent", "must be a number"),
        ("MAX_DAILY_TRADES", "0", "must be at least 1"),
        ("MAX_DAILY_TRADES", "2.5", "must be a whole number"),
        ("SHORT_WINDOW", "twenty", "must be a whole number"),
        ("SHORT_WINDOW", "50", "must be smaller than LONG_WINDOW"),
        ("STARTING_CASH", "-5", "must be at least 1"),
        ("POLL_INTERVAL_SECONDS", "1", "must be at least 10"),
        ("DATA_INTERVAL", "7m", "must be one of: 1m, 2m, 5m"),
        ("DATA_PERIOD", "forever", "must be one of: 1d, 5d"),
        ("ALLOW_SELL_SIGNALS", "maybe", "must be true or false"),
        ("MARKET_HOURS_ONLY", "sometimes", "must be true or false"),
        ("TICKER", "../etc", "does not look like a ticker symbol"),
        ("LOG_LEVEL", "LOUD", "must be one of DEBUG, INFO"),
    ],
)
def test_config_explains_a_setting_it_cannot_use(monkeypatch, name, value, expected_words):
    with pytest.raises(ValueError) as caught:
        reload_config_with(monkeypatch, **{name: value})

    assert name in str(caught.value)
    assert expected_words in str(caught.value)


# --- the message logger ---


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
