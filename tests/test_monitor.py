"""Tests for src/monitor.py.

The price download and the broker are replaced, so nothing here uses the
internet or Alpaca. The most important tests check that the monitor only
ever writes proposals and has no way to place an order.
"""

import csv
import json

import pandas as pd
import pytest

from src import monitor, pending_trade


def make_prices(closes, last_day="2024-03-01"):
    """Daily prices ending on last_day, with only the columns that matter."""
    dates = pd.bdate_range(end=last_day, periods=len(closes), name="Date")
    closes = [float(value) for value in closes]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": 1000}, index=dates)


# With 2-day and 3-day averages, these prices end on a BUY, a SELL or a HOLD.
ENDS_ON_BUY = [10, 9, 8, 7, 10]
ENDS_ON_SELL = [10, 9, 8, 7, 10, 12, 14, 13, 9]
ENDS_ON_HOLD = [10, 9, 8, 7, 10, 12]


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A fake paper account worth $10,000, and prices the test can choose."""
    state = {
        "prices": {"SPY": make_prices(ENDS_ON_BUY)},
        "account": {"portfolio_value": 10000.0},
        "positions": {},
        "downloads": [],
        "pending": tmp_path / "pending",
        "logs": tmp_path / "logs",
    }

    def fake_download(symbol, start_date, end_date):
        state["downloads"].append(symbol)
        if symbol not in state["prices"]:
            raise ValueError(f"No data was downloaded for '{symbol}'")
        return state["prices"][symbol]

    monkeypatch.setattr(monitor, "download_market_data", fake_download)
    monkeypatch.setattr(monitor, "get_account_info", lambda: state["account"])
    monkeypatch.setattr(monitor, "get_positions", lambda: state["positions"])
    # The market day of the last price row is long over.
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-04 10:00", tz="America/New_York"))
    monkeypatch.setattr(monitor.config, "SYMBOLS", ["SPY"])
    monkeypatch.setattr(monitor.config, "SHORT_WINDOW", 2)
    monkeypatch.setattr(monitor.config, "LONG_WINDOW", 3)
    monkeypatch.setattr(monitor.config, "MAX_POSITION_PCT", 0.10)
    monkeypatch.setattr(monitor.config, "MAX_DAILY_TRADES", 3)
    monkeypatch.setattr(monitor.config, "PENDING_TRADE_HOURS", 24)
    monkeypatch.setattr(monitor.config, "PENDING_DIR", state["pending"])
    monkeypatch.setattr(monitor.config, "LOGS_DIR", state["logs"])
    return state


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


# --- The monitor can never place an order ---


def test_the_monitor_has_no_way_to_place_an_order():
    # It does not import the function that sends orders, under any name.
    assert not hasattr(monitor, "submit_paper_order")
    source = (monitor.config.PROJECT_ROOT / "src" / "monitor.py").read_text()
    assert "submit_paper_order" not in source
    assert "submit_order" not in source
    assert "TradingClient" not in source


def test_a_buy_signal_becomes_a_proposal_not_an_order(world, capsys):
    outcomes = monitor.check_watchlist()

    assert outcomes == {"SPY": "proposed"}
    [proposal] = pending_trade.load_trades()
    assert proposal["status"] == "pending"
    assert (proposal["symbol"], proposal["side"]) == ("SPY", "BUY")
    # 10% of $10,000 is $1,000, which is 100 shares at $10. The test-order
    # limit of 10 shares is lower, so 10 are proposed.
    assert proposal["quantity"] == 10
    assert proposal["estimated_price"] == 10.0
    assert proposal["signal_date"] == "2024-03-01"
    assert "2-day average closed above the 3-day average on 2024-03-01" in proposal["reason"]
    output = capsys.readouterr().out
    assert "Nothing has been ordered." in output
    assert "python -m src.approve_trade" in output
    # No paper trade was logged, because none was made.
    assert not (world["logs"] / "trades.csv").exists()


def test_the_signal_is_logged(world):
    monitor.check_watchlist()

    [row] = read_rows(world["logs"] / "signals.csv")
    assert (row["symbol"], row["signal"], row["price"]) == ("SPY", "BUY", "10.0")
    assert row["notes"] == "monitor, daily close of 2024-03-01"


def test_checking_again_does_not_repeat_the_log_or_the_proposal(world, capsys):
    first = monitor.check_watchlist()
    second = monitor.check_watchlist()
    third = monitor.check_watchlist()

    assert (first["SPY"], second["SPY"], third["SPY"]) == ("proposed", "already_handled", "already_handled")
    assert len(pending_trade.load_trades()) == 1
    assert len(read_rows(world["logs"] / "signals.csv")) == 1
    assert "already dealt with on an earlier check" in capsys.readouterr().out


def test_a_new_day_is_logged_again(world):
    monitor.check_watchlist()
    world["prices"]["SPY"] = make_prices(ENDS_ON_HOLD, last_day="2024-03-04")
    monitor._now_new_york = lambda: pd.Timestamp("2024-03-05 10:00", tz="America/New_York")

    monitor.check_watchlist()

    rows = read_rows(world["logs"] / "signals.csv")
    assert [(row["signal"], row["notes"][-10:]) for row in rows] == [("BUY", "2024-03-01"), ("HOLD", "2024-03-04")]


@pytest.mark.parametrize("closes, signal", [(ENDS_ON_HOLD, "HOLD"), (ENDS_ON_SELL, "SELL")])
def test_hold_and_sell_signals_are_logged_but_nothing_is_proposed(world, capsys, closes, signal):
    world["prices"]["SPY"] = make_prices(closes)

    assert monitor.check_watchlist() == {"SPY": signal}

    assert pending_trade.load_trades() == []
    assert read_rows(world["logs"] / "signals.csv")[0]["signal"] == signal
    if signal == "SELL":
        assert "only proposes BUY trades" in capsys.readouterr().out


# --- The risk manager is never bypassed ---


def test_the_risk_manager_is_asked_before_a_proposal_is_written(world, monkeypatch):
    asked = []

    def spy_on_risk_manager(trade, **facts):
        asked.append((dict(trade), facts))
        return {"allowed": True, "reason": "ok"}

    monkeypatch.setattr(monitor, "is_trade_allowed", spy_on_risk_manager)
    world["positions"] = {"SPY": 4.0}

    monitor.check_watchlist()

    [(trade, facts)] = asked
    assert trade == {"symbol": "SPY", "side": "BUY", "price": 10.0, "quantity": 10}
    assert facts == {
        "account_value": 10000.0,
        "current_positions": {"SPY": 4.0},
        "trades_today": 0,
        "max_daily_trades": 3,
        "max_position_percent": 0.10,
    }


def test_a_blocked_buy_writes_no_proposal_and_logs_the_reason(world, capsys):
    # 100 shares are held already, which is exactly the 10% limit.
    world["positions"] = {"SPY": 100.0}

    assert monitor.check_watchlist() == {"SPY": "blocked"}

    assert pending_trade.load_trades() == []
    [row] = read_rows(world["logs"] / "blocked_trades.csv")
    assert (row["symbol"], row["side"], row["quantity"]) == ("SPY", "BUY", "1")
    assert "more than the limit of $1,000.00" in row["reason"]
    assert "the risk manager blocked the trade" in capsys.readouterr().out
    # The same block is not logged again on the next check.
    assert monitor.check_watchlist() == {"SPY": "already_handled"}
    assert len(read_rows(world["logs"] / "blocked_trades.csv")) == 1


def test_shares_already_held_reduce_the_proposed_quantity(world):
    world["positions"] = {"SPY": 95.0}

    monitor.check_watchlist()

    # 100 allowed in total, 95 held, so only 5 more.
    assert pending_trade.load_trades()[0]["quantity"] == 5


def test_the_daily_trade_limit_blocks_a_proposal(world):
    world["logs"].mkdir()
    today = pd.Timestamp.now().strftime("%Y-%m-%d")
    rows = "".join(f"{today} 09:0{n}:00,SPY,trade,BUY,1,10,submitted,\n" for n in range(3))
    (world["logs"] / "trades.csv").write_text("timestamp,symbol,event_type,side,quantity,price,status,notes\n" + rows)

    assert monitor.check_watchlist() == {"SPY": "blocked"}
    assert "daily limit of 3 trades" in read_rows(world["logs"] / "blocked_trades.csv")[0]["reason"]


# --- When things go wrong ---


@pytest.mark.parametrize("missing", ["account", "positions"])
def test_no_proposal_when_the_account_cannot_be_read(world, capsys, missing):
    world[missing] = None

    assert monitor.check_watchlist() == {"SPY": "try_again"}

    assert pending_trade.load_trades() == []
    assert "will try again at the next check" in capsys.readouterr().out
    # Once the account can be read, the same signal is still proposed.
    world["account"] = {"portfolio_value": 10000.0}
    world["positions"] = {}
    assert monitor.check_watchlist() == {"SPY": "proposed"}


def test_one_bad_stock_does_not_stop_the_others(world, capsys):
    monitor.config.SYMBOLS = ["NOPE", "SPY"]

    outcomes = monitor.check_watchlist()

    assert outcomes == {"NOPE": "error", "SPY": "proposed"}
    assert "NOPE: could not be checked. No data was downloaded for 'NOPE'" in capsys.readouterr().out
    assert "NOPE could not be checked" in (world["logs"] / "errors.log").read_text()


def test_too_little_history_is_reported_not_raised(world):
    world["prices"]["SPY"] = make_prices([10, 11])

    assert monitor.check_watchlist() == {"SPY": "error"}
    assert pending_trade.load_trades() == []


def test_a_damaged_notes_file_is_treated_as_empty(world):
    world["pending"].mkdir()
    (world["pending"] / "monitor_state.json").write_text("not json at all")

    assert monitor.check_watchlist() == {"SPY": "proposed"}
    assert json.loads((world["pending"] / "monitor_state.json").read_text()) == {
        "signal_logged": {"SPY": "2024-03-01"},
        "buy_handled": {"SPY": "2024-03-01"},
    }


# --- Unfinished trading days ---


def test_todays_unfinished_row_is_ignored_while_the_market_is_open(world, monkeypatch):
    # The last row is today, and it is 11:00 in New York: the day is not over.
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp("2024-03-01 11:00", tz="America/New_York"))

    latest = monitor.latest_signal("SPY")

    # Without today's row the prices end one day earlier, on a HOLD.
    assert latest["date"] == "2024-02-29"
    assert latest["signal"] == "HOLD"


@pytest.mark.parametrize("clock", ["2024-03-01 16:15", "2024-03-01 20:00", "2024-03-02 09:00"])
def test_the_last_row_counts_once_the_market_day_is_over(world, monkeypatch, clock):
    monkeypatch.setattr(monitor, "_now_new_york", lambda: pd.Timestamp(clock, tz="America/New_York"))

    assert monitor.latest_signal("SPY") == {"signal": "BUY", "price": 10.0, "date": "2024-03-01"}


# --- Running it ---


def test_run_once_checks_one_time_and_stops(world, capsys):
    monitor.run_monitor(run_once=True)

    assert world["downloads"] == ["SPY"]
    assert "It never places an order." in capsys.readouterr().out


def test_the_loop_waits_between_checks_and_stops_on_ctrl_c(world, monkeypatch, capsys):
    waits = []

    def fake_sleep(seconds):
        waits.append(seconds)
        if len(waits) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(monitor.time, "sleep", fake_sleep)
    monkeypatch.setattr(monitor.config, "CHECK_INTERVAL_MINUTES", 15)

    monitor.run_monitor()

    assert waits == [900, 900, 900]
    assert len(world["downloads"]) == 3
    assert "Monitor stopped." in capsys.readouterr().out
    assert len(pending_trade.load_trades()) == 1  # still only one proposal


def test_an_empty_watchlist_is_explained(world, capsys):
    monitor.config.SYMBOLS = []

    assert monitor.main(["--once"]) == 1
    assert "The watchlist is empty" in capsys.readouterr().out
