"""Tests for src/strategy.py.

The prices here are small made-up lists, with short windows (2 and 3 days) so
every expected value can be worked out by hand.
"""

import warnings

import pandas as pd
import pytest

from src.strategy import generate_signals


def make_prices(closes) -> pd.DataFrame:
    """A price table with only the columns the strategy cares about."""
    dates = pd.date_range("2024-01-01", periods=len(closes), freq="D", name="Date")
    return pd.DataFrame({"Close": closes, "Volume": 1000}, index=dates)


def test_marks_only_the_days_the_averages_cross():
    # The same example as the table at the bottom of strategy.py, plus a few
    # more days so there is a second BUY.
    prices = make_prices([10, 9, 8, 7, 10, 12, 14, 13, 9, 6, 5, 8, 12])

    result = generate_signals(prices, short_window=2, long_window=3)

    assert list(result["signal"]) == [
        "HOLD",  # day 1: not enough days yet
        "HOLD",  # day 2: not enough days yet
        "HOLD",  # day 3: short below long, nothing to compare with yet
        "HOLD",  # day 4: still below
        "BUY",  # day 5: short crossed above long
        "HOLD",  # day 6: still above, no repeated BUY
        "HOLD",  # day 7
        "HOLD",  # day 8
        "SELL",  # day 9: short crossed below long
        "HOLD",  # day 10: still below, no repeated SELL
        "HOLD",  # day 11
        "BUY",  # day 12: crossed above again
        "HOLD",  # day 13
    ]


def test_calculates_the_moving_averages():
    prices = make_prices([10, 9, 8, 7, 10])

    result = generate_signals(prices, short_window=2, long_window=3)

    # The first rows are empty until there are enough days to average.
    assert pd.isna(result["short_ma"].iloc[0])
    assert list(result["short_ma"].iloc[1:]) == [9.5, 8.5, 7.5, 8.5]
    assert result["long_ma"].iloc[:2].isna().all()
    assert list(result["long_ma"].iloc[2:]) == pytest.approx([9.0, 8.0, 25 / 3])


def test_adds_three_columns_and_leaves_the_input_alone():
    prices = make_prices([10, 9, 8, 7, 10])
    before = prices.copy()

    result = generate_signals(prices, short_window=2, long_window=3)

    assert list(result.columns) == ["Close", "Volume", "short_ma", "long_ma", "signal"]
    assert list(result.index) == list(prices.index)
    pd.testing.assert_frame_equal(prices, before)


def test_default_windows_are_20_and_50():
    prices = make_prices([100.0 + day for day in range(60)])

    result = generate_signals(prices)

    assert result["short_ma"].notna().sum() == 60 - 19
    assert result["long_ma"].notna().sum() == 60 - 49


def test_no_signal_when_the_short_average_starts_above_and_stays_there():
    # Prices only rise, so the short average is above the long one from the
    # first day both exist. Nothing ever crosses.
    prices = make_prices([1, 2, 3, 4, 5, 6, 7, 8])

    result = generate_signals(prices, short_window=2, long_window=3)

    assert set(result["signal"]) == {"HOLD"}


def test_a_tie_between_the_averages_is_not_a_new_crossover():
    # With windows of 1 and 2, the averages are equal whenever the price is
    # the same two days running.
    prices = make_prices([5, 4, 6, 6, 7, 3])

    result = generate_signals(prices, short_window=1, long_window=2)

    assert list(result["signal"]) == [
        "HOLD",  # not enough days yet
        "HOLD",  # short below long
        "BUY",  # crossed above
        "HOLD",  # tie: still counts as above
        "HOLD",  # above again: this must not be a second BUY
        "SELL",  # crossed below
    ]


def test_signals_always_alternate_between_buy_and_sell():
    # A long zig-zag with many crossings.
    closes = [100 + 10 * ((day // 7) % 2) + (day % 5) for day in range(200)]

    result = generate_signals(make_prices(closes), short_window=3, long_window=8)

    signals = [signal for signal in result["signal"] if signal != "HOLD"]
    assert len(signals) > 10
    assert all(first != second for first, second in zip(signals, signals[1:]))


def test_runs_without_pandas_warnings():
    prices = make_prices([10, 9, 8, 7, 10, 12, 14, 13, 9])

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        generate_signals(prices, short_window=2, long_window=3)


def test_missing_close_column_gives_a_friendly_error():
    prices = make_prices([10, 9, 8, 7]).rename(columns={"Close": "close"})

    with pytest.raises(ValueError) as caught:
        generate_signals(prices, short_window=2, long_window=3)

    message = str(caught.value)
    assert "no 'Close' column" in message
    assert "['close', 'Volume']" in message


@pytest.mark.parametrize(
    "short_window, long_window, expected_message",
    [
        (50, 20, "must be smaller than long_window"),
        (20, 20, "must be smaller than long_window"),
        (0, 3, "must be at least 1"),
        (-2, 3, "must be at least 1"),
        (2.5, 3, "must be whole numbers"),
        ("2", 3, "must be whole numbers"),
    ],
)
def test_bad_window_sizes_give_a_friendly_error(short_window, long_window, expected_message):
    prices = make_prices([10, 9, 8, 7, 10, 12])

    with pytest.raises(ValueError, match=expected_message):
        generate_signals(prices, short_window, long_window)


def test_too_little_data_gives_a_friendly_error():
    prices = make_prices([10, 9, 8])

    with pytest.raises(ValueError, match="has 3 days, but this strategy needs more than 3"):
        generate_signals(prices, short_window=2, long_window=3)
