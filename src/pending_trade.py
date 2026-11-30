"""The paper trade that is waiting for the student's approval.

When the monitor sees a signal that passes the risk checks, it writes ONE
proposed trade into the file pending/pending_trade.json. That file is a
suggestion. It is NOT an order.

Nothing in this file talks to the broker or sends an order. An order can only
be sent later by approve_trade.py, after you approve.

There is only ever one pending trade at a time. While the file exists, the
monitor does not create another one.

A pending trade goes through these statuses:

    PENDING_APPROVAL  waiting for your decision (how every trade starts)
    APPROVED          you approved it and the order is about to be sent
    SUBMITTED         the paper order was sent
    FAILED            you approved it, but the broker did not accept the order
    REJECTED          you rejected it
    BLOCKED           the risk manager stopped it when it was checked again
    EXPIRED           it waited too long, so its price is out of date

To look at the pending trade, run:

    python src/pending_trade.py

This is for paper trading education only. No API keys are stored here.
"""

# These two lines let you run this file with "python src/pending_trade.py".
# They add the project folder to the places Python looks for "src".
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
from datetime import datetime, timedelta

from src import config
from src.logger import hide_secrets

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
FILE_NAME = "pending_trade.json"

# Every status a pending trade can have. A new one always starts as the first.
STARTING_STATUS = "PENDING_APPROVAL"
STATUSES = [STARTING_STATUS, "APPROVED", "SUBMITTED", "FAILED", "REJECTED", "BLOCKED", "EXPIRED"]


def pending_trade_path():
    """Where the pending trade is stored: pending/pending_trade.json."""
    return config.PENDING_DIR / FILE_NAME


def pending_trade_exists():
    """True if a pending trade file is there, whatever its status."""
    return pending_trade_path().exists()


def create_pending_trade(trade, risk_result):
    """Save a proposed trade that the risk manager allowed.

    trade:       a dictionary with "symbol", "side", "quantity" and "price".
                 It may also have "signal" (for example "BUY") and
                 "signal_time" (when the signal appeared).
    risk_result: the answer from risk_manager.is_trade_allowed(), a dictionary
                 with "allowed" and "reason".

    Returns the saved pending trade as a dictionary.
    Raises ValueError if the risk manager did not allow the trade, or if
    another pending trade is already waiting. This function never sends an
    order.
    """
    # Only a trade that passed the risk checks may wait for approval.
    if not isinstance(risk_result, dict) or risk_result.get("allowed") is not True:
        raise ValueError("A trade the risk manager did not allow cannot be saved as a pending trade.")
    # One at a time: never overwrite a trade that is still waiting.
    if pending_trade_exists():
        raise ValueError("A pending trade already exists. Approve, reject or clear it first.")

    pending = {
        "timestamp": datetime.now().strftime(TIME_FORMAT),
        "symbol": trade["symbol"],
        "signal": trade.get("signal", trade["side"]),
        "side": trade["side"],
        "quantity": trade["quantity"],
        "price": round(float(trade["price"]), 2),
        "risk_allowed": True,
        "risk_reason": risk_result.get("reason", ""),
        "status": STARTING_STATUS,
        # When the signal appeared in the price data, if the monitor knows it.
        "signal_time": trade.get("signal_time", ""),
    }
    _save(pending)
    return pending


def load_pending_trade():
    """Read the pending trade. Returns a dictionary, or None if there is none.

    Raises ValueError if the file is there but cannot be understood, for
    example after it was edited by hand. Use clear_pending_trade() to remove
    a damaged file.
    """
    path = pending_trade_path()
    if not path.exists():
        return None
    try:
        pending = json.loads(path.read_text(encoding="utf-8"))
        for key in ["timestamp", "symbol", "side", "quantity", "price", "status"]:
            if key not in pending:
                raise ValueError(f"it has no '{key}'")
        if pending["status"] not in STATUSES:
            raise ValueError(f"its status is '{pending['status']}'")
    except (ValueError, TypeError, OSError) as error:
        raise ValueError(
            f"{path} cannot be read as a pending trade ({error}). "
            "To remove it, run:  python src/approve_trade.py REJECT"
        ) from None
    return pending


def update_pending_trade_status(status):
    """Change the status of the pending trade and save it.

    Returns the updated pending trade.
    Raises ValueError for an unknown status or if there is no pending trade.
    """
    if status not in STATUSES:
        raise ValueError(f"'{status}' is not a status. Use one of: {', '.join(STATUSES)}.")
    pending = load_pending_trade()
    if pending is None:
        raise ValueError("There is no pending trade to update.")
    pending["status"] = status
    pending["status_changed"] = datetime.now().strftime(TIME_FORMAT)
    _save(pending)
    return pending


def clear_pending_trade():
    """Delete the pending trade file. Returns True if a file was removed.

    The monitor starts alerting again once the file is gone. The record of
    what happened to the trade is kept in the logs, not here.
    """
    path = pending_trade_path()
    if not path.exists():
        return False
    path.unlink()
    return True


def is_expired(pending):
    """True if the pending trade has waited longer than PENDING_TRADE_HOURS.

    A pending trade is based on the price at one moment. After a while that
    price is out of date, so an old pending trade must not be approved.
    """
    try:
        created = datetime.strptime(pending["timestamp"], TIME_FORMAT)
    except (ValueError, TypeError, KeyError):
        # If the time cannot be read, treat the trade as too old.
        return True
    return datetime.now() > created + timedelta(hours=config.PENDING_TRADE_HOURS)


def describe_pending_trade(pending):
    """Return a few lines of text that describe the pending trade."""
    value = pending["price"] * pending["quantity"]
    return (
        f"  Trade:         {pending['side']} {pending['quantity']} share(s) of {pending['symbol']}\n"
        f"  Price:         about ${pending['price']:,.2f} a share (about ${value:,.2f} in total)\n"
        f"  Signal:        {pending.get('signal', '')} {pending.get('signal_time', '')}".rstrip()
        + "\n"
        f"  Risk check:    {pending.get('risk_reason', '')}\n"
        f"  Created:       {pending['timestamp']}\n"
        f"  Status:        {pending['status']}"
    )


def _save(pending):
    """Write the pending trade to its file, creating pending/ if needed."""
    config.PENDING_DIR.mkdir(parents=True, exist_ok=True)
    # indent=2 lays the file out on several lines so it is easy to read.
    # hide_secrets is a safety net: a pending trade should never hold a key.
    text = hide_secrets(json.dumps(pending, indent=2))
    pending_trade_path().write_text(text + "\n", encoding="utf-8")


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python src/pending_trade.py
# It only shows the pending trade. It does not create, change or send anything.
if __name__ == "__main__":
    try:
        current = load_pending_trade()
    except ValueError as error:
        print(error)
    else:
        if current is None:
            print("There is no pending trade.")
        else:
            print("Pending paper trade (simulated money, not sent):")
            print(describe_pending_trade(current))
