"""Tests for src/test_paper_order.py, the script that sends one paper order.

The broker, the price download and the logs are all replaced, so nothing
here talks to Alpaca or the internet.
"""

import csv
from types import SimpleNamespace

import pytest

from src import test_paper_order as script


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A fake paper account worth $100,000 and SPY at $500 a share."""
    state = {
        "orders": [],
        "account": {"portfolio_value": 100000.0, "status": "ACTIVE"},
        "positions": {},  # the paper account holds nothing
        "order_ok": True,
    }

    def fake_submit(symbol, qty, side):
        state["orders"].append((symbol, qty, side))
        if not state["order_ok"]:
            return None
        return SimpleNamespace(id="order-123", status=SimpleNamespace(value="accepted"))

    monkeypatch.setattr(script, "get_account_info", lambda: state["account"])
    monkeypatch.setattr(script, "get_positions", lambda: state["positions"])
    monkeypatch.setattr(script, "submit_paper_order", fake_submit)
    monkeypatch.setattr(script, "get_recent_price", lambda symbol: 500.0)
    monkeypatch.setattr(script.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(script.config, "MAX_POSITION_PCT", 0.10)
    monkeypatch.setattr(script.config, "MAX_DAILY_TRADES", 3)
    state["logs"] = tmp_path / "logs"
    return state


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_an_allowed_order_is_submitted_and_logged(world, capsys):
    assert script.run_paper_order_test() == "submitted"

    assert world["orders"] == [("SPY", 1, "BUY")]
    [row] = read_rows(world["logs"] / "trades.csv")
    assert (row["symbol"], row["side"], row["quantity"], row["price"]) == ("SPY", "BUY", "1", "500.0")
    assert row["status"] == "submitted"
    assert "paper order order-123" in row["notes"]
    assert not (world["logs"] / "blocked_trades.csv").exists()
    output = capsys.readouterr().out
    # The risk manager is asked before the order is submitted.
    assert output.index("Step 3: asking the risk manager") < output.index("Step 4: submitting the paper order")


def test_a_blocked_order_is_not_submitted(world, capsys):
    # One $500 share is more than 10% of a $1,000 account.
    world["account"] = {"portfolio_value": 1000.0, "status": "ACTIVE"}

    assert script.run_paper_order_test() == "blocked"

    assert world["orders"] == []  # nothing was sent to the broker
    output = capsys.readouterr().out
    assert "BLOCKED by the risk manager. No order was sent." in output
    assert "more than the limit of $100.00" in output
    [row] = read_rows(world["logs"] / "blocked_trades.csv")
    assert (row["symbol"], row["side"], row["quantity"]) == ("SPY", "BUY", "1")
    assert "more than the limit of $100.00" in row["reason"]
    assert not (world["logs"] / "trades.csv").exists()


def test_the_daily_trade_limit_stops_a_fourth_order(world):
    results = [script.run_paper_order_test() for _ in range(4)]

    assert results == ["submitted", "submitted", "submitted", "blocked"]
    assert len(world["orders"]) == 3
    [blocked] = read_rows(world["logs"] / "blocked_trades.csv")
    assert "daily limit of 3 trades" in blocked["reason"]


def test_no_connection_means_no_order(world):
    world["account"] = None

    assert script.run_paper_order_test() == "failed"

    assert world["orders"] == []
    assert "no broker connection" in (world["logs"] / "errors.log").read_text()


def test_an_order_the_broker_refuses_is_logged_as_failed(world):
    world["order_ok"] = False

    assert script.run_paper_order_test() == "failed"

    [row] = read_rows(world["logs"] / "trades.csv")
    assert row["status"] == "failed"


def test_a_missing_price_means_no_order(world, monkeypatch):
    def no_price(symbol):
        raise ValueError("No data was downloaded for 'SPY'")

    monkeypatch.setattr(script, "get_recent_price", no_price)

    assert script.run_paper_order_test() == "failed"

    assert world["orders"] == []
    assert "No recent price for SPY" in (world["logs"] / "errors.log").read_text()


def test_the_script_only_ever_plans_one_tiny_buy():
    assert (script.TEST_SYMBOL, script.TEST_QUANTITY, script.TEST_SIDE) == ("SPY", 1, "BUY")


def test_shares_already_held_count_towards_the_limit(world, capsys):
    # 20 shares at $500 are already $10,000, exactly 10% of the account.
    # One more share would go over the limit.
    world["positions"] = {"SPY": 20.0}

    assert script.run_paper_order_test() == "blocked"

    assert world["orders"] == []
    assert "The position would be worth $10,500.00" in capsys.readouterr().out


def test_no_order_when_positions_cannot_be_read(world):
    world["positions"] = None

    assert script.run_paper_order_test() == "failed"

    assert world["orders"] == []
    assert "positions could not be read" in (world["logs"] / "errors.log").read_text()


def test_no_order_when_the_account_value_is_unknown(world):
    world["account"] = {"portfolio_value": None, "status": "ACTIVE"}

    assert script.run_paper_order_test() == "failed"

    assert world["orders"] == []


def test_no_order_when_todays_trades_cannot_be_counted(world, capsys):
    # A trades.csv that was edited by hand and lost its header.
    world["logs"].mkdir()
    (world["logs"] / "trades.csv").write_text("30/11/2026,SPY,trade,BUY,1,500,submitted,\n")

    assert script.run_paper_order_test() == "failed"

    assert world["orders"] == []
    assert "today's trades could not be counted" in capsys.readouterr().out
