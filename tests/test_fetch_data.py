"""Tests for src/fetch_data.py.

These tests never touch the internet: yfinance is replaced with a fake that
returns a small made-up price table.
"""

from datetime import date

import pandas as pd
import pytest

from src import fetch_data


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
def fake_yahoo(monkeypatch):
    """Replace yfinance.Ticker. Returns a dict the test can inspect and change."""
    state = {"frames": {}, "calls": []}

    class FakeTicker:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, **kwargs):
            state["calls"].append((self.symbol, kwargs))
            frame = state["frames"].get(self.symbol)
            if isinstance(frame, Exception):
                raise frame
            return pd.DataFrame() if frame is None else frame

    monkeypatch.setattr(fetch_data.yf, "Ticker", FakeTicker)
    return state


def test_parse_symbols_cleans_up_text():
    assert fetch_data.parse_symbols(" aapl, msft  AAPL,brk-b ") == ["AAPL", "MSFT", "BRK-B"]


@pytest.mark.parametrize("text", ["", " , ", "../etc/passwd", "AAPL;MSFT", "-AAPL"])
def test_parse_symbols_rejects_bad_input(text):
    with pytest.raises(ValueError):
        fetch_data.parse_symbols(text)


def test_download_history_returns_clean_daily_prices(fake_yahoo):
    fake_yahoo["frames"]["AAPL"] = make_yahoo_frame()

    prices = fetch_data.download_history("AAPL", date(2024, 1, 2), date(2024, 1, 4))

    assert list(prices.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert prices.index.name == "Date"
    assert prices.index.tz is None
    assert list(prices.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]))
    assert prices.loc["2024-01-02", "Close"] == 187.5


def test_download_history_includes_the_end_date(fake_yahoo):
    fake_yahoo["frames"]["AAPL"] = make_yahoo_frame()

    fetch_data.download_history("AAPL", date(2024, 1, 2), date(2024, 1, 4))

    symbol, kwargs = fake_yahoo["calls"][0]
    assert symbol == "AAPL"
    assert kwargs["start"] == "2024-01-02"
    assert kwargs["end"] == "2024-01-05"  # yfinance's end date is exclusive
    assert kwargs["interval"] == "1d"
    assert kwargs["auto_adjust"] is True


def test_download_history_fails_when_there_is_no_data(fake_yahoo):
    with pytest.raises(ValueError, match="No data returned for NOPE"):
        fetch_data.download_history("NOPE", date(2024, 1, 2), date(2024, 1, 4))


def test_download_history_rejects_start_after_end(fake_yahoo):
    with pytest.raises(ValueError, match="after end date"):
        fetch_data.download_history("AAPL", date(2024, 1, 5), date(2024, 1, 4))
    assert fake_yahoo["calls"] == []


def test_save_raw_writes_a_readable_csv(fake_yahoo, tmp_path):
    fake_yahoo["frames"]["AAPL"] = make_yahoo_frame()
    prices = fetch_data.download_history("AAPL", date(2024, 1, 2), date(2024, 1, 4))

    path = fetch_data.save_raw(prices, "AAPL", tmp_path / "raw")

    assert path == tmp_path / "raw" / "AAPL.csv"
    lines = path.read_text().splitlines()
    assert lines[0] == "Date,Open,High,Low,Close,Volume"
    assert lines[1] == "2024-01-02,187.0,188.0,186.0,187.5,100"
    assert len(lines) == 4

    loaded = pd.read_csv(path, index_col="Date", parse_dates=True)
    pd.testing.assert_frame_equal(loaded, prices, check_freq=False, check_index_type=False)


def test_fetch_symbols_keeps_going_after_a_failure(fake_yahoo, tmp_path):
    fake_yahoo["frames"]["AAPL"] = make_yahoo_frame()
    fake_yahoo["frames"]["BOOM"] = ConnectionError("network is down")
    fake_yahoo["frames"]["MSFT"] = make_yahoo_frame()

    failed = fetch_data.fetch_symbols(
        ["AAPL", "BOOM", "NOPE", "MSFT"], date(2024, 1, 2), date(2024, 1, 4), tmp_path
    )

    assert failed == ["BOOM", "NOPE"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["AAPL.csv", "MSFT.csv"]


def test_main_downloads_symbols_from_the_command_line(fake_yahoo, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_data, "RAW_DATA_DIR", tmp_path)
    fake_yahoo["frames"]["AAPL"] = make_yahoo_frame()

    exit_code = fetch_data.main(
        ["--symbols", "aapl", "--start", "2024-01-02", "--end", "2024-01-04"]
    )

    assert exit_code == 0
    assert (tmp_path / "AAPL.csv").exists()


def test_main_uses_symbols_from_the_environment(fake_yahoo, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_data, "RAW_DATA_DIR", tmp_path)
    monkeypatch.setenv("SYMBOLS", "MSFT")
    fake_yahoo["frames"]["MSFT"] = make_yahoo_frame()

    exit_code = fetch_data.main(["--start", "2024-01-02", "--end", "2024-01-04"])

    assert exit_code == 0
    assert [symbol for symbol, _ in fake_yahoo["calls"]] == ["MSFT"]


def test_main_reports_failure_with_exit_code_1(fake_yahoo, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch_data, "RAW_DATA_DIR", tmp_path)

    assert fetch_data.main(["--symbols", "NOPE", "--start", "2024-01-02"]) == 1
    assert fetch_data.main(["--symbols", "AAPL", "--start", "2024-02-01", "--end", "2024-01-01"]) == 1
    assert fetch_data.main(["--symbols", "../x"]) == 1
    assert list(tmp_path.iterdir()) == []
