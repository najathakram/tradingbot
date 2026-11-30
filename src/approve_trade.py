"""Approve or reject the trade proposals the monitor wrote.

Run it from the project root folder:

    python -m src.approve_trade

For each proposal waiting in the pending/ folder, this script:
1. Shows you exactly what is proposed.
2. Refuses it if it has expired.
3. Reads the paper account and the latest price again, and asks the risk
   manager again (risk_manager.py). A blocked proposal cannot be approved.
4. Asks you what to do. A paper order is sent ONLY if you type the word
   APPROVE, in capital letters. Anything else sends nothing.

There is no way to approve from the command line, and no "approve all". Each
order needs you to read it and type the word yourself.

This is for paper trading only. It uses simulated money. Deciding whether to
approve is up to you. This script does not tell you what to do.
"""

from datetime import date, timedelta

from src import config
from src.broker import get_account_info, get_positions, submit_paper_order
from src.data_loader import download_market_data
from src.logger import count_trades_today, log_blocked_trade, log_error, log_trade
from src.pending_trade import describe_trade, is_expired, load_trades, mark_trade
from src.risk_manager import is_trade_allowed

# The one word that sends a paper order. It must be typed exactly like this.
APPROVE_WORD = "APPROVE"
REJECT_WORD = "REJECT"


def get_recent_price(symbol):
    """Return the most recent closing price, to value the trade again."""
    today = date.today()
    prices = download_market_data(symbol, today - timedelta(days=365), today)
    return float(prices["Close"].iloc[-1])


def ask(question):
    """Ask the user a question and return what they typed.

    If nobody can answer (for example when the script is not run in a
    terminal), this returns an empty answer, which approves nothing.
    """
    try:
        return input(question)
    except EOFError:
        return ""


def check_with_risk_manager(trade):
    """Ask the risk manager about a proposal, using fresh facts.

    Returns (check, price) where check is the risk manager's answer, or
    (None, None) if the facts could not be gathered. In that case the reason
    has been printed and the proposal is left waiting.
    """
    # The account, the holdings and the price may all have changed since the
    # monitor wrote the proposal, so read every one of them again.
    account = get_account_info()
    if account is None or account["portfolio_value"] is None:
        return None, None
    positions = get_positions()
    if positions is None:
        return None, None
    try:
        price = round(get_recent_price(trade["symbol"]), 2)
        trades_today = count_trades_today()
    except (ValueError, RuntimeError) as error:
        print(f"\nThe proposal could not be checked:\n{error}")
        log_error(f"Proposal {trade['id']} could not be checked: {error}", location="approve_trade")
        return None, None

    check = is_trade_allowed(
        {
            "symbol": trade["symbol"],
            "side": trade["side"],
            "price": price,
            "quantity": trade["quantity"],
        },
        account_value=account["portfolio_value"],
        current_positions=positions,
        trades_today=trades_today,
        max_daily_trades=config.MAX_DAILY_TRADES,
        max_position_percent=config.MAX_POSITION_PCT,
    )
    return check, price


def review_trade(trade):
    """Go through one proposal with the user.

    Returns what happened: "expired", "unchecked", "blocked", "submitted",
    "failed", "rejected" or "waiting".
    """
    print("\n----------------------------------------------------------------")
    print(describe_trade(trade))

    # --- Step 1: an old proposal cannot be approved ---
    if is_expired(trade):
        print("\nThis proposal has EXPIRED. Its price is out of date, so it cannot be approved.")
        mark_trade(trade, "expired", "It waited past its expiry time.")
        return "expired"

    # --- Step 2: the risk manager decides first, with fresh facts ---
    print("\nChecking the proposal against the risk rules again...")
    check, price = check_with_risk_manager(trade)
    if check is None:
        print("The proposal was left waiting. Fix the problem above and run this again.")
        return "unchecked"
    if not check["allowed"]:
        print(f"\nBLOCKED by the risk manager. It cannot be approved.\nReason: {check['reason']}")
        log_blocked_trade(trade["symbol"], trade["side"], trade["quantity"], price, check["reason"])
        mark_trade(trade, "blocked", check["reason"])
        return "blocked"
    print(f"The risk manager allows it. The latest closing price is ${price:,.2f}.")

    # --- Step 3: you decide ---
    print(
        f"\nType {APPROVE_WORD} to send this PAPER order (simulated money).\n"
        f"Type {REJECT_WORD} to discard the proposal.\n"
        "Press Enter to leave it waiting and decide later."
    )
    answer = ask("Your decision: ").strip()

    if answer == REJECT_WORD:
        mark_trade(trade, "rejected", "You rejected it.")
        print("Rejected. Nothing was sent.")
        return "rejected"

    if answer != APPROVE_WORD:
        # Anything other than the exact word sends nothing.
        if answer.upper() == APPROVE_WORD:
            print(f"That was not in capital letters. Nothing was sent. Type {APPROVE_WORD} exactly.")
        else:
            print("Not approved. Nothing was sent. The proposal is still waiting.")
        return "waiting"

    # --- Step 4: you typed APPROVE, so send the paper order ---
    order = submit_paper_order(trade["symbol"], trade["quantity"], trade["side"])
    if order is None:
        # broker.py has already printed and logged what went wrong.
        log_trade(
            trade["symbol"],
            trade["side"],
            trade["quantity"],
            price,
            status="failed",
            notes=f"approved proposal {trade['id']}, but the paper order was not accepted",
        )
        mark_trade(trade, "failed", "You approved it, but the broker did not accept the order.")
        return "failed"

    broker_status = getattr(order.status, "value", str(order.status))
    log_trade(
        trade["symbol"],
        trade["side"],
        trade["quantity"],
        price,
        status="submitted",
        notes=(
            f"approved proposal {trade['id']}, paper order {order.id}, "
            f"broker status {broker_status}, price is the last close (an estimate)"
        ),
    )
    mark_trade(trade, "submitted", f"You approved it. Paper order {order.id}.")
    print("The paper order was sent and logged in logs/trades.csv.")
    return "submitted"


def review_pending_trades():
    """Go through every waiting proposal, one at a time."""
    print("=== Trade proposals waiting for your decision (paper trading only) ===")
    waiting = load_trades(status="pending")
    if not waiting:
        print("\nThere are no proposals waiting.")
        print("The monitor writes one when it sees a BUY signal: python -m src.monitor")
        return []

    print(f"\n{len(waiting)} proposal(s) waiting. Each one needs its own decision.")
    results = []
    for trade in waiting:
        outcome = review_trade(trade)
        results.append((trade["id"], outcome))
        if outcome == "unchecked":
            # The account could not be read, so the others would fail too.
            break

    print("\n=== Summary ===")
    for trade_id, outcome in results:
        print(f"  {trade_id}: {outcome}")
    return results


# Only run when this file is started directly, not when it is imported.
if __name__ == "__main__":
    try:
        review_pending_trades()
    except KeyboardInterrupt:
        print("\nStopped. Nothing further was sent.")
