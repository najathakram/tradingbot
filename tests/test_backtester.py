"""Tests for src/backtester.py.

The prices and signals are small made-up lists, so every expected number can
be worked out by hand. Reports and trade files go to a temporary folder.
"""

import pandas as pd
import pytest

from src import backtester
from src.backtester import run_backtest


@pytest.fixture(autouse=True)
def temporary_folders(monkeypatch, tmp_path):
    """Send the report and the trade history to a temporary folder."""
    monkeypatch.setattr(backtester.config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(backtester.config, "LOGS_DIR", tmp_path / "logs")
    return tmp_path


def run_all_in(data, starting_cash=10000):
    """Run a backtest that may put the whole account into one position.

    The hand-worked examples below were written for that simple case. The
    risk manager still checks every trade. It just allows up to 100%.
    """
    return run_backtest(data, starting_cash, max_position_percent=1.0)


def make_data(closes, signals) -> pd.DataFrame:
    """A table shaped like the output of generate_signals()."""
    dates = pd.date_range("2024-01-01", periods=len(closes), freq="D", name="Date")
    return pd.DataFrame({"Close": [float(c) for c in closes], "signal": signals}, index=dates)


def example_data() -> pd.DataFrame:
    """Six days, worked through by hand with $105 of starting cash:

    Day  Close  Signal  What happens                          Cash  Shares  Value
     1    10    SELL    nothing to sell, so skipped            105     0     105
     2    20    BUY     buys 5 shares for 100                    5     5     105
     3    25    HOLD    nothing                                  5     5     130
     4    50    SELL    sells 5 shares for 250 (profit 150)    255     0     255
     5    40    BUY     buys 6 shares for 240                   15     6     255
     6    30    HOLD    nothing                                 15     6     195
    """
    return make_data([10, 20, 25, 50, 40, 30], ["SELL", "BUY", "HOLD", "SELL", "BUY", "HOLD"])


def test_calculates_the_summary_numbers():
    results = run_all_in(example_data(), starting_cash=105)

    assert results["starting_cash"] == 105
    assert results["ending_value"] == 195
    assert results["total_return_pct"] == pytest.approx((195 - 105) / 105 * 100)
    assert results["number_of_trades"] == 3
    assert results["buy_trades"] == 2
    assert results["sell_trades"] == 1
    assert results["skipped_signals"] == 1
    assert results["shares_at_end"] == 6
    assert results["cash_at_end"] == 15


def test_tracks_cash_shares_and_portfolio_value_every_day():
    data = example_data()

    portfolio = run_all_in(data, starting_cash=105)["portfolio"]

    assert list(portfolio["cash"]) == [105, 5, 5, 255, 15, 15]
    assert list(portfolio["shares"]) == [0, 5, 5, 0, 6, 6]
    assert list(portfolio["portfolio_value"]) == [105, 105, 130, 255, 255, 195]
    assert list(portfolio.index) == list(data.index)


def test_records_every_trade():
    trades = run_all_in(example_data(), starting_cash=105)["trades"]

    assert list(trades.columns) == [
        "date",
        "action",
        "shares",
        "price",
        "value",
        "cash_after",
        "profit",
    ]
    assert list(trades["date"]) == ["2024-01-02", "2024-01-04", "2024-01-05"]
    assert list(trades["action"]) == ["BUY", "SELL", "BUY"]
    assert list(trades["shares"]) == [5, 5, 6]
    assert list(trades["price"]) == [20, 50, 40]
    assert list(trades["value"]) == [100, 250, 240]
    assert list(trades["cash_after"]) == [5, 255, 15]
    assert pd.isna(trades["profit"].iloc[0])
    assert trades["profit"].iloc[1] == 150
    assert pd.isna(trades["profit"].iloc[2])


def test_compares_with_buy_and_hold():
    # Buy and hold: 10 shares at $10 on day 1 (leaving $5), worth $30 each at
    # the end: 5 + 10 * 30 = 305.
    results = run_all_in(example_data(), starting_cash=105)

    assert results["buy_and_hold_value"] == 305
    assert results["buy_and_hold_return_pct"] == pytest.approx((305 - 105) / 105 * 100)


def test_buys_only_whole_shares_and_keeps_the_leftover_cash():
    data = make_data([30, 30], ["BUY", "HOLD"])

    results = run_all_in(data, starting_cash=100)

    assert results["shares_at_end"] == 3  # 3 x $30 = $90, not 3.33 shares
    assert results["cash_at_end"] == 10
    assert results["ending_value"] == 100


def test_default_starting_cash_is_10000():
    results = run_backtest(make_data([10, 10], ["HOLD", "HOLD"]))

    assert results["starting_cash"] == 10000
    assert results["ending_value"] == 10000


def test_skips_signals_it_cannot_act_on():
    # A second BUY while holding, a SELL with nothing to sell, and a BUY when
    # one share costs more than the cash.
    data = make_data([10, 10, 20, 20, 500], ["BUY", "BUY", "SELL", "SELL", "BUY"])

    results = run_all_in(data, starting_cash=100)

    assert list(results["trades"]["action"]) == ["BUY", "SELL"]
    assert results["skipped_signals"] == 3
    assert results["ending_value"] == 200


def test_no_trades_leaves_the_cash_untouched(temporary_folders):
    data = make_data([10, 12, 14], ["HOLD", "HOLD", "HOLD"])

    results = run_all_in(data, starting_cash=1000)

    assert results["number_of_trades"] == 0
    assert results["ending_value"] == 1000
    assert results["total_return_pct"] == 0
    assert list(results["portfolio"]["portfolio_value"]) == [1000, 1000, 1000]
    csv_text = (temporary_folders / "logs" / "backtest_trades.csv").read_text()
    assert csv_text == "date,action,shares,price,value,cash_after,profit\n"
    report = (temporary_folders / "reports" / "backtest_report.md").read_text()
    assert "No trades were made" in report


def test_a_losing_backtest_is_reported_as_a_loss(temporary_folders):
    data = make_data([100, 50], ["BUY", "SELL"])

    results = run_all_in(data, starting_cash=1000)

    assert results["ending_value"] == 500
    assert results["total_return_pct"] == -50
    assert results["trades"]["profit"].iloc[1] == -500
    report = (temporary_folders / "reports" / "backtest_report.md").read_text()
    assert "| Total return | -50.00% |" in report
    assert "That is a loss of $500.00 (-50.00%)." in report
    assert "| -$500.00 |" in report


def test_saves_the_trade_history_csv(temporary_folders):
    results = run_all_in(example_data(), starting_cash=105)

    path = temporary_folders / "logs" / "backtest_trades.csv"
    assert results["trades_path"] == path
    assert path.read_text().splitlines() == [
        "date,action,shares,price,value,cash_after,profit",
        "2024-01-02,BUY,5,20.00,100.00,5.00,",
        "2024-01-04,SELL,5,50.00,250.00,255.00,150.00",
        "2024-01-05,BUY,6,40.00,240.00,15.00,",
    ]


def test_saves_a_markdown_report(temporary_folders):
    results = run_all_in(example_data(), starting_cash=105)

    path = temporary_folders / "reports" / "backtest_report.md"
    assert results["report_path"] == path
    report = path.read_text()
    assert report.startswith("# Backtest Report\n")
    assert "No real money was used" in report
    assert "| Period tested | 2024-01-01 to 2024-01-06 (6 trading days) |" in report
    assert "| Starting cash | $105.00 |" in report
    assert "| Ending portfolio value | $195.00 |" in report
    assert "| Total return | +85.71% |" in report
    assert "| Number of trades | 3 |" in report
    assert "| BUY trades | 2 |" in report
    assert "| SELL trades | 1 |" in report
    assert "That is a gain of $90.00 (+85.71%)." in report
    assert "still held 6 shares and $15.00 in cash" in report
    assert "would have ended at $305.00 (+190.48%)" in report
    assert "The strategy did worse by 104.76 percentage points." in report
    assert "- 1 signal was skipped." in report
    assert "| 1 | 2024-01-02 | BUY | 5 | $20.00 | $100.00 | $5.00 |  |" in report
    assert "| 2 | 2024-01-04 | SELL | 5 | $50.00 | $250.00 | $255.00 | +$150.00 |" in report


def test_a_new_run_replaces_the_old_files(temporary_folders):
    run_all_in(example_data(), starting_cash=105)
    run_all_in(make_data([10, 12], ["HOLD", "HOLD"]), starting_cash=1000)

    csv_text = (temporary_folders / "logs" / "backtest_trades.csv").read_text()
    assert csv_text == "date,action,shares,price,value,cash_after,profit\n"


def test_leaves_the_input_table_alone():
    data = example_data()
    before = data.copy()

    run_all_in(data, starting_cash=105)

    pd.testing.assert_frame_equal(data, before)


def test_works_on_the_real_strategy_output():
    from src.strategy import generate_signals

    closes = [10, 9, 8, 7, 10, 12, 14, 13, 9, 6, 5, 8, 12]
    dates = pd.date_range("2024-01-01", periods=len(closes), freq="D", name="Date")
    prices = pd.DataFrame({"Close": [float(c) for c in closes]}, index=dates)

    results = run_all_in(generate_signals(prices, short_window=2, long_window=3), 100)

    # BUY 10 shares at 10, SELL at 9 (cash 90), BUY 11 shares at 8 (cash 2),
    # still held at 12: 2 + 11 * 12 = 134.
    assert list(results["trades"]["action"]) == ["BUY", "SELL", "BUY"]
    assert results["ending_value"] == 134


@pytest.mark.parametrize("missing_column", ["Close", "signal"])
def test_missing_columns_give_a_friendly_error(missing_column, temporary_folders):
    data = example_data().drop(columns=[missing_column])

    with pytest.raises(ValueError) as caught:
        run_backtest(data)

    message = str(caught.value)
    assert f"no '{missing_column}' column" in message
    assert "Run generate_signals() from strategy.py first" in message
    assert not (temporary_folders / "reports").exists()  # nothing was saved


@pytest.mark.parametrize("starting_cash", [0, -100])
def test_starting_cash_must_be_positive(starting_cash):
    with pytest.raises(ValueError, match="starting_cash must be more than 0"):
        run_backtest(example_data(), starting_cash)


def test_empty_data_gives_a_friendly_error():
    with pytest.raises(ValueError, match="has no rows"):
        run_backtest(make_data([], []))


def test_missing_prices_give_a_friendly_error():
    data = example_data()
    data.loc[data.index[2], "Close"] = None

    with pytest.raises(ValueError, match="Close column has missing values"):
        run_backtest(data)


# --- The risk manager checks every simulated trade ---


def test_by_default_a_position_is_at_most_10_percent_of_the_account():
    # 10% of $10,000 is $1,000, which buys 20 shares at $50.
    data = make_data([50, 55, 60], ["BUY", "HOLD", "SELL"])

    results = run_backtest(data, starting_cash=10000, symbol="TEST")

    trades = results["trades"]
    assert list(trades["shares"]) == [20, 20]
    assert trades["cash_after"].iloc[0] == 9000
    assert trades["profit"].iloc[1] == 200  # 20 shares x $10
    assert results["ending_value"] == 10200
    assert results["blocked_trade_count"] == 0
    assert results["max_position_percent"] == 0.10
    assert results["symbol"] == "TEST"


def test_every_trade_is_sent_to_the_risk_manager_first(monkeypatch):
    seen = []

    def spy_on_risk_manager(trade, account_value, **settings):
        seen.append((dict(trade), account_value, settings))
        return {"allowed": True, "reason": "ok"}

    monkeypatch.setattr(backtester, "is_trade_allowed", spy_on_risk_manager)
    data = make_data([50, 55, 60], ["BUY", "HOLD", "SELL"])

    run_backtest(data, starting_cash=10000, symbol="TEST", max_position_percent=0.5, max_daily_trades=7)

    assert [trade for trade, _, _ in seen] == [
        {"symbol": "TEST", "side": "BUY", "price": 50.0, "quantity": 100},
        {"symbol": "TEST", "side": "SELL", "price": 60.0, "quantity": 100},
    ]
    assert [account_value for _, account_value, _ in seen] == [10000, 11000]
    assert seen[0][2] == {
        "current_positions": {"TEST": 0},
        "trades_today": 0,
        "max_daily_trades": 7,
        "max_position_percent": 0.5,
    }
    assert seen[1][2]["current_positions"] == {"TEST": 100}


def test_a_blocked_trade_is_skipped_logged_and_reported(temporary_folders, caplog):
    # One share costs $1,500, which is more than 10% of the $10,000 account.
    data = make_data([1500, 1600, 1700], ["BUY", "HOLD", "SELL"])

    with caplog.at_level("WARNING", logger="trading_bot"):
        results = run_backtest(data, starting_cash=10000, symbol="PRICEY")

    # Skipped: nothing was bought, so the cash is untouched.
    assert results["number_of_trades"] == 0
    assert results["ending_value"] == 10000
    assert list(results["portfolio"]["shares"]) == [0, 0, 0]

    # Recorded in the results.
    assert results["blocked_trade_count"] == 1
    blocked = results["blocked_trades"].iloc[0]
    assert (blocked["date"], blocked["action"], blocked["shares"]) == ("2024-01-01", "BUY", 1)
    assert "more than the limit of $1,000.00" in blocked["reason"]

    # Logged.
    assert "blocked BUY of 1 PRICEY" in caplog.text
    assert "more than the limit of $1,000.00" in caplog.text

    # Saved to its own file.
    csv_lines = (temporary_folders / "logs" / "backtest_blocked_trades.csv").read_text().splitlines()
    assert csv_lines[0] == "date,action,shares,price,value,reason"
    assert csv_lines[1].startswith("2024-01-01,BUY,1,1500.00,1500.00,")

    # Included in the report.
    report = (temporary_folders / "reports" / "backtest_report.md").read_text()
    assert "| Trades blocked by the risk manager | 1 |" in report
    assert "## Blocked trades" in report
    assert "| 1 | 2024-01-01 | BUY | 1 | $1,500.00 | $1,500.00 | The position would be worth" in report
    assert "The risk manager blocked 1 trade." in report


def test_a_blocked_sell_keeps_the_shares(monkeypatch):
    def block_sells(trade, account_value, **settings):
        if trade["side"] == "SELL":
            return {"allowed": False, "reason": "selling is blocked in this test"}
        return {"allowed": True, "reason": "ok"}

    monkeypatch.setattr(backtester, "is_trade_allowed", block_sells)
    data = make_data([50, 60, 70], ["BUY", "SELL", "HOLD"])

    results = run_backtest(data, starting_cash=10000)

    assert list(results["trades"]["action"]) == ["BUY"]
    assert results["shares_at_end"] == 20  # still held, because the SELL was blocked
    assert list(results["blocked_trades"]["action"]) == ["SELL"]
    assert results["ending_value"] == 9000 + 20 * 70


def test_the_report_says_when_nothing_was_blocked(temporary_folders):
    run_backtest(make_data([50, 55, 60], ["BUY", "HOLD", "SELL"]), starting_cash=10000)

    report = (temporary_folders / "reports" / "backtest_report.md").read_text()
    assert "| Trades blocked by the risk manager | 0 |" in report
    assert "The risk manager did not block any trade in this backtest." in report
    assert "at most 10% of the account" in report
    csv_text = (temporary_folders / "logs" / "backtest_blocked_trades.csv").read_text()
    assert csv_text == "date,action,shares,price,value,reason\n"


@pytest.mark.parametrize("bad_percent", [0, -0.1, 10, 1.5])
def test_the_position_limit_must_be_a_fraction(bad_percent):
    with pytest.raises(ValueError, match="Write 10% as 0.10"):
        run_backtest(example_data(), max_position_percent=bad_percent)


# --- Fixes from the code review ---


def test_a_price_of_zero_gives_a_friendly_error():
    with pytest.raises(ValueError, match="price of 0 or less"):
        run_backtest(make_data([10, 0, 12], ["BUY", "HOLD", "HOLD"]))


@pytest.mark.parametrize("bad_signal", ["buy", "Sell", "WAIT", None])
def test_unknown_signals_give_a_friendly_error(bad_signal):
    with pytest.raises(ValueError, match="only understands BUY, SELL and HOLD"):
        run_backtest(make_data([10, 11, 12], ["BUY", bad_signal, "HOLD"]))


def test_starting_cash_must_be_a_real_number():
    with pytest.raises(ValueError, match="starting_cash must be more than 0"):
        run_backtest(example_data(), starting_cash=float("nan"))


def test_the_daily_trade_limit_counts_trades_on_the_same_day():
    # Four rows that all carry the same date, as hourly data would.
    data = make_data([50, 51, 52, 53], ["BUY", "SELL", "BUY", "SELL"])
    data.index = pd.to_datetime(["2024-01-01"] * 4)

    results = run_backtest(data, starting_cash=10000, max_daily_trades=2)

    assert list(results["trades"]["action"]) == ["BUY", "SELL"]
    assert results["blocked_trade_count"] == 1
    assert "daily limit of 2 trades" in results["blocked_trades"]["reason"].iloc[0]
