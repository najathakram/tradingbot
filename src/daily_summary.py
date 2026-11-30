"""The daily summary: a short report of what the bot did in one day.

It reads the four logs that logger.py writes into the logs/ folder:

    signals.csv, trades.csv, blocked_trades.csv and errors.log

and saves a report to reports/daily_summary.md.

Run it from the project root folder:

    python -m src.daily_summary

The report only counts and lists what was logged. It does not judge the
trades and it does not recommend anything. This is for educational paper
trading only and is not financial advice.
"""

import csv
from collections import Counter
from datetime import date, datetime

from src import config
from src.logger import hide_secrets

REPORT_NAME = "daily_summary.md"


def _read_csv_rows(file_name, day_text):
    """Return the rows of one CSV log that were written on the given day.

    A missing file simply means nothing has been logged yet, so it gives an
    empty list instead of an error.
    """
    path = config.LOGS_DIR / file_name
    if not path.exists():
        return []
    # "utf-8-sig" also reads files that a spreadsheet program saved with a
    # hidden marker at the start.
    with open(path, newline="", encoding="utf-8-sig") as file:
        # Each timestamp starts with the date, for example "2024-01-02 09:30:00",
        # so its first 10 letters are the day.
        return [row for row in csv.DictReader(file) if (row.get("timestamp") or "")[:10] == day_text]


def _read_error_lines(day_text):
    """Return the lines of errors.log that were written on the given day."""
    path = config.LOGS_DIR / "errors.log"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [line for line in lines if line[:10] == day_text]


def _cell(value):
    """Make a value safe to put inside a markdown table cell."""
    # A "|" would be read as the start of a new column, and a line break
    # would end the table row. hide_secrets is a second safety net: the logs
    # should already be free of keys.
    return hide_secrets(value or "").replace("|", "/").replace("\n", " ").strip()


def generate_daily_summary(summary_date=None):
    """Count one day's logged activity and save reports/daily_summary.md.

    summary_date: the day to summarize, as a date or "YYYY-MM-DD" text.
                  Leave it out to summarize today.

    Returns a dictionary with the counts and the path of the report.
    """
    # --- Step 1: decide which day to summarize ---
    if summary_date is None:
        day = date.today()
    elif isinstance(summary_date, datetime):
        day = summary_date.date()  # drop the time of day
    elif isinstance(summary_date, date):
        day = summary_date
    else:
        try:
            day = date.fromisoformat(str(summary_date).strip())
        except ValueError:
            raise ValueError(
                f"'{summary_date}' is not a date this program understands. "
                "Write it as year-month-day, for example 2024-01-31."
            ) from None
    day_text = day.isoformat()

    # --- Step 2: read that day's rows from each log ---
    signals = _read_csv_rows("signals.csv", day_text)
    trades = _read_csv_rows("trades.csv", day_text)
    blocked = _read_csv_rows("blocked_trades.csv", day_text)
    errors = _read_error_lines(day_text)

    # --- Step 3: count ---
    # Counter counts how often each value appears, for example
    # Counter({"HOLD": 5, "BUY": 1}).
    signal_counts = Counter((row.get("signal") or "").upper() for row in signals)
    status_counts = Counter((row.get("status") or "unknown").lower() for row in trades)
    reason_counts = Counter(row.get("reason") or "no reason given" for row in blocked)

    # trades.csv holds every proposed trade that passed the risk checks and
    # then got a decision. The status says which: you approved it ("submitted"
    # or "failed"), or it was never sent ("rejected" or "expired").
    not_sent = status_counts["rejected"] + status_counts["expired"]

    counts = {
        "date": day_text,
        "total_signals": len(signals),
        "buy_signals": signal_counts["BUY"],
        "sell_signals": signal_counts["SELL"],
        "hold_signals": signal_counts["HOLD"],
        # Every trade the bot proposed: approved, rejected or expired, plus
        # the ones the risk manager blocked.
        "total_paper_trades": len(trades) + len(blocked),
        "approved_paper_trades": len(trades) - not_sent,
        "rejected_trades": not_sent,
        "blocked_trades": len(blocked),
        "errors": len(errors),
    }

    # --- Step 4: build the report, line by line ---
    lines = [
        f"# Daily Summary for {day_text}",
        "",
        "> **Educational paper trading only.** This report counts what the bot",
        "> logged. It uses simulated money, it does not judge the trades, and it",
        "> is not financial advice.",
        "",
        "## Activity",
        "",
        "| What | Count |",
        "| --- | --- |",
        f"| Total signals | {counts['total_signals']} |",
        f"| BUY signals | {counts['buy_signals']} |",
        f"| SELL signals | {counts['sell_signals']} |",
        f"| HOLD signals | {counts['hold_signals']} |",
        f"| Total paper trades (approved + rejected + blocked) | {counts['total_paper_trades']} |",
        f"| Approved paper trades | {counts['approved_paper_trades']} |",
        f"| Rejected or expired trades | {counts['rejected_trades']} |",
        f"| Blocked trades | {counts['blocked_trades']} |",
        f"| Errors | {counts['errors']} |",
        "",
    ]

    if not (signals or trades or blocked or errors):
        lines += ["Nothing was logged on this day.", ""]

    # The paper trades that passed the risk checks.
    if trades:
        lines += [
            "## Proposed trades and what was decided",
            "",
            "These passed the risk checks. The status shows what happened next:",
            "`submitted` and `failed` were approved by you, `rejected` and `expired`",
            "were never sent.",
            "",
            "| Time | Symbol | Side | Quantity | Price | Status | Notes |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in trades:
            lines.append(
                f"| {_cell(row.get('timestamp'))[11:]} | {_cell(row.get('symbol'))} "
                f"| {_cell(row.get('side'))} | {_cell(row.get('quantity'))} "
                f"| {_cell(row.get('price'))} | {_cell(row.get('status'))} | {_cell(row.get('notes'))} |"
            )
        by_status = ", ".join(f"{status}: {count}" for status, count in sorted(status_counts.items()))
        lines += ["", f"By status: {by_status}.", ""]

    # The trades the risk manager stopped, with the reason for each.
    if blocked:
        lines += [
            "## Blocked trades",
            "",
            "The risk manager stopped these, so no order was sent.",
            "",
            "| Time | Symbol | Side | Quantity | Price | Reason |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for row in blocked:
            lines.append(
                f"| {_cell(row.get('timestamp'))[11:]} | {_cell(row.get('symbol'))} "
                f"| {_cell(row.get('side'))} | {_cell(row.get('quantity'))} "
                f"| {_cell(row.get('price'))} | {_cell(row.get('reason'))} |"
            )
        lines.append("")

    # What went wrong.
    if errors:
        lines += ["## Errors", ""]
        lines += [f"- {hide_secrets(line)}" for line in errors]
        lines.append("")

    # --- Step 5: questions to look into, based only on what was logged ---
    lines += ["## What To Review Next", ""]
    review = []
    if errors:
        review.append(
            f"Read the {len(errors)} error(s) above and in `logs/errors.log`. "
            "Find out what caused each one before running the bot again."
        )
    if blocked:
        most_common_reason = reason_counts.most_common(1)[0][0]
        review.append(
            f"Read why {len(blocked)} trade(s) were blocked. The most common reason was: "
            f"\"{_cell(most_common_reason)}\" Check that you understand which rule stopped them."
        )
    failed = status_counts["failed"]
    if failed:
        review.append(
            f"{failed} approved trade(s) have the status `failed`. "
            "Look in the errors for what the broker said."
        )
    if counts["approved_paper_trades"]:
        review.append(
            "Compare `logs/trades.csv` with the Orders page of your Alpaca PAPER "
            "dashboard and check that they agree."
        )
    if not_sent:
        review.append(
            f"{not_sent} proposed trade(s) were rejected or expired. Look back at what "
            "the signal was and why you decided as you did."
        )
    acted_signals = counts["buy_signals"] + counts["sell_signals"]
    if acted_signals and not (trades or blocked):
        review.append(
            f"{acted_signals} BUY or SELL signal(s) were logged but no trade was attempted. "
            "Check whether that is what you expected."
        )
    if not (signals or trades or blocked or errors):
        review.append(
            "Nothing was logged today. If you expected activity, check that the "
            "scripts ran and that they wrote to the `logs/` folder."
        )
    review.append("Open the log files themselves at least once. A summary can hide details.")
    lines += [f"{number}. {item}" for number, item in enumerate(review, start=1)]

    lines += [
        "",
        "## Where these numbers come from",
        "",
        "`logs/signals.csv`, `logs/trades.csv`, `logs/blocked_trades.csv` and",
        "`logs/errors.log`. Backtests are not included here. Their results are in",
        "`reports/backtest_report.md`.",
        "",
        "*Reminder: this is an educational project. Nothing in this report is a",
        "recommendation to buy or sell anything.*",
        "",
    ]

    # --- Step 6: save the report ---
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = config.REPORTS_DIR / REPORT_NAME
    report_path.write_text("\n".join(lines), encoding="utf-8")

    counts["report_path"] = report_path
    return counts


# Only run when this file is started directly, not when it is imported.
if __name__ == "__main__":
    summary = generate_daily_summary()
    print(f"Daily summary for {summary['date']}")
    print(f"  Signals:           {summary['total_signals']} "
          f"(BUY {summary['buy_signals']}, SELL {summary['sell_signals']}, HOLD {summary['hold_signals']})")
    print(f"  Paper trades:      {summary['total_paper_trades']} "
          f"(approved {summary['approved_paper_trades']}, blocked {summary['blocked_trades']})")
    print(f"  Errors:            {summary['errors']}")
    print(f"\nReport saved to: {summary['report_path']}")
