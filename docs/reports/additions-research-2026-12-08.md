# Additions research — what to add to a system that has not yet found an edge

**Date:** 2026-12-08
**Branch:** `upgrade/performance-reliability` @ `3ad1e1f`
**Scope:** Read-only survey of components that could be added to the live MT5 system, analogous to the Kronos foundation-model forecaster. Covers forecasting models, alternative data, ML/statistical add-ons, execution/microstructure, portfolio/risk, backtesting/data infrastructure, and statistical power. No orders, config changes, runner changes, Strategy Tester runs or commits were made.
**Verdict:** Do not add another forecasting model yet. The highest-EV additions are measurement and validation infrastructure: (1) fill/slippage/`OrderCheck` instrumentation, (2) a real Kronos ablation with horizon-correct grading and an ATR-relative OOD guard, (3) a trial registry with purged/embargoed CV and DSR/PBO, (4) correlated-exposure and reconciliation controls, and (5) a pre-registered session/regime scan that feeds a meta-labeling pilot. Every new predictor should enter through an offline benchmark harness, never straight into the live consensus.
**Status:** Research only. This file is the only change.

---

## Executive summary

- **The binding constraint is cost, not model capacity.** Local replay: XAUUSD M15 earns **+$743.74** at zero cost over 1,292 trades (PF 1.00) and **−$15,631.33** once realistic costs are applied (PF 0.96). Four symbols aggregate to **−$30,612.23** zero-cost (PF 0.95) and **−$169,408.83** costed (PF 0.75). A better price forecaster only helps if it raises gross edge enough to clear roughly one round-trip cost per trade. Nothing in the current evidence says it will.
- **The one forecaster already live has never been validated.** `weight_kronos` is **1.1**, higher than momentum (0.9) and breakout (1.0), yet Kronos is absent from the 119-candidate study and the holdout. The live scorecard grades the *next bar* while the model predicts **16 bars**, and the OOD cap (`max_path_move_pct=0.1`, i.e. 10%) cannot trigger on M15 gold. This is the cheapest high-EV fix in the repository.
- **Published evidence for off-the-shelf time-series foundation models (TSFMs) in finance is weak.** GIFT-Eval standardises the benchmark but is mostly non-financial and low-frequency. A 2025 study finds off-the-shelf TSFMs generally poor and finance-native pre-training helpful only for long-horizon *gross* portfolio performance. A 2026 study finds TSFMs beat a random walk only sparsely. None of this supports adding TimesFM, Chronos or Moirai as live voters.
- **Cheap baselines still belong in the toolkit.** Ridge on causal features, ARIMA/ETS, VAR and a random-walk benchmark cost almost nothing and answer whether a complex model earns its keep. They belong in a benchmark harness, not the live consensus.
- **Conditioning data is more promising than another price forecaster, but mostly at daily/weekly horizons:** FRED 10-year TIPS real yield (`DFII10`), broad dollar (`DTWEXBGS`), CFTC COT gold (`088691`), World Gold Council ETF flows, and Cboe GVZ/VIX. COT is Tuesday-as-of and released Friday 15:30 ET — a regime variable, not an M15 signal.
- **The most plausible alpha addition is meta-labeling on top of the existing five-agent consensus.** Keep the primary signal, learn P(win) with a small LightGBM, and use it to filter or size. It must be evaluated with purged/embargoed CV and a trial registry or it will manufacture false discoveries.
- **Execution work is alpha-equivalent here.** At roughly one round-trip cost per trade, a 20% reduction in effective cost is worth more than most feature ideas. Start by logging requested vs filled price, spread at send, latency, and full `order_check` output.
- **Statistical power is the hard limit.** Detecting a 0.05 per-trade Sharpe at 80% power needs ~3,140 trades; at ~2.5 trades/day that is ~5 years. A 0.10 edge needs ~785 trades (~1.3 years). The live sample (9 fills) has a standard error of ~0.33R — it cannot distinguish a good system from a bad one.
- **Do not add:** another LLM layer, RL, exotic deep nets, new TSFMs as live voters, TimeGPT, more symbols, higher leverage, untested sentiment feeds, ArcticDB, backtrader, zipline-reloaded, risk parity across four correlated USD bets, or a feature store.

### Top five, in dependency order

1. Instrument fills, slippage, latency and `OrderCheck` results.
2. Run a shadow Kronos ablation with 1/4/16-bar grading, calibration and an ATR-relative OOD guard.
3. Add a trial registry, purged/embargoed CV, and DSR/PBO/SPA across trial families.
4. Add correlated-exposure caps and broker/local reconciliation.
5. Pre-register a session/volatility regime scan; feed survivors into a meta-labeling pilot.

---

## 0. Evidence standard and scoring

### 0.1 What counts as evidence

| Label | Meaning |
|---|---|
| **Local** | Produced by this repository's replay, backtest or live journal. Quoted, not re-run for this report. |
| **External primary** | Official documentation, repository, model card, paper, regulator or vendor page. URL given. |
| **Estimate** | My judgement, marked †. Vendor prices that could not be read from a static page must be confirmed before purchase. |

The important distinction is between *external evidence about a model class* and *local evidence about this system*. No external benchmark, including GIFT-Eval, is evidence that a model has an edge on XAUUSD M15 after this broker's spread and commission.

### 0.2 Local baseline

Quoted from `docs/reports/improvement-research-2026-12-08.md` and `docs/reports/upgrade-performance-reliability.md`:

| Measurement | Result | Implication |
|---|---|---|
| XAUUSD M15 replay, 1,292 trades, zero cost | +$743.74, PF 1.00 | Gross edge is approximately zero |
| Same replay, realistic cost | −$15,631.33, PF 0.96 | Costs are the difference between flat and losing |
| Four-symbol aggregate, zero cost | −$30,612.23, PF 0.95 | FX dilutes rather than diversifies |
| Four-symbol aggregate, costed | −$169,408.83, PF 0.75 | The cost problem compounds across symbols |
| 119-candidate study | 0 positive on train **and** validation | The grid did not find a robust configuration |
| Holdout winner | −$58,527.61, PF 0.63 | Selection did not generalise |
| Old "+$14,116.92" baseline | Included 24 impossible stop fills worth +$19,552.20 | Execution realism was flattering the system |
| FX holdout average R | −0.22 to −0.31 | No FX edge in the tested period |
| Live journal | 159 decisions, 9 fills, 23 rejects (15× 10027, 6× 10021, 2× 10016) | Operational rejects dominate the live sample |
| Kronos live config | `weight_kronos=1.1`, `pred_len=16`, `ensemble_runs=3`, `min_agreement=0.6`, `max_path_move_pct=0.1` | Highest-weighted voter, never ablated |

### 0.3 Scoring

- **EV (1–5):** probability-weighted improvement in *costed expectancy* or reduction in risk of ruin. It is not expected dollar profit.
- **Effort:** S ≈ days, M ≈ 1–3 weeks, L ≈ 1–2 months, XL ≈ a quarter or more.
- **Score:** EV / effort (S=1, M=2.5, L=4, XL=5). Score ranks research priority, not importance.
- **Gate:** the pre-registered condition that decides keep/discard. A candidate without a gate is a hobby.

---

## 1. Forecasting and foundation models

### 1.1 What the external evidence actually says

Three results frame the whole section:

1. **GIFT-Eval** (arXiv:2410.10393) is the most useful neutral benchmark: 23 datasets, ~144k series, 17 baselines, standardised probabilistic metrics. It establishes that TSFMs can be compared, not that they have a financial edge. Most constituent datasets are not intraday FX or gold.
2. **"Off-the-shelf TSFMs in finance"** (arXiv:2511.18578) finds that off-the-shelf TSFMs generally perform poorly on financial tasks; finance-native pre-training helps long-window *gross* portfolio performance, and even then there is no consistent outperformance. This is the closest published result to the Kronos thesis, and it is cautious.
3. **"TSFMs versus random walk"** (arXiv:2606.27100) finds TSFMs beat a random walk only sparsely. Pre-trained TSFMs win 8 of 10 tasks against N-BEATS/N-HiTS/PatchTST/iTransformer/KAN, but the gains are small; only Chronos on AMZN and Moirai-2.0 on GOOG reject inferior accuracy at the study's threshold.

The practical conclusion: **a TSFM is a hypothesis generator, not an edge.** Treat any of them as a challenger that must beat a random-walk and a ridge baseline on costed, out-of-sample trades before it gets a vote.

### 1.2 Model-by-model assessment

| Model | What it predicts / I/O | License and maturity | Cost / latency | Intraday financial evidence | Fit for M15 XAUUSD | Verdict |
|---|---|---|---|---|---|---|
| **Kronos** (incumbent) | 16-bar OHLC path from 512-bar context; returns direction, path, agreement | MIT; 24.7M (small) / 102.3M (base); active 2025; vendored | CPU-capable; 3-run ensemble takes seconds | No independent intraday XAUUSD evidence; local unvalidated | Already live at weight 1.1 | **Validate before keeping** |
| **TimesFM 2.5 / 3.0** | Univariate quantile forecasts; 3.0 adds multivariate/covariates | Code Apache-2.0; 2.5 weights Apache-2.0; **3.0 weights non-commercial**; Google Research, active | 200M; vendor benchmark 11.1 ms on M4 Max (batch 1, ctx 512, horizon 64) | None specific; GIFT-Eval only | Zero-shot challenger, CPU/GPU | Benchmark only; do not ship 3.0 weights |
| **Chronos-2 / 3 / Bolt** | Quantile forecasts; 2.0 zero-shot multivariate/covariates; 3.0 adds text steering | Apache-2.0; AWS; active; Chronos-3 current (Dec 2026) | 25M–1.5B; Bolt up to 250× faster and 20× more memory-efficient than original | None specific; GIFT-Eval | Cheapest credible challenger | Benchmark after harness exists |
| **Moirai 1.1 / 2.0** | Patch-based, arbitrary context/horizon; 2.0 supports covariates | Apache-2.0; Salesforce; active; Moirai-2.0-R-small (Aug 2025) | small/base/large; GPU optional | None specific | Challenger with covariates | Benchmark only |
| **Lag-Llama** | Probabilistic univariate, any frequency | Apache-2.0; last substantive update Jun 2024 | ~200M†; CPU slow | None | Weak; stale | **Do not add** |
| **TimeGPT** | Hosted forecasts and intervals | Commercial API; enterprise key; free tier is Nixtla OSS | No public per-call price; data leaves premises | Vendor claims only | Poor operational fit | **Do not add** |
| **IBM Granite TSFM / TTM** | Tiny zero-shot univariate; TTM/PatchTST/PatchTSMixer/FlowState | Apache-2.0; IBM explicitly makes no support/maintenance commitment | ~1M–5M; CPU | None | Cheap sanity check | Low priority |
| **PatchTST** | Supervised patch Transformer | Research code; check repo licence before use | Small; GPU for training | Supervised daily literature | Needs a training/label pipeline | Benchmark only |
| **iTransformer** | Supervised variate-attention | Research code; check licence | Small; GPU | Daily multivariate | Needs a training pipeline | Benchmark only |
| **N-BEATS / N-HiTS** | Supervised MLP basis expansion | Research code; available via NeuralForecast (Apache-2.0) | Small; CPU/GPU | M4/energy benchmarks, not FX | Benchmark | Benchmark only |
| **TFT** | Supervised multi-horizon with static/dynamic covariates | Research code; PyTorch-Forecasting implementation (MIT) | Medium; GPU | Limited | Needs covariates and labels | Low priority |
| **DeepAR** | Probabilistic autoregressive | GluonTS (Apache-2.0) | Small; CPU/GPU | Limited | Benchmark | Low priority |
| **ARIMA / ETS / VAR / ridge** | Linear/statistical baselines | statsmodels (BSD-3), StatsForecast (Apache-2.0) | Negligible | Random walk is hard to beat in FX | **Required baseline** | Add to benchmark, not live |

#### 1.2.1 Zero-shot TSFMs (TimesFM, Chronos, Moirai, Lag-Llama, TimeGPT, Granite)

All of these share the same integration seam: `agents/kronos_agent.forecast()` already returns a dict with `dir`, `move`, `move_next`, `candles`, `agreement`, `ood`. An adapter can produce the same dict offline without touching `runner.py` or the live consensus.

**Candidate card — zero-shot TSFM challenger**

| Field | Detail |
|---|---|
| Hypothesis | At least one zero-shot TSFM produces a 4–16-bar directional forecast on XAUUSD M15 with costed expectancy ≥ +0.05R and calibration slope near 1.0. |
| What changes | New `research/forecast_bench.py` with adapters for TimesFM 2.5, Chronos-Bolt, Moirai-2.0 and Kronos; no live code path. |
| Experiment | Identical bars, costs and grading for every adapter; 3 seeds; horizons 1, 4, 16; compare to random walk and ridge. |
| Dataset / metric | Local M15 history plus holdout; costed PnL, expectancy R, PF, hit rate with Wilson CI, Brier, calibration slope, max DD. |
| Gate | Beat random walk and ridge by ≥0.05R on ≥200 out-of-sample trades; calibration slope 0.8–1.2; DSR significant within the model family. |
| Effort | M (2–3 weeks including harness). |
| EV | 2. The prior from published evidence is against a large win, but the harness is reusable. |
| Risk / deps | Licence trap on TimesFM 3.0 weights; GPU nondeterminism; data leakage through normalisation; dependency weight (torch, HF). |

**Model-specific notes**

- **TimesFM 2.5** is the only TimesFM release whose weights are Apache-2.0. TimesFM 3.0 weights use a non-commercial licence (`timesfm-non-commercial-license-v1.0`), so 3.0 is unsuitable for any commercial path. The 200M model and 16k context are overkill for 512 M15 bars.
- **Chronos-Bolt** is the best cost/latency trade-off: small, fast, Apache-2.0. Chronos-3's 32K context and text steering add capability this system cannot exploit. Start with Bolt, not the 1.5B model.
- **Moirai-2.0** is the only one of the group with first-class covariate support in the zero-shot path, which matters if real yields, DXY or GVZ become features. It is still unvalidated on intraday gold.
- **Lag-Llama** is stale (last substantive update June 2024). Its trained context is 32 and the authors recommend tuning 32–1024; on 384-bar M15 context it is out of its comfort zone. Skip.
- **TimeGPT** is an enterprise API. There is no public per-call price, the data leaves the machine, and the free tier is Nixtla's open-source libraries rather than the hosted model. Operationally and legally a poor fit for a live trading system.
- **Granite TTM** is tiny and CPU-friendly, which makes it a useful "is the signal in the price at all" sanity check. IBM explicitly disclaims support commitments, so do not build production dependencies on it.

#### 1.2.2 Supervised architectures (PatchTST, iTransformer, N-BEATS/N-HiTS, TFT, DeepAR)

These are **not foundation models**. They are architectures that must be trained per asset and per horizon. That changes the experiment: the question is not "does the pre-trained model transfer?" but "can a supervised model with these features beat a linear baseline after purged CV?"

**Candidate card — supervised forecaster benchmark**

| Field | Detail |
|---|---|
| Hypothesis | A small supervised model (PatchTST or N-HiTS) trained on causal M15 features beats ridge and random walk at 4–16 bars after costs. |
| What changes | `research/supervised_bench.py`; reuses `market/features.py`; no live integration until it clears the gate. |
| Experiment | Walk-forward with purge ≥16 bars and embargo; 5 folds; one model per family; early stopping on a validation fold only. |
| Dataset / metric | Same bars/costs as Kronos; costed expectancy, PF, Brier, calibration, turnover. |
| Gate | ≥0.05R improvement over ridge on ≥200 OOS trades; no more than 20% higher turnover; DSR significant. |
| Effort | L (4–6 weeks with feature/label work). |
| EV | 2. Research literature is mostly daily; intraday gold evidence is absent. |
| Risk / deps | Label leakage, overfitting with small samples, GPU cost, maintenance burden. |

TFT and DeepAR add probabilistic outputs and covariates, but also complexity. Neither is justified before a linear/GBM baseline exists. N-BEATS/N-HiTS are cheap to train and are reasonable second models, not first.

#### 1.2.3 Classical baselines

**Candidate card — classical benchmark**

| Field | Detail |
|---|---|
| Hypothesis | A random walk or a ridge model on causal features is within noise of Kronos, i.e. the foundation model is not earning its complexity. |
| What changes | `research/forecast_bench.py` gains `RandomWalk`, `Ridge`, `ARIMA`, `ETS`, `VAR` adapters. |
| Experiment | Same 1/4/16-bar grading; Diebold–Mariano test vs random walk; costed trading simulation. |
| Dataset / metric | Local M15 + H1; MAE, directional accuracy, costed expectancy. |
| Gate | Any complex model must beat the best classical baseline by a statistically significant margin, not just in mean PnL. |
| Effort | S (3–5 days). |
| EV | 2 directly, 4 as a guard against wasting months. |
| Risk / deps | None material; statsmodels is mature. |

This is the highest-value *forecasting* item that is not Kronos, because it is the control group every other model must beat.

### 1.3 Kronos: the ablation that should have happened before weight 1.1

This is the most important local finding in the report.

**What the code does now**

- `config.example.json`: `weight_kronos: 1.1`, `pred_len: 16`, `ensemble_runs: 3`, `min_agreement: 0.6`, `min_move_atr: 0.25`, `max_path_move_pct: 0.1`.
- `agents/kronos_agent.py`: `move_next` is the *first* predicted candle (`pc.iloc[0] - last_close`); `rel_path` is the full-path move used for the OOD test.
- `core/kronos_score.py`: `grade()` compares the next bar's realized percentage move to `move_next` and records a hit/miss. It does not grade the 16-bar path.
- `runner.py`: `_grade_forecast()` is called only when the bar after the base bar closes, enforcing a one-bar horizon.

**Why that is a problem**

1. **Horizon mismatch.** The model predicts 16 bars; the scorecard grades 1 bar. A model can be well calibrated at 16 bars and look mediocre at 1 bar, or vice versa. The live weight is tuned on a metric that does not match the forecast.
2. **OOD guard is inert.** `max_path_move_pct=0.1` allows a 10% path over 16 M15 bars. XAUUSD's 16-bar range is typically a few tenths of a percent to ~1.5%. The guard essentially never fires, so it is not protecting against regime breaks.
3. **Highest weight, zero validation.** Kronos is not in the 119-candidate study, not in the holdout, and not in `research/tune.py`'s manifest. It is the only voter with a weight above 1.0 and the only one never evaluated.
4. **Agreement is coarse.** With 3 runs, `min_agreement=0.6` means 2/3 or 3/3. That is a reasonable filter, but it is not calibrated to accuracy; the scorecard stores `agreement` and can test whether it predicts hits.
5. **The scorecard is a dashboard, not a control.** `kronos_score.summary()` reports hit rate and error but does not feed back into `weight_kronos` or disable the model.

**Candidate card — Kronos shadow ablation and calibration**

| Field | Detail |
|---|---|
| Hypothesis | Kronos' 16-bar forecast adds ≥0.05R costed expectancy on XAUUSD M15, either as a vote, a veto, or a size multiplier. |
| What changes | `config.example.json`: `weight_kronos` 0 for shadow; `agents/kronos_agent.py`: log every run's full path; `core/kronos_score.py`: grade h=1,4,16 and store calibration bins; `research/backtest.py`: inject stored payloads. |
| Experiment | Five arms on identical bars/costs/seeds: no Kronos; weight 0.5; weight 1.1; veto-only (Kronos can block, not initiate); size-only (scales 0.5–1.5×). |
| Dataset / metric | Local M15 history and holdout; costed PnL, expectancy R, PF, hit rate with Wilson CI, Brier vs base rate, calibration slope, max DD, trade count. |
| Gate | Any Kronos arm must beat no-Kronos by ≥0.05R on ≥200 trades and not increase max DD by >20%. Calibration slope must be 0.8–1.2 and Brier below the base-rate Brier. If not, keep weight 0 and say so. |
| Effort | M (1–2 weeks). |
| EV | 5. It either validates the highest-weighted voter or removes a source of uncontrolled risk. |
| Risk / deps | Sampling noise across 3 runs; torch seed nondeterminism; payload replay must preserve timestamps exactly. |

**Specific fixes to prototype**

- Grade cumulative return at 1, 4 and 16 bars against the corresponding point on the predicted path, not just `move_next`.
- Replace the fixed 10% OOD cap with a volatility-relative rule: predicted 16-bar move > 3× ATR(16), or ensemble path dispersion > its 95th percentile, or input volatility percentile > 0.95 → abstain.
- Store per-run paths, not just the median, so dispersion can be measured.
- Compute reliability by predicted-move bucket (e.g. 0.1–0.25, 0.25–0.5, 0.5–1.0 ATR) and check monotonicity.
- Feed the calibration result into a single documented decision: weight 0, 0.5, 1.1, veto, or size.

### 1.4 Forecasting recommendation

1. Build the benchmark harness once (`research/forecast_bench.py`).
2. Make Kronos pass it, with corrected horizons and OOD. Until then, shadow only.
3. Add random walk and ridge as permanent controls.
4. Only after that, try Chronos-Bolt and TimesFM 2.5 as challengers. Do not add Moirai, Lag-Llama, TimeGPT or a supervised Transformer to the live path in this cycle.
5. Do not evaluate any model on the existing holdout. It has already been used; a new model needs a new, untouched period or a pre-registered forward test.

---

## 2. Alternative data and conditioning

### 2.1 Summary table

| Source | Data, frequency, lag | Cost / licence | Hypothesis | Change in repo | Experiment and metric | Gate | Effort | EV | Risk |
|---|---|---|---|---|---|---|---|---|---|
| **Econ calendar surprises** | Release actual vs consensus; event-time | ForexFactory feed already free; historical consensus is the hard part | High-impact USD releases create spread spikes and whipsaw; blackout improves fill quality | Extend `core/news_filter.py` to log blocked windows and outcomes | Replay with/without blackout; costed PnL, slippage, reject rate | Blackout improves costed expectancy or cuts tail losses without removing >20% of trades | S | 3 | Feed is unofficial; archive may change |
| **CFTC COT (gold 088691)** | Weekly, Tuesday positions, released Friday 15:30 ET | Free CSV/API at publicreporting.cftc.gov | Extreme managed-money net length mean-reverts over 1–4 weeks | New `market/macro.py` as-of merge; regime feature | Daily/weekly regime filter; PF, expectancy, n≥100 | OOS improvement ≥0.05R and survives DSR within family | M | 3 | 3-day lag; ~1,000 weekly obs; regime instability |
| **WGC gold ETF flows** | Weekly/monthly holdings and flows, >100 funds | Free Excel + methodology PDF | Persistent ETF inflows/outflows predict 1–4 week gold returns | Same macro module; as-of weekly feature | Regime sort; forward 1–4 week return by flow quintile | Monotonic relationship and OOS improvement after costs | M | 2 | Publication lag; ETF flow is partly price-driven |
| **FRED real yield (DFII10)** | Daily 10Y TIPS yield, H.15 | Free API key | Gold responds negatively to real-yield changes | `market/features.py` as-of daily merge | Condition gold longs on Δreal10 sign/trend; expectancy by regime | Monotonic and OOS improvement; no lookahead | M | 3 | Daily frequency vs M15 signal; release timing |
| **FRED broad dollar (DTWEXBGS)** | Daily broad dollar index | Free API key | Gold/dollar inverse; dollar strength filters gold longs | Same as above | Same as above | Same as above | S | 2 | Correlated with real yields; redundancy |
| **Cboe GVZ / VIX** | Daily implied volatility | Free dashboard/history | High implied vol → wider spreads and worse fills; size down | `market/features.py` regime feature; `agents/risk_agent.py` size multiplier | Bucket trades by GVZ percentile; expectancy and slippage by bucket | Avoiding the worst bucket improves costed PnL without cutting >20% of trades | S | 3 | GVZ is GLD-option based, not XAUUSD spot |
| **Sessions / time-of-day** | Bar timestamp | Free | London/NY overlap trends; Asia mean-reverts | Session flags already in `market/features.py`; add interaction tests | Pre-registered session × agent scan; n≥200 per cell | Cell survives DSR at 5% with ≥200 trades | M | 3 | Multiple testing across sessions |
| **HMM regimes** | Filtered state probabilities from returns/vol/range | hmmlearn BSD-3 | Regime-conditional edge differs | New `research/regime.py`; feature only | Walk-forward regime filter; PF by state | OOS PF improvement and stable state transitions | M | 2 | Lookahead if smoothed probabilities are used |
| **CME GC order flow** | MBO/MBP-10 ticks for COMEX gold futures | Databento usage-based†; Massive/Polygon futures plans† | Aggressive flow and queue imbalance predict 1–16 bars | New tick lake + `research/order_flow.py` | OFI predictive regression at 1–16 bars; IC then costed strategy | IC > 0.02 and net edge after costs | L | 4 | Spot/futures basis; data cost; no consolidated spot tape |
| **Broker sentiment** | Retail net long/short, daily | Dukascopy SWFX, Myfxbook (ToS/403) | Retail extremes are contrarian | Scraper + feature | Extreme-percentile filter | OOS improvement; source stability | M | 1 | Unofficial, scrape-restricted, low frequency |

### 2.2 What is actually worth doing

**Highest value: real yields, broad dollar and GVZ as *regime* variables.** They are free, daily, well documented, and economically motivated for gold. The experiment is not "add a feature and hope"; it is "does conditioning on the macro regime improve costed expectancy on the existing signal?" Use as-of timestamps strictly: FRED H.15 is published in the afternoon, so an M15 bar at 10:00 cannot use that day's value.

**COT is a slow regime variable, not a signal.** The CFTC publishes Tuesday positions on Friday at 15:30 ET. The gold contract is `088691` ("GOLD - COMMODITY EXCHANGE INC."), verified through the CFTC public reporting API. Legacy data goes back to 1986; disaggregated and TFF go back to 2006. With ~1,000 weekly observations, a quintile sort has limited power. Use it to describe the positioning backdrop, not to time entries.

**ETF flows are slower and partly endogenous.** The World Gold Council publishes weekly/monthly holdings and flows for >100 physically backed funds. Flows correlate with price and with the dollar; the incremental information is small. Low priority.

**GVZ is an execution/risk variable first.** Cboe's GVZ is derived from GLD options, not XAUUSD spot, so it is a proxy. Its best use is to widen spread tolerance, reduce size, or stand aside when implied vol is in its top decile. That is a cost-avoidance experiment, not an alpha experiment.

**Order flow is the only genuinely new intraday information source in this list — and the most expensive.** There is no consolidated spot XAUUSD tape; CME GC futures are the closest proxy. Databento provides normalized MBO/MBP-10 for CME/COMEX with a Python client; pricing is usage-based and must be confirmed in the portal. Massive/Polygon offers US futures REST/WebSocket data for CME/CBOT/COMEX/NYMEX. TrueFX is institutional-only at **$4,950/month professional** and **$7,450/month institutional**, which is not justifiable for a demo account. Dukascopy offers free historical tick downloads (bid/ask, no volume) with terms-of-use constraints; the `dukascopy-node` project now carries a commercial revenue-share licence from v1.52.0, so check before shipping it.

**Broker sentiment is not worth the operational risk.** Myfxbook returned 403 and its terms restrict scraping; Dukascopy SWFX is a public page but not a documented API. Retail positioning is a weak, slow contrarian signal and the data pipeline is brittle.

### 2.3 Data hygiene requirements

- Every external series must carry an `as_of` timestamp and a `published_at` timestamp; joins use `published_at <= bar_time`.
- Store raw vendor payloads immutably (hash + retrieval time) before transformation.
- Never backfill a series with today's revised values; use ALFRED vintages for FRED if revision matters.
- Missing data is a regime, not a zero: add `is_missing` flags and test whether the strategy behaves differently when the feed is down.

---

## 3. ML and statistical add-ons

### 3.1 Summary table

| Candidate | Maturity | Hypothesis | Change in repo | Experiment and metric | Gate | Effort | EV | Risk / deps |
|---|---|---|---|---|---|---|---|---|
| **Meta-labeling + triple barrier** | Established in literature, not a library | A secondary model can learn when the primary consensus is right | New `research/meta_label.py`; labels from ATR barriers; LightGBM | Purged CV; expectancy, PF, Brier, calibration; compare to primary alone | +0.05R OOS or 30% fewer trades at equal expectancy | L | 5 | Label leakage; small sample; needs registry |
| **LightGBM** | Mature (MIT) | Tabular features predict trade outcome better than logistic regression | `research/meta_label.py` | AUC, log-loss, calibration, economic gain | AUC > 0.55 and positive costed gain | M | 4 | Overfitting; feature leakage |
| **CatBoost / XGBoost** | Mature (Apache-2.0) | Categorical/session effects and different regularisation help | Same harness, model swap | Same as LightGBM | Beat LightGBM or add diversity | S | 2 | Diminishing returns; dependency weight |
| **HMM regimes** | Mature but stale (hmmlearn BSD-3) | Regime state conditions edge | `research/regime.py`; filtered probabilities only | PF/expectancy by state; transition stability | OOS improvement; no lookahead | M | 2 | Smoothed probabilities leak; state instability |
| **ruptures change-point** | Mature (BSD-2) | Structural breaks explain strategy decay | Offline research only | Break dates vs performance regimes | Descriptive; no live use | S | 1 | Offline-only; lookahead if used live |
| **Vol targeting** | Established | Scaling exposure by inverse volatility improves risk-adjusted return | Partly present via ATR stops; add aggregate vol scalar | Replay with/without scalar; Sharpe, max DD | Lower DD with ≤10% expectancy loss | S | 2 | ATR sizing already normalises per trade |
| **Purged/embargoed CV** | Established | Standard CV leaks overlapping labels | New `research/validation.py`; use in `tune.py` | Compare CV ranking to holdout ranking | Spearman > 0.5 across past studies | M | 5 | Implementation bugs; embargo too short |
| **DSR** | Established (Bailey & López de Prado 2014) | Selection inflates Sharpe | `research/stats.py`; report per family | DSR p-value alongside Sharpe | DSR significant at 5% | S | 5 | Requires all trials, not just winners |
| **PBO** | Established (Bailey et al. 2017) | The selected config is likely overfit | `research/stats.py`; combinatorially symmetric CV | PBO estimate | PBO < 0.5 | M | 4 | Needs many configurations; compute cost |
| **SPA / Reality Check** | Established (Hansen 2005; White 2000) | Best model beats benchmark after data snooping | `arch` bootstrap SPA | SPA p-value vs random walk/ridge | p < 0.05 | S | 4 | Multiple-testing family definition |
| **Block bootstrap** | Established (Politis & Romano 1994) | IID bootstrap understates dependence | Upgrade existing bootstrap | CI coverage; drawdown distribution | CI stable across block lengths | S | 3 | Block length choice |
| **MLflow** | Mature (Apache-2.0) | Experiment tracking improves reproducibility | Optional; `research/manifest.py` already covers hashes | Compare overhead vs JSON manifests | No lost runs; <1 day setup | S | 1 | Server/DB overhead for one user |
| **Feature store** | Mature but overkill | Centralised features reduce leakage | None now | — | — | XL | 1 | Operational burden; not justified |

### 3.2 Meta-labeling is the best alpha candidate

The setup:

- **Primary model:** the existing five-agent consensus plus Kronos. It already produces a direction, strength and confidence.
- **Primary label:** triple barrier on ATR-scaled barriers. For M15 gold, use barrier widths of 1.0/1.0 ATR with a 16-bar vertical barrier, or 1.5/1.0 if the goal is higher precision.
- **Secondary model:** LightGBM binary classifier for P(primary signal wins). Features: existing causal features, session, volatility percentile, spread at entry, agent agreement, Kronos agreement, macro regime.
- **Use:** filter trades below a probability threshold, or size proportionally to (p − 0.5). Do not let the secondary model choose direction; that is a different experiment and doubles the overfitting surface.

Why it fits this codebase: `Signal` already carries `strength` and `confidence`, `research/backtest.py` already replays trades with costs, and `research/manifest.py` already hashes data/config/code. The missing pieces are labels, purged CV and a registry.

**Gate:** on a purged walk-forward, the meta-label must improve costed expectancy by ≥0.05R at the same trade count, or keep expectancy while cutting ≥30% of trades. Calibration must be better than the base rate (Brier), and the result must survive DSR across the meta-label family. If it only improves in-sample AUC, discard it.

**Risks:** label leakage from overlapping horizons (purge ≥16 bars), class imbalance, threshold overfitting, and the temptation to tune the barrier widths on the holdout. Fix barrier widths before the run; treat them as part of the hypothesis.

### 3.3 What is mature versus toy

- **Mature:** LightGBM, CatBoost, XGBoost, statsmodels, hmmlearn (stable but low maintenance), ruptures (research), DSR/PBO/SPA formulas, block bootstrap, MLflow.
- **Mature but easy to misuse:** HMMs (smoothed vs filtered probabilities), meta-labeling (leakage), vol targeting (estimation error).
- **Toy at this scale:** feature stores, real-time model serving, deep learning ensembles, RL, automated hyperparameter search on the holdout.

---

## 4. Execution and microstructure

### 4.1 Summary table

| Candidate | Hypothesis | Change in repo | Experiment and metric | Gate | Effort | EV | Risk / deps |
|---|---|---|---|---|---|---|---|
| **`OrderCheck` logging and preflight** | Structured preflight eliminates 10016/10027 rejects and catches margin/stop errors before send | `core/mt5_client.py` already calls `mt5.order_check`; add structured result logging and a pending-order preflight | 2-week demo; rejects per 100 orders, margin forecast error | Zero 10016/10027; 100% of checks stored | S | 4 | `order_check` does not reserve margin; server state can change between check and send |
| **Fill/slippage/latency instrumentation** | Replay understates cost; live fills calibrate the model | `execution/executor.py` and `core/state_store.py`: store requested price, filled price, spread at send, latency, retcode | Live/demo sample; slippage p50/p90 by session and volatility | Replay slippage within 20% of observed p50 | S | 5 | Low sample rate; need enough fills |
| **Limit-entry + fill probability** | Passive entries reduce spread cost without losing too many fills | `execution/executor.py` currently sends market orders with `deviation`; add a limit-order path | Simulate limit at bid/ask with fill probability conditional on next-bar range, vol, session | Net costed PnL improvement after modelling non-fills | L | 4 | Adverse selection; missed trades; MT5 pending-order rules |
| **Latency measurement** | Decision-to-fill latency is small at M15 but matters for stops/gaps | Timestamp decision, send, ack, fill | p50/p95 latency; correlation with slippage | p95 documented; no regression after changes | S | 2 | Local clock vs broker time |
| **Slippage model** | A constant 2-point assumption is wrong in fast markets | `research/backtest.py`: replace constant with distribution conditional on spread/vol/session | Fit on live fills; backtest sensitivity | Costed PnL within confidence band of live | M | 4 | Small sample; regime change |
| **Tick data vendor** | Better tick data improves fill and slippage realism | New `research/lake.py`; no live dependency | Compare Dukascopy vs broker ticks on identical days | Replay fills match broker within tolerance | L | 3 | Cost, ToS, storage |
| **MT5 constraint validation** | Stops/freeze/filling rules cause rejects | `core/mt5_client.py`: validate `stops_level`, `freeze_level`, `type_filling`, volume step, `trade_mode` | Replay reject taxonomy; demo test | Zero invalid-stop rejects | S | 3 | Broker-specific behaviour |

### 4.2 What the code already does

`core/mt5_client.py` calls `mt5.order_check(request)` inside `send_order()` and raises on failure. That is a good foundation. What is missing:

- The check result (`retcode`, `margin`, `margin_free`, `comment`) is not persisted, so rejects cannot be analysed after the fact.
- Pending orders are not preflighted for price distance, stops level, freeze level or expiration.
- `execution/executor.py` sends **market** orders with `deviation` (default 20 points), so there is no passive-entry path to test.
- `last_order` records `requested_volume` and `filled` but not requested vs filled price.
- The live journal records reject retcodes but not the spread at send or the time since the last tick.

### 4.3 The execution experiment that matters

At ~1 round-trip cost per trade, cost reduction is the most reliable "alpha" available. The sequence:

1. **Measure** for 2–4 weeks: store every `order_check`, every send, every fill, spread at send, latency, and broker retcode.
2. **Calibrate** the replay: replace the fixed slippage with the observed distribution; compare replay PnL to live PnL on the same signals.
3. **Test passive entries** only after calibration: limit at the touch, with a fill model. If the model says fills fall by more than the spread saving, reject the idea.
4. **Do not** move to M1 or tick scalping. The system's horizon is M15; latency is not the edge.

### 4.4 MT5 constraints to encode

- `SYMBOL_TRADE_STOPS_LEVEL` and `SYMBOL_TRADE_FREEZE_LEVEL` in points; validate SL/TP distance before send.
- `SYMBOL_FILLING_MODE`: FOK/IOC/RETURN; `_pick_filling` already exists, but log which mode was chosen.
- `SYMBOL_VOLUME_MIN/MAX/STEP`; `SYMBOL_TRADE_MODE`; market session and `trade_allowed`.
- `order_check` validates parameters and margin but **does not reserve** margin; another order can consume it before send.
- Server-side SL/TP is not guaranteed to fill at the level; gaps fill at the next available price.
- `deviation` is a maximum, not a guarantee; 10021 "price off" means the quote moved outside tolerance.

---

## 5. Portfolio and risk

### 5.1 Current state

`config.example.json` sets `risk_percent_per_trade: 0.5`, `max_positions: 2`, `max_open_same_symbol: 1`, `max_daily_loss_percent: 3.0`, `max_equity_drawdown_percent: 15.0`, and per-symbol spread caps. `agents/risk_agent.py` sizes from stop distance and loss per lot, enforces a notional leverage cap, and checks spread, position count, hours and cooldown.

With 0.5% per trade and at most 2 positions, maximum portfolio heat is ~1.0% of equity. The system is already conservative on heat. The real concentration risk is that XAUUSD, EURUSD, GBPUSD and USDJPY are all **USD bets**; two positions can be one macro view.

### 5.2 Summary table

| Candidate | Hypothesis | Change in repo | Experiment and metric | Gate | Effort | EV | Risk / deps |
|---|---|---|---|---|---|---|---|
| **Correlation-aware cap** | Two correlated USD positions double the same risk | `agents/risk_agent.py`: rolling correlation matrix; block a second position above 0.7 correlation | Replay with/without cap; max DD, expectancy, trade count | Max DD down ≥15% with ≤10% expectancy loss | S | 3 | Correlation estimates unstable; fewer trades |
| **Portfolio heat cap** | Explicit heat prevents clustered losses | Sum open risk / equity; cap at 1.5–2% | Replay; heat distribution, max DD | No heat breach; DD improvement | S | 2 | Current max heat is already ~1% |
| **Reconciliation** | Local state can diverge from broker positions/orders/deals | New `core/reconciler.py`; compare on startup and periodically | Demo; mismatch count, alert latency | Zero unexplained mismatches for 2 weeks | S | 3 | Broker API rate limits; partial fills |
| **Kill switches** | Daily loss/DD halts exist but coverage is incomplete | Extend guardian: stale quote, repeated rejects, margin level, feed outage | Fault injection in demo | Halt within one poll of trigger | S | 3 | False positives; manual override needed |
| **Risk parity** | Allocate risk equally across symbols | New portfolio optimiser | Replay; risk contributions | — | M | 1 | Four correlated USD bets; false diversification |
| **PyPortfolioOpt / Riskfolio-Lib / skfolio** | Optimisation libraries simplify sizing | None now; 4 symbols do not need them | — | — | S | 1 | Overkill; adds dependencies |

### 5.3 Recommendation

Do the **correlation cap** and **reconciliation**; skip risk parity and the portfolio libraries. The cap is a few lines in `risk_agent.py` using a rolling 60-bar correlation of returns; it should block a second position when the candidate is >0.7 correlated with an open position and the combined heat would exceed 1.0%. Test it on the existing replay before enabling live.

Reconciliation is operational, not alpha, but it prevents the worst failure mode: the local system believes it is flat while the broker holds a position. Run it on startup, after every fill, and once per poll. Alert on any mismatch; do not auto-close without a human.

---

## 6. Backtesting and data infrastructure

### 6.1 Summary table

| Tool | Licence | Fit | Verdict | Effort |
|---|---|---|---|---|
| **Custom replay** (`research/backtest.py`) | In-repo | Already cost-aware, next-bar fills, SL/TP, gaps, commission | **Keep as the primary engine** | — |
| **vectorbt** | Apache-2.0 with Commons Clause | Fast vectorised research; cannot be "sold"; custom fill model needed | Optional research accelerator | M |
| **backtrader** | GPL-3.0 | Stale (last push Aug 2024), GPL, event-driven | **Do not add** | — |
| **NautilusTrader** | LGPL-3.0 | Rust-native, event-driven, backtest/live parity, Databento adapter | Long-term option; migration is XL | XL |
| **zipline-reloaded** | Apache-2.0 | US equity/calendar focus; poor fit for MT5 FX/gold | **Do not add** | — |
| **QuantConnect Lean** | Apache-2.0 | C# engine, huge surface, cloud-centric | Not now | XL |
| **Parquet + DuckDB** | Apache-2.0 / MIT | Columnar storage and SQL over ticks/bars; ideal for a local lake | **Add** | M |
| **ArcticDB** | BSL 1.1 | Production/commercial use requires a paid licence | **Do not add** | — |
| **MLflow** | Apache-2.0 | Tracking; existing manifests already cover hashes | Optional | S |
| **Manifest** (`research/manifest.py`) | In-repo | Data/code/config/environment hashes | **Extend to trials** | S |

### 6.2 Recommendation

- Keep the custom replay; it already models the things that matter here (next-bar fills, bid/ask spread, gap fills, commission, SL-before-TP).
- Add a **Parquet + DuckDB** lake for ticks and bars. Partition by symbol/date; store raw vendor files immutably; query with DuckDB. This is the foundation for tick replay and order-flow research.
- Do **not** migrate to NautilusTrader this cycle. It is the right long-term engine if the system ever runs multiple strategies or needs deterministic live/backtest parity, but the migration cost is larger than every alpha idea in this report.
- Do **not** adopt backtrader (GPL, stale), zipline-reloaded (equity-centric) or ArcticDB (paid production licence).
- Extend `research/manifest.py` with a trial registry rather than adding MLflow. If the registry outgrows JSONL, revisit MLflow.

---

## 7. Other high-EV additions

| Candidate | Hypothesis | Change in repo | Experiment and metric | Gate | Effort | EV | Risk |
|---|---|---|---|---|---|---|---|
| **Kronos + baseline ensemble** | Requiring agreement between Kronos and a simple baseline improves precision | `agents/kronos_agent.py` or `agents/quant.py` | Replay: Kronos-only, baseline-only, agreement-only | +0.05R with ≥200 trades | M | 4 | Both models may share the same bias |
| **Forecast calibration** | Predicted move magnitude is miscalibrated | `core/kronos_score.py`: reliability bins, isotonic/Platt | Brier, ECE, calibration slope | Slope 0.8–1.2; ECE < 0.05 | S | 4 | Small sample per bin |
| **Uncertainty sizing** | Ensemble dispersion predicts forecast error | `agents/kronos_agent.py`: size multiplier from dispersion | Replay; expectancy by dispersion quintile | Monotonic; improved risk-adjusted PnL | M | 3 | Dispersion may be noise |
| **Multi-horizon agreement** | Agreement across 1/4/16 bars filters noise | `core/kronos_score.py`: grade each horizon | Precision by agreement level | Higher precision without losing >30% of trades | S | 3 | Horizon correlation |
| **Cross-asset features** | DXY, real yields, GVZ improve gold regime classification | `market/features.py` | Ablation with/without macro block | OOS improvement; no lookahead | M | 3 | Data alignment; redundancy |
| **Session filters** | Edge is concentrated in specific sessions | `market/features.py`; `research/edge_scan.py` | Pre-registered session scan | Cell survives DSR; n≥200 | M | 3 | Multiple testing |
| **Label engineering** | Barriers matched to cost/horizon improve learning | `research/meta_label.py` | Compare fixed-bar vs ATR-barrier labels | Better OOS calibration/expectancy | M | 3 | Label leakage |
| **Turnover cap** | Too many marginal trades bleed costs | `agents/risk_agent.py` or consensus threshold | Replay with minimum expected move ≥ 1.5× cost | Costed PnL improvement | S | 4 | Fewer trades; higher variance |

The **turnover cap** and **label engineering** are underrated. A trade should not exist unless the expected move clears the round-trip cost with a margin. Encoding `min_expected_move = k × (spread + commission)` at decision time is simpler and more robust than another model.

---

## 8. Statistical power, multiple testing and the trial registry

### 8.1 The power problem

Approximate trades required to detect a per-trade edge, measured in Sharpe units (mean R / SD R), with a two-sided 5% test and 80% power:

| Per-trade Sharpe | Trades for t ≈ 1.96 | Trades for 80% power |
|---|---|---|
| 0.02 | 9,604 | 19,623 |
| 0.03 | 4,269 | 8,722 |
| 0.05 | 1,537 | 3,140 |
| 0.08 | 601 | 1,227 |
| 0.10 | 385 | 785 |
| 0.15 | 171 | 349 |

At ~2.5 trades/day and 250 days/year (~625 trades/year):

- A 0.05 edge needs **~5 years** to reach 80% power.
- A 0.10 edge needs **~1.3 years**.
- The existing 1,292-trade XAUUSD replay corresponds to t ≈ 1.80 at a 0.05 edge — below the conventional threshold and far below a multiple-testing-adjusted one.
- The live sample of 9 fills has a standard error of ~0.33R per trade. It cannot distinguish +0.1R from 0.

**Implication:** either find a larger edge, pool evidence across related markets/timeframes with a pre-specified model, or accept that the demo will not prove a small edge. Do not interpret a few green days as validation.

### 8.2 Multiple testing

With 119 candidates, the expected maximum |t| under the null is approximately `sqrt(2 ln 119) ≈ 3.09`. A holdout t-stat of 2.0 is unremarkable after that search. Two consequences:

1. **Report all trials, not the winner.** Selection bias is a function of the number of attempts, including abandoned ones.
2. **Use DSR and PBO.** The Deflated Sharpe Ratio adjusts for the number of trials, the variance of trial Sharpe ratios, skew and kurtosis. PBO estimates the probability that the selected configuration underperforms the median out of sample. Neither replaces a holdout, but they stop the worst self-deception.

For model comparison, use the **Superior Predictive Ability** test (Hansen 2005) or White's Reality Check, with a stationary bootstrap. The null is "no model beats the benchmark after data snooping"; rejecting it is a much stronger claim than "the best backtest won".

### 8.3 Trial registry

Minimum schema (JSONL, append-only, git-tracked under `research/trials/`):

```json
{
  "trial_id": "2026-12-08-xauusd-session-001",
  "created_at": "2026-12-08T18:00:00Z",
  "author": "samarth",
  "hypothesis": "London/NY overlap breakout has higher costed expectancy than Asia breakout",
  "family": "session-filter",
  "data_fingerprint": "sha256:...",
  "symbols": ["XAUUSD"],
  "timeframe": "M15",
  "period": ["2026-05-06", "2026-11-12"],
  "code_digest": "sha256:...",
  "config": {"consensus_threshold": 0.3},
  "seeds": [7, 13, 21],
  "metrics": {"trades": 0, "expectancy_r": 0.0, "profit_factor": 0.0, "max_dd": 0.0},
  "gate": {"min_trades": 200, "min_expectancy_r": 0.05},
  "decision": "pending",
  "notes": ""
}
```

Rules:

- One row per trial, written **before** the run, updated after.
- `decision` is one of `pending`, `pass`, `fail`, `inconclusive`.
- Never edit a past row; supersede it with a new trial ID.
- `data_fingerprint` comes from `research/manifest.data_fingerprint`.
- The holdout is a one-shot resource. Record its use; a second use requires a new period.

### 8.4 Fixed evaluation protocol

1. Freeze the data snapshot and record its hash.
2. Write the hypothesis, metric and gate before running anything.
3. Split chronologically: train / validation / holdout.
4. Purge at least the label horizon (16 bars) between folds; embargo an additional block.
5. Select only on validation. Run the holdout **once** for the winner and once for the baseline.
6. Report all trials in the family; compute DSR and PBO.
7. Require ≥200 holdout trades or label the result underpowered.
8. No parameter changes after the holdout. New idea → new trial ID.
9. Prefer a forward paper-trade window over a second holdout reuse.

### 8.5 Minimum reportable experiment

An experiment is reportable only if it states: hypothesis, data hash, code commit, config, seeds, train/validation/holdout dates, trade count, costed expectancy, PF, max DD, and the gate result. Anything less is an anecdote.

---

## 9. Ranked shortlist

Score = EV / effort. Ties broken by EV, then by dependency order.

| Rank | Addition | Effort | EV | Score | One-line gate |
|---|---|---|---|---|---|
| 1 | Fill/slippage/latency/`OrderCheck` instrumentation | S | 5 | 5.0 | 100% of fills logged; replay slippage within 20% of live p50 |
| 2 | Correlation cap + reconciliation | S | 3 | 2.0 | Max DD down ≥15% with ≤10% expectancy loss; zero unexplained mismatches |
| 3 | Kronos shadow ablation + calibration | M | 5 | 2.0 | +0.05R on ≥200 trades and calibration slope 0.8–1.2, else weight 0 |
| 4 | Trial registry + purged CV + DSR/PBO | M | 5 | 1.67 | 100% of trials recorded; CV ranking correlates with holdout |
| 5 | Session/vol regime scan | M | 4 | 1.6 | One pre-registered cell survives DSR with ≥200 trades |
| 6 | Parquet + DuckDB lake | M | 3 | 1.5 | Tick/bar replay reproducible from the lake |
| 7 | Meta-labeling pilot | L | 5 | 1.43 | +0.05R or 30% fewer trades at equal expectancy |
| 8 | Classical baselines | S | 2 | 1.33 | Any complex model must beat ridge/random walk significantly |
| 9 | Real-yield/DXY/GVZ regime features | M | 3 | 1.2 | OOS improvement with as-of joins |
| 10 | Limit-entry/fill-probability model | L | 4 | 1.0 | Net costed improvement after non-fills |
| 11 | Chronos-Bolt/TimesFM challenger | M | 2 | 0.8 | Beat random walk and ridge by ≥0.05R |
| 12 | HMM regime | M | 2 | 0.8 | OOS PF improvement with filtered probabilities |
| 13 | MLflow | S | 1 | 1.0 | No lost runs; registry already covers hashes |
| 14 | NautilusTrader | XL | 2 | 0.4 | Deterministic parity across 1,000 replayed trades |
| 15 | Risk parity | S | 1 | 1.0 | Not justified for four correlated USD bets |
| 16 | TimeGPT | M | 1 | 0.5 | Data egress and enterprise cost; skip |

**Reading the ranking:** items 1–4 are infrastructure and risk control; they do not add alpha directly, but they determine whether any alpha claim is believable. Item 7 is the highest-EV alpha idea, but it is irresponsible before items 3–4 exist.

---

## 10. Do not add

| Thing | Why not |
|---|---|
| **Another LLM layer** | The prior LLM layer was removed on 2026-12-06. It adds latency, cost, nondeterminism and a new failure mode without evidence of costed edge. |
| **Reinforcement learning** | Sample inefficiency, simulator fidelity problems, and no way to validate a policy on ~1,000 trades. |
| **Exotic deep nets (LSTM/Transformer ensembles)** | More parameters than independent observations. The literature evidence is daily, not M15 gold. |
| **New TSFMs as live voters** | Kronos itself is unvalidated. Adding TimesFM/Chronos/Moirai before its ablation multiplies an unmeasured risk. |
| **TimeGPT** | Enterprise API, data leaves the premises, no public per-call price, and the free tier is not the hosted model. |
| **More symbols** | FX is already negative after costs; adding symbols dilutes attention and increases correlated USD exposure. |
| **Higher leverage or risk per trade** | Does not create edge; increases ruin probability and makes the live sample even noisier. |
| **Untested sentiment feeds** | Myfxbook/Twitter/Telegram are noisy, scrape-restricted and unstable. Retail sentiment is a weak, slow contrarian signal. |
| **ArcticDB** | BSL 1.1; production/commercial use requires a paid licence. Parquet + DuckDB is enough. |
| **backtrader** | GPL-3.0, last push Aug 2024, and it would duplicate a working replay engine. |
| **zipline-reloaded** | US equity/calendar focus; poor fit for MT5 FX/gold M15. |
| **Risk parity across four USD bets** | False diversification; the positions share the same macro factor. |
| **Feature store** | Operational overhead with no benefit at this scale. |
| **Genetic/brute-force optimisation on the holdout** | Guarantees overfitting; the holdout is a one-shot resource. |
| **M1/tick scalping** | Latency and cost dominate; the system's information horizon is M15 and its cost per trade is already the binding constraint. |
| **Vendor benchmark numbers as evidence** | Vendor benchmarks are not out-of-sample evidence on this broker, this spread and this instrument. |

---

## 11. Caveats

- **External evidence is mostly daily or long-horizon.** GIFT-Eval and the TSFM papers do not establish intraday XAUUSD performance. Treat them as priors, not proof.
- **Local metrics are quoted, not re-run.** This report did not start the runner, run the Strategy Tester, or query MT5. The numbers come from the existing reports named in §0.2.
- **Kronos findings are code/config inference.** The horizon mismatch, inert OOD cap and missing ablation are visible in `agents/kronos_agent.py`, `core/kronos_score.py` and `config.example.json`; their PnL impact is not measured.
- **Licences can change.** TimesFM 3.0 weights are non-commercial as of this writing; Chronos, Moirai, Lag-Llama, Granite and Kronos are Apache-2.0/MIT; vectorbt is Apache-2.0 with Commons Clause; ArcticDB is BSL 1.1; backtrader is GPL-3.0. Verify before shipping.
- **Vendor pricing is partly estimated.** TrueFX's $4,950/$7,450 monthly tiers are from its public page. Databento and Massive/Polygon pricing is usage-based or JS-rendered and was not readable as a static page; confirm in the portal before budgeting.
- **Multiple testing is reduced, not eliminated, by DSR/PBO.** A pre-registered forward test is the only clean confirmation.
- **The live sample is tiny.** Nine fills cannot validate or invalidate anything. The demo's purpose is operational correctness, not statistical proof.
- **This is research, not investment advice.** The system remains PAPER/demo; no promotion to live capital is justified by this report.

---

## Appendix A — primary sources

### Forecasting models and benchmarks

- Kronos repository (local): `vendors/Kronos/README.md`; MIT licence at `vendors/Kronos/LICENSE`; paper arXiv:2508.02739 — https://arxiv.org/abs/2508.02739
- TimesFM: https://github.com/google-research/timesfm ; paper arXiv:2310.10688 — https://arxiv.org/abs/2310.10688
- Chronos: https://github.com/amazon-science/chronos-forecasting ; paper arXiv:2403.07815 — https://arxiv.org/abs/2403.07815
- Moirai / uni2ts: https://github.com/SalesforceAIResearch/uni2ts ; paper arXiv:2402.02592 — https://arxiv.org/abs/2402.02592 ; MoE arXiv:2410.10469 — https://arxiv.org/abs/2410.10469
- Lag-Llama: https://github.com/time-series-foundation-models/lag-llama ; paper arXiv:2310.08278 — https://arxiv.org/abs/2310.08278
- IBM Granite TSFM: https://github.com/ibm-granite/granite-tsfm ; TTM paper arXiv:2401.03955 — https://arxiv.org/abs/2401.03955
- TimeGPT docs: https://nixtla.io/docs/ ; pricing: https://nixtla.io/pricing
- PatchTST: arXiv:2211.14730 — https://arxiv.org/abs/2211.14730
- iTransformer: arXiv:2310.06625 — https://arxiv.org/abs/2310.06625
- N-BEATS: arXiv:1905.10437 — https://arxiv.org/abs/1905.10437
- N-HiTS: arXiv:2201.12886 — https://arxiv.org/abs/2201.12886
- TFT: arXiv:1912.09363 — https://arxiv.org/abs/1912.09363
- DeepAR: arXiv:1704.04110 — https://arxiv.org/abs/1704.04110
- GIFT-Eval: arXiv:2410.10393 — https://arxiv.org/abs/2410.10393
- Off-the-shelf TSFMs in finance: arXiv:2511.18578 — https://arxiv.org/abs/2511.18578
- TSFMs vs random walk: arXiv:2606.27100 — https://arxiv.org/abs/2606.27100

### Data sources

- CFTC Commitments of Traders: https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm
- CFTC public reporting API (gold `088691`): https://publicreporting.cftc.gov/resource/6dca-aqww.json
- FRED API: https://fred.stlouisfed.org/docs/api/fred/
- FRED 10Y TIPS real yield `DFII10`: https://fred.stlouisfed.org/series/DFII10
- FRED broad dollar `DTWEXBGS`: https://fred.stlouisfed.org/series/DTWEXBGS
- World Gold Council ETF holdings and flows: https://www.gold.org/goldhub/data/gold-etfs-holdings-and-flows
- Cboe VIX: https://www.cboe.com/tradable_products/vix/
- Cboe GVZ dashboard: https://www.cboe.com/us/indices/dashboard/gvz/
- Dukascopy historical data: https://www.dukascopy.com/swiss/english/marketwatch/historical/
- `dukascopy-node` (licence changed in v1.52+): https://github.com/Leo4815162342/dukascopy-node
- TrueFX: https://www.truefx.com/
- Databento docs/FAQ: https://databento.com/docs/faqs ; Python client: https://github.com/databento/databento-python
- Massive/Polygon futures docs: https://massive.com/docs/rest/futures/overview

### Methods and libraries

- Deflated Sharpe Ratio (Bailey & López de Prado, 2014): https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
- Probability of Backtest Overfitting (Bailey, Borwein, López de Prado, Zhu, 2017): https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf
- Superior Predictive Ability (Hansen, 2005): https://doi.org/10.1198/073500105000000063
- Reality Check (White, 2000): https://doi.org/10.1111/1468-0262.00152
- Harvey, Liu & Zhu (2016), multiple-testing t > 3.0: https://doi.org/10.1093/rfs/hhv059
- Stationary bootstrap (Politis & Romano, 1994): https://doi.org/10.1080/01621459.1994.10476870
- López de Prado, *Advances in Financial Machine Learning* (2018): meta-labeling ch. 3, purged CV ch. 7; related SSRN: https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3104816
- LightGBM (MIT): https://github.com/microsoft/LightGBM
- CatBoost (Apache-2.0): https://github.com/catboost/catboost
- XGBoost (Apache-2.0): https://github.com/dmlc/xgboost
- hmmlearn (BSD-3): https://github.com/hmmlearn/hmmlearn
- ruptures (BSD-2): https://github.com/deepcharles/ruptures
- statsmodels (BSD-3): https://github.com/statsmodels/statsmodels
- StatsForecast (Apache-2.0): https://github.com/Nixtla/statsforecast
- GluonTS (Apache-2.0): https://github.com/awslabs/gluonts
- vectorbt (Apache-2.0 + Commons Clause): https://github.com/polakowo/vectorbt
- backtrader (GPL-3.0): https://github.com/mementum/backtrader
- NautilusTrader (LGPL-3.0): https://github.com/nautechsystems/nautilus_trader
- zipline-reloaded (Apache-2.0): https://github.com/stefan-jansen/zipline-reloaded
- QuantConnect Lean (Apache-2.0): https://github.com/QuantConnect/Lean
- DuckDB (MIT): https://github.com/duckdb/duckdb
- Apache Parquet: https://parquet.apache.org/
- ArcticDB (BSL 1.1): https://github.com/man-group/ArcticDB
- PyPortfolioOpt (MIT): https://github.com/robertmartin8/PyPortfolioOpt
- Riskfolio-Lib (BSD-3): https://github.com/dcajasn/Riskfolio-Lib
- skfolio (BSD-3): https://github.com/skfolio/skfolio
- MLflow (Apache-2.0): https://github.com/mlflow/mlflow
- MQL5 `OrderCheck`: https://www.mql5.com/en/docs/trading/ordercheck
- MQL5 trade return codes: https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes

---

## Appendix B — local integration map

| File / module | Current role | Proposed addition | Risk |
|---|---|---|---|
| `core/mt5_client.py` | MT5 wrapper; `order_check` inside `send_order` | Persist check result; preflight pending orders; log filling mode | Low; logging + validation |
| `execution/executor.py` | Builds and sends market orders; partial closes; trailing | Record requested/filled price, spread, latency; optional limit path | Medium for limit path |
| `core/state_store.py` | SQLite `decisions`, `events`, `evaluations`, `equity_log`, `guardian_state` | `fills`, `order_checks`, `trials` tables (or extend `events`) | Low |
| `agents/kronos_agent.py` | Kronos forecast, ensemble, OOD, signal | Log full paths and dispersion; ATR-relative OOD | Low |
| `core/kronos_score.py` | Grades next-bar hit/miss; summary | Grade 1/4/16 bars; reliability bins; Brier/calibration | Low |
| `agents/risk_agent.py` | Sizing, spread/position/hours/cooldown gates | Correlation cap, heat reporting | Medium; may reduce trades |
| `research/tune.py` | Chronological split, candidate grid, holdout gates | Purged/embargoed CV; registry write | Medium; changes selection |
| `research/backtest.py` | Cost-aware replay, next-bar fills, SL/TP, gaps | Slippage distribution, fill model, payload injection | Medium |
| `research/manifest.py` | Data/code/config/environment hashes | Trial registry linkage | Low |
| `market/features.py` | Causal features, sessions, structure | Macro regime features with as-of joins | Medium; leakage risk |
| `core/news_filter.py` | ForexFactory blackout guard | Log blocked windows; counterfactual analysis | Low |
| `runner.py` | Live loop, forecast grading, journal | Consume shadow forecasts; reconcile on startup | Medium |
| `config.example.json` | Weights, Kronos, news, risk | `weight_kronos` flag; heat/correlation caps | Low |

---

## 12. First five additions to prototype (prioritized)

These are ordered by dependency, not by score. Each has a timebox, integration points, a concrete experiment and a pass/fail gate.

### 1. Fill, slippage, latency and `OrderCheck` instrumentation — 3–5 days

**Why first:** every later conclusion about a strategy depends on knowing what execution actually costs. The live journal has 9 fills and 23 rejects; the replay uses a fixed slippage assumption.

**Integration points**

- `core/mt5_client.py`: persist `mt5.order_check` result (`retcode`, `margin`, `margin_free`, `comment`) before send; persist `order_send` result.
- `execution/executor.py`: record `requested_price`, `filled_price`, `spread_points` at send, `latency_ms`, `deviation`, `type_filling`.
- `core/state_store.py`: new `fills` table (or extend `events` with structured columns).

**Experiment:** run the demo for 2 weeks; compare live fills to replay assumptions on the same signals; compute slippage p50/p90 by session and volatility bucket.

**Gate:** 100% of fills and rejects stored; replay slippage within 20% of live p50. If not, fix logging before any strategy research.

**Rollback:** logging only; no trading behaviour change.

### 2. Kronos shadow ablation with horizon-correct grading — 1–2 weeks

**Why second:** the highest-weighted voter is unvalidated and its scorecard measures the wrong horizon.

**Integration points**

- `config.example.json`: `weight_kronos: 0` for shadow (or a feature flag).
- `agents/kronos_agent.py`: log every ensemble path; expose dispersion.
- `core/kronos_score.py`: grade h=1,4,16; store reliability bins; compute Brier and calibration slope.
- `research/backtest.py`: inject stored payloads so the replay uses the same forecasts.

**Experiment:** five arms (none, 0.5, 1.1, veto-only, size-only), three seeds, identical bars and costs. XAUUSD M15 first; add H1 only if the M15 result is positive.

**Gate:** any Kronos arm must beat no-Kronos by ≥0.05R on ≥200 trades, not increase max DD by >20%, and show calibration slope 0.8–1.2. Otherwise set `weight_kronos: 0` and document why.

**Rollback:** config change; no code removal.

### 3. Trial registry + purged/embargoed CV + DSR/PBO — 2–3 weeks

**Why third:** without it, the meta-labeling pilot and every regime scan will generate false discoveries.

**Integration points**

- New `research/registry.py`: append-only JSONL, schema in §8.3.
- New `research/validation.py`: purged walk-forward splits with embargo ≥16 bars.
- `research/tune.py`: use the new splits; write a trial row before each run.
- New `research/stats.py`: DSR, PBO, SPA wrappers (`arch` for SPA).

**Experiment:** re-run the 119-candidate study under purged CV; compare the validation ranking to the old holdout ranking; compute DSR/PBO for the family.

**Gate:** 100% of trials recorded; CV ranking correlates with holdout (Spearman > 0.5); DSR computed for every family. If the old ranking does not reproduce, treat all prior winners as unproven.

**Rollback:** research-only; no live path.

### 4. Correlation cap, heat reporting and reconciliation — 1 week

**Why fourth:** the system is already low-heat, but two USD positions can be one bet, and local/broker divergence is a tail risk.

**Integration points**

- `agents/risk_agent.py`: rolling correlation of returns; block a second position above 0.7 correlation when combined heat >1.0%.
- `core/state_store.py`: log heat at every decision.
- New `core/reconciler.py`: compare local positions/orders/deals with `mt5.positions_get`, `orders_get`, `history_deals_get`; alert on mismatch.

**Experiment:** replay with/without the correlation cap; fault-inject a missing position in demo and verify the alert.

**Gate:** max DD down ≥15% with ≤10% expectancy loss; zero unexplained mismatches for 2 weeks. If the cap only cuts trades without improving DD, remove it.

**Rollback:** config flag; reconciliation is read-only.

### 5. Pre-registered session/regime scan, then meta-labeling pilot — 4 weeks

**Why fifth:** it is the highest-EV alpha idea, but only after measurement and validation exist.

**Integration points**

- `market/features.py`: session flags, realized vol percentile, macro regime (real yield, DXY, GVZ) with as-of joins.
- New `research/edge_scan.py`: pre-registered hypotheses, one row per cell in the registry.
- New `research/meta_label.py`: triple-barrier labels, LightGBM, purged CV, calibration.

**Experiment:** Phase A (1 week): session × agent × volatility scan on validation only, with DSR across the family. Phase B (3 weeks): meta-label the surviving primary signals; compare to primary alone on a forward paper window.

**Gate:** Phase A requires one cell with ≥200 trades that survives DSR at 5%. Phase B requires +0.05R OOS, or 30% fewer trades at equal expectancy, with Brier better than base rate. If Phase A finds nothing, do not run Phase B; report the null.

**Rollback:** research-only until a gate passes; any live change is a config flag.

---

*End of report. No other files were changed; nothing was committed.*
