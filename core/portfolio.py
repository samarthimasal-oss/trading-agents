"""Portfolio-level exposure visibility.

This module answers two questions the per-symbol risk gate cannot:

* how much money is currently at risk if every open stop is hit, and
* how correlated the open positions are with each other.

It is deliberately **read-only**.  Nothing here sizes, blocks or closes a
trade.  The runner records the summary next to the live board so concentrated
or correlated exposure is visible; it does not become another hard filter.
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence


# ------------------------------------------------------------------ helpers
def _value(row, key: str, default=None):
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def _finite(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def bar_close(bar) -> float | None:
    """Close price from a Candle, mapping, or ``(time, o, h, l, c, ...)``."""
    if bar is None:
        return None
    if isinstance(bar, Mapping):
        return _value(bar, "close")
    close = getattr(bar, "close", None)
    if close is not None:
        return close
    if isinstance(bar, (list, tuple)) and len(bar) >= 5:
        return bar[4]
    return None


def close_series(bars: Iterable) -> list[float]:
    """Finite closes in order, ignoring malformed rows."""
    out: list[float] = []
    for bar in bars or []:
        close = _finite(bar_close(bar), 0.0)
        if close > 0:
            out.append(close)
    return out


def position_direction(position) -> int:
    """+1 buy, -1 sell, 0 unknown; understands ``side`` and MT5 ``type``."""
    side = str(_value(position, "side", "") or "").lower()
    if side in ("buy", "long"):
        return 1
    if side in ("sell", "short"):
        return -1
    direction = _value(position, "direction", None)
    if direction is not None:
        try:
            value = int(direction)
            if value != 0:
                return 1 if value > 0 else -1
        except (TypeError, ValueError):
            pass
    kind = _value(position, "type", None)
    try:
        kind = int(kind)
    except (TypeError, ValueError):
        return 0
    if kind == 0:
        return 1
    if kind == 1:
        return -1
    return 0


# --------------------------------------------------------------------- heat
def position_risk(position, contract_size: float) -> dict:
    """Approximate USD loss if the position's stop is hit.

    For USD-quoted symbols (XAUUSD, EURUSD) the contract value is already in
    USD.  For USD-base symbols (USDJPY, USDCHF) the loss is in the quote
    currency, so it is divided by the entry price.  Crosses and metals quote
    in their own currency and are marked ``approx``; the figure is for
    visibility, not accounting.
    """
    symbol = str(_value(position, "symbol", "") or "").upper()
    volume = _finite(_value(position, "volume", 0.0))
    entry = _finite(_value(position, "price_open",
                           _value(position, "entry", 0.0)))
    stop = _finite(_value(position, "sl", 0.0))
    contract = _finite(contract_size)
    row = {
        "ticket": _value(position, "ticket"),
        "symbol": symbol,
        "direction": position_direction(position),
        "volume": round(volume, 8),
        "entry": entry or None,
        "sl": stop or None,
        "risk_usd": 0.0,
        "protected": bool(stop > 0),
        "approx": False,
    }
    if volume <= 0 or entry <= 0 or stop <= 0 or contract <= 0:
        return row
    distance = abs(entry - stop)
    if distance <= 0:
        return row
    gross = distance * volume * contract
    base = symbol[:3]
    quote = symbol[-3:]
    if quote == "USD":
        risk = gross
    elif base == "USD":
        risk = gross / entry
    else:
        risk = gross
        row["approx"] = True
    row["risk_usd"] = round(risk, 2)
    return row


def portfolio_heat(
    positions: Sequence,
    equity: float,
    contract_sizes: Mapping[str, float] | None = None,
) -> dict:
    """Aggregate open risk, heat percentage and per-symbol concentration."""
    contract_sizes = {str(key).upper(): _finite(value)
                      for key, value in (contract_sizes or {}).items()}
    equity = _finite(equity)
    rows = [position_risk(position,
                          contract_sizes.get(
                              str(_value(position, "symbol", "") or "").upper(),
                              0.0))
            for position in (positions or [])]
    open_risk = sum(float(row["risk_usd"]) for row in rows)
    by_symbol: dict[str, dict] = {}
    for row in rows:
        bucket = by_symbol.setdefault(row["symbol"], {
            "positions": 0, "risk_usd": 0.0, "lots": 0.0,
        })
        bucket["positions"] += 1
        bucket["risk_usd"] = round(bucket["risk_usd"] + row["risk_usd"], 2)
        bucket["lots"] = round(bucket["lots"] + float(row["volume"]), 8)
    return {
        "open_positions": len(rows),
        "open_risk_usd": round(open_risk, 2),
        "heat_pct": round(open_risk / equity * 100.0, 3) if equity > 0 else None,
        "gross_lots": round(sum(float(row["volume"]) for row in rows), 8),
        "unprotected": sum(1 for row in rows if not row["protected"]),
        "unpriced": sum(1 for row in rows
                        if row["protected"] and row["risk_usd"] <= 0),
        "approx": sum(1 for row in rows if row["approx"]),
        "by_symbol": by_symbol,
        "positions": rows,
    }


# ------------------------------------------------------------- correlation
def returns_from_closes(closes: Sequence[float]) -> list[float]:
    clean = [_finite(value) for value in (closes or [])]
    clean = [value for value in clean if value > 0]
    return [(right - left) / left
            for left, right in zip(clean, clean[1:])
            if left > 0 and math.isfinite((right - left) / left)]


def pearson(left: Sequence[float], right: Sequence[float]) -> float | None:
    """Pearson correlation of the overlapping tail; None when undefined."""
    a = list(left or [])
    b = list(right or [])
    size = min(len(a), len(b))
    if size < 3:
        return None
    a, b = a[-size:], b[-size:]
    mean_a = sum(a) / size
    mean_b = sum(b) / size
    cov = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b))
    var_a = sum((x - mean_a) ** 2 for x in a)
    var_b = sum((y - mean_b) ** 2 for y in b)
    denominator = math.sqrt(var_a * var_b)
    if denominator <= 0 or not math.isfinite(denominator):
        return None
    value = max(-1.0, min(1.0, cov / denominator))
    return round(value, 3)


def correlation_summary(
    series_by_symbol: Mapping[str, Sequence[float]],
    *,
    min_points: int = 3,
) -> dict:
    """Pairwise return correlations for the symbols currently open."""
    returns = {
        str(symbol).upper(): returns_from_closes(closes)
        for symbol, closes in (series_by_symbol or {}).items()
    }
    returns = {symbol: values for symbol, values in returns.items()
               if len(values) >= int(min_points)}
    symbols = sorted(returns)
    matrix: dict[str, dict[str, float | None]] = {
        symbol: {symbol: 1.0} for symbol in symbols}
    pairs: list[dict] = []
    for index, left in enumerate(symbols):
        for right in symbols[index + 1:]:
            value = pearson(returns[left], returns[right])
            matrix[left][right] = value
            matrix[right][left] = value
            if value is not None:
                pairs.append({"left": left, "right": right,
                              "correlation": value})
    max_pair = max(pairs, key=lambda row: abs(row["correlation"]),
                   default=None)
    return {
        "symbols": symbols,
        "matrix": matrix,
        "pairs": pairs,
        "max_pair": max_pair,
        "max_abs": abs(max_pair["correlation"]) if max_pair else None,
        "points": min((len(values) for values in returns.values()),
                      default=0),
    }


def portfolio_summary(
    positions: Sequence,
    equity: float,
    contract_sizes: Mapping[str, float] | None = None,
    series_by_symbol: Mapping[str, Sequence[float]] | None = None,
) -> dict:
    """Heat plus correlation in one dashboard-ready payload."""
    heat = portfolio_heat(positions, equity, contract_sizes)
    heat["correlation"] = correlation_summary(series_by_symbol or {})
    return heat


__all__ = [
    "bar_close",
    "close_series",
    "correlation_summary",
    "pearson",
    "portfolio_heat",
    "portfolio_summary",
    "position_direction",
    "position_risk",
    "returns_from_closes",
]
