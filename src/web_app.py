"""The Strategy Backtest Lab: a web page for trying strategies on past prices.

Run it from the project root folder:

    python -m src.web_app

The first run downloads about 10 years of daily prices for a list of stocks
(using data_loader.py) and saves them to web/prices.json. It then starts a
small web server on your own computer. Open the address it prints, usually
http://localhost:8000, in your browser. Press Ctrl+C to stop it.

    python -m src.web_app --refresh     download fresh prices first
    python -m src.web_app --no-server   only build web/prices.json

The page runs every simulation inside your browser. It uses simulated money
and past prices only. It never places trades.
"""

import argparse
import json
from datetime import date, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from src import config
from src.data_loader import download_market_data
from src.logger import get_logger

log = get_logger()

WEB_DIR = config.PROJECT_ROOT / "web"
PRICES_FILE = WEB_DIR / "prices.json"
PAGE_FILE = WEB_DIR / "index.html"

# How many years of history to download for each stock.
YEARS_OF_HISTORY = 10

# The stocks offered in the page's "Stock" list. To add one, add a line here
# and run:  python -m src.web_app --refresh
STOCKS = [
    # (ticker, name, group shown in the list)
    ("SPY", "S&P 500 fund", "Whole-market funds"),
    ("QQQ", "Nasdaq 100 fund", "Whole-market funds"),
    ("DIA", "Dow Jones fund", "Whole-market funds"),
    ("IWM", "Small companies fund", "Whole-market funds"),
    ("AAPL", "Apple", "Technology"),
    ("MSFT", "Microsoft", "Technology"),
    ("NVDA", "Nvidia", "Technology"),
    ("AMZN", "Amazon", "Technology"),
    ("GOOGL", "Alphabet (Google)", "Technology"),
    ("META", "Meta (Facebook)", "Technology"),
    ("TSLA", "Tesla", "Technology"),
    ("JPM", "JPMorgan Chase", "Other companies"),
    ("KO", "Coca-Cola", "Other companies"),
    ("XOM", "Exxon Mobil", "Other companies"),
    ("GLD", "Gold fund", "Other assets"),
    ("TLT", "Long-term US bonds fund", "Other assets"),
]

# index.html holds only the page content, which is the form the page is
# published in. This wraps it into a complete web page for your browser.
PAGE_SHELL = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
    "<style>:root{color-scheme:light}body{margin:0;font:14px system-ui,sans-serif}"
    "img{max-width:100%}[hidden]{display:none!important}</style></head>"
    "<body>{content}</body></html>"
)


def build_record(ticker, name, group, prices, downloaded_on):
    """Turn one stock's price table into the compact form the page reads."""
    return {
        "ticker": ticker,
        "name": name,
        "group": group,
        "downloaded": downloaded_on.isoformat(),
        # Dates as whole days since 1970-01-01, which is much shorter than text.
        "dates": [(day.date() - date(1970, 1, 1)).days for day in prices.index],
        # 4 decimal places is plenty for prices and keeps the file small.
        "open": [round(float(value), 4) for value in prices["Open"]],
        "close": [round(float(value), 4) for value in prices["Close"]],
    }


def build_price_file(stocks=STOCKS, years=YEARS_OF_HISTORY):
    """Download every stock and save web/prices.json. Returns the file's path.

    A stock that fails to download is left out with a warning, so one bad
    ticker does not stop the others.
    """
    today = date.today()
    start = today - timedelta(days=365 * years)

    records = []
    for ticker, name, group in stocks:
        try:
            prices = download_market_data(ticker, start, today)
        except (ValueError, RuntimeError) as error:
            log.warning("Leaving out %s: %s", ticker, str(error).splitlines()[0])
            continue
        records.append(build_record(ticker, name, group, prices, today))

    if not records:
        raise RuntimeError("No prices could be downloaded. Check your internet connection.")

    # One stock per line keeps the file readable and easy to compare.
    lines = [json.dumps(record, separators=(",", ":")) for record in records]
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    PRICES_FILE.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")
    log.info("Saved prices for %d stocks to %s", len(records), PRICES_FILE)
    return PRICES_FILE


def render_page():
    """Return the complete web page as text."""
    return PAGE_SHELL.replace("{content}", PAGE_FILE.read_text(encoding="utf-8"))


class LabRequestHandler(SimpleHTTPRequestHandler):
    """Serves the files in web/, and the wrapped page at the main address."""

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            body = render_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def log_message(self, format, *args):
        """Keep the terminal quiet instead of printing every request."""


def serve(port=8000):
    """Start the web server and keep it running until Ctrl+C."""
    handler = partial(LabRequestHandler, directory=str(WEB_DIR))
    # "127.0.0.1" means only this computer can reach the page.
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    print(f"\nStrategy Backtest Lab is running at http://localhost:{port}")
    print("Open that address in your browser. Press Ctrl+C here to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the Strategy Backtest Lab web page.")
    parser.add_argument("--refresh", action="store_true", help="download fresh prices first")
    parser.add_argument("--no-server", action="store_true", help="only build web/prices.json")
    parser.add_argument("--port", type=int, default=8000, help="port for the web server")
    args = parser.parse_args(argv)

    if args.refresh or not PRICES_FILE.exists():
        print("Downloading prices. This takes about a minute...")
        try:
            build_price_file()
        except RuntimeError as error:
            print(f"\nSomething went wrong:\n{error}")
            return 1
    if not args.no_server:
        serve(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
