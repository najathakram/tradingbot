"""Trade proposals that are waiting for your approval.

A "pending trade" is a suggestion written down by the monitor. It is NOT an
order. Nothing is sent to the broker until you run approve_trade.py and type
APPROVE yourself.

Each proposal is one small file in the pending/ folder, for example
pending/trade_20240102-093000-SPY-BUY.json. It is plain text, so you can open
it and read exactly what was proposed.

A proposal goes through these statuses:

    pending    waiting for you to decide
    submitted  you typed APPROVE and the paper order was sent
    failed     you typed APPROVE but the broker did not accept the order
    rejected   you typed REJECT
    blocked    the risk manager stopped it when you came to approve it
    expired    it waited too long, so the price it was based on is out of date

This file only reads and writes those files. It never talks to the broker.
It is for paper trading education only.
"""

import json
from datetime import datetime, timedelta

from src import config
from src.logger import hide_secrets, log_error

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

# The statuses a proposal can have.
STATUSES = ["pending", "submitted", "failed", "rejected", "blocked", "expired"]


def create_pending_trade(symbol, side, quantity, price, signal_date, reason):
    """Write a new trade proposal into the pending/ folder.

    symbol:      the stock, for example "SPY"
    side:        "BUY" or "SELL"
    quantity:    how many shares are proposed
    price:       the latest closing price, used to estimate the cost
    signal_date: the trading day the signal belongs to, as "YYYY-MM-DD"
    reason:      why the monitor proposed it, in plain words

    Returns the proposal as a dictionary. This does NOT place an order.
    """
    now = datetime.now()
    expires = now + timedelta(hours=config.PENDING_TRADE_HOURS)
    trade = {
        # A name that is unique and easy to read: when, what, which way.
        "id": f"{now:%Y%m%d-%H%M%S}-{symbol}-{side}",
        "status": "pending",
        "status_note": "Waiting for approval.",
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "estimated_price": round(float(price), 2),
        "estimated_value": round(float(price) * quantity, 2),
        "signal_date": signal_date,
        "reason": reason,
        "created_at": now.strftime(TIME_FORMAT),
        "expires_at": expires.strftime(TIME_FORMAT),
        "updated_at": now.strftime(TIME_FORMAT),
    }
    save_trade(trade)
    return trade


def trade_path(trade):
    """The file a proposal is stored in."""
    return config.PENDING_DIR / f"trade_{trade['id']}.json"


def save_trade(trade):
    """Save a proposal to its file, creating the pending/ folder if needed."""
    config.PENDING_DIR.mkdir(parents=True, exist_ok=True)
    path = trade_path(trade)
    # indent=2 lays the file out on several lines so it is easy to read.
    # hide_secrets is a safety net: a proposal should never contain a key.
    path.write_text(hide_secrets(json.dumps(trade, indent=2)) + "\n", encoding="utf-8")
    return path


def load_trades(status=None):
    """Read the proposals in the pending/ folder, oldest first.

    status: give "pending" to get only the ones waiting for a decision.
            Leave it out to get every proposal.

    A file that cannot be read is skipped and reported, so one damaged file
    does not hide the others.
    """
    if not config.PENDING_DIR.exists():
        return []

    trades = []
    # sorted() puts the files in name order. The names start with the date
    # and time, so that is also oldest first.
    for path in sorted(config.PENDING_DIR.glob("trade_*.json")):
        try:
            trade = json.loads(path.read_text(encoding="utf-8"))
            # Check the parts that every other file relies on.
            for key in ["id", "status", "symbol", "side", "quantity", "expires_at"]:
                if key not in trade:
                    raise ValueError(f"it has no '{key}'")
            if trade["status"] not in STATUSES:
                raise ValueError(f"its status is '{trade['status']}'")
        except (ValueError, OSError, TypeError) as error:
            print(f"Skipping {path.name}: it cannot be read as a trade proposal ({error}).")
            log_error(f"Unreadable proposal {path.name}: {error}", location="pending_trade.load_trades")
            continue
        if status is None or trade["status"] == status:
            trades.append(trade)
    return trades


def mark_trade(trade, status, note=""):
    """Change the status of a proposal and save it.

    status: one of the words in STATUSES
    note:   a short explanation, for example the risk manager's reason
    """
    if status not in STATUSES:
        raise ValueError(f"'{status}' is not a status. Use one of: {', '.join(STATUSES)}.")
    trade["status"] = status
    trade["status_note"] = note
    trade["updated_at"] = datetime.now().strftime(TIME_FORMAT)
    save_trade(trade)
    return trade


def is_expired(trade):
    """True if the proposal has waited past its expiry time.

    A proposal is based on one day's closing price. After a while that price
    is out of date, so an old proposal must not be approved.
    """
    try:
        expires = datetime.strptime(trade["expires_at"], TIME_FORMAT)
    except (ValueError, TypeError, KeyError):
        # If the expiry time cannot be read, treat the proposal as too old.
        return True
    return datetime.now() > expires


def describe_trade(trade):
    """Return a few lines of text that describe a proposal."""
    return (
        f"  Proposal:        {trade['id']}\n"
        f"  Trade:           {trade['side']} {trade['quantity']} share(s) of {trade['symbol']}\n"
        f"  Estimated price: ${trade.get('estimated_price', 0):,.2f} a share "
        f"(about ${trade.get('estimated_value', 0):,.2f} in total)\n"
        f"  Why proposed:    {trade.get('reason', '')}\n"
        f"  Created:         {trade.get('created_at', '')}\n"
        f"  Expires:         {trade['expires_at']}"
    )
