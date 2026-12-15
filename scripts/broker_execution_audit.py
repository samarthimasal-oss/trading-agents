"""Read-only broker execution audit.

Checks the broker's contract and execution parameters against the assumptions
used by the native EA and the Python runner. It never places, modifies or
closes an order; it only reads account, terminal, symbol and tick information.

The audit answers questions that a Strategy Tester run cannot:

* does the broker report a full trading mode and usable volume limits?
* is the tick value consistent with the contract size for the account
  currency (the historical XAUUSD tick-value quirk)?
* what stops/freeze distance, filling modes and swap rates apply?
* is the current spread inside the configured per-symbol gate?
* are terminal-level trading switches enabled?

Exit codes: 0 = no failed checks, 1 = failed checks, 2 = MT5 unavailable.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Defaults mirror the EA inputs used in the phase-3 tester profile.
EA_MAX_LOTS = 1.0
EA_STOP_BUFFER_POINTS = 5
EA_MAX_SPREAD_POINTS = 80.0

TRADE_MODES = {0: "disabled", 1: "long_only", 2: "short_only",
               3: "close_only", 4: "full"}
ACCOUNT_MODES = {0: "demo", 1: "contest", 2: "real"}


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any, default: str = "") -> str:
    return str(value) if value is not None else default


def _check(name: str, ok: bool | None, severity: str, detail: str) -> dict:
    return {"name": name, "ok": ok, "severity": severity, "detail": detail}


def audit_account(account: Any) -> dict:
    """Summarise the account and flag switches that block execution."""
    mode = _int(getattr(account, "trade_mode", -1))
    trade_allowed = bool(getattr(account, "trade_allowed", False))
    trade_expert = bool(getattr(account, "trade_expert", False))
    checks = [
        _check("trade_allowed", trade_allowed, "fail",
               "account trading is enabled" if trade_allowed
               else "account trading is disabled by the broker"),
        _check("trade_expert", trade_expert, "fail",
               "expert trading is enabled" if trade_expert
               else "expert trading is disabled for this account"),
        _check("account_mode", mode != 2, "warn",
               f"account mode is {ACCOUNT_MODES.get(mode, mode)}"
               + ("; live trading remains disabled by policy" if mode == 2 else "")),
    ]
    return {
        "login": _int(getattr(account, "login", 0)),
        "server": _text(getattr(account, "server")),
        "company": _text(getattr(account, "company")),
        "currency": _text(getattr(account, "currency")),
        "trade_mode": mode,
        "trade_mode_name": ACCOUNT_MODES.get(mode, str(mode)),
        "leverage": _int(getattr(account, "leverage", 0)),
        "margin_mode": _int(getattr(account, "margin_mode", -1)),
        "margin_so_mode": _int(getattr(account, "margin_so_mode", -1)),
        "balance": round(_float(getattr(account, "balance", 0)), 2),
        "equity": round(_float(getattr(account, "equity", 0)), 2),
        "margin": round(_float(getattr(account, "margin", 0)), 2),
        "margin_free": round(_float(getattr(account, "margin_free", 0)), 2),
        "commission_blocked": round(
            _float(getattr(account, "commission_blocked", 0)), 2),
        "checks": checks,
    }


def audit_terminal(terminal: Any) -> dict:
    """Summarise terminal switches that affect Python and EA execution."""
    connected = bool(getattr(terminal, "connected", False))
    trade_allowed = bool(getattr(terminal, "trade_allowed", False))
    api_disabled = bool(getattr(terminal, "tradeapi_disabled", False))
    checks = [
        _check("connected", connected, "fail",
               "terminal is connected" if connected
               else "terminal is not connected to the broker"),
        _check("terminal_trade_allowed", trade_allowed, "fail",
               "terminal trading is enabled" if trade_allowed
               else "terminal trading is disabled"),
        _check("tradeapi_enabled", not api_disabled, "fail",
               "trade API is enabled" if not api_disabled
               else "trade API is disabled in the terminal"),
    ]
    return {
        "build": _int(getattr(terminal, "build", 0)),
        "name": _text(getattr(terminal, "name")),
        "company": _text(getattr(terminal, "company")),
        "path": _text(getattr(terminal, "path")),
        "data_path": _text(getattr(terminal, "data_path")),
        "maxbars": _int(getattr(terminal, "maxbars", 0)),
        "ping_last": _int(getattr(terminal, "ping_last", 0)),
        "connected": connected,
        "trade_allowed": trade_allowed,
        "tradeapi_disabled": api_disabled,
        "checks": checks,
    }


def audit_symbol(symbol: str, info: Any, tick: Any, *, account_currency: str,
                 max_spread_points: float = EA_MAX_SPREAD_POINTS,
                 max_lots: float = EA_MAX_LOTS,
                 stop_buffer_points: float = EA_STOP_BUFFER_POINTS) -> dict:
    """Audit one symbol against the EA's execution and sizing assumptions."""
    point = _float(getattr(info, "point", 0))
    digits = _int(getattr(info, "digits", 0))
    bid = _float(getattr(tick, "bid", 0)) if tick is not None else 0.0
    ask = _float(getattr(tick, "ask", 0)) if tick is not None else 0.0
    spread_points = (round((ask - bid) / point, 2)
                     if point > 0 and ask >= bid > 0 else None)

    contract = _float(getattr(info, "trade_contract_size", 0))
    tick_size = _float(getattr(info, "trade_tick_size", 0)) or point
    tick_value = _float(getattr(info, "trade_tick_value", 0))
    tick_value_per_point = (tick_value / tick_size * point
                            if tick_size > 0 and tick_value > 0 else 0.0)
    contract_per_point = (contract * point
                          if contract > 0 and point > 0 else 0.0)
    profit_currency = _text(getattr(info, "currency_profit"))
    same_currency = bool(profit_currency and account_currency
                         and profit_currency == account_currency)
    effective_value = max(tick_value_per_point,
                          contract_per_point if same_currency else 0.0)
    ratio = (round(contract_per_point / tick_value_per_point, 4)
             if same_currency and tick_value_per_point > 0 else None)

    volume_min = _float(getattr(info, "volume_min", 0))
    volume_max = _float(getattr(info, "volume_max", 0))
    volume_step = _float(getattr(info, "volume_step", 0))
    trade_mode = _int(getattr(info, "trade_mode", -1))
    stops_level = _int(getattr(info, "trade_stops_level", 0))
    freeze_level = _int(getattr(info, "trade_freeze_level", 0))
    filling_mode = _int(getattr(info, "filling_mode", 0))

    checks = [
        _check("trade_mode", trade_mode == 4, "fail",
               f"trade mode is {TRADE_MODES.get(trade_mode, trade_mode)}"),
        _check("volume_min", volume_min > 0 and volume_min <= max_lots, "fail",
               f"min volume {volume_min:g} vs EA cap {max_lots:g}"),
        _check("volume_max", volume_max >= max_lots, "fail",
               f"max volume {volume_max:g} vs EA cap {max_lots:g}"),
        _check("volume_step", volume_step > 0, "fail",
               f"volume step is {volume_step:g}"),
        _check("stop_buffer", stop_buffer_points > 0, "fail",
               f"EA stop buffer is {stop_buffer_points:g} points"),
        _check("value_per_point", effective_value > 0
               and (not same_currency
                    or effective_value >= contract_per_point * 0.99),
               "fail",
               f"tick-derived {tick_value_per_point:.4f}, contract-derived "
               f"{contract_per_point:.4f}, EA uses {effective_value:.4f}"
               + (f" (contract/tick ratio {ratio:g})" if ratio else "")),
        _check("spread_gate",
               spread_points is not None and spread_points <= max_spread_points,
               "warn",
               "no tick available" if spread_points is None
               else f"spread {spread_points:g} points vs gate "
                    f"{max_spread_points:g}"),
        _check("filling_modes",
               filling_mode == 0 or bool(filling_mode & 3), "warn",
               f"filling mode mask {filling_mode} "
               "(1=FOK, 2=IOC; 0 = broker default)"),
    ]

    return {
        "symbol": symbol,
        "description": _text(getattr(info, "description")),
        "path": _text(getattr(info, "path")),
        "available": True,
        "visible": bool(getattr(info, "visible", True)),
        "digits": digits,
        "point": point,
        "bid": bid,
        "ask": ask,
        "spread_points": spread_points,
        "spread_float": bool(getattr(info, "spread_float", False)),
        "trade_mode": trade_mode,
        "trade_mode_name": TRADE_MODES.get(trade_mode, str(trade_mode)),
        "trade_exemode": _int(getattr(info, "trade_exemode", -1)),
        "filling_mode": filling_mode,
        "volume_min": volume_min,
        "volume_max": volume_max,
        "volume_step": volume_step,
        "contract_size": contract,
        "tick_size": tick_size,
        "tick_value": tick_value,
        "tick_value_per_point": round(tick_value_per_point, 6),
        "contract_per_point": round(contract_per_point, 6),
        "effective_value_per_point": round(effective_value, 6),
        "contract_tick_ratio": ratio,
        "profit_currency": profit_currency,
        "base_currency": _text(getattr(info, "currency_base")),
        "stops_level": stops_level,
        "freeze_level": freeze_level,
        "swap_mode": _int(getattr(info, "swap_mode", -1)),
        "swap_long": round(_float(getattr(info, "swap_long", 0)), 4),
        "swap_short": round(_float(getattr(info, "swap_short", 0)), 4),
        "margin_initial": round(_float(getattr(info, "margin_initial", 0)), 4),
        "assumptions": {
            "max_lots": max_lots,
            "stop_buffer_points": stop_buffer_points,
            "max_spread_points": max_spread_points,
        },
        "checks": checks,
    }


def missing_symbol(symbol: str, max_spread_points: float = EA_MAX_SPREAD_POINTS,
                   max_lots: float = EA_MAX_LOTS,
                   stop_buffer_points: float = EA_STOP_BUFFER_POINTS) -> dict:
    return {
        "symbol": symbol,
        "description": "",
        "available": False,
        "assumptions": {
            "max_lots": max_lots,
            "stop_buffer_points": stop_buffer_points,
            "max_spread_points": max_spread_points,
        },
        "checks": [_check("symbol_available", False, "fail",
                          f"symbol {symbol} is not available in Market Watch")],
    }


def build_report(*, account: dict, terminal: dict, symbols: list[dict],
                 generated: str | None = None) -> dict:
    failed = []
    warnings = []
    for item in [*account.get("checks", []), *terminal.get("checks", [])]:
        target = failed if item["ok"] is False and item["severity"] == "fail" \
            else warnings if item["ok"] is False else None
        if target is not None:
            target.append({**item, "scope": "account/terminal"})
    for symbol in symbols:
        for item in symbol.get("checks", []):
            if item["ok"] is False:
                entry = {**item, "scope": symbol.get("symbol", "?")}
                (failed if item["severity"] == "fail" else warnings).append(entry)
    return {
        "generated": generated or datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "kind": "read-only broker execution audit; no orders placed",
        "account": account,
        "terminal": terminal,
        "symbols": symbols,
        "summary": {
            "symbols": len(symbols),
            "failures": len(failed),
            "warnings": len(warnings),
            "failed_checks": failed,
            "warning_checks": warnings,
        },
    }


def load_config(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def symbol_assumptions(cfg: dict, symbol: str) -> tuple[float, float]:
    """Return (max_spread_points, max_lots) for one symbol from config."""
    risk = cfg.get("risk") or {}
    by_symbol = risk.get("max_spread_points_by_symbol") or {}
    default = _float(risk.get("max_spread_points"), EA_MAX_SPREAD_POINTS)
    spread = _float(by_symbol.get(symbol, default), default)
    return spread, EA_MAX_LOTS


def _print_report(report: dict) -> None:
    account = report["account"]
    terminal = report["terminal"]
    print("Broker execution audit (read-only)")
    print(f"account {account.get('login')} {account.get('server')} "
          f"({account.get('trade_mode_name')}), currency "
          f"{account.get('currency')}, leverage 1:{account.get('leverage')}")
    print(f"terminal build {terminal.get('build')} connected="
          f"{terminal.get('connected', 'n/a')}")
    print()
    header = ("%-8s %7s %6s %6s %8s %6s %8s %9s %9s %9s  %s"
              % ("symbol", "spread", "stops", "freeze", "vol_min", "step",
                 "vol_max", "tick_val", "value/pt", "contract", "status"))
    print(header)
    for symbol in report["symbols"]:
        failed = [c for c in symbol.get("checks", [])
                  if c["ok"] is False and c["severity"] == "fail"]
        warned = [c for c in symbol.get("checks", [])
                  if c["ok"] is False and c["severity"] == "warn"]
        status = "FAIL" if failed else ("WARN" if warned else "ok")
        print("%-8s %7s %6s %6s %8.3f %6.3f %8.3f %9.4f %9.4f %9.2f  %s"
              % (symbol.get("symbol", "?"),
                 f"{symbol['spread_points']:g}"
                 if symbol.get("spread_points") is not None else "-",
                 symbol.get("stops_level", "-"),
                 symbol.get("freeze_level", "-"),
                 _float(symbol.get("volume_min")),
                 _float(symbol.get("volume_step")),
                 _float(symbol.get("volume_max")),
                 _float(symbol.get("tick_value")),
                 _float(symbol.get("effective_value_per_point")),
                 _float(symbol.get("contract_size")),
                 status))
    summary = report["summary"]
    print()
    print(f"failures: {summary['failures']} | warnings: {summary['warnings']}")
    for item in summary["failed_checks"]:
        print(f"  FAIL {item['scope']}/{item['name']}: {item['detail']}")
    for item in summary["warning_checks"]:
        print(f"  WARN {item['scope']}/{item['name']}: {item['detail']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only audit of broker execution and sizing parameters")
    parser.add_argument("--config", default=str(ROOT / "config.json"))
    parser.add_argument("--symbols", default="",
                        help="comma-separated symbols (default: config trading list)")
    parser.add_argument("--out", default=str(
        ROOT / "state" / "broker_execution_audit.json"))
    parser.add_argument("--max-lots", type=float, default=EA_MAX_LOTS)
    parser.add_argument("--stop-buffer-points", type=float,
                        default=EA_STOP_BUFFER_POINTS)
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    if args.symbols.strip():
        symbols = [item.strip().upper() for item in args.symbols.split(",")
                   if item.strip()]
    else:
        symbols = list((cfg.get("trading") or {}).get("symbols") or [])

    try:
        import MetaTrader5 as mt5  # lazy: unit tests need no terminal
    except ImportError:
        print("MetaTrader5 package is not installed", file=sys.stderr)
        return 2
    if not mt5.initialize():
        print(f"MT5 initialize failed: {mt5.last_error()}", file=sys.stderr)
        return 2
    try:
        account_info = mt5.account_info()
        terminal_info = mt5.terminal_info()
        if account_info is None or terminal_info is None:
            print(f"MT5 account/terminal info unavailable: {mt5.last_error()}",
                  file=sys.stderr)
            return 2
        account = audit_account(account_info)
        terminal = audit_terminal(terminal_info)
        results = []
        for symbol in symbols:
            info = mt5.symbol_info(symbol)
            spread, _ = symbol_assumptions(cfg, symbol)
            if info is None:
                results.append(missing_symbol(
                    symbol, max_spread_points=spread,
                    max_lots=args.max_lots,
                    stop_buffer_points=args.stop_buffer_points))
                continue
            tick = mt5.symbol_info_tick(symbol)
            results.append(audit_symbol(
                symbol, info, tick,
                account_currency=_text(getattr(account_info, "currency")),
                max_spread_points=spread,
                max_lots=args.max_lots,
                stop_buffer_points=args.stop_buffer_points))
    finally:
        mt5.shutdown()

    report = build_report(account=account, terminal=terminal, symbols=results)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=1)
        handle.write("\n")
    _print_report(report)
    print(f"\nreport -> {out}")
    return 1 if report["summary"]["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
