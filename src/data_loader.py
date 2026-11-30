"""Download historical daily stock prices and save them to data/raw/.

Use it from other files like this:

    from src.data_loader import download_market_data, preview_market_data
    prices = download_market_data("SPY", "2024-01-01", "2024-12-31")
    preview_market_data(prices)

To try it on its own, run this from the project root folder:

    python -m src.data_loader

The data comes from Yahoo Finance through the yfinance package. It is free and
needs no API key. This file only reads prices. It never places trades.
"""

import logging
import re
from datetime import date, datetime, timedelta

import pandas as pd
import yfinance as yf

from src import config
from src.logger import get_logger

log = get_logger()

# yfinance prints its own technical warnings (such as "Invalid Crumb") when a
# download fails. Hide them, because this file gives a clearer message itself.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# The five columns we keep for every trading day.
PRICE_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]

# What a ticker symbol is allowed to look like: letters, digits and the few
# punctuation marks real symbols use (BRK-B, and ^GSPC for an index). The
# ticker becomes part of a file name, so this also blocks things like "../"
# that do not belong there.
TICKER_PATTERN = re.compile(r"\^?[A-Z0-9][A-Z0-9.\-=]*")


def _to_date(value, name):
    """Turn "2024-01-31" (or a date object) into a date, or explain the problem."""
    # Already a date object? Use it. A datetime also carries a time of day,
    # which daily prices do not need, so keep only its date part.
    if isinstance(value, date) and not pd.isna(value):
        return value.date() if isinstance(value, datetime) else value

    # Otherwise it must be text written exactly as year-month-day. Being strict
    # here avoids guessing what something like "01/02/2024" means.
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValueError(
            f"The {name} '{value}' is not a date this program understands. "
            "Write dates as year-month-day, for example 2024-01-31."
        ) from None


def download_market_data(ticker, start_date, end_date):
    """Download daily prices for one stock and save a CSV copy in data/raw/.

    ticker:     the stock symbol, for example "SPY" or "AAPL"
    start_date: the first day to download, as "YYYY-MM-DD" or a date
    end_date:   the last day to download, as "YYYY-MM-DD" or a date

    Returns a pandas DataFrame with one row per trading day. The index is the
    Date and the columns are Open, High, Low, Close and Volume.

    Raises ValueError if the inputs are wrong or no data comes back, and
    RuntimeError if Yahoo Finance cannot be reached.
    """
    # --- Step 1: tidy up and check the inputs ---
    # " spy " becomes "SPY".
    ticker = str(ticker).strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(
            f"'{ticker}' does not look like a ticker symbol. "
            "Use something like SPY, AAPL or MSFT."
        )

    # Accept dates written as text ("2024-01-31") or as date objects.
    start = _to_date(start_date, "start date")
    end = _to_date(end_date, "end date")
    if start > end:
        raise ValueError(
            f"The start date ({start}) is after the end date ({end}). "
            "Swap them so the start date comes first."
        )

    # --- Step 2: download the prices from Yahoo Finance ---
    try:
        data = yf.Ticker(ticker).history(
            start=start.isoformat(),
            # yfinance leaves out the end date itself, so ask for one day more.
            end=(end + timedelta(days=1)).isoformat(),
            interval="1d",  # one row per day
            # Adjust old prices for stock splits and dividends. Without this, a
            # 2-for-1 split would look like the price suddenly halving.
            auto_adjust=True,
            actions=False,  # leave out the separate dividend and split columns
        )
    except Exception as error:
        raise RuntimeError(
            f"Could not download data for {ticker} from Yahoo Finance. "
            "Check your internet connection and try again in a minute. "
            f"(Details: {error})"
        ) from error

    # --- Step 3: stop with a clear message if nothing came back ---
    if data.empty:
        raise ValueError(
            f"No data was downloaded for '{ticker}' between {start} and {end}.\n"
            "Things to check:\n"
            "  - Is the ticker symbol spelled correctly? (examples: SPY, AAPL, MSFT)\n"
            "  - Was the stock market open on those dates? It is closed on\n"
            "    weekends and holidays, and it has no prices for future dates.\n"
            "  - Was the company already on the stock market in that period?\n"
            "  - Is your internet connection working?"
        )

    missing = [column for column in PRICE_COLUMNS if column not in data.columns]
    if missing:
        raise ValueError(f"The data for {ticker} is missing these columns: {missing}")

    # --- Step 4: clean up the table ---
    # Keep only the five price columns, in a fixed order.
    data = data[PRICE_COLUMNS].copy()

    # Yahoo gives each row a date, a time and a timezone. For daily prices we
    # only need the calendar date.
    dates = pd.DatetimeIndex(data.index)
    if dates.tz is not None:
        dates = dates.tz_localize(None)
    data.index = dates.normalize()
    data.index.name = "Date"

    # Make sure the oldest day is first and no day appears twice.
    data = data[~data.index.duplicated(keep="last")].sort_index()

    # --- Step 5: save a CSV copy in data/raw/ ---
    # The file is named after the ticker, for example data/raw/SPY.csv.
    # Downloading the same ticker again replaces the old file.
    config.RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = config.RAW_DATA_DIR / f"{ticker}.csv"
    data.to_csv(csv_path, date_format="%Y-%m-%d")
    log.info("Saved %d days of %s prices to %s", len(data), ticker, csv_path)

    return data


def download_recent_data(ticker, period="5d", interval="5m"):
    """Download the most recent prices in short steps, for the monitor.

    ticker:   the stock symbol, for example "SPY"
    period:   how far back to go, for example "5d" for the last 5 trading days
    interval: how much time one row covers, for example "5m" for 5 minutes

    Returns a pandas DataFrame with one row per interval. The index is the
    start time of each row in New York time, and the columns are Open, High,
    Low, Close and Volume. The last row can be a row that is still in
    progress while the market is open.

    A CSV copy is saved in data/raw/, for example data/raw/SPY_5m.csv, so it
    does not replace the daily file data/raw/SPY.csv.

    Raises ValueError if the ticker is wrong or no data comes back, and
    RuntimeError if Yahoo Finance cannot be reached.
    """
    # --- Step 1: tidy up and check the ticker ---
    ticker = str(ticker).strip().upper()
    if not TICKER_PATTERN.fullmatch(ticker):
        raise ValueError(
            f"'{ticker}' does not look like a ticker symbol. "
            "Use something like SPY, AAPL or MSFT."
        )

    # --- Step 2: download the prices from Yahoo Finance ---
    try:
        data = yf.Ticker(ticker).history(
            period=period,
            interval=interval,
            auto_adjust=True,  # adjust for splits and dividends, as above
            actions=False,
            prepost=False,  # regular trading hours only
        )
    except Exception as error:
        raise RuntimeError(
            f"Could not download data for {ticker} from Yahoo Finance. "
            "Check your internet connection and try again in a minute. "
            f"(Details: {error})"
        ) from error

    # --- Step 3: stop with a clear message if nothing came back ---
    if data.empty:
        raise ValueError(
            f"No data was downloaded for '{ticker}' (period {period}, interval {interval}).\n"
            "Things to check:\n"
            "  - Is the ticker symbol spelled correctly? (examples: SPY, AAPL, MSFT)\n"
            "  - Short intervals only go back a short time. \"1m\" data covers about\n"
            "    a week, and \"5m\" data about two months.\n"
            "  - Is your internet connection working?"
        )
    missing = [column for column in PRICE_COLUMNS if column not in data.columns]
    if missing:
        raise ValueError(f"The data for {ticker} is missing these columns: {missing}")

    # --- Step 4: clean up the table ---
    data = data[PRICE_COLUMNS].copy()
    # Show every time as New York time, where the stock market is, and then
    # drop the time zone label so the times are simple to read and compare.
    times = pd.DatetimeIndex(data.index)
    if times.tz is not None:
        times = times.tz_convert("America/New_York").tz_localize(None)
    data.index = times
    data.index.name = "Datetime"
    data = data[~data.index.duplicated(keep="last")].sort_index()

    # --- Step 5: save a CSV copy in data/raw/ ---
    config.RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = config.RAW_DATA_DIR / f"{ticker}_{interval}.csv"
    data.to_csv(csv_path, date_format="%Y-%m-%d %H:%M:%S")
    log.debug("Saved %d rows of %s %s prices to %s", len(data), ticker, interval, csv_path)

    return data


def preview_market_data(data):
    """Print a quick health check of a price table.

    data: a DataFrame such as the one download_market_data() returns

    Looking at data before using it is a good habit. This shows what the table
    looks like and points out two common problems: missing values and missing
    columns. It only prints, it does not change the data.
    """
    print("\n========== Market data preview ==========")

    # --- 1. The first 5 rows ---
    # head() returns the top of the table: the oldest days.
    print("\n1. First 5 rows (the oldest days):")
    print(data.head())

    # --- 2. The last 5 rows ---
    # tail() returns the bottom of the table: the newest days.
    print("\n2. Last 5 rows (the newest days):")
    print(data.tail())

    # --- 3. The column names ---
    print("\n3. Column names:")
    print("   " + ", ".join(str(column) for column in data.columns))

    # --- 4. The number of rows ---
    # len() counts the rows. Each row is one day the stock market was open.
    print(f"\n4. Number of rows: {len(data)}")
    print("   Each row is one trading day. A full year has about 252 of them.")

    # --- 5. Missing values ---
    # isna() marks every empty cell, and sum() counts them for each column.
    missing_per_column = data.isna().sum()
    total_missing = int(missing_per_column.sum())
    print("\n5. Missing values:")
    if total_missing == 0:
        print("   None found. Every cell has a value.")
    else:
        print(f"   Found {total_missing} missing value(s):")
        for column, count in missing_per_column.items():
            if count > 0:
                print(f"     {column}: {count}")
        print("   Missing values can give wrong results later, so look into")
        print("   these rows before using the data.")

    # --- 6. The columns the bot needs ---
    print("\n6. Required columns:")
    missing_columns = []
    for column in PRICE_COLUMNS:
        if column in data.columns:
            print(f"   {column:<7} found")
        else:
            print(f"   {column:<7} MISSING")
            missing_columns.append(column)
    if missing_columns:
        print(f"   Problem: these columns are missing: {', '.join(missing_columns)}")
    else:
        print(f"   All {len(PRICE_COLUMNS)} required columns are present.")

    print("\n========== End of preview ==========")


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python -m src.data_loader
# It does not run when another file imports from this file.
if __name__ == "__main__":
    today = date.today()
    one_year_ago = today - timedelta(days=365)

    try:
        # Steps 1 and 2: download the last year of SPY prices. The same call
        # also saves the CSV copy, as data/raw/SPY.csv.
        spy_prices = download_market_data("SPY", one_year_ago, today)
    except (ValueError, RuntimeError) as error:
        # Show the friendly message instead of a long technical error.
        print(f"\nSomething went wrong:\n{error}")
    else:
        # Step 3: preview the data that was downloaded.
        preview_market_data(spy_prices)
