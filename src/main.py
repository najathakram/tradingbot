"""The starting point of the trading bot.

Run it from the project root folder:

    python -m src.main

This project is for education only. It is not financial advice, and it does
not trade real money.
"""

# Importing every part of the bot here checks that each file loads without
# errors. The broker is left out on purpose: it is only needed for paper
# trading.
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

    Each part of the bot is built and can be run on its own (see the
    README). This function does not connect them yet. Later it will run one
    day's steps in order:
      1. Download prices            (data_loader.py)
      2. Work out today's signal    (strategy.py) and log it (logger.py)
      3. Ask the risk manager       (risk_manager.py)
      4. Send a paper order if allowed (broker.py)
      5. Write the daily summary    (daily_summary.py)
    """
    print("Beginner trading bot project is ready.")


# Only run main() when this file is started directly, not when it is imported.
if __name__ == "__main__":
    main()
