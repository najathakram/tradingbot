"""Tests for src/approve_trade.py.

The broker, the price download and the keyboard are all replaced. The most
important tests check that a paper order is sent only when the exact word
APPROVE is typed, and never when the risk manager says no.
"""

import csv
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from src import approve_trade, pending_trade


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A fake paper account worth $10,000, SPY at $10, and a scripted keyboard."""
    state = {
        "orders": [],  # every order that reached the (fake) broker
        "answers": [],  # what the user "types", in order
        "questions": 0,
        "account": {"portfolio_value": 10000.0},
        "positions": {},
        "price": 10.0,
        "order_ok": True,
        "pending": tmp_path / "pending",
        "logs": tmp_path / "logs",
    }

    def fake_submit(symbol, qty, side):
        state["orders"].append((symbol, qty, side))
        if not state["order_ok"]:
            return None
        return SimpleNamespace(id="order-123", status=SimpleNamespace(value="accepted"))

    def fake_input(question):
        state["questions"] += 1
        if not state["answers"]:
            raise EOFError  # nobody is at the keyboard
        return state["answers"].pop(0)

    monkeypatch.setattr(approve_trade, "submit_paper_order", fake_submit)
    monkeypatch.setattr(approve_trade, "get_account_info", lambda: state["account"])
    monkeypatch.setattr(approve_trade, "get_positions", lambda: state["positions"])
    monkeypatch.setattr(approve_trade, "get_recent_price", lambda symbol: state["price"])
    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(approve_trade.config, "PENDING_DIR", state["pending"])
    monkeypatch.setattr(approve_trade.config, "LOGS_DIR", state["logs"])
    monkeypatch.setattr(approve_trade.config, "PENDING_TRADE_HOURS", 24)
    monkeypatch.setattr(approve_trade.config, "MAX_POSITION_PCT", 0.10)
    monkeypatch.setattr(approve_trade.config, "MAX_DAILY_TRADES", 3)
    return state


def propose(symbol="SPY", quantity=5):
    return pending_trade.create_pending_trade(symbol, "BUY", quantity, 10.0, "2024-03-01", reason="BUY signal.")


def status_of(trade):
    [saved] = [t for t in pending_trade.load_trades() if t["id"] == trade["id"]]
    return saved["status"]


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


# --- Only the exact word APPROVE sends an order ---


def test_typing_approve_sends_the_paper_order(world, capsys):
    trade = propose()
    world["answers"] = ["APPROVE"]

    results = approve_trade.review_pending_trades()

    assert results == [(trade["id"], "submitted")]
    assert world["orders"] == [("SPY", 5, "BUY")]
    assert status_of(trade) == "submitted"
    [row] = read_rows(world["logs"] / "trades.csv")
    assert (row["symbol"], row["side"], row["quantity"], row["status"]) == ("SPY", "BUY", "5", "submitted")
    assert f"approved proposal {trade['id']}" in row["notes"]
    output = capsys.readouterr().out
    assert "BUY 5 share(s) of SPY" in output
    assert output.index("The risk manager allows it") < output.index("The paper order was sent")


@pytest.mark.parametrize(
    "typed",
    ["approve", "Approve", "APPROVE!", "APPROVED", "yes", "y", "YES", "ok", "1", "", "   ", "A", "APPROVE SPY", "APROVE"],
)
def test_anything_else_sends_nothing(world, typed):
    trade = propose()
    world["answers"] = [typed]

    results = approve_trade.review_pending_trades()

    assert results == [(trade["id"], "waiting")]
    assert world["orders"] == []
    assert status_of(trade) == "pending"  # still waiting for a real decision
    assert not (world["logs"] / "trades.csv").exists()


def test_lower_case_approve_explains_the_capital_letters(world, capsys):
    propose()
    world["answers"] = ["approve"]

    approve_trade.review_pending_trades()

    assert "That was not in capital letters. Nothing was sent." in capsys.readouterr().out


def test_spaces_around_the_word_are_forgiven(world):
    propose()
    world["answers"] = ["  APPROVE  "]

    approve_trade.review_pending_trades()

    assert len(world["orders"]) == 1


def test_nobody_at_the_keyboard_sends_nothing(world):
    trade = propose()
    world["answers"] = []  # input() fails, as it does without a terminal

    assert approve_trade.review_pending_trades() == [(trade["id"], "waiting")]
    assert world["orders"] == []


def test_typing_reject_discards_the_proposal(world):
    trade = propose()
    world["answers"] = ["REJECT"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "rejected")]
    assert world["orders"] == []
    assert status_of(trade) == "rejected"
    # A rejected proposal is not offered again.
    world["answers"] = ["APPROVE"]
    assert approve_trade.review_pending_trades() == []
    assert world["orders"] == []


def test_each_proposal_needs_its_own_approval(world):
    first = propose("AAA")
    second = propose("BBB")
    world["answers"] = ["APPROVE", ""]

    results = approve_trade.review_pending_trades()

    assert results == [(first["id"], "submitted"), (second["id"], "waiting")]
    assert world["orders"] == [("AAA", 5, "BUY")]
    assert world["questions"] == 2


def test_an_approved_proposal_cannot_be_approved_twice(world):
    propose()
    world["answers"] = ["APPROVE"]
    approve_trade.review_pending_trades()

    world["answers"] = ["APPROVE"]
    assert approve_trade.review_pending_trades() == []
    assert len(world["orders"]) == 1


# --- The risk manager is never bypassed ---


def test_the_risk_manager_is_asked_again_with_fresh_facts(world, monkeypatch):
    asked = []

    def spy_on_risk_manager(trade, **facts):
        asked.append((dict(trade), facts))
        return {"allowed": True, "reason": "ok"}

    monkeypatch.setattr(approve_trade, "is_trade_allowed", spy_on_risk_manager)
    propose()
    world["price"] = 12.5  # the price moved since the proposal was written
    world["positions"] = {"SPY": 2.0}
    world["answers"] = [""]

    approve_trade.review_pending_trades()

    [(trade, facts)] = asked
    assert trade == {"symbol": "SPY", "side": "BUY", "price": 12.5, "quantity": 5}
    assert facts == {
        "account_value": 10000.0,
        "current_positions": {"SPY": 2.0},
        "trades_today": 0,
        "max_daily_trades": 3,
        "max_position_percent": 0.10,
    }


def test_a_blocked_proposal_cannot_be_approved(world, capsys):
    trade = propose()
    world["positions"] = {"SPY": 100.0}  # already at the 10% limit
    world["answers"] = ["APPROVE"]  # even if the user would type it

    assert approve_trade.review_pending_trades() == [(trade["id"], "blocked")]

    assert world["orders"] == []
    assert world["questions"] == 0  # the question is never even asked
    assert status_of(trade) == "blocked"
    assert "BLOCKED by the risk manager. It cannot be approved." in capsys.readouterr().out
    [row] = read_rows(world["logs"] / "blocked_trades.csv")
    assert "more than the limit of $1,000.00" in row["reason"]


def test_a_price_rise_since_the_proposal_can_block_it(world):
    trade = propose(quantity=10)  # $100 when proposed
    world["price"] = 150.0  # now 10 shares would be $1,500, over the $1,000 limit
    world["answers"] = ["APPROVE"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "blocked")]
    assert world["orders"] == []


def test_the_daily_trade_limit_applies_to_approvals(world):
    trades = [propose(symbol) for symbol in ["AAA", "BBB", "CCC", "DDD"]]
    world["answers"] = ["APPROVE"] * 4

    results = approve_trade.review_pending_trades()

    assert [outcome for _, outcome in results] == ["submitted", "submitted", "submitted", "blocked"]
    assert len(world["orders"]) == 3
    assert status_of(trades[3]) == "blocked"


def test_a_proposal_edited_by_hand_is_still_checked(world):
    trade = propose()
    trade["quantity"] = 5000  # someone edited the file to a huge order
    pending_trade.save_trade(trade)
    world["answers"] = ["APPROVE"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "blocked")]
    assert world["orders"] == []


# --- Expiry and failures ---


def test_an_expired_proposal_cannot_be_approved(world, capsys):
    trade = propose()
    trade["expires_at"] = (datetime.now() - timedelta(minutes=1)).strftime(pending_trade.TIME_FORMAT)
    pending_trade.save_trade(trade)
    world["answers"] = ["APPROVE"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "expired")]

    assert world["orders"] == []
    assert world["questions"] == 0
    assert status_of(trade) == "expired"
    assert "has EXPIRED" in capsys.readouterr().out


@pytest.mark.parametrize("missing", ["account", "positions"])
def test_nothing_is_decided_when_the_account_cannot_be_read(world, missing):
    first = propose("AAA")
    propose("BBB")
    world[missing] = None
    world["answers"] = ["APPROVE", "APPROVE"]

    results = approve_trade.review_pending_trades()

    # It stops at the first one, and both stay waiting.
    assert results == [(first["id"], "unchecked")]
    assert world["orders"] == []
    assert world["questions"] == 0
    assert [t["status"] for t in pending_trade.load_trades()] == ["pending", "pending"]


def test_a_missing_price_leaves_the_proposal_waiting(world, monkeypatch):
    def no_price(symbol):
        raise ValueError("No data was downloaded for 'SPY'")

    monkeypatch.setattr(approve_trade, "get_recent_price", no_price)
    trade = propose()
    world["answers"] = ["APPROVE"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "unchecked")]
    assert world["orders"] == []
    assert status_of(trade) == "pending"


def test_an_order_the_broker_refuses_is_marked_failed(world):
    trade = propose()
    world["order_ok"] = False
    world["answers"] = ["APPROVE"]

    assert approve_trade.review_pending_trades() == [(trade["id"], "failed")]
    assert status_of(trade) == "failed"
    assert read_rows(world["logs"] / "trades.csv")[0]["status"] == "failed"


def test_no_proposals_is_explained(world, capsys):
    assert approve_trade.review_pending_trades() == []
    assert "There are no proposals waiting." in capsys.readouterr().out


def test_there_is_no_shortcut_around_typing_the_word():
    source = (approve_trade.config.PROJECT_ROOT / "src" / "approve_trade.py").read_text()

    # No command-line options at all, so nothing like --yes can exist.
    assert "argparse" not in source
    assert "sys.argv" not in source
    assert approve_trade.APPROVE_WORD == "APPROVE"
