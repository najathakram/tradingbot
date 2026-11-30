"""Logging for the trading bot.

A log is a diary of what the bot did, so you can look back and check it.
This file writes four logs into the logs/ folder:

    signals.csv         every signal the strategy gave (BUY, SELL or HOLD)
    trades.csv          every paper trade that passed the risk checks
    blocked_trades.csv  every trade the risk manager stopped, and why
    errors.log          anything that went wrong

Use it from other files like this:

    from src.logger import log_signal, log_trade, log_blocked_trade, log_error

    log_signal("SPY", "BUY", 512.30, notes="short average crossed above long")
    log_trade("SPY", "BUY", 1, 512.30, status="submitted")
    log_blocked_trade("SPY", "BUY", 100, 512.30, reason="position too large")
    log_error("Could not reach the broker", location="broker.get_account_info")

To see the examples at the bottom of this file, run from the project root:

    python -m src.logger

This is for educational paper trading only. API keys and secrets must never
be written to a log. As a safety net, every text is checked and any key
loaded from your .env file is replaced with [hidden] before it is saved.
"""

import csv
import logging
import os
from datetime import datetime

from src import config

# The column names of each CSV file. The header row is written once, when the
# file is first created.
SIGNAL_COLUMNS = ["timestamp", "symbol", "event_type", "signal", "price", "notes"]
TRADE_COLUMNS = ["timestamp", "symbol", "event_type", "side", "quantity", "price", "status", "notes"]
BLOCKED_COLUMNS = ["timestamp", "symbol", "event_type", "side", "quantity", "price", "status", "reason"]

# The names of the settings that hold secrets. Their values are never logged.
SECRET_SETTINGS = ["ALPACA_API_KEY", "ALPACA_SECRET_KEY"]


def _timestamp():
    """The current date and time as text, for example 2024-01-02 09:30:00."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hide_secrets(value):
    """Return the value as text, with any API key or secret replaced.

    Use this on any text that will be printed, logged or put in a report and
    that might contain something from the broker, such as an error message.
    """
    text = "" if value is None else str(value)
    for name in SECRET_SETTINGS:
        secret = os.getenv(name, "")
        # A key can appear in more than one form. Error messages sometimes
        # show it without the spaces around it, or with a tab or a new line
        # written out as \t or \n. Hide every form.
        forms = {secret, secret.strip(), secret.encode("unicode_escape").decode("ascii", "replace")}
        # Longest first, so a longer form is not left half hidden.
        for form in sorted(forms, key=len, reverse=True):
            # Very short values are skipped: they are placeholders, not real
            # keys, and replacing them could hide ordinary words.
            if len(form) >= 8:
                text = text.replace(form, "[hidden]")
    return text


def _append_csv_row(file_name, columns, row):
    """Add one row to a CSV file in logs/, creating the file if needed.

    file_name: for example "trades.csv"
    columns:   the header names, in order
    row:       a dictionary with one value for each column
    Returns the path of the file.
    """
    # Create the logs folder if it does not exist yet.
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.LOGS_DIR / file_name

    # A new or empty file needs the header row first.
    needs_header = not path.exists() or path.stat().st_size == 0

    # "a" means append: add to the end and keep what is already there.
    # newline="" stops blank lines appearing between rows on Windows.
    with open(path, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if needs_header:
            writer.writeheader()
        writer.writerow({column: hide_secrets(row.get(column, "")) for column in columns})
    return path


def log_signal(symbol, signal, price, notes=""):
    """Record one strategy signal in logs/signals.csv.

    symbol: the stock, for example "SPY"
    signal: "BUY", "SELL" or "HOLD"
    price:  the price the signal was based on
    notes:  anything worth remembering about it
    """
    return _append_csv_row(
        "signals.csv",
        SIGNAL_COLUMNS,
        {
            "timestamp": _timestamp(),
            "symbol": symbol,
            "event_type": "signal",
            "signal": signal,
            "price": price,
            "notes": notes,
        },
    )


def log_trade(symbol, side, quantity, price, status, notes=""):
    """Record one paper trade in logs/trades.csv.

    Only trades that passed the risk checks belong here.

    side:     "BUY" or "SELL"
    quantity: how many shares
    price:    the price per share (an estimate is fine for a market order)
    status:   what happened to it, for example "submitted" or "failed"
    notes:    anything worth remembering, such as the broker's order number
    """
    return _append_csv_row(
        "trades.csv",
        TRADE_COLUMNS,
        {
            "timestamp": _timestamp(),
            "symbol": symbol,
            "event_type": "trade",
            "side": side,
            "quantity": quantity,
            "price": price,
            "status": status,
            "notes": notes,
        },
    )


def log_blocked_trade(symbol, side, quantity, price, reason):
    """Record a trade the risk manager stopped, in logs/blocked_trades.csv.

    reason: the explanation from is_trade_allowed()
    """
    return _append_csv_row(
        "blocked_trades.csv",
        BLOCKED_COLUMNS,
        {
            "timestamp": _timestamp(),
            "symbol": symbol,
            "event_type": "blocked_trade",
            "side": side,
            "quantity": quantity,
            "price": price,
            "status": "blocked",
            "reason": reason,
        },
    )


def log_error(error_message, location=""):
    """Record something that went wrong, in logs/errors.log.

    error_message: what happened
    location:      where in the code it happened, for example
                   "broker.submit_paper_order"

    Each error is one line:
        2024-01-02 09:30:00 | error | broker.submit_paper_order | the message
    """
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.LOGS_DIR / "errors.log"
    # Keep each error on one line so the file is easy to count and search.
    message = hide_secrets(error_message).replace("\r", " ").replace("\n", " ")
    where = hide_secrets(location) or "unknown"
    with open(path, "a", encoding="utf-8") as file:
        file.write(f"{_timestamp()} | error | {where} | {message}\n")
    return path


def count_trades_today():
    """Count the paper trades already recorded in trades.csv today.

    The risk manager uses this number for its daily trade limit, so it must
    not be wrong. If trades.csv cannot be read exactly as this file wrote it
    (for example after it was edited and re-saved in a spreadsheet program),
    this raises ValueError instead of guessing a number that is too low.

    A missing file means no trade has been logged yet, so the count is 0.
    Trades with the status "failed" are counted too, which errs on the safe
    side.
    """
    path = config.LOGS_DIR / "trades.csv"
    if not path.exists():
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    count = 0
    # "utf-8-sig" also reads files that a spreadsheet program saved with a
    # hidden marker at the start.
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != TRADE_COLUMNS:
            raise ValueError(
                f"{path} does not start with the expected column names, so today's "
                "trades cannot be counted. Was it edited by hand? Rename it to keep it "
                "and let the bot start a fresh file."
            )
        for line_number, row in enumerate(reader, start=2):
            timestamp = row.get("timestamp") or ""
            try:
                datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                raise ValueError(
                    f"Line {line_number} of {path} has the date '{timestamp}', which is not in "
                    "the form 2024-01-02 09:30:00, so today's trades cannot be counted."
                ) from None
            # Each timestamp starts with the date, so compare the first 10 letters.
            if timestamp[:10] == today:
                count += 1
    return count


def get_logger() -> logging.Logger:
    """Return the bot's general message logger.

    Its messages are shown on the screen and saved to logs/trading_bot.log.
    Use it for progress messages such as "Saved 250 days of prices".
    """
    logger = logging.getLogger("trading_bot")

    # If the logger already has handlers, it was set up earlier. Without this
    # check, every message would be printed once per call to get_logger().
    if logger.handlers:
        return logger

    logger.setLevel(config.LOG_LEVEL)

    # Each line looks like: 2024-01-02 09:30:00 INFO Something happened
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")

    # Handler 1: show messages on the screen.
    screen_handler = logging.StreamHandler()
    screen_handler.setFormatter(formatter)
    logger.addHandler(screen_handler)

    # Handler 2: save the same messages to a file in the logs/ folder.
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(config.LOGS_DIR / "trading_bot.log")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


# --- Simple test examples ---
# This part only runs when you start this file directly with:
#     python -m src.logger
# The example rows go into logs/examples/, so they do not mix with your real
# logs or show up in the daily summary.
if __name__ == "__main__":
    config.LOGS_DIR = config.LOGS_DIR / "examples"

    written = [
        log_signal("SPY", "BUY", 512.30, notes="example: short average crossed above long"),
        log_trade("SPY", "BUY", 1, 512.30, status="submitted", notes="example paper order"),
        log_blocked_trade("SPY", "BUY", 100, 512.30, reason="example: position too large"),
        log_error("example: could not reach the broker", location="logger examples"),
    ]

    for example_path in written:
        print(f"\n--- {example_path} ---")
        # Show the last 3 lines of each file.
        for line in example_path.read_text(encoding="utf-8").splitlines()[-3:]:
            print(line)
    print(f"\nTrades recorded today in the examples folder: {count_trades_today()}")
