# tradingbot

A beginner-friendly Python trading bot that tests a moving average crossover
strategy on historical stock data, and can later be connected to a paper
trading account.

> **Status: first version.** The app can download historical prices, label
> days BUY, SELL or HOLD with the moving average crossover strategy, and
> backtest those signals with simulated cash. A web page lets you try other
> strategies, stocks and trading rules. The Python risk rules and daily
> summary are placeholders that still need to be built.

> **Disclaimer:** this project is for education only. It is not financial
> advice. It does not trade real money, and it has no broker connection.

## What the bot will do

1. **Pull historical stock data** - download past prices for a few symbols.
2. **Run a moving average crossover strategy** - buy when a short-term average
   crosses above a long-term average, sell when it crosses below.
3. **Backtest the strategy** - replay the strategy on past data to see how it
   would have performed.
4. **Apply basic risk management** - limit position size, use stop-losses, and
   cap daily losses.
5. **Connect to paper trading (later)** - place simulated orders with a broker.
6. **Log trades** - record every decision and order.
7. **Generate daily summaries** - write a short report of each day's activity.

## How to run the project

You need Python 3.10 or newer. Run every command from the project root folder
(the folder that contains `src/`).

### 1. Set up (only needed once)

```bash
# Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install the packages
pip install -r requirements.txt

# Create your own settings file (optional for now)
cp .env.example .env
```

You do not need any API keys for this version.

### 2. Start the app

```bash
python -m src.main
```

Expected output:

```
Beginner trading bot project is ready.
```

### 3. Download some price data

```bash
python -m src.data_loader
```

This downloads the last year of daily prices for SPY, saves them to
`data/raw/SPY.csv`, and prints a preview of the data. Expected output (your
dates and prices will differ):

```
2026-11-30 08:26:58 INFO Saved 250 days of SPY prices to .../data/raw/SPY.csv

========== Market data preview ==========

1. First 5 rows (the oldest days):
                  Open        High         Low       Close    Volume
Date
2025-12-01  671.564717  675.700094  671.495457  673.009155  61201200
...

2. Last 5 rows (the newest days):
...

3. Column names:
   Open, High, Low, Close, Volume

4. Number of rows: 250
   Each row is one trading day. A full year has about 252 of them.

5. Missing values:
   None found. Every cell has a value.

6. Required columns:
   Open    found
   High    found
   Low     found
   Close   found
   Volume  found
   All 5 required columns are present.

========== End of preview ==========
```

### 4. See the strategy's signals

```bash
python -m src.test_strategy_output
```

This loads the SPY prices saved in step 3 (or downloads them if the file is
not there), runs the strategy, and prints its signals. Expected output (yours
will differ):

```
Loading SPY data from .../data/raw/SPY.csv
Using 250 days of prices, from 2025-12-01 to 2026-11-27.
Ran the strategy with a 20-day short average and a 50-day long average.

--- All BUY and SELL signals ---
             Close  short_ma  long_ma signal
Date
2026-03-02  681.06    682.07   682.52   SELL
2026-04-23  704.88    674.13   672.19    BUY
2026-11-05  733.00    765.53   765.83   SELL

--- Signal counts ---
Total BUY signals:  1
Total SELL signals: 2

--- Last 10 rows ---
             Close  short_ma  long_ma signal
Date
2026-11-13  754.37    759.02   764.09   HOLD
...
2026-11-27  728.32    738.28   757.20   HOLD

These are signals on past prices, for learning. They are not advice.
```

The script keeps using the saved `data/raw/SPY.csv`. To get newer prices, run
step 3 again first.

### 5. Backtest the strategy

```bash
python -m src.backtester
```

This replays the strategy's signals on the SPY prices with $10,000 of
simulated cash. Expected output (yours will differ):

```
========== Backtest summary ==========
Period tested:          2025-12-01 to 2026-11-27
Starting cash:          $10,000.00
Ending portfolio value: $10,393.69
Total return:           +3.94%
Number of trades:       2
BUY trades:             1
SELL trades:            1
Buy and hold return:    +7.74%

Report saved to:        .../reports/backtest_report.md
Trade history saved to: .../logs/backtest_trades.csv
```

It writes two files, replacing the ones from the previous run:

- `reports/backtest_report.md` - a report to read, with the summary, every
  trade, and the reasons real results would differ.
- `logs/backtest_trades.csv` - the trade history, one row per trade.

### 6. Open the Strategy Backtest Lab (web page)

```bash
python -m src.web_app
```

The first run downloads about 10 years of prices for 16 stocks and funds,
which takes about a minute. Then open the address it prints, usually
<http://localhost:8000>, in your browser. Press Ctrl+C in the terminal to stop.

On the page you can:

- choose the stock and the dates
- swap the strategy (six are included) and change its settings
- change the trading rules: starting cash, fees, slippage, trading at the next
  day's open, whole or part shares, a stop-loss and a trailing stop
- read the result: ending value, return against buy and hold, drawdown, win
  rate, charts with every buy and sell marked, the trade list, and a table
  comparing all six strategies

It opens on the bot's own settings (SPY, the last year, a 20/50 crossover,
$10,000), so its first numbers match step 5. To download newer prices, run
`python -m src.web_app --refresh`.

The page runs every simulation in your browser with pretend money. It never
places trades.

### 7. Run the tests

```bash
python -m pytest
```

The tests use made-up prices, so they work without an internet connection.
A few tests check that the web page's calculations match the Python bot. They
need Node.js and are skipped if it is not installed.

> **Why `python -m src.main` and not `python src/main.py`?** The files in
> `src/` import each other with lines like `from src import config`. That only
> works when Python is started from the project root with `-m`.

## Project structure

```
tradingbot/
├── src/
│   ├── main.py
│   ├── config.py
│   ├── data_loader.py
│   ├── strategy.py
│   ├── test_strategy_output.py
│   ├── web_app.py
│   ├── backtester.py
│   ├── risk_manager.py
│   ├── logger.py
│   └── daily_summary.py
├── data/
│   ├── raw/
│   └── processed/
├── logs/
├── reports/
├── web/
│   ├── index.html
│   ├── app.js
│   └── engine.js
├── tests/
│   ├── conftest.py
│   ├── test_app.py
│   ├── test_backtester.py
│   ├── test_data_loader.py
│   ├── test_strategy.py
│   ├── test_strategy_output_script.py
│   ├── test_web_app.py
│   └── test_web_engine.py
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

### Code files in `src/`

| File | What it does | Status |
| --- | --- | --- |
| `main.py` | The starting point. Later it will run all the steps in order. | Prints the ready message |
| `config.py` | All settings in one place, read from your `.env` file. Refuses any trading mode other than `paper`. | Built |
| `data_loader.py` | Downloads daily prices from Yahoo Finance, saves them as CSV files, and previews them. | Built |
| `strategy.py` | The moving average crossover: labels each day BUY, SELL or HOLD. | Built |
| `test_strategy_output.py` | A script you run to see the strategy's signals on SPY prices. | Built |
| `web_app.py` | Downloads prices for the web page and serves it on your computer. | Built |
| `backtester.py` | Replays the strategy on past prices with simulated cash, and writes a report and a trade history. | Built |
| `risk_manager.py` | Rules that limit losses: position size, stop-loss, daily loss limit. | Placeholder |
| `logger.py` | Writes messages to the screen and to `logs/trading_bot.log`. | Messages built, trade log is a placeholder |
| `daily_summary.py` | Writes a short report of each day's activity. | Placeholder |

Calling a placeholder function stops with a "has not been built yet" error, so
unfinished code can never be mistaken for a real result.

### Folders

| Folder | What it is for |
| --- | --- |
| `src/` | All of the bot's Python code. |
| `data/raw/` | Historical price data exactly as downloaded. Treat these files as read-only so you can always start over from the original data. |
| `data/processed/` | Cleaned data that is ready to use, such as prices with the moving averages and buy/sell signals added. Everything here can be rebuilt from `data/raw/`. |
| `logs/` | Log files written while the bot runs. This is the first place to look when something goes wrong. |
| `reports/` | Output meant for you to read: backtest results, charts, and daily summaries. |
| `web/` | The Strategy Backtest Lab page: `index.html` (layout), `app.js` (controls and charts) and `engine.js` (the calculations). Its price data, `prices.json`, is generated and ignored by git. |
| `tests/` | Automated tests that check the code in `src/` behaves correctly. |

The contents of `data/`, `logs/`, and `reports/` are generated by the bot, so
they are ignored by git. Each of those folders holds an empty `.gitkeep` file,
which only exists so git keeps the otherwise empty folder.

### Other files

| File | What it is for |
| --- | --- |
| `README.md` | This guide. |
| `requirements.txt` | The Python packages the project needs. |
| `.env.example` | A template listing the settings the bot expects. It contains placeholders only. |
| `.gitignore` | Tells git which files to leave out, such as your real `.env` file and generated data. |
| `pytest.ini` | Settings for the test runner, so tests can import the code in `src/`. |

## Downloading data in your own code

`data_loader.py` has two functions:

```python
from src.data_loader import download_market_data, preview_market_data

prices = download_market_data("AAPL", "2023-01-01", "2023-12-31")
preview_market_data(prices)
```

`preview_market_data` prints a quick health check: the first and last 5 rows,
the column names, the number of rows, any missing values, and whether the
`Open`, `High`, `Low`, `Close` and `Volume` columns are all there. It only
prints. It does not change the data.

`download_market_data` returns a pandas DataFrame with one row per trading day and the columns
`Open`, `High`, `Low`, `Close` and `Volume`. It also saves a copy to
`data/raw/AAPL.csv`:

```
Date,Open,High,Low,Close,Volume
2024-01-02,187.0,188.0,186.0,187.5,100
```

Good to know:

- Write dates as year-month-day, for example `2024-01-31`. Other styles such as
  `01/31/2024` are refused with a message, because they are easy to misread.
- Both the start date and the end date are included.
- Prices are adjusted for stock splits and dividends, so a split does not look
  like a sudden price crash. This means older prices will not match the prices
  that were quoted on the day.
- Downloading the same ticker again replaces its existing file.
- If no data comes back, you get a message listing what to check (the ticker
  spelling, the dates, your internet connection).
- Yahoo Finance is an unofficial, free data source. It is fine for learning,
  but it can have gaps or change without notice.

## The strategy in your own code

`strategy.py` has one function:

```python
from src.data_loader import download_market_data
from src.strategy import generate_signals

prices = download_market_data("AAPL", "2023-01-01", "2023-12-31")
result = generate_signals(prices, short_window=20, long_window=50)
print(result[result["signal"] != "HOLD"])
```

It returns a copy of the price table with three new columns:

| Column | What it holds |
| --- | --- |
| `short_ma` | The average `Close` of the last 20 days (the short window). |
| `long_ma` | The average `Close` of the last 50 days (the long window). |
| `signal` | `BUY` on the day `short_ma` crosses above `long_ma`, `SELL` on the day it crosses below, `HOLD` on every other day. |

Good to know:

- Only the day of a crossing gets a signal, so BUY and SELL always take turns.
  The days after a crossing are HOLD.
- The first rows of `short_ma` and `long_ma` are empty, because an average of
  50 days needs 50 days of prices first.
- The data must have more days than the long window. With the default
  windows, download at least a few months of prices.
- A signal uses that day's closing price, so it is only known after the
  market closes. The earliest it could be acted on is the next trading day.
- The bottom of `src/strategy.py` explains the strategy in plain English, with
  a small worked example.

## The backtester in your own code

`backtester.py` has one main function:

```python
from src.data_loader import download_market_data
from src.strategy import generate_signals
from src.backtester import run_backtest, print_backtest_summary

prices = download_market_data("AAPL", "2020-01-01", "2023-12-31")
results = run_backtest(generate_signals(prices), starting_cash=10000)
print_backtest_summary(results)
```

`run_backtest` returns a dictionary. The most useful entries:

| Entry | What it holds |
| --- | --- |
| `starting_cash` | The simulated cash the account started with. |
| `ending_value` | The cash plus the value of any shares on the last day. |
| `total_return_pct` | The gain or loss as a percentage of the starting cash. |
| `number_of_trades`, `buy_trades`, `sell_trades` | How many trades were made. |
| `buy_and_hold_return_pct` | The return from buying on the first day and never selling, for comparison. |
| `trades` | A table of every trade. |
| `portfolio` | The price table with `cash`, `shares` and `portfolio_value` added for every day. |

The rules of the simulation:

- It starts with simulated cash and zero shares.
- BUY spends the cash on as many whole shares as it can pay for. Leftover
  cash stays in the account.
- SELL sells every share.
- A signal that cannot be acted on is skipped: a SELL with no shares, or a BUY
  when shares are already held or one share costs more than the cash.
- Shares still held on the last day are valued at the last closing price.

It is deliberately simple, so treat the results as a learning exercise:

- Trades happen at the closing price of the signal day. In reality the signal
  is only known after the market closes, so the trade would happen the next
  day at a different price.
- There are no fees, taxes or price slippage.
- No risk rules such as a stop-loss are applied yet.

## How the web page relates to the Python bot

The page has its own copy of the calculations, written in JavaScript in
`web/engine.js`, so it can react instantly in the browser.

- The moving average crossover and the default trading rules follow
  `strategy.py` and `backtester.py`. `tests/test_web_engine.py` runs both on
  the same prices and checks that the signals, trades and daily portfolio
  values agree.
- The other five strategies, the fees, slippage, next-day timing, part shares
  and stops exist only on the page. They are not in the Python bot yet.
- To add a stock to the page, add a line to `STOCKS` in `src/web_app.py` and
  run `python -m src.web_app --refresh`.

## Keeping your keys safe

No keys are needed yet. When a paper trading account is added later:

- Real keys go in `.env` only. That file is ignored by git.
- Never put keys in `.env.example`, in the code, or in a commit.
- Use **paper trading** keys, not live trading keys.
- If a key is ever committed by accident, revoke it with your broker and create
  a new one.

## Planned build order

1. Download historical data into `data/raw/` - **done**
2. Add moving averages and buy/sell signals (`strategy.py`) - **done**
3. Build the backtester (`backtester.py`) - **done**
4. Add risk management rules (`risk_manager.py`)
5. Add trade logging (`logger.py`)
6. Generate daily summaries in `reports/` (`daily_summary.py`)
7. Connect everything in `main.py`
8. Connect to a paper trading account
