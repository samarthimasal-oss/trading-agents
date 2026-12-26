# Research and Strategy Tester reports

> **Gemini/LLM removed 2026-12-06;** historical references below describe the prior system.

These are **honest, in-sample or out-of-sample research reports** for the
Python strategy engines and the native MQL5 EA (`TradingAgentsEA`). They prove
the code runs and the validation pipeline works. They are **not** evidence of
an edge and must not be used to promote a strategy to live trading.

## Fail-closed research validation gate (2026-12-24)

[`validation-gate-2026-12-24.md`](validation-gate-2026-12-24.md) documents the
non-frozen, paper-only `validation_gate` package and
`scripts/validation_gate.py` CLI (fixed 12-gate policy at v1.1, 15 thresholds,
deterministic PSR/DSR/MinTRL/MinBTL, CSCV PBO <= 0.05 with at least 4 even
blocks, bounded block-bootstrap CI with at least 4 blocks, 2x cost stress,
purged walk-forward metadata, trial disclosure and sealed-`trial1` refusal).
Every verdict keeps live disabled and auto-promotion off; `PASS` means manual
paper/forward review only. The curated policy catalog
[`validation-gate-policy-2026-12-24.json`](../validation-gate-policy-2026-12-24.json)
is surfaced read-only in the Lean Ledger. No candidate was evaluated or
promoted, no holdout was opened, no frozen path changed and `trial1` was not
read. Evidence remains **NO VALIDATED POSITIVE EDGE** (0 passed / 5 failed / 1
sealed official; 0 passed / 5 rejected labs); live stays disabled.

## Trading engine architecture research - primary sources (2026-12-24)

[`engine-architecture-research-2026-12-24.md`](engine-architecture-research-2026-12-24.md)
reviews official documentation from NautilusTrader, QuantConnect LEAN,
Freqtrade and MQL5: shared event-driven backtest/live core, execution-time risk
checks, unknown order outcomes, reconciliation, event sourcing, reality
modeling, lookahead/recursive indicator checks and broker return codes. It
maps these to numbered post-freeze engineering rules (F1-F4 remediation only
after the sealed trial) and explicitly notes that architecture cannot create
an edge or justify migrating frozen code now.

## Validation and overfitting-control research - primary sources (2026-12-24)

[`engine-validation-research-2026-12-24.md`](engine-validation-research-2026-12-24.md)
reviews PSR/MinTRL, Deflated Sharpe Ratio, CSCV PBO (reject > 0.05), MinBTL
(5 years ~ 45 independent configs), multi-signal bias and transaction-cost
evidence from Bailey/Lopez de Prado et al., Novy-Marx, Novy-Marx & Velikov,
scikit-learn and Freqtrade. It records the frozen `research/validation.py`
docstring discrepancy (0.5 comfort wording vs primary-source 0.05), the limits
of self-attested evidence and numbered pre-registration rules. No new strategy
was tested, no spent sample was re-tuned and no edge is claimed.

## Lean Ledger evidence dossier: rejected lab holdouts (2026-12-24)

[`lean-ledger-evidence-dossier-2026-12-24.md`](lean-ledger-evidence-dossier-2026-12-24.md)
documents the read-only research dossier extension that surfaces the rejected
pre-registered non-frozen lab hypotheses next to the official trial registry
(0 passed / 5 failed / 1 sealed; five rejected labs as of 2026-12-26). The
curated catalog
[`research-labs-2026-12-24.json`](../research-labs-2026-12-24.json) carries
each lab's holdout metrics and failed gates; tests cross-check every field
against the saved holdout JSON outputs. No strategy was promoted, no forward
trial was opened, no `trial1` data was read and no frozen path changed. Live
stays disabled.

## Six-currency G10-ex-majors FX carry - pre-registered holdout (non-frozen lab, 2026-12-26)

[`fxcarry-preregistration-2026-12-26.md`](fxcarry-preregistration-2026-12-26.md)
and
[`fxcarry-holdout-results-2026-12-26.md`](fxcarry-holdout-results-2026-12-26.md)
record a fifth pre-registered hypothesis on a 2007-2026 Yahoo FX + BIS
policy-rate holdout (pre-registration commit `2356064`, pushed before
evaluation): monthly dollar-neutral long-top-two / short-bottom-two carry
across AUD, NZD, CAD, CHF, SEK and NOK versus USD, 1.5% annual gross swap
haircut plus 2.5-10 bps one-way costs. On 239 months net CAGR was -0.77%,
Sharpe -0.194, t-stat -0.87, bootstrap 95% CI for mean month
[-0.1839%, +0.0665%], max drawdown -21.9%, and cost-stress net CAGR -2.29%.
**Eight of ten gates failed** (only minimum months and drawdown vs the
equal-weight long basket passed). Gross CAGR was +0.79% (Sharpe 0.235, t 1.05)
before the swap haircut and turnover; it was not significant and did not
survive costs. The hypothesis is rejected: no promotion, no forward trial and
no re-tuning on the now-spent sample. Output:
[`fxcarry-holdout-2026-12-26.json`](fxcarry-holdout-2026-12-26.json).
Frozen source, `config.json`, funded size and pending `trial1` were untouched.

## Post-freeze execution and indicator edge-case audit (2026-12-24)

[`execution-risk-audit-2026-12-24.md`](execution-risk-audit-2026-12-24.md)
and
[`execution-risk-audit-2026-12-24.json`](execution-risk-audit-2026-12-24.json)
document a fake-broker-only read-only reproducer (`scripts/execution_risk_audit.py`)
that finds four pre-existing frozen-path defects, none fixed while `trial1` is
pending: a +0.10% quote move before order send can lift actual stop risk from
$48 to $80 against a $50 budget (1.60×); a broker `freezing_level` above
`2 × stops_level` can lift risk to $125 (2.50×); `close_position` lets an
`MT5Error` escape, delaying an opposite-consensus close until the next bar and
skipping later symbols; and RSI maps a pure-gain series to 50 instead of 100.
No real MT5 connection or order was used, no frozen path was edited and no
`trial1` data was read. The evidence verdict is unchanged: 0 passed trials,
5 failed, 1 sealed; no validated edge; live stays disabled.

## Trend-filtered cross-sectional ETF momentum — pre-registered holdout (non-frozen lab, 2026-12-24)

[`xsmom-trend-preregistration-2026-12-24.md`](xsmom-trend-preregistration-2026-12-24.md)
and
[`xsmom-trend-holdout-results-2026-12-24.md`](xsmom-trend-holdout-results-2026-12-24.md)
record a fourth pre-registered hypothesis on a fresh 2018-2026 Yahoo ETF
holdout (pre-registration commit `332f607`, pushed before evaluation): monthly
long-only top-three 12-1 cross-sectional momentum across nine asset-class ETFs,
holding only ETFs whose adjusted close is above their 200-day simple moving
average, 5 bps one-way costs. On 94 months (2019-01 to 2026-12) net CAGR was
9.24%, Sharpe 0.799, t-stat 2.24, bootstrap 95% CI for mean month
[+0.1046%, +1.4566%], and max drawdown -20.1%. It passed 8 of 10 gates but
**failed the -20% max-drawdown gate (-20.1%) and the benchmark drawdown gate
(-20.1% vs -18.6%)**, so the hypothesis is rejected: no promotion, no forward
trial and no re-tuning on the now-spent sample. Output:
[`xsmom-trend-holdout-2026-12-24.json`](xsmom-trend-holdout-2026-12-24.json).
Frozen source, `config.json`, funded size and pending `trial1` were untouched.

## Consensus persistence, quote-spread hurdle and stability pass (2026-12-24)

[`consensus-persistence-2026-12-24.md`](consensus-persistence-2026-12-24.md)
adds read-only closed-bar consensus persistence diagnostics (current run,
direction flips, direct reversals, pass/fail changes, 24-bar history), an
entry-side quote-spread cost hurdle as % of stop/target/ATR (explicitly not a
gate and excluding commission, slippage, swap and exit costs), and a
consecutive-bar stability pass to the spent-sample audit. On the committed
12,000-bar XAUUSD M15 sample (11,760 snapshots after 240-bar warm-up),
direction flipped on 1,666/11,759 transitions (14.17%), with 876 passed runs,
230 single-bar runs (26.26%), median run 5 bars and mean 11.08. This is
**descriptive, spent-sample structure only** — no trades, costs or PnL are
replayed, `trial1` is not read, and no edge is claimed. Live stays disabled.

## Trade quality, consensus structure and external repos (2026-12-23)

[`trade-quality-research-2026-12-23.md`](trade-quality-research-2026-12-23.md)
adds read-only consensus-structure diagnostics (single-voice threshold clears,
leave-one-out criticality, active quorum, opposition, flat-voice inclusion in
blended confidence) and a spent-sample audit script. On the committed
12,000-bar XAUUSD M15 sample (1,470 snapshots), consensus passed 82.11% and
97.43% of passed snapshots could be cleared by one voice alone; blended
confidence averaged 0.518 versus 0.690 active-only. This is **descriptive,
spent-sample structure only** — no trades, exits, costs or PnL are replayed,
`trial1` is not read, and no edge is claimed. The Lean Ledger now surfaces
these structural warnings, the "NO VALIDATED POSITIVE EDGE" dossier
(0 passed / 5 failed / 1 sealed until 2027-01-27 23:59 UTC), and a curated
14-repository metadata catalog
([`external-repos-2026-12-23.json`](../external-repos-2026-12-23.json))
verified via GitHub API/LICENSE files; no external code was copied or imported.
Verification: **785 tests** exit 0, secret audit clean, frozen paths,
`config.json` and the trial registry untouched. Live stays disabled.

## Lean legacy agent simplification (isolated branch, 2026-12-22)

[`lean-legacy-agent-2026-12-22.md`](lean-legacy-agent-2026-12-22.md) records a
non-research cleanup on branch `simplify/agent-filters`: the live legacy path
drops the dead-market ATR veto, trading-hours/cooldown gates, legacy news
blackout, Kronos voting/confluence/exit-watch and live partial/breakeven/
trailing/time-stop management. The five quant agents, ATR SL/TP,
opposite-consensus exit and all quote/spread, sizing, margin, leverage,
Guardian/governor, funded and V2 safety gates remain. Kronos stays
display/scorecard telemetry only; `config.json` keys are unchanged and
accepted. No edge is claimed. `main`, `config.json`, funded size and pending
`trial1` were untouched, and the pending trial still refuses to evaluate on
source-digest drift. The branch also ships the read-only Lean Ledger
observatory (`python -m leanboard --config config.json --port 8767`) built
from scratch under `leanboard/`; see the report and README. Full suite:
**774 passed**; secret audit clean.

## Low-volatility sector rotation - pre-registered holdout (non-frozen lab, 2026-12-22)

[`lowvol-sector-preregistration-2026-12-22.md`](lowvol-sector-preregistration-2026-12-22.md)
and
[`lowvol-sector-holdout-results-2026-12-22.md`](lowvol-sector-holdout-results-2026-12-22.md)
record the third pre-registered hypothesis of the cycle: monthly long-only
rotation into the three lowest-volatility US sector SPDR ETFs (XLB, XLE, XLF,
XLI, XLK, XLP, XLU, XLV, XLY) using trailing 252-day realized volatility,
5 bps one-way costs. On the 2000-2017 Yahoo holdout (214 months) net CAGR was
7.61%, Sharpe 0.702, t-stat 2.97, bootstrap 95% CI for mean month
[+0.1796%, +1.1071%], and max drawdown -33.9%. It beat the equal-weight
buy-and-hold benchmark on Sharpe (0.575) and drawdown (-49.3%), and passed 9
of 10 gates, but failed the pre-registered max-drawdown gate (-30%). Any gate
failure rejects the rule: no promotion, no re-tuning and no forward trial.
The low-volatility sector family is closed for this cycle. Output:
[`lowvol-sector-holdout-2026-12-22.json`](lowvol-sector-holdout-2026-12-22.json).
Frozen source, `config.json`, funded size and pending `trial1` were untouched.

## Cross-sectional ETF momentum - pre-registered holdout (non-frozen lab, 2026-12-22)

[`xsmom-etf-preregistration-2026-12-22.md`](xsmom-etf-preregistration-2026-12-22.md)
and
[`xsmom-etf-holdout-results-2026-12-22.md`](xsmom-etf-holdout-results-2026-12-22.md)
record the second pre-registered hypothesis of the cycle: monthly 12-1
cross-sectional momentum across nine asset-class ETFs (SPY, IWM, EFA, EEM,
TLT, IEF, GLD, DBC, VNQ), long-only top three positive-momentum funds, equal
weight, 5 bps one-way costs. On the 2006-2017 Yahoo holdout (129 months) net
CAGR was 7.94%, Sharpe 0.621, t-stat 2.04, bootstrap 95% CI for mean month
[+0.0916%, +1.3082%], and max drawdown -23.9%. It beat the equal-weight
buy-and-hold benchmark on Sharpe (0.523) and drawdown (-36.4%), and passed 9
of 10 gates, but failed the pre-registered max-drawdown gate (-20%). Any gate
failure rejects the rule: no promotion, no re-tuning and no forward trial.
The cross-sectional momentum family is closed for this cycle. Output:
[`xsmom-etf-holdout-2026-12-22.json`](xsmom-etf-holdout-2026-12-22.json).
Frozen source, `config.json`, funded size and pending `trial1` were untouched.

## Daily time-series momentum - pre-registered holdout (non-frozen lab, 2026-12-22)

[`tsmom-d1-preregistration-2026-12-22.md`](tsmom-d1-preregistration-2026-12-22.md)
and
[`tsmom-d1-holdout-results-2026-12-22.md`](tsmom-d1-holdout-results-2026-12-22.md)
record a single pre-registered test of daily 63-bar time-series momentum
(long-only, equal weight across positive-momentum XAUUSD/EURUSD/GBPUSD/USDJPY,
weekly rebalance, full costs) on untouched 2005-2017 daily data (Yahoo
`GC=F` + FX). The rule was selected on spent 2018-2025 MT5 D1 bars (dev net
CAGR 8.25%, Sharpe 0.992). On the 2005-2017 holdout (661 weeks) net CAGR was
3.10%, Sharpe 0.347, max drawdown -20.3%, and the 95% block-bootstrap CI for
the mean week was [-0.0316%, +0.1707%]. **3 of 8 gates failed** (Sharpe >= 0.40,
CI low > 0, max drawdown >= -20%), so the hypothesis is rejected: no promotion,
no re-tuning on the spent holdout, and no forward trial. Outputs:
[`tsmom-d1-dev-2026-12-22.json`](tsmom-d1-dev-2026-12-22.json),
[`tsmom-d1-holdout-2026-12-22.json`](tsmom-d1-holdout-2026-12-22.json).
Frozen source, `config.json`, funded size and pending `trial1` were untouched.

## Mathematical diagnostics on spent caches (Python/console, 2026-12-20)

[`math-diagnostics-spent-caches-2026-12-20.md`](math-diagnostics-spent-caches-2026-12-20.md)
adds a read-only mathematical diagnostics layer over 12 allow-listed spent
caches (never `trial1`): Hurst exponent (aggregated variance plus DFA
cross-check), variance-ratio ladder with homoskedastic and Lo-MacKinlay
robust z/p, autocorrelation and Ljung-Box, circular block-bootstrap 95%
intervals, split-half stability, AR(1)/Ornstein-Uhlenbeck half-life, efficiency
ratio, permutation entropy, realized/Parkinson/Garman-Klass/Rogers-Satchell
volatility, higher moments, Jarque-Bera, ARCH-LM lags 5/10, squared-return
autocorrelation/Ljung-Box, leverage-style next-bar proxies, empirical
one-bar 95%/99% historical VaR/expected shortfall, causal EWMA volatility
scaling (lambda 0.94) that re-tests clustering on standardized returns, and
Hill tail indices with a Pareto EVT 99% loss estimate. On the three XAUUSD
spent windows the shape is close to a random walk with a tiny mean-reverting
tilt (H 0.495–0.527, VR(2) 0.969–0.983, AC(1) -0.016 to -0.031) and no edge
claim; after the robust follow-up no spent cache has a significant robust VR(2)
at 5% (p 0.0567–0.8258) and 6 of 36 unadjusted bootstrap intervals exclude
their null. The volatility/tail follow-up finds universal conditional
heteroskedasticity and fat tails across the 12 caches, mixed leverage proxies
and range volatility that agrees with close-to-close realized volatility. EWMA
scaling removes most linear variance clustering (ARCH-LM still rejects in only
1 of 12 caches) while standardized excess kurtosis stays 10.0–75.3 and
Jarque-Bera still rejects everywhere; Hill tail indices are 2.11–2.92 and the
Pareto EVT 99% VaR is 0.94–1.03x the historical 99% VaR with ES 0.4–19.2%
higher — again warning that Gaussian/AR(1) standard errors overstate precision
rather than supporting a strategy. No strategy/config code changed. Exposed as
the read-only `GET /api/v1/math/diagnostics` endpoint, `/math` console page and
`python scripts/math_diagnostics.py`. Latest full suite after this addition:
**719 passed**; web 127 passed across 31 test files, typecheck and build pass.

## Edge, adaptation and external-repo review (Python/console, 2026-12-20)

[`edge-adaptation-and-external-repos-2026-12-20.md`](edge-adaptation-and-external-repos-2026-12-20.md)
consolidates the current evidence (0 passed, 5 failed, 1 pending locked until
2027-01-27 23:59 UTC; all five engines research-only; no validated edge),
what adapts today versus what does not, and the patterns reviewed in public
repositories (Freqtrade, TradingAgents, Qlib, FinRL, Jesse,
NautilusTrader, LEAN, Hummingbot, ai-hedge-fund, machine-learning-for-trading,
EA_SCALPER_XAUUSD, xaubot-ai, riskbound). No external code was adopted and
no entry filters were added. The read-only `GET /api/v1/edge/status` endpoint
and `/edge` console page now surface that verdict, latest-revision trial
evidence, engine promotion state and allow-listed adaptation settings; the
safety banner now links to `/edge`. Follow-up hardening on the same day rejects
wrong-shaped top-level config sections with `503 config_invalid`, reports them
as config-unhealthy on `/health`, and keeps dashboard startup alive with
loopback bridge defaults. After both changes the full suite is **704 passed**;
web 127 passed across 31 test files, typecheck and build pass.

## Legacy filter/management study (Python research, 2026-12-16)

[`legacy-filter-study-2026-12-16.md`](legacy-filter-study-2026-12-16.md)
measures every gate in the legacy consensus path on cached XAUUSD votes (dev
2026-06 → 2026-10, the already-spent 2026-10 → 2026-12 forward window, and one
year of H1). Relaxing the consensus threshold made every window worse and
consensus strength is non-monotonic in outcomes; cooldowns and exit-management
tweaks flip sign between windows. Only London + overlap entries with a 4-ATR
target improved risk-adjusted metrics in all three windows (dev +0.025R,
later +0.069R, H1 +0.040R, all with lower max drawdown) — but every bootstrap
interval crosses zero, so **no filter is promoted and `config.json` is
unchanged**. The candidate is isolated in a local paper profile
(`config.paper-candidate.json`, git-ignored) and pre-registered for a fresh
forward-bar test starting 2026-12-17:
[`legacy-london-tp4-forward-trial-2026-12-16.md`](legacy-london-tp4-forward-trial-2026-12-16.md).
The runner service now accepts one validated `config*.json` name for
`--dry-run` paper trials without mutating the live config. The pre-registered
collector/evaluator (`scripts/legacy_london_tp4.py`) is in place and refuses
to evaluate before 2027-01-27 23:59 UTC and fails closed on source-digest
drift or tick-archive fetch errors; online evaluation always refreshes tick
stats. The legacy Flask dashboard also refuses live runner starts with
`live_disabled`. The FastAPI console also exposes the read-only Kronos forecast
scorecard, fill-quality telemetry, an allow-listed forward-trial coverage
panel and a read-only System & Logs page (health, runtime paths and tailed
runner/dashboard/watchdog logs). The dashboard's read-only MT5 adapter
reconnects once after a terminal-restart IPC error. Unavailable journal or
deal-history data is shown as unknown/error rather than zeros on Funnel, Journal,
Overview, Risk Centre and Learning Centre. The read-only journal adapter
distinguishes a missing journal from a corrupt/unreadable file or a file with no
schema, and journal endpoints, Overview, Live Trading, Committee and Execution
Quality surface per-source availability and reasons instead of empty-state
claims. The same corrupt-vs-missing distinction covers the Kronos scorecard,
committee board, AI live snapshot, governor state, research overrides, news
calendar, Kronos timeframe cache and the runner pid file; a corrupt overrides
file blocks scans, replays and writes instead of being silently replaced by
defaults, and an unreadable pid file makes runner starts and settings saves fail
closed so a duplicate runner cannot be spawned. Wrong-shaped state payloads are
reported as unavailable with a reason, and a `config.json` that is not an object
or has a wrong-shaped top-level section (for example `trading` as a list) is
rejected as `503 config_invalid` with the offending section names instead of
crashing a page; `/health` reports `config.ok=false` and degrades, while startup
tolerates malformed sections with safe loopback bridge defaults. Latest full
suite: **704 passed**; web 127 passed across 31 test files, typecheck and build
pass.

## V2 upgrade and risk governor (Python, 2026-12-13)

[`v2-upgrade-2026-12-13.md`](v2-upgrade-2026-12-13.md) covers the
`upgrade/next-generation` work: trade journal, independent risk governor,
reject-only AI veto, promotion gate, one-decision pipeline and dashboard
controls. Full suite after the post-merge AI console and broker audit:
**569 passed**. The XAUUSD M15 replay remains
**-$15,631.33 after costs (PF 0.96, 30.4% max DD, 16.1 trades/day)** and the
out-of-sample forward window fails every net-R gate (455 trades, -0.178R,
PF 1.00, bootstrap interval crossing zero). No engine is promoted; funded
live remains blocked.

## XAUUSD H4-aligned SMC (Python research, 2026-12-14)

[`xauusd-htf-smc-2026-12-14.md`](xauusd-htf-smc-2026-12-14.md) is a
pre-registered test of the last open research requirement: does requiring the
completed H4 EMA(20/50) trend to agree with the SMC sweep + displacement setup
improve the frozen forward window? The causal H1/H4 trend columns are now in
the feature layer, but the filter is opt-in and off by default.

**Result: FAIL.** The aligned variant produced 32 trades, **-4.45R** (PF 0.71,
expectancy -0.139R) versus 50 unfiltered trades at -1.94R (PF 0.91). The 95%
interval for aligned mean R is [-0.371, +0.104]; the sample misses the
pre-registered 100-trade floor. H4 alignment reduced frequency but made the
expectancy worse, so the trial is recorded as `fail`, no engine is promoted and
`config.json` is unchanged. Full suite: **547 passed**.

## Phase 2 walk-forward / holdout (Python, 2026-11-12)

`phase2_walkforward_2026-11-12.md` runs the five fixed rule engines across four
contiguous expanding folds plus one untouched 25% holdout on 12,000 XAUUSD M15
bars (2026-05-06 → 2026-11-12).

**Result: FAIL — 2 of 9 gates passed.** 327 out-of-sample trades produced
-6.87R (PF 0.95, expectancy -0.021R); the holdout produced -8.52R over 102
trades (PF 0.83). The bootstrap median is -6.80R and only 1 of 10 parameter
variants is positive. Trend was the only positive OOS engine (+16.92R,
PF 1.40) but lost money in the holdout. Breakout executed zero trades in the
combined portfolio because of the one-position cap; run alone it produced only
five OOS trades.

Report, dataset, JSON and transcript:
[`phase2_walkforward_2026-11-12.md`](phase2_walkforward_2026-11-12.md).

## Performance & reliability upgrade (Python research, 2026-11-26)

[`upgrade-performance-reliability.md`](upgrade-performance-reliability.md)
measures the signal/risk/execution/funnel upgrade on the cached M15 data
(7,980 bars per symbol). The baseline is the engine at `a88a920`; the new
engine fills on the next bar, pays the ask, fills gaps at the gap open,
charges spread/commission/slippage, and mirrors the live 1R partial close,
breakeven, stepped trailing and optional time stop.

**Key result: the baseline's +$14,116.92 XAUUSD profit was inflated by an
execution artifact.** 24 stop exits were booked better than the bar open,
worth +$19,552.20. With the same cooldown the corrected engine returns
+$5,119.46 before costs (it also stops managing next-bar fills with the
pre-entry close and models the live partial), and -$15,631.33 after labelled
costs (PF 0.96). The four-symbol aggregate is -$169,408.83 (PF 0.75). The
corrected cooldown raises trade count by 18.5% (4,339 → 5,143) but does not
create an edge. No engine is promoted; the system stays PAPER/dry-run.

The report's follow-up **cost-aware study** uses a chronological
train/validation/holdout split and 119 challengers plus the live baseline.
The validation winner (momentum-heavy, threshold 0.40, dead-market 0.75) lost
-$58,527.61 with PF 0.63 on the untouched holdout, versus the baseline's
-$63,907.59 and PF 0.64. It lost less in total only by trading less; per-trade
expectancy and PF were worse. It also **worsened the primary symbol**: XAUUSD
lost -$12,345.95 (PF 0.83, -$43.02/trade) versus the baseline's -$8,151.12
(PF 0.89, -$25.96/trade). Every profit gate failed and the new primary-symbol
gate failed too, so `config.json` was not changed. A per-agent horizon scan
found no stable XAUUSD edge across train and validation. Every research report
now embeds a manifest with data, config, signal-cache and code hashes, so a
result can be tied back to its exact inputs; details and the full gate table
are in section 10 of the report.

## Validation infrastructure (Python research, 2026-12-09)

[`validation-infrastructure-2026-12-09.md`](validation-infrastructure-2026-12-09.md)
adds the missing multiple-testing layer: an append-only trial registry, purged
and embargoed walk-forward splits, the Deflated Sharpe Ratio, CSCV Probability
of Backtest Overfitting, White's Reality Check with a block bootstrap, Wilson
and bootstrap intervals, and Brier/ECE calibration. Recording is opt-in
(`python research/tune.py --register-trial`); the live runner never imports the
new modules. 370 Python tests pass. The strategy verdict is unchanged.

## Portfolio visibility and Kronos calibration (Python, 2026-12-09)

[`portfolio-visibility-2026-12-09.md`](portfolio-visibility-2026-12-09.md)
adds read-only portfolio heat and open-book correlation to the runner, the live
board and the dashboard, plus Brier/ECE calibration for multi-run Kronos
forecasts. Neither is a filter: no trade is blocked or promoted by the new
numbers. On the current sample, unanimous Kronos calls hit 46.2% while the
ensemble reported full agreement — evidence that agreement is not yet a
calibrated probability. 385 Python tests pass; the strategy verdict is
unchanged.

## Session/regime edge scan (Python research, 2026-12-09)

[`session-regime-edge-scan-2026-12-09.md`](session-regime-edge-scan-2026-12-09.md)
pre-registers a 15-cell session × ATR-regime family, replays the live quant
baseline on the tuning split's train+validation bars (the holdout is excluded)
and tests it with White's Reality Check. **No cell survives:** the best eligible
cell is `asia|high_vol` at −0.024R over 138 trades, every session and symbol
marginal is negative, and RC p = 1.0. A session filter could only remove trades,
so none was added. The family is recorded in the trial registry as
`…-e4f48235` (decision `fail`); 401 Python tests pass and the strategy verdict
remains **NO CHANGE**.

## Forward test of the live configuration (Python research, 2026-12-09)

[`forward-live-config-2026-12-09.md`](forward-live-config-2026-12-09.md) is the
first test on bars no study has seen. Fresh M15 bars were fetched into a tagged
cache (the frozen 7,980-bar caches are untouched) and the unchanged live config
was replayed from 2026-10-26 19:30 → 2026-12-09 05:45 UTC: 2,010 trades,
**−381.9R, PF(R) 0.61, −$64,636.78**, 95% interval [−0.229, −0.150]. Every
economic gate fails; XAUUSD is flat on R despite a small positive USD PnL. The
forward window is now spent and `config.json` is unchanged (verdict **NO
CHANGE**). The trial is `…-a70cdb8c` (decision `fail`); 414 Python tests pass.

## Signal information (Python research, 2026-12-10)

[`signal-information-2026-12-10.md`](signal-information-2026-12-10.md) removes
the exit policy and asks whether the entries themselves carry direction. Across
four windows (M15 and H1, train/validation and forward), the +1R touch race is
45.1–50.2%, every 95% lower bound is below 50%, and every primary-horizon skill
interval includes zero. **VERDICT: NO INFORMATION.** The M15 forward net is
−0.191R per trade and even the gross expectancy is negative (−0.128R), so costs
are not the cause. No stop/target/filter/sizing change can make these entries
funded-safe; funded size stays 0.00. The forward runs are registered as
`…-dc0c1708` and `…-b661d199` (both `fail`). 455 Python tests pass.

## Phase 3 EA Strategy Tester runs

| Folder | Period | Tester model | Trades | Win rate | Net R | Profit factor | Max DD |
|---|---|---|---:|---:|---:|---:|---:|
| `phase3_ea_2026-08-01_2026-11-01_ohlc` | 2026-08-01 → 2026-11-01 | OHLC (M15) | 202 | 36.63% | **-18.66R** | 0.77 | 26.85R / 12.76% |
| `phase3_ea_2026-10-01_2026-11-01_m1_ohlc` | 2026-10-01 → 2026-11-01 | "Every tick" requested; broker supplied M1 OHLC ticks | 65 | 27.69% | **-14.33R** | 0.51 | 15.93R / 7.55% |
| `phase3_ea_2026-10-01_2026-12-01_every_tick` | 2026-10-01 → 2026-12-01 | Every tick (generated) | 125 | 43.20% | +1.97R | 1.05 | 7.84R / 3.89% |

The December row is a **soak test**, not an edge result: 125 trades with no
runtime or structural errors, but a t-statistic of 0.21 means the +1.97R is
noise. See [`phase3_ea_soak_2026-12-15.md`](phase3_ea_soak_2026-12-15.md).

Common settings: XAUUSD, M15, deposit 100,000 USD, leverage 1:100, native
tester signals only (no Python), risk 0.5% per trade, one position, max 1.00
lot total, spread cap 80 points, UTC+2 server offset. Commission was zero on
this demo account; swap is included.

Each folder contains the EA's `tester_summary.json`, `tester_summary.csv` and
`tester_trades.csv`. The summary includes trades, wins, win rate, net R,
profit factor, expectancy, Sharpe, drawdown, recovery factor, MFE/MAE, spread
cost estimate, and strategy/session/month breakdowns.

## What the EA tester results say

- **No demonstrated edge.** The two archived periods lose money after costs,
  and the December soak is break-even within noise (+1.97R, t-stat 0.21). Trend
  is roughly break-even over the three-month and soak windows (PF 0.94–0.97)
  but lost in the one-month M1 run (PF 0.67); momentum is positive in the soak
  but clearly negative in that one-month run; SMC is negative in both recent
  samples.
- **Breakout was effectively dormant**: one trade in three months. Its
  filters (session range, compression, volume, first close beyond the level)
  are too restrictive for this data. This is a research item, not a pass.
- **Overlap session was the worst** in both archived runs; it was the only
  clearly positive session in the December soak (+4.42R over 51 trades). New
  York was close to break-even in the three-month run.
- **Execution model matters**: the one-month "every tick" request produced
  only M1 OHLC ticks (7,744 ticks) because real tick data was not available
  for this broker/symbol/period. Results differ materially from the OHLC run,
  so treat both as sensitivity checks, not precise simulations. The December
  soak likewise used 15.8M generated ticks, not a real-tick archive.
- The two-month intermediate run (2026-09-01 → 2026-11-01, 137 trades,
  -15.03R, PF 0.73) was superseded by the three-month archive above.
- `max_drawdown_pct` now uses the real deposit captured in `OnInit`; the
  earlier report inferred it from the final balance and could be slightly
  wrong when the tester force-closes a position at the end.

## Bug found and fixed during this pass

This broker reports `SYMBOL_TRADE_TICK_VALUE = 0.1` for XAUUSD while the
contract is 100 oz and one point is 0.01. The first tester run therefore sized
about 10× too large (0.97 lots instead of ~0.10). `Risk.mqh` now derives
value-per-point from the contract size when the profit currency equals the
account currency, and falls back to the tick value otherwise. Sizing is
validated by the report volumes (roughly 0.03–1.00 lots depending on stop
distance) and by `RiskMoneyFor`.

The same pass also:

- caps a valid order to the remaining `max_total_lots` instead of rejecting it;
- blocks strategy structure exits on the entry bar;
- uses the same contract-size-aware value-per-point for the spread-cost
  estimate.

## Reproduce

1. Copy `mql5/Include/TradingAgents/*.mqh` and
   `mql5/Experts/TradingAgents/TradingAgentsEA.mq5` into the MT5 data folder
   and compile with MetaEditor (`0 errors, 0 warnings`).
2. Use the tester inputs in `mql5/Profiles/Tester/TradingAgentsEA.set`
   (not committed to this folder because the data folder is outside the repo).
3. Run `terminal64.exe /config:<ini>` with the dates/model above.
4. Read `%APPDATA%\MetaQuotes\Terminal\Common\Files\TradingAgents\`.

## Release checks (2026-11-28/30, updated 2026-12-04)

- `python -m pytest`: **330 passed** on 2026-12-04 (322 before the eight tick-spread audit tests).
- Coverage: **64% total**; risk/execution modules 67–94%, funnel service 93%.
  `runner.py` is 21% and `main.py` 37% after new guard/startup tests.
- `npm run test:run` (web/): **30 passed**; `npm run build`: **pass**.
- `python main.py check`: exit 0 on the demo account; XAUUSD, EURUSD, GBPUSD
  and USDJPY valid. On 2026-11-30 XAUUSD was 15 pts and the other three were
  3/4/5 pts.
- `python main.py run --dry-run --once`: one real cycle, 16 funnel rows, no
  orders. XAUUSD was quarantined (`spread 262pts > 80pts`), EURUSD had no
  consensus, and GBPUSD/USDJPY stopped at `execution/skip: dry run`.
- `python main.py run --dry-run --once` with the M15 EA attached (2026-11-29):
  exit 0; XAUUSD quarantined, EURUSD no consensus, GBPUSD/USDJPY produced
  dry-run plans; no orders. On the closed market `python main.py check` exited
  1 only because XAUUSD was quarantined; the other three symbols were valid.
- `scripts\ea_live_smoke.py --timeout 120` (2026-11-30, open market): exit 0;
  `ACK1 dry_run`, `ACK2 duplicate` 10025, bridge restart/reconnect, and
  `mismatches: []`. `check` exited 0; the `--once` dry-run was flat on all four
  symbols and sent no orders.
- `scripts\install_ea.ps1 -Compile`: **0 errors, 0 warnings** after the
  UTC-offset fix, the two-way reconciliation fix, the closed-ticket comma fix and
  the short-send hardening (2026-12-04). The bridge binds and stops cleanly with
  `ea-server --seconds 10`.
- PAPER EA handshake: `XAUUSD`, `PERIOD_M15`, `mode=PAPER`, `dry_run=true`,
  `utc_offset_seconds=7200`; reconciliation returned zero mismatches and zero
  unknown keys. The duplicate H1 EA was removed from the saved profile, leaving
  only the M15 instance.
- Normal-launch persistence (2026-12-01): `chart82.chr` in the `Default` profile
  plus `order.wnd` loads the M15 PAPER EA without `/config`; the `<expert>` block
  survives clean shutdowns. Warmup waits for `TERMINAL_CONNECTED`, then reports
  `utc_offset=7200`; three normal launches logged `TA init ... token=ok` and the
  expected `5272` with the bridge down. Compile: 0 errors, 0 warnings.
- UTC session-clock fix (2026-12-03): `market/clock.py` detects/persists the
  server offset and broker zone; `MT5Client` returns UTC bars/quotes; the EA
  subtracts the offset in features, `CurrentSession()`/`CurrentDayId()` and
  `TradeManager::SessionForTime()`. Research caches were migrated once with
  DST-aware conversion. The live 14:00 UTC bar now logs `overlap` instead of
  `newyork`; compile 0/0; 322 Python tests green. The study was rerun without
  `--apply` and still returned **NO CHANGE**; `config.json` is untouched.
- Demo open-position drill and two-way reconciliation (2026-12-03): one 0.01-lot
  XAUUSD BUY (ticket 59652569715, SL 3760.13/TP 3773.13) opened on demo account
  5057915388. Reconcile 1 and post-bridge-restart reconcile 2 both contained the
  ticket with `mismatches: []`; the EA close returned retcode 10009; the final
  reconcile was flat with zero mismatches and 0 positions/0 orders. A phantom
  Python ticket was detected as `missing_at_broker`. The EA's one-sided
  `SendReconcile` was fixed, compiled 0/0, and reloaded by a graceful terminal
  restart; a raw harness then confirmed the EA's own `{}`→`[]`, phantom→
  `missing_at_broker`, and explicit-flat→`[]`, and the PAPER smoke passed again.
- Second demo drill, terminal restart with an open position (2026-12-04): one
  0.01-lot XAUUSD BUY (ticket 59672931006, SL 3720.17/TP 3733.17) opened on demo
  account 5057915388. The bridge and MT5 were stopped with the position open;
  after restarting MT5, the reattached PAPER EA reported `missing_in_python` for
  the ticket with SL/TP intact. The bridge reconnected, reconciled cleanly, and
  the EA close returned retcode 10009; final reconcile was flat at 100,139.60
  with 0 positions/0 orders and zero rejected frames. The drill found and fixed
  a post-close `BuildSnapshot()` comma bug (`"positions":[,{...}]`), hardened
  `TASocket::SendLine()` against short sends, and recompiled 0/0; smoke and raw
  checks re-passed.
- `python scripts/audit_secrets.py`: **0 credential hits**, 0 sensitive tracked
  files across the full history.
- Rollback drills cover config backup restore and guardian SQLite restore
  (`tests/test_rollback.py`, runbook in `../ROLLBACK.md`), plus a 2026-12-03
  demo drill that stopped/restarted the Python bridge mid-trade and a 2026-12-04
  drill that stopped MT5 itself with the position open, verified the EA
  reattached with SL/TP and reported `missing_in_python`, and flattened through
  the EA.

## Broker parameter audit (2026-12-15)

[`broker-execution-audit-2026-12-15.md`](broker-execution-audit-2026-12-15.md)
is a read-only check of the demo broker's execution parameters against the EA
and Python assumptions. The new `scripts/broker_execution_audit.py` reports all
four symbols in full trading mode, stops/freeze at 0, 0.01 volume steps, current
spreads inside the configured gates and FOK/IOC filling. XAUUSD now reports a
tick value of 1.0, matching the 100 oz contract, so the historical 0.1 quirk is
gone on build 6410. No order is placed by the audit, so fill quality, slippage
and commission remain unaudited.

## Gates still open

- Walk-forward, out-of-sample and holdout validation: **completed and FAILED**
  on 2026-11-12 (see above). The study was rerun after the 2026-12-03 UTC
  session-clock fix and still returned **NO CHANGE**; no engine may be promoted
  on this evidence. The first true forward test (bars after the frozen caches,
  2026-10-26 → 2026-12-09) also failed: 2,010 trades, −381.9R, PF 0.61; see the
  forward-test section above.
- Monte Carlo / parameter-stability checks: **completed in the same run**;
  median bootstrap negative and 1/10 variants positive.
- Real tick data with variable spread and realistic commission: **completed for
  the Python holdout on 2026-12-04**. `scripts/tick_spread_audit.py` replayed
  the 1,918-bar holdout with 10,091,114 XAUUSD ticks (100% coverage) at the
  study's $7/lot commission, 2-point slippage and 20-point floor. Recorded bar
  spread understated the tick median by about 27 points (10 vs 37), and every
  tick scenario was more negative: tick median −$14,185.46 (PF 0.82), p90
  −$18,092.81 (PF 0.78), p99 −$27,227.64 (PF 0.67), max −$39,557.38 (PF 0.55)
  versus the recorded-spread baseline −$8,151.12 (PF 0.89). The primary-symbol
  gate fails more strongly, so the verdict remains **NO CHANGE**.
  Remaining limit: the EA Strategy Tester reports still use OHLC/M1-derived
  ticks and zero commission, and train/validation months predate the broker's
  August 2026 tick retention, so only the holdout has real ticks.
- Python↔EA demo verification: **passed on 2026-11-11** — `hello`, PAPER
  `dry_run` ack, EA-side duplicate rejection, bridge restart/reconnect and
  zero-mismatch reconciliation. Evidence:
  [`phase3_ea_live_smoke_2026-11-11.md`](phase3_ea_live_smoke_2026-11-11.md).
  The handshake was re-verified on 2026-11-28/29; the WebRequest whitelist now
  persists across restarts. The open-market PAPER lifecycle passed on
  2026-11-30 (`ACK1 dry_run`, `ACK2 duplicate` 10025, bridge
  restart/reconnect, zero mismatches). The 2026-12-03 demo drill opened and
  reconciled a real position, restarted the Python bridge mid-trade, and
  flattened through the EA. The 2026-12-04 drill restarted MT5 itself with the
  position open and verified live `missing_in_python` with SL/TP intact, then
  reconciled and closed through the EA. Both live mismatch directions and both
  restart paths are now exercised; see
  [`upgrade-performance-reliability.md`](upgrade-performance-reliability.md).
- Broker fill-quality audit: **not performed.** The parameter audit above
  passed, but no supervised demo-order run has measured slippage, rejection
  rate, fill quality or commission. The 2026-12-03/04 drills tested
  reconciliation and restarts, not execution cost.
- Only after those pass should any engine be considered for live execution.
