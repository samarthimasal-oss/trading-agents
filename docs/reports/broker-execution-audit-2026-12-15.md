# Broker execution audit — 2026-12-15

Read-only audit of the demo broker's contract and execution parameters against
the native EA and Python runner assumptions. **No order was placed, modified or
closed.** The script only reads account, terminal, symbol and tick data.

## Environment

| Item | Value |
|---|---|
| Terminal | MetaTrader 5 build 6410 |
| Account | `5057915388` (MetaQuotes-Demo, hedge) |
| Currency / leverage | USD / 1:100 |
| Balance / equity at audit | 101,583.43 / 101,583.43 |
| Terminal trading | connected, allowed, trade API enabled |
| Account trading | allowed, expert trading allowed |
| Audit time | 2026-12-15 07:52 UTC |

## Symbol parameters

| Symbol | Mode | Spread | Stops / freeze | Volume min / step / max | Contract | Tick value | Value per point | Swap long / short | Filling |
|---|---|---:|---:|---|---:|---:|---:|---:|---|
| XAUUSD | full | 15 pts | 0 / 0 | 0.01 / 0.01 / 100 | 100 | 1.0000 | $1.0000 | -12.6 / -4.6 | FOK + IOC (3) |
| EURUSD | full | 3 pts | 0 / 0 | 0.01 / 0.01 / 500 | 100,000 | 1.0000 | $1.0000 | -0.7 / -1.0 | FOK (1) |
| GBPUSD | full | 4 pts | 0 / 0 | 0.01 / 0.01 / 500 | 100,000 | 1.0000 | $1.0000 | -0.2 / -2.2 | FOK (1) |
| USDJPY | full | 5 pts | 0 / 0 | 0.01 / 0.01 / 500 | 100,000 | 0.6181 | $0.6181 | -0.1 / -0.6 | FOK (1) |

Spreads are a snapshot and vary. All four are inside the configured gates
(XAUUSD 80 points, FX 20 points). All symbols report floating spread.

## Checks

| Check | Result |
|---|---|
| Account trading / expert trading | Pass |
| Terminal connected / trade API enabled | Pass |
| Full trade mode on all four symbols | Pass |
| EA cap 1.00 lot within volume limits | Pass (max 100 / 500) |
| EA stop buffer 5 points above stops level | Pass (stops/freeze are 0) |
| Symbol spread inside configured gate | Pass at audit time |
| Filling mode supported by `SetTypeFillingBySymbol` | Pass (FOK or FOK+IOC) |
| Value-per-point consistent with contract | Pass (see below) |
| Hard failures / warnings | 0 / 0 |

### Value-per-point finding

For XAUUSD the broker now reports `trade_tick_value = 1.0` with a 0.01 point
and a 100 oz contract. The contract-derived value is also `100 × 0.01 = 1.0`,
so the historical 10× mismatch (0.1 reported versus 1.0 derived) is **not
present on build 6410**. The EA's `max(tick-derived, contract-derived)` rule
remains a correct fallback if a server reports the old value.

EURUSD and GBPUSD agree at $1.00 per point. USDJPY has a JPY profit currency,
so the contract-derived 100 JPY per point is not directly comparable; the EA
correctly uses the broker's USD tick value (0.6181) in that case.

## Limits

- This audits **parameters and current quotes**, not fills. There is no
  slippage, requote, partial-fill, rejection or commission data because this
  audit places no order; the 2026-12-03/04 demo bridge drills placed orders for
  reconciliation and restart testing, not execution-cost measurement.
- MT5's Python API does not expose the commission schedule;
  `commission_blocked` is zero and the demo tester reports used zero commission.
- Broker parameters can change. Re-run the audit after any server or account
  change.
- The account is demo. Funded/live remains disabled by policy and by the
  failing forward gates.

## Reproduce

```powershell
python scripts\broker_execution_audit.py
```

The JSON report is written to `state\broker_execution_audit.json` and archived
here as [`broker_execution_audit_2026-12-15.json`](broker_execution_audit_2026-12-15.json).

**Verdict:** broker parameter audit passes. A fill-level execution audit still
requires a supervised demo order decision and has not been performed.
