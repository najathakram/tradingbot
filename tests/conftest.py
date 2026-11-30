"""Shared test setup. pytest loads this file before any test file."""

import logging

# Give the bot's logger a do-nothing handler before the tests import any code
# from src/. get_logger() then sees it is "already set up" and adds nothing, so
# running the tests does not write test messages into logs/trading_bot.log.
logging.getLogger("trading_bot").addHandler(logging.NullHandler())
