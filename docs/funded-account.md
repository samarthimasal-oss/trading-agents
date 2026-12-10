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
journal.

## The live gate

`TradingAgentRunner.start()` calls `core.funded_preflight.py` **before any
order path**. A funded live start is refused unless:

1. the account login matches the optional pin;
2. the terminal is not a demo account (`trade_mode != 0`);
3. `funded_starting_balance` is set;
4. `funded_validation_trial_id` names a record in
   `research/trials/trials.jsonl` whose `decision` is `pass`.

A refusal raises `FundedGateError` and aborts startup. Dry runs skip the gate
so a candidate can still be rehearsed. The current registry has two trials,
both `fail`, so funded live size is **0.00** by construction.

## Guardian differences

| Behaviour | Standard | Funded |
|---|---|---|
| Daily loss measured on | bot magic only | whole account (realized + floating) |
| Day anchor | equity at rollover | `max(equity, balance)` at rollover |
| Peak drawdown | journal peak | `max(journal peak, funded_starting_balance)` |
| Account switch | journal state reused | day budget and lockout reset for the new login |

The guardian binds itself to one broker login and stores that login with the
guardian row. Equity peaks are queried per login, so a demo journal reused for
a funded login cannot inflate or hide the funded drawdown.

A lockout flattens positions and persists until the next UTC day. Restarting
the process or pressing Stop/Start does not clear it; only the explicit
guardian reset does.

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

- The day boundary is **UTC**, not the broker server's midnight. If the firm
  uses server time, the daily budget resets at a slightly different moment.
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
trial, demo account, login pin, dry-run), funded daily loss, the starting
balance anchor and per-login peak scoping.
