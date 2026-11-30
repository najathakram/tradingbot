"""Tests for src/daily_summary.py."""

from datetime import date, datetime

import pytest

from src import daily_summary, logger
from src.daily_summary import generate_daily_summary


@pytest.fixture(autouse=True)
def temporary_folders(monkeypatch, tmp_path):
    """Send the logs and the report to temporary folders."""
    monkeypatch.setattr(daily_summary.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(daily_summary.config, "REPORTS_DIR", tmp_path / "reports")
    return tmp_path


def log_a_busy_day():
    """Write a day's worth of example activity with the real logger."""
    logger.log_signal("SPY", "BUY", 500, notes="crossover")
    logger.log_signal("SPY", "HOLD", 501)
    logger.log_signal("AAPL", "HOLD", 200)
    logger.log_signal("AAPL", "SELL", 199)
    logger.log_signal("MSFT", "HOLD", 400)
    logger.log_trade("SPY", "BUY", 1, 500, status="submitted", notes="paper order 1")
    logger.log_trade("AAPL", "SELL", 2, 199, status="failed", notes="paper order was not accepted")
    logger.log_trade("MSFT", "BUY", 1, 400, status="rejected", notes="rejected by the student")
    logger.log_trade("MSFT", "BUY", 1, 401, status="expired", notes="expired before a decision")
    logger.log_blocked_trade("SPY", "BUY", 100, 500, reason="The position would be too large.")
    logger.log_blocked_trade("MSFT", "BUY", 50, 400, reason="The position would be too large.")
    logger.log_blocked_trade("SPY", "BUY", 1, 500, reason="The daily limit of 3 trades has been reached.")
    logger.log_error("Could not reach the broker", location="broker")


def test_counts_everything_that_was_logged_today(temporary_folders):
    log_a_busy_day()

    summary = generate_daily_summary()

    assert summary == {
        "date": date.today().isoformat(),
        "total_signals": 5,
        "buy_signals": 1,
        "sell_signals": 1,
        "hold_signals": 3,
        "total_paper_trades": 7,
        "approved_paper_trades": 2,
        "rejected_trades": 2,
        "blocked_trades": 3,
        "errors": 1,
        "report_path": temporary_folders / "reports" / "daily_summary.md",
    }


def test_writes_a_markdown_report(temporary_folders):
    log_a_busy_day()

    report = generate_daily_summary()["report_path"].read_text()

    assert report.startswith(f"# Daily Summary for {date.today().isoformat()}\n")
    assert "| Total signals | 5 |" in report
    assert "| BUY signals | 1 |" in report
    assert "| SELL signals | 1 |" in report
    assert "| HOLD signals | 3 |" in report
    assert "| Total paper trades (approved + rejected + blocked) | 7 |" in report
    assert "| Approved paper trades | 2 |" in report
    assert "| Rejected or expired trades | 2 |" in report
    assert "| Blocked trades | 3 |" in report
    assert "| Errors | 1 |" in report
    assert "| SPY | BUY | 1 | 500 | submitted | paper order 1 |" in report
    assert "By status: expired: 1, failed: 1, rejected: 1, submitted: 1." in report
    assert "| MSFT | BUY | 1 | 400 | rejected | rejected by the student |" in report
    assert "| MSFT | BUY | 50 | 400 | The position would be too large. |" in report
    assert "| error | broker | Could not reach the broker" in report


def test_the_report_has_the_review_section_and_the_reminder(temporary_folders):
    log_a_busy_day()

    report = generate_daily_summary()["report_path"].read_text()

    assert "## What To Review Next" in report
    review = report.split("## What To Review Next")[1].split("## Where these numbers")[0]
    assert "1. Read the 1 error(s)" in review
    assert 'The most common reason was: "The position would be too large."' in review
    assert "1 approved trade(s) have the status `failed`" in review
    assert "Alpaca PAPER dashboard" in review
    assert "2 proposed trade(s) were rejected or expired." in review
    assert "Educational paper trading only" in report
    assert "not financial advice" in report
    assert "is a\nrecommendation to buy or sell anything" in report


def test_the_report_does_not_recommend_trades(temporary_folders):
    log_a_busy_day()

    report = generate_daily_summary()["report_path"].read_text().lower()

    for phrase in ["you should buy", "you should sell", "we recommend", "good time to"]:
        assert phrase not in report


def test_an_empty_day_still_gives_a_report(temporary_folders):
    # No log files exist at all.
    summary = generate_daily_summary()

    assert summary["total_signals"] == 0
    assert summary["total_paper_trades"] == 0
    assert summary["errors"] == 0
    report = summary["report_path"].read_text()
    assert "Nothing was logged on this day." in report
    assert "## What To Review Next" in report
    assert "Nothing was logged today." in report
    assert "## Proposed trades and what was decided" not in report


def test_only_the_chosen_day_is_counted(temporary_folders):
    log_a_busy_day()
    logs = temporary_folders / "logs"
    with open(logs / "signals.csv", "a", newline="") as file:
        file.write("2020-01-02 10:00:00,SPY,signal,BUY,300,old row\n")
        file.write("2020-01-02 11:00:00,SPY,signal,SELL,301,old row\n")
    with open(logs / "errors.log", "a") as file:
        file.write("2020-01-02 10:00:00 | error | old | an old error\n")

    today = generate_daily_summary()
    old_day = generate_daily_summary("2020-01-02")

    assert today["total_signals"] == 5
    assert today["errors"] == 1
    assert old_day["date"] == "2020-01-02"
    assert (old_day["total_signals"], old_day["buy_signals"], old_day["sell_signals"]) == (2, 1, 1)
    assert old_day["errors"] == 1
    assert old_day["total_paper_trades"] == 0
    assert generate_daily_summary(date(2020, 1, 2))["total_signals"] == 2
    assert generate_daily_summary(datetime(2020, 1, 2, 15, 30))["total_signals"] == 2
    assert generate_daily_summary(" 2020-01-02 ")["total_signals"] == 2


@pytest.mark.parametrize("bad_date", ["30/11/2026", "yesterday", "2026-13-45", 12345])
def test_a_date_that_cannot_be_read_is_an_error_not_an_empty_report(temporary_folders, bad_date):
    log_a_busy_day()

    with pytest.raises(ValueError, match="is not a date this program understands"):
        generate_daily_summary(bad_date)
    assert not (temporary_folders / "reports" / "daily_summary.md").exists()


def test_signals_without_trades_are_pointed_out(temporary_folders):
    logger.log_signal("SPY", "BUY", 500)

    report = generate_daily_summary()["report_path"].read_text()

    assert "1 BUY or SELL signal(s) were logged but no trade was attempted." in report


def test_table_cells_cannot_break_the_table(temporary_folders):
    logger.log_blocked_trade("SPY", "BUY", 1, 500, reason="first | second\nthird")

    report = generate_daily_summary()["report_path"].read_text()

    assert "| SPY | BUY | 1 | 500 | first / second third |" in report


def test_keys_do_not_reach_the_report(temporary_folders, monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "PKTESTKEY1234567890")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecretvalue987654321")
    logger.log_error("failed with PKTESTKEY1234567890 / verysecretvalue987654321", location="broker")
    logger.log_trade("SPY", "BUY", 1, 500, status="failed", notes="secret verysecretvalue987654321")

    report = generate_daily_summary()["report_path"].read_text()

    assert "PKTESTKEY1234567890" not in report
    assert "verysecretvalue987654321" not in report
