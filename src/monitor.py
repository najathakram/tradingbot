"""The monitor: watches your stocks for BUY signals, automatically.

Run it from the project root folder:

    python -m src.monitor            keep watching, checking every hour
    python -m src.monitor --once     check one time and stop

What one check does, for every stock in your watchlist (SYMBOLS in .env):
1. Downloads the recent daily prices (data_loader.py).
2. Runs the strategy on them (strategy.py).
3. Logs the latest signal (logger.py).
4. On a BUY signal, works out a small quantity and asks the risk manager
   (risk_manager.py).
5. If the risk manager allows it, writes a trade PROPOSAL into the pending/
   folder (pending_trade.py).

What it never does: place an order. A proposal only becomes a paper order
when you run "python -m src.approve_trade" and type APPROVE yourself.

This is for paper trading education only. A signal is the output of a simple
rule on past prices. It is not advice to buy or sell anything.
"""

import argparse
import json
import time
from datetime import date, timedelta

import pandas as pd

from src import config
from src.broker import MAX_TEST_ORDER_QTY, get_account_info, get_positions
from src.data_loader import download_market_data
from src.logger import count_trades_today, log_blocked_trade, log_error, log_signal
from src.pending_trade import create_pending_trade
from src.risk_manager import calculate_position_size, is_trade_allowed
from src.strategy import generate_signals

# How many days of prices to download. The long moving average needs a few
# months of history before it can give a signal.
HISTORY_DAYS = 365


# --- Remembering what was already done -------------------------------------
# The monitor checks again and again, and the same day's signal is there on
# every check. A small notes file remembers what was already logged and
# proposed, so nothing is written twice.


def _state_path():
    return config.PENDING_DIR / "monitor_state.json"


def load_state():
    """Read the monitor's notes. A missing or damaged file means no notes."""
    empty = {"signal_logged": {}, "buy_handled": {}}
    path = _state_path()
    if not path.exists():
        return empty
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return {
            "signal_logged": dict(state.get("signal_logged", {})),
            "buy_handled": dict(state.get("buy_handled", {})),
        }
    except (ValueError, OSError, AttributeError, TypeError):
        return empty


def save_state(state):
    """Save the monitor's notes into the pending/ folder."""
    config.PENDING_DIR.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


# --- Working out the latest signal ------------------------------------------


def _now_new_york():
    """The current date and time at the New York stock exchanges."""
    return pd.Timestamp.now(tz="America/New_York")


def completed_days_only(prices):
    """Remove today's row if the trading day is not over yet.

    While the market is open, the last row of daily prices is today's price
    SO FAR. It keeps changing until the close, so a signal based on it can
    appear and vanish again. The monitor only trusts finished days.
    """
    now = _now_new_york()
    # The market closes at 16:00 New York time. Wait a little longer so the
    # final closing price has arrived.
    day_is_over = (now.hour, now.minute) >= (16, 15)
    last_day = prices.index[-1].date()
    if last_day == now.date() and not day_is_over:
        return prices.iloc[:-1]
    return prices


def latest_signal(symbol):
    """Download prices and return the newest finished day's signal.

    Returns a dictionary:
        {"signal": "BUY", "price": 512.30, "date": "2024-01-02"}
    Raises ValueError or RuntimeError if the prices or the signal cannot be
    worked out.
    """
    today = date.today()
    prices = download_market_data(symbol, today - timedelta(days=HISTORY_DAYS), today)
    prices = completed_days_only(prices)
    signals = generate_signals(prices, config.SHORT_WINDOW, config.LONG_WINDOW)
    last_row = signals.iloc[-1]
    return {
        "signal": last_row["signal"],
        "price": float(last_row["Close"]),
        "date": signals.index[-1].strftime("%Y-%m-%d"),
    }


# --- Turning a BUY signal into a proposal -----------------------------------


def propose_buy(symbol, price, signal_date):
    """Ask the risk manager about a BUY and write a proposal if it is allowed.

    Returns one of:
        "proposed"   a proposal was written into the pending/ folder
        "blocked"    the risk manager said no, and the reason was logged
        "try_again"  the paper account could not be read, so nothing was decided

    This never places an order.
    """
    # --- Step 1: read the paper account ---
    # The risk limits depend on what the account is worth and what it holds.
    account = get_account_info()
    positions = get_positions() if account is not None else None
    if account is None or positions is None or account["portfolio_value"] is None:
        print(f"  {symbol}: the paper account could not be read, so no trade was proposed.")
        print("        The monitor will try again at the next check.")
        return "try_again"
    account_value = account["portfolio_value"]

    # --- Step 2: work out a quantity ---
    # Start from the most shares the position limit allows, take away the
    # shares already held, and never go above the size of a test order.
    most_allowed = calculate_position_size(account_value, price, config.MAX_POSITION_PCT)
    shares_held = positions.get(symbol, 0)
    quantity = int(min(most_allowed - shares_held, MAX_TEST_ORDER_QTY))
    # If there is no room for even one share, ask for one anyway. The risk
    # manager will block it and give the reason, which is then logged.
    if quantity < 1:
        quantity = 1

    # --- Step 3: ask the risk manager ---
    trade = {"symbol": symbol, "side": "BUY", "price": price, "quantity": quantity}
    check = is_trade_allowed(
        trade,
        account_value=account_value,
        current_positions=positions,
        trades_today=count_trades_today(),
        max_daily_trades=config.MAX_DAILY_TRADES,
        max_position_percent=config.MAX_POSITION_PCT,
    )

    if not check["allowed"]:
        print(f"  {symbol}: BUY signal, but the risk manager blocked the trade.")
        print(f"        Reason: {check['reason']}")
        log_blocked_trade(symbol, "BUY", quantity, round(price, 2), check["reason"])
        return "blocked"

    # --- Step 4: write the proposal. This is NOT an order. ---
    proposal = create_pending_trade(
        symbol,
        "BUY",
        quantity,
        price,
        signal_date,
        reason=(
            f"BUY signal: the {config.SHORT_WINDOW}-day average closed above the "
            f"{config.LONG_WINDOW}-day average on {signal_date}."
        ),
    )
    print(f"  {symbol}: BUY signal. A proposal was written: BUY {quantity} share(s).")
    print(f"        It expires at {proposal['expires_at']}. Nothing has been ordered.")
    print("        To review it, run:  python -m src.approve_trade")
    return "proposed"


# --- One check of the whole watchlist ---------------------------------------


def check_symbol(symbol, state):
    """Check one stock once. Returns a short word saying what happened."""
    latest = latest_signal(symbol)
    signal, price, signal_date = latest["signal"], latest["price"], latest["date"]

    # Log each day's signal only once, however often the monitor checks.
    if state["signal_logged"].get(symbol) != signal_date:
        log_signal(symbol, signal, round(price, 2), notes=f"monitor, daily close of {signal_date}")
        state["signal_logged"][symbol] = signal_date
        save_state(state)

    if signal != "BUY":
        print(f"  {symbol}: {signal} on {signal_date} at ${price:,.2f}. Nothing to propose.")
        if signal == "SELL":
            print("        This monitor only proposes BUY trades. The SELL signal was logged.")
        return signal

    # A BUY signal that was already dealt with is not proposed again.
    if state["buy_handled"].get(symbol) == signal_date:
        print(f"  {symbol}: BUY on {signal_date}, already dealt with on an earlier check.")
        return "already_handled"

    outcome = propose_buy(symbol, price, signal_date)
    if outcome in ("proposed", "blocked"):
        state["buy_handled"][symbol] = signal_date
        save_state(state)
    return outcome


def check_watchlist():
    """Check every stock in the watchlist once. Returns {symbol: outcome}."""
    state = load_state()
    outcomes = {}
    print(f"\nChecking {len(config.SYMBOLS)} stock(s) at {pd.Timestamp.now():%Y-%m-%d %H:%M}:")
    for symbol in config.SYMBOLS:
        try:
            outcomes[symbol] = check_symbol(symbol, state)
        except (ValueError, RuntimeError, OSError) as error:
            # One stock failing must not stop the others from being checked.
            first_line = str(error).splitlines()[0] if str(error) else type(error).__name__
            print(f"  {symbol}: could not be checked. {first_line}")
            log_error(f"{symbol} could not be checked: {error}", location="monitor.check_watchlist")
            outcomes[symbol] = "error"
    return outcomes


def run_monitor(run_once=False):
    """Check the watchlist, then wait, then check again, until stopped."""
    print("=== Paper trading monitor ===")
    print("It watches for BUY signals and writes proposals. It never places an order.")
    print(f"Watchlist: {', '.join(config.SYMBOLS)}")

    try:
        while True:
            check_watchlist()
            if run_once:
                break
            print(f"\nNext check in {config.CHECK_INTERVAL_MINUTES} minute(s). Press Ctrl+C to stop.")
            time.sleep(config.CHECK_INTERVAL_MINUTES * 60)
    except KeyboardInterrupt:
        # Ctrl+C is the normal way to stop the monitor.
        print("\nMonitor stopped.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Watch the watchlist for BUY signals.")
    parser.add_argument("--once", action="store_true", help="check one time and stop")
    args = parser.parse_args(argv)
    if not config.SYMBOLS:
        print("The watchlist is empty. Set SYMBOLS in your .env file, for example SYMBOLS=SPY")
        return 1
    run_monitor(run_once=args.once)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
