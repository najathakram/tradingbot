"""Tests for the four log files written by src/logger.py."""

import csv
from datetime import datetime

import pytest

from src import logger


@pytest.fixture(autouse=True)
def temporary_logs(monkeypatch, tmp_path):
    """Send every log to a temporary folder that does not exist yet."""
    logs_dir = tmp_path / "logs"
    monkeypatch.setattr(logger.config, "LOGS_DIR", logs_dir)
    return logs_dir


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def assert_is_a_recent_timestamp(text):
    logged_at = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    assert abs((datetime.now() - logged_at).total_seconds()) < 60


def test_log_signal_creates_the_folder_the_file_and_the_header(temporary_logs):
    assert not temporary_logs.exists()

    path = logger.log_signal("SPY", "BUY", 512.3, notes="short crossed above long")

    assert path == temporary_logs / "signals.csv"
    lines = path.read_text().splitlines()
    assert lines[0] == "timestamp,symbol,event_type,signal,price,notes"
    [row] = read_rows(path)
    assert_is_a_recent_timestamp(row["timestamp"])
    assert row["symbol"] == "SPY"
    assert row["event_type"] == "signal"
    assert row["signal"] == "BUY"
    assert row["price"] == "512.3"
    assert row["notes"] == "short crossed above long"


def test_log_trade_writes_every_field(temporary_logs):
    path = logger.log_trade("SPY", "BUY", 1, 512.3, status="submitted", notes="paper order abc")

    assert path == temporary_logs / "trades.csv"
    assert path.read_text().splitlines()[0] == "timestamp,symbol,event_type,side,quantity,price,status,notes"
    [row] = read_rows(path)
    assert_is_a_recent_timestamp(row["timestamp"])
    assert (row["symbol"], row["event_type"], row["side"]) == ("SPY", "trade", "BUY")
    assert (row["quantity"], row["price"], row["status"]) == ("1", "512.3", "submitted")
    assert row["notes"] == "paper order abc"


def test_log_blocked_trade_writes_the_reason(temporary_logs):
    path = logger.log_blocked_trade("SPY", "BUY", 100, 512.3, reason="The position would be too large.")

    assert path == temporary_logs / "blocked_trades.csv"
    assert path.read_text().splitlines()[0] == "timestamp,symbol,event_type,side,quantity,price,status,reason"
    [row] = read_rows(path)
    assert (row["event_type"], row["status"]) == ("blocked_trade", "blocked")
    assert (row["side"], row["quantity"], row["price"]) == ("BUY", "100", "512.3")
    assert row["reason"] == "The position would be too large."


def test_log_error_writes_one_line_per_error(temporary_logs):
    logger.log_error("Could not reach the broker", location="broker.get_account_info")
    path = logger.log_error("Line one\nLine two")

    assert path == temporary_logs / "errors.log"
    first, second = path.read_text().splitlines()
    assert_is_a_recent_timestamp(first[:19])
    assert first[19:] == " | error | broker.get_account_info | Could not reach the broker"
    assert second.endswith(" | error | unknown | Line one Line two")


def test_rows_are_added_and_the_header_is_written_only_once(temporary_logs):
    logger.log_signal("SPY", "BUY", 1)
    logger.log_signal("SPY", "HOLD", 2)
    logger.log_signal("AAPL", "SELL", 3)

    lines = (temporary_logs / "signals.csv").read_text().splitlines()
    assert len(lines) == 4
    assert sum(1 for line in lines if line.startswith("timestamp,")) == 1
    assert [row["signal"] for row in read_rows(temporary_logs / "signals.csv")] == ["BUY", "HOLD", "SELL"]


def test_commas_quotes_and_new_lines_in_notes_do_not_break_the_file(temporary_logs):
    tricky = 'said "wait", then\nwent on'

    logger.log_trade("SPY", "BUY", 1, 10, status="submitted", notes=tricky)
    logger.log_trade("SPY", "SELL", 1, 11, status="submitted")

    rows = read_rows(temporary_logs / "trades.csv")
    assert len(rows) == 2
    assert rows[0]["notes"] == tricky
    assert rows[1]["side"] == "SELL"


def test_api_keys_are_never_written_to_any_log(temporary_logs, monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "PKTESTKEY1234567890")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")
    leaky = "request failed with key PKTESTKEY1234567890 and secret verysecretvalue987654321"

    logger.log_signal("SPY", "BUY", 1, notes=leaky)
    logger.log_trade("SPY", "BUY", 1, 1, status="failed", notes=leaky)
    logger.log_blocked_trade("SPY", "BUY", 1, 1, reason=leaky)
    logger.log_error(leaky, location="PKTESTKEY1234567890")

    for path in temporary_logs.iterdir():
        text = path.read_text()
        assert "PKTESTKEY1234567890" not in text, path.name
        assert "verysecretvalue987654321" not in text, path.name
        assert "[hidden]" in text, path.name


def test_placeholder_keys_do_not_hide_ordinary_words(temporary_logs, monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "key")  # too short to be a real key

    logger.log_error("the key was missing")

    assert "the key was missing" in (temporary_logs / "errors.log").read_text()


def test_count_trades_today(temporary_logs):
    assert logger.count_trades_today() == 0  # no file yet

    logger.log_trade("SPY", "BUY", 1, 10, status="submitted")
    logger.log_trade("SPY", "SELL", 1, 11, status="failed")
    # A row from an earlier day must not be counted.
    with open(temporary_logs / "trades.csv", "a", newline="") as file:
        file.write("2020-01-02 10:00:00,SPY,trade,BUY,1,10,submitted,old\n")

    assert logger.count_trades_today() == 2


@pytest.mark.parametrize(
    "stored_key, shown_in_error",
    [
        (" verysecretvalue987654321", "verysecretvalue987654321"),  # copied with a space in front
        ("verysecretvalue987654321\n", "verysecretvalue987654321\\n"),  # the line break shown as \n
        ("very\tsecretvalue987654321", "very\\tsecretvalue987654321"),  # a tab shown as \t
    ],
)
def test_keys_are_hidden_in_every_form_an_error_can_show_them(temporary_logs, monkeypatch, stored_key, shown_in_error):
    monkeypatch.setenv("ALPACA_SECRET_KEY", stored_key)

    logger.log_error(f"Invalid header value: '{shown_in_error}'")

    text = (temporary_logs / "errors.log").read_text()
    assert "secretvalue" not in text
    assert "[hidden]" in text
    assert "secretvalue" not in logger.hide_secrets(f"value {shown_in_error} here")


def test_count_trades_today_reads_a_file_saved_by_a_spreadsheet_program(temporary_logs):
    logger.log_trade("SPY", "BUY", 1, 10, status="submitted")
    path = temporary_logs / "trades.csv"
    # Spreadsheet programs can add a hidden marker at the start of the file.
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())

    assert logger.count_trades_today() == 1


def test_count_trades_today_refuses_to_guess_when_the_header_is_wrong(temporary_logs):
    temporary_logs.mkdir()
    (temporary_logs / "trades.csv").write_text("2024-01-02 09:30:00,SPY,trade,BUY,1,10,submitted,\n")

    with pytest.raises(ValueError, match="does not start with the expected column names"):
        logger.count_trades_today()


def test_count_trades_today_refuses_to_guess_when_a_date_was_changed(temporary_logs):
    logger.log_trade("SPY", "BUY", 1, 10, status="submitted")
    with open(temporary_logs / "trades.csv", "a", newline="") as file:
        file.write("30/11/2026 09:30,SPY,trade,BUY,1,10,submitted,edited in a spreadsheet\n")

    with pytest.raises(ValueError, match="Line 3 .* has the date '30/11/2026 09:30'"):
        logger.count_trades_today()
