"""The moving average crossover strategy.

Use it from other files like this:

    from src.strategy import generate_signals
    prices_with_signals = generate_signals(prices)

To try it on its own, run this from the project root folder:

    python -m src.data_loader     (once, to download SPY prices)
    python -m src.strategy

This file only looks at prices and labels days BUY, SELL or HOLD. It never
places trades. A plain-English explanation of the strategy is at the bottom.
"""

import pandas as pd

from src import config


def generate_signals(data, short_window=20, long_window=50):
    """Add moving averages and BUY / SELL / HOLD signals to a price table.

    data:         a DataFrame with a Close column, one row per trading day,
                  oldest day first (what download_market_data() returns)
    short_window: how many days go into the short moving average
    long_window:  how many days go into the long moving average

    Returns a copy of the table with three new columns:
        short_ma  the short moving average of Close
        long_ma   the long moving average of Close
        signal    "BUY", "SELL" or "HOLD"

    The table you pass in is left unchanged.
    Raises ValueError if the data or the window sizes cannot be used.
    """
    # --- Step 1: check the inputs ---
    # The strategy is built on closing prices, so stop if they are not there.
    if "Close" not in data.columns:
        raise ValueError(
            "The data has no 'Close' column, so the strategy cannot run.\n"
            f"The columns it does have are: {list(data.columns)}\n"
            "Use the table that download_market_data() returns."
        )

    # The windows are numbers of days, so they must be whole numbers of at
    # least 1, and "short" really has to be shorter than "long".
    if not isinstance(short_window, int) or not isinstance(long_window, int):
        raise ValueError("short_window and long_window must be whole numbers, such as 20 and 50.")
    if short_window < 1 or long_window < 1:
        raise ValueError("short_window and long_window must be at least 1.")
    if short_window >= long_window:
        raise ValueError(
            f"short_window ({short_window}) must be smaller than long_window ({long_window})."
        )

    # The long average needs long_window days before it has its first value,
    # and a crossover needs at least one more day after that.
    if len(data) <= long_window:
        raise ValueError(
            f"The data has {len(data)} days, but this strategy needs more than "
            f"{long_window} (the long_window). Download a longer date range or "
            "use smaller windows."
        )

    # Work on a copy so the table that was passed in is not changed.
    data = data.copy()

    # --- Step 2: calculate the two moving averages ---
    # rolling(20).mean() is the average of that day's Close and the 19 days
    # before it. The first rows are empty (NaN) because there are not yet
    # enough earlier days to average.
    data["short_ma"] = data["Close"].rolling(window=short_window).mean()
    data["long_ma"] = data["Close"].rolling(window=long_window).mean()

    # --- Step 3: work out the trend on each day ---
    # "up" when the short average is above the long one, "down" when below.
    trend = pd.Series(None, index=data.index, dtype="object")
    trend[data["short_ma"] > data["long_ma"]] = "up"
    trend[data["short_ma"] < data["long_ma"]] = "down"
    # Some days have no trend yet: the early rows where an average is still
    # empty, and the rare day the two averages are exactly equal. ffill()
    # ("forward fill") gives those days the trend of the day before, so a tie
    # is not mistaken for a change of direction.
    trend = trend.ffill()

    # shift(1) moves everything down one row, giving each day the trend of the
    # day before it.
    previous_trend = trend.shift(1)

    # --- Step 4: turn changes of trend into signals ---
    # Start with HOLD on every day, then mark only the days the trend flips.
    # Because a signal needs a flip, the days after a crossover stay HOLD
    # instead of repeating BUY (or SELL) every day.
    data["signal"] = "HOLD"
    data.loc[(trend == "up") & (previous_trend == "down"), "signal"] = "BUY"
    data.loc[(trend == "down") & (previous_trend == "up"), "signal"] = "SELL"

    return data


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python -m src.strategy
# It reads the SPY prices saved by data_loader.py and shows the signals.
if __name__ == "__main__":
    csv_path = config.RAW_DATA_DIR / "SPY.csv"

    if not csv_path.exists():
        print("No SPY data found yet. Download it first with:")
        print("    python -m src.data_loader")
    else:
        # Read the saved prices, using the Date column as the row labels.
        spy_prices = pd.read_csv(csv_path, index_col="Date", parse_dates=True)

        try:
            result = generate_signals(spy_prices, config.SHORT_WINDOW, config.LONG_WINDOW)
        except ValueError as error:
            print(f"Something went wrong:\n{error}")
        else:
            # Keep only the days with a BUY or SELL signal.
            signal_days = result[result["signal"] != "HOLD"]
            print(
                f"Checked {len(result)} days of SPY prices with a "
                f"{config.SHORT_WINDOW}-day and a {config.LONG_WINDOW}-day moving average."
            )
            print(f"Found {len(signal_days)} BUY/SELL signals:\n")
            print(signal_days[["Close", "short_ma", "long_ma", "signal"]].round(2))
            print("\nThese are signals on past prices for learning. They are not advice.")


# =============================================================================
# HOW THIS STRATEGY WORKS
# =============================================================================
#
# A moving average is the average closing price over the last N days. It
# smooths out the daily ups and downs so the general direction is easier to
# see.
#
#   short_ma (20 days)  follows the price closely and reacts quickly.
#   long_ma  (50 days)  moves slowly and shows the longer-term direction.
#
# The strategy watches for the two lines crossing:
#
#   BUY   the short average crosses ABOVE the long average.
#         Recent prices have become stronger than the longer-term average,
#         which may be the start of an upward trend.
#
#   SELL  the short average crosses BELOW the long average.
#         Recent prices have become weaker than the longer-term average,
#         which may be the start of a downward trend.
#
#   HOLD  every other day. Nothing changed, so do nothing.
#
# A small example, using 2-day and 3-day averages to keep it short:
#
#   Day   Close   short_ma   long_ma   signal
#    1     10       -          -       HOLD   (not enough days yet)
#    2      9      9.50        -       HOLD   (not enough days yet)
#    3      8      8.50       9.00     HOLD   (short is below long)
#    4      7      7.50       8.00     HOLD   (still below)
#    5     10      8.50       8.33     BUY    (short crossed above long)
#    6     12     11.00       9.67     HOLD   (still above: no repeat BUY)
#    7     14     13.00      12.00     HOLD   (still above)
#    8     13     13.50      13.00     HOLD   (still above)
#    9      9     11.00      12.00     SELL   (short crossed below long)
#
# Things to keep in mind:
#
# - Only the day of the crossing gets a signal. The first day that both
#   averages exist is never a signal either, because there is no earlier day
#   to compare it with.
# - The signal for a day uses that day's closing price, so it is only known
#   after the market has closed. The earliest you could act on it is the
#   next trading day.
# - Moving averages look backwards, so signals arrive late: after a trend
#   has already started, and after it has already turned.
# - When prices move sideways, the lines cross back and forth and produce
#   many small losing trades. This is called a "whipsaw".
# - This is a classic strategy for learning how trading rules are built and
#   tested. It is not a recommendation to buy or sell anything.
