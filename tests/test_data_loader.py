"""Tests for src/data_loader.py.

These tests never touch the internet: yfinance is replaced with a fake that
returns a small made-up price table.
"""

from datetime import date

import pandas as pd
import pytest

from src import data_loader


def make_yahoo_frame() -> pd.DataFrame:
    """A small table shaped like what yfinance returns, deliberately unsorted."""
    index = pd.DatetimeIndex(
        ["2024-01-03", "2024-01-02", "2024-01-04"], tz="America/New_York", name="Date"
    )
    return pd.DataFrame(
        {
            "Open": [184.0, 187.0, 182.0],
            "High": [185.0, 188.0, 183.0],
            "Low": [183.0, 186.0, 181.0],
            "Close": [184.5, 187.5, 182.5],
            "Volume": [200, 100, 300],
            "Dividends": [0.0, 0.0, 0.0],
        },
        index=index,
    )


@pytest.fixture
def fake_yahoo(monkeypatch, tmp_path):
    """Replace yfinance.Ticker and send CSV files to a temporary folder.

    Returns a dict the test can inspect and change.
    """
    state = {"frames": {}, "calls": [], "raw_dir": tmp_path / "raw"}

    class FakeTicker:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, **kwargs):
            state["calls"].append((self.symbol, kwargs))
            frame = state["frames"].get(self.symbol)
            if isinstance(frame, Exception):
                raise frame
            return pd.DataFrame() if frame is None else frame

    monkeypatch.setattr(data_loader.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(data_loader.config, "RAW_DATA_DIR", state["raw_dir"])
    return state


def test_returns_clean_daily_prices(fake_yahoo):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()

    prices = data_loader.download_market_data("SPY", "2024-01-02", "2024-01-04")

    assert list(prices.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert prices.index.name == "Date"
    assert prices.index.tz is None
    assert list(prices.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    assert prices.loc["2024-01-02", "Close"] == 187.5


def test_accepts_date_objects_and_untidy_tickers(fake_yahoo):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()

    prices = data_loader.download_market_data(" spy ", date(2024, 1, 2), date(2024, 1, 4))

    assert len(prices) == 3
    assert (fake_yahoo["raw_dir"] / "SPY.csv").exists()


def test_includes_the_end_date(fake_yahoo):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()

    data_loader.download_market_data("SPY", "2024-01-02", "2024-01-04")

    symbol, kwargs = fake_yahoo["calls"][0]
    assert symbol == "SPY"
    assert kwargs["start"] == "2024-01-02"
    assert kwargs["end"] == "2024-01-05"  # yfinance's end date is exclusive
    assert kwargs["interval"] == "1d"
    assert kwargs["auto_adjust"] is True


def test_saves_a_readable_csv_copy(fake_yahoo):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()

    prices = data_loader.download_market_data("SPY", "2024-01-02", "2024-01-04")

    path = fake_yahoo["raw_dir"] / "SPY.csv"
    lines = path.read_text().splitlines()
    assert lines[0] == "Date,Open,High,Low,Close,Volume"
    assert lines[1] == "2024-01-02,187.0,188.0,186.0,187.5,100"
    assert len(lines) == 4

    loaded = pd.read_csv(path, index_col="Date", parse_dates=True)
    pd.testing.assert_frame_equal(loaded, prices, check_freq=False, check_index_type=False)


def test_empty_data_gives_a_friendly_error_and_no_file(fake_yahoo):
    with pytest.raises(ValueError) as caught:
        data_loader.download_market_data("NOPE", "2024-01-02", "2024-01-04")

    message = str(caught.value)
    assert "No data was downloaded for 'NOPE'" in message
    assert "ticker symbol spelled correctly" in message
    assert not fake_yahoo["raw_dir"].exists()


def test_download_problems_give_a_friendly_error(fake_yahoo):
    fake_yahoo["frames"]["SPY"] = ConnectionError("network is down")

    with pytest.raises(RuntimeError, match="Check your internet connection"):
        data_loader.download_market_data("SPY", "2024-01-02", "2024-01-04")


def test_rejects_start_date_after_end_date(fake_yahoo):
    with pytest.raises(ValueError, match="is after the end date"):
        data_loader.download_market_data("SPY", "2024-01-05", "2024-01-04")
    assert fake_yahoo["calls"] == []


@pytest.mark.parametrize("ticker", ["", "  ", "../etc/passwd", "SPY;AAPL", "-SPY", "SPY AAPL"])
def test_rejects_things_that_are_not_tickers(fake_yahoo, ticker):
    with pytest.raises(ValueError, match="does not look like a ticker symbol"):
        data_loader.download_market_data(ticker, "2024-01-02", "2024-01-04")
    assert fake_yahoo["calls"] == []
