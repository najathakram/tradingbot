"""Create ONE tiny test trade and leave it waiting for your approval.

Run it from the project root folder:

    python -m src.test_paper_order

What it does, once, from top to bottom:
1. Connects to the paper account (broker.py).
2. Plans a BUY of 1 share of SPY.
3. Sends that trade to the risk manager (risk_manager.py), together with the
   shares already held, the orders still waiting and today's order count.
4. If the risk manager allows it, saves it as the pending trade
   (pending_trade.py). It does NOT send an order.
5. If the risk manager blocks it, prints and logs the reason.

To send the paper order you then approve it yourself:

    python src/approve_trade.py APPROVE

This is for paper trading only. It uses simulated money. It runs one time and
then stops: there is no loop and nothing here trades automatically.

Like test_strategy_output.py, this is a script you run and read. It is not one
of the automated tests in the tests/ folder.
"""

from src import config
from src.broker import check_trade_with_live_account
from src.data_loader import download_recent_data
from src.logger import log_blocked_trade, log_error
from src.pending_trade import create_pending_trade, pending_trade_exists

# The test trade: one share of a large, heavily traded fund.
TEST_SYMBOL = "SPY"
TEST_QUANTITY = 1
TEST_SIDE = "BUY"


def get_recent_price(symbol):
    """Return the most recent price, to estimate what the order costs."""
    prices = download_recent_data(symbol, config.DATA_PERIOD, config.DATA_INTERVAL)
    return round(float(prices["Close"].iloc[-1]), 2)


def run_paper_order_test():
    """Run the test once. Returns "pending_created", "blocked" or "failed"."""
    # One pending trade at a time.
    if pending_trade_exists():
        print("A pending trade is already waiting. Decide on it first:  python src/approve_trade.py")
        return "failed"

    # --- Steps 1 and 2: plan a tiny BUY order ---
    print(f"Step 1: planning to {TEST_SIDE} {TEST_QUANTITY} share of {TEST_SYMBOL}...")
    try:
        price = get_recent_price(TEST_SYMBOL)
    except (ValueError, RuntimeError) as error:
        print(f"\nCould not get a recent price for {TEST_SYMBOL}:\n{error}")
        log_error(f"No recent price for {TEST_SYMBOL}: {error}", location="test_paper_order")
        return "failed"
    print(f"        Most recent price: ${price:,.2f}")

    # --- Step 3: send the trade through the risk manager ---
    # This connects to the paper account and reads its value, its shares and
    # today's orders before asking the risk manager.
    print("Step 2: connecting to the paper account and asking the risk manager...")
    check = check_trade_with_live_account(TEST_SYMBOL, TEST_SIDE, TEST_QUANTITY, price)
    if check is None:
        # broker.py has already printed what went wrong.
        log_error("Paper order test stopped: the paper account could not be read", location="test_paper_order")
        return "failed"

    # --- Step 5: if blocked, print the reason and stop ---
    if not check["allowed"]:
        print(f"\nBLOCKED by the risk manager. Nothing was saved or sent.\nReason: {check['reason']}")
        log_blocked_trade(TEST_SYMBOL, TEST_SIDE, TEST_QUANTITY, price, check["reason"])
        return "blocked"
    print(f"        Allowed. {check['reason']}")

    # --- Step 4: save it as the pending trade. This is NOT an order. ---
    trade = {"symbol": TEST_SYMBOL, "signal": "TEST", "side": TEST_SIDE, "quantity": TEST_QUANTITY, "price": price}
    create_pending_trade(trade, check)
    print("\nStep 3: pending paper trade created. Approval required. Nothing has been ordered.")
    print("        To send it:     python src/approve_trade.py APPROVE")
    print("        To discard it:  python src/approve_trade.py REJECT")
    return "pending_created"


# Only run when this file is started directly, not when it is imported.
if __name__ == "__main__":
    print("=== Paper order test (simulated money only) ===\n")
    result = run_paper_order_test()
    print(f"\nResult: {result}")
