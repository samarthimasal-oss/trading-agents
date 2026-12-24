"""Post-freeze execution and indicator edge-case audit.

This is a read-only reproducer.  It imports the frozen risk/execution/indicator
code but uses fake broker objects only: no MT5 connection, no real account, no
order placed, modified or closed, and no file under a frozen path is edited.

The audit records concrete invariants that currently fail in the frozen path.
It is intentionally separate from the Lean Ledger and the research lab so the
pending ``trial1`` source digest and trial registry stay untouched.

Exit codes: 0 = all audited invariants pass, 1 = one or more known defects
are reproduced.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents import quant  # noqa: E402
from agents.risk_agent import RiskAgent  # noqa: E402
from core.models import (  # noqa: E402
    AccountSnapshot,
    Consensus,
    MarketContext,
)
from core.mt5_client import MT5Error, mt5  # noqa: E402
from execution.executor import Executor  # noqa: E402
import execution.executor as executor_module  # noqa: E402


def _info(**overrides: Any) -> SimpleNamespace:
    base = dict(
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        trade_contract_size=100.0,
        trade_tick_value=1.0,
        trade_tick_size=0.01,
        point=0.01,
        digits=2,
        trade_stops_level=0,
        trade_freeze_level=0,
        trade_mode=4,
        filling_mode=1,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _cfg(risk: dict[str, Any] | None = None,
         agents: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "trading": {},
        "agents": {"atr_sl_mult": 1.5, "atr_tp_mult": 3.0},
        "risk": {
            "fixed_lot": 0.0,
            "risk_percent_per_trade": 0.5,
            "max_notional_leverage_per_position": 0.0,
        },
    }
    cfg["risk"].update(risk or {})
    cfg["agents"].update(agents or {})
    return cfg


class _RiskFakeClient:
    """Linear XAUUSD-like fake used only to build a TradePlan."""

    def __init__(self, info: SimpleNamespace, bid: float, ask: float):
        self.info = info
        self.bid = bid
        self.ask = ask

    def prepare(self, symbol: str):
        return self.info

    def tick(self, symbol: str):
        return SimpleNamespace(bid=self.bid, ask=self.ask, time=0)

    def profit_if_closed(self, symbol: str, side: str, volume: float,
                         price_open: float, price_close: float) -> float:
        sign = 1 if side == "buy" else -1
        return sign * (price_close - price_open) * self.info.trade_contract_size * volume

    def margin_required(self, symbol: str, side: str, volume: float,
                        price: float) -> float:
        return volume * price * self.info.trade_contract_size / 100.0


class _ExecFakeClient:
    """Fake executor client; records the request instead of sending it."""

    def __init__(self, info: SimpleNamespace, bid: float, ask: float,
                 *, send_error: Exception | None = None):
        self.cfg = {"mt5": {"deviation_points": 30}}
        self.info = info
        self.bid = bid
        self.ask = ask
        self.send_error = send_error
        self.sent: list[dict[str, Any]] = []
        self.account_snapshot = AccountSnapshot(
            equity=10_000.0, balance=10_000.0, free_margin=10_000.0,
            trade_allowed=True,
        )

    def prepare(self, symbol: str):
        return self.info

    def tick(self, symbol: str):
        return SimpleNamespace(bid=self.bid, ask=self.ask, time=0)

    def positions(self, symbol: str | None = None, magic: int | None = None):
        return []

    def account(self):
        return self.account_snapshot

    def margin_required(self, symbol: str, side: str, volume: float,
                        price: float) -> float:
        return volume * price * self.info.trade_contract_size / 100.0

    def send_order(self, request: dict[str, Any]):
        self.sent.append(dict(request))
        if self.send_error is not None:
            raise self.send_error
        return {
            "retcode": mt5.TRADE_RETCODE_DONE,
            "deal": 1,
            "volume": request["volume"],
            "price": request["price"],
        }


class _CloseErrorClient(_ExecFakeClient):
    def __init__(self, info: SimpleNamespace):
        super().__init__(info, 2000.0, 2000.2,
                         send_error=MT5Error("simulated disconnect"))


def _isolated_executor(client: Any) -> Executor:
    """Construct an Executor without reading or writing real state files."""
    old = executor_module._EXEC_STATE
    with tempfile.TemporaryDirectory() as tmp:
        executor_module._EXEC_STATE = str(Path(tmp) / "executor_state.json")
        try:
            executor = Executor(client, 260101, {"max_open_same_symbol": 1})
            executor._risk_state = {}
            return executor
        finally:
            executor_module._EXEC_STATE = old


def simulate_plan_to_order(*, quote1_ask: float = 2000.20,
                           quote2_ask: float = 2000.20,
                           spread: float = 0.20,
                           equity: float = 10_000.0,
                           risk_pct: float = 0.5,
                           atr: float = 2.0,
                           info: SimpleNamespace | None = None) -> dict[str, Any]:
    """Build a long plan at quote 1, then execute it at quote 2 with fakes."""
    info = info or _info()
    cfg = _cfg(risk={"risk_percent_per_trade": risk_pct})
    risk_client = _RiskFakeClient(info, quote1_ask - spread, quote1_ask)
    ctx = MarketContext(
        symbol="XAUUSD", timeframe="M15",
        bid=quote1_ask - spread, ask=quote1_ask,
        point=info.point, digits=info.digits, atr=atr,
        spread_points=spread / info.point,
    )
    account = AccountSnapshot(
        equity=equity, balance=equity, free_margin=equity,
        trade_allowed=True,
    )
    plan = RiskAgent(cfg, risk_client).build_plan(
        ctx, None, cfg["agents"],
        Consensus(direction=1, strength=0.6, confidence=0.7),
        account, atr=atr,
    )
    exec_client = _ExecFakeClient(info, quote2_ask - spread, quote2_ask)
    executor = _isolated_executor(exec_client)
    placed = bool(plan.action == "buy" and plan.volume > 0 and executor.place(plan))
    sent = exec_client.sent[0] if exec_client.sent else None
    budget = equity * risk_pct / 100.0
    plan_stop_distance = abs(plan.entry_hint - plan.sl)
    plan_risk = plan_stop_distance * info.trade_contract_size * plan.volume
    if sent is None:
        actual_stop_distance = None
        actual_risk = None
        risk_ratio = None
        breached = False
    else:
        actual_stop_distance = abs(quote2_ask - float(sent["sl"]))
        actual_risk = actual_stop_distance * info.trade_contract_size * float(sent["volume"])
        risk_ratio = actual_risk / budget if budget > 0 else None
        breached = bool(actual_risk > budget + 1e-6)
    return {
        "quote1_ask": quote1_ask,
        "quote2_ask": quote2_ask,
        "atr": atr,
        "equity": equity,
        "risk_pct": risk_pct,
        "risk_budget_usd": round(budget, 6),
        "plan_action": plan.action,
        "plan_volume": plan.volume,
        "plan_entry": plan.entry_hint,
        "plan_sl": plan.sl,
        "plan_tp": plan.tp,
        "plan_stop_distance": round(plan_stop_distance, 6),
        "plan_risk_usd": round(plan_risk, 6),
        "placed": placed,
        "sent_volume": None if sent is None else float(sent["volume"]),
        "sent_sl": None if sent is None else float(sent["sl"]),
        "sent_tp": None if sent is None else float(sent["tp"]),
        "sent_price": None if sent is None else float(sent["price"]),
        "actual_stop_distance": (
            None if actual_stop_distance is None else round(actual_stop_distance, 6)
        ),
        "actual_risk_usd": None if actual_risk is None else round(actual_risk, 6),
        "risk_ratio_to_budget": (
            None if risk_ratio is None else round(risk_ratio, 4)
        ),
        "risk_budget_breached": breached,
    }


def probe_favorable_price_move() -> dict[str, Any]:
    """A +0.10% move before execution leaves the old stop in place."""
    return simulate_plan_to_order(quote1_ask=2000.20, quote2_ask=2002.20)


def probe_freeze_level() -> dict[str, Any]:
    """Broker freeze distance above the risk agent's 2x stops assumption."""
    info = _info(trade_stops_level=10, trade_freeze_level=50)
    return simulate_plan_to_order(
        quote1_ask=2000.20, quote2_ask=2000.20, atr=0.05, info=info,
    )


def probe_close_send_error() -> dict[str, Any]:
    """close_position does not catch an MT5Error from send_order."""
    info = _info()
    client = _CloseErrorClient(info)
    executor = _isolated_executor(client)
    position = SimpleNamespace(
        ticket=7, symbol="XAUUSD", type=mt5.POSITION_TYPE_BUY,
        volume=0.10, price_open=2000.0, sl=1995.0, tp=2010.0,
        magic=260101, time=0,
    )
    raised = False
    exception_type = None
    message = None
    returned = None
    try:
        returned = executor.close_position(position)
    except Exception as exc:  # noqa: BLE001 - the audit records the failure
        raised = True
        exception_type = type(exc).__name__
        message = str(exc)
    return {
        "ticket": position.ticket,
        "close_returned": returned,
        "raised": raised,
        "exception_type": exception_type,
        "message": message,
        "orders_sent": len(client.sent),
    }


def probe_rsi_pure_gain() -> dict[str, Any]:
    """A strictly rising series should have RSI 100, not the 50 fill value."""
    closes = [100.0 + index for index in range(40)]
    values = quant.rsi(quant.pd.Series(closes, dtype=float), 14)
    last = float(values.iloc[-1])
    return {
        "bars": len(closes),
        "last_close": closes[-1],
        "rsi_last": round(last, 6),
        "expected_limit": 100.0,
        "matches_expected_limit": abs(last - 100.0) < 1e-6,
        "uses_flat_fill_value": abs(last - 50.0) < 1e-6,
    }


def build_report() -> dict[str, Any]:
    baseline = simulate_plan_to_order()
    favorable = probe_favorable_price_move()
    freeze = probe_freeze_level()
    close_error = probe_close_send_error()
    rsi_edge = probe_rsi_pure_gain()
    checks = [
        {
            "name": "baseline_risk_within_budget",
            "ok": not baseline["risk_budget_breached"] and baseline["placed"],
            "severity": "fail",
            "detail": (
                f"same-quote execution risk ${baseline['actual_risk_usd']} "
                f"vs budget ${baseline['risk_budget_usd']} "
                f"(ratio {baseline['risk_ratio_to_budget']})"
            ),
        },
        {
            "name": "price_move_risk_within_budget",
            "ok": not favorable["risk_budget_breached"],
            "severity": "fail",
            "detail": (
                f"+0.10% quote move: execution risk ${favorable['actual_risk_usd']} "
                f"vs budget ${favorable['risk_budget_usd']} "
                f"(ratio {favorable['risk_ratio_to_budget']}); the old stop was kept"
            ),
        },
        {
            "name": "freeze_level_risk_within_budget",
            "ok": not freeze["risk_budget_breached"],
            "severity": "fail",
            "detail": (
                f"freeze_level 50 > 2x stops_level 10: execution risk "
                f"${freeze['actual_risk_usd']} vs budget "
                f"${freeze['risk_budget_usd']} "
                f"(ratio {freeze['risk_ratio_to_budget']}); volume was not resized"
            ),
        },
        {
            "name": "close_position_handles_mt5_error",
            "ok": not close_error["raised"],
            "severity": "fail",
            "detail": (
                "close_position raised "
                f"{close_error['exception_type']}: {close_error['message']}"
                if close_error["raised"]
                else "close_position returned without raising"
            ),
        },
        {
            "name": "rsi_pure_gain_not_collapsed_to_50",
            "ok": rsi_edge["matches_expected_limit"],
            "severity": "warn",
            "detail": (
                f"strictly rising closes returned RSI {rsi_edge['rsi_last']} "
                f"instead of the {rsi_edge['expected_limit']} limit"
            ),
        },
    ]
    failed = [item for item in checks if not item["ok"]]
    return {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": "read-only post-freeze edge-case audit; fake broker only; no orders placed",
        "constraints": {
            "frozen_paths_touched": False,
            "live_orders_placed": False,
            "uses_real_mt5": False,
            "trial1_accessed": False,
        },
        "probes": {
            "baseline_same_quote": baseline,
            "favorable_price_move": favorable,
            "freeze_level_above_risk_assumption": freeze,
            "close_position_send_error": close_error,
            "rsi_pure_gain": rsi_edge,
        },
        "checks": checks,
        "summary": {
            "checks": len(checks),
            "failed_checks": [item["name"] for item in failed],
            "defect_count": len(failed),
            "note": (
                "These are pre-existing frozen-path defects documented for "
                "post-trial1 remediation; no live code was changed and no edge "
                "claim is made."
            ),
        },
    }


def _print_report(report: dict[str, Any]) -> None:
    print("Post-freeze execution and indicator edge-case audit (fake broker only)")
    print(f"checks: {report['summary']['checks']}, "
          f"failed: {report['summary']['defect_count']}")
    for item in report["checks"]:
        print(f"  {'PASS' if item['ok'] else 'FAIL'} {item['name']}: {item['detail']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only post-freeze execution and indicator edge-case audit")
    parser.add_argument("--json", action="store_true",
                        help="print the full JSON report instead of the summary")
    parser.add_argument("--out", default=None,
                        help="optional path to write the JSON report")
    args = parser.parse_args(argv)
    report = build_report()
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps(report, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=False))
    else:
        _print_report(report)
    return 0 if report["summary"]["defect_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
