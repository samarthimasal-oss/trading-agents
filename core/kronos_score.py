"""Kronos accuracy scorecard: grade each forecast against what price did next.

Every time a bar closes on a timeframe, the runner hands the forecast that was
made from the *previous* bar (plus that bar's close) to :func:`grade`. The
record answers one question: did the ensemble's direction call match the next
bar? Over time this gives a live hit-rate / error scorecard per timeframe,
which the dashboard renders and which tells you whether Kronos is currently
earning its vote weight.

Storage is a small JSON file under ``state/`` (atomic replace, capped size),
so it survives runner restarts and is safe to read from the dashboard process.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time

log = logging.getLogger("kronos_score")

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCORE_PATH = os.path.join(_ROOT, "state", "kronos_score.json")

_LOCK = threading.Lock()
_MAX_RECORDS = 500
_MAX_RECENT = 12
_MAX_PENDING = 600
_HORIZONS = (1, 4, 16)


def _append_record(data: dict, rec: dict) -> bool:
    """Append a graded record, de-duplicating by base bar *and* horizon."""
    records = data.setdefault("records", [])
    key = (rec.get("symbol"), rec.get("tf"), rec.get("base_ts"),
           int(rec.get("horizon", 1) or 1))
    for old in records[-_MAX_RECORDS:]:
        old_key = (old.get("symbol"), old.get("tf"), old.get("base_ts"),
                   int(old.get("horizon", 1) or 1))
        if old_key == key:
            return False
    records.append(rec)
    if len(records) > _MAX_RECORDS:
        del records[: len(records) - _MAX_RECORDS]
    return True


# --------------------------------------------------------------------- io
def _load() -> dict:
    try:
        with open(SCORE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            if not isinstance(data.get("pending"), list):
                data["pending"] = []
            return data
    except FileNotFoundError:
        pass
    except Exception as exc:                          # noqa: BLE001
        log.warning("Could not read %s: %s", SCORE_PATH, exc)
    return {"records": [], "pending": []}


def _save(data: dict) -> None:
    os.makedirs(os.path.dirname(SCORE_PATH), exist_ok=True)
    tmp = SCORE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, SCORE_PATH)


# ------------------------------------------------------------------ grading
def grade(payload: dict, symbol: str, timeframe: str,
          outcome_close: float, outcome_ts: float) -> dict | None:
    """Record one graded forecast. Returns the stored record (or None).

    ``payload`` is what :func:`agents.kronos_agent.forecast` returned when the
    previous bar closed; ``outcome_close`` is the close of the bar that just
    finished. Duplicate (symbol, tf, base_ts) records are ignored, which makes
    it safe to call from every poll.
    """
    if not payload or not payload.get("base_ts") or not payload.get("base_close"):
        return None
    base_ts = float(payload["base_ts"])
    base_close = float(payload["base_close"])
    if not outcome_close or base_close <= 0 or float(outcome_ts) <= base_ts:
        return None

    realized_pct = (float(outcome_close) - base_close) / base_close * 100.0
    direction = int(payload.get("dir", 0) or 0)
    pred_next = float(payload.get("move_next", 0.0) or 0.0)
    pred_next_pct = pred_next / base_close * 100.0
    # a neutral call (tie / OOD) is not graded as a hit or a miss
    hit = None if direction == 0 else int((direction > 0) == (realized_pct > 0))

    rec = {
        "symbol": symbol,
        "tf": str(timeframe).upper(),
        "base_ts": base_ts,
        "base_close": base_close,
        "outcome_ts": float(outcome_ts),
        "outcome_close": round(float(outcome_close), 8),
        "dir": direction,
        "runs": int(payload.get("runs", 1) or 1),
        "agreement": float(payload.get("agreement", 1.0) or 1.0),
        "pred_next_pct": round(pred_next_pct, 5),
        "realized_pct": round(realized_pct, 5),
        "error_pct": round(abs(realized_pct - pred_next_pct), 5),
        "hit": hit,
        "horizon": 1,
        "graded_at": time.time(),
    }

    with _LOCK:
        data = _load()
        if not _append_record(data, rec):
            return None
        data["updated"] = time.time()
        _save(data)
    return rec


def queue_forecast(payload: dict, symbol: str, timeframe: str) -> dict | None:
    """Remember a fresh forecast so it can be graded at 1, 4 and 16 bars.

    The old scorecard graded only the next bar even though ``pred_len`` is 16,
    which measured a different question from the one the model was asked. The
    queued record stores the predicted close at each horizon (from the forecast
    candles) and is removed once every horizon has an outcome.
    """
    if not payload or not payload.get("base_ts") or not payload.get("base_close"):
        return None
    base_ts = float(payload["base_ts"])
    base_close = float(payload["base_close"])
    if base_ts <= 0 or base_close <= 0:
        return None
    tf = str(timeframe).upper()
    pred_len = max(1, int(payload.get("pred_len", 16) or 16))
    horizons = sorted({h for h in _HORIZONS if h <= pred_len})
    candles = payload.get("candles") or []
    pred_pct: dict[str, float] = {}
    for h in horizons:
        if len(candles) >= h:
            try:
                close = float(candles[h - 1][4])
                pred_pct[str(h)] = (close - base_close) / base_close * 100.0
            except (TypeError, ValueError, IndexError):
                pass

    rec = {
        "symbol": symbol, "tf": tf, "base_ts": base_ts,
        "base_close": base_close, "dir": int(payload.get("dir", 0) or 0),
        "pred_len": pred_len, "horizons": horizons,
        "pred_pct": pred_pct, "runs": int(payload.get("runs", 1) or 1),
        "agreement": float(payload.get("agreement", 1.0) or 1.0),
        "queued_at": time.time(), "graded": [],
    }
    with _LOCK:
        data = _load()
        pending = data.setdefault("pending", [])
        key = (symbol, tf, base_ts)
        if any((p.get("symbol"), p.get("tf"), p.get("base_ts")) == key
               for p in pending):
            return None
        pending.append(rec)
        if len(pending) > _MAX_PENDING:
            del pending[: len(pending) - _MAX_PENDING]
        data["updated"] = time.time()
        _save(data)
    return rec


def grade_due(symbol: str, timeframe: str,
              bars: list[tuple[float, float]]) -> list[dict]:
    """Grade every queued forecast whose horizon has now closed.

    ``bars`` is an ascending ``[(timestamp, close), ...]`` window that includes
    the forecast's base bar. Horizons are counted in *bars*, not wall-clock
    time, so weekends and holidays cannot stall a grade.
    """
    tf = str(timeframe).upper()
    clean: list[tuple[float, float]] = []
    for ts, close in bars or []:
        try:
            ts_f, close_f = float(ts), float(close)
        except (TypeError, ValueError):
            continue
        if ts_f > 0 and close_f > 0:
            clean.append((ts_f, close_f))
    if not clean:
        return []
    stamps = [ts for ts, _ in clean]
    now_ts = clean[-1][0]

    graded_out: list[dict] = []
    with _LOCK:
        data = _load()
        pending = data.setdefault("pending", [])
        keep: list[dict] = []
        for item in pending:
            if (item.get("symbol") != symbol
                    or str(item.get("tf", "")).upper() != tf):
                keep.append(item)
                continue
            base_ts = float(item.get("base_ts") or 0.0)
            base_close = float(item.get("base_close") or 0.0)
            if base_ts <= 0 or base_close <= 0:
                continue
            try:
                idx = stamps.index(base_ts)
            except ValueError:
                # base bar fell out of the window: drop an ungradeable record
                if now_ts - base_ts > 86400 * 3:
                    continue
                keep.append(item)
                continue
            done = {int(h) for h in (item.get("graded") or [])}
            horizons = [int(h) for h in (item.get("horizons") or _HORIZONS)]
            pred_pct = item.get("pred_pct") or {}
            direction = int(item.get("dir", 0) or 0)
            for h in horizons:
                if h in done or h <= 0 or idx + h >= len(clean):
                    continue
                outcome_ts, outcome_close = clean[idx + h]
                realized_pct = (outcome_close - base_close) / base_close * 100.0
                predicted_pct = float(pred_pct.get(str(h), 0.0) or 0.0)
                hit = None if direction == 0 else int(
                    (direction > 0) == (realized_pct > 0))
                rec = {
                    "symbol": symbol, "tf": tf, "base_ts": base_ts,
                    "base_close": base_close, "outcome_ts": outcome_ts,
                    "outcome_close": round(outcome_close, 8),
                    "dir": direction, "runs": int(item.get("runs", 1) or 1),
                    "agreement": float(item.get("agreement", 1.0) or 1.0),
                    "horizon": h, "pred_pct": round(predicted_pct, 5),
                    "pred_next_pct": round(predicted_pct, 5)
                    if h == 1 else None,
                    "realized_pct": round(realized_pct, 5),
                    "error_pct": round(abs(realized_pct - predicted_pct), 5),
                    "hit": hit, "graded_at": time.time(),
                }
                if _append_record(data, rec):
                    graded_out.append(rec)
                done.add(h)
            item["graded"] = sorted(done)
            if len(done) < len(horizons):
                keep.append(item)
        data["pending"] = keep[-_MAX_PENDING:]
        data["updated"] = time.time()
        _save(data)
    return graded_out


# ------------------------------------------------------------------ summary
def _stats(records: list[dict]) -> dict:
    graded = [r for r in records if r.get("hit") is not None]
    if not graded:
        return {"graded": 0, "hits": 0, "hit_rate": None,
                "avg_realized_pct": None, "avg_error_pct": None}
    hits = sum(int(r["hit"]) for r in graded)
    return {
        "graded": len(graded),
        "hits": hits,
        "hit_rate": round(hits / len(graded), 3),
        "avg_realized_pct": round(
            sum(abs(float(r.get("realized_pct", 0.0))) for r in graded) / len(graded), 4),
        "avg_error_pct": round(
            sum(float(r.get("error_pct", 0.0)) for r in graded) / len(graded), 4),
    }


def _primary(records: list[dict]) -> list[dict]:
    """Next-bar records only, so the headline stays comparable to history."""
    return [r for r in records if int(r.get("horizon", 1) or 1) == 1]


def _calibration(records: list[dict], *, bins: int = 5) -> dict:
    """Brier score and reliability bins for ensemble agreement vs hit.

    Only multi-run forecasts carry a meaningful probability: a single run
    always reports ``agreement=1.0``, which would look perfectly confident no
    matter what happened.  ``agreement`` is the share of independent passes
    that voted for the chosen direction, so it is a natural predicted
    probability for calibration.
    """
    pairs: list[tuple[float, float]] = []
    for rec in records:
        if rec.get("hit") is None:
            continue
        if int(rec.get("runs", 1) or 1) <= 1:
            continue
        try:
            probability = float(rec.get("agreement"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(probability):
            continue
        pairs.append((max(0.0, min(1.0, probability)),
                      1.0 if int(rec["hit"]) else 0.0))
    size = len(pairs)
    if not pairs:
        return {"n": 0, "brier": None, "ece": None, "base_rate": None,
                "bins": []}

    brier = sum((p - y) ** 2 for p, y in pairs) / size
    bins = max(1, int(bins))
    edges = [index / bins for index in range(bins + 1)]
    rows: list[dict] = []
    ece = 0.0
    for index in range(bins):
        low, high = edges[index], edges[index + 1]
        if index == bins - 1:
            bucket = [(p, y) for p, y in pairs if low <= p <= high]
        else:
            bucket = [(p, y) for p, y in pairs if low <= p < high]
        if not bucket:
            continue
        predicted = sum(p for p, _ in bucket) / len(bucket)
        observed = sum(y for _, y in bucket) / len(bucket)
        ece += len(bucket) * abs(predicted - observed)
        rows.append({
            "bin": index, "low": round(low, 3), "high": round(high, 3),
            "count": len(bucket),
            "mean_predicted": round(predicted, 3),
            "observed": round(observed, 3),
        })
    return {
        "n": size,
        "brier": round(brier, 4),
        "ece": round(ece / size, 4),
        "base_rate": round(sum(y for _, y in pairs) / size, 3),
        "bins": rows,
    }


def summary() -> dict:
    """Dashboard-ready aggregate: overall, last-20 form, per-timeframe split."""
    data = _load()
    records = data.get("records", [])
    primary = _primary(records)
    out = _stats(primary)
    recent = primary[-20:]
    last = _stats(recent)
    out["recent_hit_rate"] = last["hit_rate"]
    out["recent_graded"] = last["graded"]

    by_tf: dict[str, dict] = {}
    for rec in primary:
        by_tf.setdefault(str(rec.get("tf", "?")).upper(), []).append(rec)
    out["by_tf"] = {tf: _stats(rows) for tf, rows in sorted(by_tf.items())}

    by_horizon: dict[str, dict] = {}
    for rec in records:
        h = str(int(rec.get("horizon", 1) or 1))
        by_horizon.setdefault(h, []).append(rec)
    out["by_horizon"] = {h: _stats(rows) for h, rows in
                         sorted(by_horizon.items(), key=lambda kv: int(kv[0]))}
    out["calibration"] = _calibration(primary)
    out["calibration_by_horizon"] = {
        h: _calibration(rows) for h, rows in
        sorted(by_horizon.items(), key=lambda kv: int(kv[0]))}
    out["pending"] = len(data.get("pending") or [])

    # did agreement actually predict accuracy? split graded ensemble calls
    ens = [r for r in primary if int(r.get("runs", 1) or 1) > 1 and r.get("hit") is not None]
    if ens:
        high = [r for r in ens if float(r.get("agreement", 0)) >= 0.99]
        split = [r for r in ens if float(r.get("agreement", 0)) < 0.99]
        out["agreement_split"] = {"unanimous": _stats(high), "split": _stats(split)}
    else:
        out["agreement_split"] = {}

    out["recent"] = [
        {"symbol": r.get("symbol"), "tf": r.get("tf"),
         "dir": r.get("dir"), "hit": r.get("hit"),
         "horizon": r.get("horizon", 1),
         "realized_pct": r.get("realized_pct"),
         "agreement": r.get("agreement"), "runs": r.get("runs"),
         "graded_at": r.get("graded_at")}
        for r in records[-_MAX_RECENT:][::-1]
    ]
    out["updated"] = data.get("updated")
    return out
