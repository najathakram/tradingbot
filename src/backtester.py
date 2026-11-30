"""The backtester.

Backtesting means replaying a strategy on past prices to see how it would have
done. It uses pretend money and old data only. A good backtest result does not
mean the strategy will work in the future.

The function below is a placeholder. It describes what will be built next.
"""


def run_backtest(prices_with_signals, starting_cash):
    """PLACEHOLDER: replay the strategy's signals day by day.

    prices_with_signals: the table from strategy.generate_signals()
    starting_cash:       pretend money to start with, for example 10000

    Later, this will return the results: the list of pretend trades, the final
    account value, and how that compares with simply buying and holding.
    """
    raise NotImplementedError("run_backtest() has not been built yet.")
