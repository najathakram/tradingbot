"""Tests for src/approve_trade.py.

The Alpaca connection and the price download are replaced by fakes. The real
broker.submit_paper_order runs on top of the fake connection, so these tests
also prove that an order needs both the approval and the risk check.
"""

import csv
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from src import approve_trade, broker, pending_trade

ALLOWED = {"allowed": True, "reason": "The trade passed every risk check."}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A fake paper account worth $10,000 with SPY at $10."""
    state = {
        "orders": [],  # every order that reached the (fake) Alpaca
        "account_value": "10000",
        "positions": [],
        "orders_today": [],
        "price": 10.0,
        "broken": None,  # set to an exception to make Alpaca unreachable
        "submit_fails": False,
        "pending": tmp_path / "pending",
        "logs": tmp_path / "logs",
        "reports": tmp_path / "reports",
    }

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["paper"] is True

        def _check(self):
            if state["broken"]:
                raise state["broken"]

        def get_account(self):
            self._check()
            return SimpleNamespace(
                status=SimpleNamespace(value="ACTIVE"), buying_power="20000", cash="10000",
                portfolio_value=state["account_value"], currency="USD", trading_blocked=False,
            )

        def get_all_positions(self):
            self._check()
            return state["positions"]

        def get_orders(self, filter=None):
            self._check()
            is_open = getattr(filter.status, "value", "") == "open"
            return [] if is_open else state["orders_today"]

        def submit_order(self, order_data):
            self._check()
            if state["submit_fails"]:
                raise ConnectionError("the order did not go through")
            state["orders"].append((order_data.symbol, order_data.qty, order_data.side.value))
            return SimpleNamespace(id="order-123", status=SimpleNamespace(value="accepted"))

    monkeypatch.setattr(broker, "TradingClient", FakeClient)
    monkeypatch.setenv("ALPACA_API_KEY", "PKTESTKEY1234567890")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")
    monkeypatch.setenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")
    monkeypatch.setattr(approve_trade, "get_latest_price", lambda symbol: state["price"])
    # By default nobody is at the keyboard.
    monkeypatch.setattr(approve_trade.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    for name, value in {
        "PENDING_DIR": state["pending"],
        "LOGS_DIR": state["logs"],
        "REPORTS_DIR": state["reports"],
        "PENDING_TRADE_HOURS": 24,
        "MAX_POSITION_PERCENT": 0.10,
        "MAX_DAILY_TRADES": 3,
        "REQUIRE_APPROVAL": True,
    }.items():
        monkeypatch.setattr(approve_trade.config, name, value)
    return state


def make_pending(symbol="SPY", side="BUY", quantity=5, price=10.0):
    return pending_trade.create_pending_trade(
        {"symbol": symbol, "signal": side, "side": side, "quantity": quantity, "price": price}, ALLOWED
    )


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def type_at_the_keyboard(monkeypatch, text):
    """Pretend the student is at a terminal and types this."""
    monkeypatch.setattr(approve_trade.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda question: text)


# --- APPROVE ---


def test_approve_sends_the_paper_order_logs_it_clears_it_and_writes_the_summary(world, capsys):
    make_pending()

    assert approve_trade.decide("APPROVE") == "submitted"

    # The paper order was submitted.
    assert world["orders"] == [("SPY", 5, "buy")]
    # The approved trade was logged.
    [row] = read_rows(world["logs"] / "trades.csv")
    assert (row["symbol"], row["side"], row["quantity"], row["status"]) == ("SPY", "BUY", "5", "submitted")
    assert "approved by the student, paper order order-123" in row["notes"]
    # The pending trade was cleared.
    assert pending_trade.pending_trade_exists() is False
    # The summary was generated.
    summary = (world["reports"] / "daily_summary.md").read_text()
    assert "| Approved paper trades | 1 |" in summary
    output = capsys.readouterr().out
    assert "BUY 5 share(s) of SPY" in output
    assert output.index("The risk manager allows it") < output.index("Submitting a PAPER order")
    assert "The monitor will alert on new signals again." in output


def test_the_order_is_only_sent_while_the_trade_is_marked_approved(world, monkeypatch):
    make_pending()
    statuses_at_submit = []
    real_submit = broker.submit_paper_order

    def watch(symbol, qty, side, price):
        statuses_at_submit.append(pending_trade.load_pending_trade()["status"])
        return real_submit(symbol, qty, side, price)

    monkeypatch.setattr(approve_trade, "submit_paper_order", watch)

    approve_trade.decide("APPROVE")

    assert statuses_at_submit == ["APPROVED"]


# --- REJECT ---


def test_reject_sends_nothing_logs_it_clears_it_and_writes_the_summary(world, capsys):
    make_pending()

    assert approve_trade.decide("REJECT") == "rejected"

    assert world["orders"] == []
    [row] = read_rows(world["logs"] / "trades.csv")
    assert (row["symbol"], row["status"]) == ("SPY", "rejected")
    assert "rejected by the student, no order was sent" in row["notes"]
    assert pending_trade.pending_trade_exists() is False
    summary = (world["reports"] / "daily_summary.md").read_text()
    assert "| Rejected or expired trades | 1 |" in summary
    assert "| Approved paper trades | 0 |" in summary
    assert "Rejected. No order was sent." in capsys.readouterr().out


def test_reject_works_even_when_alpaca_cannot_be_reached(world):
    make_pending()
    world["broken"] = ConnectionError("network is down")

    assert approve_trade.decide("REJECT") == "rejected"
    assert pending_trade.pending_trade_exists() is False


# --- Only the exact words do anything ---


@pytest.mark.parametrize(
    "word",
    ["approve", "Approve", "APPROVED", "APPROVE!", "yes", "y", "YES", "ok", "1", "", "  ", "APROVE", "reject", "Reject", "NO"],
)
def test_any_other_word_changes_nothing(world, word):
    make_pending()

    assert approve_trade.decide(word) == "waiting"

    assert world["orders"] == []
    assert pending_trade.load_pending_trade()["status"] == "PENDING_APPROVAL"
    assert not (world["logs"] / "trades.csv").exists()


def test_lower_case_is_explained(world, capsys):
    make_pending()

    approve_trade.decide("approve")

    assert "'approve' is not in capital letters. Nothing was changed." in capsys.readouterr().out


def test_showing_the_trade_decides_nothing(world, capsys):
    make_pending()

    assert approve_trade.decide() == "waiting"

    assert world["orders"] == []
    assert pending_trade.load_pending_trade()["status"] == "PENDING_APPROVAL"
    output = capsys.readouterr().out
    assert "BUY 5 share(s) of SPY" in output
    assert "python src/approve_trade.py APPROVE" in output
    assert "python src/approve_trade.py REJECT" in output


def test_typing_approve_at_the_keyboard_works(world, monkeypatch):
    make_pending()
    type_at_the_keyboard(monkeypatch, "APPROVE")

    assert approve_trade.decide() == "submitted"
    assert len(world["orders"]) == 1


def test_pressing_enter_at_the_keyboard_leaves_it_waiting(world, monkeypatch):
    make_pending()
    type_at_the_keyboard(monkeypatch, "")

    assert approve_trade.decide() == "waiting"
    assert world["orders"] == []
    assert pending_trade.pending_trade_exists() is True


# --- The risk manager is never bypassed ---


def test_a_trade_the_risk_manager_blocks_is_not_sent(world, capsys):
    make_pending()
    world["positions"] = [SimpleNamespace(symbol="SPY", qty="100")]  # already at the 10% limit

    assert approve_trade.decide("APPROVE") == "blocked"

    assert world["orders"] == []
    assert pending_trade.pending_trade_exists() is False
    assert "BLOCKED by the risk manager. Nothing was sent." in capsys.readouterr().out
    assert "more than the limit of $1,000.00" in read_rows(world["logs"] / "blocked_trades.csv")[0]["reason"]
    assert "| Blocked trades | 1 |" in (world["reports"] / "daily_summary.md").read_text()


def test_a_price_rise_since_the_signal_can_block_it(world):
    make_pending(quantity=10)  # $100 when proposed
    world["price"] = 150.0  # now 10 shares would be $1,500, over the $1,000 limit

    assert approve_trade.decide("APPROVE") == "blocked"
    assert world["orders"] == []


def test_the_daily_order_limit_applies(world):
    make_pending()
    world["orders_today"] = ["an order"] * 3

    assert approve_trade.decide("APPROVE") == "blocked"
    assert world["orders"] == []


def test_a_pending_file_edited_to_a_huge_order_is_not_sent(world):
    pending = make_pending()
    pending["quantity"] = 5000
    pending_trade._save(pending)

    assert approve_trade.decide("APPROVE") == "blocked"
    assert world["orders"] == []


def test_nothing_is_sent_when_alpaca_cannot_be_reached(world, capsys):
    make_pending()
    world["broken"] = ConnectionError("network is down")

    assert approve_trade.decide("APPROVE") == "unchecked"

    assert world["orders"] == []
    assert pending_trade.load_pending_trade()["status"] == "PENDING_APPROVAL"  # still waiting
    assert "nothing was sent. The trade is still pending." in capsys.readouterr().out


def test_nothing_is_sent_without_a_fresh_price(world, monkeypatch):
    make_pending()

    def no_price(symbol):
        raise ValueError("No data was downloaded for 'SPY'")

    monkeypatch.setattr(approve_trade, "get_latest_price", no_price)

    assert approve_trade.decide("APPROVE") == "unchecked"
    assert world["orders"] == []
    assert pending_trade.pending_trade_exists() is True


# --- Things that cannot be approved ---


def test_an_expired_trade_cannot_be_approved(world, capsys):
    pending = make_pending()
    pending["timestamp"] = (datetime.now() - timedelta(hours=25)).strftime(pending_trade.TIME_FORMAT)
    pending_trade._save(pending)

    assert approve_trade.decide("APPROVE") == "expired"

    assert world["orders"] == []
    assert pending_trade.pending_trade_exists() is False
    assert read_rows(world["logs"] / "trades.csv")[0]["status"] == "expired"
    assert "has EXPIRED" in capsys.readouterr().out


def test_a_trade_cannot_be_approved_twice(world):
    make_pending()
    assert approve_trade.decide("APPROVE") == "submitted"

    assert approve_trade.decide("APPROVE") == "none"
    assert len(world["orders"]) == 1


@pytest.mark.parametrize("status", ["APPROVED", "SUBMITTED", "FAILED", "REJECTED", "BLOCKED", "EXPIRED"])
def test_a_trade_that_was_already_decided_cannot_be_approved(world, capsys, status):
    make_pending()
    pending_trade.update_pending_trade_status(status)

    assert approve_trade.decide("APPROVE") == "already_decided"

    assert world["orders"] == []
    assert "cannot be approved again" in capsys.readouterr().out
    # REJECT clears the leftover file, without sending anything.
    assert approve_trade.decide("REJECT") == "cleared"
    assert pending_trade.pending_trade_exists() is False
    assert world["orders"] == []


def test_no_pending_trade_is_explained(world, capsys):
    assert approve_trade.decide("APPROVE") == "none"
    assert approve_trade.decide("REJECT") == "none"
    assert approve_trade.decide() == "none"
    assert world["orders"] == []
    assert "There is no pending trade." in capsys.readouterr().out


def test_a_damaged_pending_file_cannot_be_approved_but_can_be_cleared(world):
    world["pending"].mkdir()
    (world["pending"] / "pending_trade.json").write_text('{"status": "APPROVED", "quantity": 1')

    assert approve_trade.decide("APPROVE") == "unreadable"
    assert world["orders"] == []
    assert approve_trade.decide("REJECT") == "cleared"
    assert pending_trade.pending_trade_exists() is False


def test_an_order_alpaca_refuses_is_logged_as_failed_and_cleared(world):
    make_pending()
    world["submit_fails"] = True

    assert approve_trade.decide("APPROVE") == "failed"

    assert world["orders"] == []
    assert read_rows(world["logs"] / "trades.csv")[0]["status"] == "failed"
    assert pending_trade.pending_trade_exists() is False


def test_an_approved_sell_of_held_shares_is_sent(world):
    make_pending(side="SELL", quantity=4)
    world["positions"] = [SimpleNamespace(symbol="SPY", qty="4")]

    assert approve_trade.decide("APPROVE") == "submitted"
    assert world["orders"] == [("SPY", 4, "sell")]
