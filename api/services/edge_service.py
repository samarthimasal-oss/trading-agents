"""Read-only edge and adaptation status for the console.

Aggregates the pre-registered trial registry, engine promotion status, active
(non-secret) adaptation settings and the pending trial's operational
allow-list.  It never replays bars, computes R/PnL, reads trial metrics or
mutates config/state.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from api.services import config_shape_errors
from api.services.trial_service import TrialService

TRIALS_SOURCE = "research/trials/trials.jsonl"
STATUS_SOURCE = "research/strategy_status.json"
CONFIG_SOURCE = "config.json"

SAFE_TRIAL_FIELDS = ("trial_id", "family", "timeframe", "symbols",
                     "decision", "revision", "period", "created_at")

ADAPTATION_NOTE = (
    "Weights and guards adapt entries and sizing to current volatility, "
    "spread, session and account state. Weights are static; there is no "
    "online learning or automatic promotion."
)


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(float(value)) else None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()]


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


class EdgeService:
    def __init__(self, root: str | Path,
                 config_loader: Callable[[], dict] | None = None,
                 trial_provider: Callable[[], dict] | None = None,
                 clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self._config_loader = config_loader
        self._trial = TrialService(self.root, status_provider=trial_provider)
        self._clock = clock

    # ------------------------------------------------------------------ sources
    def _read_config(self) -> dict:
        if self._config_loader is not None:
            config = self._config_loader()
        else:
            path = self.root / CONFIG_SOURCE
            try:
                config = json.loads(path.read_text(encoding="utf-8"))
            except OSError as exc:
                raise ValueError(f"{CONFIG_SOURCE} could not be read: {exc}") from exc
            except ValueError as exc:
                raise ValueError(f"{CONFIG_SOURCE} is not valid JSON: {exc}") from exc
        if not isinstance(config, dict):
            raise ValueError(f"{CONFIG_SOURCE} has an unexpected shape")
        shape_errors = config_shape_errors(config)
        if shape_errors:
            raise ValueError(f"{CONFIG_SOURCE} has an invalid section shape: "
                             + "; ".join(shape_errors))
        return config

    def _load_evidence(self) -> dict:
        path = self.root / TRIALS_SOURCE
        base: dict[str, Any] = {"source": TRIALS_SOURCE}
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {**base, "available": False,
                    "reason": "the trial registry does not exist"}
        except OSError as exc:
            return {**base, "available": False,
                    "reason": f"the trial registry could not be read: {exc}"}

        latest: dict[str, tuple[int, dict]] = {}
        for lineno, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                return {**base, "available": False,
                        "reason": f"trial registry line {lineno} is not valid JSON: {exc}"}
            if not isinstance(row, dict):
                return {**base, "available": False,
                        "reason": f"trial registry line {lineno} is not an object"}
            trial_id = _text(row.get("trial_id"))
            if trial_id is None:
                return {**base, "available": False,
                        "reason": f"trial registry line {lineno} has no trial_id"}
            revision_value = row.get("revision")
            revision = (int(revision_value)
                        if isinstance(revision_value, int)
                        and not isinstance(revision_value, bool) else 0)
            existing = latest.get(trial_id)
            if existing is None or revision >= existing[0]:
                latest[trial_id] = (revision, row)

        if not latest:
            return {**base, "available": False,
                    "reason": "the trial registry contains no trials"}

        trials = [self._trial_summary(revision, row)
                  for revision, row in latest.values()]
        trials.sort(key=lambda item: (
            item["created_at"] or "", item["trial_id"]), reverse=True)

        counts = {"fail": 0, "pending": 0, "pass": 0}
        for trial in trials:
            decision = trial["decision"]
            if decision in counts:
                counts[decision] += 1
        other = len(trials) - sum(counts.values())
        return {
            **base,
            "available": True,
            "unique_trials": len(trials),
            "failed": counts["fail"],
            "pending": counts["pending"],
            "passed": counts["pass"],
            "other": other,
            "trials": trials,
        }

    @staticmethod
    def _trial_summary(revision: int, row: dict) -> dict:
        period_value = row.get("period")
        period = None
        if (isinstance(period_value, list) and len(period_value) == 2
                and all(isinstance(item, str) for item in period_value)):
            period = list(period_value)
        return {
            "trial_id": str(row.get("trial_id")),
            "family": _text(row.get("family")) or "unknown",
            "timeframe": _text(row.get("timeframe")),
            "symbols": _strings(row.get("symbols")),
            "decision": (_text(row.get("decision")) or "unknown").lower(),
            "revision": revision or None,
            "period": period,
            "created_at": _text(row.get("created_at")),
        }

    def _load_engines(self) -> dict:
        path = self.root / STATUS_SOURCE
        base: dict[str, Any] = {"source": STATUS_SOURCE}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {**base, "available": False,
                    "reason": "the strategy status file does not exist"}
        except OSError as exc:
            return {**base, "available": False,
                    "reason": f"the strategy status file could not be read: {exc}"}
        except ValueError as exc:
            return {**base, "available": False,
                    "reason": f"the strategy status file is not valid JSON: {exc}"}
        if not isinstance(raw, dict):
            return {**base, "available": False,
                    "reason": "the strategy status file is not an object"}
        engines_raw = raw.get("engines")
        if not isinstance(engines_raw, dict) or not engines_raw:
            return {**base, "available": False,
                    "reason": "the strategy status file has no engine map"}

        engines = []
        for name in sorted(engines_raw):
            entry = engines_raw[name]
            if not isinstance(entry, dict):
                return {**base, "available": False,
                        "reason": f"engine {name!r} is not an object"}
            live = entry.get("live")
            if not isinstance(live, bool):
                return {**base, "available": False,
                        "reason": f"engine {name!r} has no boolean live flag"}
            engines.append({
                "name": name,
                "decision": _text(entry.get("decision")) or "unknown",
                "live": live,
            })

        live_promoted = sum(1 for engine in engines if engine["live"])
        return {
            **base,
            "available": True,
            "updated": _text(raw.get("updated")),
            "total": len(engines),
            "live_promoted": live_promoted,
            "research_only": len(engines) - live_promoted,
            "engines": engines,
        }

    def _load_adaptation(self) -> dict:
        try:
            config = self._read_config()
        except Exception as exc:                            # noqa: BLE001
            return {"available": False, "source": CONFIG_SOURCE,
                    "reason": f"configuration unavailable: {exc}"}

        agents = _dict(config.get("agents"))
        risk = _dict(config.get("risk"))
        kronos = _dict(config.get("kronos"))
        news = _dict(config.get("news"))
        trading = _dict(config.get("trading"))
        ai = _dict(config.get("ai"))
        strategies = _dict(config.get("strategies"))
        ea = _dict(config.get("ea"))

        weights = {
            "trend": _number(agents.get("weight_trend")),
            "momentum": _number(agents.get("weight_momentum")),
            "reversion": _number(agents.get("weight_reversion")),
            "breakout": _number(agents.get("weight_breakout")),
            "pullback": _number(agents.get("weight_pullback")),
            "kronos": _number(agents.get("weight_kronos")),
        }
        hours_value = risk.get("trading_hours_utc")
        hours = None
        if (isinstance(hours_value, list) and len(hours_value) == 2
                and all(_number(item) is not None for item in hours_value)):
            hours = [int(hours_value[0]), int(hours_value[1])]
        spread_by_symbol = _dict(risk.get("max_spread_points_by_symbol"))

        return {
            "available": True,
            "source": CONFIG_SOURCE,
            "note": ADAPTATION_NOTE,
            "signal": {
                "model": "weighted consensus + Kronos",
                "consensus_threshold": _number(agents.get("consensus_threshold")),
                "weights": weights,
                "ema_fast": _number(agents.get("ema_fast")),
                "ema_slow": _number(agents.get("ema_slow")),
                "atr_period": _number(agents.get("atr_period")),
                "kronos_enabled": _bool(kronos.get("enabled")),
                "kronos_timeframes": _strings(kronos.get("timeframes")),
                "kronos_runs": _number(kronos.get("ensemble_runs")),
                "kronos_min_agreement": _number(kronos.get("min_agreement")),
                "news_filter_enabled": _bool(news.get("enabled")),
                "news_window_before_min": _number(news.get("window_before_min")),
                "news_window_after_min": _number(news.get("window_after_min")),
                "news_min_impact": _text(news.get("min_impact")),
            },
            "risk": {
                "risk_per_trade_pct": _number(risk.get("risk_percent_per_trade")),
                "max_leverage": _number(risk.get("max_notional_leverage_per_position")),
                "max_positions": _number(risk.get("max_positions")),
                "max_same_symbol": _number(risk.get("max_open_same_symbol")),
                "daily_loss_limit_pct": _number(risk.get("max_daily_loss_percent")),
                "max_drawdown_pct": _number(risk.get("max_equity_drawdown_percent")),
                "max_spread_points": _number(risk.get("max_spread_points")),
                "xauusd_max_spread_points": _number(spread_by_symbol.get("XAUUSD")),
                "trading_hours_utc": hours,
            },
            "management": {
                "stop_atr": _number(agents.get("atr_sl_mult")),
                "target_atr": _number(agents.get("atr_tp_mult")),
                "breakeven_atr": _number(risk.get("breakeven_atr")),
                "trailing_atr": _number(risk.get("trailing_atr")),
                "trailing_step_atr": _number(risk.get("trailing_step_atr")),
                "partial_close_enabled": _bool(risk.get("partial_close_enabled")),
                "partial_close_at_r": _number(risk.get("partial_close_at_r")),
                "partial_close_pct": _number(risk.get("partial_close_pct")),
                "time_stop_minutes": _number(risk.get("time_stop_minutes")),
                "dead_market_atr_ratio": _number(risk.get("dead_market_atr_ratio")),
                "same_symbol_cooldown_seconds": _number(
                    risk.get("min_gap_seconds_between_same_symbol_trades")),
            },
            "guards": {
                "ai_veto_enabled": ai.get("enabled") is True,
                "ai_veto_role": "reject-only",
                "v2_pipeline_enabled": strategies.get("live_enabled") is True,
                "ea_allow_live": ea.get("allow_live") is True,
                "require_llm_approval": trading.get("require_llm_approval") is True,
                "funded_trial_id": _text(risk.get("funded_validation_trial_id")),
            },
        }

    # ------------------------------------------------------------------ verdict
    @staticmethod
    def _verdict(evidence: dict, engines: dict) -> dict:
        if not evidence.get("available") or not engines.get("available"):
            reasons = []
            if not evidence.get("available"):
                reasons.append(evidence.get("reason") or "trial evidence unavailable")
            if not engines.get("available"):
                reasons.append(engines.get("reason") or "engine status unavailable")
            return {
                "code": "unknown",
                "label": "EVIDENCE UNAVAILABLE",
                "state": "unknown",
                "live": None,
                "detail": "; ".join(reasons) + ".",
            }

        live_promoted = int(engines.get("live_promoted") or 0)
        failed = int(evidence.get("failed") or 0)
        pending = int(evidence.get("pending") or 0)
        passed = int(evidence.get("passed") or 0)

        if live_promoted > 0:
            return {
                "code": "live_promoted",
                "label": "LIVE ENGINE REPORTED",
                "state": "live",
                "live": True,
                "detail": (f"{live_promoted} engine(s) report live=true. Treat this as an "
                           "unexpected live state and verify the promotion gate and "
                           "runner immediately."),
            }
        if passed > 0:
            return {
                "code": "validated_not_live",
                "label": "TRIAL PASSED - NOT LIVE",
                "state": "validated",
                "live": False,
                "detail": (f"{passed} pre-registered trial(s) record pass, but no engine is "
                           "live-promoted. Explicit promotion and operator sign-off are "
                           "still required."),
            }
        if failed > 0 and pending > 0:
            detail = (f"All evaluated pre-registered trials have failed after costs "
                      f"({failed} failed). {pending} pending trial remains locked and is "
                      "not evidence until its evaluation opens.")
        elif failed > 0:
            detail = f"All {failed} recorded pre-registered trials have failed after costs."
        elif pending > 0:
            detail = (f"No validated edge yet: {pending} pre-registered trial(s) are "
                      "recorded and still locked.")
        else:
            return {
                "code": "no_evidence",
                "label": "NO EVIDENCE YET",
                "state": "unknown",
                "live": False,
                "detail": "No pre-registered trial has been recorded.",
            }
        return {
            "code": "no_validated_edge",
            "label": "NO VALIDATED EDGE",
            "state": "none",
            "live": False,
            "detail": detail,
        }

    def status(self) -> dict:
        try:
            evidence = self._load_evidence()
            engines = self._load_engines()
            adaptation = self._load_adaptation()
            trial = self._trial.status()
            return {
                "available": True,
                "as_of_utc": datetime.fromtimestamp(
                    self._clock(), tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "verdict": self._verdict(evidence, engines),
                "evidence": evidence,
                "engines": engines,
                "adaptation": adaptation,
                "trial": trial,
            }
        except Exception as exc:                            # noqa: BLE001
            return {"available": False,
                    "reason": f"edge status unavailable: {exc}"}


__all__ = ["ADAPTATION_NOTE", "EdgeService", "SAFE_TRIAL_FIELDS"]
