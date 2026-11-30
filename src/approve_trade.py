"""Approve or reject the pending paper trade.

This is the ONLY file that can lead to a paper order being sent, and it only
does so after an explicit decision.

Run it from the project root folder:

    python src/approve_trade.py            show the pending trade
    python src/approve_trade.py APPROVE    approve it: send the paper order
    python src/approve_trade.py REJECT     reject it: send nothing

Run in a terminal with no word after it, it shows the trade and then asks you
to type APPROVE or REJECT.

What happens on APPROVE:
1. The pending trade must still be waiting and must not be too old.
2. The risk manager is asked again, using the paper account and the price as
   they are now. If it blocks the trade, nothing is sent.
3. The paper order is sent, the trade is logged, the pending trade is
   cleared, and the daily summary is written.

What happens on REJECT:
No order is sent. The rejection is logged, the pending trade is cleared, and
the daily summary is written.

The word must be exactly APPROVE or REJECT, in capital letters. Anything else
changes nothing.

This is for paper trading only. It uses simulated money. Whether to approve
is your decision. This script does not tell you what to do.
"""

# These lines let you run this file with "python src/approve_trade.py".
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
from src.broker import check_trade_with_live_account, submit_paper_order
from src.daily_summary import generate_daily_summary
from src.data_loader import download_recent_data
from src.logger import log_blocked_trade, log_error, log_trade
from src.pending_trade import (
    STARTING_STATUS,
    clear_pending_trade,
    describe_pending_trade,
    is_expired,
    load_pending_trade,
    update_pending_trade_status,
)

# The only two words that decide anything. They must be typed exactly.
APPROVE_WORD = "APPROVE"
REJECT_WORD = "REJECT"


def get_latest_price(symbol):
    """Return the most recent price, to check the trade against again."""
    prices = download_recent_data(symbol, config.DATA_PERIOD, config.DATA_INTERVAL)
    return round(float(prices["Close"].iloc[-1]), 2)


def finish(pending, status, log_status=None, notes=""):
    """Close a pending trade: log it, mark it, clear it, write the summary.

    status:     the final status of the pending trade, for example "REJECTED"
    log_status: the word written to logs/trades.csv, if the outcome belongs there
    """
    if log_status:
        log_trade(pending["symbol"], pending["side"], pending["quantity"], pending["price"], log_status, notes)
    update_pending_trade_status(status)
    clear_pending_trade()
    summary = generate_daily_summary()
    print(f"The pending trade was cleared. Daily summary written to {summary['report_path']}.")
    print("The monitor will alert on new signals again.")


def approve(pending):
    """Handle an APPROVE decision. Returns what happened."""
    # --- Step 1: ask the risk manager again, with fresh facts ---
    # The account, the shares held and the price may all have changed since
    # the monitor created the pending trade.
    try:
        price = get_latest_price(pending["symbol"])
    except (ValueError, RuntimeError) as error:
        print(f"\nThe latest price could not be read, so nothing was sent:\n{error}")
        log_error(f"Approval stopped, no price: {error}", location="approve_trade.approve")
        return "unchecked"

    check = check_trade_with_live_account(pending["symbol"], pending["side"], pending["quantity"], price)
    if check is None:
        print("The paper account could not be read, so nothing was sent. The trade is still pending.")
        return "unchecked"
    if not check["allowed"]:
        print(f"\nBLOCKED by the risk manager. Nothing was sent.\nReason: {check['reason']}")
        log_blocked_trade(pending["symbol"], pending["side"], pending["quantity"], price, check["reason"])
        finish(pending, "BLOCKED")
        return "blocked"
    print(f"The risk manager allows it. The latest price is ${price:,.2f}.")

    # --- Step 2: mark it APPROVED, then send the paper order ---
    # broker.py refuses to send an order unless the pending trade is marked
    # APPROVED, and it runs the risk check once more itself.
    update_pending_trade_status("APPROVED")
    order = submit_paper_order(pending["symbol"], pending["quantity"], pending["side"], price)

    # --- Step 3: log the result, clear the pending trade, write the summary ---
    if order is None:
        # broker.py has already printed and logged what went wrong.
        finish(pending, "FAILED", "failed", "approved, but the paper order was not sent")
        return "failed"

    broker_status = getattr(order.status, "value", str(order.status))
    print("The paper order was sent and logged in logs/trades.csv.")
    finish(
        pending,
        "SUBMITTED",
        "submitted",
        f"approved by the student, paper order {order.id}, broker status {broker_status}, "
        "price is an estimate",
    )
    return "submitted"


def reject(pending):
    """Handle a REJECT decision. No order is sent."""
    print("Rejected. No order was sent.")
    finish(pending, "REJECTED", "rejected", "rejected by the student, no order was sent")
    return "rejected"


def decide(decision=None):
    """Show the pending trade and act on a decision.

    decision: "APPROVE", "REJECT", or None to only show the trade (and, in a
              terminal, to ask).
    Returns a short word saying what happened.
    """
    print("=== Pending paper trade (simulated money only) ===")

    # --- Is there a pending trade, and can it be read? ---
    try:
        pending = load_pending_trade()
    except ValueError as error:
        print(error)
        if decision == REJECT_WORD:
            clear_pending_trade()
            print("The damaged pending trade file was removed. No order was sent.")
            return "cleared"
        return "unreadable"
    if pending is None:
        print("There is no pending trade.")
        return "none"

    print(describe_pending_trade(pending))

    # --- Only a trade that is still waiting can be decided ---
    if pending["status"] != STARTING_STATUS:
        print(
            f"\nThis pending trade has the status {pending['status']}, so it was already "
            "decided once and cannot be approved again.\nCheck the Orders page of your Alpaca "
            "PAPER dashboard to see whether an order was sent."
        )
        if decision == REJECT_WORD:
            clear_pending_trade()
            print("The pending trade was cleared. No order was sent by this command.")
            return "cleared"
        print("To clear it, run:  python src/approve_trade.py REJECT")
        return "already_decided"

    # --- An old pending trade cannot be approved ---
    if is_expired(pending):
        print("\nThis pending trade has EXPIRED. Its price is out of date, so it cannot be approved.")
        finish(pending, "EXPIRED", "expired", "expired before a decision, no order was sent")
        return "expired"

    # --- No decision yet: ask, if there is someone at the keyboard ---
    if decision is None:
        if not sys.stdin.isatty():
            print(
                "\nTo decide, run one of:\n"
                "    python src/approve_trade.py APPROVE\n"
                "    python src/approve_trade.py REJECT"
            )
            return "waiting"
        print(
            f"\nType {APPROVE_WORD} to send this PAPER order (simulated money).\n"
            f"Type {REJECT_WORD} to discard it.\n"
            "Press Enter to leave it waiting."
        )
        try:
            decision = input("Your decision: ").strip()
        except EOFError:
            decision = ""

    # --- Act on the decision. Only the two exact words do anything. ---
    if decision == APPROVE_WORD:
        return approve(pending)
    if decision == REJECT_WORD:
        return reject(pending)

    if decision.upper() in (APPROVE_WORD, REJECT_WORD):
        print(f"'{decision}' is not in capital letters. Nothing was changed. Type it exactly.")
    else:
        print("No decision was made. Nothing was sent. The trade is still pending.")
    return "waiting"


# This lets you run:  python src/approve_trade.py [APPROVE or REJECT]
if __name__ == "__main__":
    # Take the word after the file name, if there is one.
    typed = sys.argv[1] if len(sys.argv) > 1 else None
    if len(sys.argv) > 2:
        print("Give one word only: APPROVE or REJECT.")
    else:
        try:
            decide(typed)
        except KeyboardInterrupt:
            print("\nStopped. Nothing further was sent.")
