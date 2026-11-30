# tradingbot

A beginner-friendly Python trading bot for learning how trading rules are
built, tested and checked. It tests a moving average crossover strategy on
historical stock data, applies basic risk rules, and can send a tiny test
order to a paper trading account.

> **Disclaimer:** this project is for education only. It is not financial
> advice. It works with past prices and with paper trading (simulated money)
> only. It cannot trade real money.

## What it can do

| Step | File | Status |
| --- | --- | --- |
| Download historical prices | `data_loader.py` | Built |
| Label days BUY, SELL or HOLD | `strategy.py` | Built |
| Check every trade against risk rules | `risk_manager.py` | Built |
| Backtest the strategy with simulated cash | `backtester.py` | Built |
| Connect to an Alpaca paper account | `broker.py` | Built |
| Log signals, trades, blocked trades and errors | `logger.py` | Built |
| Summarize a day's logged activity | `daily_summary.py` | Built |
| Watch for BUY signals automatically | `monitor.py` | Built |
| Hold trade proposals for your approval | `pending_trade.py`, `pending/` | Built |
| Send a paper order only when you type APPROVE | `approve_trade.py` | Built |
| Try strategies in a web page | `web_app.py`, `web/` | Built |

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

# Create your own settings file
cp .env.example .env
```

Steps 2 to 6 need no API keys. Only paper trading (steps 7 and 8) does.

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
`data/raw/SPY.csv`, and prints a preview: the first and last rows, the column
names, the number of rows, and a check for missing values and columns.

### 4. See the strategy's signals

```bash
python -m src.test_strategy_output
```

This loads the SPY prices from step 3 (or downloads them if the file is not
there), runs the strategy, and prints every BUY and SELL signal, the signal
counts, and the last 10 rows.

### 5. Backtest the strategy

```bash
python -m src.backtester
```

This replays the strategy's signals on the SPY prices with $10,000 of
simulated cash. Every simulated trade is sent to the risk manager first.
Expected output (yours will differ):

```
========== Backtest summary ==========
Stock:                  SPY
Period tested:          2025-12-01 to 2026-11-27
Starting cash:          $10,000.00
Ending portfolio value: $10,028.12
Total return:           +0.28%
Number of trades:       2
BUY trades:             1
SELL trades:            1
Blocked by risk rules:  0
Buy and hold return:    +7.74%
```

It writes three files, replacing the ones from the previous run:

- `reports/backtest_report.md` - a report to read, with the summary, every
  trade, every blocked trade and its reason, and why real results would differ.
- `logs/backtest_trades.csv` - the trade history, one row per trade.
- `logs/backtest_blocked_trades.csv` - the trades the risk manager stopped.

The return is small because the risk manager lets the strategy put at most 10%
of the account into the stock. The buy and hold figure uses all the cash, so
the two are not like for like. The report explains this.

### 6. Open the Strategy Backtest Lab (web page)

```bash
python -m src.web_app
```

The first run downloads about 10 years of prices for 16 stocks and funds,
which takes about a minute. Then open the address it prints, usually
<http://localhost:8000>, in your browser. Press Ctrl+C in the terminal to stop.

On the page you can choose the stock and dates, swap between six strategies,
change the trading rules (position size, fees, slippage, next-day open, part
shares, stop-loss, trailing stop), and read the results: charts with every
trade marked, the trade list, and a table comparing all six strategies.

It opens on the bot's own settings, so its first numbers match step 5. To
download newer prices, run `python -m src.web_app --refresh`.

### 7. Paper trading (optional, needs free Alpaca paper keys)

Paper trading means the broker pretends: prices are real, money is simulated.

1. Create a free account at Alpaca and open the **paper** trading dashboard.
2. Create paper API keys there.
3. Put them in your `.env` file:

   ```
   ALPACA_API_KEY=...your paper key...
   ALPACA_SECRET_KEY=...your paper secret...
   ALPACA_BASE_URL=https://paper-api.alpaca.markets
   ```

Test the connection. This does not place an order:

```bash
python -m src.broker
```

Send one tiny test order, a BUY of 1 share of SPY:

```bash
python -m src.test_paper_order
```

That script runs once and stops. It reads the shares the paper account already
holds, asks the risk manager, submits the paper order only if it is allowed,
and logs the result. If the market is closed, the order waits until it opens.
You can cancel it in the Alpaca paper dashboard.

### 8. Let the monitor watch, and approve its proposals yourself

Set your watchlist in `.env`. It is your own list to choose:

```
SYMBOLS=SPY
```

Start the monitor:

```bash
python -m src.monitor            # keeps watching, checks every hour
python -m src.monitor --once     # checks one time and stops
```

On every check, for each stock, it downloads the prices, runs the strategy and
logs the latest finished day's signal. On a BUY signal it works out a small
quantity, asks the risk manager, and writes a **proposal** into the `pending/`
folder. It never places an order. Press Ctrl+C to stop it.

To decide on the proposals, run this yourself:

```bash
python -m src.approve_trade
```

For each proposal it shows what is proposed, asks the risk manager again with
the account and price as they are now, and then waits for you:

```
  Trade:           BUY 10 share(s) of SPY
  Estimated price: $728.32 a share (about $7,283.20 in total)
  ...
The risk manager allows it. The latest closing price is $728.32.

Type APPROVE to send this PAPER order (simulated money).
Type REJECT to discard the proposal.
Press Enter to leave it waiting and decide later.
Your decision:
```

A paper order is sent only if you type `APPROVE` in capital letters. `yes`,
`approve`, Enter, or anything else sends nothing. There is no option that
approves for you and no "approve all". A proposal that the risk manager blocks,
or that is more than 24 hours old, cannot be approved at all.

### 9. Write the daily summary

```bash
python -m src.daily_summary
```

This counts what was logged today (signals, paper trades, blocked trades and
errors) and saves `reports/daily_summary.md`.

### 10. Run the tests

```bash
python -m pytest
```

The tests use made-up prices and a fake broker, so they need no internet and
no keys. A few tests check that the web page's calculations match the Python
bot. They need Node.js and are skipped if it is not installed.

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
│   ├── risk_manager.py
│   ├── backtester.py
│   ├── broker.py
│   ├── logger.py
│   ├── daily_summary.py
│   ├── monitor.py
│   ├── pending_trade.py
│   ├── approve_trade.py
│   ├── web_app.py
│   ├── test_strategy_output.py
│   └── test_paper_order.py
├── data/
│   ├── raw/
│   └── processed/
├── logs/
├── reports/
├── pending/
├── web/
│   ├── index.html
│   ├── app.js
│   └── engine.js
├── tests/
├── .env.example
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

### Code files in `src/`

| File | What it does |
| --- | --- |
| `main.py` | The starting point. For now it only prints the ready message. |
| `config.py` | All settings in one place, read from your `.env` file. Refuses any trading mode other than `paper`. |
| `data_loader.py` | Downloads daily prices from Yahoo Finance, saves them as CSV files, and previews them. |
| `strategy.py` | The moving average crossover: labels each day BUY, SELL or HOLD. |
| `risk_manager.py` | Works out a position size and decides whether a trade is allowed. |
| `backtester.py` | Replays the strategy on past prices with simulated cash, asking the risk manager before every trade. |
| `broker.py` | Connects to an Alpaca paper account, reads the account, and can send a tiny paper order. |
| `logger.py` | Writes the logs: signals, paper trades, blocked trades and errors. |
| `daily_summary.py` | Counts one day's logged activity and writes a report. |
| `monitor.py` | Watches the watchlist on a timer, logs signals, and writes a proposal on a BUY signal. Cannot place orders. |
| `pending_trade.py` | Saves, reads and updates the proposal files in `pending/`. |
| `approve_trade.py` | Shows each proposal, re-checks it, and sends the paper order only if you type APPROVE. |
| `web_app.py` | Downloads prices for the web page and serves it on your computer. |
| `test_strategy_output.py` | A script you run to see the strategy's signals on SPY. |
| `test_paper_order.py` | A script you run to send one tiny paper order. |

The two `test_...` files in `src/` are scripts you run and read. The automated
tests, which check the code by themselves, are in the `tests/` folder.

### Folders

| Folder | What it is for |
| --- | --- |
| `src/` | All of the bot's Python code. |
| `data/raw/` | Historical price data exactly as downloaded. |
| `data/processed/` | For cleaned data. Not used yet. |
| `logs/` | Log files written while the bot runs. The first place to look when something goes wrong. |
| `reports/` | Output meant for you to read: the backtest report and the daily summary. |
| `pending/` | Trade proposals waiting for your decision, one small readable file each, plus the monitor's notes. |
| `web/` | The Strategy Backtest Lab page. Its price data, `prices.json`, is generated. |
| `tests/` | Automated tests that check the code in `src/` behaves correctly. |

The contents of `data/`, `logs/`, `reports/` and `pending/`, and
`web/prices.json`, are generated by the bot, so they are ignored by git.

## The risk manager

`risk_manager.py` has two functions:

```python
from src.risk_manager import calculate_position_size, is_trade_allowed

quantity = calculate_position_size(account_value=10000, price=50)   # 20 shares
check = is_trade_allowed(
    {"symbol": "SPY", "side": "BUY", "price": 50, "quantity": quantity},
    account_value=10000,
)
print(check["allowed"], check["reason"])
```

`calculate_position_size` returns the whole number of shares that fit inside
10% of the account (or another percentage you give it). It returns 0 if the
price or the account value cannot be used.

`is_trade_allowed` blocks a trade, with a plain reason, when:

- the symbol is missing
- the side is not BUY or SELL
- the price or the quantity is missing or not above 0
- the account value is missing or not above 0
- the day's trades have reached the limit (3 by default)
- a BUY would make the position larger than 10% of the account, counting
  shares already held
- a SELL is for more shares than are held. Selling shares you do not have is
  called short selling, and this bot never does it
- one of the limits is itself not a usable number, for example a position
  limit written as `10` instead of `0.10`. A broken safety rule blocks the
  trade instead of letting it through

A SELL is not held to the position limit, because selling makes a position
smaller. Run `python -m src.risk_manager` to see examples.

The limits are set in your `.env` file: `MAX_POSITION_PCT` and
`MAX_DAILY_TRADES`. These rules stop obvious mistakes. They do not make
trading safe.

## The backtester in your own code

```python
from src.data_loader import download_market_data
from src.strategy import generate_signals
from src.backtester import run_backtest, print_backtest_summary

prices = download_market_data("AAPL", "2020-01-01", "2023-12-31")
results = run_backtest(generate_signals(prices), starting_cash=10000, symbol="AAPL")
print_backtest_summary(results)
```

The rules of the simulation:

- It starts with simulated cash and zero shares.
- On a BUY signal it plans to buy as many whole shares as fit inside the
  position limit (10% of the account by default), and never more than the cash
  can pay for.
- On a SELL signal it plans to sell every share.
- Every planned trade is sent to `is_trade_allowed` first. A blocked trade is
  skipped, written to the log, and listed in the report.
- A signal with nothing to act on is skipped: a SELL with no shares, or a BUY
  while shares are already held.
- Shares still held on the last day are valued at the last closing price.

Pass `max_position_percent=1.0` to let it put the whole account in, as earlier
versions did.

It is deliberately simple, so treat the results as a learning exercise:

- Trades happen at the closing price of the signal day. In reality the signal
  is only known after the market closes, so the trade would happen the next
  day at a different price.
- There are no fees, taxes or price slippage.
- There is no stop-loss.

## The logs

`logger.py` writes four files into `logs/`:

| File | What goes in it | Written by |
| --- | --- | --- |
| `signals.csv` | Strategy signals | `log_signal(symbol, signal, price, notes="")` |
| `trades.csv` | Paper trades that passed the risk checks | `log_trade(symbol, side, quantity, price, status, notes="")` |
| `blocked_trades.csv` | Trades the risk manager stopped, with the reason | `log_blocked_trade(symbol, side, quantity, price, reason)` |
| `errors.log` | Anything that went wrong | `log_error(error_message, location="")` |

Every row starts with the date and time. Run `python -m src.logger` to see
example rows. They go into `logs/examples/`, so they do not mix with your real
logs.

These four logs are for paper trading activity. Backtests replay the past, so
they keep their own files: `logs/backtest_trades.csv` and
`logs/backtest_blocked_trades.csv`.

The monitor writes `signals.csv` (once per stock per trading day) and, when
the risk manager stops a proposal, `blocked_trades.csv`. The approval script
and the paper order test write `trades.csv`.

## How a paper order can and cannot happen

There are exactly two ways a paper order is sent, and both need you:

1. `python -m src.approve_trade`, after you type `APPROVE` for that one
   proposal.
2. `python -m src.test_paper_order`, the one-share test you start by hand.

Both ask `risk_manager.is_trade_allowed` first and send nothing if it says no.
The monitor, the backtester, the daily summary and the web page have no way to
send an order.

A proposal moves through these statuses, which you can see in its file:
`pending`, then `submitted`, `failed`, `rejected`, `blocked` or `expired`.

## How the web page relates to the Python bot

The page has its own copy of the calculations, written in JavaScript in
`web/engine.js`, so it can react instantly in the browser.

- The moving average crossover, the 10% position limit and the default trading
  rules follow `strategy.py`, `risk_manager.py` and `backtester.py`.
  `tests/test_web_engine.py` runs both on the same prices and checks that the
  signals, trades and daily portfolio values agree.
- The other five strategies, the fees, slippage, next-day timing, part shares
  and stops exist only on the page.
- To add a stock to the page, add a line to `STOCKS` in `src/web_app.py` and
  run `python -m src.web_app --refresh`.

## Keeping your keys safe

- Real keys go in `.env` only. That file is ignored by git.
- Never put keys in `.env.example`, in the code, in a chat, or in a commit.
- Use **paper trading** keys only. `broker.py` refuses to connect unless
  `ALPACA_BASE_URL` is Alpaca's paper trading address.
- The logs, the error messages on screen and the daily summary replace any key
  from your `.env` file with `[hidden]`, as a safety net.
- If a key is ever shared or committed by accident, revoke it in the Alpaca
  dashboard and create a new one.

## What is not built yet

- Proposals to sell. The monitor logs SELL signals but only proposes BUYs, so
  nothing in the bot closes a paper position. You would do that yourself in
  the Alpaca paper dashboard.
- Catching a signal the monitor was not running for. A BUY signal belongs to
  one trading day. If the monitor is not run before the next day finishes, that
  signal is not proposed.
- `main.py` still only prints the ready message. The monitor is the part that
  runs day by day.
- A stop-loss and a daily loss limit in the Python bot. `STOP_LOSS_PCT` and
  `MAX_DAILY_LOSS_PCT` are in `.env.example` but nothing uses them yet.
- Counting orders that are still waiting to be filled. The paper order test
  counts the shares already held, but not an order sent earlier that has not
  filled yet (for example one sent while the market was closed).
- Counting the day's trades from the broker. The daily trade limit counts rows
  in `logs/trades.csv`, so deleting that file resets it.
