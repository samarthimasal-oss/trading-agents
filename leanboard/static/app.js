/* The Lean Ledger — read-only observatory client (vanilla JS, no build step). */
(function () {
  "use strict";

  const REFRESH_MS = 5000;
  const state = {
    board: null,
    selected: null,
    view: null,
    viewSymbol: null,
    views: Object.create(null),
    loadingBoard: false,
    loadingView: false,
    viewSeq: 0,
    lastBoardAt: 0,
    lastError: null,
  };

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function finite(value) {
    if (value === null || value === undefined || typeof value === "boolean") {
      return null;
    }
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function clamp(value, low, high) {
    return Math.min(high, Math.max(low, value));
  }

  function fmtNum(value, digits) {
    const number = finite(value);
    if (number === null) return "—";
    return number.toFixed(digits === undefined ? 2 : digits);
  }

  function fmtSigned(value, digits) {
    const number = finite(value);
    if (number === null) return "—";
    const text = number.toFixed(digits === undefined ? 2 : digits);
    return (number > 0 ? "+" : "") + text;
  }

  function fmtPrice(value, digits) {
    const number = finite(value);
    if (number === null) return "—";
    const places = Number.isInteger(digits) && digits >= 0 && digits <= 8 ? digits : 2;
    return number.toFixed(places);
  }

  function currencyOf(board) {
    const code = board && board.account && board.account.currency;
    return typeof code === "string" && code.length === 3 ? code : "USD";
  }

  function fmtMoney(value, currency) {
    const number = finite(value);
    if (number === null) return "—";
    try {
      return new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: currency || "USD",
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }).format(number);
    } catch (err) {
      return number.toFixed(2);
    }
  }

  function fmtSignedMoney(value, currency) {
    const number = finite(value);
    if (number === null) return "—";
    if (number > 0) return "+" + fmtMoney(number, currency);
    return fmtMoney(number, currency);
  }

  function fmtTime(ts) {
    const number = finite(ts);
    if (number === null || number <= 0) return "—";
    const date = new Date(number * 1000);
    if (Number.isNaN(date.getTime())) return "—";
    return date.toISOString().slice(0, 19).replace("T", " ") + " UTC";
  }

  function fmtShortTime(ts) {
    const number = finite(ts);
    if (number === null || number <= 0) return "—";
    const date = new Date(number * 1000);
    if (Number.isNaN(date.getTime())) return "—";
    return date.toISOString().slice(11, 16);
  }

  function fmtAge(seconds) {
    const number = finite(seconds);
    if (number === null) return "—";
    if (number < 1) return "<1s";
    if (number < 60) return Math.floor(number) + "s";
    if (number < 3600) return Math.floor(number / 60) + "m";
    return Math.floor(number / 3600) + "h";
  }

  function dirWord(direction) {
    const d = finite(direction);
    if (d === null || d === 0) return "FLAT";
    return d > 0 ? "LONG" : "SHORT";
  }

  function dirClass(direction) {
    const d = finite(direction);
    if (d === null || d === 0) return "flat";
    return d > 0 ? "long" : "short";
  }

  function decisionClass(view) {
    if (!view || !view.available) return "error";
    const decision = view.decision || {};
    if (decision.state === "blocked") return "blocked";
    if (decision.state === "none") return "none";
    if (decision.state === "signal") {
      const dir = view.consensus ? view.consensus.direction : 0;
      return dir > 0 ? "long" : dir < 0 ? "short" : "none";
    }
    return "waiting";
  }

  function digitsFor(symbol) {
    const board = state.board;
    if (board && Array.isArray(board.symbols)) {
      const row = board.symbols.find((item) => item.symbol === symbol);
      if (row && Number.isInteger(row.digits)) return row.digits;
    }
    const view = state.views[symbol];
    if (view && Number.isInteger(view.digits)) return view.digits;
    return 2;
  }

  function progress(value, max, label) {
    const m = finite(max) || 100;
    const v = clamp(finite(value) || 0, 0, m);
    return (
      '<progress max="' + m + '" value="' + v + '" aria-label="' +
      esc(label || "progress") + '">' + v + "%</progress>"
    );
  }

  function renderBanner() {
    const banner = $("banner");
    if (!state.lastError) {
      banner.hidden = true;
      banner.textContent = "";
      return;
    }
    banner.hidden = false;
    banner.textContent =
      "API warning · " + state.lastError +
      ". Last good snapshot stays on screen; press Refresh now to retry.";
  }

  // --------------------------------------------------------------- ticker

  function tickerCell(label, value, note, cls) {
    return (
      '<div class="ticker-cell">' +
      '<span class="ticker-label">' + esc(label) + "</span>" +
      '<strong class="ticker-value ' + (cls || "") + '">' + esc(value) + "</strong>" +
      '<span class="ticker-note">' + esc(note) + "</span>" +
      "</div>"
    );
  }

  function renderTicker(board) {
    const account = board.account || {};
    const risk = board.risk || {};
    const runner = board.runner || {};
    const bridge = board.bridge || {};
    const trial = board.trial || {};
    const limits = risk.limits || {};
    const guardian = risk.guardian || {};
    const governor = risk.governor || {};
    const currency = currencyOf(board);
    const positions = board.positions || {};
    const posCount = positions.available && Array.isArray(positions.rows)
      ? positions.rows.length
      : finite(risk.open_positions);
    const pnl = finite(risk.daily_pnl);
    const pnlClass = pnl === null ? "" : pnl > 0 ? "is-good" : pnl < 0 ? "is-bad" : "";
    const limitUsd = finite(risk.daily_loss_limit_usd);

    const mode = String(runner.mode || "unknown");
    const modeUpper = mode.toUpperCase();
    const modeClass = /live/i.test(mode) ? "is-bad"
      : /run|dry/i.test(mode) ? "is-good"
        : mode === "stopped" ? "is-warn" : "";
    const modeNote = runner.pid ? "pid " + runner.pid + (runner.stale ? " · stale" : "")
      : runner.stale ? "stale pid file" : "dashboard never starts it";

    const bridgeUp = Boolean(bridge.listening);
    const bridgeNote = bridge.host && bridge.port
      ? bridge.host + ":" + bridge.port + (bridge.detail ? " · " + bridge.detail : "")
      : "EA bridge state unknown";

    let trialValue = "UNKNOWN";
    let trialNote = trial.reason || "trial status unavailable";
    let trialClass = "is-warn";
    if (trial.available) {
      if (trial.decision === "pending" || trial.evaluation_open === false) {
        trialValue = "SEALED";
        const until = trial.earliest_evaluation_utc
          ? String(trial.earliest_evaluation_utc).slice(0, 10)
          : "cutoff";
        trialNote = "trial1 locked until " + until + " UTC";
        trialClass = "is-warn";
      } else {
        trialValue = String(trial.decision || "unknown").toUpperCase();
        trialNote = "decision recorded in trial registry";
        trialClass = "";
      }
    }

    const research = board.research || {};
    let researchValue = "UNKNOWN";
    let researchNote = research.reason || "research dossier unavailable";
    let researchClass = "is-warn";
    if (research.available) {
      const counts = research.trials || {};
      const passed = finite(counts.passed);
      const failed = finite(counts.failed);
      const pending = finite(counts.pending);
      const labRows = research.labs && Array.isArray(research.labs.rows)
        ? research.labs.rows
        : [];
      researchValue = passed === 0 ? "UNPROVEN" : String(research.verdict || "CHECK").toUpperCase();
      researchNote = (passed === null ? "—" : passed) + " passed · " +
        (failed === null ? "—" : failed) + " failed · " +
        (pending === null ? "—" : pending) + " sealed";
      if (labRows.length) {
        const labRejected = labRows.filter((lab) =>
          String(lab.status || "").toLowerCase() === "rejected").length;
        researchNote += labRejected === labRows.length
          ? " · " + String(labRows.length) + " lab tests rejected"
          : " · " + String(labRejected) + "/" + String(labRows.length) + " labs rejected";
      }
      researchClass = "is-warn";
    }

    const guardianBad = guardian.available !== true || Boolean(guardian.halted_day);
    const governorBad = governor.available !== true ||
      Boolean(governor.emergency) || Boolean(governor.locked_out);
    const safetyValue = risk.available === false ? "UNAVAILABLE"
      : governorBad || guardianBad ? "ATTENTION" : "CLEAR";
    const safetyClass = safetyValue === "CLEAR" ? "is-good"
      : safetyValue === "ATTENTION" ? "is-bad" : "is-warn";
    const drawdown = finite(risk.drawdown_from_peak_pct);
    const safetyNote = drawdown === null
      ? "risk snapshot unavailable"
      : "drawdown " + drawdown.toFixed(2) + "% from peak";

    $("ticker-rail").innerHTML = [
      tickerCell(
        "Equity",
        fmtMoney(account.equity, currency),
        account.available ? "balance " + fmtMoney(account.balance, currency) : (account.reason || "account unavailable"),
        account.available ? "" : "is-warn"
      ),
      tickerCell(
        "Daily P/L",
        fmtSignedMoney(pnl, currency),
        limitUsd === null ? "daily loss budget —" : "loss budget " + fmtMoney(limitUsd, currency),
        pnlClass
      ),
      tickerCell(
        "Open positions",
        posCount === null ? "—" : String(posCount),
        "cap " + (finite(limits.max_positions) === null ? "—" : String(limits.max_positions)) +
          " · same symbol " + (finite(limits.max_open_same_symbol) === null ? "—" : String(limits.max_open_same_symbol)),
        ""
      ),
      tickerCell("Runner", modeUpper, modeNote, modeClass),
      tickerCell(
        "EA bridge",
        bridgeUp ? "UP" : "DOWN",
        bridgeNote,
        bridgeUp ? "is-good" : "is-warn"
      ),
      tickerCell("Pending trial", trialValue, trialNote, trialClass),
      tickerCell("Edge evidence", researchValue, researchNote, researchClass),
      tickerCell("Safety core", safetyValue, safetyNote, safetyClass),
    ].join("");
  }

  // ---------------------------------------------------------- symbol rail

  function renderSymbolRail(board) {
    const container = $("symbol-buttons");
    const rows = Array.isArray(board.symbols) ? board.symbols : [];
    if (!rows.length) {
      container.innerHTML = '<span class="rail-loading">no symbols configured</span>';
      return;
    }
    container.innerHTML = rows.map((row) => {
      const symbol = String(row.symbol || "");
      const selected = symbol === state.selected;
      const digits = Number.isInteger(row.digits) ? row.digits : 2;
      const view = state.views[symbol];
      let bias = "QUOTE OK";
      if (view && view.available && view.decision) {
        bias = String(view.decision.label || "").toUpperCase();
      } else if (!row.available) {
        bias = "NO FEED";
      } else if (row.ok === false) {
        bias = "FEED BLOCKED";
      }
      return (
        '<button type="button" class="symbol-btn" data-symbol="' + esc(symbol) +
        '" aria-pressed="' + (selected ? "true" : "false") + '">' +
        '<span class="symbol-name">' + esc(symbol) + "</span>" +
        '<span class="mono">' + esc(fmtPrice(row.price, digits)) + "</span>" +
        '<span class="symbol-bias">' + esc(bias) + "</span>" +
        "</button>"
      );
    }).join("");
  }

  // ---------------------------------------------------------------- gauge

  function renderGauge(consensus) {
    const wrap = $("consensus-gauge");
    const c = consensus || {};
    const strength = finite(c.strength) || 0;
    const threshold = Math.abs(finite(c.threshold) || 0);
    const direction = finite(c.direction) || 0;
    const x0 = 20;
    const x1 = 620;
    const y = 44;
    const mid = (x0 + x1) / 2;
    const half = (x1 - x0) / 2;
    const map = (value) => mid + clamp(value, -1, 1) * half;
    const bandLeft = map(-threshold);
    const bandRight = map(threshold);
    const marker = map(strength);
    const markerClass = direction > 0 ? "is-long" : direction < 0 ? "is-short" : "is-flat";
    const ticks = [-1, -0.5, 0, 0.5, 1];
    const grid = ticks.map((tick) => {
      const x = map(tick);
      return '<line class="gauge-tick" x1="' + x.toFixed(1) + '" y1="' + (y - 9) +
        '" x2="' + x.toFixed(1) + '" y2="' + (y + 9) + '"></line>';
    }).join("");
    const labels =
      '<text class="gauge-label" x="' + x0 + '" y="74" text-anchor="start">SHORT −1</text>' +
      '<text class="gauge-label" x="' + mid + '" y="74" text-anchor="middle">FLAT 0</text>' +
      '<text class="gauge-label" x="' + x1 + '" y="74" text-anchor="end">LONG +1</text>' +
      '<text class="gauge-label" x="' + mid + '" y="12" text-anchor="middle">threshold ±' +
      threshold.toFixed(2) + "</text>";
    wrap.innerHTML =
      '<svg viewBox="0 0 640 86" role="img" aria-label="Consensus strength ' +
      esc(fmtSigned(strength, 3)) + " from short minus one to long plus one" + '">' +
      '<rect class="gauge-band" x="' + Math.min(bandLeft, bandRight).toFixed(1) +
      '" y="' + (y - 13) + '" width="' + Math.max(0, bandRight - bandLeft).toFixed(1) +
      '" height="26"></rect>' +
      '<line class="gauge-band-edge" x1="' + bandLeft.toFixed(1) + '" y1="' + (y - 13) +
      '" x2="' + bandLeft.toFixed(1) + '" y2="' + (y + 13) + '"></line>' +
      '<line class="gauge-band-edge" x1="' + bandRight.toFixed(1) + '" y1="' + (y - 13) +
      '" x2="' + bandRight.toFixed(1) + '" y2="' + (y + 13) + '"></line>' +
      '<line class="gauge-scale" x1="' + x0 + '" y1="' + y + '" x2="' + x1 + '" y2="' + y + '"></line>' +
      grid +
      '<line class="gauge-center" x1="' + mid + '" y1="' + (y - 17) + '" x2="' + mid +
      '" y2="' + (y + 17) + '"></line>' +
      '<line class="gauge-marker-line" x1="' + marker.toFixed(1) + '" y1="' + (y - 21) +
      '" x2="' + marker.toFixed(1) + '" y2="' + (y + 21) + '"></line>' +
      '<circle class="gauge-marker-dot ' + markerClass + '" cx="' + marker.toFixed(1) +
      '" cy="' + y + '" r="7"></circle>' +
      labels +
      "</svg>";
  }

  // ------------------------------------------------------ consensus quality

  function renderPersistence(persistence) {
    const p = persistence || {};
    if (!p.available) {
      return '<div class="persistence-strip">' +
        '<span class="eyebrow">Consensus persistence · recent closed bars</span>' +
        '<p class="geo-note">Persistence unavailable: ' +
        esc(p.reason || "no snapshot") + "</p></div>";
    }
    const history = Array.isArray(p.history) ? p.history : [];
    const ticks = history.map((value) => {
      const dir = finite(value) || 0;
      return '<span class="persistence-tick is-' + dirClass(dir) + '" title="' +
        esc(dirWord(dir)) + '"></span>';
    }).join("");
    const run = finite(p.current_run_bars) === null ? 0 : p.current_run_bars;
    const capped = Boolean(p.current_run_capped);
    const flips = finite(p.direction_flips) === null ? 0 : p.direction_flips;
    const flipRate = finite(p.direction_flip_rate_pct);
    const passRate = finite(p.pass_rate_pct);
    const flagLabels = {
      fresh_direction_flip: "fresh flip",
      frequent_direction_flips: "frequent flips",
      first_bar_of_consensus_run: "first bar of run",
      no_consensus_in_lookback: "no consensus in window",
      current_run_reached_scan_cap: "run at scan cap",
    };
    const flags = Array.isArray(p.flags) ? p.flags.map((flag) =>
      flagLabels[flag] || String(flag)).filter(Boolean) : [];
    const summary = dirWord(p.current_direction) + " run " + (capped ? "≥" : "") +
      run + " bar" + (run === 1 && !capped ? "" : "s") + " · " + flips + " flip" +
      (flips === 1 ? "" : "s") +
      (flipRate === null ? "" : " (" + fmtNum(flipRate, 1) + "%)") +
      (passRate === null ? "" : " · passed " + fmtNum(passRate, 0) + "%");
    return (
      '<div class="persistence-strip">' +
      '<div class="persistence-head"><span class="eyebrow">Consensus persistence · last ' +
      esc(String(p.lookback_bars || history.length)) + ' closed bars</span>' +
      '<span class="persistence-summary">' + esc(summary) + "</span></div>" +
      (ticks ? '<div class="persistence-ticks" role="img" aria-label="' +
        esc("Last " + history.length + " closed-bar consensus directions") +
        '">' + ticks + "</div>" : "") +
      (flags.length ? '<p class="geo-note">Flags: ' + esc(flags.join(" · ")) + "</p>" : "") +
      '<p class="geo-note">' +
      esc(p.caveat || "Recent-bar persistence only; not a forecast or edge evidence.") +
      "</p></div>"
    );
  }

  function renderConsensusQuality(quality, persistence) {
    const wrap = $("consensus-quality");
    const q = quality || {};
    if (!q.available) {
      wrap.className = "quality-strip";
      wrap.innerHTML = '<p class="empty-note">Structural diagnostics unavailable: ' +
        esc(q.reason || "no snapshot") + "</p>";
      return;
    }
    const severity = ["high", "medium", "low", "none"].indexOf(q.severity) >= 0
      ? q.severity
      : "none";
    wrap.className = "quality-strip is-" + severity;
    const active = finite(q.active_count) === null ? 0 : q.active_count;
    const flat = finite(q.flat_count) === null ? 0 : q.flat_count;
    const agree = finite(q.agree_count) === null ? 0 : q.agree_count;
    const oppose = finite(q.oppose_count) === null ? 0 : q.oppose_count;
    const gap = finite(q.confidence_gap);
    const clearers = Array.isArray(q.clearer_voices) && q.clearer_voices.length
      ? q.clearer_voices.join(", ")
      : "none";
    const metrics = [
      ["Active voices", active + " / " + (active + flat)],
      ["Agree · oppose", agree + " · " + oppose],
      ["Single voice clears", q.passed ? clearers : "not passed"],
      ["Blended − active conf", gap === null ? "—" : fmtSigned(gap, 2)],
    ];
    const caveats = Array.isArray(q.caveats)
      ? q.caveats.slice(0, 5).map((item) => "<li>" + esc(item) + "</li>").join("")
      : "";
    wrap.innerHTML =
      '<div class="quality-head"><span class="eyebrow">Consensus structure · descriptive only</span>' +
      '<span class="quality-badge is-' + esc(severity) + '">' +
      esc(q.label || "UNKNOWN") + "</span></div>" +
      '<div class="quality-metrics">' +
      metrics.map((pair) =>
        '<div class="quality-metric"><span>' + esc(pair[0]) + "</span><strong>" +
        esc(pair[1]) + "</strong></div>"
      ).join("") +
      "</div>" +
      (caveats ? '<ul class="quality-caveats">' + caveats + "</ul>" : "") +
      renderPersistence(persistence);
  }

  // --------------------------------------------------------------- chart

  function renderChart(view) {
    const wrap = $("chart-wrap");
    const rows = Array.isArray(view.candles) ? view.candles.filter((row) => {
      return row && finite(row.open) !== null && finite(row.high) !== null &&
        finite(row.low) !== null && finite(row.close) !== null && finite(row.time) !== null;
    }) : [];
    if (!view.available || !rows.length) {
      wrap.innerHTML = '<div class="chart-empty">' +
        esc(view.available ? "no closed candles available" : (view.reason || "candle data unavailable")) +
        "</div>";
      return;
    }
    const digits = Number.isInteger(view.digits) ? view.digits : 2;
    const W = 680;
    const H = 300;
    const L = 14;
    const R = 618;
    const T = 16;
    const B = 252;
    const axisX = 628;

    let min = Infinity;
    let max = -Infinity;
    rows.forEach((row) => {
      [row.low, row.high, row.ema_fast, row.ema_slow].forEach((value) => {
        const number = finite(value);
        if (number !== null) {
          if (number < min) min = number;
          if (number > max) max = number;
        }
      });
    });
    if (!Number.isFinite(min) || !Number.isFinite(max)) {
      wrap.innerHTML = '<div class="chart-empty">price range unavailable</div>';
      return;
    }
    const rawSpan = max - min;
    const span = rawSpan > 0 ? rawSpan : Math.max(Math.abs(max) * 0.001, 1);
    const pad = span * 0.06;
    min -= pad;
    max += pad;
    const y = (value) => B - ((value - min) / (max - min)) * (B - T);
    const slot = (R - L) / rows.length;
    const bodyW = Math.max(2, Math.min(8, slot * 0.58));
    const cx = (index) => L + (index + 0.5) * slot;

    const gridParts = [];
    for (let i = 0; i <= 4; i += 1) {
      const value = min + (max - min) * (i / 4);
      const gy = y(value);
      gridParts.push(
        '<line class="chart-grid" x1="' + L + '" y1="' + gy.toFixed(1) + '" x2="' + R +
        '" y2="' + gy.toFixed(1) + '"></line>' +
        '<text class="chart-axis-label" x="' + axisX + '" y="' + (gy + 3).toFixed(1) + '">' +
        esc(fmtPrice(value, digits)) + "</text>"
      );
    }

    const candleParts = rows.map((row, index) => {
      const x = cx(index);
      const open = finite(row.open);
      const close = finite(row.close);
      const high = finite(row.high);
      const low = finite(row.low);
      const up = close >= open;
      const top = y(Math.max(open, close));
      const bottom = y(Math.min(open, close));
      const height = Math.max(1, bottom - top);
      return (
        '<line class="' + (up ? "candle-wick-up" : "candle-wick-down") + '" x1="' + x.toFixed(2) +
        '" y1="' + y(high).toFixed(2) + '" x2="' + x.toFixed(2) + '" y2="' + y(low).toFixed(2) + '"></line>' +
        '<rect class="' + (up ? "candle-up" : "candle-down") + '" x="' + (x - bodyW / 2).toFixed(2) +
        '" y="' + top.toFixed(2) + '" width="' + bodyW.toFixed(2) +
        '" height="' + height.toFixed(2) + '"></rect>'
      );
    }).join("");

    function emaPoints(key) {
      const points = [];
      rows.forEach((row, index) => {
        const value = finite(row[key]);
        if (value !== null) points.push(cx(index).toFixed(1) + "," + y(value).toFixed(1));
      });
      return points.join(" ");
    }
    const fastPoints = emaPoints("ema_fast");
    const slowPoints = emaPoints("ema_slow");

    const xIndexes = [0, Math.floor((rows.length - 1) / 3), Math.floor(2 * (rows.length - 1) / 3), rows.length - 1];
    const xLabels = Array.from(new Set(xIndexes)).map((index) => {
      const anchor = index === 0 ? "start" : index === rows.length - 1 ? "end" : "middle";
      return '<text class="chart-x-label" x="' + cx(index).toFixed(1) + '" y="' + (H - 14) +
        '" text-anchor="' + anchor + '">' + esc(fmtShortTime(rows[index].time)) + " UTC</text>";
    }).join("");

    const last = rows[rows.length - 1];
    const lastClose = finite(last.close);
    const lastY = y(lastClose);
    const lastLine =
      '<line class="chart-last-line" x1="' + L + '" y1="' + lastY.toFixed(1) +
      '" x2="' + R + '" y2="' + lastY.toFixed(1) + '"></line>';

    const symbol = view.symbol || "";
    const timeframe = view.timeframe || "";
    wrap.innerHTML =
      '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' +
      esc(symbol + " " + timeframe + " candlestick chart of " + rows.length +
        " closed bars, last close " + fmtPrice(lastClose, digits)) + '">' +
      gridParts.join("") +
      '<polyline class="ema-slow" points="' + slowPoints + '"></polyline>' +
      '<polyline class="ema-fast" points="' + fastPoints + '"></polyline>' +
      candleParts +
      lastLine +
      xLabels +
      "</svg>";
  }

  // ---------------------------------------------------------------- views

  function renderViewLoading(symbol) {
    $("desk-symbol").textContent = symbol || "—";
    $("desk-sub").textContent = "reading closed bars…";
    const stamp = $("verdict-stamp");
    stamp.className = "verdict-stamp state-waiting";
    stamp.textContent = "READING";
    $("feed-warning").hidden = true;
    $("consensus-strength").textContent = "—";
    $("consensus-gauge").innerHTML = '<div class="gauge-placeholder"></div>';
    $("verdict-title").className = "verdict-title";
    $("verdict-title").textContent = "Reading closed bars…";
    $("verdict-reason").textContent =
      "Computing the five voices for " + (symbol || "this symbol") +
      " with the runner's agents.quant math.";
    $("tally-long").textContent = "0";
    $("tally-short").textContent = "0";
    $("tally-flat").textContent = "0";
    $("consensus-confidence").value = 0;
    $("consensus-confidence-text").textContent = "—";
    $("consensus-quality").className = "quality-strip";
    $("consensus-quality").innerHTML =
      '<p class="empty-note">Structural and persistence diagnostics load with the closed-bar snapshot.</p>';
    $("voices-grid").innerHTML =
      '<div class="voice-skeleton"></div><div class="voice-skeleton"></div>' +
      '<div class="voice-skeleton"></div><div class="voice-skeleton"></div>' +
      '<div class="voice-skeleton"></div>';
    $("chart-symbol-timeframe").textContent = (symbol || "—") + " · loading";
    $("feed-badge").className = "feed-badge";
    $("feed-badge").textContent = "WAITING";
    $("chart-wrap").innerHTML = '<div class="chart-empty">Reading closed candles…</div>';
    $("geometry-block").innerHTML = '<p class="empty-note">Calculating ATR geometry…</p>';
    $("kronos-block").innerHTML = '<p class="empty-note">Waiting for forecast telemetry…</p>';
    $("runner-board").innerHTML = '<p class="empty-note">Waiting for the runner board…</p>';
    $("desk-source").textContent = "Closed-bar recompute using agents.quant · no order entry";
    $("desk-bars").textContent = "";
  }

  function renderViewError(symbol, message) {
    $("desk-symbol").textContent = symbol || "—";
    $("desk-sub").textContent = "snapshot unavailable";
    const stamp = $("verdict-stamp");
    stamp.className = "verdict-stamp state-error";
    stamp.textContent = "NO DATA";
    $("feed-warning").hidden = true;
    $("consensus-strength").textContent = "—";
    $("consensus-gauge").innerHTML = '<div class="gauge-placeholder"></div>';
    $("verdict-title").className = "verdict-title";
    $("verdict-title").textContent = "Five-voice snapshot unavailable";
    $("verdict-reason").textContent = message || "the candle read failed";
    $("tally-long").textContent = "—";
    $("tally-short").textContent = "—";
    $("tally-flat").textContent = "—";
    $("consensus-confidence").value = 0;
    $("consensus-confidence-text").textContent = "—";
    $("consensus-quality").className = "quality-strip";
    $("consensus-quality").innerHTML =
      '<p class="empty-note">Structural and persistence diagnostics unavailable; no fallback numbers are shown.</p>';
    $("voices-grid").innerHTML =
      '<div class="empty-state empty-state--wide"><strong>No invented voices</strong>' +
      esc(message || "The read-only feed did not answer.") + "</div>";
    $("chart-symbol-timeframe").textContent = (symbol || "—") + " · unavailable";
    $("feed-badge").className = "feed-badge is-bad";
    $("feed-badge").textContent = "NO FEED";
    $("chart-wrap").innerHTML = '<div class="chart-empty">Candle data unavailable.</div>';
    $("geometry-block").innerHTML = '<p class="empty-note">ATR geometry unavailable.</p>';
    $("kronos-block").innerHTML = '<p class="empty-note">Forecast telemetry unavailable.</p>';
    $("runner-board").innerHTML = '<p class="empty-note">Runner board unavailable.</p>';
    $("desk-source").textContent = "Read-only snapshot failed; no fallback numbers are shown.";
    $("desk-bars").textContent = "";
  }

  function renderVoiceCards(voices) {
    return voices.map((voice) => {
      const dir = finite(voice.direction) || 0;
      const cls = dirClass(dir);
      const glyph = dir > 0 ? "↗" : dir < 0 ? "↘" : "—";
      const confidence = finite(voice.confidence_pct) || 0;
      const contribution = finite(voice.contribution);
      const contribClass = contribution === null ? ""
        : contribution > 0 ? "is-long" : contribution < 0 ? "is-short" : "";
      return (
        '<article class="voice-card is-' + cls + '">' +
        '<div class="voice-top"><span class="voice-ordinal">' + esc(voice.ordinal) +
        '</span><span class="voice-weight">w ' + esc(fmtNum(voice.weight, 2)) + "</span></div>" +
        '<div class="voice-glyph" aria-hidden="true">' + glyph + "</div>" +
        '<h3 class="voice-name">' + esc(voice.label) + "</h3>" +
        '<p class="voice-rule">' + esc(voice.rule) + "</p>" +
        '<span class="voice-direction">' + esc(voice.direction_label) + "</span>" +
        '<div class="voice-conf"><span>confidence ' + esc(fmtNum(confidence, 0)) + "%</span>" +
        progress(confidence, 100, (voice.label || "voice") + " confidence") + "</div>" +
        '<span class="voice-contrib ' + contribClass + '">contribution ' +
        esc(fmtSigned(contribution, 3)) + "</span>" +
        '<p class="voice-reason">' + esc(voice.reason || "no reason supplied") + "</p>" +
        "</article>"
      );
    }).join("");
  }

  function renderGeometry(view, board) {
    const block = $("geometry-block");
    const geo = view.geometry || {};
    const digits = Number.isInteger(view.digits) ? view.digits : 2;
    if (!geo.available) {
      block.innerHTML = '<p class="empty-note">' + esc(geo.reason || "no directional geometry") + "</p>";
      return;
    }
    const engine = (board && board.engine) || {};
    const slMult = fmtNum(engine.atr_sl_mult, 2);
    const tpMult = fmtNum(engine.atr_tp_mult, 2);
    const hurdle = view.cost_hurdle || {};
    const hurdleRows = hurdle.available
      ? '<div class="geo-row"><span class="label">Spread / stop distance</span><span class="value">' +
        esc(fmtNum(hurdle.spread_to_stop_pct, 2)) + "%</span></div>" +
        '<div class="geo-row"><span class="label">Spread / target distance</span><span class="value">' +
        esc(fmtNum(hurdle.spread_to_target_pct, 2)) + "%</span></div>"
      : "";
    const hurdleNote = hurdle.available
      ? " Quote-spread hurdle uses the current spread only; excludes commission, slippage, swap and exit-side costs."
      : (hurdle.reason ? " Quote-spread hurdle unavailable: " + hurdle.reason + "." : "");
    block.innerHTML =
      '<div class="geo-row"><span class="label">Bias</span><span class="value">' +
      esc(dirWord(geo.direction)) + "</span></div>" +
      '<div class="geo-row"><span class="label">Reference · closed close</span><span class="value">' +
      esc(fmtPrice(geo.reference, digits)) + "</span></div>" +
      '<div class="geo-row"><span class="label">Stop · ' + esc(slMult) + "× ATR</span><span class=\"value\">" +
      esc(fmtPrice(geo.stop, digits)) + " <span class=\"mono\">(−" +
      esc(fmtPrice(geo.stop_distance, digits)) + ")</span></span></div>" +
      '<div class="geo-row"><span class="label">Target · ' + esc(tpMult) + "× ATR</span><span class=\"value\">" +
      esc(fmtPrice(geo.target, digits)) + " <span class=\"mono\">(+" +
      esc(fmtPrice(geo.target_distance, digits)) + ")</span></span></div>" +
      '<div class="geo-row"><span class="label">Reward / risk</span><span class="value">' +
      esc(fmtNum(geo.rr, 2)) + " : 1</span></div>" +
      hurdleRows +
      '<p class="geo-note">ATR geometry only. Actual entry, size and broker SL/TP are decided by the runner and its risk gate.' +
      esc(hurdleNote) + "</p>";
  }

  function renderKronos(view) {
    const block = $("kronos-block");
    const k = view.kronos || {};
    if (!k.available) {
      block.innerHTML = '<p class="empty-note">' +
        esc(k.reason || "no Kronos telemetry available") + "</p>";
      return;
    }
    const agreement = finite(k.agreement);
    block.innerHTML =
      '<div class="kv-row"><span class="label">Direction</span><span class="value">' +
      esc(dirWord(k.direction)) + "</span></div>" +
      '<div class="kv-row"><span class="label">Agreement</span><span class="value">' +
      esc(agreement === null ? "—" : (agreement * 100).toFixed(0) + "%") + "</span></div>" +
      '<div class="kv-row"><span class="label">Ensemble runs</span><span class="value">' +
      esc(k.runs === null || k.runs === undefined ? "—" : k.runs) + "</span></div>" +
      (k.summary ? '<p class="geo-note">' + esc(k.summary) + "</p>" : "") +
      '<p class="geo-note">Display and scorecard telemetry only — never votes in consensus.</p>';
  }

  function renderRunnerBoard(view) {
    const block = $("runner-board");
    const board = view.runner_board || {};
    if (!board.available) {
      block.innerHTML = '<p class="empty-note">' + esc(board.reason || "runner board unavailable") +
        ". Start the branch runner to populate state/live.json.</p>";
      return;
    }
    const row = board.row || {};
    const age = finite(board.age_seconds);
    const fresh = board.stale ? "STALE" : "FRESH";
    const pillClass = board.stale ? "is-warn" : "is-good";
    const modeClass = /live/i.test(String(board.mode || "")) ? "is-bad" : "is-good";
    const agentNames = Object.keys(row.agents || {});
    const agentChips = agentNames.length
      ? agentNames.map((name) => {
        const dir = finite(row.agents[name]) || 0;
        return '<span class="runner-pill ' + (dir > 0 ? "is-good" : dir < 0 ? "is-bad" : "is-warn") +
          '">' + esc(name) + " " + esc(dirWord(dir)) + "</span>";
      }).join("")
      : "";
    block.innerHTML =
      '<p><span class="runner-pill ' + pillClass + '">' + fresh + "</span>" +
      '<span class="runner-pill ' + modeClass + '">' + esc(String(board.mode || "unknown")) +
      "</span>" + (age === null ? "" : '<span class="mono">age ' + esc(fmtAge(age)) + "</span>") +
      "</p>" +
      '<div class="kv-row"><span class="label">Runner consensus</span><span class="value">' +
      esc(dirWord(row.direction)) + " · str " + esc(fmtSigned(row.strength, 3)) +
      " · conf " + esc(fmtNum(row.confidence, 3)) + "</span></div>" +
      '<div class="kv-row"><span class="label">Last action</span><span class="value">' +
      esc(row.action || "—") + "</span></div>" +
      '<div class="kv-row"><span class="label">Why</span><span class="value">' +
      esc(row.why || "—") + "</span></div>" +
      (agentChips ? '<div class="vote-tally">' + agentChips + "</div>" : "") +
      (board.warning ? '<p class="geo-note">' + esc(board.warning) + "</p>" : "") +
      '<p class="geo-note">Written by the runner each poll; the live five-voice panel above is recomputed independently.</p>';
  }

  function renderView(symbol, view) {
    const board = state.board || {};
    $("desk-symbol").textContent = symbol;
    const timeframe = view.timeframe || (board.meta && board.meta.timeframe) || "—";

    if (!view.available) {
      renderViewError(symbol, view.reason || "the five-voice snapshot is unavailable");
      if (view.quote_error) {
        $("verdict-reason").textContent += " (" + view.quote_error + ")";
      }
      renderRunnerBoard(view);
      renderKronos(view);
      return;
    }

    const decision = view.decision || {};
    const consensus = view.consensus || {};
    const feed = view.feed || {};
    const indicators = view.indicators || {};
    const digits = Number.isInteger(view.digits) ? view.digits : 2;
    const cls = decisionClass(view);

    $("desk-sub").textContent = timeframe + " · last closed " + fmtShortTime(view.last_closed_ts) + " UTC";
    const stamp = $("verdict-stamp");
    stamp.className = "verdict-stamp state-" + cls;
    stamp.textContent = String(decision.label || "UNKNOWN");

    const warning = $("feed-warning");
    if (!feed.ok) {
      warning.hidden = false;
      warning.textContent = "Feed quarantined · " + (feed.reason || "quote rejected") +
        " · the runner would skip new risk on this symbol.";
    } else {
      warning.hidden = true;
      warning.textContent = "";
    }

    const feedBadge = $("feed-badge");
    if (feed.ok) {
      feedBadge.className = "feed-badge is-good";
      feedBadge.textContent = "FEED CLEAN · " +
        fmtNum(feed.spread_points, 1) + " / " +
        (finite(feed.limit_points) === null ? "—" : fmtNum(feed.limit_points, 1)) + " PTS";
    } else {
      feedBadge.className = "feed-badge is-bad";
      feedBadge.textContent = "FEED QUARANTINED";
    }

    $("consensus-strength").textContent = fmtSigned(consensus.strength, 3);
    renderGauge(consensus);

    const title = $("verdict-title");
    title.className = "verdict-title is-" + cls;
    title.textContent = String(decision.label || "UNKNOWN");
    $("verdict-reason").textContent = decision.reason || "";

    const tally = view.tally || {};
    $("tally-long").textContent = String(finite(tally.long) === null ? 0 : tally.long);
    $("tally-short").textContent = String(finite(tally.short) === null ? 0 : tally.short);
    $("tally-flat").textContent = String(finite(tally.flat) === null ? 0 : tally.flat);
    $("consensus-confidence").value = clamp(finite(consensus.confidence_pct) || 0, 0, 100);
    $("consensus-confidence-text").textContent = fmtNum(consensus.confidence_pct, 1) + "%";
    renderConsensusQuality(view.consensus_quality, view.consensus_persistence);

    const voices = Array.isArray(view.voices) ? view.voices : [];
    $("voices-grid").innerHTML = voices.length
      ? renderVoiceCards(voices)
      : '<div class="empty-state empty-state--wide"><strong>No voices</strong>No agent signals were returned.</div>';

    $("chart-symbol-timeframe").textContent = symbol + " · " + timeframe;
    renderChart(view);
    renderGeometry(view, board);
    renderKronos(view);
    renderRunnerBoard(view);

    $("desk-source").textContent =
      "Read-only recompute with agents.quant on " + String(view.bars_closed || "—") +
      " closed " + timeframe + " bars · close " + fmtPrice(indicators.close, digits) +
      " · ATR " + fmtPrice(indicators.atr, digits);
    $("desk-bars").textContent =
      "forming bar " + fmtShortTime(view.forming_ts) + " UTC excluded · strength " +
      fmtSigned(consensus.strength, 3) + " · threshold ±" + fmtNum(consensus.threshold, 2);
  }

  // ----------------------------------------------------- positions / safety

  function renderPositions(board) {
    const body = $("positions-body");
    const chip = $("positions-count");
    const positions = board.positions || {};
    const currency = currencyOf(board);
    if (!positions.available) {
      chip.className = "panel-chip is-bad";
      chip.textContent = "UNAVAILABLE";
      body.innerHTML = '<div class="empty-state"><strong>Positions unavailable</strong>' +
        esc(positions.reason || "broker read failed") + "</div>";
      return;
    }
    const rows = Array.isArray(positions.rows) ? positions.rows : [];
    chip.className = "panel-chip" + (rows.length ? " is-warn" : " is-good");
    chip.textContent = rows.length + " open";
    if (!rows.length) {
      body.innerHTML = '<div class="empty-state"><strong>Flat</strong>' +
        "No open positions for this branch magic in the broker snapshot.</div>";
      return;
    }
    const tableRows = rows.map((row) => {
      const side = String(row.side || "unknown").toLowerCase();
      const sideClass = side === "buy" || side === "sell" ? side : "unknown";
      const digits = digitsFor(row.symbol);
      const profit = finite(row.profit);
      const profitClass = profit === null ? "" : profit > 0 ? "is-good" : profit < 0 ? "is-bad" : "";
      const sl = finite(row.sl);
      const tp = finite(row.tp);
      return (
        "<tr>" +
        '<td class="num">' + esc(row.ticket) + "</td>" +
        "<td><strong>" + esc(row.symbol) + "</strong></td>" +
        '<td><span class="side-tag ' + sideClass + '">' + esc(side) + "</span></td>" +
        '<td class="num">' + esc(fmtNum(row.volume, 2)) + "</td>" +
        '<td class="num">' + esc(fmtPrice(row.price_open, digits)) + "</td>" +
        '<td class="num">' + esc(fmtPrice(row.price_current, digits)) + "</td>" +
        '<td class="num">' + esc(sl && sl !== 0 ? fmtPrice(sl, digits) : "—") + "</td>" +
        '<td class="num">' + esc(tp && tp !== 0 ? fmtPrice(tp, digits) : "—") + "</td>" +
        '<td class="num ' + profitClass + '">' + esc(fmtSignedMoney(profit, currency)) + "</td>" +
        "</tr>"
      );
    }).join("");
    body.innerHTML =
      '<table class="ledger-table"><thead><tr>' +
      "<th>Ticket</th><th>Symbol</th><th>Side</th><th class=\"num\">Vol</th>" +
      "<th class=\"num\">Open</th><th class=\"num\">Current</th><th class=\"num\">SL</th>" +
      "<th class=\"num\">TP</th><th class=\"num\">P/L</th>" +
      "</tr></thead><tbody>" + tableRows + "</tbody></table>";
  }

  function renderSafety(board) {
    const body = $("safety-body");
    const stamp = $("safety-stamp");
    const risk = board.risk || {};
    const limits = risk.limits || {};
    const guardian = risk.guardian || {};
    const governor = risk.governor || {};
    const currency = currencyOf(board);
    if (!risk.available) {
      stamp.className = "panel-chip is-bad";
      stamp.textContent = "UNAVAILABLE";
      body.innerHTML = '<div class="empty-state"><strong>Risk snapshot unavailable</strong>' +
        esc(risk.reason || "the risk service did not answer") + "</div>";
      return;
    }
    const guardianAvailable = guardian.available === true;
    const guardianHalted = Boolean(guardian.halted_day);
    let guardianLabel = "CLEAR";
    let guardianClass = "is-good";
    let guardianNote = "day " + (guardian.day || risk.day || "—");
    if (!guardianAvailable) {
      guardianLabel = "UNAVAILABLE";
      guardianClass = "is-warn";
      guardianNote = guardian.reason || "guardian state not written yet";
    } else if (guardianHalted) {
      guardianLabel = "HALTED";
      guardianClass = "is-bad";
      guardianNote = "halted " + (guardian.halted_day || "—") +
        (guardian.halt_reason ? " · " + guardian.halt_reason : "");
    }

    const governorAvailable = governor.available === true;
    const governorEmergency = Boolean(governor.emergency);
    const governorLocked = Boolean(governor.locked_out);
    let governorLabel = "CLEAR";
    let governorClass = "is-good";
    let governorNote = "loss streak " + (finite(governor.loss_streak) === null ? "—" : governor.loss_streak) +
      " · trades today " + (finite(governor.trades_today) === null ? "—" : governor.trades_today);
    if (!governorAvailable) {
      governorLabel = "UNAVAILABLE";
      governorClass = "is-warn";
      governorNote = governor.error || "governor state unreadable";
    } else if (governorEmergency) {
      governorLabel = "EMERGENCY";
      governorClass = "is-bad";
      governorNote = governor.emergency_reason || "operator emergency stop requested";
    } else if (governorLocked) {
      governorLabel = "LOCKED OUT";
      governorClass = "is-bad";
      governorNote = "until " + fmtTime(governor.lockout_until);
    }

    const safetyIssue = !guardianAvailable || guardianHalted || !governorAvailable ||
      governorEmergency || governorLocked;
    stamp.className = "panel-chip " + (safetyIssue ? "is-bad" : "is-good");
    stamp.textContent = safetyIssue ? "ATTENTION" : "CLEAR";

    const pnl = finite(risk.daily_pnl);
    const limitUsd = finite(risk.daily_loss_limit_usd);
    let usedPct = 0;
    if (limitUsd !== null && limitUsd > 0 && pnl !== null && pnl < 0) {
      usedPct = clamp((Math.abs(pnl) / limitUsd) * 100, 0, 100);
    }
    const drawdown = finite(risk.drawdown_from_peak_pct);
    const peak = finite(risk.peak_equity);

    const limitRows = [
      ["Profile", limits.profile || "—"],
      ["Risk per trade", finite(limits.risk_percent_per_trade) === null
        ? "—" : fmtNum(limits.risk_percent_per_trade, 2) + "%"],
      ["Fixed lot", finite(limits.fixed_lot) && finite(limits.fixed_lot) > 0
        ? fmtNum(limits.fixed_lot, 2) : "risk-based"],
      ["Max positions", finite(limits.max_positions) === null ? "—" : String(limits.max_positions)],
      ["Max same symbol", finite(limits.max_open_same_symbol) === null ? "—" : String(limits.max_open_same_symbol)],
      ["Max notional leverage", finite(limits.max_notional_leverage_per_position) === null
        ? "—" : fmtNum(limits.max_notional_leverage_per_position, 2) + "×"],
      ["Max spread", finite(limits.max_spread_points) === null
        ? "—" : fmtNum(limits.max_spread_points, 0) + " pts"],
      ["Daily loss cap", finite(limits.max_daily_loss_percent) === null
        ? "—" : fmtNum(limits.max_daily_loss_percent, 2) + "%"],
      ["Equity drawdown cap", finite(limits.max_equity_drawdown_percent) === null
        ? "—" : fmtNum(limits.max_equity_drawdown_percent, 2) + "%"],
    ];
    const spreadMap = limits.max_spread_points_by_symbol;
    const spreadMapText = spreadMap && typeof spreadMap === "object"
      ? Object.keys(spreadMap).map((key) => key + " " + spreadMap[key]).join(" · ")
      : "";
    if (spreadMapText) limitRows.push(["Spread ceilings", spreadMapText]);

    body.innerHTML =
      '<div class="state-cards">' +
      '<div class="state-card ' + guardianClass + '"><span class="eyebrow">Guardian</span>' +
      "<strong>" + esc(guardianLabel) + "</strong><small>" + esc(guardianNote) + "</small></div>" +
      '<div class="state-card ' + governorClass + '"><span class="eyebrow">Governor</span>' +
      "<strong>" + esc(governorLabel) + "</strong><small>" + esc(governorNote) + "</small></div>" +
      "</div>" +
      '<div class="budget-line"><span>Daily P/L ' + esc(fmtSignedMoney(pnl, currency)) +
      " · loss budget " + esc(fmtMoney(limitUsd, currency)) + " · used " +
      esc(fmtNum(usedPct, 1)) + "%</span>" +
      progress(usedPct, 100, "daily loss budget used") + "</div>" +
      '<div class="budget-line"><span>Peak equity ' + esc(fmtMoney(peak, currency)) +
      " · drawdown " + esc(fmtNum(drawdown, 2)) + "%</span></div>" +
      '<div class="limits-grid">' +
      limitRows.map((pair) =>
        '<div class="limit-row"><span class="label">' + esc(pair[0]) +
        '</span><span class="value">' + esc(pair[1]) + "</span></div>"
      ).join("") +
      "</div>" +
      '<p class="safety-note">Removed exits and session gates stay accepted in config but are ignored by this path. ' +
      "Funded/live is refused; the dashboard never starts the runner or places orders.</p>";
  }

  // ------------------------------------------------------------ cut / journal

  function renderCut(board) {
    const engine = board.engine || {};
    const removed = Array.isArray(engine.removed_layers) ? engine.removed_layers : [];
    const kept = Array.isArray(engine.kept_layers) ? engine.kept_layers : [];
    $("removed-list").innerHTML = removed.length
      ? removed.map((item) =>
        "<li><strong>" + esc(item.title) + "</strong><span>" + esc(item.detail) + "</span></li>"
      ).join("")
      : '<li class="empty-note">No manifest returned.</li>';
    $("kept-list").innerHTML = kept.length
      ? kept.map((item) => "<li>" + esc(item) + "</li>").join("")
      : '<li class="empty-note">No kept list returned.</li>';
  }

  function renderJournal(board) {
    const journal = board.journal || {};
    const decisionsBody = $("decisions-body");
    const eventsBody = $("events-body");
    const decisionsChip = $("decisions-chip");
    const eventsChip = $("events-chip");
    if (!journal.available) {
      const reason = journal.reason || "the runner journal is not available yet";
      decisionsChip.className = "panel-chip is-warn";
      decisionsChip.textContent = "UNAVAILABLE";
      eventsChip.className = "panel-chip is-warn";
      eventsChip.textContent = "UNAVAILABLE";
      const empty = '<div class="empty-state"><strong>Journal unavailable</strong>' +
        esc(reason) + "</div>";
      decisionsBody.innerHTML = empty;
      eventsBody.innerHTML = empty;
      return;
    }
    const decisions = Array.isArray(journal.decisions) ? journal.decisions : [];
    const events = Array.isArray(journal.events) ? journal.events : [];
    const stats = journal.stats || {};
    decisionsChip.className = "panel-chip";
    decisionsChip.textContent = decisions.length + " latest";
    eventsChip.className = "panel-chip";
    eventsChip.textContent = events.length + " latest";
    if (!decisions.length) {
      decisionsBody.innerHTML = '<div class="empty-state"><strong>No decisions yet</strong>' +
        "The journal is readable but has no decision rows.</div>";
    } else {
      decisionsBody.innerHTML =
        '<table class="ledger-table"><thead><tr>' +
        "<th>Time</th><th>Symbol</th><th>Action</th><th>Dir</th>" +
        '<th class="num">Conf</th><th>Exec</th><th>Reason</th>' +
        "</tr></thead><tbody>" +
        decisions.map((row) => {
          const executed = Boolean(row.executed);
          return (
            "<tr>" +
            '<td class="num">' + esc(fmtShortTime(row.ts)) + "</td>" +
            "<td><strong>" + esc(row.symbol || "—") + "</strong></td>" +
            "<td>" + esc(row.action || "—") + "</td>" +
            "<td>" + esc(dirWord(row.direction)) + "</td>" +
            '<td class="num">' + esc(finite(row.confidence) === null
              ? "—" : (finite(row.confidence) * 100).toFixed(0) + "%") + "</td>" +
            '<td class="' + (executed ? "is-good" : "") + '">' + (executed ? "YES" : "no") + "</td>" +
            '<td class="reason-cell">' + esc(row.reason || "—") + "</td>" +
            "</tr>"
          );
        }).join("") +
        "</tbody></table>" +
        '<p class="empty-note">Journal totals: ' +
        esc(stats.decisions === undefined ? "—" : stats.decisions) + " decisions · " +
        esc(stats.executed === undefined ? "—" : stats.executed) + " executed · " +
        esc(stats.filled_orders === undefined ? "—" : stats.filled_orders) + " filled</p>";
    }
    if (!events.length) {
      eventsBody.innerHTML = '<div class="empty-state"><strong>No events yet</strong>' +
        "The journal is readable but has no broker event rows.</div>";
    } else {
      eventsBody.innerHTML =
        '<table class="ledger-table"><thead><tr>' +
        "<th>Time</th><th>Kind</th><th>Symbol</th><th>Detail</th>" +
        "</tr></thead><tbody>" +
        events.map((row) =>
          "<tr>" +
          '<td class="num">' + esc(fmtShortTime(row.ts)) + "</td>" +
          "<td><strong>" + esc(row.kind || "—") + "</strong></td>" +
          "<td>" + esc(row.symbol || "—") + "</td>" +
          '<td class="reason-cell">' + esc(row.detail || "—") + "</td>" +
          "</tr>"
        ).join("") +
        "</tbody></table>";
    }
  }

  function repoDecisionClass(decision) {
    const text = String(decision || "").toLowerCase();
    if (text.indexOf("best next") >= 0) return "is-good";
    if (text.indexOf("license") >= 0 || text.indexOf("not evidence") >= 0) return "is-warn";
    return "";
  }

  function renderResearch(board) {
    const body = $("research-body");
    const chip = $("research-chip");
    const research = board.research || {};
    if (!research.available) {
      chip.className = "panel-chip is-warn";
      chip.textContent = "UNAVAILABLE";
      body.innerHTML = '<div class="empty-state"><strong>Research dossier unavailable</strong>' +
        esc(research.reason || "dossier metadata did not load") + "</div>";
      return;
    }
    const trials = research.trials || {};
    const passed = finite(trials.passed);
    const failed = finite(trials.failed);
    const pending = finite(trials.pending);
    const until = trials.pending_until_utc ? String(trials.pending_until_utc) : "—";
    const repos = Array.isArray(research.repos) ? research.repos : [];
    const labs = research.labs || {};
    const labRows = Array.isArray(labs.rows) ? labs.rows : [];
    chip.className = "panel-chip " + (passed === 0 ? "is-warn" : "");
    chip.textContent = passed === 0 ? "NO EDGE PROVEN" : String(research.verdict || "CHECK");

    const labRowsHtml = labRows.map((lab) => {
      const status = String(lab.status || "unknown");
      const rejected = status.toLowerCase() === "rejected";
      const verdict = rejected ? "REJECTED" : String(lab.verdict || status).toUpperCase();
      const cagr = finite(lab.net_cagr_pct);
      const sharpe = finite(lab.sharpe);
      const maxDd = finite(lab.max_drawdown_pct);
      const ciLow = finite(lab.bootstrap_ci_low_pct);
      const obs = finite(lab.observations);
      const passedGates = finite(lab.gates_passed);
      const totalGates = finite(lab.gates_total);
      const frequency = lab.frequency === "week" ? "weeks"
        : lab.frequency === "month" ? "months"
          : String(lab.frequency || "obs");
      const failed = Array.isArray(lab.failed_gates) ? lab.failed_gates : [];
      const failedText = failed.map((gate) => String(gate.label || gate.gate || ""))
        .filter(Boolean).join("; ");
      return (
        "<tr>" +
        '<td><strong class="lab-name">' + esc(lab.name || "lab hypothesis") + "</strong>" +
        '<div class="repo-meta">' + esc(lab.holdout || "—") + " · " +
        esc(obs === null ? "—" : String(obs)) + " " + esc(frequency) + "</div>" +
        (failedText ? '<div class="lab-failed">Failed gates: ' + esc(failedText) + "</div>" : "") +
        (lab.report ? '<div class="repo-meta">' + esc(lab.report) + "</div>" : "") +
        "</td>" +
        '<td class="num">' + esc(cagr === null ? "—" : (cagr > 0 ? "+" : "") + cagr.toFixed(2) + "%") + "</td>" +
        '<td class="num">' + esc(sharpe === null ? "—" : sharpe.toFixed(3)) + "</td>" +
        '<td class="num">' + esc(maxDd === null ? "—" : maxDd.toFixed(1) + "%") + "</td>" +
        '<td class="num">' + esc(ciLow === null ? "—" : (ciLow > 0 ? "+" : "") + ciLow.toFixed(4) + "%") + "</td>" +
        '<td class="num">' + esc((passedGates === null ? "—" : String(passedGates)) +
          " / " + (totalGates === null ? "—" : String(totalGates))) + "</td>" +
        '<td><span class="repo-decision is-warn">' + esc(verdict) + "</span></td>" +
        "</tr>"
      );
    }).join("");
    const labRejected = labRows.filter((lab) =>
      String(lab.status || "").toLowerCase() === "rejected").length;
    const labPromoted = labRows.filter((lab) =>
      lab.promoted === true || lab.forward_trial === true).length;

    const validationGate = research.validation_gate || {};
    const validationThresholds = Array.isArray(validationGate.thresholds)
      ? validationGate.thresholds : [];
    const validationStatus = validationGate.candidate_status || {};
    const validationEvaluated = finite(validationStatus.evaluated);
    const validationPassed = finite(validationStatus.passed);
    const validationSealed = validationGate.sealed || {};
    const validationSealedIds = Array.isArray(validationSealed.trial_ids)
      ? validationSealed.trial_ids : [];
    const validationRowsHtml = validationThresholds.map((row) => (
      "<tr>" +
      '<td><strong class="lab-name">' + esc(row.label || row.id || "threshold") +
      "</strong>" + (row.id ? '<div class="repo-meta">' + esc(row.id) + "</div>" : "") +
      "</td>" +
      '<td class="num">' + esc(row.value === null || row.value === undefined ? "—" : String(row.value)) + "</td>" +
      "<td>" + esc(row.rule || "—") + "</td>" +
      "</tr>"
    )).join("");
    const validationStateLabel = validationPassed === 0
      ? "0 PASSED" : String(validationGate.status || "CHECK");

    const repoRows = repos.map((repo) => {
      const url = typeof repo.url === "string" && repo.url.indexOf("https://github.com/") === 0
        ? repo.url
        : "#";
      const stars = finite(repo.stars);
      const decision = String(repo.decision || "Reference only");
      const tone = repoDecisionClass(decision);
      return (
        "<tr>" +
        '<td><a class="repo-link" href="' + esc(url) +
        '" target="_blank" rel="noopener noreferrer">' + esc(repo.name || "repository") +
        "</a>" + (repo.updated ? '<div class="repo-meta">updated ' + esc(repo.updated) + "</div>" : "") +
        "</td>" +
        "<td>" + esc(repo.category || "—") + "</td>" +
        '<td class="mono">' + esc(repo.license || "UNKNOWN") + "</td>" +
        '<td class="num">' + esc(stars === null ? "—" : String(stars)) + "</td>" +
        '<td><span class="repo-decision ' + tone + '">' + esc(decision) + "</span></td>" +
        '<td class="reason-cell"><strong>' + esc(repo.pattern || "—") + "</strong>" +
        (repo.fit ? "<br>" + esc(repo.fit) : "") + "</td>" +
        "</tr>"
      );
    }).join("");

    body.innerHTML =
      '<div class="research-verdict">' +
      '<div class="research-verdict-copy">' +
      '<p class="eyebrow">Verdict · as of ' + esc(research.as_of || "—") + "</p>" +
      "<h3>" + esc(research.verdict || "UNKNOWN") + "</h3>" +
      "<p>" + esc(research.summary || "") + "</p>" +
      '<p class="research-meta">Report: ' + esc(research.report || "—") + "</p>" +
      "</div>" +
      "<div>" +
      '<div class="research-trials">' +
      '<div class="research-trial"><span>Trials passed</span><strong>' +
      esc(passed === null ? "—" : String(passed)) + "</strong></div>" +
      '<div class="research-trial"><span>Failed after costs</span><strong>' +
      esc(failed === null ? "—" : String(failed)) + "</strong></div>" +
      '<div class="research-trial is-warn"><span>Sealed pending</span><strong>' +
      esc(pending === null ? "—" : String(pending)) + "</strong></div>" +
      "</div>" +
      '<p class="research-meta">Pending trial locked until ' + esc(until) +
      " UTC. Pending bars and PnL are never read here.</p>" +
      "</div>" +
      "</div>" +
      '<div class="research-labs">' +
      '<div class="research-repos-head"><h3 class="micro-title">Pre-registered lab evidence · ' +
      esc(String(labRejected)) + " rejected / " + esc(String(labRows.length)) + " tested</h3>" +
      '<span class="mono">fresh holdouts · separate from official trial registry</span></div>' +
      (labs.available
        ? '<div class="research-trials">' +
          '<div class="research-trial"><span>Lab hypotheses</span><strong>' +
          esc(String(labRows.length)) + "</strong></div>" +
          '<div class="research-trial is-warn"><span>Rejected on holdout</span><strong>' +
          esc(String(labRejected)) + "</strong></div>" +
          '<div class="research-trial"><span>Promoted / forward</span><strong>' +
          esc(String(labPromoted)) + "</strong></div>" +
          "</div>" +
          (labs.summary ? '<p class="geo-note">' + esc(labs.summary) + "</p>" : "") +
          (labRows.length
            ? '<div class="table-wrap"><table class="ledger-table research-table lab-table">' +
              "<thead><tr><th>Hypothesis · holdout</th>" +
              '<th class="num">Net CAGR</th><th class="num">Sharpe</th>' +
              '<th class="num">Max DD</th><th class="num">CI low</th>' +
              '<th class="num">Gates</th><th>Verdict</th></tr></thead><tbody>' +
              labRowsHtml + "</tbody></table></div>"
            : '<p class="empty-note">No lab evidence rows are available.</p>') +
          (labs.verification
            ? '<p class="geo-note">' + esc(labs.verification) + "</p>"
            : "")
        : '<div class="empty-state"><strong>Lab evidence unavailable</strong>' +
          esc(labs.reason || "lab catalog did not load") + "</div>") +
      "</div>" +
      '<div class="validation-gate">' +
      '<div class="research-repos-head"><h3 class="micro-title">Validation gate policy — v' +
      esc(validationGate.policy_version || "-") + "</h3>" +
      '<span class="mono">paper only — no live switch</span></div>' +
      (validationGate.available
        ? '<div class="research-trials">' +
          '<div class="research-trial is-warn"><span>Gate status</span><strong>' +
          esc(validationStateLabel) + "</strong></div>" +
          '<div class="research-trial"><span>Fixed thresholds</span><strong>' +
          esc(String(validationThresholds.length)) + "</strong></div>" +
          '<div class="research-trial"><span>Candidates evaluated / passed</span><strong>' +
          esc((validationEvaluated === null ? "—" : String(validationEvaluated)) + " / " +
            (validationPassed === null ? "—" : String(validationPassed))) + "</strong></div>" +
          "</div>" +
          (validationGate.summary ? '<p class="geo-note">' + esc(validationGate.summary) + "</p>" : "") +
          (validationThresholds.length
            ? '<div class="table-wrap"><table class="ledger-table research-table validation-table">' +
              "<thead><tr><th>Policy check</th><th class=\"num\">Value</th><th>Rule</th></tr></thead><tbody>" +
              validationRowsHtml + "</tbody></table></div>"
            : '<p class="empty-note">No validation-gate thresholds are available.</p>') +
          '<p class="geo-note">Sealed trial: ' +
          esc(validationSealedIds.length ? validationSealedIds.join(", ") : "trial1") +
          " until " + esc(validationSealed.until_utc || "—") +
          " UTC. A PASS is manual paper/forward review only; live remains disabled and nothing is auto-promoted.</p>" +
          (validationGate.verification
            ? '<p class="geo-note">' + esc(validationGate.verification) + "</p>"
            : "")
        : '<div class="empty-state"><strong>Validation policy unavailable</strong>' +
          esc(validationGate.reason || "policy catalog did not load") + "</div>") +
      "</div>" +
      '<div class="research-repos">' +
      '<div class="research-repos-head"><h3 class="micro-title">Repository dossier · ' +
      esc(String(repos.length)) + " reviewed</h3>" +
      '<span class="mono">metadata only · stars are not evidence</span></div>' +
      (repos.length
        ? '<div class="table-wrap"><table class="ledger-table research-table"><thead><tr>' +
          "<th>Repository</th><th>Category</th><th>License</th><th class=\"num\">Stars</th>" +
          "<th>Decision</th><th>Pattern · fit</th></tr></thead><tbody>" + repoRows +
          "</tbody></table></div>"
        : '<p class="empty-note">No repository metadata rows are available.</p>') +
      (research.verification
        ? '<p class="geo-note">' + esc(research.verification) + "</p>"
        : "") +
      "</div>";
  }

  // -------------------------------------------------------------- rendering

  function renderBoard(board) {
    const meta = board.meta || {};
    renderTicker(board);
    renderSymbolRail(board);
    renderPositions(board);
    renderSafety(board);
    renderCut(board);
    renderJournal(board);
    renderResearch(board);
    $("foot-branch").textContent = meta.branch || "simplify/agent-filters";
    $("foot-meta").textContent =
      "Data: branch config + read-only broker adapter · " +
      (meta.timeframe || "—") + " closed bars · snapshot " +
      fmtTime(board.generated_at) + " · values shown are not trading advice.";
    updateClock();
  }

  function updateClock() {
    const clock = $("utc-clock");
    const now = new Date();
    clock.textContent = now.toISOString().slice(11, 19);
    const ageNode = $("snapshot-age");
    if (state.loadingBoard || state.loadingView) {
      ageNode.textContent = "refreshing…";
      ageNode.className = "clock-note";
      return;
    }
    if (!state.board) {
      ageNode.textContent = state.lastError ? "snapshot failed · retrying" : "waiting for snapshot";
      ageNode.className = state.lastError ? "clock-note is-stale" : "clock-note";
      return;
    }
    const age = Math.max(0, Date.now() / 1000 - (finite(state.board.generated_at) || 0));
    ageNode.textContent = "updated " + Math.floor(age) + "s ago · auto " + (REFRESH_MS / 1000) + "s";
    ageNode.className = age > 15 || state.lastError ? "clock-note is-stale" : "clock-note";
  }

  // ---------------------------------------------------------------- fetching

  async function fetchJson(url) {
    const response = await fetch(url, {
      method: "GET",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    let data = null;
    try {
      data = await response.json();
    } catch (err) {
      data = null;
    }
    if (!response.ok) {
      const message = data && data.message ? data.message : "HTTP " + response.status;
      const error = new Error(message);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function loadView(symbol, options) {
    const opts = options || {};
    const seq = ++state.viewSeq;
    state.loadingView = true;
    if (opts.clear) {
      state.view = null;
      state.viewSymbol = null;
      renderViewLoading(symbol);
    }
    try {
      const view = await fetchJson("/api/voices/" + encodeURIComponent(symbol));
      if (seq !== state.viewSeq) return;
      state.view = view;
      state.viewSymbol = symbol;
      state.views[symbol] = view;
      if (state.board) renderSymbolRail(state.board);
      renderView(symbol, view);
    } catch (err) {
      if (seq !== state.viewSeq) return;
      const message = err && err.message ? err.message : String(err);
      state.lastError = message;
      renderBanner();
      if (opts.clear || !state.view || state.viewSymbol !== symbol) {
        renderViewError(symbol, message);
      }
    } finally {
      if (seq === state.viewSeq) {
        state.loadingView = false;
        updateClock();
      }
    }
  }

  async function refreshAll() {
    if (state.loadingBoard) return;
    state.loadingBoard = true;
    const button = $("refresh-btn");
    button.disabled = true;
    try {
      const board = await fetchJson("/api/board");
      if (!board || board.ok !== true) {
        throw new Error((board && board.message) || "board unavailable");
      }
      state.board = board;
      state.lastBoardAt = Date.now();
      state.lastError = null;
      renderBanner();
      const symbols = (board.meta && Array.isArray(board.meta.symbols)) ? board.meta.symbols : [];
      if (!state.selected || !symbols.includes(state.selected)) {
        state.selected = (board.meta && board.meta.selected_symbol) || symbols[0] || null;
      }
      renderBoard(board);
      if (state.selected) {
        await loadView(state.selected, { clear: false });
      }
    } catch (err) {
      const message = err && err.message ? err.message : String(err);
      state.lastError = message;
      renderBanner();
      if (!state.board && state.selected) renderViewError(state.selected, message);
    } finally {
      state.loadingBoard = false;
      button.disabled = false;
      updateClock();
    }
  }

  function bindEvents() {
    $("refresh-btn").addEventListener("click", () => {
      refreshAll();
    });
    $("symbol-buttons").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-symbol]");
      if (!button) return;
      const symbol = button.getAttribute("data-symbol");
      if (!symbol || symbol === state.selected) return;
      state.selected = symbol;
      if (state.board) renderSymbolRail(state.board);
      loadView(symbol, { clear: true });
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.board && Date.now() - state.lastBoardAt > REFRESH_MS) {
        refreshAll();
      }
    });
  }

  function init() {
    bindEvents();
    updateClock();
    window.setInterval(updateClock, 250);
    window.setInterval(() => {
      if (!document.hidden && !state.loadingBoard && !state.loadingView) {
        refreshAll();
      }
    }, REFRESH_MS);
    refreshAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
