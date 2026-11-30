"""The starting point of the trading bot.

Run it from the project root folder:

    python -m src.main

This project is for education only. It is not financial advice, and it does
not trade real money.
"""

# Importing every part of the bot here checks that each file loads without
# errors. Most of them only contain placeholders for now.
from src import (  # noqa: F401  (these are not used yet, on purpose)
    backtester,
    config,
    daily_summary,
    data_loader,
    logger,
    risk_manager,
    strategy,
)


def main():
    """Run the bot.

    Later, this function will run the steps in order:
      1. Download prices           (data_loader.py - built)
      2. Add signals               (strategy.py - placeholder)
      3. Backtest the strategy     (backtester.py - placeholder)
      4. Apply the risk rules      (risk_manager.py - placeholder)
      5. Log the trades            (logger.py - partly built)
      6. Write the daily summary   (daily_summary.py - placeholder)
    """
    print("Beginner trading bot project is ready.")


# Only run main() when this file is started directly, not when it is imported.
if __name__ == "__main__":
    main()
