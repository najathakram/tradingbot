"""Show what the moving average crossover strategy does with SPY prices.

Run it from the project root folder:

    python -m src.test_strategy_output

This is a script for looking at the strategy's output with your own eyes. It
is different from the automated tests in the tests/ folder, which check the
code by themselves when you run "python -m pytest".

It only reads prices and prints signals. It never places trades.
"""

from datetime import date, timedelta

import pandas as pd

from src import config
from src.data_loader import download_market_data
from src.strategy import generate_signals

# Where data_loader.py saves the SPY prices.
SPY_CSV_PATH = config.RAW_DATA_DIR / "SPY.csv"

# The columns to show when printing rows.
COLUMNS_TO_SHOW = ["Close", "short_ma", "long_ma", "signal"]


def load_spy_data():
    """Return SPY prices: from the saved CSV if there is one, else downloaded."""
    # --- Step 1: use the saved CSV file if it exists ---
    if SPY_CSV_PATH.exists():
        print(f"Loading SPY data from {SPY_CSV_PATH}")
        # index_col="Date" uses the Date column as the row labels, and
        # parse_dates=True turns the text "2024-01-02" into a real date.
        return pd.read_csv(SPY_CSV_PATH, index_col="Date", parse_dates=True)

    # --- Step 2: otherwise download the last year of prices ---
    # download_market_data() also saves the CSV, so the next run of this
    # script will find the file and skip the download.
    print(f"{SPY_CSV_PATH} was not found, so downloading SPY data instead.")
    today = date.today()
    one_year_ago = today - timedelta(days=365)
    return download_market_data("SPY", one_year_ago, today)


def show_strategy_output():
    """Load SPY prices, run the strategy, and print the results."""
    # --- Steps 1 and 2: get the prices ---
    spy_prices = load_spy_data()
    print(
        f"Using {len(spy_prices)} days of prices, "
        f"from {spy_prices.index[0].date()} to {spy_prices.index[-1].date()}."
    )

    # --- Step 3: run the strategy ---
    # This adds the short_ma, long_ma and signal columns. The window sizes
    # come from config.py (20 and 50 days unless your .env file says otherwise).
    result = generate_signals(spy_prices, config.SHORT_WINDOW, config.LONG_WINDOW)
    print(
        f"Ran the strategy with a {config.SHORT_WINDOW}-day short average "
        f"and a {config.LONG_WINDOW}-day long average."
    )

    # Round the prices to 2 decimal places so the tables are easier to read.
    # This only changes what is printed, not the calculations above.
    table = result[COLUMNS_TO_SHOW].round(2)

    # --- Step 4: print every row where the signal is BUY or SELL ---
    # isin() is True for the rows whose signal is one of the listed values.
    signal_rows = table[table["signal"].isin(["BUY", "SELL"])]
    print("\n--- All BUY and SELL signals ---")
    if signal_rows.empty:
        print("There are no BUY or SELL signals in this data.")
    else:
        # to_string() prints every row. A plain print() of a long table would
        # hide the middle rows behind "...".
        print(signal_rows.to_string())

    # --- Steps 5 and 6: count the signals ---
    # Comparing the column with "BUY" gives True or False for each row, and
    # sum() counts the True ones.
    buy_count = int((result["signal"] == "BUY").sum())
    sell_count = int((result["signal"] == "SELL").sum())
    print("\n--- Signal counts ---")
    print(f"Total BUY signals:  {buy_count}")
    print(f"Total SELL signals: {sell_count}")

    # --- Step 7: print the last 10 rows ---
    # tail(10) returns the 10 newest days.
    print("\n--- Last 10 rows ---")
    print(table.tail(10).to_string())

    print("\nThese are signals on past prices, for learning. They are not advice.")


# Only run when this file is started directly, not when it is imported.
if __name__ == "__main__":
    try:
        show_strategy_output()
    except (ValueError, RuntimeError) as error:
        # Problems such as "no internet" or "no Close column" arrive here.
        # Show the friendly message instead of a long technical error.
        print(f"\nSomething went wrong:\n{error}")
