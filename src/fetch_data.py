"""Download historical daily stock prices and save them to data/raw/.

Run it from the project root folder:

    python -m src.fetch_data
    python -m src.fetch_data --symbols AAPL MSFT --start 2020-01-01 --end 2024-12-31

Each symbol is saved as one CSV file, for example data/raw/AAPL.csv, with the
columns Date, Open, High, Low, Close and Volume.
"""

import argparse
import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# The project root is the folder that contains src/.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"

DEFAULT_SYMBOLS = "AAPL,MSFT"
DEFAULT_YEARS_OF_HISTORY = 5
PRICE_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

# Letters, digits and the few punctuation marks used in ticker symbols
# (BRK-B, ^GSPC, EURUSD=X). This also keeps symbols safe to use as file names.
SYMBOL_PATTERN = re.compile(r"[A-Z0-9][A-Z0-9.\-=^]*")


def parse_symbols(text: str) -> list[str]:
    """Turn "aapl, msft" into ["AAPL", "MSFT"], dropping duplicates."""
    symbols = []
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        symbol = part.upper()
        if not SYMBOL_PATTERN.fullmatch(symbol):
            raise ValueError(f"'{part}' is not a valid ticker symbol")
        if symbol not in symbols:
            symbols.append(symbol)
    if not symbols:
        raise ValueError("No ticker symbols were given")
    return symbols


def download_history(symbol: str, start: date, end: date) -> pd.DataFrame:
    """Download daily prices for one symbol, from start to end (both included).

    Prices are adjusted for stock splits and dividends, so a split does not
    look like a sudden price crash to the strategy.

    Returns a table indexed by Date with Open, High, Low, Close and Volume.
    Raises ValueError if Yahoo Finance has no data for the symbol and dates.
    """
    if start > end:
        raise ValueError(f"Start date {start} is after end date {end}")

    prices = yf.Ticker(symbol).history(
        start=start.isoformat(),
        # yfinance leaves out the end date itself, so ask for one day more.
        end=(end + timedelta(days=1)).isoformat(),
        interval="1d",
        auto_adjust=True,
        actions=False,
    )

    if prices.empty:
        raise ValueError(
            f"No data returned for {symbol} between {start} and {end}. "
            "Check the symbol and the date range."
        )

    missing = [column for column in PRICE_COLUMNS if column not in prices.columns]
    if missing:
        raise ValueError(f"Data for {symbol} is missing columns: {missing}")

    prices = prices[PRICE_COLUMNS].copy()

    # Daily rows only need a calendar date, not a time or a timezone.
    index = pd.DatetimeIndex(prices.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    prices.index = index.normalize()
    prices.index.name = "Date"

    prices = prices[~prices.index.duplicated(keep="last")].sort_index()
    return prices


def save_raw(prices: pd.DataFrame, symbol: str, raw_dir: Path) -> Path:
    """Save one symbol's prices to <raw_dir>/<SYMBOL>.csv and return the path.

    An existing file for the same symbol is replaced.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{symbol}.csv"
    prices.to_csv(path, date_format="%Y-%m-%d")
    return path


def fetch_symbols(symbols: list[str], start: date, end: date, raw_dir: Path) -> list[str]:
    """Download and save every symbol. Returns the symbols that failed."""
    failed = []
    for symbol in symbols:
        try:
            prices = download_history(symbol, start, end)
            path = save_raw(prices, symbol, raw_dir)
        except Exception as error:  # one bad symbol should not stop the others
            logger.error("%s: download failed: %s", symbol, error)
            failed.append(symbol)
            continue
        logger.info(
            "%s: saved %d rows (%s to %s) to %s",
            symbol,
            len(prices),
            prices.index[0].date(),
            prices.index[-1].date(),
            path,
        )
    return failed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download historical daily stock prices into data/raw/."
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        help="Ticker symbols, e.g. AAPL MSFT. Default: SYMBOLS from .env, "
        f"or {DEFAULT_SYMBOLS}.",
    )
    parser.add_argument(
        "--start",
        type=date.fromisoformat,
        help="First date to download, as YYYY-MM-DD. "
        f"Default: {DEFAULT_YEARS_OF_HISTORY} years before the end date.",
    )
    parser.add_argument(
        "--end",
        type=date.fromisoformat,
        help="Last date to download, as YYYY-MM-DD. Default: today.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the download. Returns 0 on success, 1 if anything failed."""
    load_dotenv()  # read settings from the .env file, if there is one
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = build_parser().parse_args(argv)

    end = args.end or date.today()
    start = args.start or end - timedelta(days=365 * DEFAULT_YEARS_OF_HISTORY)
    if start > end:
        logger.error("Start date %s is after end date %s", start, end)
        return 1

    symbols_text = (
        " ".join(args.symbols) if args.symbols else os.getenv("SYMBOLS", DEFAULT_SYMBOLS)
    )
    try:
        symbols = parse_symbols(symbols_text)
    except ValueError as error:
        logger.error("%s", error)
        return 1

    logger.info("Downloading %s from %s to %s", ", ".join(symbols), start, end)
    failed = fetch_symbols(symbols, start, end, RAW_DATA_DIR)
    if failed:
        logger.error("Failed: %s", ", ".join(failed))
        return 1
    logger.info("Done. Files are in %s", RAW_DATA_DIR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
