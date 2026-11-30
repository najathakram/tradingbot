"""Tests for src/pending_trade.py."""

import json
from datetime import datetime, timedelta

import pytest

from src import pending_trade


@pytest.fixture(autouse=True)
def temporary_folders(monkeypatch, tmp_path):
    """Use temporary pending/ and logs/ folders that do not exist yet."""
    monkeypatch.setattr(pending_trade.config, "PENDING_DIR", tmp_path / "pending")
    monkeypatch.setattr(pending_trade.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(pending_trade.config, "PENDING_TRADE_HOURS", 24)
    return tmp_path / "pending"


def make_proposal(symbol="SPY", quantity=3):
    return pending_trade.create_pending_trade(
        symbol, "BUY", quantity, 500.126, "2024-01-02", reason="BUY signal on 2024-01-02."
    )


def test_a_new_proposal_is_saved_as_a_readable_file(temporary_folders):
    assert not temporary_folders.exists()

    trade = make_proposal()

    path = temporary_folders / f"trade_{trade['id']}.json"
    assert path.exists()
    saved = json.loads(path.read_text())
    assert saved == trade
    assert saved["status"] == "pending"
    assert (saved["symbol"], saved["side"], saved["quantity"]) == ("SPY", "BUY", 3)
    assert saved["estimated_price"] == 500.13
    assert saved["estimated_value"] == 1500.38
    assert saved["signal_date"] == "2024-01-02"
    assert saved["reason"] == "BUY signal on 2024-01-02."
    assert trade["id"].endswith("-SPY-BUY")


def test_a_proposal_expires_after_the_configured_hours():
    trade = make_proposal()

    created = datetime.strptime(trade["created_at"], pending_trade.TIME_FORMAT)
    expires = datetime.strptime(trade["expires_at"], pending_trade.TIME_FORMAT)
    assert expires - created == timedelta(hours=24)
    assert pending_trade.is_expired(trade) is False

    trade["expires_at"] = (datetime.now() - timedelta(minutes=1)).strftime(pending_trade.TIME_FORMAT)
    assert pending_trade.is_expired(trade) is True


@pytest.mark.parametrize("bad_expiry", ["soon", "", None, "02/01/2024"])
def test_a_proposal_with_an_unreadable_expiry_counts_as_expired(bad_expiry):
    trade = make_proposal()
    trade["expires_at"] = bad_expiry

    assert pending_trade.is_expired(trade) is True


def test_load_trades_can_filter_by_status():
    first = make_proposal("AAA")
    second = make_proposal("BBB")
    pending_trade.mark_trade(second, "rejected", "You rejected it.")

    assert [trade["symbol"] for trade in pending_trade.load_trades()] == ["AAA", "BBB"]
    assert [trade["symbol"] for trade in pending_trade.load_trades(status="pending")] == ["AAA"]
    assert [trade["symbol"] for trade in pending_trade.load_trades(status="rejected")] == ["BBB"]
    assert first["status"] == "pending"


def test_load_trades_with_no_folder_gives_an_empty_list():
    assert pending_trade.load_trades() == []


def test_mark_trade_saves_the_new_status(temporary_folders):
    trade = make_proposal()

    pending_trade.mark_trade(trade, "submitted", "You approved it. Paper order abc.")

    saved = json.loads((temporary_folders / f"trade_{trade['id']}.json").read_text())
    assert saved["status"] == "submitted"
    assert saved["status_note"] == "You approved it. Paper order abc."


def test_mark_trade_refuses_an_unknown_status():
    trade = make_proposal()

    with pytest.raises(ValueError, match="is not a status"):
        pending_trade.mark_trade(trade, "done")


def test_damaged_files_are_skipped_and_reported(temporary_folders, capsys):
    good = make_proposal()
    (temporary_folders / "trade_broken.json").write_text("{ this is not json")
    (temporary_folders / "trade_incomplete.json").write_text('{"id": "x", "status": "pending"}')
    (temporary_folders / "trade_oddstatus.json").write_text(
        json.dumps({**good, "id": "oddstatus", "status": "approved-by-magic"})
    )
    # Files that are not proposals are ignored without complaint.
    (temporary_folders / "monitor_state.json").write_text("{}")
    (temporary_folders / ".gitkeep").write_text("")

    loaded = pending_trade.load_trades()

    assert [trade["id"] for trade in loaded] == [good["id"]]
    output = capsys.readouterr().out
    assert "Skipping trade_broken.json" in output
    assert "Skipping trade_incomplete.json" in output
    assert "Skipping trade_oddstatus.json" in output
    assert "monitor_state.json" not in output


def test_describe_trade_shows_the_important_facts():
    text = pending_trade.describe_trade(make_proposal())

    assert "BUY 3 share(s) of SPY" in text
    assert "$500.13 a share (about $1,500.38 in total)" in text
    assert "BUY signal on 2024-01-02." in text
    assert "Expires:" in text


def test_a_key_can_never_be_saved_in_a_proposal(temporary_folders, monkeypatch):
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")

    trade = pending_trade.create_pending_trade(
        "SPY", "BUY", 1, 500, "2024-01-02", reason="leaked verysecretvalue987654321"
    )

    text = (temporary_folders / f"trade_{trade['id']}.json").read_text()
    assert "verysecretvalue987654321" not in text
