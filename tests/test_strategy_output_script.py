"""Tests for src/test_strategy_output.py, the script that prints signals."""

import pandas as pd
import pytest

from src import test_strategy_output as script


def make_prices() -> pd.DataFrame:
    """Made-up prices with one BUY (day 5) and one SELL (day 9) for 2/3-day windows."""
    closes = [10, 9, 8, 7, 10, 12, 14, 13, 9, 6, 5, 4]
    dates = pd.date_range("2024-01-01", periods=len(closes), freq="D", name="Date")
    return pd.DataFrame({"Close": [float(c) for c in closes]}, index=dates)


@pytest.fixture
def small_windows(monkeypatch, tmp_path):
    """Use 2/3-day windows and a temporary folder instead of data/raw/."""
    monkeypatch.setattr(script.config, "SHORT_WINDOW", 2)
    monkeypatch.setattr(script.config, "LONG_WINDOW", 3)
    csv_path = tmp_path / "SPY.csv"
    monkeypatch.setattr(script, "SPY_CSV_PATH", csv_path)
    return csv_path


def test_uses_the_csv_when_it_exists(small_windows, monkeypatch, capsys):
    make_prices().to_csv(small_windows, date_format="%Y-%m-%d")

    def fail_if_called(*args):
        raise AssertionError("should not download when the CSV exists")

    monkeypatch.setattr(script, "download_market_data", fail_if_called)

    script.show_strategy_output()

    output = capsys.readouterr().out
    assert f"Loading SPY data from {small_windows}" in output
    assert "Using 12 days of prices, from 2024-01-01 to 2024-01-12." in output
    assert "2-day short average and a 3-day long average" in output
    assert "Total BUY signals:  1\n" in output
    assert "Total SELL signals: 1\n" in output

    # The signals section lists exactly the BUY day and the SELL day.
    signals_section = output.split("--- All BUY and SELL signals ---")[1].split("--- Signal")[0]
    signal_lines = [line for line in signals_section.splitlines() if line.startswith("2024")]
    assert [line.split()[0] for line in signal_lines] == ["2024-01-05", "2024-01-09"]
    assert [line.split()[-1] for line in signal_lines] == ["BUY", "SELL"]
    assert signal_lines[0].split() == ["2024-01-05", "10.0", "8.5", "8.33", "BUY"]

    # The last section shows the 10 newest days.
    last_section = output.split("--- Last 10 rows ---")[1]
    last_lines = [line for line in last_section.splitlines() if line.startswith("2024")]
    assert len(last_lines) == 10
    assert last_lines[0].startswith("2024-01-03")
    assert last_lines[-1].startswith("2024-01-12")


def test_downloads_when_the_csv_is_missing(small_windows, monkeypatch, capsys):
    calls = []

    def fake_download(ticker, start_date, end_date):
        calls.append((ticker, start_date, end_date))
        return make_prices()

    monkeypatch.setattr(script, "download_market_data", fake_download)

    script.show_strategy_output()

    output = capsys.readouterr().out
    assert "was not found, so downloading SPY data instead." in output
    assert "Total BUY signals:  1\n" in output
    assert len(calls) == 1
    ticker, start_date, end_date = calls[0]
    assert ticker == "SPY"
    assert (end_date - start_date).days == 365


def test_says_so_when_there_are_no_signals(small_windows, capsys):
    prices = make_prices()
    prices["Close"] = [float(day) for day in range(1, 13)]  # only ever rises
    prices.to_csv(small_windows, date_format="%Y-%m-%d")

    script.show_strategy_output()

    output = capsys.readouterr().out
    assert "There are no BUY or SELL signals in this data." in output
    assert "Total BUY signals:  0\n" in output
    assert "Total SELL signals: 0\n" in output
