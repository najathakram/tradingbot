/*
 * The page logic for the Strategy Backtest Lab: reads the controls, runs the
 * simulation with engine.js, and draws the results. No calculation of money
 * happens here; that all lives in engine.js.
 */
(function () {
  "use strict";

  var E = window.BotEngine;
  var SVGNS = "http://www.w3.org/2000/svg";
  var STORE_KEY = "strategy-backtest-lab-v2";
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  // The settings of the Python bot. "Reset" returns to these.
  var BOT_DEFAULTS = {
    ticker: "SPY",
    preset: 1, // years, or null for custom dates
    startDay: null,
    endDay: null,
    strategy: "sma_cross",
    params: {},
    warmup: false,
    rules: Object.assign({}, E.DEFAULT_RULES),
  };

  var records = []; // one entry per stock, from prices.json
  var state = null;
  var result = null; // the latest successful simulation
  var charts = {};
  var hoverIndex = null;

  // ------------------------------------------------------------ helpers --

  function $(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function svgEl(tag, attrs, parent) {
    var node = document.createElementNS(SVGNS, tag);
    for (var key in attrs) node.setAttribute(key, attrs[key]);
    if (parent) parent.appendChild(node);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function money(value, decimals) {
    var d = decimals === undefined ? 2 : decimals;
    var text = Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
    return (value < 0 ? "-$" : "$") + text;
  }

  function signedMoney(value) {
    return (value < 0 ? "-$" : "+$") + Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function pct(value, decimals) {
    var d = decimals === undefined ? 2 : decimals;
    return (value >= 0 ? "+" : "-") + Math.abs(value).toFixed(d) + "%";
  }

  function plainPct(value, decimals) {
    return value.toFixed(decimals === undefined ? 0 : decimals) + "%";
  }

  function sharesText(value) {
    return Math.floor(value) === value ? String(value) : value.toFixed(4);
  }

  function plural(count, word) {
    return count + " " + word + (count === 1 ? "" : "s");
  }

  function longDate(day) {
    var d = new Date(day * 86400000);
    return MONTHS[d.getUTCMonth()] + " " + d.getUTCDate() + ", " + d.getUTCFullYear();
  }

  function clamp(value, low, high) {
    return Math.min(high, Math.max(low, value));
  }

  function currentRecord() {
    for (var i = 0; i < records.length; i++) if (records[i].ticker === state.ticker) return records[i];
    return records[0];
  }

  // ------------------------------------------------------- saved settings --

  function freshState() {
    var s = JSON.parse(JSON.stringify(BOT_DEFAULTS));
    E.STRATEGIES.forEach(function (strategy) {
      s.params[strategy.key] = E.defaultParams(strategy.key);
    });
    return s;
  }

  function loadState() {
    var s = freshState();
    try {
      var saved = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
      if (saved && typeof saved === "object") {
        ["ticker", "preset", "startDay", "endDay", "strategy", "warmup"].forEach(function (key) {
          if (saved[key] !== undefined) s[key] = saved[key];
        });
        Object.assign(s.rules, saved.rules || {});
        E.STRATEGIES.forEach(function (strategy) {
          Object.assign(s.params[strategy.key], (saved.params || {})[strategy.key] || {});
        });
      }
    } catch (error) {
      /* storage can be blocked; the defaults are fine */
    }
    if (!E.getStrategy(s.strategy)) s.strategy = BOT_DEFAULTS.strategy;
    return s;
  }

  function saveState() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify(state));
    } catch (error) {
      /* ignore */
    }
  }

  // --------------------------------------------------------------- dates --

  // Presets count back from the day the prices were downloaded, the same way
  // the bot counts back from "today".
  function applyPreset() {
    var record = currentRecord();
    var anchor = E.isoToDay(record.downloaded);
    var first = record.dates[0];
    if (state.preset) {
      state.endDay = anchor;
      state.startDay = Math.max(first, anchor - 365 * state.preset);
    } else {
      if (state.startDay === null) state.startDay = first;
      if (state.endDay === null) state.endDay = anchor;
    }
  }

  // ------------------------------------------------------------ controls --

  function buildStockList() {
    var select = $("stock");
    clear(select);
    var groups = {};
    records.forEach(function (record) {
      if (!groups[record.group]) {
        groups[record.group] = document.createElement("optgroup");
        groups[record.group].label = record.group;
        select.appendChild(groups[record.group]);
      }
      var option = el("option", null, record.ticker + "  " + record.name);
      option.value = record.ticker;
      groups[record.group].appendChild(option);
    });
  }

  function buildStrategyList() {
    var select = $("strategy");
    clear(select);
    E.STRATEGIES.forEach(function (strategy) {
      var option = el("option", null, strategy.name);
      option.value = strategy.key;
      select.appendChild(option);
    });
  }

  // One slider plus one number box for each setting of the chosen strategy.
  function buildParams() {
    var strategy = E.getStrategy(state.strategy);
    var host = $("params");
    clear(host);
    $("strategy-blurb").textContent = strategy.blurb;
    strategy.params.forEach(function (param) {
      var id = "param-" + strategy.key + "-" + param.key;
      var field = el("div", "field");
      var label = el("label", null, param.label);
      label.htmlFor = id;
      var row = el("div", "slider-row");
      var slider = el("input");
      slider.type = "range";
      slider.id = id + "-slider";
      slider.min = param.min;
      slider.max = param.max;
      slider.step = 1;
      slider.setAttribute("aria-label", param.label + " slider");
      var wrap = el("div", "unit-wrap");
      var box = el("input");
      box.type = "number";
      box.id = id;
      box.min = param.min;
      box.max = param.max;
      box.step = 1;
      box.inputMode = "numeric";
      wrap.appendChild(box);
      if (param.unit) wrap.appendChild(el("span", "unit", param.unit));
      var value = state.params[strategy.key][param.key];
      slider.value = value;
      box.value = value;
      slider.addEventListener("input", function () {
        box.value = slider.value;
        state.params[strategy.key][param.key] = Number(slider.value);
        scheduleRun();
      });
      box.addEventListener("input", function () {
        var typed = Number(box.value);
        if (box.value === "" || !isFinite(typed)) return;
        slider.value = typed;
        state.params[strategy.key][param.key] = typed;
        scheduleRun();
      });
      row.appendChild(slider);
      row.appendChild(wrap);
      field.appendChild(label);
      field.appendChild(row);
      host.appendChild(field);
    });
  }

  var RULE_INPUTS = [
    ["cash", "cash"],
    ["size", "sizePct"],
    ["fee", "fee"],
    ["slippage", "slippagePct"],
    ["stop-loss", "stopLossPct"],
    ["trailing-stop", "trailingStopPct"],
  ];

  // Copy the current settings into the controls.
  function syncControls() {
    $("stock").value = state.ticker;
    $("strategy").value = state.strategy;
    var record = currentRecord();
    var minISO = E.dayToISO(record.dates[0]);
    var maxISO = record.downloaded;
    ["start-date", "end-date"].forEach(function (id) {
      $(id).min = minISO;
      $(id).max = maxISO;
    });
    $("start-date").value = E.dayToISO(state.startDay);
    $("end-date").value = E.dayToISO(state.endDay);
    document.querySelectorAll(".presets button").forEach(function (button) {
      button.setAttribute("aria-pressed", String(Number(button.dataset.years) === state.preset));
    });
    RULE_INPUTS.forEach(function (pair) {
      $(pair[0]).value = state.rules[pair[1]];
    });
    $("timing").value = state.rules.timing;
    $("fractional").checked = state.rules.fractional;
    $("warmup").checked = state.warmup;
  }

  function wireControls() {
    $("stock").addEventListener("change", function () {
      state.ticker = $("stock").value;
      applyPreset();
      syncControls();
      scheduleRun();
    });
    $("strategy").addEventListener("change", function () {
      state.strategy = $("strategy").value;
      buildParams();
      scheduleRun();
    });
    document.querySelectorAll(".presets button").forEach(function (button) {
      button.addEventListener("click", function () {
        state.preset = Number(button.dataset.years);
        applyPreset();
        syncControls();
        scheduleRun();
      });
    });
    ["start-date", "end-date"].forEach(function (id) {
      $(id).addEventListener("change", function () {
        if (!$(id).value) return;
        state.preset = null;
        state.startDay = E.isoToDay($("start-date").value);
        state.endDay = E.isoToDay($("end-date").value);
        syncControls();
        scheduleRun();
      });
    });
    RULE_INPUTS.forEach(function (pair) {
      $(pair[0]).addEventListener("input", function () {
        var typed = Number($(pair[0]).value);
        if ($(pair[0]).value === "" || !isFinite(typed) || typed < 0) return;
        state.rules[pair[1]] = typed;
        scheduleRun();
      });
    });
    $("timing").addEventListener("change", function () {
      state.rules.timing = $("timing").value;
      scheduleRun();
    });
    $("fractional").addEventListener("change", function () {
      state.rules.fractional = $("fractional").checked;
      scheduleRun();
    });
    $("warmup").addEventListener("change", function () {
      state.warmup = $("warmup").checked;
      scheduleRun();
    });
    $("reset").addEventListener("click", function () {
      state = freshState();
      applyPreset();
      buildParams();
      syncControls();
      scheduleRun();
    });
    $("daily").addEventListener("toggle", function () {
      if ($("daily").open && result) renderDaily();
    });
  }

  // ----------------------------------------------------------------- run --

  var runQueued = false;
  function scheduleRun() {
    if (runQueued) return;
    runQueued = true;
    requestAnimationFrame(function () {
      runQueued = false;
      run();
    });
  }

  function configFor(strategyKey) {
    return {
      startDay: state.startDay,
      endDay: state.endDay,
      strategy: strategyKey,
      params: state.params[strategyKey],
      warmup: state.warmup,
      rules: state.rules,
    };
  }

  function run() {
    saveState();
    var outcome;
    if (state.startDay > state.endDay) {
      outcome = { ok: false, error: "The From date is after the To date." };
    } else {
      outcome = E.simulate(currentRecord(), configFor(state.strategy));
    }
    var box = $("run-error");
    if (!outcome.ok) {
      box.textContent = outcome.error;
      box.hidden = false;
      $("results").classList.add("stale");
      return;
    }
    box.hidden = true;
    $("results").classList.remove("stale");
    result = outcome;
    hoverIndex = null;
    renderAll();
  }

  function renderAll() {
    renderStamp();
    renderHeadline();
    renderTiles();
    renderNotes();
    renderCharts();
    renderTrades();
    renderCompare();
    if ($("daily").open) renderDaily();
  }

  // ------------------------------------------------------------- summary --

  function renderStamp() {
    var m = result.metrics;
    var bars = result.bars;
    var stamp = $("stamp");
    clear(stamp);
    var record = currentRecord();
    stamp.appendChild(el("b", null, record.ticker));
    stamp.appendChild(document.createTextNode(" " + record.name + "  /  "));
    stamp.appendChild(el("b", null, result.label));
    stamp.appendChild(
      document.createTextNode(
        "  /  " +
          E.dayToISO(bars.dates[0]) +
          " to " +
          E.dayToISO(bars.dates[m.days - 1]) +
          "  /  " +
          plural(m.days, "trading day") +
          "  /  " +
          money(m.startCash, 0) +
          " start"
      )
    );
  }

  function renderHeadline() {
    var m = result.metrics;
    $("hero-value").textContent = money(m.endValue);
    var delta = $("hero-delta");
    delta.className = "delta " + (m.returnPct >= 0 ? "up" : "down");
    delta.textContent = (m.returnPct >= 0 ? "▲ " : "▼ ") + pct(m.returnPct) + " total return";
    $("hero-note").textContent =
      "Started with " + money(m.startCash) + ". Buy and hold over the same days ended at " + money(m.holdEndValue) + " (" + pct(m.holdReturnPct) + ").";
  }

  function tile(label, value, sub) {
    var node = el("div", "tile");
    node.appendChild(el("div", "tile-label", label));
    node.appendChild(el("div", "tile-value", value));
    node.appendChild(el("div", "tile-sub", sub));
    return node;
  }

  function renderTiles() {
    var m = result.metrics;
    var host = $("tiles");
    clear(host);
    var gap = m.returnPct - m.holdReturnPct;
    host.appendChild(
      tile(
        "Against buy and hold",
        (gap >= 0 ? "+" : "-") + Math.abs(gap).toFixed(2) + " pts",
        gap >= 0 ? "strategy ended ahead" : "strategy ended behind"
      )
    );
    host.appendChild(
      tile("Deepest drawdown", m.drawdown.pct.toFixed(1) + "%", "buy and hold: " + m.holdDrawdown.pct.toFixed(1) + "%")
    );
    host.appendChild(
      tile(
        "Trades",
        String(m.trades),
        plural(m.buys, "buy") + ", " + plural(m.sells, "sell") + (m.skipped ? ", " + m.skipped + " skipped" : "")
      )
    );
    host.appendChild(
      tile(
        "Winning trades",
        m.closedTrades ? m.wins + " of " + m.closedTrades : "none yet",
        m.closedTrades === 0 ? "no buy has been sold" : m.closedTrades < 10 ? "too few to judge" : plainPct(m.winRatePct) + " of closed trades"
      )
    );
    host.appendChild(
      tile("Time in the market", plainPct(m.timeInMarketPct), m.daysInMarket + " of " + plural(m.days, "day") + " holding shares")
    );
    host.appendChild(
      tile(
        "Return per year",
        m.yearlyPct === null ? "n/a" : pct(m.yearlyPct, 1),
        m.yearlyPct === null ? "needs a year or more" : "buy and hold: " + pct(m.holdYearlyPct, 1)
      )
    );
  }

  // Plain-language notes about the result. Each is [text, isCaution].
  function buildNotes() {
    var m = result.metrics;
    var rules = result.rules;
    var notes = [];
    var gap = m.returnPct - m.holdReturnPct;

    notes.push([
      "The simulated account went from " +
        money(m.startCash) +
        " to " +
        money(m.endValue) +
        " (" +
        pct(m.returnPct) +
        "). Buying on the first day and holding would have ended at " +
        money(m.holdEndValue) +
        " (" +
        pct(m.holdReturnPct) +
        "), so the strategy finished " +
        Math.abs(gap).toFixed(2) +
        " percentage points " +
        (gap >= 0 ? "ahead." : "behind."),
      false,
    ]);

    if (m.closedTrades === 0) {
      notes.push([
        "No buy was followed by a sell in this period, so there is no completed trade to judge. Try a longer period.",
        true,
      ]);
    } else if (m.closedTrades < 10) {
      notes.push([
        "Only " +
          plural(m.closedTrades, "completed trade") +
          ". That is far too few to tell a good rule from a lucky one: one trade going differently would change the whole result. Try a longer period.",
        true,
      ]);
    } else {
      notes.push([
        m.wins +
          " of " +
          m.closedTrades +
          " completed trades made money (" +
          plainPct(m.winRatePct) +
          "). The best made " +
          pct(m.bestTradePct, 1) +
          " and the worst " +
          pct(m.worstTradePct, 1) +
          ". A low share of winners can still end ahead if the winners are much bigger than the losers, and the other way round.",
        false,
      ]);
    }

    notes.push([
      "At its worst the account was " +
        Math.abs(m.drawdown.pct).toFixed(1) +
        "% below its own earlier high (" +
        longDate(result.bars.dates[m.drawdown.troughIndex]) +
        "). Buy and hold fell " +
        Math.abs(m.holdDrawdown.pct).toFixed(1) +
        "% at its worst. A drawdown is the loss you would have had to sit through without giving up on the plan.",
      false,
    ]);

    if (rules.sizePct < 100) {
      notes.push([
        "Each buy uses at most " +
          rules.sizePct +
          "% of the account, so most of the money stays in cash. That keeps both the gains and the losses small. Buy and hold in this comparison uses all the cash, so the two are not like for like.",
        false,
      ]);
    }

    notes.push([
      "Shares were held on " +
        m.daysInMarket +
        " of " +
        m.days +
        " days (" +
        plainPct(m.timeInMarketPct) +
        "). On the other days the cash earned nothing here. Being out of the market avoids falls and also misses rises.",
      false,
    ]);

    if (rules.timing === "close" && rules.fee === 0 && rules.slippagePct === 0) {
      notes.push([
        "This run is the easy version: trades fill at the closing price of the signal day, with no fees and no slippage. Open “Trading rules and risk”, switch to next-day open and add a small fee to see how much of the result survives.",
        true,
      ]);
    } else if (m.feesPaid > 0) {
      notes.push(["Fees came to " + money(m.feesPaid) + " over " + plural(m.trades, "trade") + ". A strategy that trades often pays this again and again.", false]);
    }

    var firstSignal = -1;
    for (var i = 0; i < result.signals.length; i++) {
      if (result.signals[i] !== "HOLD") {
        firstSignal = i;
        break;
      }
    }
    if (!state.warmup && firstSignal > 20) {
      notes.push([
        "The first signal came on day " +
          (firstSignal + 1) +
          " (" +
          longDate(result.bars.dates[firstSignal]) +
          "). Before a signal can appear, the indicator needs enough days of prices, so the start of the period is spent waiting.",
        false,
      ]);
    }
    if (m.skipped > 0) {
      notes.push([
        plural(m.skipped, "signal") +
          (m.skipped === 1 ? " was" : " were") +
          " skipped: a sell with no shares to sell, or a buy while already holding or without enough cash for a share.",
        false,
      ]);
    }
    if (m.sharesAtEnd > 0) {
      notes.push([
        "The account still holds " +
          sharesText(m.sharesAtEnd) +
          " shares on the last day. They are valued at the last close, so the ending value moves with tomorrow's price.",
        false,
      ]);
    }
    if (m.pendingAtEnd) {
      notes.push(["A " + m.pendingAtEnd + " order from the last day is still waiting for the next open, so it is not in these numbers.", false]);
    }
    return notes;
  }

  function renderNotes() {
    var list = $("notes");
    clear(list);
    buildNotes().forEach(function (note) {
      list.appendChild(el("li", note[1] ? "caution" : null, note[0]));
    });
  }

  // -------------------------------------------------------------- charts --

  function niceTicks(min, max, target) {
    var span = max - min || 1;
    var raw = span / target;
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var norm = raw / mag;
    var step = (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
    var ticks = [];
    for (var v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) ticks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
    return { ticks: ticks, step: step };
  }

  function axisMoney(value, step, top) {
    if (top >= 10000) {
      var decimals = step >= 1000 ? 0 : step >= 100 ? 1 : 2;
      return "$" + (value / 1000).toFixed(decimals) + "K";
    }
    return "$" + value.toLocaleString("en-US", { maximumFractionDigits: step < 1 ? 2 : 0 });
  }

  function axisNumber(value, step) {
    return value.toFixed(step < 1 ? (step < 0.1 ? 2 : 1) : 0);
  }

  function axisPct(value, step) {
    return value.toFixed(step < 1 ? 1 : 0) + "%";
  }

  // Which days get a label on the time axis.
  function timeTicks(dates, plotWidth) {
    var n = dates.length;
    var span = dates[n - 1] - dates[0];
    var room = Math.max(2, Math.floor(plotWidth / 72));
    var picks = [];
    if (span > 120) {
      var byYear = span > 900;
      var previous = null;
      for (var i = 0; i < n; i++) {
        var d = new Date(dates[i] * 86400000);
        var key = byYear ? d.getUTCFullYear() : d.getUTCFullYear() * 12 + d.getUTCMonth();
        if (previous !== null && key !== previous) {
          picks.push({
            index: i,
            label: byYear ? String(d.getUTCFullYear()) : MONTHS[d.getUTCMonth()] + " ’" + String(d.getUTCFullYear()).slice(2),
          });
        }
        previous = key;
      }
      var keepEvery = Math.ceil(picks.length / room);
      picks = picks.filter(function (pick, index) {
        return index % keepEvery === 0;
      });
    } else {
      var count = Math.min(room, 6);
      for (var j = 0; j < count; j++) {
        var index = Math.round((j * (n - 1)) / Math.max(1, count - 1));
        var day = new Date(dates[index] * 86400000);
        picks.push({ index: index, label: MONTHS[day.getUTCMonth()] + " " + day.getUTCDate() });
      }
    }
    return picks;
  }

  // A line chart drawn as SVG. host is an empty <div>.
  function Chart(host, name) {
    host.classList.add("chart");
    host.tabIndex = 0;
    host.setAttribute("role", "group");
    host.setAttribute("aria-label", name + ". Use the left and right arrow keys to read the values day by day. The daily values table below lists every number.");
    var tip = el("div", "tip");
    tip.hidden = true;
    host.appendChild(tip);

    var cfg = null;
    var geo = null;
    var hoverLayer = null;

    function x(index) {
      return geo.left + (geo.count > 1 ? (index / (geo.count - 1)) * geo.plotWidth : geo.plotWidth / 2);
    }

    function y(value) {
      return geo.top + (1 - (value - geo.min) / (geo.max - geo.min)) * geo.plotHeight;
    }

    function pathFor(values) {
      var d = "";
      var pen = false;
      for (var i = 0; i < values.length; i++) {
        if (values[i] === null) {
          pen = false;
          continue;
        }
        d += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(values[i]).toFixed(1);
        pen = true;
      }
      return d;
    }

    function lastValid(values) {
      for (var i = values.length - 1; i >= 0; i--) if (values[i] !== null) return i;
      return -1;
    }

    function draw(config) {
      cfg = config;
      var old = host.querySelector("svg");
      if (old) host.removeChild(old);
      if (!cfg) return;

      var width = Math.max(260, host.clientWidth);
      var labels = cfg.series.filter(function (s) {
        return s.endLabel;
      });
      var labelRoom = labels.length && width >= 560 ? 96 : 14;
      geo = { left: 50, top: 12, count: cfg.dates.length };
      geo.plotWidth = width - geo.left - labelRoom;
      geo.plotHeight = cfg.height - geo.top - 26;

      // The value range: everything drawn must fit.
      var low = Infinity;
      var high = -Infinity;
      cfg.series.forEach(function (s) {
        s.values.forEach(function (v) {
          if (v === null) return;
          if (v < low) low = v;
          if (v > high) high = v;
        });
      });
      (cfg.markers || []).forEach(function (mark) {
        if (mark.value < low) low = mark.value;
        if (mark.value > high) high = mark.value;
      });
      (cfg.levels || []).forEach(function (level) {
        if (level.value < low) low = level.value;
        if (level.value > high) high = level.value;
      });
      if (!isFinite(low)) {
        low = 0;
        high = 1;
      }
      var pad = (high - low || Math.abs(high) || 1) * 0.06;
      geo.min = cfg.min !== undefined && cfg.min !== null ? cfg.min : low - pad;
      geo.max = cfg.max !== undefined && cfg.max !== null ? cfg.max : high + pad;
      if (geo.max === geo.min) geo.max = geo.min + 1;

      var svg = svgEl("svg", { width: width, height: cfg.height, viewBox: "0 0 " + width + " " + cfg.height, "aria-hidden": "true" });
      var right = geo.left + geo.plotWidth;
      var bottom = geo.top + geo.plotHeight;

      // Horizontal gridlines and value labels.
      var scale = niceTicks(geo.min, geo.max, cfg.height < 180 ? 3 : 5);
      scale.ticks.forEach(function (value) {
        var py = y(value);
        svgEl("line", { class: value === 0 && cfg.zeroLine ? "base" : "grid", x1: geo.left, x2: right, y1: py, y2: py }, svg);
        var text = svgEl("text", { class: "tick", x: geo.left - 8, y: py + 4, "text-anchor": "end" }, svg);
        text.textContent = cfg.axisFormat(value, scale.step, geo.max);
      });
      svgEl("line", { class: "base", x1: geo.left, x2: right, y1: bottom, y2: bottom }, svg);

      // Date labels.
      timeTicks(cfg.dates, geo.plotWidth).forEach(function (pick) {
        var px = x(pick.index);
        var anchor = px < geo.left + 22 ? "start" : px > right - 22 ? "end" : "middle";
        var text = svgEl("text", { class: "tick", x: px, y: bottom + 17, "text-anchor": anchor }, svg);
        text.textContent = pick.label;
      });

      // Shaded stretches where the strategy held shares.
      (cfg.bands || []).forEach(function (band) {
        var x0 = x(band[0]);
        var x1 = x(band[1]);
        svgEl("rect", { class: "band", x: x0, y: geo.top, width: Math.max(1.5, x1 - x0), height: geo.plotHeight }, svg);
      });

      // Reference levels, such as RSI 30 and 70.
      (cfg.levels || []).forEach(function (level) {
        var py = y(level.value);
        svgEl("line", { class: "level", x1: geo.left, x2: right, y1: py, y2: py }, svg);
        var text = svgEl("text", { class: "level-label", x: right - 4, y: py - 4, "text-anchor": "end" }, svg);
        text.textContent = level.label;
      });

      // The lines themselves, with a soft fill under the main one.
      cfg.series.forEach(function (s) {
        var group = svgEl("g", { class: "c-" + s.slot }, svg);
        var last = lastValid(s.values);
        if (last < 0) return;
        if (s.area) {
          var first = 0;
          while (s.values[first] === null) first++;
          var floor = cfg.areaTo === "top" ? geo.top : bottom;
          if (cfg.areaTo === "zero") floor = y(0);
          svgEl(
            "path",
            { class: "wash", d: pathFor(s.values) + "L" + x(last).toFixed(1) + " " + floor.toFixed(1) + "L" + x(first).toFixed(1) + " " + floor.toFixed(1) + "Z" },
            group
          );
        }
        svgEl("path", { class: "ln" + (s.thin ? " thin" : ""), d: pathFor(s.values) }, group);
        svgEl("circle", { class: "dot", cx: x(last), cy: y(s.values[last]), r: 4 }, group);
      });

      // Buy and sell markers: a triangle pointing up for a buy, down for a sell.
      (cfg.markers || []).forEach(function (mark) {
        var px = x(mark.index);
        var py = y(mark.value);
        var size = 6;
        var points =
          mark.type === "BUY"
            ? [px, py + 6, px - size, py + 6 + size * 1.7, px + size, py + 6 + size * 1.7]
            : [px, py - 6, px - size, py - 6 - size * 1.7, px + size, py - 6 - size * 1.7];
        svgEl("polygon", { class: "mark", points: points.join(" ") }, svg);
      });

      // Names at the right-hand end of each line, nudged apart if they collide.
      if (labelRoom > 14) {
        var placed = labels
          .map(function (s) {
            var last = lastValid(s.values);
            return last < 0 ? null : { s: s, lineY: y(s.values[last]), labelY: y(s.values[last]), endX: x(last) };
          })
          .filter(Boolean)
          .sort(function (a, b) {
            return a.lineY - b.lineY;
          });
        for (var i = 1; i < placed.length; i++) {
          if (placed[i].labelY - placed[i - 1].labelY < 15) placed[i].labelY = placed[i - 1].labelY + 15;
        }
        var overflow = placed.length ? placed[placed.length - 1].labelY - (bottom - 2) : 0;
        if (overflow > 0) {
          placed[placed.length - 1].labelY -= overflow;
          for (var j = placed.length - 2; j >= 0; j--) {
            if (placed[j + 1].labelY - placed[j].labelY < 15) placed[j].labelY = placed[j + 1].labelY - 15;
          }
        }
        placed.forEach(function (item) {
          if (Math.abs(item.labelY - item.lineY) > 3) {
            svgEl("path", { class: "leader", d: "M" + (item.endX + 6) + " " + item.lineY + "L" + (item.endX + 13) + " " + item.labelY }, svg);
          }
          var text = svgEl("text", { class: "end-label", x: item.endX + 16, y: item.labelY + 4 }, svg);
          text.textContent = item.s.endLabel;
        });
      }

      // The hover layer: a hairline, a dot on each line, and one big hit area.
      hoverLayer = svgEl("g", {}, svg);
      var hit = svgEl("rect", { class: "hit", x: geo.left, y: geo.top, width: geo.plotWidth, height: geo.plotHeight }, svg);
      function fromPointer(event) {
        var box = svg.getBoundingClientRect();
        var ratio = (event.clientX - box.left - geo.left) / geo.plotWidth;
        setHover(clamp(Math.round(ratio * (geo.count - 1)), 0, geo.count - 1), api);
      }
      hit.addEventListener("pointermove", fromPointer);
      hit.addEventListener("pointerdown", fromPointer);
      hit.addEventListener("pointerleave", function () {
        if (document.activeElement !== host) setHover(null, api);
      });

      host.insertBefore(svg, tip);
      showHover(hoverIndex, false);
    }

    function showHover(index, withTip) {
      if (!cfg || !hoverLayer) return;
      clear(hoverLayer);
      if (index === null || index >= geo.count) {
        tip.hidden = true;
        return;
      }
      var px = x(index);
      svgEl("line", { class: "cross", x1: px, x2: px, y1: geo.top, y2: geo.top + geo.plotHeight }, hoverLayer);
      cfg.series.forEach(function (s) {
        if (s.values[index] === null) return;
        var group = svgEl("g", { class: "c-" + s.slot }, hoverLayer);
        svgEl("circle", { class: "dot", cx: px, cy: y(s.values[index]), r: 4 }, group);
      });
      if (!withTip) {
        tip.hidden = true;
        return;
      }
      clear(tip);
      tip.appendChild(el("div", "tip-date", longDate(cfg.dates[index])));
      cfg.series.forEach(function (s) {
        if (s.values[index] === null) return;
        var row = el("div", "tip-row c-" + s.slot);
        row.appendChild(el("i", "tip-key"));
        row.appendChild(el("b", null, cfg.valueFormat(s.values[index])));
        row.appendChild(el("span", null, s.name));
        tip.appendChild(row);
      });
      (cfg.notes ? cfg.notes(index) : []).forEach(function (note) {
        tip.appendChild(el("div", "tip-note", note));
      });
      tip.hidden = false;
      var tipWidth = tip.offsetWidth;
      var left = px + 14;
      if (left + tipWidth > host.clientWidth) left = px - 14 - tipWidth;
      tip.style.left = Math.max(0, left) + "px";
    }

    host.addEventListener("keydown", function (event) {
      if (!cfg) return;
      var step = event.shiftKey ? 10 : 1;
      var current = hoverIndex === null ? geo.count - 1 : hoverIndex;
      if (event.key === "ArrowLeft") setHover(clamp(current - step, 0, geo.count - 1), api);
      else if (event.key === "ArrowRight") setHover(clamp(current + step, 0, geo.count - 1), api);
      else if (event.key === "Home") setHover(0, api);
      else if (event.key === "End") setHover(geo.count - 1, api);
      else if (event.key === "Escape") setHover(null, api);
      else return;
      event.preventDefault();
    });
    host.addEventListener("focus", function () {
      if (cfg && host.matches(":focus-visible")) setHover(hoverIndex === null ? geo.count - 1 : hoverIndex, api);
    });
    host.addEventListener("blur", function () {
      setHover(null, api);
    });

    var api = { draw: draw, showHover: showHover, redraw: function () { draw(cfg); } };
    return api;
  }

  // One hover position shared by every chart, so they line up by date.
  function setHover(index, source) {
    hoverIndex = index;
    Object.keys(charts).forEach(function (key) {
      charts[key].showHover(index, charts[key] === source);
    });
  }

  function legend(hostId, items) {
    var host = $(hostId);
    clear(host);
    items.forEach(function (item) {
      var entry = el("span", "c-" + (item.slot || "strategy"));
      var icon = svgEl("svg", { width: 18, height: 12, viewBox: "0 0 18 12", "aria-hidden": "true" });
      if (item.kind === "line") svgEl("line", { class: "ln", x1: 1, x2: 17, y1: 6, y2: 6 }, icon);
      else if (item.kind === "band") svgEl("rect", { class: "band", x: 1, y: 1, width: 16, height: 10, rx: 2 }, icon);
      else if (item.kind === "buy") svgEl("polygon", { class: "mark", points: "9,1 3,11 15,11" }, icon);
      else svgEl("polygon", { class: "mark", points: "9,11 3,1 15,1" }, icon);
      entry.appendChild(icon);
      entry.appendChild(document.createTextNode(item.name));
      host.appendChild(entry);
    });
  }

  function renderCharts() {
    var bars = result.bars;
    var run = result.run;
    var narrow = window.innerWidth < 560;
    var tradeAt = {};
    run.trades.forEach(function (trade) {
      tradeAt[trade.index] = trade;
    });

    // Stretches of days with shares held.
    var bands = [];
    var open = null;
    run.sharesByDay.forEach(function (shares, index) {
      if (shares > 0 && open === null) open = index;
      if (shares <= 0 && open !== null) {
        bands.push([open, index]); // held until the sale on this day
        open = null;
      }
    });
    if (open !== null) bands.push([open, run.sharesByDay.length - 1]);

    // --- price and signals ---
    var priceSeries = [{ slot: "market", name: "Close", values: bars.close, endLabel: "Close" }];
    result.overlays.forEach(function (line) {
      priceSeries.push({ slot: line.slot, name: line.name, values: line.values, endLabel: line.name, thin: true });
    });
    var priceLegend = [{ slot: "market", kind: "line", name: "Closing price" }];
    result.overlays.forEach(function (line) {
      priceLegend.push({ slot: line.slot, kind: "line", name: line.name });
    });
    priceLegend.push({ kind: "buy", name: "Buy" }, { kind: "sell", name: "Sell" }, { kind: "band", name: "Holding shares" });
    legend("price-legend", priceLegend);
    $("price-sub").textContent =
      "Triangles mark the " +
      plural(run.trades.length, "trade") +
      ". The shaded stretches are the days the strategy held shares.";
    charts.price.draw({
      height: narrow ? 240 : 320,
      dates: bars.dates,
      series: priceSeries,
      bands: bands,
      markers: run.trades.map(function (trade) {
        return { index: trade.index, value: trade.price, type: trade.action };
      }),
      axisFormat: axisMoney,
      valueFormat: function (v) {
        return money(v);
      },
      notes: function (index) {
        var out = [];
        var trade = tradeAt[index];
        if (trade) {
          out.push(
            (trade.action === "BUY" ? "Bought " : "Sold ") +
              sharesText(trade.shares) +
              " shares at " +
              money(trade.price) +
              (trade.reason === "signal" ? "" : " (" + trade.reason + ")")
          );
        }
        var signal = result.signals[index];
        if (signal !== "HOLD" && !(trade && trade.reason === "signal" && trade.action === signal)) {
          out.push(signal + " signal" + (result.rules.timing === "nextOpen" ? " (trades at the next open)" : " (skipped)"));
        }
        return out;
      },
    });

    // --- indicator panel (RSI, MACD) ---
    var block = $("indicator-block");
    if (result.panel) {
      block.hidden = false;
      legend(
        "indicator-legend",
        result.panel.series.map(function (line) {
          return { slot: line.slot, kind: "line", name: line.name };
        })
      );
      charts.indicator.draw({
        height: narrow ? 130 : 150,
        dates: bars.dates,
        series: result.panel.series.map(function (line) {
          return { slot: line.slot, name: line.name, values: line.values };
        }),
        levels: result.panel.levels,
        min: result.panel.min,
        max: result.panel.max,
        axisFormat: axisNumber,
        valueFormat: function (v) {
          return v.toFixed(2);
        },
      });
    } else {
      block.hidden = true;
      charts.indicator.draw(null);
    }

    // --- portfolio value ---
    legend("equity-legend", [
      { slot: "strategy", kind: "line", name: "Strategy" },
      { slot: "market", kind: "line", name: "Buy and hold" },
    ]);
    charts.equity.draw({
      height: narrow ? 220 : 260,
      dates: bars.dates,
      series: [
        { slot: "market", name: "Buy and hold", values: result.hold.equity, endLabel: "Buy and hold" },
        { slot: "strategy", name: "Strategy", values: run.equity, endLabel: "Strategy", area: true },
      ],
      axisFormat: axisMoney,
      valueFormat: function (v) {
        return money(v);
      },
      notes: function (index) {
        return [run.sharesByDay[index] > 0 ? "Holding " + sharesText(run.sharesByDay[index]) + " shares" : "All in cash"];
      },
    });

    // --- drawdown ---
    legend("drawdown-legend", [
      { slot: "strategy", kind: "line", name: "Strategy" },
      { slot: "market", kind: "line", name: "Buy and hold" },
    ]);
    charts.drawdown.draw({
      height: narrow ? 160 : 180,
      dates: bars.dates,
      series: [
        { slot: "market", name: "Buy and hold", values: result.holdDrawdown, endLabel: "Buy and hold", thin: true },
        { slot: "strategy", name: "Strategy", values: result.drawdown, endLabel: "Strategy", area: true },
      ],
      max: 0,
      areaTo: "top",
      axisFormat: axisPct,
      valueFormat: function (v) {
        return v.toFixed(1) + "%";
      },
    });
  }

  // -------------------------------------------------------------- tables --

  function cell(row, text, className) {
    var td = el("td", className || "num", text);
    row.appendChild(td);
    return td;
  }

  function headerRow(table, names) {
    var head = table.createTHead().insertRow();
    names.forEach(function (name, index) {
      var th = el("th", index === 0 ? "left" : null, name);
      th.scope = "col";
      head.appendChild(th);
    });
  }

  function renderTrades() {
    var wrap = $("trades-wrap");
    clear(wrap);
    var trades = result.run.trades;
    var m = result.metrics;
    $("trades-sub").textContent = trades.length
      ? plural(m.buys, "buy") + " and " + plural(m.sells, "sell") + ". Profit or loss appears on the sell that closes each buy."
      : "";
    if (!trades.length) {
      wrap.appendChild(el("p", "empty", "No trades were made in this period, so the account stayed in cash the whole time."));
      return;
    }
    var showFee = result.rules.fee > 0;
    var table = el("table");
    var names = ["#", "Date", "Action", "Why", "Shares", "Price", "Value"];
    if (showFee) names.push("Fee");
    names.push("Cash after", "Profit or loss", "Days held");
    headerRow(table, names);
    var body = table.createTBody();
    trades.forEach(function (trade, index) {
      var row = body.insertRow();
      cell(row, String(index + 1), "num left");
      cell(row, E.dayToISO(trade.day), "date");
      cell(row, trade.action === "BUY" ? "▲ Buy" : "▼ Sell", "left");
      cell(row, trade.reason, "left");
      cell(row, sharesText(trade.shares));
      cell(row, money(trade.price));
      cell(row, money(trade.value));
      if (showFee) cell(row, money(trade.fee));
      cell(row, money(trade.cashAfter));
      var profit = cell(row, trade.profit === null ? "" : signedMoney(trade.profit) + " (" + pct(trade.profitPct, 1) + ")");
      if (trade.profit !== null) profit.className = "num pl " + (trade.profit >= 0 ? "up" : "down");
      cell(row, trade.daysHeld === null ? "" : String(trade.daysHeld));
    });
    wrap.appendChild(table);
  }

  function renderCompare() {
    var wrap = $("compare-wrap");
    clear(wrap);
    var table = el("table");
    headerRow(table, ["Strategy", "Total return", "Against buy and hold", "Deepest drawdown", "Trades", "Winning trades", "Time in market", ""]);
    var body = table.createTBody();
    var m = result.metrics;

    var holdRow = body.insertRow();
    cell(holdRow, "Buy and hold", "left");
    cell(holdRow, pct(m.holdReturnPct));
    cell(holdRow, "");
    cell(holdRow, m.holdDrawdown.pct.toFixed(1) + "%");
    cell(holdRow, "1");
    cell(holdRow, "");
    cell(holdRow, "100%");
    cell(holdRow, "", "left");

    var record = currentRecord();
    E.STRATEGIES.forEach(function (strategy) {
      var row = body.insertRow();
      var selected = strategy.key === state.strategy;
      var outcome = selected ? result : E.simulate(record, configFor(strategy.key));
      var label = strategy.label(state.params[strategy.key]);
      if (selected) row.className = "selected";
      cell(row, label, "left");
      if (!outcome.ok) {
        var problem = cell(row, outcome.error, "left empty");
        problem.colSpan = 6;
        problem.style.whiteSpace = "normal";
      } else {
        var o = outcome.metrics;
        var gap = o.returnPct - o.holdReturnPct;
        cell(row, pct(o.returnPct));
        cell(row, (gap >= 0 ? "+" : "-") + Math.abs(gap).toFixed(2) + " pts");
        cell(row, o.drawdown.pct.toFixed(1) + "%");
        cell(row, String(o.trades));
        cell(row, o.closedTrades ? o.wins + " of " + o.closedTrades : "none");
        cell(row, plainPct(o.timeInMarketPct));
      }
      var action = cell(row, "", "left");
      if (selected) {
        action.appendChild(el("span", "chip", "SHOWN"));
      } else {
        var button = el("button", "btn small", "Show");
        button.type = "button";
        button.id = "show-" + strategy.key;
        button.setAttribute("aria-label", "Show " + strategy.name);
        button.addEventListener("click", function () {
          state.strategy = strategy.key;
          $("strategy").value = strategy.key;
          buildParams();
          scheduleRun();
        });
        action.appendChild(button);
      }
    });
    wrap.appendChild(table);
  }

  // The table twin of the charts. Built only when opened: it can be long.
  function renderDaily() {
    var wrap = $("daily-wrap");
    clear(wrap);
    var bars = result.bars;
    var run = result.run;
    var lines = result.overlays.concat(result.panel ? result.panel.series : []);
    var table = el("table");
    var names = ["Date", "Close"];
    lines.forEach(function (line) {
      names.push(line.name);
    });
    names.push("Signal", "Shares", "Cash", "Portfolio value", "Buy and hold value", "Drawdown");
    headerRow(table, names);
    var body = table.createTBody();
    var fragment = document.createDocumentFragment();
    for (var i = bars.dates.length - 1; i >= 0; i--) {
      var row = document.createElement("tr");
      cell(row, E.dayToISO(bars.dates[i]), "date");
      cell(row, bars.close[i].toFixed(2));
      for (var k = 0; k < lines.length; k++) cell(row, lines[k].values[i] === null ? "" : lines[k].values[i].toFixed(2));
      cell(row, result.signals[i] === "HOLD" ? "" : result.signals[i], "left");
      cell(row, sharesText(run.sharesByDay[i]));
      cell(row, money(run.cashByDay[i]));
      cell(row, money(run.equity[i]));
      cell(row, money(result.hold.equity[i]));
      cell(row, result.drawdown[i].toFixed(1) + "%");
      fragment.appendChild(row);
    }
    body.appendChild(fragment);
    wrap.appendChild(table);
  }

  // ---------------------------------------------------------------- start --

  function start(data) {
    records = data;
    state = loadState();
    if (!records.some(function (record) { return record.ticker === state.ticker; })) state.ticker = records[0].ticker;
    applyPreset();

    charts.price = Chart($("price-chart"), "Price and signals chart");
    charts.indicator = Chart($("indicator-chart"), "Indicator chart");
    charts.equity = Chart($("equity-chart"), "Portfolio value chart");
    charts.drawdown = Chart($("drawdown-chart"), "Drawdown chart");

    buildStockList();
    buildStrategyList();
    buildParams();
    syncControls();
    wireControls();

    var first = records[0];
    $("data-note").textContent =
      "Daily prices for " +
      records.length +
      " stocks and funds from Yahoo Finance, adjusted for splits and dividends, downloaded on " +
      longDate(E.isoToDay(first.downloaded)) +
      " with the bot's data_loader.py. Prices after that date are not included.";

    run();

    // Redraw the charts when the page width changes.
    var lastWidth = window.innerWidth;
    window.addEventListener("resize", function () {
      if (window.innerWidth === lastWidth || !result) return;
      lastWidth = window.innerWidth;
      requestAnimationFrame(renderCharts);
    });
  }

  function fail(message) {
    $("stamp").textContent = "";
    var box = $("run-error");
    box.textContent = message;
    box.hidden = false;
  }

  fetch("prices.json")
    .then(function (response) {
      if (!response.ok) throw new Error("missing");
      return response.json();
    })
    .then(function (data) {
      if (!Array.isArray(data) || !data.length) throw new Error("empty");
      return data;
    })
    .catch(function () {
      fail("The price data could not be loaded. If you are running this from the project, start it with: python -m src.web_app");
      return null;
    })
    .then(function (data) {
      if (data) start(data);
    });
})();
