# Edge, adaptation and external-repo review — 2026-12-20

Read-only status review. This report records what the system has actually
validated, what adapts today, what does not adapt, and what was learned from
existing public repositories. It is not an edge claim and does not change
`config.json`, open live trading or promote any engine.

## 1. Current evidence in one table

Source of truth: `research/trials/trials.jsonl` (7 rows, 6 unique trials after
taking the latest revision per `trial_id`) and `research/strategy_status.json`.

| Item | State |
|---|---|
| Pre-registered trials passed | **0** |
| Pre-registered trials failed after costs | **5** |
| Trials still pending | **1** — London + overlap, 4-ATR target (`legacy_london_tp4`) |
| Pending trial evaluation opens | **2027-01-27 23:59 UTC**, only with >= 100 candidate trades |
| Pending trial coverage at review | **171** fresh XAUUSD M15 bars in `trial1` (2026-12-17 00:00 to 2026-12-18 20:30 UTC) |
| Engine promotion state | All **5** engines research-only; `live: false`; 0 live-promoted |
| Source digest | Matches frozen `code_digest` `af9e062a…89bc04` |
| Validated positive edge | **None** |

Per-trial results and metrics are intentionally not repeated here beyond the
high-level state above. Pending-trial trades, expectancy and P&L are not
computed or displayed until the evaluation opens; the console shows coverage
only.

## 2. Why the verdict is "no validated edge"

- **Legacy baseline after costs is flat to negative**, and every filter study
  improvement has a bootstrap interval crossing zero. In
  [`legacy-filter-study-2026-12-16.md`](legacy-filter-study-2026-12-16.md),
  the baseline-to-candidate expectancy moved from -0.011R to +0.025R (dev),
  -0.003R to +0.069R (already-spent later window) and +0.021R to +0.040R
  (H1). That is a risk-adjusted hypothesis, not statistical evidence, so it
  is isolated in the git-ignored `config.paper-candidate.json` and locked in
  forward trial 1.
- **The entry signal carries no proven information.** In
  [`signal-information-2026-12-10.md`](signal-information-2026-12-10.md),
  M15 train +1R-touch rate was 45.12% [43.33, 46.83] and forward was 48.20%
  [45.63, 50.82]; H1 was near 50% and every skill interval includes zero.
  The verdict was **NO INFORMATION** — exits and sizing cannot fix a signal
  that does not win the +1R race before the stop.
- **No session or regime cell rescues it.** The
  [`session-regime-edge-scan-2026-12-09.md`](session-regime-edge-scan-2026-12-09.md)
  replayed 3,935 trades (3,775 eligible net-R trades) across 12 cells; every
  cell was negative, the best was `asia | high_vol` at -0.0236R, and
  Romano-Wolf correction gave p = 1.0. No filter was added.
- **The last added signal family also failed.**
  [`xauusd-htf-smc-2026-12-14.md`](xauusd-htf-smc-2026-12-14.md) produced
  32 aligned trades, -4.45R net (PF 0.71, expectancy -0.139R), below the
  100-trade floor and worse than unfiltered; recorded `fail`.
- **Validation infrastructure works, but does not create an edge.**
  [`v2-upgrade-2026-12-13.md`](v2-upgrade-2026-12-13.md) added the journal,
  risk governor, reject-only AI veto, promotion gate and pipeline. The
  XAUUSD M15 replay remains negative after costs (PF 0.96) and the forward
  window failed every net-R gate. The EA demo soak (+1.97R, t = 0.21) is
  execution-coverage evidence, not strategy edge.

## 3. What adapts today (and what does not)

Allow-listed from live `config.json` (secrets and credentials are never
read or exposed):

- **Signal:** weighted consensus across trend 1.1, momentum 0.9, reversion
  0.4, breakout 1.0, pullback 0.6 and Kronos 1.1, consensus threshold 0.30,
  EMA 12/34, ATR 14. Kronos runs three passes (H1/H4/D1) and requires 0.60
  agreement. News filtering is enabled (10 minutes before/after, high impact).
- **Risk guards:** 0.5% risk per trade, 2.5x max notional leverage, max 2
  positions, max 1 per symbol, 3% daily loss limit, 15% max drawdown,
  40-point default spread gate (80 points for XAUUSD), trading hours
  `[0, 24]` UTC in live config.
- **Trade management:** 1.5-ATR stop, 3.0-ATR target, breakeven at 1.0 ATR,
  1.0-ATR trailing with 0.25 step, 50% partial at 1R, 0.62 dead-market ATR
  ratio and a 300-second same-symbol cooldown.
- **Hard guards:** AI veto disabled (when on it is reject-only), LLM approval
  not required, V2 pipeline not live-enabled, EA `allow_live` false, funded
  size 0.00, live start rejected with `403 live_disabled`.

These mechanisms **adapt entries and exposure to current volatility, spread,
session and account state**. They are rules reacting to market state; they
do not learn online. Weights and thresholds are static, there is no rolling
retraining, no online parameter fitting and no automatic promotion. That is
deliberate: adaptive fitting on small, reused windows would mostly learn
noise and is blocked while the frozen forward trial is pending.

## 4. External repositories reviewed

Reviewed publicly for patterns only; no code was copied and no dependency was
added. Star counts, screenshots and claimed profits were treated as
marketing, not evidence.

| Repository | Useful pattern | What we took / did not take |
|---|---|---|
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | Dry-run/backtest modes, exchange protections, walk-forward overfitting checks | Kept the dry-run-first workflow and protection/risk guards; did not import the framework or its hyperopt tuning |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) | Multi-agent debate and structured research roles | Research inputs remain optional context; LLM/multi-agent approval is not evidence and is not enabled |
| [microsoft/qlib](https://github.com/microsoft/qlib) | Point-in-time data discipline and rolling model evaluation | Reinforced causal feature/trial registration; no model stack adopted |
| [AI4Finance-Foundation/FinRL](https://github.com/AI4Finance-Foundation/FinRL) | RL environments and cost-aware training | Not adopted: RL needs a validated simulator and much more untouched data than exists here |
| [jesse-ai/jesse](https://github.com/jesse-ai/jesse) | Simple strategy definitions with realistic backtests | Reinforced keeping the strategy simple; no framework migration |
| [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | Event-driven research/live parity | Right long-term direction; migration cost is too high and code is frozen for the pending trial |
| [QuantConnect/Lean](https://github.com/QuantConnect/Lean) | Deterministic engine and report artifacts | Reference only; not a fit for this small MT5 stack |
| [hummingbot/hummingbot](https://github.com/hummingbot/hummingbot) | Execution/connector abstractions and risk controls | Kept existing bridge/EA boundary; no connector rewrite |
| [virattt/ai-hedge-fund](https://github.com/virattt/ai-hedge-fund) | Analyst roles and explainable signals | Treated as an agent-design example, not a source of edge |
| [stefan-jansen/machine-learning-for-trading](https://github.com/stefan-jansen/machine-learning-for-trading) | Walk-forward splits, realistic costs, lookahead checks | Matches the existing validation design; no new strategy adopted |
| [francomascareloai/EA_SCALPER_XAUUSD](https://github.com/francomascareloai/EA_SCALPER_XAUUSD) | MQL5 EA-side filters and session handling | Reviewed for guard ideas only; EA live mode stays off and changes are frozen |
| [GifariKemal/xaubot-ai](https://github.com/GifariKemal/xaubot-ai) | XAUUSD-specific AI/news workflow examples | Not adopted; unproven outside its own claimed windows |
| [naplesblue/riskbound](https://github.com/naplesblue/riskbound) | Risk-bound sizing / governor style constraints | Concept already covered by the risk governor; no code imported |

Common lesson: mature repositories are better at **bookkeeping, safety and
reproducibility** than at handing over a profitable strategy. Their claimed
performance usually assumes different spreads, slippage, sessions or
multiple-testing allowances. The binding constraint here is the signal, not
the framework, so adopting a new stack would add risk without adding edge.

## 5. Change made on 2026-12-20

One small, simple, read-only improvement:

- `api/services/edge_service.py`: read-only aggregation of the latest
  revisions from `research/trials/trials.jsonl`, engine promotion state from
  `research/strategy_status.json`, a safe allow-list of adaptation settings
  from `config.json`, and the existing allow-listed trial coverage payload.
  Malformed or unreadable files fail closed as `available: false` reasons and
  never produce an invented verdict; pending-trial metrics/P&L and config
  secrets are never forwarded.
- `GET /api/v1/edge/status`: auth-protected, read-only endpoint.
- `/edge` console page: shows the verdict, trial evidence table, engine
  promotion state, forward-trial coverage and current adaptation/guards, with
  explicit unavailable states.
- `SafetyBanner` now states the current reality (five failed trials, one
  locked pending trial, no validated edge) and links to `/edge`.

No entry filters were added, no strategy parameters were changed, live
trading remains disabled and the frozen source digest is unchanged. Follow-up
hardening now rejects wrong-shaped top-level config sections with
`503 config_invalid`, reports config health on `/health`, and keeps startup
alive with safe loopback bridge defaults. A subsequent read-only mathematical
diagnostics layer is documented in
[`math-diagnostics-spent-caches-2026-12-20.md`](math-diagnostics-spent-caches-2026-12-20.md);
it changes no strategy/config and never reads `trial1`. A robustness follow-up
added Lo-MacKinlay heteroskedasticity-robust variance-ratio z/p, circular
block-bootstrap intervals, order-1 DFA and split-half stability; the robust
check weakens rather than strengthens the nominal tilt (no robust VR(2) p below
0.0567 across the 12 caches). The volatility/tail follow-up shows universal
conditional heteroskedasticity (ARCH-LM and squared-return memory), fat tails
(Jarque-Bera), mixed leverage-style proxies and range volatility agreeing with
close-to-close realized volatility; this again argues for volatility-scaled,
tail-robust inference rather than a tradable edge. The EWMA-scaling/EVT
follow-up then shows causal EWMA standardization (lambda 0.94) removes most
linear ARCH/squared-return clustering (only 1 of 12 caches still rejects at 5%)
while standardized excess kurtosis stays 10.0–75.3 and Jarque-Bera still
rejects everywhere; Hill loss/gain tail indices are 2.11–2.92 and the Pareto
EVT 99% VaR is 0.94–1.03x the historical 99% VaR with ES 0.4–19.2% higher.
Latest verified suite after that addition: **719 Python tests passed**; web
**127 tests passed across 31 files**, typecheck and build pass.

## 6. Next honest steps

1. Keep the dry-run `legacy_london_tp4` collector saving fresh post-cutoff
   XAUUSD M15 bars into `trial1`; monitor health and coverage only.
2. At or after **2027-01-27 23:59 UTC** with >= 100 candidate trades, run the
   pre-registered evaluator once and record pass/fail honestly.
3. A pass only opens the promotion-gate discussion (explicit operator
   sign-off still required); funded/live remains off. A fail retires the
   candidate and sends research back to a genuinely new hypothesis that must
   wait for a new untouched window.
