"""Basic risk management.

Risk management is the set of rules that limit how much can be lost. The rules
this project will use (the numbers live in config.py):
- Never put more than a set share of the account into one stock.
- Sell a position if it falls a set percentage below the price paid.
- Stop trading for the day once the day's loss passes a set limit.

The functions below are placeholders. They describe what will be built next.
"""


def calculate_position_size(cash, price, max_position_pct):
    """PLACEHOLDER: work out how many shares may be bought.

    Later, this will return a whole number of shares, so that the position
    costs no more than max_position_pct of the available cash.
    """
    raise NotImplementedError("calculate_position_size() has not been built yet.")


def stop_loss_triggered(entry_price, current_price, stop_loss_pct):
    """PLACEHOLDER: check whether a position has fallen too far.

    Later, this will return True when current_price is more than
    stop_loss_pct below entry_price, meaning the position should be sold.
    """
    raise NotImplementedError("stop_loss_triggered() has not been built yet.")


def daily_loss_limit_reached(start_of_day_value, current_value, max_daily_loss_pct):
    """PLACEHOLDER: check whether trading should stop for the day.

    Later, this will return True when the account has lost more than
    max_daily_loss_pct since the start of the day.
    """
    raise NotImplementedError("daily_loss_limit_reached() has not been built yet.")
