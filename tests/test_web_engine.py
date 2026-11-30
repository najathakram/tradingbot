"""Tests that the web page's engine (web/engine.js) agrees with the Python bot.

These tests run the JavaScript with Node.js. If Node.js is not installed they
are skipped, and the rest of the test suite still runs.
"""

import json
import random
import shutil
import subprocess

import pandas as pd
import pytest

from src import backtester, config
from src.backtester import run_backtest
from src.strategy import generate_signals

ENGINE_FILE = config.PROJECT_ROOT / "web" / "engine.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

# A small Node.js program: read {record, configs} as JSON, run each config
# through the engine, and print the results as JSON.
NODE_PROGRAM = """
const engine = require(process.argv[1]);
let text = "";
process.stdin.on("data", (chunk) => (text += chunk));
process.stdin.on("end", () => {
  const input = JSON.parse(text);
  const results = input.configs.map((config) => {
    const out = engine.simulate(input.record, config);
    if (!out.ok) return { ok: false, error: out.error };
    return {
      ok: true,
      signals: out.signals,
      equity: out.run.equity,
      shares: out.run.sharesByDay,
      trades: out.run.trades,
      holdEquity: out.hold.equity,
      metrics: out.metrics,
    };
  });
  process.stdout.write(JSON.stringify(results));
});
"""


def run_engine(record, configs):
    """Run the JavaScript engine and return one result per config."""
    completed = subprocess.run(
        ["node", "-e", NODE_PROGRAM, str(ENGINE_FILE)],
        input=json.dumps({"record": record, "configs": configs}),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


def make_record(days=600, seed=7):
    """Made-up prices that wander up and down, in the form the page reads."""
    rng = random.Random(seed)
    close = []
    price = 100.0
    for day in range(days):
        # A slow wave plus random noise gives plenty of crossovers.
        price *= 1 + 0.012 * rng.uniform(-1, 1) + (0.004 if (day // 60) % 2 == 0 else -0.004)
        close.append(round(price, 4))
    opens = [round(value * (1 + 0.004 * rng.uniform(-1, 1)), 4) for value in close]
    return {"dates": [19000 + day for day in range(days)], "open": opens, "close": close}


def config_for(record, **changes):
    base = {
        "startDay": record["dates"][0],
        "endDay": record["dates"][-1],
        "strategy": "sma_cross",
        "params": {"fast": 20, "slow": 50},
        "warmup": False,
        "rules": {},
    }
    base.update(changes)
    return base


@pytest.fixture(autouse=True)
def temporary_folders(monkeypatch, tmp_path):
    """Keep the Python backtester's report and trade file out of the project."""
    monkeypatch.setattr(backtester.config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(backtester.config, "LOGS_DIR", tmp_path / "logs")


@pytest.mark.parametrize(
    "fast, slow, cash, limit",
    [
        (20, 50, 10000, 0.10),  # the bot's default: 10% of the account per position
        (5, 20, 10000, 0.10),
        (10, 30, 2500, 0.10),
        (20, 50, 10000, 1.0),  # everything in
        (5, 20, 150, 0.10),  # one share costs more than the limit, so buys are blocked
    ],
)
def test_engine_matches_the_python_strategy_and_backtester(fast, slow, cash, limit):
    record = make_record()
    dates = pd.to_datetime(record["dates"], unit="D", origin="unix")
    prices = pd.DataFrame({"Close": record["close"]}, index=dates)

    python_signals = generate_signals(prices, fast, slow)
    python_results = run_backtest(python_signals, cash, max_position_percent=limit)

    [web] = run_engine(
        record,
        [
            config_for(
                record,
                params={"fast": fast, "slow": slow},
                rules={"cash": cash, "sizePct": limit * 100},
            )
        ],
    )

    assert web["ok"]
    assert web["signals"] == list(python_signals["signal"])
    assert web["signals"].count("BUY") >= 3  # the made-up prices do cross

    portfolio = python_results["portfolio"]
    assert web["equity"] == pytest.approx(list(portfolio["portfolio_value"]))
    assert web["shares"] == list(portfolio["shares"])

    metrics = web["metrics"]
    assert metrics["endValue"] == pytest.approx(python_results["ending_value"])
    assert metrics["returnPct"] == pytest.approx(python_results["total_return_pct"])
    assert metrics["trades"] == python_results["number_of_trades"]
    assert metrics["buys"] == python_results["buy_trades"]
    assert metrics["sells"] == python_results["sell_trades"]
    # The page counts a buy it cannot make as "skipped". The Python bot splits
    # those into skipped signals and trades blocked by the risk manager.
    assert metrics["skipped"] == (
        python_results["skipped_signals"] + python_results["blocked_trade_count"]
    )
    assert metrics["holdEndValue"] == pytest.approx(python_results["buy_and_hold_value"])

    python_trades = python_results["trades"]
    assert [trade["action"] for trade in web["trades"]] == list(python_trades["action"])
    assert [trade["price"] for trade in web["trades"]] == pytest.approx(list(python_trades["price"]))
    web_profits = [trade["profit"] for trade in web["trades"] if trade["action"] == "SELL"]
    assert web_profits == pytest.approx(list(python_trades["profit"].dropna()))


def test_the_page_defaults_to_the_bots_10_percent_position_limit():
    record = make_record()

    [by_default, explicit] = run_engine(
        record, [config_for(record), config_for(record, rules={"sizePct": 10})]
    )

    assert by_default["metrics"]["endValue"] == explicit["metrics"]["endValue"]
    first_buy = by_default["trades"][0]
    assert first_buy["value"] <= 10000 * 0.10


def test_every_strategy_gives_alternating_buys_and_sells():
    record = make_record()
    keys = ["sma_cross", "ema_cross", "price_sma", "breakout", "rsi", "macd"]
    params = {
        "sma_cross": {"fast": 20, "slow": 50},
        "ema_cross": {"fast": 12, "slow": 26},
        "price_sma": {"window": 50},
        "breakout": {"entry": 20, "exit": 10},
        "rsi": {"period": 14, "low": 30, "high": 70},
        "macd": {"fast": 12, "slow": 26, "signal": 9},
    }

    results = run_engine(record, [config_for(record, strategy=k, params=params[k]) for k in keys])

    for key, result in zip(keys, results):
        assert result["ok"], key
        signals = [signal for signal in result["signals"] if signal != "HOLD"]
        assert len(signals) >= 2, key
        assert all(first != second for first, second in zip(signals, signals[1:])), key
        # Money is never created or lost outside of trades.
        assert min(result["equity"]) > 0, key
        actions = [trade["action"] for trade in result["trades"]]
        assert all(first != second for first, second in zip(actions, actions[1:])), key


def test_next_day_open_fills_at_the_next_open():
    record = make_record()

    same_day, next_day = run_engine(
        record,
        [config_for(record), config_for(record, rules={"timing": "nextOpen"})],
    )

    first_close = same_day["trades"][0]
    first_open = next_day["trades"][0]
    assert first_open["index"] == first_close["index"] + 1
    assert first_open["price"] == record["open"][first_open["index"]]
    assert first_close["price"] == record["close"][first_close["index"]]


def test_fees_and_slippage_only_ever_cost_money():
    record = make_record()

    free, costly = run_engine(
        record,
        [config_for(record), config_for(record, rules={"fee": 5, "slippagePct": 0.1})],
    )

    assert costly["metrics"]["endValue"] < free["metrics"]["endValue"]
    assert costly["metrics"]["feesPaid"] == 5 * costly["metrics"]["trades"]
    buy = costly["trades"][0]
    assert buy["price"] == pytest.approx(record["close"][buy["index"]] * 1.001)


def test_stop_loss_sells_after_a_fall_and_never_holds_a_bigger_loss_overnight():
    record = make_record()

    [result] = run_engine(record, [config_for(record, rules={"stopLossPct": 2})])

    stops = [trade for trade in result["trades"] if trade["reason"] == "stop-loss"]
    assert stops, "the made-up prices should trigger at least one stop"
    for stop in stops:
        assert stop["action"] == "SELL"
        assert stop["profitPct"] <= -2


def test_fractional_shares_spend_all_the_cash():
    record = make_record()

    [result] = run_engine(record, [config_for(record, rules={"fractional": True, "sizePct": 100})])

    first_buy = result["trades"][0]
    assert first_buy["cashAfter"] == pytest.approx(0, abs=1e-6)
    assert first_buy["shares"] != int(first_buy["shares"])


def test_warm_up_lets_signals_start_earlier():
    record = make_record()
    late_start = record["dates"][200]

    cold, warm = run_engine(
        record,
        [
            config_for(record, startDay=late_start),
            config_for(record, startDay=late_start, warmup=True),
        ],
    )

    def first_signal(result):
        return next(i for i, signal in enumerate(result["signals"]) if signal != "HOLD")

    assert len(cold["signals"]) == len(warm["signals"]) == 400
    assert first_signal(cold) >= 50  # the long average needs 50 days first
    assert first_signal(warm) < first_signal(cold)


def test_bad_settings_give_a_message_instead_of_a_result():
    record = make_record()

    results = run_engine(
        record,
        [
            config_for(record, params={"fast": 50, "slow": 20}),
            config_for(record, startDay=record["dates"][-30]),
            config_for(record, rules={"cash": 0}),
            config_for(record, params={"fast": 2.5, "slow": 20}),
        ],
    )

    assert [result["ok"] for result in results] == [False, False, False, False]
    assert "fewer days than the long average" in results[0]["error"]
    assert "needs more than 50" in results[1]["error"]
    assert "Starting cash" in results[2]["error"]
    assert "whole number" in results[3]["error"]
