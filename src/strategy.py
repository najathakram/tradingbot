"""The moving average crossover strategy.

The idea:
- A moving average is the average closing price over the last N days.
- The short average (for example 20 days) follows the price closely.
- The long average (for example 50 days) moves more slowly.
- When the short average crosses ABOVE the long one, that is a BUY signal.
- When the short average crosses BELOW the long one, that is a SELL signal.

The functions below are placeholders. They describe what will be built next.
"""


def add_moving_averages(prices, short_window, long_window):
    """PLACEHOLDER: add the short and long moving averages to the price table.

    prices:       the DataFrame from data_loader.download_market_data()
    short_window: days in the short average, for example 20
    long_window:  days in the long average, for example 50

    Later, this will return the same table with two extra columns.
    """
    raise NotImplementedError("add_moving_averages() has not been built yet.")


def generate_signals(prices_with_averages):
    """PLACEHOLDER: decide on which days to buy and sell.

    Later, this will return the table with a Signal column:
    "BUY", "SELL" or "HOLD" for each day.
    """
    raise NotImplementedError("generate_signals() has not been built yet.")
