"""The monitor: keeps watching for a BUY signal and creates a pending trade.

Run it from the project root folder:

    python src/monitor.py            keep watching until you press Ctrl+C
    python src/monitor.py --once     check one time and stop

What the monitor does, again and again:
1. Downloads the latest prices for TICKER (data_loader.py).
2. Runs the strategy on them (strategy.py).
3. Logs the latest signal (logger.py).
4. On a new BUY signal, works out a small quantity and sends the proposed
   trade to the risk manager (risk_manager.py).
5. If the risk manager allows it, saves it as pending/pending_trade.json
   (pending_trade.py) and sends a notification to your phone (notifier.py).

What the monitor NEVER does: send an order. It cannot. A paper order can
only be sent later by approve_trade.py, after you approve.

This is for paper trading education only. A signal is the output of a simple
rule on past prices. It is not advice to buy or sell anything.
"""

# These lines let you run this file with "python src/monitor.py".
# They add the project folder to the places Python looks for "src".
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
import time

import pandas as pd

from src import config
from src.broker import (
    MAX_TEST_ORDER_QTY,
    check_trade_with_live_account,
    get_account_info,
    get_shares_for_risk_check,
)
from src.data_loader import download_recent_data
from src.logger import get_logger, log_blocked_trade, log_error, log_signal
from src.notifier import notify_pending_trade
from src.pending_trade import create_pending_trade, pending_trade_exists
from src.risk_manager import calculate_position_size
from src.strategy import generate_signals

log = get_logger()


# --- The monitor's notes -----------------------------------------------------
# The monitor remembers two things between checks, and between restarts:
#   last_logged_row      the newest price row whose signal was already logged
#   last_handled_signal  the last BUY (or SELL) signal that was dealt with
# They are kept in pending/monitor_state.json. Without them, the same signal
# would be logged and alerted on every single check.


def _state_path():
    return config.PENDING_DIR / "monitor_state.json"


def load_state():
    """Read the monitor's notes. A missing or damaged file means no notes."""
    state = {"last_logged_row": "", "last_handled_signal": ""}
    try:
        saved = json.loads(_state_path().read_text(encoding="utf-8"))
        for key in state:
            state[key] = str(saved.get(key, ""))
    except (OSError, ValueError, AttributeError):
        pass  # no notes yet, or notes that cannot be read: start fresh
    return state


def save_state(state):
    """Save the monitor's notes into the pending/ folder."""
    config.PENDING_DIR.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


# --- Time helpers --------------------------------------------------------------


def _now_new_york():
    """The current date and time in New York, where the stock market is."""
    return pd.Timestamp.now(tz="America/New_York").tz_localize(None)


def market_is_open():
    """True during regular trading hours: 9:30 to 16:00, Monday to Friday.

    This does not know about public holidays. On a holiday no new prices
    arrive, so the monitor simply sees the same row again and does nothing.
    """
    now = _now_new_york()
    is_weekday = now.day_of_week < 5  # Monday is 0, Friday is 4
    return is_weekday and (9, 30) <= (now.hour, now.minute) < (16, 0)


def interval_minutes(interval):
    """Turn "5m" into 5 and "1h" into 60. A daily interval gives None."""
    if interval.endswith("m"):
        return int(interval[:-1])
    if interval.endswith("h"):
        return int(interval[:-1]) * 60
    return None


def drop_unfinished_row(prices):
    """Remove the last row if its time period is not over yet.

    While the market is open, the newest row is still being filled in. Its
    closing price keeps changing, so a signal based on it can appear and then
    vanish. The monitor only trusts rows that are finished.
    """
    now = _now_new_york()
    last_start = prices.index[-1]
    minutes = interval_minutes(config.DATA_INTERVAL)
    if minutes is not None:
        # A 5-minute row that starts at 10:00 is finished at 10:05.
        finished = now >= last_start + pd.Timedelta(minutes=minutes)
    else:
        # A daily row is finished once the market day is over. Wait until
        # 16:15 so the final closing price has arrived.
        finished = last_start.date() < now.date() or (now.hour, now.minute) >= (16, 15)
    return prices if finished else prices.iloc[:-1]


# --- The latest signal ---------------------------------------------------------


def get_latest_signal():
    """Download prices and return the newest finished row's signal.

    Returns a dictionary such as
        {"signal": "BUY", "price": 512.30, "time": "2024-01-02 10:35:00"}
    Raises ValueError or RuntimeError if it cannot be worked out.
    """
    prices = download_recent_data(config.TICKER, config.DATA_PERIOD, config.DATA_INTERVAL)
    prices = drop_unfinished_row(prices)
    signals = generate_signals(prices, config.SHORT_WINDOW, config.LONG_WINDOW)
    latest_row = signals.iloc[-1]
    return {
        "signal": latest_row["signal"],
        "price": round(float(latest_row["Close"]), 2),
        "time": signals.index[-1].strftime("%Y-%m-%d %H:%M:%S"),
    }


# --- From a signal to a pending trade -----------------------------------------


def propose_trade(side, price, signal_time):
    """Risk check a proposed trade and save it as pending if it is allowed.

    Returns one of:
        "pending_created"  the trade is saved and waits for your approval
        "blocked"          the risk manager said no, and the reason was logged
        "nothing_to_sell"  a SELL signal, but no shares are held
        "try_again"        the paper account could not be read

    This never sends an order.
    """
    ticker = config.TICKER

    # --- Work out the quantity ---
    shares = get_shares_for_risk_check(side)
    if shares is None:
        print("  The paper account could not be read, so no trade was proposed.")
        return "try_again"
    shares_held = shares.get(ticker, 0)

    if side == "BUY":
        account = get_account_info()
        if account is None or account["portfolio_value"] is None:
            print("  The paper account could not be read, so no trade was proposed.")
            return "try_again"
        # The risk manager says how many shares one position may hold. Take
        # away the shares already held (or on order), and never go above the
        # size of a test order.
        most_allowed = calculate_position_size(account["portfolio_value"], price, config.MAX_POSITION_PERCENT)
        quantity = int(min(most_allowed - shares_held, MAX_TEST_ORDER_QTY))
        # If there is no room for even one share, ask for one anyway. The
        # risk manager will block it and give the reason, which is logged.
        if quantity < 1:
            quantity = 1
    else:
        # A SELL can only be for whole shares that are really held.
        quantity = int(min(shares_held, MAX_TEST_ORDER_QTY))
        if quantity < 1:
            print(f"  SELL signal, but no shares of {ticker} are held. Nothing to propose.")
            return "nothing_to_sell"

    # --- Create the proposed trade ---
    trade = {
        "symbol": ticker,
        "signal": side,
        "side": side,
        "quantity": quantity,
        "price": price,
        "signal_time": signal_time,
    }

    # --- Send it to the risk manager ---
    # check_trade_with_live_account() gathers the account value, the shares
    # held and today's order count, then runs is_trade_allowed() from
    # risk_manager.py. Every proposed trade goes through it.
    risk_result = check_trade_with_live_account(ticker, side, quantity, price)
    if risk_result is None:
        print("  The paper account could not be read, so no trade was proposed.")
        return "try_again"

    if not risk_result["allowed"]:
        print(f"  Trade blocked by the risk manager: {risk_result['reason']}")
        log_blocked_trade(ticker, side, quantity, price, risk_result["reason"])
        return "blocked"

    # --- Save it as the pending trade. This is NOT an order. ---
    pending = create_pending_trade(trade, risk_result)
    print("  Pending paper trade created. Approval required.")
    print(f"  Proposed: {side} {quantity} share(s) of {ticker} at about ${price:,.2f}. Nothing has been ordered.")
    print("  To decide, run:  python src/approve_trade.py")
    notify_pending_trade(pending)
    return "pending_created"


def check_once(state=None):
    """Do one check: look at the latest signal and act on it.

    Returns a short word saying what happened, such as "hold" or
    "pending_created".
    """
    if state is None:
        state = load_state()
    ticker = config.TICKER

    # --- Steps 1 to 3: prices, signal, latest row ---
    latest = get_latest_signal()
    signal, price, signal_time = latest["signal"], latest["price"], latest["time"]
    # A label for this exact row, for example "SPY 2024-01-02 10:35:00".
    row_label = f"{ticker} {signal_time}"
    print(f"  {ticker} row {signal_time}: close ${price:,.2f}, signal {signal}")

    # --- Log the latest signal, once for each new row ---
    if state["last_logged_row"] != row_label:
        log_signal(ticker, signal, price, notes=f"monitor, {config.DATA_INTERVAL} row {signal_time}")
        state["last_logged_row"] = row_label
        save_state(state)

    # --- HOLD: nothing to do ---
    if signal == "HOLD":
        print("  No BUY signal yet")
        return "hold"

    # --- SELL: only acted on if ALLOW_SELL_SIGNALS is True ---
    if signal == "SELL" and not config.ALLOW_SELL_SIGNALS:
        print("  SELL signal logged. This beginner version does not act on SELL signals.")
        return "sell_logged"

    # --- BUY (or an allowed SELL): has this signal been dealt with already? ---
    if config.PREVENT_DUPLICATE_SIGNALS and state["last_handled_signal"] == row_label:
        print(f"  {signal} signal already handled. Continuing to monitor.")
        log.info("Duplicate %s signal skipped: %s", signal, row_label)
        return "duplicate"

    # --- While a pending trade waits, no new trade is proposed ---
    if pending_trade_exists():
        print(f"  {signal} signal, but a pending trade is already waiting. No new alert.")
        return "paused"

    # --- A new signal: risk check it and maybe create the pending trade ---
    outcome = propose_trade(signal, price, signal_time)
    if outcome != "try_again":
        # Remember this signal so it is not handled a second time.
        state["last_handled_signal"] = row_label
        save_state(state)
    return outcome


def run_monitor(max_checks=None):
    """Keep checking for signals until you press Ctrl+C.

    max_checks: stop after this many checks. Leave it out to run until
                stopped. (It is used for "--once" and for testing.)
    """
    print("=== Paper trading monitor ===")
    print("It watches for BUY signals and creates a pending trade for you to approve.")
    print("It never sends an order. Paper trading only. Press Ctrl+C to stop.")
    print(
        f"Watching {config.TICKER} with {config.DATA_INTERVAL} prices, "
        f"checking every {config.POLL_INTERVAL_SECONDS} seconds."
    )

    state = load_state()
    checks_done = 0

    try:
        # --- The loop: check, wait, check again, for as long as it runs ---
        while True:
            print(f"\n[{_now_new_york():%Y-%m-%d %H:%M} New York time]")

            # Has the pending trade been approved or rejected (cleared) yet?
            # While it is still there, new trade alerts are paused.
            if pending_trade_exists():
                print("  A pending paper trade is waiting for your decision. New alerts are paused.")

            if config.MARKET_HOURS_ONLY and not market_is_open():
                print("  The market is closed. Waiting for the next check.")
            else:
                try:
                    check_once(state)
                except Exception as error:
                    # One failed check (no internet, bad data) must not stop
                    # the monitor. Log it and try again at the next check.
                    first_line = str(error).splitlines()[0] if str(error) else type(error).__name__
                    print(f"  This check failed: {first_line}")
                    log_error(f"Monitor check failed: {error}", location="monitor.run_monitor")

            checks_done += 1
            if max_checks is not None and checks_done >= max_checks:
                break

            # Sleep until the next check.
            time.sleep(config.POLL_INTERVAL_SECONDS)

    except KeyboardInterrupt:
        # Ctrl+C is the normal way for you to stop the monitor.
        print("\nMonitor stopped. No order was sent.")


# This lets you start the monitor with:  python src/monitor.py
if __name__ == "__main__":
    run_monitor(max_checks=1 if "--once" in sys.argv else None)
