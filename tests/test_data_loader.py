"""Tests for src/data_loader.py.

These tests never touch the internet: yfinance is replaced with a fake that
returns a small made-up price table.
"""

from datetime import date, datetime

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


@pytest.mark.parametrize("ticker", ["BRK-B", "^GSPC", "EURUSD=X", "brk.b"])
def test_accepts_tickers_with_punctuation(fake_yahoo, ticker):
    fake_yahoo["frames"][ticker.upper()] = make_yahoo_frame()

    data_loader.download_market_data(ticker, "2024-01-02", "2024-01-04")

    assert (fake_yahoo["raw_dir"] / f"{ticker.upper()}.csv").exists()


@pytest.mark.parametrize(
    "start, end",
    [
        (" 2024-01-02 ", "2024-01-04"),
        (datetime(2024, 1, 2, 15, 30), pd.Timestamp("2024-01-04")),
    ],
)
def test_accepts_other_ways_of_giving_dates(fake_yahoo, start, end):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()

    data_loader.download_market_data("SPY", start, end)

    _, kwargs = fake_yahoo["calls"][0]
    assert (kwargs["start"], kwargs["end"]) == ("2024-01-02", "2024-01-05")


@pytest.mark.parametrize(
    "bad_date", ["next tuesday", "31st Dec", "01/02/2024", "2024-13-45", "", None, pd.NaT]
)
def test_rejects_things_that_are_not_dates(fake_yahoo, bad_date):
    with pytest.raises(ValueError, match="start date .* is not a date"):
        data_loader.download_market_data("SPY", bad_date, "2024-01-04")
    with pytest.raises(ValueError, match="end date .* is not a date"):
        data_loader.download_market_data("SPY", "2024-01-02", bad_date)
    assert fake_yahoo["calls"] == []


@pytest.mark.parametrize(
    "ticker", ["", "  ", "../etc/passwd", "SPY;AAPL", "-SPY", "SPY AAPL", "^", "SP^Y"]
)
def test_rejects_things_that_are_not_tickers(fake_yahoo, ticker):
    with pytest.raises(ValueError, match="does not look like a ticker symbol"):
        data_loader.download_market_data(ticker, "2024-01-02", "2024-01-04")
    assert fake_yahoo["calls"] == []


def test_preview_of_healthy_data(fake_yahoo, capsys):
    fake_yahoo["frames"]["SPY"] = make_yahoo_frame()
    prices = data_loader.download_market_data("SPY", "2024-01-02", "2024-01-04")
    before = prices.copy()

    result = data_loader.preview_market_data(prices)

    output = capsys.readouterr().out
    assert "1. First 5 rows" in output
    assert "2. Last 5 rows" in output
    assert "   Open, High, Low, Close, Volume\n" in output
    assert "4. Number of rows: 3\n" in output
    assert "None found. Every cell has a value." in output
    for column in ["Open", "High", "Low", "Close", "Volume"]:
        assert f"   {column:<7} found\n" in output
    assert "All 5 required columns are present." in output
    assert "MISSING" not in output
    assert result is None
    pd.testing.assert_frame_equal(prices, before)  # the preview changes nothing


def test_preview_points_out_missing_values_and_columns(capsys):
    broken = pd.DataFrame(
        {
            "Open": [1.0, None, 3.0],
            "High": [2.0, 3.0, 4.0],
            "Close": [None, None, 3.5],
            "Extra": [1, 2, 3],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
    )

    data_loader.preview_market_data(broken)

    output = capsys.readouterr().out
    assert "   Open, High, Close, Extra\n" in output
    assert "Found 3 missing value(s):" in output
    assert "     Open: 1\n" in output
    assert "     Close: 2\n" in output
    assert "     High:" not in output
    assert "   Open    found\n" in output
    assert "   Low     MISSING\n" in output
    assert "   Volume  MISSING\n" in output
    assert "Problem: these columns are missing: Low, Volume" in output


def test_preview_of_an_empty_table_does_not_crash(capsys):
    data_loader.preview_market_data(pd.DataFrame())

    output = capsys.readouterr().out
    assert "4. Number of rows: 0\n" in output
    assert "Problem: these columns are missing: Open, High, Low, Close, Volume" in output
