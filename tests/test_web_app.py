"""Tests for src/web_app.py: building the price file and serving the page.

No test here touches the internet: downloads are replaced with made-up prices.
"""

import json
import threading
import urllib.request
from datetime import date
from functools import partial
from http.server import ThreadingHTTPServer

import pandas as pd
import pytest

from src import web_app


def make_prices() -> pd.DataFrame:
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    return pd.DataFrame(
        {
            "Open": [10.123456, 11.0, 12.0],
            "High": [11.0, 12.0, 13.0],
            "Low": [9.0, 10.0, 11.0],
            "Close": [10.5, 11.555555, 12.5],
            "Volume": [100, 200, 300],
        },
        index=dates,
    )


@pytest.fixture
def temporary_web_folder(monkeypatch, tmp_path):
    """Send web/prices.json to a temporary folder."""
    monkeypatch.setattr(web_app, "WEB_DIR", tmp_path)
    monkeypatch.setattr(web_app, "PRICES_FILE", tmp_path / "prices.json")
    return tmp_path


def test_build_record_is_compact_and_complete():
    record = web_app.build_record("SPY", "S&P 500 fund", "Funds", make_prices(), date(2024, 1, 5))

    assert record == {
        "ticker": "SPY",
        "name": "S&P 500 fund",
        "group": "Funds",
        "downloaded": "2024-01-05",
        "dates": [19724, 19725, 19726],  # days since 1970-01-01
        "open": [10.1235, 11.0, 12.0],
        "close": [10.5, 11.5556, 12.5],
    }


def test_build_price_file_writes_one_stock_per_line(temporary_web_folder, monkeypatch):
    asked_for = []

    def fake_download(ticker, start_date, end_date):
        asked_for.append((ticker, (end_date - start_date).days))
        return make_prices()

    monkeypatch.setattr(web_app, "download_market_data", fake_download)

    path = web_app.build_price_file([("AAA", "First", "Group"), ("BBB", "Second", "Group")], years=2)

    assert asked_for == [("AAA", 730), ("BBB", 730)]
    lines = path.read_text().splitlines()
    assert lines[0] == "[" and lines[-1] == "]"
    assert len(lines) == 4
    records = json.loads(path.read_text())
    assert [record["ticker"] for record in records] == ["AAA", "BBB"]
    assert records[0]["close"] == [10.5, 11.5556, 12.5]


def test_a_stock_that_fails_is_left_out(temporary_web_folder, monkeypatch):
    def fake_download(ticker, start_date, end_date):
        if ticker == "BAD":
            raise ValueError("No data was downloaded for 'BAD'")
        return make_prices()

    monkeypatch.setattr(web_app, "download_market_data", fake_download)

    path = web_app.build_price_file([("BAD", "Broken", "Group"), ("GOOD", "Fine", "Group")])

    assert [record["ticker"] for record in json.loads(path.read_text())] == ["GOOD"]


def test_no_prices_at_all_is_an_error(temporary_web_folder, monkeypatch):
    def fake_download(ticker, start_date, end_date):
        raise RuntimeError("Could not download")

    monkeypatch.setattr(web_app, "download_market_data", fake_download)

    with pytest.raises(RuntimeError, match="No prices could be downloaded"):
        web_app.build_price_file([("AAA", "First", "Group")])
    assert not (temporary_web_folder / "prices.json").exists()


def test_main_reports_a_failed_download(temporary_web_folder, monkeypatch, capsys):
    def fake_download(ticker, start_date, end_date):
        raise RuntimeError("Could not download")

    monkeypatch.setattr(web_app, "download_market_data", fake_download)

    assert web_app.main(["--no-server"]) == 1
    assert "No prices could be downloaded" in capsys.readouterr().out


def test_main_skips_the_download_when_prices_exist(temporary_web_folder, monkeypatch):
    (temporary_web_folder / "prices.json").write_text("[]")

    def fail_if_called(*args):
        raise AssertionError("should not download when prices.json exists")

    monkeypatch.setattr(web_app, "download_market_data", fail_if_called)

    assert web_app.main(["--no-server"]) == 0


def test_render_page_wraps_the_content_into_a_full_page():
    page = web_app.render_page()

    assert page.startswith("<!doctype html>")
    assert "<title>Strategy Backtest Lab</title>" in page
    assert page.rstrip().endswith("</body></html>")
    assert "{content}" not in page


def test_the_page_says_it_is_a_simulation():
    page = web_app.render_page()

    assert "Not advice" in page
    assert "It cannot trade" in page


def test_the_server_serves_the_page_and_its_files():
    handler = partial(web_app.LabRequestHandler, directory=str(web_app.config.PROJECT_ROOT / "web"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)  # port 0 = any free port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    address = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urllib.request.urlopen(address + "/") as response:
            page = response.read().decode("utf-8")
            assert response.headers["Content-Type"] == "text/html; charset=utf-8"
        with urllib.request.urlopen(address + "/engine.js") as response:
            script = response.read().decode("utf-8")
    finally:
        server.shutdown()
        server.server_close()

    assert page.startswith("<!doctype html>")
    assert "Strategy Backtest Lab" in page
    assert "function runBacktest" in script
