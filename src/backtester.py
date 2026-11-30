"""A simple backtester.

Backtesting means replaying a strategy on past prices to see how it would have
done. This one uses simulated cash and old prices only. It never places real
trades and it cannot use real money.

Every simulated trade is first sent to the risk manager (risk_manager.py).
A trade it does not allow is skipped, logged, and listed in the report.

Use it from other files like this:

    from src.strategy import generate_signals
    from src.backtester import run_backtest

    results = run_backtest(generate_signals(prices), starting_cash=10000, symbol="SPY")

To try it on SPY prices, run this from the project root folder:

    python -m src.backtester

A good backtest result does not mean a strategy will work in the future.
"""

import math
from datetime import datetime

import pandas as pd

from src import config
from src.logger import get_logger
from src.risk_manager import calculate_position_size, is_trade_allowed

log = get_logger()

# The columns saved in the trade history file, in this order.
TRADE_COLUMNS = ["date", "action", "shares", "price", "value", "cash_after", "profit"]
# The columns saved for trades the risk manager blocked.
BLOCKED_COLUMNS = ["date", "action", "shares", "price", "value", "reason"]


def run_backtest(
    data,
    starting_cash=10000,
    symbol="STOCK",
    max_position_percent=0.10,
    max_daily_trades=3,
):
    """Replay the strategy's signals day by day with simulated money.

    data:                 the table from strategy.generate_signals(). It must
                          have a Close column and a signal column, oldest day
                          first.
    starting_cash:        how much simulated cash to start with
    symbol:               the stock being tested, for example "SPY". It is
                          only used to label the trades.
    max_position_percent: the largest share of the account the risk manager
                          allows in one position. 0.10 means 10%.
    max_daily_trades:     the most trades the risk manager allows in one day

    Rules of the simulation:
    - BUY:  buy as many whole shares as the position limit and the cash allow.
    - SELL: sell every share that is held.
    - HOLD: do nothing.
    - Before any BUY or SELL, the trade is sent to the risk manager. If the
      risk manager blocks it, the trade is skipped and recorded as blocked.
    - Every trade happens at that day's closing price, with no fees.

    Saves a report to reports/backtest_report.md, the trade history to
    logs/backtest_trades.csv and the blocked trades to
    logs/backtest_blocked_trades.csv. Returns a dictionary with the results.
    Raises ValueError if the data or the settings cannot be used.
    """
    # --- Step 1: check the inputs ---
    for column in ["Close", "signal"]:
        if column not in data.columns:
            raise ValueError(
                f"The data has no '{column}' column, so the backtest cannot run.\n"
                f"The columns it does have are: {list(data.columns)}\n"
                "Run generate_signals() from strategy.py first and pass in its result."
            )
    if len(data) == 0:
        raise ValueError("The data has no rows, so there is nothing to backtest.")
    if data["Close"].isna().any():
        raise ValueError(
            "The Close column has missing values, so the portfolio cannot be "
            "valued on those days. Check the data with preview_market_data()."
        )
    if (data["Close"] <= 0).any():
        raise ValueError(
            "The Close column has a price of 0 or less, which cannot be a real price. "
            "Check the data with preview_market_data()."
        )
    unknown_signals = sorted({str(value) for value in data["signal"]} - {"BUY", "SELL", "HOLD"})
    if unknown_signals:
        raise ValueError(
            f"The signal column has values the backtester does not know: {unknown_signals}. "
            "It only understands BUY, SELL and HOLD, in capital letters."
        )
    if not math.isfinite(starting_cash) or starting_cash <= 0:
        raise ValueError("starting_cash must be more than 0, for example 10000.")
    if not 0 < max_position_percent <= 1:
        raise ValueError(
            "max_position_percent must be more than 0 and at most 1. "
            "Write 10% as 0.10, not as 10."
        )

    # --- Step 2: set up the simulated account ---
    cash = float(starting_cash)  # simulated money that is not invested
    shares = 0  # how many shares are held: none at the start
    buy_price = 0.0  # the price paid for the shares that are held
    trades = []  # one entry for every simulated trade
    blocked = []  # one entry for every trade the risk manager stopped
    skipped_signals = 0  # signals with nothing to act on
    cash_by_day = []  # the cash at the end of each day
    shares_by_day = []  # the shares held at the end of each day
    value_by_day = []  # the total portfolio value at the end of each day

    # --- Step 3: go through the days one at a time, oldest first ---
    for day, row in data.iterrows():
        price = float(row["Close"])
        signal = row["signal"]
        # What the whole account is worth right now: cash plus shares.
        account_value = cash + shares * price

        # --- 3a: turn the signal into a trade the bot would like to make ---
        trade = None

        if signal == "BUY":
            if shares > 0:
                skipped_signals += 1  # already holding shares
            else:
                # Ask the risk manager how many shares one position may hold.
                quantity = calculate_position_size(account_value, price, max_position_percent)
                # Never plan to spend more cash than there is. "//" divides
                # and rounds down to whole shares.
                quantity = min(quantity, int(cash // price))
                # If the limit does not cover even one share but the cash
                # does, ask for one share anyway. The risk manager will block
                # it and explain why, which is clearer than silently skipping.
                if quantity == 0 and cash >= price:
                    quantity = 1
                if quantity == 0:
                    skipped_signals += 1  # the cash cannot pay for one share
                else:
                    trade = {"symbol": symbol, "side": "BUY", "price": price, "quantity": quantity}

        elif signal == "SELL":
            if shares > 0:
                trade = {"symbol": symbol, "side": "SELL", "price": price, "quantity": shares}
            else:
                # There is nothing to sell. This happens when the first
                # signal in the data is a SELL.
                skipped_signals += 1

        # Any other signal (HOLD) means do nothing.

        # --- 3b: ask the risk manager before any trade is simulated ---
        if trade is not None:
            # Count the trades already simulated on this same day. With daily
            # prices there is one row per day, so this is normally 0.
            today = _format_day(day)
            trades_today = sum(1 for earlier in trades if earlier["date"] == today)
            check = is_trade_allowed(
                trade,
                account_value,
                current_positions={symbol: shares},
                trades_today=trades_today,
                max_daily_trades=max_daily_trades,
                max_position_percent=max_position_percent,
            )

            if not check["allowed"]:
                # Blocked: skip the trade, but keep a record of it.
                blocked.append(
                    {
                        "date": _format_day(day),
                        "action": trade["side"],
                        "shares": trade["quantity"],
                        "price": price,
                        "value": trade["quantity"] * price,
                        "reason": check["reason"],
                    }
                )
                log.warning(
                    "Backtest %s: blocked %s of %s %s. %s",
                    _format_day(day),
                    trade["side"],
                    trade["quantity"],
                    symbol,
                    check["reason"],
                )

            elif trade["side"] == "BUY":
                # --- 3c: approved, so simulate the BUY ---
                cost = trade["quantity"] * price
                cash = cash - cost  # the rest of the cash stays in the account
                shares = trade["quantity"]
                buy_price = price
                trades.append(
                    {
                        "date": _format_day(day),
                        "action": "BUY",
                        "shares": shares,
                        "price": price,
                        "value": cost,
                        "cash_after": cash,
                        "profit": None,  # only known once the shares are sold
                    }
                )

            else:
                # --- 3d: approved, so simulate the SELL ---
                proceeds = shares * price
                cash = cash + proceeds
                trades.append(
                    {
                        "date": _format_day(day),
                        "action": "SELL",
                        "shares": shares,
                        "price": price,
                        "value": proceeds,
                        "cash_after": cash,
                        # What this round trip made or lost: the sell price
                        # minus the buy price, for every share.
                        "profit": (price - buy_price) * shares,
                    }
                )
                shares = 0  # everything was sold

        # At the end of every day, write down what the account holds. The
        # portfolio value is the cash plus what the shares are worth today.
        cash_by_day.append(cash)
        shares_by_day.append(shares)
        value_by_day.append(cash + shares * price)

    # --- Step 4: add the daily account values to a copy of the table ---
    portfolio = data.copy()
    portfolio["cash"] = cash_by_day
    portfolio["shares"] = shares_by_day
    portfolio["portfolio_value"] = value_by_day

    # --- Step 5: calculate the results ---
    trades_table = pd.DataFrame(trades, columns=TRADE_COLUMNS)
    blocked_table = pd.DataFrame(blocked, columns=BLOCKED_COLUMNS)
    ending_value = value_by_day[-1]
    # (end - start) / start, times 100 to turn it into a percentage.
    total_return_pct = (ending_value - starting_cash) / starting_cash * 100

    # For comparison: what if the cash had simply bought shares on the first
    # day and held them until the last day? This is called "buy and hold".
    first_price = float(data["Close"].iloc[0])
    last_price = float(data["Close"].iloc[-1])
    hold_shares = int(starting_cash // first_price)
    hold_value = (starting_cash - hold_shares * first_price) + hold_shares * last_price
    buy_and_hold_return_pct = (hold_value - starting_cash) / starting_cash * 100

    results = {
        "starting_cash": float(starting_cash),
        "ending_value": ending_value,
        "total_return_pct": total_return_pct,
        "number_of_trades": len(trades),
        "buy_trades": sum(1 for trade in trades if trade["action"] == "BUY"),
        "sell_trades": sum(1 for trade in trades if trade["action"] == "SELL"),
        "skipped_signals": skipped_signals,
        "blocked_trade_count": len(blocked),
        "symbol": symbol,
        "max_position_percent": max_position_percent,
        "max_daily_trades": max_daily_trades,
        "shares_at_end": shares,
        "cash_at_end": cash,
        "buy_and_hold_value": hold_value,
        "buy_and_hold_return_pct": buy_and_hold_return_pct,
        "first_day": _format_day(data.index[0]),
        "last_day": _format_day(data.index[-1]),
        "number_of_days": len(data),
        "trades": trades_table,  # a table of every trade
        "blocked_trades": blocked_table,  # a table of every blocked trade
        "portfolio": portfolio,  # the data plus cash, shares, portfolio_value
    }

    # --- Step 6: save the trade history and the report ---
    results["trades_path"] = save_trade_history(trades_table)
    results["blocked_path"] = save_blocked_trades(blocked_table)
    results["report_path"] = save_report(results)

    return results


def save_trade_history(trades_table):
    """Save the trades to logs/backtest_trades.csv and return the file's path.

    Each run replaces the file from the run before.
    """
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.LOGS_DIR / "backtest_trades.csv"
    # index=False leaves out the row numbers. float_format writes money with
    # 2 decimal places, such as 123.45.
    trades_table.to_csv(path, index=False, float_format="%.2f")
    log.info("Saved %d backtest trades to %s", len(trades_table), path)
    return path


def save_blocked_trades(blocked_table):
    """Save the blocked trades to logs/backtest_blocked_trades.csv.

    Each run replaces the file from the run before. Returns the file's path.
    """
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.LOGS_DIR / "backtest_blocked_trades.csv"
    blocked_table.to_csv(path, index=False, float_format="%.2f")
    log.info("Saved %d blocked backtest trades to %s", len(blocked_table), path)
    return path


def save_report(results):
    """Write reports/backtest_report.md and return the file's path.

    Each run replaces the report from the run before.
    """
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.REPORTS_DIR / "backtest_report.md"
    path.write_text(build_report(results), encoding="utf-8")
    log.info("Saved the backtest report to %s", path)
    return path


def build_report(results):
    """Turn the results into the text of a markdown report."""
    gain = results["ending_value"] - results["starting_cash"]
    limit = results["max_position_percent"]
    difference = results["total_return_pct"] - results["buy_and_hold_return_pct"]

    # Build the report as a list of lines, then join them at the end.
    lines = [
        "# Backtest Report",
        "",
        "> **Educational simulation only.** No real money was used and no real",
        "> trades were placed. This is not financial advice. Results on past",
        "> prices do not predict future results.",
        "",
        f"Generated on {datetime.now():%Y-%m-%d at %H:%M}.",
        "",
        "## Summary",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Stock | {results['symbol']} |",
        f"| Period tested | {results['first_day']} to {results['last_day']} "
        f"({results['number_of_days']} trading days) |",
        f"| Starting cash | {_money(results['starting_cash'])} |",
        f"| Ending portfolio value | {_money(results['ending_value'])} |",
        f"| Total return | {_percent(results['total_return_pct'])} |",
        f"| Number of trades | {results['number_of_trades']} |",
        f"| BUY trades | {results['buy_trades']} |",
        f"| SELL trades | {results['sell_trades']} |",
        f"| Trades blocked by the risk manager | {results['blocked_trade_count']} |",
        "",
        "## What this means",
        "",
        f"- The simulated account started with {_money(results['starting_cash'])} and "
        f"ended at {_money(results['ending_value'])}. That is a "
        f"{'gain' if gain >= 0 else 'loss'} of {_money(abs(gain))} "
        f"({_percent(results['total_return_pct'])}).",
    ]

    # Describe what the account holds on the last day.
    if results["shares_at_end"] > 0:
        lines.append(
            f"- On the last day the account still held {results['shares_at_end']} shares "
            f"and {_money(results['cash_at_end'])} in cash. The shares are counted at "
            "the last closing price. They were not sold."
        )
    else:
        lines.append("- On the last day the account held no shares. Everything was in cash.")

    # Compare with simply buying on the first day and never selling.
    if difference > 0:
        comparison = f"The strategy did better by {abs(difference):.2f} percentage points."
    elif difference < 0:
        comparison = f"The strategy did worse by {abs(difference):.2f} percentage points."
    else:
        comparison = "The two did equally well."
    lines.append(
        "- **Buy and hold comparison:** buying on the first day with all the cash and "
        f"holding until the last would have ended at {_money(results['buy_and_hold_value'])} "
        f"({_percent(results['buy_and_hold_return_pct'])}). {comparison}"
    )
    if limit < 1:
        lines.append(
            f"- **Why the two are hard to compare:** the risk manager lets the strategy put at "
            f"most {limit:.0%} of the account into the stock, while buy and hold here uses "
            "all of it. A small position makes both the gains and the losses small."
        )

    if results["skipped_signals"] > 0:
        skipped = results["skipped_signals"]
        lines.append(
            f"- {skipped} {'signal was' if skipped == 1 else 'signals were'} skipped. A SELL is skipped "
            "when there are no shares to sell, and a BUY is skipped when shares are "
            "already held or the cash cannot pay for one share."
        )
    blocked_count = results["blocked_trade_count"]
    if blocked_count > 0:
        lines.append(
            f"- The risk manager blocked {blocked_count} "
            f"{'trade' if blocked_count == 1 else 'trades'}. They are listed below with the reason."
        )

    # List every trade in a table.
    lines += ["", "## Trades", ""]
    if results["number_of_trades"] == 0:
        lines.append("No trades were made, so the account stayed in cash the whole time.")
    else:
        lines += [
            "| # | Date | Action | Shares | Price | Value | Cash after | Profit or loss |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for number, trade in enumerate(results["trades"].to_dict("records"), start=1):
            # Only a SELL has a profit or loss. For a BUY the cell is empty.
            profit = "" if pd.isna(trade["profit"]) else _money(trade["profit"], show_sign=True)
            lines.append(
                f"| {number} | {trade['date']} | {trade['action']} | {trade['shares']} "
                f"| {_money(trade['price'])} | {_money(trade['value'])} "
                f"| {_money(trade['cash_after'])} | {profit} |"
            )

    # List every trade the risk manager stopped, with its reason.
    lines += ["", "## Blocked trades", ""]
    if blocked_count == 0:
        lines.append("The risk manager did not block any trade in this backtest.")
    else:
        lines += [
            "These trades were wanted by the strategy but stopped by the risk manager,",
            "so they were never simulated.",
            "",
            "| # | Date | Action | Shares | Price | Value | Reason |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for number, item in enumerate(results["blocked_trades"].to_dict("records"), start=1):
            lines.append(
                f"| {number} | {item['date']} | {item['action']} | {item['shares']} "
                f"| {_money(item['price'])} | {_money(item['value'])} | {item['reason']} |"
            )

    lines += [
        "",
        "## How the simulation works",
        "",
        "- It starts with simulated cash and zero shares.",
        f"- On a BUY signal it plans to buy as many whole shares as fit inside {limit:.0%}",
        "  of the account, and never more than the cash can pay for. The rest of",
        "  the cash stays in the account.",
        "- On a SELL signal it plans to sell every share it holds.",
        "- Every planned trade is sent to the risk manager first. The risk manager",
        f"  blocks a trade that is incomplete, a position above {limit:.0%} of the",
        f"  account, or more than {results['max_daily_trades']} trades in one day.",
        "- Each day's portfolio value is the cash plus the shares at that day's",
        "  closing price.",
        "",
        "## Why real results would differ",
        "",
        "This is a simple backtester. It leaves out things that matter in real trading:",
        "",
        "- **Trades happen at the closing price of the signal day.** In reality the",
        "  signal is only known after the market closes, so the trade would happen",
        "  the next day at a different price.",
        "- **No fees, taxes or price slippage** are included.",
        "- **Only basic risk rules** are applied. There is no stop-loss, so a",
        "  position is held through a fall until the strategy gives a SELL signal.",
        "- **One stock and one period.** A strategy that looks good here can look",
        "  very different on another stock or in another year.",
        "",
    ]
    return "\n".join(lines)


def print_backtest_summary(results):
    """Print the main results on the screen."""
    print("\n========== Backtest summary ==========")
    print(f"Stock:                  {results['symbol']}")
    print(f"Period tested:          {results['first_day']} to {results['last_day']}")
    print(f"Starting cash:          {_money(results['starting_cash'])}")
    print(f"Ending portfolio value: {_money(results['ending_value'])}")
    print(f"Total return:           {_percent(results['total_return_pct'])}")
    print(f"Number of trades:       {results['number_of_trades']}")
    print(f"BUY trades:             {results['buy_trades']}")
    print(f"SELL trades:            {results['sell_trades']}")
    print(f"Blocked by risk rules:  {results['blocked_trade_count']}")
    print(f"Buy and hold return:    {_percent(results['buy_and_hold_return_pct'])}")
    print(f"\nReport saved to:        {results['report_path']}")
    print(f"Trade history saved to: {results['trades_path']}")
    print(f"Blocked trades saved to: {results['blocked_path']}")
    print("\nThis is a simulation on past prices, for learning. It is not advice.")


# --- Small helper functions for formatting ---


def _format_day(day):
    """Turn a row label into text such as "2024-01-31"."""
    # Dates know how to format themselves. Anything else is shown as it is.
    return day.strftime("%Y-%m-%d") if hasattr(day, "strftime") else str(day)


def _money(amount, show_sign=False):
    """Format a number as money: 1234.5 becomes "$1,234.50"."""
    if show_sign:
        sign = "-" if amount < 0 else "+"
        return f"{sign}${abs(amount):,.2f}"
    return f"-${abs(amount):,.2f}" if amount < 0 else f"${amount:,.2f}"


def _percent(number):
    """Format a number as a percentage with a sign: 5.234 becomes "+5.23%"."""
    return f"{number:+.2f}%"


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python -m src.backtester
if __name__ == "__main__":
    # These imports are only needed for this test run.
    from src.strategy import generate_signals
    from src.test_strategy_output import load_spy_data

    try:
        # 1. Get SPY prices: from data/raw/SPY.csv, or downloaded if missing.
        spy_prices = load_spy_data()
        # 2. Add the moving averages and the BUY / SELL / HOLD signals.
        spy_signals = generate_signals(spy_prices, config.SHORT_WINDOW, config.LONG_WINDOW)
        # 3. Replay those signals with simulated cash.
        #    The risk limits come from config.py (your .env file).
        backtest_results = run_backtest(
            spy_signals,
            config.STARTING_CASH,
            symbol="SPY",
            max_position_percent=config.MAX_POSITION_PERCENT,
            max_daily_trades=config.MAX_DAILY_TRADES,
        )
    except (ValueError, RuntimeError) as error:
        # Show the friendly message instead of a long technical error.
        print(f"\nSomething went wrong:\n{error}")
    else:
        print_backtest_summary(backtest_results)
