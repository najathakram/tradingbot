"""Basic risk management for paper trading.

Risk management is the set of rules that limit how much can go wrong. Every
trade, simulated or paper, should pass through here BEFORE it happens.

Use it from other files like this:

    from src.risk_manager import calculate_position_size, is_trade_allowed

    quantity = calculate_position_size(account_value=10000, price=50)
    check = is_trade_allowed(
        {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": quantity},
        account_value=10000,
    )
    if check["allowed"]:
        ...  # go ahead with the simulated or paper trade
    else:
        print(check["reason"])

To see the examples at the bottom of this file, run from the project root:

    python -m src.risk_manager

This is for paper trading education only. These rules do not make trading
safe. They only stop the most obvious mistakes.
"""

import math

# The only two kinds of trade the bot understands.
VALID_SIDES = ["BUY", "SELL"]


def _is_positive_number(value):
    """True for a real number above zero. False for None, text, NaN or 0."""
    # bool is technically a number in Python (True == 1), so rule it out.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value > 0


def calculate_position_size(account_value, price, max_position_percent=0.10):
    """Work out how many whole shares one position may hold.

    account_value:        what the whole account is worth (cash plus shares)
    price:                the price of one share
    max_position_percent: the largest share of the account allowed in one
                          position. 0.10 means 10%.

    Returns a whole number of shares. Returns 0 if the price, the account
    value or the percentage cannot be used.

    Example: a $10,000 account with a 10% limit may put $1,000 into one
    position. At $50 a share that is 20 shares.
    """
    # Refuse to guess when an input is missing, zero or negative.
    if not _is_positive_number(account_value):
        return 0
    if not _is_positive_number(price):
        return 0
    if not _is_positive_number(max_position_percent):
        return 0

    # Step 1: the most money allowed in one position.
    max_dollars = account_value * max_position_percent

    # Step 2: how many whole shares that buys. math.floor() rounds down,
    # because rounding up would go over the limit.
    return math.floor(max_dollars / price)


def is_trade_allowed(
    trade,
    account_value,
    current_positions=None,
    trades_today=0,
    max_daily_trades=3,
    max_position_percent=0.10,
):
    """Decide whether a trade may go ahead.

    trade:                a dictionary with "symbol", "side", "price" and
                          "quantity", for example
                          {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 10}
    account_value:        what the whole account is worth
    current_positions:    shares already held, as {"SPY": 5}. None means none.
    trades_today:         how many trades were already made today
    max_daily_trades:     the most trades allowed in one day
    max_position_percent: the largest share of the account allowed in one
                          position. 0.10 means 10%.

    Returns a dictionary:
        {"allowed": True or False, "reason": "a plain explanation"}

    The checks run in order and the first one that fails blocks the trade.
    """
    # Remember whether positions were given at all: None means "not known",
    # which is different from an empty dictionary meaning "holding nothing".
    positions_known = current_positions is not None
    if current_positions is None:
        current_positions = {}

    # --- Check 1: the trade itself must be complete and sensible ---
    if not isinstance(trade, dict):
        return _blocked("The trade is not a dictionary, so it cannot be checked.")

    symbol = trade.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        return _blocked("The trade has no symbol, so it is not clear what to trade.")

    side = trade.get("side")
    if side not in VALID_SIDES:
        return _blocked(f"The side is '{side}', but it must be BUY or SELL.")

    price = trade.get("price")
    if not _is_positive_number(price):
        return _blocked("The price is missing or not above 0, so the trade cannot be valued.")

    quantity = trade.get("quantity")
    if not _is_positive_number(quantity):
        return _blocked("The quantity is missing or not above 0. A trade needs at least 1 share.")

    # --- Check 2: the account must have a known, positive value ---
    if not _is_positive_number(account_value):
        return _blocked("The account value is missing or not above 0, so the limits cannot be worked out.")

    # --- Check 3: not too many trades in one day ---
    # Trading again and again in one day is a common way to turn a small
    # mistake into a big one.
    if trades_today >= max_daily_trades:
        return _blocked(
            f"The daily limit of {max_daily_trades} trades has been reached "
            f"({trades_today} made today). Try again on another day."
        )

    shares_held = current_positions.get(symbol, 0)

    if side == "BUY":
        # --- Check 4: one position must not grow too large ---
        # Count the shares already held plus the ones this trade would add.
        position_value = (shares_held + quantity) * price
        max_dollars = account_value * max_position_percent
        # The tiny extra allowance stops rounding inside the computer from
        # blocking a trade that sits exactly on the limit.
        if position_value > max_dollars * (1 + 1e-9):
            return _blocked(
                f"The position would be worth ${position_value:,.2f}, which is more than "
                f"the limit of ${max_dollars:,.2f} ({max_position_percent:.0%} of the "
                f"${account_value:,.2f} account)."
            )
    else:
        # --- Check 5: you cannot sell shares you do not have ---
        # Selling is not held to the position limit, because selling makes a
        # position smaller. This check only runs when positions were given.
        if positions_known and quantity > shares_held:
            return _blocked(
                f"The trade would sell {quantity} shares of {symbol}, but only "
                f"{shares_held} are held."
            )

    return {"allowed": True, "reason": "The trade passed every risk check."}


def _blocked(reason):
    """Build the answer for a trade that is not allowed."""
    return {"allowed": False, "reason": reason}


# --- Simple test examples ---
# This part only runs when you start this file directly with:
#     python -m src.risk_manager
if __name__ == "__main__":
    print("=== calculate_position_size ===")
    print("$10,000 account, $50 share, 10% limit ->", calculate_position_size(10000, 50), "shares")
    print("$10,000 account, $700 share, 10% limit ->", calculate_position_size(10000, 700), "shares")
    print("$10,000 account, $1,500 share, 10% limit ->", calculate_position_size(10000, 1500), "shares")
    print("Price of 0 ->", calculate_position_size(10000, 0), "shares")
    print("Account value missing ->", calculate_position_size(None, 50), "shares")

    print("\n=== is_trade_allowed ===")
    examples = [
        ("A small buy", {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 10}, {}),
        ("A buy that is too big", {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 100}, {}),
        ("No symbol", {"side": "BUY", "price": 50, "quantity": 10}, {}),
        ("A side that is not BUY or SELL", {"symbol": "SPY", "side": "HOLD", "price": 50, "quantity": 10}, {}),
        ("A price of 0", {"symbol": "SPY", "side": "BUY", "price": 0, "quantity": 10}, {}),
        ("A quantity of 0", {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 0}, {}),
        (
            "Too many trades today",
            {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 10},
            {"trades_today": 3},
        ),
        (
            "Adding to a position that is already at the limit",
            {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 10},
            {"current_positions": {"SPY": 15}},
        ),
        (
            "Selling shares that are held",
            {"symbol": "SPY", "side": "SELL", "price": 50, "quantity": 15},
            {"current_positions": {"SPY": 15}},
        ),
    ]
    for title, example_trade, extra in examples:
        answer = is_trade_allowed(example_trade, account_value=10000, **extra)
        verdict = "ALLOWED" if answer["allowed"] else "BLOCKED"
        print(f"{title}: {verdict}\n    {answer['reason']}")
