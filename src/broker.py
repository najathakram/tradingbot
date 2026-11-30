"""Connection to an Alpaca PAPER trading account.

Paper trading means the broker pretends: the prices are real, but the money
is simulated. Nothing in this file can use real money:

- The connection is always opened in paper mode.
- The address in your .env file must be Alpaca's paper trading address, or
  the connection is refused.
- Orders are limited to a few shares, because they are only for testing.
- An order is only sent for a pending trade that you approved, and only
  after the risk manager has allowed it. submit_paper_order() checks both
  itself, so no other file can skip them.

Before using this file:
1. Create a free Alpaca account and open the PAPER trading dashboard.
2. Create paper API keys there.
3. Copy .env.example to .env and put the keys in .env. Never put keys in the
   code, and never share or commit the .env file.

To test the connection (this does not place an order), run:

    python -m src.broker
"""

import math
import os
import uuid

import pandas as pd
from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, QueryOrderStatus, TimeInForce
from alpaca.trading.requests import GetOrdersRequest, MarketOrderRequest
from dotenv import load_dotenv

# Importing config also checks that TRADING_MODE is "paper".
from src import config
from src.logger import hide_secrets, log_blocked_trade, log_error
from src.pending_trade import load_pending_trade
from src.risk_manager import is_trade_allowed

# Read the .env file so os.getenv() below can see the keys. The keys are only
# ever read from there. They are never written in the code or printed.
load_dotenv()

# The one address this bot is allowed to talk to: Alpaca's PAPER trading API.
PAPER_BASE_URL = "https://paper-api.alpaca.markets"

# Test orders are meant to be tiny. Anything bigger than this is refused.
MAX_TEST_ORDER_QTY = 10


def _looks_unset(value):
    """True if a setting is empty or still the placeholder from .env.example."""
    return not value or value.strip() == "" or "your_" in value or value.endswith("_here")


def get_trading_client():
    """Open a connection to the Alpaca PAPER trading account.

    Returns the connection (a TradingClient), or None if the settings in
    .env are missing or do not point at paper trading. When it returns None
    it has already printed what to fix.
    """
    # --- Step 1: load the three settings from the environment ---
    # .strip() removes spaces or line breaks that were copied by accident.
    api_key = os.getenv("ALPACA_API_KEY", "").strip()
    secret_key = os.getenv("ALPACA_SECRET_KEY", "").strip()
    base_url = os.getenv("ALPACA_BASE_URL", "")

    # --- Step 2: stop with a clear message if a key is missing ---
    missing = [
        name
        for name, value in [("ALPACA_API_KEY", api_key), ("ALPACA_SECRET_KEY", secret_key)]
        if _looks_unset(value)
    ]
    if missing:
        print(
            "\nCannot connect to paper trading: these settings are missing from "
            f"your .env file: {', '.join(missing)}\n"
            "How to fix it:\n"
            "  1. Copy .env.example to a new file named .env (if you have not yet).\n"
            "  2. Log in to Alpaca and switch to the PAPER trading dashboard.\n"
            "  3. Create paper API keys and paste them into .env.\n"
            "Keep the keys in .env only. Do not put them in the code or share them."
        )
        log_error(f"Missing settings: {', '.join(missing)}", location="broker.get_trading_client")
        return None

    # A real key is one unbroken word. A space or a tab inside it means it
    # was pasted wrongly, and sending it would only produce a confusing error.
    broken = [
        name
        for name, value in [("ALPACA_API_KEY", api_key), ("ALPACA_SECRET_KEY", secret_key)]
        if any(character.isspace() for character in value)
    ]
    if broken:
        print(
            f"\nCannot connect: {', '.join(broken)} in your .env file contains a space, a tab "
            "or a line break.\nA key is one unbroken word. Copy it again from the Alpaca "
            "PAPER dashboard."
        )
        log_error(f"Settings contain white space: {', '.join(broken)}", location="broker.get_trading_client")
        return None

    # --- Step 3: confirm the address is the PAPER trading address ---
    # Tidy the address first, so a trailing "/" or "/v2" does not matter.
    tidy_url = base_url.strip().rstrip("/")
    if tidy_url.endswith("/v2"):
        tidy_url = tidy_url[: -len("/v2")]
    if tidy_url != PAPER_BASE_URL:
        print(
            "\nCannot connect: ALPACA_BASE_URL in your .env file is not the paper "
            "trading address.\n"
            f"  It is set to: {_safe_to_show(base_url)}\n"
            f"  It must be:   {PAPER_BASE_URL}\n"
            "This bot only works with paper trading, so it refuses any other address."
        )
        log_error("ALPACA_BASE_URL is not the paper trading address", location="broker.get_trading_client")
        return None

    # --- Step 4: open the connection ---
    # paper=True makes the Alpaca library use the paper trading address. This
    # code never passes any other address to it.
    return TradingClient(api_key=api_key, secret_key=secret_key, paper=True)


def _safe_to_show(address):
    """Return the address for printing, unless it might be something secret."""
    if not address.strip():
        return "(nothing)"
    # Only show it if it really looks like a web address. If a key was pasted
    # into this setting by mistake, it must not be printed.
    if not address.strip().lower().startswith(("http://", "https://")):
        return "(something that is not a web address)"
    return hide_secrets(address.strip())


def _explain_broker_error(error, action):
    """Print a beginner-friendly explanation of a failed broker call."""
    status_code = getattr(error, "status_code", None)
    if status_code in (401, 403):
        hint = (
            "Alpaca did not accept the keys. Check that you copied the PAPER keys "
            "(not the live ones) into .env, with no spaces or quote marks around them."
        )
    elif isinstance(error, APIError):
        hint = "Alpaca refused the request. The details below say why."
    else:
        hint = "Alpaca could not be reached. Check your internet connection and try again."
    # An error message from the network can contain what was sent, so hide
    # any key in it before it is shown or logged.
    details = hide_secrets(error)
    print(f"\nCould not {action}.\n{hint}\nDetails: {details}")
    log_error(f"Could not {action}: {details}", location="broker")


def get_account_info():
    """Read the basic facts about the paper account.

    Returns a dictionary such as:
        {"status": "ACTIVE", "buying_power": 200000.0, "cash": 100000.0,
         "portfolio_value": 100000.0, "currency": "USD", "trading_blocked": False}
    or None if the connection failed (the reason has been printed).
    """
    client = get_trading_client()
    if client is None:
        return None

    try:
        account = client.get_account()
    except Exception as error:  # any failure here should be explained, not crash
        _explain_broker_error(error, "read the paper account")
        return None

    # Alpaca sends numbers as text, so turn them into numbers. status is a
    # small object whose .value is the text, for example "ACTIVE".
    def number(value):
        return float(value) if value is not None else None

    return {
        "status": getattr(account.status, "value", str(account.status)),
        "buying_power": number(account.buying_power),
        "cash": number(account.cash),
        "portfolio_value": number(account.portfolio_value),
        "currency": account.currency,
        "trading_blocked": bool(account.trading_blocked),
    }


def get_positions():
    """Read the shares the paper account holds right now.

    Returns a dictionary such as {"SPY": 3.0, "AAPL": 10.0}. An account that
    holds nothing gives an empty dictionary. Returns None if the positions
    could not be read (the reason has been printed).

    The risk manager needs this to know how big a position already is.
    """
    client = get_trading_client()
    if client is None:
        return None
    try:
        positions = client.get_all_positions()
    except Exception as error:  # explain any failure instead of crashing
        _explain_broker_error(error, "read the paper account's positions")
        return None
    return {position.symbol: float(position.qty) for position in positions}


def _order_side(order):
    """Return "BUY" or "SELL" for an order from Alpaca."""
    return str(getattr(order.side, "value", order.side)).upper()


def get_open_orders():
    """Read the paper orders that were sent but have not been filled yet.

    An order sent while the market is closed waits until it opens. Until then
    it is not a position, but it soon will be, so the risk checks must count it.

    Returns a list of dictionaries such as
        [{"symbol": "SPY", "side": "BUY", "quantity": 1.0}]
    where quantity is the part of the order that is still waiting. Returns
    None if the orders could not be read (the reason has been printed).
    """
    client = get_trading_client()
    if client is None:
        return None
    try:
        orders = client.get_orders(filter=GetOrdersRequest(status=QueryOrderStatus.OPEN, limit=500))
    except Exception as error:  # explain any failure instead of crashing
        _explain_broker_error(error, "read the paper account's open orders")
        return None
    waiting = []
    for order in orders:
        still_waiting = float(order.qty or 0) - float(order.filled_qty or 0)
        if still_waiting > 0:
            waiting.append({"symbol": order.symbol, "side": _order_side(order), "quantity": still_waiting})
    return waiting


def get_shares_for_risk_check(side):
    """Return the shares the risk manager should treat as held, per symbol.

    Orders that are still waiting are counted as if they had already filled:
    - before a BUY:  shares held PLUS shares in waiting BUY orders, so two
      orders in a row cannot add up to more than the position limit.
    - before a SELL: shares held MINUS shares in waiting SELL orders, so the
      same shares cannot be sold twice.

    Returns a dictionary such as {"SPY": 4.0}, or None if the paper account
    could not be read.
    """
    positions = get_positions()
    if positions is None:
        return None
    open_orders = get_open_orders()
    if open_orders is None:
        return None
    shares = dict(positions)
    for order in open_orders:
        if order["side"] != side:
            continue
        change = order["quantity"] if side == "BUY" else -order["quantity"]
        shares[order["symbol"]] = shares.get(order["symbol"], 0.0) + change
    return shares


def count_orders_today():
    """Count the paper orders sent today, according to Alpaca itself.

    "Today" is the trading day in New York. Every order counts, whatever
    happened to it afterwards, which errs on the safe side.

    Returns a whole number, or None if the orders could not be read.
    """
    client = get_trading_client()
    if client is None:
        return None
    # Midnight at the start of today, New York time.
    start_of_day = pd.Timestamp.now(tz="America/New_York").normalize().to_pydatetime()
    try:
        orders = client.get_orders(
            filter=GetOrdersRequest(status=QueryOrderStatus.ALL, after=start_of_day, limit=500)
        )
    except Exception as error:  # explain any failure instead of crashing
        _explain_broker_error(error, "count today's paper orders")
        return None
    return len(orders)


def check_trade_with_live_account(symbol, side, quantity, price):
    """Ask the risk manager about a trade, using the paper account as it is NOW.

    This is the one place where the account value, the shares held, the
    waiting orders and today's order count are gathered for a risk check. The
    monitor, the approval step and submit_paper_order() all use it, so they
    can never disagree about the rules.

    Returns the risk manager's answer, {"allowed": ..., "reason": ...}, or
    None if the paper account could not be read (the reason has been printed).
    """
    account = get_account_info()
    if account is None:
        return None
    if account["portfolio_value"] is None:
        print("\nThe paper account did not report its value, so the risk limits cannot be worked out.")
        log_error("The paper account did not report its value", location="broker.check_trade_with_live_account")
        return None
    shares = get_shares_for_risk_check(side)
    if shares is None:
        return None
    orders_today = count_orders_today()
    if orders_today is None:
        return None

    return is_trade_allowed(
        {"symbol": symbol, "side": side, "price": price, "quantity": quantity},
        account_value=account["portfolio_value"],
        current_positions=shares,
        trades_today=orders_today,
        max_daily_trades=config.MAX_DAILY_TRADES,
        max_position_percent=config.MAX_POSITION_PERCENT,
    )


def _approved_pending_trade_matches(symbol, qty, side):
    """True only if the pending trade is APPROVED and is exactly this order."""
    try:
        pending = load_pending_trade()
    except ValueError:
        return False
    return (
        pending is not None
        and pending["status"] == "APPROVED"
        and str(pending["symbol"]).strip().upper() == symbol
        and pending["side"] == side
        and pending["quantity"] == qty
    )


def submit_paper_order(symbol, qty, side, price):
    """Send one small market order to the PAPER trading account.

    SAFETY: this is paper trading only. The order uses simulated money. It is
    sent through get_trading_client(), which refuses any address other than
    Alpaca's paper trading address.

    symbol: the stock to trade, for example "SPY"
    qty:    how many shares, more than 0 and at most MAX_TEST_ORDER_QTY
    side:   "BUY" or "SELL"
    price:  the latest price of one share, used for the risk check. A market
            order fills at whatever the price is when it runs.

    Before anything is sent, this function itself makes sure that:
    1. the pending trade in pending/pending_trade.json is APPROVED and is
       exactly this order. Only approve_trade.py sets that status, after you
       approve.
    2. the risk manager allows the trade, checked against the paper account
       as it is right now.
    Because both checks are in here, no other file can send an order without
    them.

    Returns the order response from Alpaca, or None if the order was not
    sent (the reason has been printed).
    """
    # --- Step 1: check the inputs before talking to the broker ---
    if not isinstance(symbol, str) or not symbol.strip():
        print("\nOrder not sent: the symbol is missing. Use something like 'SPY'.")
        return None
    symbol = symbol.strip().upper()

    if not isinstance(side, str) or side.strip().upper() not in ("BUY", "SELL"):
        print(f"\nOrder not sent: the side is '{side}', but it must be BUY or SELL.")
        return None
    side = side.strip().upper()

    is_number = isinstance(qty, (int, float)) and not isinstance(qty, bool) and math.isfinite(qty)
    if not is_number or qty <= 0:
        print(f"\nOrder not sent: the quantity is '{qty}', but it must be more than 0.")
        return None
    if qty > MAX_TEST_ORDER_QTY:
        print(
            f"\nOrder not sent: {qty} shares is more than the test limit of "
            f"{MAX_TEST_ORDER_QTY}. Paper test orders are meant to be tiny."
        )
        return None

    # --- Step 2: only an order you approved may be sent ---
    if not config.REQUIRE_APPROVAL or not _approved_pending_trade_matches(symbol, qty, side):
        print(
            "\nOrder not sent: there is no approved pending trade for "
            f"{side} {qty} {symbol}.\nA paper order is only sent after you approve it "
            "with approve_trade.py."
        )
        log_error(
            f"Refused an order with no approved pending trade: {side} {qty} {symbol}",
            location="broker.submit_paper_order",
        )
        return None

    # --- Step 3: the risk manager has the final say, with fresh facts ---
    check = check_trade_with_live_account(symbol, side, qty, price)
    if check is None:
        print("Order not sent: the paper account could not be read for the risk check.")
        return None
    if not check["allowed"]:
        print(f"\nOrder not sent: the risk manager blocked it.\nReason: {check['reason']}")
        log_blocked_trade(symbol, side, qty, price, check["reason"])
        return None

    # --- Step 4: connect (paper trading only) ---
    client = get_trading_client()
    if client is None:
        return None

    # --- Step 5: say clearly what is about to happen ---
    print(
        f"\nSubmitting a PAPER order (simulated money, not real): "
        f"{side} {qty} share(s) of {symbol} at the market price."
    )

    # --- Step 6: build and send the order ---
    # A market order trades at the next available price. "DAY" means it is
    # cancelled at the end of the trading day if it has not been filled.
    # client_order_id is our own unique label for this one order. If the same
    # request ever reaches Alpaca twice, for example after a network retry,
    # Alpaca refuses the second copy because the label was already used.
    order_request = MarketOrderRequest(
        symbol=symbol,
        qty=qty,
        side=OrderSide.BUY if side == "BUY" else OrderSide.SELL,
        time_in_force=TimeInForce.DAY,
        client_order_id=f"tradingbot-{uuid.uuid4().hex}",
    )
    try:
        order = client.submit_order(order_data=order_request)
    except Exception as error:  # explain any failure instead of crashing
        _explain_broker_error(error, f"submit the paper {side} order for {symbol}")
        return None

    status = getattr(order.status, "value", str(order.status))
    print(f"Alpaca accepted the paper order. Its status is '{status}'.")
    print("If the market is closed, the order waits until it opens.")
    return order


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python -m src.broker
# It connects and reads the account. It does NOT place an order.
if __name__ == "__main__":
    print("Connecting to Alpaca paper trading...")
    account_info = get_account_info()

    if account_info is None:
        print("\nNo connection was made. Fix the problem above and run this again.")
    else:
        print("\nConnected to the PAPER trading account.")
        print(f"Account status: {account_info['status']}")
        if account_info["buying_power"] is not None:
            print(f"Buying power:   ${account_info['buying_power']:,.2f} (simulated money)")
        else:
            print("Buying power:   not available")
        if account_info["trading_blocked"]:
            print("Note: Alpaca reports that trading is blocked on this account.")
