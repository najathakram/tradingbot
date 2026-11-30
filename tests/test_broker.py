"""Tests for src/broker.py.

Nothing here talks to Alpaca: the Alpaca connection is replaced with a fake,
and the keys are made-up values set only for the test.
"""

from types import SimpleNamespace

import pytest
from alpaca.common.exceptions import APIError
from alpaca.trading.enums import OrderSide, QueryOrderStatus, TimeInForce

from src import broker, pending_trade

FAKE_KEY = "PKTESTKEY1234567890"
FAKE_SECRET = "verysecretvalue987654321"
PAPER_URL = "https://paper-api.alpaca.markets"
ALLOWED = {"allowed": True, "reason": "The trade passed every risk check."}


def fake_order(symbol, side, qty, filled="0"):
    return SimpleNamespace(symbol=symbol, side=SimpleNamespace(value=side), qty=qty, filled_qty=filled)


class FakeClient:
    """Stands in for alpaca's TradingClient and remembers how it was used."""

    created = []  # every FakeClient that was made
    fail_with = None  # set to an exception to make calls fail
    submitted = []  # every order that was sent, across all clients
    positions = []  # what the account holds
    open_orders = []  # orders still waiting to fill
    orders_today = []  # every order sent today
    portfolio_value = "100000.50"

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        FakeClient.created.append(self)

    def _maybe_fail(self):
        if FakeClient.fail_with:
            raise FakeClient.fail_with

    def get_account(self):
        self._maybe_fail()
        return SimpleNamespace(
            status=SimpleNamespace(value="ACTIVE"),
            buying_power="200000",
            cash="100000",
            portfolio_value=FakeClient.portfolio_value,
            currency="USD",
            trading_blocked=False,
        )

    def get_all_positions(self):
        self._maybe_fail()
        return FakeClient.positions

    def get_orders(self, filter=None):
        self._maybe_fail()
        self.last_filter = filter
        return FakeClient.open_orders if filter.status == QueryOrderStatus.OPEN else FakeClient.orders_today

    def submit_order(self, order_data):
        self._maybe_fail()
        FakeClient.submitted.append(order_data)
        return SimpleNamespace(id="order-123", status=SimpleNamespace(value="accepted"))


@pytest.fixture(autouse=True)
def fake_alpaca(monkeypatch, tmp_path):
    """Use the fake connection, paper settings, and temporary folders."""
    FakeClient.created = []
    FakeClient.fail_with = None
    FakeClient.submitted = []
    FakeClient.positions = []
    FakeClient.open_orders = []
    FakeClient.orders_today = []
    FakeClient.portfolio_value = "100000.50"
    monkeypatch.setattr(broker, "TradingClient", FakeClient)
    monkeypatch.setattr(broker.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(broker.config, "PENDING_DIR", tmp_path / "pending")
    monkeypatch.setattr(broker.config, "MAX_POSITION_PERCENT", 0.10)
    monkeypatch.setattr(broker.config, "MAX_DAILY_TRADES", 3)
    monkeypatch.setenv("ALPACA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ALPACA_SECRET_KEY", FAKE_SECRET)
    monkeypatch.setenv("ALPACA_BASE_URL", PAPER_URL)
    return tmp_path / "logs"


def approve_pending(symbol="SPY", side="BUY", quantity=1, price=500.0):
    """Create a pending trade and mark it APPROVED, as approve_trade.py does."""
    pending_trade.clear_pending_trade()
    pending_trade.create_pending_trade(
        {"symbol": symbol, "side": side, "quantity": quantity, "price": price}, ALLOWED
    )
    pending_trade.update_pending_trade_status("APPROVED")


# --- get_trading_client ---


def test_connects_in_paper_mode_with_the_keys_from_the_environment():
    client = broker.get_trading_client()

    assert client.kwargs == {"api_key": FAKE_KEY, "secret_key": FAKE_SECRET, "paper": True}


@pytest.mark.parametrize("address", [PAPER_URL + "/", PAPER_URL + "/v2", "  " + PAPER_URL + "/v2/  "])
def test_accepts_the_paper_address_written_slightly_differently(monkeypatch, address):
    monkeypatch.setenv("ALPACA_BASE_URL", address)

    assert broker.get_trading_client() is not None


@pytest.mark.parametrize(
    "address",
    [
        "https://api.alpaca.markets",  # the LIVE trading address
        "https://api.alpaca.markets/v2",
        "http://paper-api.alpaca.markets",  # not https
        "https://paper-api.alpaca.markets.example.com",
        "https://example.com/paper-api.alpaca.markets",
        "",
    ],
)
def test_refuses_any_address_that_is_not_paper_trading(monkeypatch, capsys, address):
    monkeypatch.setenv("ALPACA_BASE_URL", address)

    assert broker.get_trading_client() is None
    assert FakeClient.created == []  # no connection was even attempted
    assert "is not the paper trading address" in capsys.readouterr().out


@pytest.mark.parametrize(
    "key, secret, named",
    [
        ("", FAKE_SECRET, "ALPACA_API_KEY"),
        (FAKE_KEY, "", "ALPACA_SECRET_KEY"),
        ("", "", "ALPACA_API_KEY, ALPACA_SECRET_KEY"),
        ("your_paper_api_key_here", "your_paper_secret_key_here", "ALPACA_API_KEY, ALPACA_SECRET_KEY"),
    ],
)
def test_missing_keys_give_a_clear_message(monkeypatch, capsys, key, secret, named):
    monkeypatch.setenv("ALPACA_API_KEY", key)
    monkeypatch.setenv("ALPACA_SECRET_KEY", secret)

    assert broker.get_trading_client() is None
    output = capsys.readouterr().out
    assert f"missing from your .env file: {named}" in output
    assert "PAPER trading dashboard" in output
    assert FakeClient.created == []


def test_spaces_and_line_breaks_around_a_key_are_removed(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", f"  {FAKE_KEY}\n")
    monkeypatch.setenv("ALPACA_SECRET_KEY", f"\t{FAKE_SECRET} ")

    client = broker.get_trading_client()

    assert client.kwargs["api_key"] == FAKE_KEY
    assert client.kwargs["secret_key"] == FAKE_SECRET


def test_a_key_with_a_space_or_tab_inside_is_refused_without_showing_it(monkeypatch, capsys, fake_alpaca):
    monkeypatch.setenv("ALPACA_SECRET_KEY", "verysecret\tvalue987654321")

    assert broker.get_trading_client() is None

    output = capsys.readouterr().out
    assert "ALPACA_SECRET_KEY in your .env file contains a space, a tab or a line break" in output
    assert "value987654321" not in output
    assert "value987654321" not in (fake_alpaca / "errors.log").read_text()
    assert FakeClient.created == []


def test_an_address_that_is_not_a_web_address_is_not_printed(monkeypatch, capsys):
    # Someone pasted a key into the address setting by mistake.
    monkeypatch.setenv("ALPACA_BASE_URL", "PKANOTHERKEY0987654321")

    assert broker.get_trading_client() is None

    output = capsys.readouterr().out
    assert "PKANOTHERKEY0987654321" not in output
    assert "(something that is not a web address)" in output


# --- Reading the account ---


def test_account_info_is_returned_as_plain_numbers():
    assert broker.get_account_info() == {
        "status": "ACTIVE",
        "buying_power": 200000.0,
        "cash": 100000.0,
        "portfolio_value": 100000.50,
        "currency": "USD",
        "trading_blocked": False,
    }


def test_account_info_is_none_when_the_keys_are_missing(monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "")

    assert broker.get_account_info() is None


def test_a_connection_problem_is_explained_not_raised(capsys, fake_alpaca):
    FakeClient.fail_with = ConnectionError("network is down")

    assert broker.get_account_info() is None
    output = capsys.readouterr().out
    assert "Could not read the paper account." in output
    assert "Check your internet connection" in output
    assert "network is down" in (fake_alpaca / "errors.log").read_text()


def test_rejected_keys_are_explained(capsys):
    error = APIError('{"message": "forbidden."}', http_error=SimpleNamespace(response=SimpleNamespace(status_code=403)))
    FakeClient.fail_with = error

    assert broker.get_account_info() is None
    assert "Alpaca did not accept the keys" in capsys.readouterr().out


def test_a_key_inside_an_error_is_hidden_on_screen_and_in_the_log(capsys, fake_alpaca):
    FakeClient.fail_with = ConnectionError(f"Invalid header value: '{FAKE_SECRET}' for key {FAKE_KEY}")

    broker.get_account_info()

    output = capsys.readouterr().out
    log_text = (fake_alpaca / "errors.log").read_text()
    for text in (output, log_text):
        assert FAKE_SECRET not in text
        assert FAKE_KEY not in text
        assert "[hidden]" in text


def test_get_positions_returns_shares_by_symbol():
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="3"), SimpleNamespace(symbol="AAPL", qty="1.5")]

    assert broker.get_positions() == {"SPY": 3.0, "AAPL": 1.5}


def test_get_positions_is_none_when_it_fails(capsys):
    FakeClient.fail_with = ConnectionError("network is down")

    assert broker.get_positions() is None
    assert "Could not read the paper account's positions." in capsys.readouterr().out


# --- Orders that are waiting, and orders sent today ---


def test_open_orders_report_the_part_still_waiting():
    FakeClient.open_orders = [
        fake_order("SPY", "buy", "5", filled="2"),
        fake_order("AAPL", "sell", "4"),
        fake_order("MSFT", "buy", "3", filled="3"),  # nothing left to fill
    ]

    assert broker.get_open_orders() == [
        {"symbol": "SPY", "side": "BUY", "quantity": 3.0},
        {"symbol": "AAPL", "side": "SELL", "quantity": 4.0},
    ]


def test_waiting_buy_orders_count_as_held_before_a_buy():
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="10")]
    FakeClient.open_orders = [fake_order("SPY", "buy", "4"), fake_order("AAPL", "buy", "2"), fake_order("SPY", "sell", "1")]

    assert broker.get_shares_for_risk_check("BUY") == {"SPY": 14.0, "AAPL": 2.0}


def test_waiting_sell_orders_are_taken_off_before_a_sell():
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="10")]
    FakeClient.open_orders = [fake_order("SPY", "sell", "4"), fake_order("SPY", "buy", "7")]

    assert broker.get_shares_for_risk_check("SELL") == {"SPY": 6.0}


def test_count_orders_today_asks_alpaca_for_orders_since_midnight_new_york():
    FakeClient.orders_today = [fake_order("SPY", "buy", "1"), fake_order("SPY", "sell", "1")]

    assert broker.count_orders_today() == 2

    request = FakeClient.created[-1].last_filter
    assert request.status == QueryOrderStatus.ALL
    assert (request.after.hour, request.after.minute) == (0, 0)
    assert str(request.after.tzinfo) == "America/New_York"


@pytest.mark.parametrize("function", ["get_open_orders", "count_orders_today"])
def test_order_lookups_are_none_when_they_fail(function):
    FakeClient.fail_with = ConnectionError("network is down")

    assert getattr(broker, function)() is None
    assert broker.get_shares_for_risk_check("BUY") is None


# --- The risk check against the live paper account ---


def test_the_live_check_passes_the_account_facts_to_the_risk_manager(monkeypatch):
    seen = {}

    def spy_on_risk_manager(trade, **facts):
        seen["trade"], seen["facts"] = trade, facts
        return ALLOWED

    monkeypatch.setattr(broker, "is_trade_allowed", spy_on_risk_manager)
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="2")]
    FakeClient.open_orders = [fake_order("SPY", "buy", "1")]
    FakeClient.orders_today = [fake_order("SPY", "buy", "1")]

    assert broker.check_trade_with_live_account("SPY", "BUY", 1, 500.0) == ALLOWED

    assert seen["trade"] == {"symbol": "SPY", "side": "BUY", "price": 500.0, "quantity": 1}
    assert seen["facts"] == {
        "account_value": 100000.50,
        "current_positions": {"SPY": 3.0},
        "trades_today": 1,
        "max_daily_trades": 3,
        "max_position_percent": 0.10,
    }


def test_the_live_check_blocks_when_waiting_orders_fill_the_limit():
    # 10% of $100,000.50 is about $10,000, which is 20 shares at $500.
    # 15 are held and 5 more are on order, so one more is too many.
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="15")]
    FakeClient.open_orders = [fake_order("SPY", "buy", "5")]

    answer = broker.check_trade_with_live_account("SPY", "BUY", 1, 500.0)

    assert answer["allowed"] is False
    assert "$10,500.00" in answer["reason"]


def test_the_live_check_blocks_after_the_daily_order_limit():
    FakeClient.orders_today = [fake_order("SPY", "buy", "1")] * 3

    answer = broker.check_trade_with_live_account("SPY", "BUY", 1, 500.0)

    assert answer["allowed"] is False
    assert "daily limit of 3 trades" in answer["reason"]


def test_the_live_check_is_none_when_the_account_cannot_be_read():
    FakeClient.fail_with = ConnectionError("network is down")

    assert broker.check_trade_with_live_account("SPY", "BUY", 1, 500.0) is None


def test_the_live_check_is_none_without_an_account_value(capsys):
    FakeClient.portfolio_value = None

    assert broker.check_trade_with_live_account("SPY", "BUY", 1, 500.0) is None
    assert "did not report its value" in capsys.readouterr().out


# --- submit_paper_order: only an approved, risk-checked order is sent ---


def test_an_approved_order_is_sent_as_a_small_paper_market_order(capsys):
    approve_pending("SPY", "BUY", 1)

    order = broker.submit_paper_order("spy", 1, "buy", 500.0)

    assert order.id == "order-123"
    [request] = FakeClient.submitted
    assert request.symbol == "SPY"
    assert request.qty == 1
    assert request.side == OrderSide.BUY
    assert request.time_in_force == TimeInForce.DAY
    assert request.client_order_id.startswith("tradingbot-")
    assert all(client.kwargs["paper"] is True for client in FakeClient.created)
    output = capsys.readouterr().out
    assert "Submitting a PAPER order (simulated money, not real): BUY 1 share(s) of SPY" in output
    assert output.index("Submitting a PAPER order") < output.index("Alpaca accepted the paper order")


def test_no_order_without_a_pending_trade(capsys, fake_alpaca):
    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None

    assert FakeClient.submitted == []
    assert "there is no approved pending trade" in capsys.readouterr().out
    assert "no approved pending trade" in (fake_alpaca / "errors.log").read_text()


@pytest.mark.parametrize("status", ["PENDING_APPROVAL", "REJECTED", "SUBMITTED", "FAILED", "BLOCKED", "EXPIRED"])
def test_no_order_unless_the_pending_trade_is_approved(status):
    approve_pending("SPY", "BUY", 1)
    pending_trade.update_pending_trade_status(status)

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert FakeClient.submitted == []


@pytest.mark.parametrize(
    "symbol, qty, side",
    [("AAPL", 1, "BUY"), ("SPY", 2, "BUY"), ("SPY", 1, "SELL")],
)
def test_no_order_that_differs_from_the_approved_trade(symbol, qty, side):
    approve_pending("SPY", "BUY", 1)

    assert broker.submit_paper_order(symbol, qty, side, 500.0) is None
    assert FakeClient.submitted == []


def test_no_order_when_the_pending_file_is_damaged(fake_alpaca, tmp_path):
    (tmp_path / "pending").mkdir()
    (tmp_path / "pending" / "pending_trade.json").write_text('{"status": "APPROVED"}')

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert FakeClient.submitted == []


def test_no_order_if_approval_were_ever_switched_off(monkeypatch):
    approve_pending("SPY", "BUY", 1)
    monkeypatch.setattr(broker.config, "REQUIRE_APPROVAL", False)

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert FakeClient.submitted == []


def test_the_risk_manager_can_still_block_an_approved_order(capsys, fake_alpaca):
    approve_pending("SPY", "BUY", 1)
    FakeClient.orders_today = [fake_order("SPY", "buy", "1")] * 3  # the daily limit is used up

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None

    assert FakeClient.submitted == []
    assert "the risk manager blocked it" in capsys.readouterr().out
    assert "daily limit of 3 trades" in (fake_alpaca / "blocked_trades.csv").read_text()


def test_the_risk_check_cannot_be_skipped_by_the_caller(monkeypatch):
    approve_pending("SPY", "BUY", 1)
    asked = []
    monkeypatch.setattr(
        broker, "is_trade_allowed", lambda trade, **facts: asked.append(trade) or {"allowed": False, "reason": "no"}
    )

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert len(asked) == 1  # submit_paper_order asked by itself
    assert FakeClient.submitted == []


def test_no_order_when_the_account_cannot_be_read_for_the_risk_check():
    approve_pending("SPY", "BUY", 1)
    FakeClient.portfolio_value = None

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert FakeClient.submitted == []


def test_an_approved_sell_of_held_shares_is_sent():
    approve_pending("SPY", "SELL", 2)
    FakeClient.positions = [SimpleNamespace(symbol="SPY", qty="2")]

    assert broker.submit_paper_order("SPY", 2, "SELL", 500.0) is not None
    assert FakeClient.submitted[0].side == OrderSide.SELL


def test_an_approved_sell_of_shares_not_held_is_blocked():
    approve_pending("SPY", "SELL", 2)

    assert broker.submit_paper_order("SPY", 2, "SELL", 500.0) is None
    assert FakeClient.submitted == []


@pytest.mark.parametrize("side", ["HOLD", "SHORT", "", None, 1])
def test_only_buy_and_sell_are_accepted(capsys, side):
    assert broker.submit_paper_order("SPY", 1, side, 500.0) is None
    assert "must be BUY or SELL" in capsys.readouterr().out
    assert FakeClient.created == []


@pytest.mark.parametrize("quantity", [0, -1, -0.5, None, "1", float("nan"), True])
def test_a_quantity_of_zero_or_less_is_rejected(capsys, quantity):
    assert broker.submit_paper_order("SPY", quantity, "BUY", 500.0) is None
    assert "must be more than 0" in capsys.readouterr().out
    assert FakeClient.created == []


def test_orders_above_the_test_limit_are_rejected(capsys):
    too_many = broker.MAX_TEST_ORDER_QTY + 1
    approve_pending("SPY", "BUY", too_many, price=10.0)

    assert broker.submit_paper_order("SPY", too_many, "BUY", 10.0) is None
    assert "more than the test limit" in capsys.readouterr().out
    assert FakeClient.submitted == []


@pytest.mark.parametrize("symbol", ["", "   ", None])
def test_a_missing_symbol_is_rejected(capsys, symbol):
    assert broker.submit_paper_order(symbol, 1, "BUY", 500.0) is None
    assert "the symbol is missing" in capsys.readouterr().out


def test_no_order_is_sent_when_the_address_is_not_paper(monkeypatch):
    approve_pending("SPY", "BUY", 1)
    monkeypatch.setenv("ALPACA_BASE_URL", "https://api.alpaca.markets")

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    assert FakeClient.created == []


def test_every_order_carries_its_own_unique_label():
    approve_pending("SPY", "BUY", 1)
    broker.submit_paper_order("SPY", 1, "BUY", 500.0)
    broker.submit_paper_order("SPY", 1, "BUY", 500.0)

    first, second = (order.client_order_id for order in FakeClient.submitted)
    assert first != second


def test_an_order_alpaca_refuses_is_explained_and_logged(capsys, fake_alpaca, monkeypatch):
    approve_pending("SPY", "BUY", 1)
    real_submit = FakeClient.submit_order

    def refuse(self, order_data):
        raise APIError('{"message": "insufficient buying power"}')

    monkeypatch.setattr(FakeClient, "submit_order", refuse)

    assert broker.submit_paper_order("SPY", 1, "BUY", 500.0) is None
    output = capsys.readouterr().out
    assert "Could not submit the paper BUY order for SPY." in output
    assert "Alpaca refused the request" in output
    assert "insufficient buying power" in (fake_alpaca / "errors.log").read_text()
    assert real_submit is not None
