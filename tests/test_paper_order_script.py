"""Tests for src/test_paper_order.py, the script that creates one test trade.

The broker check and the price download are replaced, so nothing here talks
to Alpaca or the internet.
"""

import csv

import pytest

from src import pending_trade
from src import test_paper_order as script

ALLOWED = {"allowed": True, "reason": "The trade passed every risk check."}


@pytest.fixture
def world(monkeypatch, tmp_path):
    state = {"check": ALLOWED, "checks": [], "logs": tmp_path / "logs"}

    def fake_check(symbol, side, quantity, price):
        state["checks"].append((symbol, side, quantity, price))
        return state["check"]

    monkeypatch.setattr(script, "check_trade_with_live_account", fake_check)
    monkeypatch.setattr(script, "get_recent_price", lambda symbol: 500.0)
    monkeypatch.setattr(script.config, "LOGS_DIR", state["logs"])
    monkeypatch.setattr(script.config, "PENDING_DIR", tmp_path / "pending")
    return state


def test_an_allowed_test_trade_becomes_a_pending_trade_not_an_order(world, capsys):
    assert script.run_paper_order_test() == "pending_created"

    assert world["checks"] == [("SPY", "BUY", 1, 500.0)]
    pending = pending_trade.load_pending_trade()
    assert (pending["symbol"], pending["side"], pending["quantity"], pending["price"]) == ("SPY", "BUY", 1, 500.0)
    assert pending["status"] == "PENDING_APPROVAL"
    output = capsys.readouterr().out
    assert "Approval required. Nothing has been ordered." in output
    assert "python src/approve_trade.py APPROVE" in output
    assert not (world["logs"] / "trades.csv").exists()


def test_the_script_cannot_send_an_order_itself():
    assert not hasattr(script, "submit_paper_order")


def test_a_blocked_test_trade_is_logged_and_nothing_is_saved(world, capsys):
    world["check"] = {"allowed": False, "reason": "The position would be too large."}

    assert script.run_paper_order_test() == "blocked"

    assert pending_trade.pending_trade_exists() is False
    assert "BLOCKED by the risk manager. Nothing was saved or sent." in capsys.readouterr().out
    with open(world["logs"] / "blocked_trades.csv", newline="") as file:
        [row] = list(csv.DictReader(file))
    assert row["reason"] == "The position would be too large."


def test_nothing_is_saved_when_the_account_cannot_be_read(world):
    world["check"] = None

    assert script.run_paper_order_test() == "failed"
    assert pending_trade.pending_trade_exists() is False
    assert "could not be read" in (world["logs"] / "errors.log").read_text()


def test_it_does_not_replace_a_trade_that_is_already_waiting(world, capsys):
    script.run_paper_order_test()
    first = pending_trade.load_pending_trade()

    assert script.run_paper_order_test() == "failed"

    assert pending_trade.load_pending_trade() == first
    assert "A pending trade is already waiting." in capsys.readouterr().out
    assert len(world["checks"]) == 1


def test_a_missing_price_means_nothing_is_saved(world, monkeypatch):
    def no_price(symbol):
        raise ValueError("No data was downloaded for 'SPY'")

    monkeypatch.setattr(script, "get_recent_price", no_price)

    assert script.run_paper_order_test() == "failed"
    assert pending_trade.pending_trade_exists() is False
    assert world["checks"] == []


def test_the_script_only_ever_plans_one_tiny_buy():
    assert (script.TEST_SYMBOL, script.TEST_QUANTITY, script.TEST_SIDE) == ("SPY", 1, "BUY")
