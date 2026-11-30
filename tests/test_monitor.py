"""Tests for src/monitor.py.

The price download, the broker and the phone notification are replaced, so
nothing here uses the internet or Alpaca. The most important tests check that
the monitor only ever creates a pending trade and has no way to send an order.
"""

import csv
import json

import pandas as pd
import pytest

from src import monitor, pending_trade

ALLOWED = {"allowed": True, "reason": "The trade passed every risk check."}


def make_prices(closes, last_row="2024-03-01 10:30"):
    """5-minute prices ending at last_row, with only the columns that matter."""
    times = pd.date_range(end=last_row, periods=len(closes), freq="5min", name="Datetime")
    closes = [float(value) for value in closes]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1000}, index=times)


# With 2-row and 3-row averages, these prices end on a BUY, a SELL or a HOLD.
ENDS_ON_BUY = [10, 9, 8, 7, 10]
ENDS_ON_SELL = [10, 9, 8, 7, 10, 12, 14, 13, 9]
ENDS_ON_HOLD = [10, 9, 8, 7, 10, 12]


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A fake paper account worth $10,000 and prices the test can choose."""
    state = {
        "prices": make_prices(ENDS_ON_BUY),
        "account": {"portfolio_value": 10000.0},
        "shares": {},
        "risk": None,  # None means "use the real risk manager's answer below"
        "risk_calls": [],
        "notified": [],
        "downloads": 0,
        "pending": tmp_path / "pending",
        "logs": tmp_path / "logs",
    }

    def fake_download(ticker, period, interval):
        state["downloads"] += 1
        if isinstance(state["prices"], Exception):
            raise state["prices"]
        return state["prices"]

    def fake_live_check(symbol, side, quantity, price):
        state["risk_calls"].append((symbol, side, quantity, price))
        return state["risk"] if state["risk"] != "allowed" else ALLOWED

    state["risk"] = "allowed"
    monkeypatch.setattr(monitor, "download_recent_data", fake_download)
    monkeypatch.setattr(monitor, "get_account_info", lambda: state["account"])
    monkeypatch.setattr(monitor, "get_shares_for_risk_check", lambda side: state["shares"])
    monkeypatch.setattr(monitor, "check_trade_with_live_account", fake_live_check)
    monkeypatch.setattr(monitor, "notify_pending_trade", lambda pending: state["notified"].append(pending))
    # Never really wait between checks in a test.
    monkeypatch.setattr(monitor.time, "sleep", lambda seconds: None)
    # 10:40 New York time on a Friday: the 10:30 row is finished, market open.
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-01 10:40"))
    for name, value in {
        "TICKER": "SPY",
        "SHORT_WINDOW": 2,
        "LONG_WINDOW": 3,
        "DATA_INTERVAL": "5m",
        "DATA_PERIOD": "5d",
        "MAX_POSITION_PERCENT": 0.10,
        "POLL_INTERVAL_SECONDS": 300,
        "MARKET_HOURS_ONLY": True,
        "PREVENT_DUPLICATE_SIGNALS": True,
        "ALLOW_SELL_SIGNALS": False,
        "PENDING_TRADE_HOURS": 24,
        "PENDING_DIR": state["pending"],
        "LOGS_DIR": state["logs"],
    }.items():
        monkeypatch.setattr(monitor.config, name, value)
    return state


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


# --- The monitor can never send an order ---


def test_the_monitor_has_no_way_to_send_an_order():
    source = (monitor.config.PROJECT_ROOT / "src" / "monitor.py").read_text()
    code_lines = [line for line in source.splitlines() if not line.strip().startswith(("#", '"'))]
    code = "\n".join(code_lines)

    assert not hasattr(monitor, "submit_paper_order")
    assert not hasattr(monitor, "get_trading_client")
    assert "submit_paper_order" not in code
    assert "submit_order" not in code
    assert "TradingClient" not in code
    assert "update_pending_trade_status" not in code  # it cannot mark a trade APPROVED


def test_a_buy_signal_creates_a_pending_trade_not_an_order(world, capsys):
    assert monitor.check_once() == "pending_created"

    pending = pending_trade.load_pending_trade()
    assert pending["status"] == "PENDING_APPROVAL"
    assert (pending["symbol"], pending["signal"], pending["side"]) == ("SPY", "BUY", "BUY")
    # 10% of $10,000 is $1,000, which is 100 shares at $10. The test-order
    # limit of 10 shares is lower, so 10 are proposed.
    assert pending["quantity"] == 10
    assert pending["price"] == 10.0
    assert pending["risk_allowed"] is True
    assert pending["signal_time"] == "2024-03-01 10:30:00"
    output = capsys.readouterr().out
    assert "Pending paper trade created. Approval required." in output
    assert "Nothing has been ordered." in output
    # No paper trade was logged, because none was made.
    assert not (world["logs"] / "trades.csv").exists()


def test_a_pending_trade_sends_a_phone_notification(world):
    monitor.check_once()

    [notified] = world["notified"]
    assert notified == pending_trade.load_pending_trade()


def test_the_latest_signal_is_logged(world):
    monitor.check_once()

    [row] = read_rows(world["logs"] / "signals.csv")
    assert (row["symbol"], row["signal"], row["price"]) == ("SPY", "BUY", "10.0")
    assert row["notes"] == "monitor, 5m row 2024-03-01 10:30:00"


def test_hold_prints_no_buy_signal_yet(world, capsys):
    world["prices"] = make_prices(ENDS_ON_HOLD)

    assert monitor.check_once() == "hold"

    assert "No BUY signal yet" in capsys.readouterr().out
    assert pending_trade.pending_trade_exists() is False
    assert read_rows(world["logs"] / "signals.csv")[0]["signal"] == "HOLD"
    assert world["risk_calls"] == []


# --- Every proposed trade goes through the risk manager ---


def test_the_proposed_trade_is_sent_to_the_risk_check(world):
    world["shares"] = {"SPY": 95.0}

    monitor.check_once()

    # 100 shares are allowed in total and 95 are held, so 5 are proposed.
    assert world["risk_calls"] == [("SPY", "BUY", 5, 10.0)]
    assert pending_trade.load_pending_trade()["quantity"] == 5


def test_a_blocked_trade_is_logged_and_nothing_is_created(world, capsys):
    world["risk"] = {"allowed": False, "reason": "The position would be too large."}

    assert monitor.check_once() == "blocked"

    assert pending_trade.pending_trade_exists() is False
    assert world["notified"] == []
    assert "Trade blocked by the risk manager: The position would be too large." in capsys.readouterr().out
    [row] = read_rows(world["logs"] / "blocked_trades.csv")
    assert (row["symbol"], row["side"], row["reason"]) == ("SPY", "BUY", "The position would be too large.")


def test_a_full_position_still_goes_to_the_risk_manager_for_the_reason(world):
    world["shares"] = {"SPY": 100.0}  # already at the limit

    monitor.check_once()

    assert world["risk_calls"] == [("SPY", "BUY", 1, 10.0)]


@pytest.mark.parametrize("unreadable", ["account", "shares", "risk"])
def test_nothing_is_created_when_the_account_cannot_be_read(world, capsys, unreadable):
    world[unreadable] = None

    assert monitor.check_once() == "try_again"

    assert pending_trade.pending_trade_exists() is False
    assert "could not be read, so no trade was proposed" in capsys.readouterr().out
    # Once it can be read, the same signal is still proposed.
    world["account"], world["shares"], world["risk"] = {"portfolio_value": 10000.0}, {}, "allowed"
    assert monitor.check_once() == "pending_created"


# --- The same BUY signal is never alerted twice ---


def test_the_same_buy_signal_is_handled_only_once(world, capsys, caplog):
    assert monitor.check_once() == "pending_created"
    pending_trade.clear_pending_trade()  # the student rejected it
    capsys.readouterr()

    with caplog.at_level("INFO", logger="trading_bot"):
        assert monitor.check_once() == "duplicate"
        assert monitor.check_once() == "duplicate"

    assert pending_trade.pending_trade_exists() is False  # not created again
    assert "BUY signal already handled. Continuing to monitor." in capsys.readouterr().out
    assert "Duplicate BUY signal skipped: SPY 2024-03-01 10:30:00" in caplog.text
    assert len(world["risk_calls"]) == 1
    assert len(world["notified"]) == 1
    assert len(read_rows(world["logs"] / "signals.csv")) == 1  # logged once per row


def test_the_handled_signal_is_remembered_after_a_restart(world):
    monitor.check_once()
    pending_trade.clear_pending_trade()
    saved = json.loads((world["pending"] / "monitor_state.json").read_text())
    assert saved["last_handled_signal"] == "SPY 2024-03-01 10:30:00"

    # A fresh start reads the notes from the file.
    assert monitor.check_once(monitor.load_state()) == "duplicate"


def test_a_blocked_signal_is_not_alerted_again_either(world):
    world["risk"] = {"allowed": False, "reason": "no"}

    assert monitor.check_once() == "blocked"
    assert monitor.check_once() == "duplicate"
    assert len(read_rows(world["logs"] / "blocked_trades.csv")) == 1


def test_a_later_buy_signal_is_a_new_signal(world):
    monitor.check_once()
    pending_trade.clear_pending_trade()
    world["prices"] = make_prices(ENDS_ON_BUY, last_row="2024-03-01 11:00")
    monitor._now_new_york = lambda: pd.Timestamp("2024-03-01 11:10")

    assert monitor.check_once() == "pending_created"
    assert pending_trade.load_pending_trade()["signal_time"] == "2024-03-01 11:00:00"


def test_duplicates_are_allowed_when_the_setting_is_off(world):
    monitor.check_once()
    pending_trade.clear_pending_trade()
    monitor.config.PREVENT_DUPLICATE_SIGNALS = False

    assert monitor.check_once() == "pending_created"


# --- New alerts pause while a pending trade waits ---


def test_no_new_trade_while_one_is_pending(world, capsys):
    monitor.check_once()
    first = pending_trade.load_pending_trade()
    world["prices"] = make_prices(ENDS_ON_BUY, last_row="2024-03-01 11:00")
    monitor._now_new_york = lambda: pd.Timestamp("2024-03-01 11:10")

    assert monitor.check_once() == "paused"

    assert pending_trade.load_pending_trade() == first
    assert len(world["notified"]) == 1
    assert "a pending trade is already waiting. No new alert." in capsys.readouterr().out
    # Once the pending trade is cleared, that signal can be proposed.
    pending_trade.clear_pending_trade()
    assert monitor.check_once() == "pending_created"


# --- SELL signals ---


def test_a_sell_signal_is_only_logged_by_default(world, capsys):
    world["prices"] = make_prices(ENDS_ON_SELL)
    world["shares"] = {"SPY": 5.0}

    assert monitor.check_once() == "sell_logged"

    assert pending_trade.pending_trade_exists() is False
    assert world["risk_calls"] == []
    assert read_rows(world["logs"] / "signals.csv")[0]["signal"] == "SELL"
    assert "does not act on SELL signals" in capsys.readouterr().out


def test_an_allowed_sell_signal_proposes_selling_held_shares(world):
    world["prices"] = make_prices(ENDS_ON_SELL)
    world["shares"] = {"SPY": 5.7}
    monitor.config.ALLOW_SELL_SIGNALS = True

    assert monitor.check_once() == "pending_created"

    pending = pending_trade.load_pending_trade()
    assert (pending["side"], pending["signal"], pending["quantity"]) == ("SELL", "SELL", 5)
    assert world["risk_calls"] == [("SPY", "SELL", 5, 9.0)]


def test_an_allowed_sell_signal_with_no_shares_proposes_nothing(world, capsys):
    world["prices"] = make_prices(ENDS_ON_SELL)
    monitor.config.ALLOW_SELL_SIGNALS = True

    assert monitor.check_once() == "nothing_to_sell"
    assert pending_trade.pending_trade_exists() is False
    assert "no shares of SPY are held" in capsys.readouterr().out


# --- Unfinished rows and market hours ---


def test_a_row_still_in_progress_is_ignored(world, monkeypatch):
    # It is 10:33, so the row that started at 10:30 is not finished.
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-01 10:33"))

    latest = monitor.get_latest_signal()

    assert latest["time"] == "2024-03-01 10:25:00"
    assert latest["signal"] == "HOLD"


def test_a_finished_row_is_used(world, monkeypatch):
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-01 10:35"))

    assert monitor.get_latest_signal() == {"signal": "BUY", "price": 10.0, "time": "2024-03-01 10:30:00"}


@pytest.mark.parametrize(
    "clock, expected",
    [
        ("2024-03-01 09:29", False),  # Friday, one minute before the open
        ("2024-03-01 09:30", True),
        ("2024-03-01 15:59", True),
        ("2024-03-01 16:00", False),  # the close
        ("2024-03-02 11:00", False),  # Saturday
        ("2024-03-03 11:00", False),  # Sunday
        ("2024-03-04 11:00", True),  # Monday
    ],
)
def test_market_hours(monkeypatch, clock, expected):
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp(clock))

    assert monitor.market_is_open() is expected


@pytest.mark.parametrize("interval, minutes", [("1m", 1), ("5m", 5), ("60m", 60), ("1h", 60), ("1d", None)])
def test_interval_minutes(interval, minutes):
    assert monitor.interval_minutes(interval) == minutes


# --- The loop ---


def test_the_loop_checks_then_sleeps_then_checks_again(world, monkeypatch, capsys):
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise KeyboardInterrupt  # the student presses Ctrl+C

    monkeypatch.setattr(monitor.time, "sleep", fake_sleep)

    monitor.run_monitor()

    assert sleeps == [300, 300, 300]
    assert world["downloads"] == 3
    output = capsys.readouterr().out
    assert "Monitor stopped. No order was sent." in output
    assert output.count("Pending paper trade created. Approval required.") == 1
    assert "A pending paper trade is waiting for your decision. New alerts are paused." in output


def test_the_loop_does_not_check_while_the_market_is_closed(world, monkeypatch, capsys):
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-02 11:00"))  # Saturday

    monitor.run_monitor(max_checks=2)

    assert world["downloads"] == 0
    assert capsys.readouterr().out.count("The market is closed. Waiting for the next check.") == 2


def test_the_loop_checks_outside_market_hours_when_told_to(world, monkeypatch):
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-02 11:00"))
    monitor.config.MARKET_HOURS_ONLY = False

    monitor.run_monitor(max_checks=1)

    assert world["downloads"] == 1


def test_a_failed_check_is_logged_and_the_loop_carries_on(world, monkeypatch, capsys):
    world["prices"] = RuntimeError("Could not download data for SPY from Yahoo Finance.")

    monitor.run_monitor(max_checks=3)

    assert world["downloads"] == 3  # it kept trying
    assert capsys.readouterr().out.count("This check failed: Could not download data for SPY") == 3
    log_lines = (world["logs"] / "errors.log").read_text().splitlines()
    assert len(log_lines) == 3
    assert "monitor.run_monitor | Monitor check failed" in log_lines[0]


def test_too_little_history_is_a_failed_check_not_a_crash(world):
    world["prices"] = make_prices([10, 11])

    monitor.run_monitor(max_checks=1)

    assert pending_trade.pending_trade_exists() is False
    assert "Monitor check failed" in (world["logs"] / "errors.log").read_text()


def test_a_damaged_notes_file_is_treated_as_empty(world):
    world["pending"].mkdir()
    (world["pending"] / "monitor_state.json").write_text("not json at all")

    assert monitor.load_state() == {"last_logged_row": "", "last_handled_signal": ""}
    assert monitor.check_once() == "pending_created"
