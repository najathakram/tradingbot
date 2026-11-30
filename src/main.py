"""The starting point of the trading bot.

Run it from the project root folder:

    python src/main.py

What it does depends on MODE in your .env file (see config.py):

    monitor   keep watching for a BUY signal and create a pending trade for
              you to approve (the default)
    once      check the signal one time, log it, write the daily summary, stop
    backtest  replay the strategy on past prices with simulated cash

None of these sends an order. A paper order is only sent by approve_trade.py
after you approve. There is no real-money mode.

This project is for education only. It is not financial advice.
"""

# These lines let you run this file with "python src/main.py".
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from datetime import date, timedelta

from src import backtester, config, daily_summary, data_loader, monitor, strategy
from src.logger import log_error


def run_once():
    """Check the signal one time, then write the daily summary."""
    print(f"Checking {config.TICKER} once...")
    try:
        monitor.check_once()
    except (ValueError, RuntimeError, OSError) as error:
        print(f"The check failed:\n{error}")
        log_error(f"The single check failed: {error}", location="main.run_once")
    summary = daily_summary.generate_daily_summary()
    print(f"Daily summary written to {summary['report_path']}")


def run_backtest_mode():
    """Backtest the strategy on the last year of daily prices for TICKER."""
    today = date.today()
    try:
        prices = data_loader.download_market_data(config.TICKER, today - timedelta(days=365), today)
        signals = strategy.generate_signals(prices, config.SHORT_WINDOW, config.LONG_WINDOW)
        results = backtester.run_backtest(
            signals,
            config.STARTING_CASH,
            symbol=config.TICKER,
            max_position_percent=config.MAX_POSITION_PERCENT,
            max_daily_trades=config.MAX_DAILY_TRADES,
        )
    except (ValueError, RuntimeError) as error:
        print(f"The backtest could not run:\n{error}")
        return
    backtester.print_backtest_summary(results)


def main():
    """Start the bot in the mode chosen in config.py."""
    print("Beginner trading bot project is ready.")
    print(f"Mode: {config.MODE}. Paper trading only. Orders need your approval.")

    if config.MODE == "monitor":
        monitor.run_monitor()
    elif config.MODE == "once":
        run_once()
    elif config.MODE == "backtest":
        run_backtest_mode()


# Only run main() when this file is started directly, not when it is imported.
if __name__ == "__main__":
    main()
