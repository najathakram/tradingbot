"""Tests for src/broker.py.

Nothing here talks to Alpaca: the Alpaca connection is replaced with a fake,
and the keys are made-up values set only for the test.
"""

from types import SimpleNamespace

import pytest
from alpaca.common.exceptions import APIError
from alpaca.trading.enums import OrderSide, TimeInForce

from src import broker

FAKE_KEY = "PKTESTKEY1234567890"
FAKE_SECRET = "verysecretvalue987654321"
PAPER_URL = "https://paper-api.alpaca.markets"


class FakeClient:
    """Stands in for alpaca's TradingClient and remembers how it was used."""

    created = []  # every FakeClient that was made
    fail_with = None  # set to an exception to make calls fail

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.orders = []
        FakeClient.created.append(self)

    def get_account(self):
        if FakeClient.fail_with:
            raise FakeClient.fail_with
        return SimpleNamespace(
            status=SimpleNamespace(value="ACTIVE"),
            buying_power="200000",
            cash="100000",
            portfolio_value="100000.50",
            currency="USD",
            trading_blocked=False,
        )

    def get_all_positions(self):
        if FakeClient.fail_with:
            raise FakeClient.fail_with
        return [SimpleNamespace(symbol="SPY", qty="3"), SimpleNamespace(symbol="AAPL", qty="1.5")]

    def submit_order(self, order_data):
        if FakeClient.fail_with:
            raise FakeClient.fail_with
        self.orders.append(order_data)
        return SimpleNamespace(id="order-123", status=SimpleNamespace(value="accepted"))


@pytest.fixture(autouse=True)
def fake_alpaca(monkeypatch, tmp_path):
    """Use the fake connection, paper settings, and a temporary logs folder."""
    FakeClient.created = []
    FakeClient.fail_with = None
    monkeypatch.setattr(broker, "TradingClient", FakeClient)
    monkeypatch.setattr(broker.config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setenv("ALPACA_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ALPACA_SECRET_KEY", FAKE_SECRET)
    monkeypatch.setenv("ALPACA_BASE_URL", PAPER_URL)
    return tmp_path / "logs"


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


# --- get_account_info ---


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


def test_keys_are_never_printed_or_logged(capsys, fake_alpaca):
    FakeClient.fail_with = ConnectionError(f"failed for key {FAKE_KEY} with secret {FAKE_SECRET}")

    broker.get_account_info()
    broker.submit_paper_order("SPY", 1, "BUY")

    log_text = (fake_alpaca / "errors.log").read_text()
    assert FAKE_KEY not in log_text
    assert FAKE_SECRET not in log_text


# --- submit_paper_order ---


def test_submits_a_small_market_order_to_the_paper_account(capsys):
    order = broker.submit_paper_order("spy", 1, "buy")

    assert order.id == "order-123"
    [client] = FakeClient.created
    assert client.kwargs["paper"] is True
    [request] = client.orders
    assert request.symbol == "SPY"
    assert request.qty == 1
    assert request.side == OrderSide.BUY
    assert request.time_in_force == TimeInForce.DAY
    output = capsys.readouterr().out
    assert "Submitting a PAPER order (simulated money, not real): BUY 1 share(s) of SPY" in output
    assert output.index("Submitting a PAPER order") < output.index("Alpaca accepted the paper order")


def test_a_sell_order_uses_the_sell_side():
    broker.submit_paper_order("SPY", 2, "SELL")

    assert FakeClient.created[0].orders[0].side == OrderSide.SELL


@pytest.mark.parametrize("side", ["HOLD", "SHORT", "", None, 1])
def test_only_buy_and_sell_are_accepted(capsys, side):
    assert broker.submit_paper_order("SPY", 1, side) is None
    assert "must be BUY or SELL" in capsys.readouterr().out
    assert FakeClient.created == []


@pytest.mark.parametrize("quantity", [0, -1, -0.5, None, "1", float("nan"), True])
def test_a_quantity_of_zero_or_less_is_rejected(capsys, quantity):
    assert broker.submit_paper_order("SPY", quantity, "BUY") is None
    assert "must be more than 0" in capsys.readouterr().out
    assert FakeClient.created == []


def test_orders_above_the_test_limit_are_rejected(capsys):
    assert broker.submit_paper_order("SPY", broker.MAX_TEST_ORDER_QTY + 1, "BUY") is None
    assert "more than the test limit" in capsys.readouterr().out
    assert FakeClient.created == []
    assert broker.submit_paper_order("SPY", broker.MAX_TEST_ORDER_QTY, "BUY") is not None


@pytest.mark.parametrize("symbol", ["", "   ", None])
def test_a_missing_symbol_is_rejected(capsys, symbol):
    assert broker.submit_paper_order(symbol, 1, "BUY") is None
    assert "the symbol is missing" in capsys.readouterr().out


def test_no_order_is_sent_when_the_address_is_not_paper(monkeypatch):
    monkeypatch.setenv("ALPACA_BASE_URL", "https://api.alpaca.markets")

    assert broker.submit_paper_order("SPY", 1, "BUY") is None
    assert FakeClient.created == []


def test_a_rejected_order_is_explained_and_logged(capsys, fake_alpaca):
    FakeClient.fail_with = APIError('{"message": "insufficient buying power"}')

    assert broker.submit_paper_order("SPY", 1, "BUY") is None
    output = capsys.readouterr().out
    assert "Could not submit the paper BUY order for SPY." in output
    assert "Alpaca refused the request" in output
    assert "insufficient buying power" in (fake_alpaca / "errors.log").read_text()


# --- Fixes from the code review ---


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


def test_a_key_inside_an_error_is_hidden_on_screen_too(capsys):
    FakeClient.fail_with = ConnectionError(f"Invalid header value: '{FAKE_SECRET}' for key {FAKE_KEY}")

    broker.get_account_info()

    output = capsys.readouterr().out
    assert FAKE_SECRET not in output
    assert FAKE_KEY not in output
    assert "[hidden]" in output


def test_an_address_that_is_not_a_web_address_is_not_printed(monkeypatch, capsys):
    # Someone pasted a key into the address setting by mistake.
    monkeypatch.setenv("ALPACA_BASE_URL", "PKANOTHERKEY0987654321")

    assert broker.get_trading_client() is None

    output = capsys.readouterr().out
    assert "PKANOTHERKEY0987654321" not in output
    assert "(something that is not a web address)" in output


def test_get_positions_returns_shares_by_symbol():
    assert broker.get_positions() == {"SPY": 3.0, "AAPL": 1.5}


def test_get_positions_is_none_when_it_fails(capsys):
    FakeClient.fail_with = ConnectionError("network is down")

    assert broker.get_positions() is None
    assert "Could not read the paper account's positions." in capsys.readouterr().out


def test_every_order_carries_its_own_unique_label():
    broker.submit_paper_order("SPY", 1, "BUY")
    broker.submit_paper_order("SPY", 1, "BUY")

    first, second = (client.orders[0].client_order_id for client in FakeClient.created)
    assert first.startswith("tradingbot-") and second.startswith("tradingbot-")
    assert first != second
