"""Settings for the trading bot, all in one place.

Other files read their settings from here, for example:

    from src import config
    print(config.TICKER)

Each setting has a default written below. To change one, put a line in your
.env file with the same name, for example:  TICKER=SPY

What is NOT in this file, on purpose:
- API keys. They live only in your .env file and are read by broker.py.
- Any way to trade real money. This bot only does paper trading.
"""

import math
import os
import re
from pathlib import Path

from dotenv import load_dotenv

# Read the .env file (if there is one) so os.getenv() below can see its values.
load_dotenv()


# --- Small helpers that read a setting and check it ---------------------------
# A wrong setting should stop the bot at once with a clear message. It should
# never quietly change how the bot behaves.


def _read_text(name, default):
    """Read a setting as text. An empty or missing setting gives the default."""
    return (os.getenv(name) or "").strip() or default


def _read_number(name, default, kind, minimum, maximum=None, old_name=None):
    """Read a number and check that it is in range.

    kind:     int for whole numbers, float for numbers with decimals
    old_name: an earlier name for the same setting, still accepted
    """
    text = (os.getenv(name) or "").strip()
    if not text and old_name:
        text = (os.getenv(old_name) or "").strip()
    text = text or default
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


def _read_true_or_false(name, default):
    """Read a yes/no setting. Accepts true/false, yes/no, on/off and 1/0."""
    text = _read_text(name, "true" if default else "false").lower()
    if text in ("true", "yes", "on", "1"):
        return True
    if text in ("false", "no", "off", "0"):
        return False
    raise ValueError(f"{name} in your .env file is '{text}', but it must be true or false.")


def _read_choice(name, default, choices):
    """Read a setting that must be one of a fixed list of words."""
    text = _read_text(name, default)
    if text not in choices:
        raise ValueError(f"{name} in your .env file is '{text}', but it must be one of: {', '.join(choices)}.")
    return text


# --- Folders ------------------------------------------------------------------
# PROJECT_ROOT is the top folder of the project (the one that contains src/).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"  # prices as downloaded
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"  # cleaned prices (not used yet)
LOGS_DIR = PROJECT_ROOT / "logs"  # log files
REPORTS_DIR = PROJECT_ROOT / "reports"  # backtest results and summaries
PENDING_DIR = PROJECT_ROOT / "pending"  # the paper trade waiting for your approval


# --- Safety settings ----------------------------------------------------------

# TRADING_MODE says what kind of money is used. The only value is "paper":
# simulated money in a paper trading account. There is no real-money mode in
# this project, and setting anything else stops the bot.
TRADING_MODE = _read_text("TRADING_MODE", "paper").lower()
if TRADING_MODE != "paper":
    raise ValueError(
        f"TRADING_MODE is set to '{TRADING_MODE}', but this project only "
        "supports paper trading. Set TRADING_MODE=paper in your .env file."
    )

# MODE says what the bot does when you start it with main.py.
#   "monitor"   keep watching the ticker and write a pending paper trade when
#               a BUY signal passes the risk checks (the default)
#   "once"      check the signal one time, write the daily summary, and stop
#   "backtest"  replay the strategy on past prices with simulated cash
# None of these places an order by itself, and there is no live mode.
MODES = ["monitor", "once", "backtest"]
MODE = _read_text("MODE", "monitor").lower()
if MODE not in MODES:
    raise ValueError(
        f"MODE in your .env file is '{MODE}', but it must be one of: {', '.join(MODES)}. "
        "There is no live or real-money mode."
    )

# REQUIRE_APPROVAL means a paper order is only sent after YOU approve the
# pending trade (see approve_trade.py). It is always True. This bot has no way
# to send an order without your approval, so turning it off is refused.
REQUIRE_APPROVAL = _read_true_or_false("REQUIRE_APPROVAL", True)
if not REQUIRE_APPROVAL:
    raise ValueError(
        "REQUIRE_APPROVAL cannot be turned off. This bot only sends a paper order "
        "after you approve it. Remove REQUIRE_APPROVAL from your .env file or set it to true."
    )


# --- What to watch ------------------------------------------------------------

# TICKER is the one stock or fund the bot watches. SPY is only an example to
# learn with. It is not a suggestion to trade it.
TICKER = _read_text("TICKER", "SPY").upper()
if not re.fullmatch(r"\^?[A-Z0-9][A-Z0-9.\-=]*", TICKER):
    raise ValueError(f"TICKER in your .env file is '{TICKER}', which does not look like a ticker symbol.")

# DATA_INTERVAL is how much time one row of prices covers. "5m" means each row
# is 5 minutes of trading. "1d" would mean one row per day.
DATA_INTERVAL = _read_choice("DATA_INTERVAL", "5m", ["1m", "2m", "5m", "15m", "30m", "60m", "1h", "1d"])

# DATA_PERIOD is how far back to download prices each time. "5d" means the
# last 5 trading days. It must hold more rows than LONG_WINDOW, or there is
# not enough history to work out a signal.
DATA_PERIOD = _read_choice("DATA_PERIOD", "5d", ["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y"])


# --- Strategy settings --------------------------------------------------------
# The moving average crossover compares a short average with a long average.
# The numbers count ROWS of prices. With DATA_INTERVAL = "5m", a SHORT_WINDOW
# of 20 means the last 20 five-minute rows (100 minutes).

SHORT_WINDOW = _read_number("SHORT_WINDOW", "20", int, minimum=1)  # rows in the short average
LONG_WINDOW = _read_number("LONG_WINDOW", "50", int, minimum=2)  # rows in the long average
if SHORT_WINDOW >= LONG_WINDOW:
    raise ValueError(f"SHORT_WINDOW ({SHORT_WINDOW}) must be smaller than LONG_WINDOW ({LONG_WINDOW}).")

# ALLOW_SELL_SIGNALS decides what happens on a SELL signal.
#   False (the default): the SELL signal is only logged.
#   True: the monitor may write a pending SELL of shares the paper account
#         holds. It still needs the risk check and your approval.
ALLOW_SELL_SIGNALS = _read_true_or_false("ALLOW_SELL_SIGNALS", False)


# --- Risk settings ------------------------------------------------------------
# Percentages are written as fractions: 0.10 means 10%. Never write 10.

# MAX_POSITION_PERCENT is the largest share of the account that may be in one
# stock. 0.10 means at most 10%.
MAX_POSITION_PERCENT = _read_number(
    "MAX_POSITION_PERCENT", "0.10", float, minimum=0.0001, maximum=1, old_name="MAX_POSITION_PCT"
)

# MAX_DAILY_TRADES is the most paper orders allowed in one day.
MAX_DAILY_TRADES = _read_number("MAX_DAILY_TRADES", "3", int, minimum=1)

# STARTING_CASH is the simulated cash a backtest starts with.
STARTING_CASH = _read_number("STARTING_CASH", "10000", float, minimum=1)


# --- Monitor settings ---------------------------------------------------------

# POLL_INTERVAL_SECONDS is how long the monitor waits between two checks.
# 300 seconds is 5 minutes, which matches one row of "5m" prices.
POLL_INTERVAL_SECONDS = _read_number("POLL_INTERVAL_SECONDS", "300", int, minimum=10)

# MARKET_HOURS_ONLY = True makes the monitor check only while the US stock
# market is open (9:30 to 16:00 New York time, Monday to Friday). Outside
# those hours there are no new prices, so there is nothing new to check.
MARKET_HOURS_ONLY = _read_true_or_false("MARKET_HOURS_ONLY", True)

# PREVENT_DUPLICATE_SIGNALS = True means one BUY signal creates at most one
# pending trade. Without it the same signal would alert you on every check.
PREVENT_DUPLICATE_SIGNALS = _read_true_or_false("PREVENT_DUPLICATE_SIGNALS", True)

# PENDING_TRADE_HOURS is how long a pending trade can wait for your decision.
# After that its price is out of date and it can no longer be approved.
PENDING_TRADE_HOURS = _read_number("PENDING_TRADE_HOURS", "24", int, minimum=1)


# --- Logging ------------------------------------------------------------------

# LOG_LEVEL is how much detail goes into logs/trading_bot.log. INFO is a good
# default. DEBUG shows more, WARNING shows less.
LOG_LEVEL = _read_text("LOG_LEVEL", "INFO").upper()
if LOG_LEVEL not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
    raise ValueError(
        f"LOG_LEVEL in your .env file is '{LOG_LEVEL}', but it must be one of "
        "DEBUG, INFO, WARNING, ERROR or CRITICAL."
    )
