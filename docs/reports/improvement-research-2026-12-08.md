# Improvement research — an edge that survives costs

**Date:** 2026-12-08<br>
**Branch:** `upgrade/performance-reliability` at `c9a9a59`<br>
**Scope:** XAUUSD-first M15 system (five weighted quant agents + Kronos + risk
gates + guardian). Read-only research synthesis: find and validate an edge,
control overfitting, make execution/costs realistic, harden risk/operations,
and fix the data/infrastructure that limits all of the above. No promotion.<br>
**Verdict:** **NO CHANGE.** The system remains PAPER/demo. The primary problem
is not the weight vector; it is the absence of a gross edge large enough to
clear retail costs.

**Status:** this report re-reads existing measurements, code, journals and
primary documentation. It did not place orders, start/stop the runner, change
`config.json` or `state/`, run MT5 Strategy Tester, or run a new backtest. The
only file written is this report.

## Executive summary

1. **The current stack has approximately zero gross edge.** The corrected
   XAUUSD replay is **+$743.74 before costs** over 1,292 trades (PF 1.00,
   +$0.58/trade). The four-symbol zero-cost aggregate is **−$30,612.23**
   (PF 0.95). With labelled costs, XAUUSD is **−$15,631.33** (PF 0.96) and the
   aggregate is **−$169,408.83** (PF 0.75, −$32.31/trade). There is no gross
   cushion to absorb spread, commission and slippage.
2. **Overfitting is not the primary diagnosis.** The 119-candidate study found
   **0 positive candidates on train** and **0 positive on validation**; the
   selected winner was the least-negative validation candidate, then lost
   **−$58,527.61** (PF 0.63) on the holdout. The Phase 2 fixed-rule study lost
   **−6.87R** out-of-sample and **−8.52R** on its holdout, failing 7 of 9
   gates. A model that cannot fit the training sample with costs is closer to
   "no signal" than "too many parameters".
3. **Execution realism was flattering the system.** The old XAUUSD baseline
   profit of **+$14,116.92** was inflated by **24 impossible stop fills worth
   +$19,552.20** — more than the entire profit. Tick-based holdout spreads are
   much wider than the recorded bar field (median 37 vs 10 points), and the
   tick-median replay is **−$14,185.46** vs **−$8,151.12** on recorded spreads.
   The live 80-point XAUUSD gate blocked only 0.16% of bars at tick median and
   1.25% at p90, so it is nearly non-binding.
4. **FX is dilution, not diversification.** Holdout average R is **−0.22** to
   **−0.31** for EURUSD/GBPUSD/USDJPY, with win rates of 22–32% against
   cost-adjusted breakevens of roughly 46–52%. XAUUSD is the only book worth
   researching further, and even it is flat before costs.
5. **The live sample cannot validate anything.** The journal has 159 decisions,
   9 filled orders and 23 rejections since 2026-10-26; 15 of the rejections are
   retcode 10027 ("AutoTrading disabled by client"), 6 are 10021 ("price off")
   and 2 are 10016 ("invalid stops"). Equity is roughly flat. That is an
   operations dataset, not an edge dataset.
6. **The research pipeline is better than most retail setups, but it is not yet
   a validation pipeline.** It has a chronological split, a one-shot holdout,
   manifests and a per-symbol gate. It lacks purge/embargo, Deflated Sharpe,
   PBO/CSCV, SPA/Reality Check, block bootstrap, a trial registry, and
   live-gate parity. Any future positive result from the current harness
   should be treated as a candidate, not a discovery.
7. **The highest-value direction is fewer, more selective trades at a slower
   horizon — not another M15 indicator or another weight grid.** At 0.06–0.09R
   cost per trade and ~15 trades/day/symbol, cost drag is 0.9–1.35R/day per
   symbol (0.45–0.68% of a $100k account at 0.5% risk). The strategy must earn
   that back before it earns anything for the account.

**What would change the verdict:** a pre-registered out-of-sample study with
at least 300 trades, positive expectancy after tick-p90 costs, PF ≥ 1.10,
Deflated Sharpe > 0, PBO < 0.2, a block-bootstrap lower confidence bound above
zero, and a live-parity replay that matches the journal. Until then, the
correct action is no action.

## 1. Evidence base and limits

### 1.1 Sources used

| Source | What it establishes | Local path |
|---|---|---|
| Performance & reliability measurement | Corrected replay, cost sensitivity, 119-candidate study, real-tick holdout | `docs/reports/upgrade-performance-reliability.md` |
| Phase 2 walk-forward | Four expanding folds, 25% holdout, 7/9 gate failure, Monte Carlo | `docs/reports/phase2_walkforward_2026-11-12.md` |
| Phase 2 transcript/JSON | Exact fold and gate values | `docs/reports/walkforward_2026-11-12.txt`, `.json` |
| Cost-aware study output | 119 candidates, train/validation/holdout rows, per-symbol metrics | `state/tuning_result.json` |
| Per-agent diagnostics | `edge_atr` by agent and horizon | `state/backtest_report.json`, `research/horizon_edges.py` |
| Replay engine | Next-bar fills, gap fills, SL-before-TP, partial/BE/trail, costs | `research/backtest.py` |
| Tuning harness | Chronological split, selection, holdout gates, manifest | `research/tune.py` |
| Signal stack | Five agents, consensus, weights, threshold | `agents/quant.py` |
| Kronos vote | Ensemble, OOD guard, `min_move_atr`, agreement | `agents/kronos_agent.py`, `core/kronos_score.py` |
| Risk/execution | Sizing, leverage/margin caps, spread gate, order path | `agents/risk_agent.py`, `execution/executor.py` |
| Guardian | Daily loss, drawdown, lockout/reset behavior | `execution/guardian.py` |
| Live journal | Decisions, evaluations, fills, rejects, equity | `state/agents.sqlite` |
| Open gaps | Agents not independent, risk gaps, research-grade replay missing | `PROJECT_AUDIT.md` |
| Planned ML/committee work | Phase 4/5 roadmap | `UPGRADE_ROADMAP.md` |

Primary external sources are listed in section 12. MT5/MQL5 documentation was
used for order mechanics, symbol constraints, tick retrieval, server time and
Strategy Tester behavior. Papers are cited for method, not as proof that this
system has an edge.

### 1.2 What this report does not establish

* It does not prove that no edge exists. The samples are short and the tests are
  underpowered for small edges (section 10).
* It does not estimate live slippage or fill probability from 9 live fills.
* It does not test a new strategy, indicator, model or parameter set.
* It does not validate Kronos, because Kronos is absent from the 119-candidate
  study and the holdout.
* It does not recommend a specific weight vector, symbol list or lot size.

## 2. Diagnosis: where the money goes

### 2.1 The P&L is a cost problem on top of a zero edge

The corrected engine is causally stricter than the old baseline: it fills on
the next bar, pays the ask, fills gaps at the gap open, checks SL before TP,
and models the live partial/breakeven/trailing rules. The same-cooldown
comparison isolates most of the execution change; the corrected-cooldown run
shows what the live 300-second rule does to frequency.

| Book | Trades | Zero-cost P/L | Zero-cost PF | Costed P/L | Costed PF | Costed $/trade |
|---|---:|---:|---:|---:|---:|---:|
| XAUUSD | 1,292 / 1,289 | **+$743.74** | 1.00 | **−$15,631.33** | 0.96 | −$12.13 |
| EURUSD | 1,286 / 1,343 | −$7,317.05 | 0.91 | **−$52,648.01** | 0.41 | −$39.20 |
| GBPUSD | 1,274 / 1,309 | −$11,196.08 | 0.86 | **−$52,301.88** | 0.42 | −$39.96 |
| USDJPY | 1,291 / 1,303 | −$12,842.84 | 0.88 | **−$48,827.61** | 0.55 | −$37.47 |
| **Aggregate** | **5,143 / 5,244** | **−$30,612.23** | **0.95** | **−$169,408.83** | **0.75** | **−$32.31** |

Source: `docs/reports/upgrade-performance-reliability.md`, sections 3 and 6.
The trade counts are zero-cost/costed; costs change fills and exits, which
changes when the next entry is allowed, so the counts are not identical.

Three readings matter:

* **XAUUSD is the best cell and it is still flat before costs.** +$743.74 over
  1,292 trades is +$0.58/trade, about +0.001R at the study's nominal $500 risk.
  PF 1.00 is the definition of no edge.
* **Costs are not a haircut; they are the result.** Aggregate PF falls from 0.95
  to 0.75. XAUUSD falls from PF 1.00 to 0.96 and loses $15.6k. FX falls to PF
  0.41–0.55.
* **The aggregate is not a portfolio.** Each symbol was replayed on its own
  $100k account; the aggregate is a sum. Live concurrency is capped at two
  positions. Use the aggregate to rank books, not as an account equity curve.

### 2.2 The payoff math is below breakeven

For a trade with win probability `p`, average win `W` and average loss `L`, the
zero-cost breakeven is `p = L / (W + L)`. The engine reports PF and win rate,
so the implied payoff ratio is `W/L = PF × (1−p)/p`. Adding a per-trade cost
`c` (in R) gives `p_be = (L + c) / (W + L)`; costs raise the required win rate.

| Symbol (holdout baseline) | Win rate | PF | Implied avg win / avg loss | Zero-cost breakeven | Breakeven at +0.09R cost | Gap to actual |
|---|---:|---:|---:|---:|---:|---:|
| XAUUSD | 36.9% | 0.89 | 1.52 | 39.7% | **43.3%** | **−6.4 pts** |
| EURUSD | 27.7% | 0.50 | 1.31 | 43.4% | **47.2%** | **−19.5 pts** |
| GBPUSD | 31.6% | 0.51 | 1.10 | 47.6% | **51.9%** | **−20.3 pts** |
| USDJPY | 22.0% | 0.37 | 1.31 | 43.3% | **47.2%** | **−25.2 pts** |

Derived from `state/tuning_result.json` holdout rows. The +0.09R cost is the
upper end of the measured $31–45/trade range at a nominal $500 risk; at +0.06R
the gaps remain 5–24 points. The table is an average-payoff approximation: the
actual distribution has partials, breakeven stops and gaps, so it is a
diagnostic, not a forecast.

The XAUUSD number is the important one. Even the best book needs ~43% wins at
its realized payoff to break even after costs, and it delivers 36.9%. The FX
books need 47–52% and deliver 22–32%. This is not a small parameter problem.

### 2.3 This is not mainly an overfitting problem

Overfitting usually looks like positive in-sample results and negative
out-of-sample results. The cost-aware study looks different:

| Screen | Candidates | Positive net P/L |
|---|---:|---:|
| Train (2026-06-25 → 2026-08-26) | 119 | **0** |
| Passed train frequency floor (≥120/1k bars) | 89 | **0** |
| Advanced to validation (top 12 + baseline) | 13 | **0** |
| Validation "winner" | 1 | −$40,687.18 (PF 0.77) |
| Holdout winner | 1 | **−$58,527.61** (PF 0.63) |
| Holdout live baseline | 1 | −$63,907.59 (PF 0.64) |

Source: `state/tuning_result.json`; the grid is 5 weight presets × 3 thresholds
× 2 dead-market ratios × 4 exit variants, minus the duplicate baseline = 119.
Train/validation/holdout are 3,838 / 1,918 / 1,918 bars.

The winner was not a positive strategy that failed to generalize. It was the
least-negative of a set that was already negative in-sample. It lost less in
total on the holdout only because it traded less (1,076 vs 1,310 trades); its
per-trade expectancy and PF were worse (−$54.39 vs −$48.78; 0.63 vs 0.64).

The Phase 2 fixed-rule study tells the same story from a different design:
327 out-of-sample trades produced **−6.87R** (expectancy −0.021R, PF 0.95),
and the untouched 102-trade holdout produced **−8.52R** (PF 0.83). Trend was
the only positive OOS engine (+16.92R, PF 1.40) and it lost in the holdout
(−1.38R, PF 0.91). Seven of nine gates failed, including fold consistency
(1/4 positive), Monte Carlo positive probability (35.2%) and p95 drawdown
(43.54R vs a 10R limit).

The per-agent horizon scan adds the final piece: no agent has a stable XAUUSD
edge across train and validation. Trend's confidence-weighted edge is +0.03 to
+0.25 ATR on train but −0.04 to +0.03 ATR on validation; pullback goes from
+0.02…+0.11 to −0.03…−0.23; reversion flips sign. A sign flip is what noise
looks like, not what a small persistent edge looks like.

**Conclusion:** the current feature set and horizon do not contain a gross
edge that the parameter search can find. Adding more parameters, weights or
symbols increases the search space without adding signal.

### 2.4 Execution realism was flattering the system

The old XAUUSD baseline was not merely optimistic; it booked fills that did not
exist. When a bar opened through a stop, the old engine still filled at the stop
level. The correction:

| Symbol | Stops filled better than the open | Stop overstatement | Targets filled worse than the open | Net bias |
|---|---:|---:|---:|---:|
| XAUUSD | 24 | **+$19,552.20** | 2 | **+$18,129.84** |
| EURUSD | 7 | +$543.81 | 1 | +$125.67 |
| GBPUSD | 9 | +$1,652.75 | 0 | +$1,652.75 |
| USDJPY | 10 | +$1,554.42 | 0 | +$1,554.42 |
| **Total** | **50** | **+$23,303.18** | **3** | **+$21,462.68** |

On XAUUSD alone, correcting the fill bias (24 stops and 2 targets) takes the
old +$14,116.92 to about **−$4,012.92** (arithmetic from the bias table). The new engine's
zero-cost result is +$743.74, and its costed result is −$15,631.33. The old
profit was an artifact first and a cost problem second.

The real-tick holdout makes the cost picture worse:

| Spread source | Trades | Net P/L | PF | Expectancy | Max DD |
|---|---:|---:|---:|---:|---:|
| Recorded bar spread | 314 | −$8,151.12 | 0.89 | −$25.96 | $17,391.95 |
| Tick median | 318 | **−$14,185.46** | 0.82 | **−$44.61** | $20,002.24 |
| Tick time-weighted | 316 | −$14,119.52 | 0.82 | −$44.68 | $19,877.78 |
| Tick p90 | 320 | **−$18,092.81** | 0.78 | **−$56.54** | $22,907.78 |
| Tick p99 | 323 | −$27,227.64 | 0.67 | −$84.30 | $30,677.35 |
| Tick max (stress) | 330 | −$39,557.38 | 0.55 | −$119.87 | $41,460.42 |

The recorded bar spread has median 10 points; per-bar tick medians have median
37 and p90 52, and correlate only 0.52 with the recorded field. The 80-point
live gate would have blocked 0.16% of bars at tick median and 1.25% at p90, so
the median/p90 replays are representative. The max scenario is an upper bound:
22 bars contained >1,000-point rollover spikes, up to 8,966 points.

This is still a per-bar variable-spread validation, not a tick-by-tick fill
engine. It does not model latency, requotes, partial fills or stop hunting. If
anything, it remains optimistic.

### 2.5 FX is dilution, not diversification

The holdout per-symbol results are unambiguous:

| Symbol | Winner trades | Winner net P/L | Winner PF | Winner avg R | Baseline net P/L | Baseline PF | Baseline avg R |
|---|---:|---:|---:|---:|---:|---:|---:|
| **XAUUSD** | 287 | −$12,345.95 | 0.83 | **−0.047** | −$8,151.12 | 0.89 | **−0.019** |
| EURUSD | 249 | −$13,825.65 | 0.51 | −0.220 | −$17,109.96 | 0.50 | −0.233 |
| GBPUSD | 257 | −$11,401.26 | 0.53 | −0.218 | −$14,192.34 | 0.51 | −0.235 |
| USDJPY | 283 | −$20,954.75 | 0.37 | −0.307 | −$24,454.17 | 0.37 | −0.311 |

The winner made XAUUSD worse by $4,194.83 in total and $17.06/trade, while the
aggregate improved only because FX traded less. This is why the tuner now has a
primary-symbol gate. The FX books are not a diversifier here: they have lower
win rates, worse payoff ratios, and higher relative costs. They should be
disabled until each is separately validated, which is not the current case.

### 2.6 The signal stack is not five independent votes

The five agents share the same dataframe, the same ATR, the same exit rules and
the same 300-bar context. Their votes are correlated by construction, so the
effective number of independent bets is much smaller than five. Specific
issues:

* **Consensus can pass on one strong agent.** `build_consensus()` takes the
  direction when `abs(tanh(weighted sum)) >= threshold`; with the five quant
  weights summing to 4.0 (5.1 including Kronos) and a threshold of 0.30, a
  single high-confidence agent can carry the book. The confidence field is a
  weighted average, not a quorum.
* **Mixed directions can still trade.** If the weighted sum is positive but
  some agents are negative, the consensus still buys. There is no requirement
  that a majority of agents agree.
* **The trend docstring and the code diverge.** The trend agent is described as
  a slope-filtered trend follower, but the code's slope filter is not applied
  as described; the agent can vote on EMA alignment alone. This is a research
  integrity issue: the live signal is not the documented signal.
* **Exit management truncates the tail.** Baseline XAUUSD holdout exits: 265
  stop-loss, 4 stop-gap, 37 take-profit and 8 opposite out of 314 trades. Only
  ~12% reach TP. The 1R partial, forced breakeven and trailing step convert
  many would-be trend winners into small wins or scratches, while the stops
  remain full-size. That is a plausible way to turn a small gross edge into
  zero, though the 119-candidate grid already included no-partial, wider-TP and
  no-trail variants and none turned train PnL positive. Exit policy is not a
  sufficient fix by itself, but it deserves a targeted test (section 11).
* **Kronos is unvalidated and over-weighted.** It carries weight 1.1, tied for
  the largest single weight, with `pred_len=16` (four hours on M15),
  `min_move_atr=0.25`, `ensemble_runs=3`, `min_agreement=0.6` and an OOD cap of
  10% of relative path move. A 10% move over 16 M15 bars is enormous; the OOD
  guard will almost never fire. Kronos is not in the tuning study or holdout,
  so the live path and the research path are not comparable. The scorecard
  grades forecasts but does not feed the result back into the weight.

### 2.7 Causal ranking

| Rank | Cause | Evidence | Confidence | Implication |
|---:|---|---|---|---|
| 1 | **No gross edge** | XAUUSD zero-cost PF 1.00; aggregate zero-cost −$30.6k; 0/119 positive on train | High | Stop tuning weights; change the horizon/feature set or stop trading |
| 2 | **Costs exceed the edge** | $31–45/trade at tick spreads; 0.06–0.09R; PF 0.75 after costs | High | Cut turnover and require expected move ≫ cost |
| 3 | **Execution assumptions** | 24 impossible fills +$19,552; bar spread 10 vs tick 37 | High | Tick-based replay, latency/fill model, `OrderCheck` |
| 4 | **Overfitting/selection** | 119 trials; winner is least-negative; no DSR/PBO | Medium | Add purged CV, DSR, PBO, SPA before trusting any positive |
| 5 | **Regime dependence** | 1/4 folds positive; trend flips sign; 4–6 month sample | Medium | Treat as unresolved, not as an excuse; test across regimes |
| 6 | **FX dilution** | Holdout avg R −0.22 to −0.31; win rates 22–32% | High | Disable FX until separately validated |
| 7 | **Signal-stack structure** | Non-independent agents; one-agent pass; exit truncation; Kronos weight | Medium | Fix measurement and consensus before adding alpha |

The ordering is deliberate. Overfitting is real, but it is not the reason the
current system loses: a model that is negative in-sample as well as
out-of-sample is not primarily a selection problem. Costs and the missing
gross edge are.

## 3. Priority 1 — find and validate a real edge

### 3.1 The minimum viable edge

Let `μ_g` be gross expectancy per trade in R and `c` the round-trip cost in R.
Net expectancy is `μ_g − c`. At the measured cost range:

* `c ≈ 0.06R` at tick median; `c ≈ 0.09R` at tick p90.
* The current XAUUSD gross edge is `≈ +0.001R` (PF 1.00). The current aggregate
  gross edge is negative.
* To break even, the strategy needs `μ_g > 0.06–0.09R` **before** any profit.
  At ~15 trades/day/symbol, that is 0.9–1.35R/day of cost — 0.45–0.68% of a
  $100k account at 0.5% risk per trade, per symbol. Two active symbols can burn
  1–1.4%/day; four can burn 2–3%/day.

This is the core constraint. A strategy with a genuine 0.03R gross edge is
interesting, but at this frequency it is a losing strategy after costs. The
same 0.03R edge at one trade/day is 7.5R/year before costs — still thin, but
survivable. **Turnover is part of the edge equation, not an implementation
detail.**

### 3.2 Candidate hypotheses, ranked by evidence and testability

| # | Hypothesis | Why it might work | Local test | Minimum gate | Effort | Evidence grade |
|---:|---|---|---|---|---|---|
| H1 | **Slower horizon / lower turnover** (H1–D1 trend, 1–12 month lookback on gold) | Time-series momentum is documented across futures and currencies; M15 noise/costs dominate the current horizon | Acquire 5–10 years H1/D1; pre-register lookbacks; cost-aware OOS | Sharpe > 0.5 after costs, DSR > 0, PBO < 0.2, ≥10 years | L | External evidence strong; local untested |
| H2 | **Session/volatility conditioning** (London/NY, non-rollover, expected-move/spread ratio) | Spreads and trend persistence vary by session; the tick audit shows large spread heterogeneity | 2D scan on train/validation with stationary bootstrap; one holdout look | At least one pre-registered cell with lower 95% CI > 0 after costs; ≥150 trades | M | Local cost evidence strong; edge unproven |
| H3 | **Meta-labeling / triple-barrier precision filter** | A classifier can raise precision of an existing primary signal; costs make precision more valuable than recall | Triple-barrier labels, purged CV, calibrated probabilities; bet only above threshold | OOS expectancy > 0.05R after tick p90; PF ≥ 1.10; DSR > 0; PBO < 0.2; ≥300 trades | L | Method evidence strong; local data short |
| H4 | **Exit-policy redesign** (preserve the right tail) | Current exits take 50% at 1R, force breakeven and trail; only ~12% of trades reach TP | Pre-register no-BE, no-partial, fixed 2R/3R, trail-after-1.5R; holdout once | ≥ +0.05R/trade vs baseline; ≥300 trades; DSR > 0 | S–M | Local exit mix suggestive; grid did not test BE removal |
| H5 | **Volatility-managed sizing** | Scaling risk inversely with recent variance can improve risk-adjusted returns if a gross edge exists | Overlay on H1/H2; target vol; compare Sharpe/DD | Improves net Sharpe or DD without lowering expectancy; DSR > 0 | M | External evidence strong for equities; gold/FX uncertain |
| H6 | **Alternative data** (real yields, DXY, ETF flows, central-bank demand) | Gold responds to real rates and dollar strength; daily/weekly models may capture macro trends | Acquire data; pre-register simple models; OOS | Incremental OOS Sharpe > 0.3 after costs; DSR > 0 | XL | Plausible; outside current infrastructure |
| H7 | **Order flow / liquidity sweeps** | FX stop clustering and order-flow effects are documented | Requires order-book/flow data not available from the retail MT5 feed | Not testable locally | XL | Evidence exists, data does not |

The ranking is not a promise. H1 and H2 are the cheapest ways to test whether
the problem is horizon/selectivity rather than the five agents. H3 and H4 are
the most plausible ways to improve the current signal without new data. H6/H7
are later.

### 3.3 What not to do

* Do not run another weight/threshold grid on M15. The 119-candidate grid
  already covered the live presets, three thresholds, two dead-market ratios
  and four exit variants; none was positive in-sample.
* Do not add EURUSD/GBPUSD/USDJPY back as "diversification". Their holdout
  expectancy is −0.22 to −0.31R and their win rates are far below breakeven.
* Do not increase frequency or leverage to recover losses. Cost drag scales
  with turnover; edge does not.
* Do not optimize stops to raise win rate. A tighter stop usually lowers the
  average win and raises the loss frequency; the payoff math in section 2.2 is
  the constraint, not the win rate alone.
* Do not use the old +$14,116.92 as a baseline. It was an execution artifact.
* Do not give Kronos more weight until it has an ablation and a calibration
  result. It is currently the largest single weight and is absent from the
  research study.

### 3.4 Data required before a serious edge search

The current M15 sample is 7,980 bars per symbol (about 83 days of 24-hour
trading) and the Phase 2 XAUUSD sample is 12,000 bars (about 125 days). That is
enough to reject a large edge; it is not enough to find a small one or to
distinguish regimes. Before H1/H2/H3:

* at least 2–3 years of M15/H1 for intraday regime coverage;
* 5–10 years of H1/D1 for slower-horizon momentum;
* tick data or at least per-bar bid/ask percentiles by session (the broker's
  tick retention currently starts around August 2026, so capture it now);
* a frozen, pre-registered holdout that is not touched until the final test;
* a trial registry that counts every candidate tested, not just the final grid.

## 4. Priority 2 — research methodology and overfitting control

### 4.1 What the current pipeline does well

* Chronological train/validation/holdout split; no random shuffle.
* The holdout is selected before the study and replayed once for the winner and
  once for the baseline.
* A frequency floor prevents a "strategy" that trades twice and looks good.
* Per-symbol rows and a primary-symbol gate prevent an aggregate-only
  improvement from hiding a XAUUSD regression.
* Reports embed a manifest with data, config, signal-cache and code hashes.
* The tuner refuses `--apply` unless every gate passes; the current study wrote
  nothing.

These are real strengths and should be preserved. The gaps are about
statistical validity, not engineering discipline.

### 4.2 Gaps and fixes

| Gap | Current state | Why it matters | Fix |
|---|---|---|---|
| **No purge/embargo** | Chronological split, but labels/trades can overlap the boundary | Adjacent bars share information; leakage inflates OOS | Purged K-fold with embargo ≥ max label horizon (e.g., 16 bars for a 16-bar triple barrier) |
| **No Deflated Sharpe** | Winner chosen by validation PnL/PF | With 119 trials, the best Sharpe is inflated | Report DSR with trial count, skew and kurtosis; gate DSR > 0 |
| **No PBO/CSCV** | No estimate of backtest-overfitting probability | A validation winner can be the luckiest of many | Combinatorially symmetric cross-validation; gate PBO < 0.2 |
| **No SPA/Reality Check** | No family-wise test against the benchmark | Multiple candidates are compared informally | White/Hansen bootstrap test; gate p < 0.05 |
| **IID Monte Carlo** | 2,000 iid resamples of R multiples | Understates drawdown and serial correlation | Stationary/block bootstrap; report block CIs |
| **Holdout reuse** | Holdout replayed with recorded, tick median, time-weighted, close, p90, p99, max spreads and multiple candidates | Repeated peeking erodes the "one-shot" property | Vault the holdout; log every access; use a new OOS period for the next study |
| **No trial registry** | `state/tuning_result.json` stores the final 119 | DSR/PBO need the full history of trials | Append-only registry with code/data hashes and metrics |
| **No live-gate parity** | Tuning excludes news, guardian, max-spread, trading hours (documented in `research/tune.py`) | Research is not the live strategy | Guardian-aware replay; compare to journal decisions |
| **No minimum track record** | 102–327 OOS trades in the key tests | Too short to detect small edges | Require ≥300–500 OOS trades and ≥12 months before promotion |
| **Config reproducibility** | Manifest hashes the config but does not store it | A hash without content is not reproducible | Redacted config snapshot; secrets externalized |

### 4.3 Statistical power: what the samples can and cannot detect

Assume per-trade R has a standard deviation of about 1R (typical for a fixed
stop). The standard error of the mean is `1/√N`; the minimum detectable edge at
80% power (one-sided 5%) is about `2.485 × SE`.

| N trades | SE of mean R | 95% CI half-width | Minimum detectable edge (80% power) |
|---:|---:|---:|---:|
| 100 | 0.100 | 0.196 | 0.25R |
| 300 | 0.058 | 0.113 | 0.14R |
| 500 | 0.045 | 0.088 | 0.11R |
| 1,000 | 0.032 | 0.062 | 0.08R |
| 2,500 | 0.020 | 0.039 | 0.05R |

The Phase 2 OOS sample (327 trades) can detect roughly a 0.14R edge; its 95%
interval for the observed −0.021R is about **[−0.129R, +0.087R]**. The holdout
(102 trades) is wider: **−0.084R [−0.278R, +0.110R]**. Neither rejects zero, and
neither establishes a positive edge. The larger holdout (1,076 trades) is
precise enough to rule out a large positive edge, but serial correlation and
the non-iid trade distribution widen the true interval.

This is why the report says "no demonstrated edge", not "proven no edge". It
also explains why a 0.05R improvement can look real in a 300-trade sample when
it is noise: the sample cannot resolve it. The burden of proof is on the
strategy, and the current point estimates are on the wrong side of zero.

### 4.4 Multiple testing and the winner's curse

The 119 candidates are not independent: they share features, exits and data,
and many differ only in weights or thresholds. The effective number of
independent trials is lower than 119, but it is not one. The validation winner
was selected because it was the best of a negative set; its holdout PF of 0.63
is the honest estimate of that selection. A future study that tests 50 variants
and reports the best one without DSR/PBO is repeating the same mistake with
different numbers.

Minimum standard for the next study:

1. Pre-register the hypothesis, data, features, model class, hyperparameter
   grid, primary metric and gate before looking at the holdout.
2. Count every trial in the registry, including failed and abandoned ones.
3. Use purged CV with embargo inside train/validation; use the holdout once.
4. Report DSR, PBO/CSCV and a block-bootstrap CI for the selected candidate.
5. If the gate fails, publish the failure and do not `--apply`.
6. If the gate passes, require a live PAPER parity period before any size.

## 5. Priority 3 — execution and cost realism

### 5.1 What MT5 actually requires

The Python/EA path should use the platform's own checks rather than
reimplementing them. The relevant primitives:

| Primitive | What it does | Why it matters here |
|---|---|---|
| [`OrderSend`](https://www.mql5.com/en/docs/trading/ordersend) | Sends a trade request; returns retcode/deal/order | The live path's final action; every retcode must be journaled |
| [`OrderCheck`](https://www.mql5.com/en/docs/trading/ordercheck) | Checks funds/parameters before sending; returns margin, free margin, retcode, comment | Catches invalid stops, volume, margin and 10027 before the order is sent |
| [`OrderCalcMargin`](https://www.mql5.com/en/docs/trading/ordercalcmargin) | Margin required for a planned order | Sizing/margin cap should use it, not an approximation |
| [`OrderCalcProfit`](https://www.mql5.com/en/docs/trading/ordercalcprofit) | Profit for a planned order at a given price | Exact P/L for XAUUSD/FX cross-currency cases |
| [Symbol properties](https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants) | `STOPS_LEVEL`, `FREEZE_LEVEL`, `VOLUME_STEP`, `VOLUME_MIN/MAX`, `TICK_VALUE`, `TICK_SIZE`, `FILLING_MODE`, `TRADE_EXEMODE` | Broker constraints change by symbol/account; never hard-code |
| [Trade server return codes](https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes) | 10009 done, 10016 invalid stops, 10021 price off, 10027 autotrading disabled, etc. | The live journal already contains these; classify and alert |
| [`copy_ticks_range`](https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksrange_py) | Tick history with bid/ask/last/volume/flags | Build the real spread/latency/cost distributions |
| [`TimeTradeServer`](https://www.mql5.com/en/docs/dateandtime/timetradeserver) | Broker server time | The trading day and daily-loss reset should use it, not UTC |
| [Strategy Tester](https://www.metatrader5.com/en/terminal/help/algotrading/testing) | OHLC, M1, every tick, real ticks | OHLC/M1 reports are implementation evidence, not edge evidence |

Two concrete gaps in the current code:

* **No `OrderCheck` before `OrderSend`.** `execution/executor.py` validates
  duplicate positions, account `trade_allowed`, free margin and broker step, but
  it does not call `OrderCheck`. The 2 invalid-stop rejects and the 15
  autotrading-disabled rejects in the journal would have been caught earlier
  with a check result logged.
* **The 10027 rejects are client-side, not broker-side.** The MQL5
  `OrderCheck` example maps retcode 10027 to "AutoTrading disabled by client".
  The executor checks `account.trade_allowed` (account permission), not
  `terminal_info().trade_allowed` (terminal AutoTrading button). Add the
  terminal check, a preflight alert and a retry after the operator enables it.

### 5.2 Current cost/replay gaps

| Dimension | Current model | Live reality | Consequence |
|---|---|---|---|
| Spread | Recorded bar spread, floor 20 pts XAUUSD | Tick median 37, p90 52; session/rollover spikes | Understates cost by ~$20–30/trade on XAUUSD |
| Commission | $7/lot round turn | Broker tier/account type may differ; commission on both legs | Understates/overstates by account |
| Swap | Not modeled | Overnight financing, triple Wednesday | Missing for multi-day holds |
| Slippage | Fixed 2 points | Volatility/latency dependent; 10021 price off | Understates in fast markets |
| Fill | Next bar open; no partial-fill probability | Market execution, deviation 20, requotes | Optimistic |
| Stops | Bar OHLC, SL-before-TP, gap open | Broker stops/freeze levels; 10016 invalid stops | Some orders would be rejected or filled differently |
| News | Not in replay | High-impact news filter in live | Research/live divergence |
| Guardian | Not in replay | 3% daily / 15% DD lockout | Replay can show trades the live system would block |
| Hours | Not in replay | `trading_hours_utc: [0, 24]` currently, but configurable | Divergence if changed |
| Time | UTC bars | Broker server time (Europe/Athens, DST) | Day-boundary/session mismatch |

### 5.3 Live execution audit

| Metric | Value | Interpretation |
|---|---:|---|
| Decisions logged | 159 | 2026-10-26 → 2026-12-07 |
| Filled orders | 9 | Far too few for inference |
| Rejected orders | 23 | 14.5% of decisions |
| — retcode 10027 (client autotrading disabled) | 15 | Operational, fixable |
| — retcode 10021 (price off) | 6 | Stale quote/volatile market; needs retry/freshness |
| — retcode 10016 (invalid stops) | 2 | Validate with `OrderCheck` + stops buffer |
| Closed events | 4 | Some fills still open or closed outside the journal |
| Last equity snapshot | ~$100.1k–$100.3k | Near the $100k start; no performance signal |
| Evaluations (since 2026-11-29) | 104 | Instrumentation is recent |

The journal is live; these counts and the equity range are a 2026-12-08
snapshot and will change as the runner appends.

The journal is useful for operations, not for edge validation. It does show
that the execution path is not yet boring: a fifth of decisions are rejected,
and most of those are a terminal-state problem rather than a market problem.

### 5.4 Recommendations

1. **Add `OrderCheck` before every `OrderSend`.** Log `retcode`, `comment`,
   `margin`, `margin_free` and `margin_level`. Reject locally with a typed
   reason if the check fails; do not send and hope.
2. **Add terminal and account preflight.** Check
   `terminal_info().trade_allowed`, `account_info().trade_allowed`, symbol
   `trade_mode`, market session and quote freshness. Alert on 10027.
3. **Build a tick-derived cost model.** For each symbol and session, store the
   distribution of spread (median, p90, p99), slippage, time-to-fill and
   rejection rate. Replace the single floor with a per-session distribution.
4. **Model latency and fill probability.** At minimum, delay fills by 100–300ms
   and reject a configurable fraction when the price moves beyond deviation;
   stress with 1–2 second latency. The current fixed 2-point slippage is not a
   fill model.
5. **Make the spread gate dynamic.** The 80-point XAUUSD gate is nearly
   non-binding. Gate on a rolling percentile (e.g., spread > p90) or, better,
   on expected move / round-trip cost. Do not raise the gate to "allow more
   trades"; lower the trade count if the cost ratio is bad.
6. **Audit broker constraints per symbol.** Record stops/freeze levels, volume
   step/min/max, tick value/size, filling mode, execution mode, margin rate,
   swap long/short and commission tier. The current demo shows zeros for
   stops/freeze; other accounts will not.
7. **Use real ticks for any edge claim.** EA Strategy Tester reports with
   OHLC/M1 and zero commission remain implementation evidence only. If real
   ticks are unavailable for the period, say so and downgrade the claim.

## 6. Priority 4 — risk and operations

### 6.1 Guardian semantics

| Control | Current behavior | Problem | Recommendation |
|---|---|---|---|
| Daily loss 3% | Locks out until next UTC day | Trading day is broker server time, not UTC; reset can occur mid-session | Reset at broker server midnight via `TimeTradeServer`; log both clocks |
| Max drawdown 15% | Locks out until next UTC day, then auto-resumes | A 15% drawdown is a terminal event, not a one-day pause | Persist until manual reset; require a written post-mortem |
| Peak equity | `MAX(equity)` from account-wide `equity_log` | Manual trades/deposits/withdrawals/other EAs distort the peak | Use bot-only equity or adjust for external cash flows |
| Daily P/L | Bot-only realized + floating by magic | Good isolation, but inconsistent with account-wide DD | Document the scope; use bot-only for both or account-wide for both |
| Failure mode | Account snapshot unavailable → entries paused (fail closed) | Good | Keep; add alerting |
| Manual reset | Dashboard/API can clear the halt | An operator can resume after a 15% DD | Require a two-step confirmation and log the reason |

### 6.2 Portfolio risk gaps

`max_positions=2` and `max_open_same_symbol=1`, with a per-position notional
leverage cap of 2.5×, do not bound aggregate risk. Two correlated positions can
be 5× gross, and XAUUSD/EURUSD/GBPUSD all carry USD exposure. There is no
portfolio heat cap (sum of open risk to stops), no correlation-adjusted cap, no
daily trade cap and no loss-streak throttle.

Add:

* **Portfolio heat:** sum of open risk (stop distance × volume × tick value)
  ≤ 1–2% of equity, across all positions.
* **Correlation cap:** treat XAUUSD + EURUSD + GBPUSD as one USD-linked bucket
  for exposure purposes; cap the bucket.
* **Daily trade cap:** e.g., 3–5 entries/day total, aligned with the cost
  arithmetic in section 3.1.
* **Loss-streak throttle:** after 3 consecutive losses or a −2R day, halve
  risk until the next server day. This is a cost/psychology control, not an
  edge.
* **Hard kill switch:** 15% DD → flatten and require manual reset; 3% daily →
  pause until next server day; repeated 10027/10021 → pause and alert.

### 6.3 Secrets and configuration hygiene

`config.json` is untracked and gitignored, but it still contains an `llm`
section with `enabled: true` and an inline `api_key` even though the Gemini/LLM
path was removed on 2026-12-06. The value is not reproduced here. Rotate the
key, remove the section, and move any future secrets to an environment variable
or a key file outside the repository. A gitignored file can still leak through
backups, screenshots or a mistaken force-add. The stale section is also
misleading: a reader could think the LLM is still part of the live path.

### 6.4 Operational strengths to preserve

* Two-way reconciliation (`missing_at_broker`, `missing_in_python`).
* A full terminal/EA restart with an open position, exercised in PAPER.
* Atomic config writes with validation and a backup before `--apply`.
* Fail-closed guardian behavior on account-snapshot errors.
* Journaling of every retcode, including failures.

Add chaos tests for: disconnect mid-send, partial fill, requote, SL-modify
rejection, server-day rollover, clock skew, stale tick, margin call, and
terminal AutoTrading toggled off.

## 7. Priority 5 — data and infrastructure

### 7.1 Data inventory and limits

| Dataset | Coverage | Use | Limitation |
|---|---|---|---|
| M15 broker bars, 4 symbols | 7,980 bars each, 2026-06-22 → 2026-10-26 | Main replay/tune | ~83 days of 24h; one regime |
| XAUUSD M15 | 12,000 bars, 2026-05-06 → 2026-11-12 | Phase 2 walk-forward | ~125 days; still short |
| Holdout bars | 1,918 bars, 2026-09-25 → 2026-10-26 | One-shot holdout | Reused across spread scenarios |
| XAUUSD ticks | 10.1M ticks, holdout only | Spread audit | No train/validation ticks; broker retention starts Aug 2026 |
| Bar spread field | Per-bar recorded spread | Replay floor/spread | Median 10 vs tick 37; correlation 0.52 |
| Live journal | 159 decisions, 9 fills | Ops/funnel | Too small for edge inference |

The broker's tick retention is a clock: every month without a tick store is a
month that cannot be replayed with realistic costs. Capture ticks now, even if
the current research does not use them.

### 7.2 Time and session alignment

The tick audit converts UTC bars to the broker's Europe/Athens M15 slot with DST
awareness, which is the right idea. The live code's guardian uses UTC days.
Those two clocks can disagree at the boundary. Standardize:

* broker server time (`TimeTradeServer`) for trading day, daily loss reset,
  session filters and swap;
* UTC for logs, storage and cross-system joins;
* explicit DST handling in the converter;
* a startup log line with both clocks and the offset.

### 7.3 Research/live parity

The tuning study replays cached quant votes; the live path adds Kronos, the
news filter, the guardian, spread gates and trading hours. `research/tune.py`
documents that news, guardian, max-spread and hours are not modeled. That means
the thing studied is not the thing traded.

Build a **decision replay** from `evaluations`, `decisions` and `events`:

1. For each closed bar, reconstruct the agent votes, Kronos forecast, risk gate,
   spread gate and guardian state.
2. Compare the replayed action to the journaled action at each stage.
3. Report stage-level parity (agents, Kronos, signal, risk, execution).
4. Require ≥95% parity before using a backtest to justify a live change.

This is more valuable than another indicator because it tells you whether the
research is measuring the live system at all.

### 7.4 Kronos governance

Kronos is a foundation model for financial K-lines (arXiv:2508.02739). The local
vendor README and `agents/kronos_agent.py` show the integration: ensemble runs,
median path, agreement, OOD guard and a `min_move_atr` threshold. The issues are
governance, not the model's existence:

* It is absent from the 119-candidate study and the holdout, so its net
  contribution is unmeasured.
* Its weight (1.1) is the largest single weight, so an unmeasured component has
  the largest vote.
* The OOD threshold (10% relative path move) is too loose for 16 M15 bars; it
  will rarely abstain.
* The scorecard grades forecasts but does not adapt the weight.
* `pred_len=16` is four hours on M15; the rest of the signal stack is
  bar-by-bar. The horizons may not match.

Do: shadow mode (weight 0 in research, log forecasts), ablation with/without
Kronos, calibration (reliability/Brier), OOD threshold at the 99th percentile of
16-bar path moves, and a cost-aware `min_move_atr` (e.g., ≥3× round-trip
spread). Do not tune Kronos on the current holdout.

### 7.5 Observability and reproducibility

Keep the manifest. Extend it with:

* an append-only trial registry (candidate, code hash, data hash, costs,
  metrics, timestamp, holdout access);
* a redacted config snapshot (secrets removed);
* a data catalog with checksums and coverage;
* dashboards for spread percentiles, rejection codes, slippage, fill rate,
  guardian state and stage funnel;
* a daily report that states whether the system is flat, paper, or halted.

## 8. Prioritized roadmap

Ranked by expected value / effort, with a deliberate bias toward stopping the
bleed and making the next alpha test trustworthy. Effort: S < 1 day, M = 1–5
days, L = 1–4 weeks, XL > 1 month. EV/risk are qualitative.

| Rank | Action | Why (hypothesis) | Experiment / gate | Effort | EV | Risk |
|---:|---|---|---|---|---|---|
| 1 | **XAUUSD-only + turnover cap** | FX is negative-expectancy; frequency multiplies cost | Replay XAUUSD only with 3–5 entries/day; gate: PF ≥ 1.00 after tick median, max DD < 15R, or keep flat | S | High (loss avoidance) | Low |
| 2 | **Hard risk controls** | Guardian DD halt auto-resumes daily; no portfolio heat cap | Persist DD halt until manual reset; broker-day daily reset; portfolio heat ≤ 2%; chaos tests | S–M | High (tail risk) | Low |
| 3 | **Trial registry + purged CV + DSR/PBO/SPA** | Current research cannot distinguish skill from selection | Re-run 119 grid with purge/embargo, DSR, PBO, SPA; gate: DSR > 0, PBO < 0.2 for any candidate | M | High (validity) | Low |
| 4 | **Tick cost + live-parity replay** | Research understates costs and omits live gates | Per-session tick spreads, latency/fill model, guardian/news/hours; gate: replay within ±20% of journal | M–L | High (validity) | Medium |
| 5 | **Tick/quote data lake + decision replay** | No tick store; research/live paths differ | Capture ticks/quotes; reconstruct journal decisions; gate: ≥95% stage parity | M | High (enabler) | Low |
| 6 | **Session/volatility edge scan** | Edge may exist only when expected move ≫ cost | Pre-registered 2D scan with stationary bootstrap; gate: one cell with lower 95% CI > 0 after costs, ≥150 trades | M | Medium–High | High (multiple testing) |
| 7 | **Exit-policy ablation** | Partial/BE/trail may truncate the right tail | Pre-register no-BE, no-partial, fixed 2R/3R, trail-after-1.5R; gate: ≥ +0.05R/trade, ≥300 trades, DSR > 0 | S–M | Medium | Medium |
| 8 | **Meta-labeling pilot** | Precision filter may lift the existing signal over costs | Triple-barrier, purged CV, calibrated probabilities; gate: OOS > 0.05R after tick p90, PF ≥ 1.10, DSR > 0, PBO < 0.2, ≥300 trades | L | High (if it works) | High |
| 9 | **Kronos ablation/calibration** | 1.1 weight is unvalidated; OOD 10% is too loose | Shadow mode, ablation, calibration, p99 OOD; gate: adds ≥0.03R net or disable | M | Medium | Medium |
| 10 | **Slower-horizon TSMOM/vol targeting** | M15 is too noisy/costly; daily/weekly may have better cost-adjusted expectancy | 5–10 years H1/D1; pre-register lookbacks; gate: Sharpe > 0.5 after costs, DSR > 0, PBO < 0.2 | L–XL | Medium | High |

Sequencing: do 1–2 immediately (they reduce the loss rate and tail risk without
new alpha), then 3–5 (they make the next result trustworthy), then 6–8 (the
actual edge search), then 9–10. Do not start 8 before 3–5; a meta-labeler
trained on an unvalidated label set is a faster way to overfit, not a way to
find an edge.

## 9. Do not do

* **Do not promote to live.** The system is PAPER/demo and the evidence is
  negative after costs.
* **Do not reweight the five agents on the current holdout.** The 119-candidate
  grid already found 0 positive in-sample; another grid is a multiple-testing
  machine.
* **Do not add symbols or raise `max_positions` to "diversify".** FX is worse
  per trade and correlated through USD; more symbols add cost and complexity.
* **Do not increase frequency or leverage to recover losses.** Cost drag scales
  linearly with turnover; a zero edge scales to zero, minus costs.
* **Do not tighten stops to raise the win rate.** The payoff math is the
  constraint; a higher win rate with a smaller average win can be worse.
* **Do not trust MT5 Strategy Tester OHLC/M1 results as edge evidence.** Use
  real ticks and commission, or label them implementation evidence.
* **Do not use iid bootstrap p-values for a promotion decision.** Trades are
  serially correlated; use stationary/block bootstrap.
* **Do not tune Kronos on the current holdout or increase its weight without an
  ablation.** It is unmeasured and currently the largest single vote.
* **Do not add an LLM/news sentiment layer before the core edge is positive.**
  It adds degrees of freedom, latency and a new failure mode.
* **Do not treat the old +$14,116.92 XAUUSD result as a baseline.** It was
  inflated by impossible fills.
* **Do not commit `config.json`.** It is untracked for a reason; it also
  contains a stale credential that should be rotated and removed.

## 10. Uncertainty and statistical power

### 10.1 Evidence grades

| Grade | Meaning | Examples in this report |
|---|---|---|
| **A — measured locally** | Reproduced from the cited replay/report | +$743.74 zero-cost XAUUSD; −$15,631.33 costed; 24 impossible fills; 119 candidates; 0 positive train; tick median 37 |
| **B — inferred locally** | Arithmetic or code reading from A | 0.06–0.09R cost per trade; 43.3% XAUUSD breakeven; 0.45–0.68%/day per symbol at current frequency (1–3%/day for a multi-symbol book); guardian resets next UTC day |
| **C — external evidence / hypothesis** | Papers or plausible mechanisms, not tested here | Slower-horizon momentum; volatility targeting; meta-labeling; order-flow effects; alternative data |

### 10.2 What we know, what is likely, what is unknown

**Known (A):**

* The old XAUUSD profit was an execution artifact.
* In this sample, costs exceed the gross edge for every book.
* FX is materially worse than XAUUSD.
* The 119-candidate study found no positive candidate in-sample.
* The live journal is too small to infer performance.

**Likely (B):**

* The current M15 feature set has approximately zero gross edge.
* High turnover is a structural drag, not a tuning issue.
* Exit management and non-independent agents contribute to the flat result.
* The guardian's daily DD reset and the lack of portfolio heat are tail risks.
* The research/live parity gap is large enough to invalidate small positive
  backtests.

**Unknown (C):**

* Whether a slower horizon, session filter or meta-labeler has a real edge.
* Whether the current result is regime-specific; 4–6 months cannot tell.
* The true live slippage/fill distribution; 9 fills cannot tell.
* Kronos's net contribution.
* Whether a 0.02–0.05R true edge exists and is being missed by underpowered
  tests.

### 10.3 Statistical honesty

* **Absence of evidence is not evidence of absence.** The current samples can
  reject a large edge; they cannot reject a small one. But the burden of proof
  is on the strategy, and the observed point estimates are negative after costs.
* **The winner's curse is real.** 119 trials, a short validation window and a
  reused holdout mean the selected PF is biased upward, not downward. The
  holdout PF of 0.63 is the honest number.
* **Serial correlation matters.** Trades overlap in time; iid bootstrap
  understates drawdown and overstates significance. Block bootstrap is the
  minimum fix.
* **Costs are a distribution, not a constant.** The tick median/p90 spread
  range is the right framing; a single 20-point floor is not.
* **Regime coverage is thin.** The sample is one gold regime, one broker feed
  and one account type. A strategy that only works in this window is not a
  strategy.

### 10.4 What would make a positive result credible

At minimum:

1. A pre-registered hypothesis and a holdout that has not been touched.
2. ≥300 out-of-sample trades (preferably 500+) and ≥12 months.
3. Net expectancy > 0 after tick-p90 costs, with a block-bootstrap lower 95%
   bound > 0.
4. PF ≥ 1.10 and a payoff distribution consistent with the claimed edge.
5. DSR > 0 and PBO < 0.2 for the selected candidate.
6. A live-parity replay that matches the journal at ≥95% of stages.
7. A PAPER period with fill/slippage behavior consistent with the model.

**Bottom line before the experiments:** **NO CHANGE.** The system has no
demonstrated gross edge, costs are decisive, FX is worse than XAUUSD, and the
research pipeline cannot yet distinguish a small edge from selection noise.
Keep it in PAPER/demo, cut turnover, harden the risk controls, and run the five
pre-registered experiments before considering any promotion.

## 11. Next five experiments

These are the immediate sequence. Each has a timebox, a dataset, a primary
metric and a pass/fail gate. "Fail" means record the result and stop; do not
tune on the holdout.

| # | Experiment | Timebox | Data | Primary metric | Pass gate | Fail action |
|---:|---|---|---|---|---|---|
| 1 | **Cost-aware entry filter** | 3 working days | Existing M15 caches; tick spread distribution for holdout | Net expectancy after tick median | > 0 with ≥150 trades, PF ≥ 1.05, block-bootstrap lower 95% CI > 0 | Drop the filter; no config change |
| 2 | **XAUUSD-only + turnover cap** | 2 working days | Existing M15 | Net P/L, PF, max DD, cost/day | PF ≥ 1.00 after tick median, max DD < 15R; or document the cost floor | Keep flat; do not re-enable FX |
| 3 | **Purged CV + DSR/PBO harness** | 5 working days | Same 119 grid | Correctness/reproducibility; DSR/PBO | Reproduces known negative result; DSR/PBO computed; future candidates gated | Fix the harness before any alpha work |
| 4 | **Exit-policy ablation** | 5 working days | Existing M15; holdout once | Expectancy, PF, tail ratio, max DD | ≥ +0.05R/trade vs baseline, ≥300 trades, DSR > 0 | Keep live exits; record why |
| 5 | **Meta-labeling pilot** | 10 working days | Existing M15 + tick costs; purged CV | OOS expectancy after tick p90 | > 0.05R, PF ≥ 1.10, DSR > 0, PBO < 0.2, ≥300 trades, lower CI > 0 | Abandon; do not tune on holdout |

### Experiment 1 — cost-aware entry filter

**Hypothesis:** requiring expected move to be a multiple of round-trip cost
removes trades whose edge cannot pay for themselves.

**Method:** pre-register `k ∈ {1.5, 2.0, 2.5}` where `expected_move` is a
conservative proxy (e.g., ATR × planned holding horizon, or the signal's
estimated move). At entry, require `expected_move ≥ k × (spread + slippage +
commission)`. Change nothing else. Evaluate on train/validation; replay the
holdout once for the pre-registered best `k`.

**Pass:** holdout net expectancy > 0 after tick median, ≥150 trades, PF ≥ 1.05,
block-bootstrap lower 95% CI > 0.

**Fail:** no filter; record the result. A filter that only reduces losses is
not an edge.

### Experiment 2 — XAUUSD-only + turnover cap

**Hypothesis:** the FX books are negative-expectancy and the current frequency
is inconsistent with the cost budget.

**Method:** replay XAUUSD only, with a hard cap of 3–5 entries/day and a
1–4 hour cooldown. Compare to the current 4-symbol book and to XAUUSD with the
current frequency. Do not add new signals.

**Pass:** PF ≥ 1.00 after tick median and max DD < 15R; or, if still negative,
the experiment quantifies the cost floor and supports keeping the system flat.

**Fail:** keep flat; do not re-enable FX or raise frequency.

### Experiment 3 — purged CV + DSR/PBO harness

**Hypothesis:** the current harness cannot distinguish a real edge from the
best of many trials.

**Method:** implement purged K-fold with embargo ≥ the label horizon, CPCV/PBO
(CSCV), Deflated Sharpe with the trial count/skew/kurtosis, and a White/Hansen
SPA test. Re-run the 119 grid. The goal is a correct measurement tool, not a
new strategy.

**Pass:** the harness reproduces the known negative result; DSR/PBO/SPA are
reported; a future candidate cannot reach the holdout without DSR > 0 and
PBO < 0.2.

**Fail:** fix the harness before any alpha work.

### Experiment 4 — exit-policy ablation

**Hypothesis:** partial/BE/trail may truncate the right tail; a simpler exit may
preserve more of the gross edge.

**Method:** pre-register variants: no breakeven, no partial, fixed 2R, fixed 3R,
trail only after 1.5R. Keep entries identical. Evaluate on train/validation;
replay the holdout once for the best pre-registered variant.

**Pass:** ≥ +0.05R/trade vs baseline, ≥300 trades, DSR > 0.

**Fail:** keep live exits; record the result. The 119 grid already tested
no-partial, wider-TP and no-trail, so this is a targeted test of BE removal and
fixed-R exits, not a re-run of the same grid.

### Experiment 5 — meta-labeling pilot

**Hypothesis:** a calibrated classifier can raise the precision of the existing
primary signal enough to clear costs.

**Method:** triple-barrier labels (e.g., 1.5R profit, 1R loss, 16-bar max
holding), purged CV with embargo, features from agent votes/ATR/session/spread
and simple price context. Models: logistic regression, gradient boosting,
random forest. Calibrate probabilities; bet only above a pre-registered
threshold. Keep the primary signal as the gate; the model decides take/skip and
size, not direction.

**Pass:** OOS expectancy > 0.05R after tick p90, PF ≥ 1.10, DSR > 0, PBO < 0.2,
≥300 trades, block-bootstrap lower 95% CI > 0.

**Fail:** abandon; do not tune on the holdout.

**Parallel track (not one of the five):** Kronos shadow ablation and
guardian-aware replay. Run them alongside experiment 3–4 because they improve
measurement; do not let them delay the five gates.

## 12. References

### 12.1 Primary platform documentation

1. MetaQuotes, *MQL5 Reference — OrderSend*.
   <https://www.mql5.com/en/docs/trading/ordersend>
2. MetaQuotes, *MQL5 Reference — OrderCheck*.
   <https://www.mql5.com/en/docs/trading/ordercheck>
3. MetaQuotes, *MQL5 Reference — OrderCalcMargin*.
   <https://www.mql5.com/en/docs/trading/ordercalcmargin>
4. MetaQuotes, *MQL5 Reference — OrderCalcProfit*.
   <https://www.mql5.com/en/docs/trading/ordercalcprofit>
5. MetaQuotes, *MQL5 Reference — Symbol Properties*.
   <https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants>
6. MetaQuotes, *MQL5 Reference — Trade Server Return Codes*.
   <https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes>
7. MetaQuotes, *MQL5 Reference — copy_ticks_range*.
   <https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksrange_py>
8. MetaQuotes, *MQL5 Reference — TimeTradeServer*.
   <https://www.mql5.com/en/docs/dateandtime/timetradeserver>
9. MetaQuotes, *MetaTrader 5 Help — Strategy Testing*.
   <https://www.metatrader5.com/en/terminal/help/algotrading/testing>

### 12.2 Methods and market evidence

10. Bailey, D. H., & López de Prado, M. (2014). The Deflated Sharpe Ratio:
    Correcting for Selection Bias, Backtest Overfitting and Non-Normality.
    *The Journal of Portfolio Management*, 40(5), 94–107.
    <https://doi.org/10.3905/jpm.2014.40.5.094>
11. Bailey, D. H., Borwein, J. M., López de Prado, M., & Zhu, Q. J. (2016).
    The Probability of Backtest Overfitting. *The Journal of Computational
    Finance* (2016). <https://doi.org/10.21314/jcf.2016.322>
12. López de Prado, M. (2018). *Advances in Financial Machine Learning*.
    Wiley. ISBN 978-1-119-48208-6. (Purged K-fold, embargo, CPCV,
    meta-labeling, triple-barrier.)
13. Joubert, J. (2022). Meta-Labeling: Theory and Framework. *The Journal of
    Financial Data Science*, 4(3), 31–44.
    <https://doi.org/10.3905/jfds.2022.1.098>
14. Harvey, C. R., Liu, Y., & Zhu, H. (2016). … and the Cross-Section of
    Expected Returns. *The Review of Financial Studies*, 29(1), 5–68.
    <https://doi.org/10.1093/rfs/hhv059>
15. Harvey, C. R., & Liu, Y. (2015). Backtesting. *The Journal of Portfolio
    Management*, 42(1), 13–28. <https://doi.org/10.3905/jpm.2015.42.1.013>
16. White, H. (2000). A Reality Check for Data Snooping. *Econometrica*,
    68(5), 1097–1126. <https://doi.org/10.1111/1468-0262.00152>
17. Hansen, P. R. (2005). A Test for Superior Predictive Ability. *Journal of
    Business & Economic Statistics*, 23(4), 365–380.
    <https://doi.org/10.1198/073500105000000063>
18. Politis, D. N., & Romano, J. P. (1994). The Stationary Bootstrap. *Journal
    of the American Statistical Association*, 89(428), 1303–1313.
    <https://doi.org/10.1080/01621459.1994.10476870>
19. Lo, A. W. (2002). The Statistics of Sharpe Ratios. *Financial Analysts
    Journal*, 58(4), 36–52. <https://doi.org/10.2469/faj.v58.n4.2453>
20. Moskowitz, T. J., Ooi, Y. H., & Pedersen, L. H. (2012). Time Series
    Momentum. *Journal of Financial Economics*, 104(2), 228–250.
    <https://doi.org/10.1016/j.jfineco.2011.11.003>
21. Moreira, A., & Muir, T. (2017). Volatility-Managed Portfolios. *The
    Journal of Finance*, 72(4), 1611–1644.
    <https://doi.org/10.1111/jofi.12513>
22. Osler, C. L. (2003). Currency Orders and Exchange Rate Dynamics: An
    Explanation for the Success of Technical Analysis. *The Journal of
    Finance*, 58(5), 1791–1819.
    <https://doi.org/10.1111/1540-6261.00588>
23. Arnott, R., Harvey, C. R., & Markowitz, H. (2019). A Backtesting Protocol
    in the Era of Machine Learning. *The Journal of Financial Data Science*,
    1(1), 64–74. <https://doi.org/10.3905/jfds.2019.1.064>
24. Bailey, D. H., Borwein, J. M., López de Prado, M., & Zhu, Q. J. (2014).
    Pseudo-Mathematics and Financial Charlatanism: The Effects of Backtest
    Overfitting on Out-of-Sample Performance. *Notices of the American
    Mathematical Society*, 61(5), 458–471.
    <https://doi.org/10.1090/noti1105>
25. Kronos: A Foundation Model for the Language of Financial Markets (2025).
    arXiv:2508.02739. <https://arxiv.org/abs/2508.02739>; local model card:
    `vendors/Kronos/README.md`.

### 12.3 Local evidence

* `docs/reports/upgrade-performance-reliability.md` — corrected replay, cost
  sensitivity, fill artifact, 119-candidate study, tick holdout, verdict.
* `docs/reports/phase2_walkforward_2026-11-12.md` — folds, OOS/holdout, Monte
  Carlo, sensitivity, gates.
* `docs/reports/walkforward_2026-11-12.txt` / `.json` — exact values.
* `state/tuning_result.json` — 119 candidates, split dates, per-symbol holdout,
  gates, manifest.
* `state/backtest_report.json` — per-agent `edge_atr` diagnostics.
* `state/agents.sqlite` — decisions, events, equity log, evaluations.
* `research/backtest.py` — next-bar fills, gap fills, SL-before-TP, partial/BE/
  trail, commission/slippage/spread floor.
* `research/tune.py` — chronological split, 119 grid, frequency floor, holdout
  gates, primary-symbol gate, manifest.
* `research/horizon_edges.py` — per-agent train/validation horizon scan.
* `agents/quant.py` — five agents, weights, `tanh` consensus, threshold.
* `agents/kronos_agent.py` — ensemble, agreement, OOD, `min_move_atr`.
* `core/kronos_score.py` — forecast grading/scorecard.
* `agents/risk_agent.py` — sizing, leverage/margin caps, spread gate.
* `execution/executor.py` — order path, duplicate/margin guards, retcode
  journaling.
* `execution/guardian.py` — daily loss, drawdown, UTC-day lockout.
* `core/state_store.py` — equity log and peak equity.
* `config.json` — untracked live config; contains a stale `llm` section with a
  credential (not reproduced here). Rotate/remove.
* `PROJECT_AUDIT.md`, `UPGRADE_ROADMAP.md` — known gaps and planned Phase 4/5
  work.
