# Trading engine architecture research - primary-source review (2026-12-24)

**Status: research and engineering guidance only. No strategy was promoted,
no holdout was opened, no live permission was changed, no frozen path was
edited and no `trial1` data was read.** The evidence verdict remains **NO
VALIDATED POSITIVE EDGE**: 0 passed official trials, 5 failed after costs and
1 sealed pending (`trial1`, locked until 2027-01-27 23:59:00 UTC). Live stays
disabled, funded size stays `0.00` and `config.json` is unchanged.

## 1. Question and constraint

The request was to research the wider internet and "make the best engine for
trading". In this repository, while `trial1` is sealed, "best" cannot mean
changing the frozen strategy/agent/execution code or enabling a funded
account. The honest interpretation is:

1. find out what production trading engines and primary validation research
   actually do;
2. separate verified source statements from inaccessible or unverified claims;
3. ship the strongest **non-frozen, fail-closed** improvement that reduces the
   chance of a false promotion; and
4. leave a concrete post-freeze remediation list instead of pretending an
   architecture migration creates an edge.

The companion validation review is
[`engine-validation-research-2026-12-24.md`](engine-validation-research-2026-12-24.md);
the shipped fail-closed gate is documented in
[`validation-gate-2026-12-24.md`](validation-gate-2026-12-24.md).

## 2. Method and source access

- Primary sources were fetched directly with HTTP document retrieval. The web
  search endpoint was unavailable (`HTTP 402`), so discovery was manual and
  limited to official documentation sites and author-hosted papers.
- The five Bailey/Lopez de Prado papers used for the statistical gate were
  downloaded as author PDFs and their text extracted with temporary `pypdf`
  7.4.2. Nothing from those PDFs or any third-party project was copied into
  runtime code, and `pypdf` is not a repository dependency.
- SSRN, AMS and NBER direct PDF endpoints were blocked (`403` or unsupported
  content); NBER landing pages and author-hosted PDFs were used instead.
- Some AQR URLs previously cited in older notes had moved or returned `404`
  and are **not** used here.
- No broker connection, MT5 call, order placement, trial-registry read or
  `trial1` data access occurred during this review.

| Source | What was verified | Access |
|---|---|---|
| [NautilusTrader - Architecture](https://nautilustrader.io/docs/latest/concepts/architecture/) | Shared kernel for backtest/sandbox/live, event-driven core, risk engine before venue, crash-only recovery | Fetched full page |
| [NautilusTrader - Execution](https://nautilustrader.io/docs/latest/concepts/execution/) | Order flow, RiskEngine/ExecutionEngine boundaries, unknown live outcomes, duplicate fills, reconciliation | Fetched full page |
| [NautilusTrader - Event Sourcing](https://nautilustrader.io/docs/latest/concepts/event_sourcing/) | Durable ordered log, sequence replay, manifests, verification limits | Fetched full page |
| [QuantConnect LEAN - Timeslices](https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/time-modeling/timeslices) | Event/time frontier, present-and-past data only, look-ahead prevention | Fetched full page |
| [QuantConnect LEAN - Reality Modeling](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/key-concepts) | Separate fill, slippage, fee, margin, settlement and brokerage models; defaults assume liquid assets | Fetched full page |
| [Freqtrade - Lookahead analysis](https://www.freqtrade.io/en/stable/lookahead-analysis/) | Backtests preload the full dataframe and compute indicators at once; chained backtests to detect lookahead | Fetched page |
| [Freqtrade - Recursive analysis](https://www.freqtrade.io/en/stable/recursive-analysis/) | Recursive indicators can differ between limited live history and full-history backtests | Fetched page |
| [MQL5 - Trade server return codes](https://www.mql5.com/en/docs/constants/errorswarnings/enum_trade_return_codes) | Retcode meanings including requote, timeout, invalid stops, frozen and connection errors | Fetched full page |
| [scikit-learn - TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) | Expanding chronological train/test splits with a gap parameter | Fetched full page |
| [scikit-learn - Common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html) | Data leakage, test data never used for model choices, reproducibility | Fetched full page |

## 3. Verified architecture findings

### 3.1 One event pipeline and one risk path

NautilusTrader's architecture page states that its `NautilusKernel` is shared
by the backtest, sandbox and live environment contexts: cache, portfolio,
engines, trader, clock and message bus are common, and adapters connect through
explicit client/backing-store interfaces. It also states that the core consumes
and dispatches messages on a single thread, with network adapters and
persistence on separate threads, and that live inputs and latency can cause
behavioral differences from backtests.

Its execution page places the `RiskEngine` on the submit/modify path before the
`ExecutionEngine` and venue client, and describes command outcomes as
separating definitive local failures, definitive venue results and **unknown
live outcomes** that remain in flight for updates or reconciliation. It
documents overfill handling, duplicate-fill detection and fill corrections
rather than assuming every fill report is unique and final.

LEAN's timeslices documentation describes an event-based streaming engine that
delivers data at a time frontier and states that the algorithm can only access
data from before that frontier, specifically to avoid look-ahead bias.

**Engineering consequence:** a future engine should not have one risk path for
backtests and a different, weaker path for live execution. The same bar-close
event stream, pre-trade checks, cost model and order-state machine should drive
paper, demo and live modes. The current frozen execution findings F1 (quote
movement before send can exceed the risk budget) and F2 (broker freeze distance
can exceed the sizing assumption) are exactly boundary defects that a
shared-risk-path design would catch at execution time; they must not be edited
while `trial1` is pending.

### 3.2 Unknown outcomes are not flat

NautilusTrader's event-sourcing page states that the event store is the durable
authority for state-affecting history, that entries replay in `seq` order, and
that run manifests record build/config identity and lifecycle state
(`Running`, `Ended`, `CrashedRecovered`, `Quarantined`). It also lists explicit
verification limits: capture is not a gate on live dispatch, a fail-stopped
writer can leave a session under-captured, and a clean structural verification
does not prove restorability or capture completeness.

The MQL5 return-code table makes the same point at the broker boundary:
`10004` requote, `10012` timeout, `10016` invalid stops, `10020` price changed,
`10021` price off, `10024` too many requests, `10027` autotrading disabled by
client, `10029` frozen and `10031` no connection are distinct outcomes. Only
`10008` placed, `10009` done and `10010` done-partial describe progress; the
others must not be treated as a confirmed flat position.

**Engineering consequence:** every order attempt needs a client order id,
journaled request/retcode/deal/order identifiers and an explicit state machine
(`intent -> submitted -> acknowledged/unknown -> filled/rejected/closed`).
Unknown or partial outcomes require position/order reconciliation, not a blind
retry. While `trial1` is pending, the existing behavior where
`Executor.close_position` lets `MT5Error` escape (frozen defect F3) is
documented for post-freeze remediation only.

### 3.3 Reality modeling and cost fidelity

LEAN's reality-modeling page lists fill, slippage, fee, brokerage, buying
power, settlement, short availability, margin interest and dividend models as
separate per-security models, and warns that default models assume highly
liquid assets. Its timeslices page requires consuming data in arrival order
rather than precomputing future-dependent state.

Freqtrade's lookahead analysis warns that backtesting loads the whole dataframe
and computes all indicators at once, and describes chained backtests designed
to expose lookahead bias. Its recursive analysis warns that recursive
indicators can differ when live/dry runs have shorter exchange history than a
backtest, so an indicator's live value may diverge from its backtest value.
The documentation also lists caveats; lookahead analysis is a targeted check,
not a proof that every form of leakage is absent.

**Engineering consequence:** cost modeling cannot be a single "spread bps"
parameter applied after the fact. A candidate needs spread, commission, swap or
financing, slippage/impact, partial-fill and gap assumptions, plus a stress
case at least 2x baseline costs. Indicators must be evaluated only from closed
bars available at that moment, and live warm-up history must be tested against
the backtest warm-up length. Frozen defect F4 (RSI on a pure-gain series maps
to 50 instead of 100) is a concrete indicator-consistency defect to fix only
after the sealed trial is evaluated.

### 3.4 What the sources do **not** show

- None of these engine documents proves that the five-voice consensus, or any
  strategy in this repository, has a positive net edge.
- An event-driven engine, reconciliation or event sourcing improves
  **correctness and auditability**, not expected return. A clean, well-journaled
  losing strategy is still a losing strategy.
- NautilusTrader and LEAN are architecture references. Migrating to either
  would touch frozen paths, add large operational surface and still require a
  fresh pre-registered evaluation. That is not justified while `trial1` is
  pending and no edge has been demonstrated.

## 4. Numbered engineering rules for this repository

These are ordered for post-freeze work. Items marked **frozen** cannot be
edited while `trial1` is pending.

1. **Keep `trial1` sealed and immutable.** Never inspect its bars/PnL before
   `2027-01-27 23:59:00` UTC, never edit the registry or the frozen source
   directories. The official verdict stays 0 passed / 5 failed / 1 sealed.
2. **Keep live disabled and paper-only by default.** Funded size stays `0.00`;
   no automatic promotion, no "connect a funded account" shortcut and no
   `config.json` change from research tooling.
3. **Revalidate risk at execution time** *(frozen F1/F2)*: after reading the
   actual execution quote and broker stop/freeze constraints, recalculate the
   worst-case stop loss against the approved risk budget and resize or reject
   before sending. Never size from a stale quote.
4. **Model unknown execution state explicitly** *(frozen F3)*: catch and
   journal broker exceptions, classify retcodes (requote/timeout/frozen/
   connection/price off), reconcile open orders and positions, and retry only
   after state is known. Do not let a close exception skip later symbols.
5. **Use one deterministic bar-close event path** for backtest, paper and live:
   no future bars, no full-history indicator state in live, explicit warm-up
   length and a check that recursive indicators converge before trading.
6. **Make costs first-class and stressed**: baseline costs plus a 2x stress
   scenario with positive stressed mean, positive cost drag, gross > net and a
   reported break-even cost multiplier. Reject any candidate that needs
   optimistic fills or zero-cost assumptions.
7. **Use a fresh pre-registered holdout for every new hypothesis** and do not
   re-tune on spent windows. The four rejected non-frozen labs are spent and
   must not be recycled.
8. **Run every future candidate through the fail-closed validation gate**
   documented in [`validation-gate-2026-12-24.md`](validation-gate-2026-12-24.md).
   A `PASS` is only eligibility for manual paper/forward review, never live
   approval.
9. **Record build/config/run identity and an ordered audit log.** Reconcile
   broker state at startup and after any crash/restart; never trust a local
   cache as the sole source of truth for venue state.
10. **Do not import third-party engine code without license, security and
    deterministic-behavior review.** The architecture reports above are
    references, not code to copy.

## 5. Post-freeze remediation roadmap (not authorized now)

Only after the registered evaluator has produced the official `trial1` result
and the freeze is lifted:

1. Fix frozen execution defects F1-F4 with regression tests using fake brokers
   first ([`execution-risk-audit-2026-12-24.md`](execution-risk-audit-2026-12-24.md)).
2. Add execution-time risk revalidation and an explicit order state machine
   with reconciliation and retcode classification.
3. Add a deterministic event journal with replay verification for paper/demo
   runs; keep live disabled until a separate safety review.
4. Re-run any surviving hypothesis only on a fresh, pre-registered sample with
   the validation gate and cost stress.
5. If and only if a candidate passes every gate, conduct a separately
   pre-registered paper/demo forward trial before any funded-account request.

No step in this roadmap promises profitability, and none is enacted while
`trial1` remains sealed.

## 6. Constraints confirmed

- Frozen paths (`agents/`, `core/`, `execution/`, `market/`, `research/`,
  `strategies/`, `main.py`, `runner.py`): unchanged.
- `config.json`, funded size and live permissions: unchanged.
- `trial1` bars/PnL and `research/trials/trials.jsonl`: not read or modified
  by the new tooling.
- Lean Ledger remains read-only/paper-only with no order entry, runner controls
  or live switch.
- Evidence state: **NO VALIDATED POSITIVE EDGE**; official trials **0 passed /
  5 failed / 1 sealed**; non-frozen labs **0 passed / 4 rejected**.

Paper only. No validated edge. No live switch.
