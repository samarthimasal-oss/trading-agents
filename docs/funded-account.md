# Funded-account profile

The funded profile is a **capital-protection layer** for prop-firm accounts.
It does not claim an edge and it cannot create one. It exists so that when a
validated strategy is finally promoted, the account cannot be lost to a
single optimistic config, a stale limit, or a demo journal leaking into live
risk maths.

The demo keeps `risk.profile = "standard"` and its current limits
(0.5% per trade, 2.5x notional). Funded work is isolated behind the profile.

## Hard caps

| Limit | Funded value | Config key |
|---|---|---|
| Risk per trade | **0.25%** of equity | `risk.risk_percent_per_trade` |
| Notional per position | **1.0x** equity | `risk.max_notional_leverage_per_position` |
| Open positions | **2** | `risk.max_positions` |
| Same-symbol positions | **1** | `risk.max_open_same_symbol` |
| Daily loss | **2.0%** of day-start equity | `risk.max_daily_loss_percent` |
| Max equity drawdown | **5.0%** from peak | `risk.max_equity_drawdown_percent` |

These are deliberately below common challenge rules (often 4-5% daily and
6-10% max). The profile only ever **tightens** a config: an existing stricter
value is preserved, and a disabled guard (`0`) is switched back on.

## Enable it

Edit `config.json` (never commit it):

```json
"risk": {
  "profile": "funded",
  "funded_account_login": 12345678,
  "funded_starting_balance": 100000,
  "funded_validation_trial_id": "2026-...-forward-...",
  "funded_day_boundary": "server",
  ...
}
```

or override for one process:

```powershell
python main.py run --profile funded
python main.py check  --profile funded
python main.py run --dry-run --profile funded   # rehearsal, gate skipped
```

`funded_account_login` pins the profile to one broker login.
`funded_starting_balance` anchors the 5% peak-drawdown rule even on a fresh
journal. `funded_day_boundary` is `server` (the default for funded accounts)
or `utc`; `server` uses the persisted broker offset, and falls back to UTC
when the offset has not been observed yet.

## The live gate

`TradingAgentRunner.start()` calls `core.funded_preflight.py` **before any
order path**. A funded live start is refused unless:

1. `risk.funded_account_login` is set and matches the MT5 login;
2. the terminal is not a demo account (`trade_mode != 0`);
3. `funded_starting_balance` is set;
4. current equity is not already below
   `funded_starting_balance × (1 − max_equity_drawdown_percent)` — a breach
   already happened, so there is nothing safe to trade;
5. `funded_validation_trial_id` names a record in
   `research/trials/trials.jsonl` whose `decision` is `pass`;
6. that record's `code_digest` matches the source tree that is running, so a
   pass cannot be reused after the strategy code changes.

A refusal raises `FundedGateError` and aborts startup. Dry runs skip the gate
so a candidate can still be rehearsed. The current registry has four trials,
all `fail`, so funded live size is **0.00** by construction.

## Guardian differences

| Behaviour | Standard | Funded |
|---|---|---|
| Daily loss measured on | bot magic only | whole account (realized + floating) |
| Day boundary | UTC | broker server day (`funded_day_boundary`, UTC fallback) |
| Day anchor | equity at rollover | `max(equity, balance)` at rollover |
| Peak drawdown | journal peak | `max(journal peak, funded_starting_balance)` |
| Account switch | journal state reused | day budget and lockout reset for the new login |

The guardian binds itself to one broker login and stores that login with the
guardian row. Equity peaks are queried per login, so a demo journal reused for
a funded login cannot inflate or hide the funded drawdown.

A lockout flattens positions and persists until the next guardian day (the
broker server day for funded accounts, UTC otherwise). Restarting the process
or pressing Stop/Start does not clear it; only the explicit guardian reset
does.

## Status command

`python main.py funded-status --profile funded` is a read-only pre-flight. It
connects to MT5, reads the persisted day-start and peak, and prints the two
hard buffers plus the live-gate verdict. It never sends an order and never
resets guardian state.

```text
Funded status :: login 12345678 (trade_mode 2)
profile        FUNDED (0.25%/trade, 1.0x notional, max 2 pos, 2.0% daily, 5.0% max DD)
equity         100,000.00   balance 100,000.00
daily loss     0.00 / 2,000.00 (2%)   remaining 2,000.00
drawdown       0.00% / 5%   from peak 100,000.00   remaining 5,000.00
live gate      REFUSED
  - risk.funded_validation_trial_id is empty: ...
verdict        BLOCKED
```

The dashboard shows the same numbers in the header pill (`FUNDED BLOCKED · day
$… · DD $…`); hover it for the blocker list. Both views use the same
`core/funded_status.py` calculation.

## Sizing example

The demo's open positions at the time of writing:

| Position | Lots | Notional | Leverage |
|---|---:|---:|---:|
| EURUSD sell | 2.31 | $250,975 | 2.49x |
| XAUUSD sell | 0.33 | $124,820 | 1.24x |
| **Total** | | **$375,795** | **3.73x** |

At 0.25% risk the same ATR stops produce roughly one tenth of that volume,
and the 1.0x notional cap binds first on tight stops. That is the intended
behaviour: the cap, not the risk budget, is the last line of defence.

No lot size makes a negative-expectancy signal funded-safe. The forward test
on the unchanged live config returned **-0.19R per trade** over 2,010 trades
(`-381.9R`, PF 0.61). At 0.25% that is about **-2.2% per day**, which breaches
the 2% daily limit and would fail a 5% account in roughly two weeks. Funded
trading therefore stays at **0.00 lots** until a candidate passes the gate.

## Runbook

1. Register the candidate and its window **before** looking at the data.
2. Run the forward test with commission, slippage and spread.
3. Confirm the trial decision is `pass` in `research/trials/trials.jsonl`.
4. Set `risk.profile = "funded"` and the three funded keys in `config.json`.
5. `python main.py check --profile funded` — verify login, profile and caps.
6. `python main.py run --dry-run --profile funded` — one or more full cycles.
7. `python main.py run --profile funded` — live, gated.

If the gate refuses, do not edit the registry record to force a pass. Register
a new trial on a clean commit instead.

## Limits of this layer

- The day boundary defaults to the **broker server day** for funded accounts,
  using the last observed server UTC offset. If the offset is unknown the
  guardian falls back to UTC; set `funded_day_boundary` to `utc` to force it.
  A firm that resets on a different clock than the trading server still needs a
  matching offset/timezone.
- The 2% / 5% values assume common prop rules. They are conservative, not a
  substitute for the signed terms of a specific firm.
- Maximum drawdown is treated as static from the peak. Firms that use
  trailing or balance-based drawdown should tighten `funded_starting_balance`
  or the percentage.
- Swap, commissions and currency conversion are not modelled by the guardian;
  it reads the broker's equity, which already includes them.
- A mid-day restart after a gap can only anchor the day from the first
  observed equity/balance. The `max(equity, balance)` rule keeps that
  conservative, but it cannot reconstruct an unobserved morning high.

## Tests

`tests/test_risk_profile.py` covers the caps, the gate (missing/failed/passed
trial, demo account, login pin, drawdown floor, missing/mismatched
`code_digest`, dry-run), funded daily loss, the starting balance anchor and
per-login peak scoping. `tests/test_funded_status.py`
covers the buffer maths, the starting-balance anchor, failed/passed trials and
the CLI formatting. `tests/test_runner_startup.py` proves a funded live start
is refused before symbol setup while a funded dry run can rehearse.
