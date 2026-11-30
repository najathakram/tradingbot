"""Send ONE tiny test order to the Alpaca PAPER trading account.

Run it from the project root folder:

    python -m src.test_paper_order

What it does, once, from top to bottom:
1. Connects to the paper account (broker.py).
2. Plans a BUY of 1 share of SPY.
3. Sends that trade to the risk manager (risk_manager.py), together with
   the shares already held and the number of trades already made today.
4. If the risk manager allows it, submits the paper order.
5. Logs what happened (logger.py).
6. If the risk manager blocks it, prints the reason and sends nothing.

This is for paper trading only. It uses simulated money. It runs one time and
then stops: there is no loop and nothing here trades automatically.

Like test_strategy_output.py, this is a script you run and read. It is not one
of the automated tests in the tests/ folder.
"""

from datetime import date, timedelta

from src import config
from src.broker import get_account_info, get_positions, submit_paper_order
from src.data_loader import download_market_data
from src.logger import count_trades_today, log_blocked_trade, log_error, log_trade
from src.risk_manager import is_trade_allowed

# The test order: one share of a large, heavily traded fund.
TEST_SYMBOL = "SPY"
TEST_QUANTITY = 1
TEST_SIDE = "BUY"


def get_recent_price(symbol):
    """Return the most recent closing price, to estimate what the order costs.

    A market order fills at whatever the price is when it runs, so this is
    only an estimate. It is close enough for the risk check.
    """
    today = date.today()
    prices = download_market_data(symbol, today - timedelta(days=365), today)
    return float(prices["Close"].iloc[-1])


def run_paper_order_test():
    """Run the test once. Returns "submitted", "blocked" or "failed"."""
    # --- Step 1: load the broker connection ---
    print("Step 1: connecting to the paper account...")
    account = get_account_info()
    if account is None:
        # broker.py has already printed what went wrong.
        log_error("Paper order test stopped: no broker connection", location="test_paper_order")
        return "failed"
    if account["portfolio_value"] is None:
        print("\nThe paper account did not report its value, so the risk limits cannot be worked out.")
        log_error("Paper order test stopped: no account value", location="test_paper_order")
        return "failed"
    print(f"        Connected. Account value: ${account['portfolio_value']:,.2f} (simulated money)")

    # The shares already held count towards the position limit.
    positions = get_positions()
    if positions is None:
        log_error("Paper order test stopped: positions could not be read", location="test_paper_order")
        return "failed"
    print(f"        Shares of {TEST_SYMBOL} already held: {positions.get(TEST_SYMBOL, 0):g}")

    # --- Step 2: plan a tiny BUY order ---
    print(f"Step 2: planning to {TEST_SIDE} {TEST_QUANTITY} share of {TEST_SYMBOL}...")
    try:
        price = get_recent_price(TEST_SYMBOL)
    except (ValueError, RuntimeError) as error:
        print(f"\nCould not get a recent price for {TEST_SYMBOL}:\n{error}")
        log_error(f"No recent price for {TEST_SYMBOL}: {error}", location="test_paper_order")
        return "failed"
    trade = {"symbol": TEST_SYMBOL, "side": TEST_SIDE, "price": price, "quantity": TEST_QUANTITY}
    print(f"        Most recent closing price: ${price:,.2f}")

    # --- Step 3: send the trade through the risk manager first ---
    print("Step 3: asking the risk manager...")
    try:
        # How many paper trades were already logged today.
        trades_today = count_trades_today()
    except ValueError as error:
        # If the count cannot be trusted, do not trade.
        print(f"\nNo order was sent, because today's trades could not be counted:\n{error}")
        log_error(f"Paper order test stopped: {error}", location="test_paper_order")
        return "failed"
    check = is_trade_allowed(
        trade,
        account_value=account["portfolio_value"],
        current_positions=positions,
        trades_today=trades_today,
        max_daily_trades=config.MAX_DAILY_TRADES,
        max_position_percent=config.MAX_POSITION_PCT,
    )

    # --- If blocked: print the reason and send nothing (point 6 above) ---
    if not check["allowed"]:
        print(f"\nBLOCKED by the risk manager. No order was sent.\nReason: {check['reason']}")
        log_blocked_trade(TEST_SYMBOL, TEST_SIDE, TEST_QUANTITY, price, check["reason"])
        return "blocked"
    print(f"        Allowed. {check['reason']}")

    # --- Step 4: allowed, so submit the paper order ---
    print("Step 4: submitting the paper order...")
    order = submit_paper_order(TEST_SYMBOL, TEST_QUANTITY, TEST_SIDE)

    # --- Step 5: log the result ---
    if order is None:
        # broker.py has already printed and logged the error.
        log_trade(TEST_SYMBOL, TEST_SIDE, TEST_QUANTITY, price, status="failed", notes="paper order was not accepted")
        return "failed"

    status = getattr(order.status, "value", str(order.status))
    log_trade(
        TEST_SYMBOL,
        TEST_SIDE,
        TEST_QUANTITY,
        price,
        status="submitted",
        notes=f"paper order {order.id}, broker status {status}, price is the last close (an estimate)",
    )
    print("\nStep 5: logged the paper order in logs/trades.csv.")
    print("You can see it in the Alpaca PAPER dashboard under Orders.")
    return "submitted"


# Only run when this file is started directly, not when it is imported.
if __name__ == "__main__":
    print("=== Paper order test (simulated money only) ===\n")
    result = run_paper_order_test()
    print(f"\nResult: {result}")
