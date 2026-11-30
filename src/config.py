"""Settings for the trading bot, all in one place.

Other files read their settings from here, for example:

    from src import config
    print(config.SHORT_WINDOW)

Values come from your .env file when it exists. If a setting is missing, the
default written below is used instead.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Read the .env file (if there is one) so os.getenv() below can see its values.
load_dotenv()

# --- Folders ---
# PROJECT_ROOT is the top folder of the project (the one that contains src/).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"  # prices as downloaded
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"  # cleaned prices
LOGS_DIR = PROJECT_ROOT / "logs"  # log files
REPORTS_DIR = PROJECT_ROOT / "reports"  # backtest results and summaries

# --- Trading mode ---
# This project is for education and only supports paper trading (fake money).
# If the mode is set to anything else, stop straight away.
TRADING_MODE = os.getenv("TRADING_MODE", "paper").strip().lower()
if TRADING_MODE != "paper":
    raise ValueError(
        f"TRADING_MODE is set to '{TRADING_MODE}', but this project only "
        "supports paper trading. Set TRADING_MODE=paper in your .env file."
    )

# --- Strategy settings ---
# Which stocks to look at, as a list such as ["AAPL", "MSFT"].
SYMBOLS = [s.strip().upper() for s in os.getenv("SYMBOLS", "AAPL,MSFT").split(",") if s.strip()]
# The moving average crossover compares a short average with a long average.
SHORT_WINDOW = int(os.getenv("SHORT_WINDOW", "20"))  # days in the short average
LONG_WINDOW = int(os.getenv("LONG_WINDOW", "50"))  # days in the long average

# --- Risk management settings ---
STARTING_CASH = float(os.getenv("STARTING_CASH", "10000"))  # pretend money to start with
MAX_POSITION_PCT = float(os.getenv("MAX_POSITION_PCT", "0.10"))  # max 10% of cash in one stock
STOP_LOSS_PCT = float(os.getenv("STOP_LOSS_PCT", "0.05"))  # sell if a position falls 5%
MAX_DAILY_LOSS_PCT = float(os.getenv("MAX_DAILY_LOSS_PCT", "0.02"))  # stop for the day after a 2% loss
MAX_DAILY_TRADES = int(os.getenv("MAX_DAILY_TRADES", "3"))  # most trades allowed in one day

# --- Logging ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
