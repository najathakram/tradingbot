"""Logging for the trading bot.

A log is a diary of what the bot did. Messages are shown on the screen and
also saved to logs/trading_bot.log, so you can look back at them later.

Use it from any file like this:

    from src.logger import get_logger
    log = get_logger()
    log.info("Something happened")
"""

import logging

from src import config

LOG_FILE = config.LOGS_DIR / "trading_bot.log"


def get_logger() -> logging.Logger:
    """Return the bot's logger, setting it up the first time it is asked for."""
    logger = logging.getLogger("trading_bot")

    # If the logger already has handlers, it was set up earlier. Without this
    # check, every message would be printed once per call to get_logger().
    if logger.handlers:
        return logger

    logger.setLevel(config.LOG_LEVEL)

    # Each line looks like: 2024-01-02 09:30:00 INFO Something happened
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")

    # Handler 1: show messages on the screen.
    screen_handler = logging.StreamHandler()
    screen_handler.setFormatter(formatter)
    logger.addHandler(screen_handler)

    # Handler 2: save the same messages to a file in the logs/ folder.
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(LOG_FILE)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def log_trade(trade_date, ticker, action, shares, price):
    """PLACEHOLDER: record one paper trade.

    Later, this will add a line to a trade log file, for example:
        2024-01-02, SPY, BUY, 10 shares, $470.25
    """
    raise NotImplementedError("log_trade() has not been built yet.")
