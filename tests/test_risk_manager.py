"""Tests for src/risk_manager.py."""

import math

import pytest

from src.risk_manager import calculate_position_size, is_trade_allowed


def good_trade(**changes):
    """A trade that passes every check on a $10,000 account."""
    trade = {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": 10}
    trade.update(changes)
    return trade


# --- calculate_position_size ---


@pytest.mark.parametrize(
    "account_value, price, expected",
    [
        (10000, 50, 20),  # $1,000 limit / $50
        (10000, 700, 1),  # rounds down: 1.43 shares becomes 1
        (10000, 1000, 1),  # exactly on the limit
        (10000, 1500, 0),  # one share costs more than the limit
        (100000, 728.32, 13),
    ],
)
def test_position_size_is_whole_shares_within_10_percent(account_value, price, expected):
    quantity = calculate_position_size(account_value, price)

    assert quantity == expected
    assert isinstance(quantity, int)
    assert quantity * price <= account_value * 0.10


def test_position_size_uses_the_given_percentage():
    assert calculate_position_size(10000, 50, max_position_percent=0.25) == 50
    assert calculate_position_size(10000, 50, max_position_percent=1.0) == 200


@pytest.mark.parametrize("bad", [0, -5, None, "50", math.nan, math.inf, True])
def test_position_size_is_zero_for_invalid_inputs(bad):
    assert calculate_position_size(bad, 50) == 0  # bad account value
    assert calculate_position_size(10000, bad) == 0  # bad price
    assert calculate_position_size(10000, 50, max_position_percent=bad) == 0


# --- is_trade_allowed ---


def test_a_sensible_trade_is_allowed():
    answer = is_trade_allowed(good_trade(), account_value=10000)

    assert answer == {"allowed": True, "reason": "The trade passed every risk check."}


@pytest.mark.parametrize(
    "trade, expected_words",
    [
        (good_trade(symbol=None), "has no symbol"),
        (good_trade(symbol="   "), "has no symbol"),
        ({"side": "BUY", "price": 50, "quantity": 10}, "has no symbol"),
        (good_trade(side="HOLD"), "must be BUY or SELL"),
        (good_trade(side="buy"), "must be BUY or SELL"),
        (good_trade(side=None), "must be BUY or SELL"),
        (good_trade(price=0), "price is missing or not above 0"),
        (good_trade(price=-1), "price is missing or not above 0"),
        (good_trade(price=None), "price is missing or not above 0"),
        (good_trade(price=math.nan), "price is missing or not above 0"),
        (good_trade(quantity=0), "quantity is missing or not above 0"),
        (good_trade(quantity=-3), "quantity is missing or not above 0"),
        (good_trade(quantity=None), "quantity is missing or not above 0"),
        ("BUY 10 SPY", "not a dictionary"),
        (None, "not a dictionary"),
    ],
)
def test_incomplete_trades_are_blocked(trade, expected_words):
    answer = is_trade_allowed(trade, account_value=10000)

    assert answer["allowed"] is False
    assert expected_words in answer["reason"]


@pytest.mark.parametrize("account_value", [0, -100, None, math.nan])
def test_a_missing_account_value_blocks_the_trade(account_value):
    answer = is_trade_allowed(good_trade(), account_value=account_value)

    assert answer["allowed"] is False
    assert "account value is missing or not above 0" in answer["reason"]


def test_the_daily_trade_limit_blocks_further_trades():
    assert is_trade_allowed(good_trade(), 10000, trades_today=2)["allowed"] is True

    at_limit = is_trade_allowed(good_trade(), 10000, trades_today=3)
    assert at_limit["allowed"] is False
    assert "daily limit of 3 trades" in at_limit["reason"]

    assert is_trade_allowed(good_trade(), 10000, trades_today=5)["allowed"] is False
    assert is_trade_allowed(good_trade(), 10000, trades_today=5, max_daily_trades=10)["allowed"] is True


def test_a_position_above_the_limit_is_blocked():
    # 21 shares at $50 is $1,050, just over 10% of $10,000.
    answer = is_trade_allowed(good_trade(quantity=21), account_value=10000)

    assert answer["allowed"] is False
    assert "$1,050.00" in answer["reason"]
    assert "limit of $1,000.00 (10% of the $10,000.00 account)" in answer["reason"]


def test_a_position_exactly_on_the_limit_is_allowed():
    assert is_trade_allowed(good_trade(quantity=20), account_value=10000)["allowed"] is True
    # Whatever calculate_position_size suggests must always pass.
    for account_value, price in [(10000, 33.33), (12345.67, 7.89), (10028.12, 704.8793)]:
        quantity = calculate_position_size(account_value, price)
        answer = is_trade_allowed(good_trade(price=price, quantity=quantity), account_value)
        assert answer["allowed"] is True, (account_value, price, answer["reason"])


def test_shares_already_held_count_towards_the_limit():
    # 15 held + 10 more = 25 shares = $1,250, over the $1,000 limit.
    answer = is_trade_allowed(good_trade(), 10000, current_positions={"SPY": 15})
    assert answer["allowed"] is False
    assert "$1,250.00" in answer["reason"]

    # Shares of a different stock do not count.
    assert is_trade_allowed(good_trade(), 10000, current_positions={"AAPL": 500})["allowed"] is True


def test_a_bigger_limit_allows_a_bigger_position():
    trade = good_trade(quantity=100)  # $5,000

    assert is_trade_allowed(trade, 10000)["allowed"] is False
    assert is_trade_allowed(trade, 10000, max_position_percent=0.5)["allowed"] is True


def test_selling_is_not_held_to_the_position_limit():
    # The position grew to $3,000, far above the $1,000 limit. Selling it
    # must still be allowed, because selling makes the position smaller.
    trade = good_trade(side="SELL", price=150, quantity=20)

    assert is_trade_allowed(trade, 10000, current_positions={"SPY": 20})["allowed"] is True


def test_selling_more_than_is_held_is_blocked_when_positions_are_known():
    trade = good_trade(side="SELL", quantity=10)

    too_many = is_trade_allowed(trade, 10000, current_positions={"SPY": 4})
    assert too_many["allowed"] is False
    assert "only 4 are held" in too_many["reason"]

    holding_nothing = is_trade_allowed(trade, 10000, current_positions={})
    assert holding_nothing["allowed"] is False

    # When positions are not given at all, the check cannot run.
    assert is_trade_allowed(trade, 10000)["allowed"] is True


def test_the_first_failed_check_decides_the_reason():
    # This trade has several problems. The missing symbol is reported first.
    answer = is_trade_allowed({"side": "HOLD", "price": 0, "quantity": 0}, account_value=0, trades_today=9)

    assert "has no symbol" in answer["reason"]
