"""Tests for src/pending_trade.py."""

import json
from datetime import datetime, timedelta

import pytest

from src import pending_trade

ALLOWED = {"allowed": True, "reason": "The trade passed every risk check."}
TRADE = {"symbol": "SPY", "signal": "BUY", "side": "BUY", "quantity": 3, "price": 500.126}


@pytest.fixture(autouse=True)
def temporary_folders(monkeypatch, tmp_path):
    """Use a temporary pending/ folder that does not exist yet."""
    monkeypatch.setattr(pending_trade.config, "PENDING_DIR", tmp_path / "pending")
    monkeypatch.setattr(pending_trade.config, "PENDING_TRADE_HOURS", 24)
    return tmp_path / "pending"


def test_create_makes_the_folder_and_the_file(temporary_folders):
    assert not temporary_folders.exists()
    assert pending_trade.pending_trade_exists() is False

    pending = pending_trade.create_pending_trade(TRADE, ALLOWED)

    path = temporary_folders / "pending_trade.json"
    assert path.exists()
    assert pending_trade.pending_trade_exists() is True
    assert json.loads(path.read_text()) == pending


def test_the_file_holds_every_required_field():
    pending = pending_trade.create_pending_trade(TRADE, ALLOWED)

    for field in ["timestamp", "symbol", "signal", "side", "quantity", "price", "risk_allowed", "risk_reason", "status"]:
        assert field in pending, field
    assert pending["symbol"] == "SPY"
    assert pending["signal"] == "BUY"
    assert pending["side"] == "BUY"
    assert pending["quantity"] == 3
    assert pending["price"] == 500.13
    assert pending["risk_allowed"] is True
    assert pending["risk_reason"] == "The trade passed every risk check."
    datetime.strptime(pending["timestamp"], "%Y-%m-%d %H:%M:%S")


def test_the_status_starts_as_pending_approval():
    assert pending_trade.create_pending_trade(TRADE, ALLOWED)["status"] == "PENDING_APPROVAL"


@pytest.mark.parametrize(
    "risk_result",
    [{"allowed": False, "reason": "too big"}, {"reason": "no verdict"}, {"allowed": "yes"}, None, "allowed"],
)
def test_a_trade_the_risk_manager_did_not_allow_cannot_be_saved(risk_result):
    with pytest.raises(ValueError, match="did not allow"):
        pending_trade.create_pending_trade(TRADE, risk_result)
    assert pending_trade.pending_trade_exists() is False


def test_only_one_pending_trade_at_a_time():
    first = pending_trade.create_pending_trade(TRADE, ALLOWED)

    with pytest.raises(ValueError, match="A pending trade already exists"):
        pending_trade.create_pending_trade({**TRADE, "quantity": 9}, ALLOWED)

    assert pending_trade.load_pending_trade() == first  # the first one is untouched


def test_load_returns_none_when_there_is_nothing():
    assert pending_trade.load_pending_trade() is None


def test_load_returns_what_was_saved():
    saved = pending_trade.create_pending_trade(TRADE, ALLOWED)

    assert pending_trade.load_pending_trade() == saved


def test_update_status_changes_only_the_status():
    pending_trade.create_pending_trade(TRADE, ALLOWED)

    updated = pending_trade.update_pending_trade_status("APPROVED")

    assert updated["status"] == "APPROVED"
    assert pending_trade.load_pending_trade()["status"] == "APPROVED"
    assert (updated["symbol"], updated["quantity"], updated["price"]) == ("SPY", 3, 500.13)


@pytest.mark.parametrize("status", ["approved", "DONE", "", None])
def test_update_status_refuses_unknown_statuses(status):
    pending_trade.create_pending_trade(TRADE, ALLOWED)

    with pytest.raises(ValueError, match="is not a status"):
        pending_trade.update_pending_trade_status(status)
    assert pending_trade.load_pending_trade()["status"] == "PENDING_APPROVAL"


def test_update_status_needs_a_pending_trade():
    with pytest.raises(ValueError, match="There is no pending trade"):
        pending_trade.update_pending_trade_status("REJECTED")


def test_clear_removes_the_file():
    pending_trade.create_pending_trade(TRADE, ALLOWED)

    assert pending_trade.clear_pending_trade() is True
    assert pending_trade.pending_trade_exists() is False
    assert pending_trade.load_pending_trade() is None
    assert pending_trade.clear_pending_trade() is False  # nothing left to clear


@pytest.mark.parametrize(
    "content",
    ["{ this is not json", '{"symbol": "SPY"}', '{"timestamp": "x", "symbol": "SPY", "side": "BUY", "quantity": 1, "price": 1, "status": "MAGIC"}', "[]"],
)
def test_a_damaged_file_is_reported_not_trusted(temporary_folders, content):
    temporary_folders.mkdir()
    (temporary_folders / "pending_trade.json").write_text(content)

    assert pending_trade.pending_trade_exists() is True
    with pytest.raises(ValueError, match="cannot be read as a pending trade"):
        pending_trade.load_pending_trade()
    # It can still be cleared.
    assert pending_trade.clear_pending_trade() is True


def test_a_pending_trade_expires():
    pending = pending_trade.create_pending_trade(TRADE, ALLOWED)
    assert pending_trade.is_expired(pending) is False

    pending["timestamp"] = (datetime.now() - timedelta(hours=25)).strftime(pending_trade.TIME_FORMAT)
    assert pending_trade.is_expired(pending) is True

    pending["timestamp"] = "not a time"
    assert pending_trade.is_expired(pending) is True


def test_describe_shows_the_important_facts():
    text = pending_trade.describe_pending_trade(pending_trade.create_pending_trade(TRADE, ALLOWED))

    assert "BUY 3 share(s) of SPY" in text
    assert "about $500.13 a share (about $1,500.39 in total)" in text
    assert "PENDING_APPROVAL" in text


def test_no_key_can_be_saved_in_the_file(temporary_folders, monkeypatch):
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")

    pending_trade.create_pending_trade(TRADE, {"allowed": True, "reason": "leak verysecretvalue987654321"})

    assert "verysecretvalue987654321" not in (temporary_folders / "pending_trade.json").read_text()


def test_this_file_cannot_send_orders():
    source = (pending_trade.config.PROJECT_ROOT / "src" / "pending_trade.py").read_text()

    # It does not import the broker or the Alpaca library, and calls nothing
    # that sends an order.
    for forbidden in ["from src.broker", "import src.broker", "import alpaca", "from alpaca", "submit_paper_order("]:
        assert forbidden not in source, forbidden
    assert not hasattr(pending_trade, "submit_paper_order")
