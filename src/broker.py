"""Connection to an Alpaca PAPER trading account.

Paper trading means the broker pretends: the prices are real, but the money
is simulated. Nothing in this file can use real money:

- The connection is always opened in paper mode.
- The address in your .env file must be Alpaca's paper trading address, or
  the connection is refused.
- Orders are limited to a few shares, because they are only for testing.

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

from alpaca.common.exceptions import APIError
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest
from dotenv import load_dotenv

# Importing config also checks that TRADING_MODE is "paper".
from src import config  # noqa: F401  (imported for that safety check)
from src.logger import hide_secrets, log_error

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


def submit_paper_order(symbol, qty, side):
    """Send one small market order to the PAPER trading account.

    SAFETY: this is paper trading only. The order uses simulated money. It is
    sent through get_trading_client(), which refuses any address other than
    Alpaca's paper trading address.

    symbol: the stock to trade, for example "SPY"
    qty:    how many shares, more than 0 and at most MAX_TEST_ORDER_QTY
    side:   "BUY" or "SELL"

    Always send the trade through risk_manager.is_trade_allowed() BEFORE
    calling this function. See test_paper_order.py for an example.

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

    # --- Step 2: connect (paper trading only) ---
    client = get_trading_client()
    if client is None:
        return None

    # --- Step 3: say clearly what is about to happen ---
    print(
        f"\nSubmitting a PAPER order (simulated money, not real): "
        f"{side} {qty} share(s) of {symbol} at the market price."
    )

    # --- Step 4: build and send the order ---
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
