/*
 * Backtest engine for the Strategy Backtest Lab web page.
 *
 * Pure calculations only: no page elements and no network. The moving average
 * crossover and the backtest rules mirror src/strategy.py and
 * src/backtester.py, so with the default settings the page gives the same
 * numbers as "python -m src.backtester". tests/test_web_engine.py checks that.
 *
 * Everything here is a simulation on past prices. Nothing places real trades.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api; // used by the tests (Node)
  } else {
    root.BotEngine = api; // used by the page
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ---------------------------------------------------------------- dates --

  // Dates are stored as whole days since 1970-01-01 to keep the data small.
  function dayToISO(day) {
    return new Date(day * 86400000).toISOString().slice(0, 10);
  }

  function isoToDay(iso) {
    return Math.round(Date.parse(iso + "T00:00:00Z") / 86400000);
  }

  // ----------------------------------------------------------- indicators --

  // Simple moving average: the mean of the last n values. Empty (null) until
  // there are n values to average.
  function sma(values, n) {
    var out = new Array(values.length).fill(null);
    for (var i = n - 1; i < values.length; i++) {
      var sum = 0;
      for (var j = i - n + 1; j <= i; j++) sum += values[j];
      out[i] = sum / n;
    }
    return out;
  }

  // Exponential moving average: like an average, but recent days count more.
  // It starts from the simple average of the first n values.
  function ema(values, n) {
    var out = new Array(values.length).fill(null);
    if (values.length < n) return out;
    var k = 2 / (n + 1);
    var seed = 0;
    for (var i = 0; i < n; i++) seed += values[i];
    var prev = seed / n;
    out[n - 1] = prev;
    for (var j = n; j < values.length; j++) {
      prev = prev + k * (values[j] - prev);
      out[j] = prev;
    }
    return out;
  }

  // Relative Strength Index (Wilder's method), from 0 to 100. Low values
  // mean the price has been falling a lot lately, high values rising a lot.
  function rsi(values, n) {
    var out = new Array(values.length).fill(null);
    if (values.length <= n) return out;
    var gain = 0;
    var loss = 0;
    for (var i = 1; i <= n; i++) {
      var change = values[i] - values[i - 1];
      if (change > 0) gain += change;
      else loss -= change;
    }
    gain /= n;
    loss /= n;
    out[n] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    for (var j = n + 1; j < values.length; j++) {
      var c = values[j] - values[j - 1];
      gain = (gain * (n - 1) + (c > 0 ? c : 0)) / n;
      loss = (loss * (n - 1) + (c < 0 ? -c : 0)) / n;
      out[j] = loss === 0 ? 100 : 100 - 100 / (1 + gain / loss);
    }
    return out;
  }

  // The highest (or lowest) value of the n days BEFORE each day.
  function priorExtreme(values, n, pickMax) {
    var out = new Array(values.length).fill(null);
    for (var i = n; i < values.length; i++) {
      var best = values[i - n];
      for (var j = i - n + 1; j < i; j++) {
        if (pickMax ? values[j] > best : values[j] < best) best = values[j];
      }
      out[i] = best;
    }
    return out;
  }

  // -------------------------------------------------------------- signals --

  // BUY on the day line a crosses above line b, SELL on the day it crosses
  // below, HOLD otherwise. Same rules as generate_signals() in strategy.py:
  // a tie keeps the previous trend, and the first day with a trend is never
  // a signal because there is nothing earlier to compare it with.
  function crossSignals(a, b) {
    var out = new Array(a.length);
    var trend = null;
    for (var i = 0; i < a.length; i++) {
      var today = trend;
      if (a[i] !== null && b[i] !== null) {
        if (a[i] > b[i]) today = "up";
        else if (a[i] < b[i]) today = "down";
      }
      out[i] = "HOLD";
      if (trend !== null && today !== trend) out[i] = today === "up" ? "BUY" : "SELL";
      trend = today;
    }
    return out;
  }

  // BUY when shouldBuy(i) is true while "out", SELL when shouldSell(i) is true
  // while "in". Remembering in/out stops the same signal repeating every day.
  function stateSignals(n, shouldBuy, shouldSell) {
    var out = new Array(n);
    var holding = false;
    for (var i = 0; i < n; i++) {
      out[i] = "HOLD";
      if (!holding && shouldBuy(i)) {
        out[i] = "BUY";
        holding = true;
      } else if (holding && shouldSell(i)) {
        out[i] = "SELL";
        holding = false;
      }
    }
    return out;
  }

  // ----------------------------------------------------------- strategies --

  // Each strategy lists its settings (params) and a run() function that turns
  // closing prices into signals plus the lines to draw.
  //   overlays: lines on the price chart (same scale as the price)
  //   panel:    lines on their own small chart (a different scale)
  //   minRows:  the data must have MORE rows than this for a signal to exist
  var STRATEGIES = [
    {
      key: "sma_cross",
      name: "Moving average crossover",
      short: "SMA crossover",
      blurb:
        "Buy when the short average of closing prices crosses above the long average. Sell when it crosses below. This is the strategy in the bot's strategy.py.",
      params: [
        { key: "fast", label: "Short average", unit: "days", min: 2, max: 250, def: 20 },
        { key: "slow", label: "Long average", unit: "days", min: 3, max: 400, def: 50 },
      ],
      check: function (p) {
        return p.fast >= p.slow ? "The short average must use fewer days than the long average." : null;
      },
      label: function (p) {
        return "SMA " + p.fast + "/" + p.slow;
      },
      run: function (close, p) {
        var fast = sma(close, p.fast);
        var slow = sma(close, p.slow);
        return {
          signals: crossSignals(fast, slow),
          overlays: [
            { slot: "fast", name: "SMA " + p.fast, values: fast },
            { slot: "slow", name: "SMA " + p.slow, values: slow },
          ],
          panel: null,
          minRows: p.slow,
        };
      },
    },
    {
      key: "ema_cross",
      name: "Exponential average crossover",
      short: "EMA crossover",
      blurb:
        "The same idea as the moving average crossover, but with exponential averages. They give recent days more weight, so they turn sooner and also give more false alarms.",
      params: [
        { key: "fast", label: "Short average", unit: "days", min: 2, max: 250, def: 12 },
        { key: "slow", label: "Long average", unit: "days", min: 3, max: 400, def: 26 },
      ],
      check: function (p) {
        return p.fast >= p.slow ? "The short average must use fewer days than the long average." : null;
      },
      label: function (p) {
        return "EMA " + p.fast + "/" + p.slow;
      },
      run: function (close, p) {
        var fast = ema(close, p.fast);
        var slow = ema(close, p.slow);
        return {
          signals: crossSignals(fast, slow),
          overlays: [
            { slot: "fast", name: "EMA " + p.fast, values: fast },
            { slot: "slow", name: "EMA " + p.slow, values: slow },
          ],
          panel: null,
          minRows: p.slow,
        };
      },
    },
    {
      key: "price_sma",
      name: "Price above its average",
      short: "Price vs average",
      blurb:
        "Buy when the closing price crosses above its own moving average. Sell when it crosses below. A simple trend filter with one setting.",
      params: [{ key: "window", label: "Moving average", unit: "days", min: 5, max: 400, def: 100 }],
      check: function () {
        return null;
      },
      label: function (p) {
        return "Price vs SMA " + p.window;
      },
      run: function (close, p) {
        var average = sma(close, p.window);
        return {
          signals: crossSignals(close, average),
          overlays: [{ slot: "slow", name: "SMA " + p.window, values: average }],
          panel: null,
          minRows: p.window,
        };
      },
    },
    {
      key: "breakout",
      name: "Channel breakout",
      short: "Breakout",
      blurb:
        "Buy when the close rises above the highest close of the last N days. Sell when it falls below the lowest close of the last M days. It follows strong moves and sits out quiet markets.",
      params: [
        { key: "entry", label: "Buy above the high of", unit: "days", min: 5, max: 250, def: 20 },
        { key: "exit", label: "Sell below the low of", unit: "days", min: 3, max: 250, def: 10 },
      ],
      check: function () {
        return null;
      },
      label: function (p) {
        return "Breakout " + p.entry + "/" + p.exit;
      },
      run: function (close, p) {
        var upper = priorExtreme(close, p.entry, true);
        var lower = priorExtreme(close, p.exit, false);
        return {
          signals: stateSignals(
            close.length,
            function (i) {
              return upper[i] !== null && close[i] > upper[i];
            },
            function (i) {
              return lower[i] !== null && close[i] < lower[i];
            }
          ),
          overlays: [
            { slot: "fast", name: p.entry + "-day high", values: upper },
            { slot: "slow", name: p.exit + "-day low", values: lower },
          ],
          panel: null,
          minRows: Math.max(p.entry, p.exit),
        };
      },
    },
    {
      key: "rsi",
      name: "RSI dip buying",
      short: "RSI dips",
      blurb:
        "RSI measures how hard the price has fallen or risen lately, from 0 to 100. Buy when it drops below the low level (a sharp fall). Sell when it rises above the high level. It bets that sharp falls bounce back, which fails badly in a real downtrend.",
      params: [
        { key: "period", label: "RSI period", unit: "days", min: 2, max: 60, def: 14 },
        { key: "low", label: "Buy below RSI", unit: "", min: 5, max: 50, def: 30 },
        { key: "high", label: "Sell above RSI", unit: "", min: 50, max: 95, def: 70 },
      ],
      check: function (p) {
        return p.low >= p.high ? "The buy level must be lower than the sell level." : null;
      },
      label: function (p) {
        return "RSI " + p.period + " (" + p.low + "/" + p.high + ")";
      },
      run: function (close, p) {
        var line = rsi(close, p.period);
        return {
          signals: stateSignals(
            close.length,
            function (i) {
              return line[i] !== null && line[i] < p.low;
            },
            function (i) {
              return line[i] !== null && line[i] > p.high;
            }
          ),
          overlays: [],
          panel: {
            title: "RSI " + p.period,
            series: [{ slot: "fast", name: "RSI " + p.period, values: line }],
            levels: [
              { value: p.high, label: "sell above " + p.high },
              { value: p.low, label: "buy below " + p.low },
            ],
            min: 0,
            max: 100,
          },
          minRows: p.period,
        };
      },
    },
    {
      key: "macd",
      name: "MACD crossover",
      short: "MACD",
      blurb:
        "MACD is the gap between a short and a long exponential average. Buy when MACD crosses above its own smoothed signal line. Sell when it crosses below. It reacts to changes in momentum.",
      params: [
        { key: "fast", label: "Short average", unit: "days", min: 2, max: 100, def: 12 },
        { key: "slow", label: "Long average", unit: "days", min: 3, max: 200, def: 26 },
        { key: "signal", label: "Signal smoothing", unit: "days", min: 2, max: 60, def: 9 },
      ],
      check: function (p) {
        return p.fast >= p.slow ? "The short average must use fewer days than the long average." : null;
      },
      label: function (p) {
        return "MACD " + p.fast + "/" + p.slow + "/" + p.signal;
      },
      run: function (close, p) {
        var fast = ema(close, p.fast);
        var slow = ema(close, p.slow);
        var first = p.slow - 1; // first day both averages exist
        var macdLine = new Array(close.length).fill(null);
        var tail = [];
        for (var i = first; i < close.length; i++) {
          macdLine[i] = fast[i] - slow[i];
          tail.push(macdLine[i]);
        }
        var smoothed = ema(tail, p.signal);
        var signalLine = new Array(close.length).fill(null);
        for (var j = 0; j < smoothed.length; j++) signalLine[first + j] = smoothed[j];
        return {
          signals: crossSignals(macdLine, signalLine),
          overlays: [],
          panel: {
            title: "MACD",
            series: [
              { slot: "fast", name: "MACD", values: macdLine },
              { slot: "slow", name: "Signal line", values: signalLine },
            ],
            levels: [{ value: 0, label: "0" }],
            min: null,
            max: null,
          },
          minRows: p.slow + p.signal - 1,
        };
      },
    },
  ];

  function getStrategy(key) {
    for (var i = 0; i < STRATEGIES.length; i++) if (STRATEGIES[i].key === key) return STRATEGIES[i];
    return null;
  }

  function defaultParams(key) {
    var out = {};
    getStrategy(key).params.forEach(function (param) {
      out[param.key] = param.def;
    });
    return out;
  }

  // Returns a message if the settings cannot be used, otherwise null.
  function checkParams(key, params) {
    var strategy = getStrategy(key);
    for (var i = 0; i < strategy.params.length; i++) {
      var param = strategy.params[i];
      var value = params[param.key];
      if (typeof value !== "number" || !isFinite(value) || Math.floor(value) !== value) {
        return param.label + " must be a whole number.";
      }
      if (value < param.min || value > param.max) {
        return param.label + " must be between " + param.min + " and " + param.max + ".";
      }
    }
    return strategy.check(params);
  }

  // ------------------------------------------------------------- backtest --

  var DEFAULT_RULES = {
    cash: 10000, // simulated starting cash
    timing: "close", // "close": trade at the signal day's close. "nextOpen": next day's open
    fee: 0, // fixed fee per trade, in dollars
    slippagePct: 0, // buys fill this much higher, sells this much lower
    sizePct: 10, // largest position, as a share of the account (the bot's risk limit)
    fractional: false, // false: whole shares only
    stopLossPct: 0, // sell if the close is this far below the buy price (0 = off)
    trailingStopPct: 0, // sell if the close is this far below its high since buying (0 = off)
  };

  // Replay the signals day by day with simulated money.
  //   BUY:  buy shares worth up to sizePct of the account (whole shares
  //         unless fractional is on)
  //   SELL: sell every share
  // With the default rules this is the same simulation as run_backtest() in
  // src/backtester.py.
  function runBacktest(bars, signals, rules) {
    var n = bars.close.length;
    var slip = rules.slippagePct / 100;
    var size = Math.min(100, Math.max(1, rules.sizePct)) / 100;

    var cash = rules.cash;
    var shares = 0;
    var entryPrice = 0; // price paid per share for the open position
    var entryCost = 0; // total paid for it, fee included
    var entryIndex = 0;
    var peakClose = 0; // highest close since buying, for the trailing stop
    var pending = null; // an order waiting for the next day's open
    var skipped = 0;
    var feesPaid = 0;
    var trades = [];
    var equity = new Array(n);
    var cashByDay = new Array(n);
    var sharesByDay = new Array(n);

    function execute(order, i, basePrice) {
      if (order.action === "BUY") {
        if (shares > 0) {
          skipped++; // already holding
          return;
        }
        var buyPrice = basePrice * (1 + slip);
        var budget = cash * size - rules.fee;
        var quantity = budget > 0 ? budget / buyPrice : 0;
        if (!rules.fractional) quantity = Math.floor(quantity);
        if (quantity <= 0) {
          skipped++; // the cash cannot pay for a share
          return;
        }
        var cost = quantity * buyPrice;
        cash -= cost + rules.fee;
        feesPaid += rules.fee;
        shares = quantity;
        entryPrice = buyPrice;
        entryCost = cost + rules.fee;
        entryIndex = i;
        peakClose = buyPrice;
        trades.push({
          index: i,
          day: bars.dates[i],
          action: "BUY",
          reason: order.reason,
          shares: quantity,
          price: buyPrice,
          value: cost,
          fee: rules.fee,
          cashAfter: cash,
          profit: null,
          profitPct: null,
          daysHeld: null,
        });
      } else {
        if (shares <= 0) {
          skipped++; // nothing to sell
          return;
        }
        var sellPrice = basePrice * (1 - slip);
        var proceeds = shares * sellPrice;
        cash += proceeds - rules.fee;
        feesPaid += rules.fee;
        var profit = proceeds - rules.fee - entryCost;
        trades.push({
          index: i,
          day: bars.dates[i],
          action: "SELL",
          reason: order.reason,
          shares: shares,
          price: sellPrice,
          value: proceeds,
          fee: rules.fee,
          cashAfter: cash,
          profit: profit,
          profitPct: (profit / entryCost) * 100,
          daysHeld: bars.dates[i] - bars.dates[entryIndex],
        });
        shares = 0;
      }
    }

    for (var i = 0; i < n; i++) {
      // 1. An order from yesterday fills at today's open.
      if (pending) {
        execute(pending, i, bars.open[i]);
        pending = null;
      }

      // 2. Decide today's order from the strategy signal and the risk rules.
      var close = bars.close[i];
      var signal = signals[i];
      var order = null;
      if (signal === "SELL") {
        order = { action: "SELL", reason: "signal" };
      } else if (shares > 0) {
        if (close > peakClose) peakClose = close;
        if (rules.stopLossPct > 0 && close <= entryPrice * (1 - rules.stopLossPct / 100)) {
          order = { action: "SELL", reason: "stop-loss" };
        } else if (rules.trailingStopPct > 0 && close <= peakClose * (1 - rules.trailingStopPct / 100)) {
          order = { action: "SELL", reason: "trailing stop" };
        }
      }
      if (signal === "BUY") {
        if (order) skipped++; // a stop is selling today, so the BUY is ignored
        else order = { action: "BUY", reason: "signal" };
      }

      // 3. Trade now at the close, or wait for tomorrow's open.
      if (order) {
        if (rules.timing === "nextOpen") pending = order;
        else execute(order, i, close);
      }

      // 4. Value the account at today's close.
      cashByDay[i] = cash;
      sharesByDay[i] = shares;
      equity[i] = cash + shares * close;
    }

    return {
      equity: equity,
      cashByDay: cashByDay,
      sharesByDay: sharesByDay,
      trades: trades,
      skipped: skipped,
      feesPaid: feesPaid,
      pendingAtEnd: pending ? pending.action : null,
    };
  }

  // The comparison: buy on the first day and never sell.
  function buyAndHold(bars, rules) {
    var n = bars.close.length;
    var price = bars.close[0] * (1 + rules.slippagePct / 100);
    var budget = rules.cash - rules.fee;
    var quantity = budget > 0 ? budget / price : 0;
    if (!rules.fractional) quantity = Math.floor(quantity);
    var cashLeft = quantity > 0 ? rules.cash - quantity * price - rules.fee : rules.cash;
    var equity = new Array(n);
    for (var i = 0; i < n; i++) equity[i] = cashLeft + quantity * bars.close[i];
    return { equity: equity, shares: quantity, cashLeft: cashLeft };
  }

  // -------------------------------------------------------------- metrics --

  // The deepest fall from an earlier high, as a negative percentage.
  function maxDrawdown(equity) {
    var peak = equity[0];
    var peakIndex = 0;
    var worst = 0;
    var result = { pct: 0, peakIndex: 0, troughIndex: 0 };
    for (var i = 0; i < equity.length; i++) {
      if (equity[i] > peak) {
        peak = equity[i];
        peakIndex = i;
      }
      var fall = (equity[i] / peak - 1) * 100;
      if (fall < worst) {
        worst = fall;
        result = { pct: fall, peakIndex: peakIndex, troughIndex: i };
      }
    }
    return result;
  }

  // The fall from the running high on every day (0 at a new high).
  function drawdownSeries(equity) {
    var peak = equity[0];
    return equity.map(function (value) {
      if (value > peak) peak = value;
      return (value / peak - 1) * 100;
    });
  }

  function summarize(bars, rules, run, hold) {
    var n = bars.close.length;
    var endValue = run.equity[n - 1];
    var holdEnd = hold.equity[n - 1];
    var years = (bars.dates[n - 1] - bars.dates[0]) / 365.25;
    var closed = run.trades.filter(function (trade) {
      return trade.action === "SELL";
    });
    var wins = closed.filter(function (trade) {
      return trade.profit > 0;
    });
    var daysInMarket = run.sharesByDay.filter(function (shares) {
      return shares > 0;
    }).length;
    var best = null;
    var worst = null;
    closed.forEach(function (trade) {
      if (best === null || trade.profitPct > best) best = trade.profitPct;
      if (worst === null || trade.profitPct < worst) worst = trade.profitPct;
    });
    // A yearly rate only means something over a year or more.
    function yearly(end) {
      return years >= 1 && end > 0 ? (Math.pow(end / rules.cash, 1 / years) - 1) * 100 : null;
    }
    return {
      days: n,
      years: years,
      startCash: rules.cash,
      endValue: endValue,
      returnPct: (endValue / rules.cash - 1) * 100,
      yearlyPct: yearly(endValue),
      holdEndValue: holdEnd,
      holdReturnPct: (holdEnd / rules.cash - 1) * 100,
      holdYearlyPct: yearly(holdEnd),
      drawdown: maxDrawdown(run.equity),
      holdDrawdown: maxDrawdown(hold.equity),
      trades: run.trades.length,
      buys: run.trades.length - closed.length,
      sells: closed.length,
      closedTrades: closed.length,
      wins: wins.length,
      winRatePct: closed.length ? (wins.length / closed.length) * 100 : null,
      bestTradePct: best,
      worstTradePct: worst,
      daysInMarket: daysInMarket,
      timeInMarketPct: (daysInMarket / n) * 100,
      skipped: run.skipped,
      feesPaid: run.feesPaid,
      sharesAtEnd: run.sharesByDay[n - 1],
      cashAtEnd: run.cashByDay[n - 1],
      pendingAtEnd: run.pendingAtEnd,
    };
  }

  // ------------------------------------------------------------- simulate --

  function slice(values, from, to) {
    return values.slice(from, to + 1);
  }

  // Run one full simulation.
  //   record: { dates, open, close } for one stock (dates as day numbers)
  //   config: { startDay, endDay, strategy, params, warmup, rules }
  // Returns { ok: true, ... } or { ok: false, error: "what to fix" }.
  function simulate(record, config) {
    var strategy = getStrategy(config.strategy);
    if (!strategy) return { ok: false, error: "Unknown strategy." };
    var problem = checkParams(config.strategy, config.params);
    if (problem) return { ok: false, error: problem };

    var rules = Object.assign({}, DEFAULT_RULES, config.rules || {});
    if (!(rules.cash > 0)) return { ok: false, error: "Starting cash must be more than 0." };

    // Find the first and last trading day inside the chosen dates.
    var from = 0;
    while (from < record.dates.length && record.dates[from] < config.startDay) from++;
    var to = record.dates.length - 1;
    while (to >= 0 && record.dates[to] > config.endDay) to--;
    if (to - from + 1 < 2) {
      return { ok: false, error: "There are fewer than 2 trading days between those dates." };
    }

    var bars = {
      dates: slice(record.dates, from, to),
      open: slice(record.open, from, to),
      close: slice(record.close, from, to),
    };

    // With warm-up, the indicators also see the prices before the start date,
    // so they are ready on day one. Without it they start empty, as in the
    // Python bot.
    var computed;
    var rowsForIndicators;
    if (config.warmup) {
      computed = strategy.run(record.close.slice(0, to + 1), config.params);
      rowsForIndicators = to + 1;
      computed.signals = computed.signals.slice(from);
      computed.overlays.forEach(function (line) {
        line.values = line.values.slice(from);
      });
      if (computed.panel) {
        computed.panel.series.forEach(function (line) {
          line.values = line.values.slice(from);
        });
      }
    } else {
      computed = strategy.run(bars.close, config.params);
      rowsForIndicators = bars.close.length;
    }
    if (rowsForIndicators <= computed.minRows) {
      return {
        ok: false,
        error:
          "These dates hold " +
          bars.close.length +
          " trading days, but this strategy needs more than " +
          computed.minRows +
          " before it can give a signal. Choose a longer period or smaller settings.",
      };
    }

    var run = runBacktest(bars, computed.signals, rules);
    var hold = buyAndHold(bars, rules);
    return {
      ok: true,
      strategy: strategy,
      label: strategy.label(config.params),
      rules: rules,
      bars: bars,
      signals: computed.signals,
      overlays: computed.overlays,
      panel: computed.panel,
      run: run,
      hold: hold,
      drawdown: drawdownSeries(run.equity),
      holdDrawdown: drawdownSeries(hold.equity),
      metrics: summarize(bars, rules, run, hold),
    };
  }

  return {
    STRATEGIES: STRATEGIES,
    DEFAULT_RULES: DEFAULT_RULES,
    getStrategy: getStrategy,
    defaultParams: defaultParams,
    checkParams: checkParams,
    simulate: simulate,
    runBacktest: runBacktest,
    buyAndHold: buyAndHold,
    crossSignals: crossSignals,
    sma: sma,
    ema: ema,
    rsi: rsi,
    maxDrawdown: maxDrawdown,
    dayToISO: dayToISO,
    isoToDay: isoToDay,
  };
});
