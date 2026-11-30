"""Settings for the trading bot, all in one place.

Other files read their settings from here, for example:

    from src import config
    print(config.SHORT_WINDOW)

Values come from your .env file when it exists. If a setting is missing, the
default written below is used instead.
"""

import math
import os
from pathlib import Path

from dotenv import load_dotenv

# Read the .env file (if there is one) so os.getenv() below can see its values.
load_dotenv()

# --- Folders ---
# PROJECT_ROOT is the top folder of the project (the one that contains src/).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"  # prices as downloaded
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"  # cleaned prices (not used yet)
LOGS_DIR = PROJECT_ROOT / "logs"  # log files
REPORTS_DIR = PROJECT_ROOT / "reports"  # backtest results and summaries
PENDING_DIR = PROJECT_ROOT / "pending"  # trade proposals waiting for your approval

# --- Trading mode ---
# This project is for education and only supports paper trading (fake money).
# If the mode is set to anything else, stop straight away.
TRADING_MODE = os.getenv("TRADING_MODE", "paper").strip().lower()
if TRADING_MODE != "paper":
    raise ValueError(
        f"TRADING_MODE is set to '{TRADING_MODE}', but this project only "
        "supports paper trading. Set TRADING_MODE=paper in your .env file."
    )


def _read_number(name, default, kind, minimum, maximum=None):
    """Read one number from the .env file and check that it makes sense.

    name:    the setting, for example "SHORT_WINDOW"
    default: the value to use when the setting is missing or empty
    kind:    int for whole numbers, float for numbers with decimals
    Raises ValueError with a plain explanation if the value cannot be used.
    A wrong number should stop the bot at once, not quietly change its rules.
    """
    text = (os.getenv(name) or "").strip() or default
    try:
        value = kind(text)
    except ValueError:
        wanted = "a whole number" if kind is int else "a number"
        raise ValueError(f"{name} in your .env file is '{text}', but it must be {wanted}.") from None
    too_small = value < minimum
    too_big = maximum is not None and value > maximum
    if not math.isfinite(value) or too_small or too_big:
        limits = f"at least {minimum}" + (f" and at most {maximum}" if maximum is not None else "")
        raise ValueError(f"{name} in your .env file is '{text}', but it must be {limits}.")
    return value


# --- Strategy settings ---
# The stocks the monitor watches, as a list such as ["SPY"]. This is your own
# list to choose. The default is only an example, not a suggestion.
SYMBOLS = [s.strip().upper() for s in (os.getenv("SYMBOLS") or "SPY").split(",") if s.strip()]
# The moving average crossover compares a short average with a long average.
SHORT_WINDOW = _read_number("SHORT_WINDOW", "20", int, minimum=1)  # days in the short average
LONG_WINDOW = _read_number("LONG_WINDOW", "50", int, minimum=2)  # days in the long average

# --- Risk management settings ---
# Percentages are written as fractions: 0.10 means 10%.
STARTING_CASH = _read_number("STARTING_CASH", "10000", float, minimum=1)  # pretend money to start with
# The largest share of the account allowed in one stock.
MAX_POSITION_PCT = _read_number("MAX_POSITION_PCT", "0.10", float, minimum=0.0001, maximum=1)
# The most trades allowed in one day.
MAX_DAILY_TRADES = _read_number("MAX_DAILY_TRADES", "3", int, minimum=1)
# NOT USED YET: no part of the bot applies these two. They are here so the
# stop-loss and the daily loss limit have a home when they are built.
STOP_LOSS_PCT = _read_number("STOP_LOSS_PCT", "0.05", float, minimum=0.0001, maximum=1)
MAX_DAILY_LOSS_PCT = _read_number("MAX_DAILY_LOSS_PCT", "0.02", float, minimum=0.0001, maximum=1)

# --- Monitor settings ---
# How long the monitor waits between two checks of the watchlist.
CHECK_INTERVAL_MINUTES = _read_number("CHECK_INTERVAL_MINUTES", "60", int, minimum=1)
# How long a trade proposal can wait for your approval before it expires.
PENDING_TRADE_HOURS = _read_number("PENDING_TRADE_HOURS", "24", int, minimum=1)

# --- Logging ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"
if LOG_LEVEL not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
    raise ValueError(
        f"LOG_LEVEL in your .env file is '{LOG_LEVEL}', but it must be one of "
        "DEBUG, INFO, WARNING, ERROR or CRITICAL."
    )
