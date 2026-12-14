"""The live V2 decision pipeline.

One closed-bar call produces at most one decision:

    engines -> arbiter -> AI veto -> plan -> governor -> PipelineDecision

The legacy quant path is untouched; the runner only calls this module when
``strategies.live_enabled`` is explicitly true and at least one engine has
passed promotion.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Iterable

from core.ai_veto import AIVeto, AIVetoResult
from core.models import Consensus, Signal, TradePlan
from core.risk_governor import GovernorDecision, RiskGovernor
from strategies.arbiter import ArbitrationResult, StrategyArbiter
from strategies.base import StrategyContext, StrategySignal
from strategies.promotion import approved_engines

log = logging.getLogger("pipeline")

_SESSION_CODE = {"asia": 0, "london": 1, "overlap": 2, "newyork": 3}
_REGIME_CODE = {"": 0, "range": 0, "trend": 1, "breakout": 2,
                "momentum": 3, "smc": 4}


def _num(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


@dataclass
class PipelineDecision:
    action: str = "flat"              # "trade" | "flat"
    signal: StrategySignal | None = None
    plan: TradePlan | None = None
    arbitration: ArbitrationResult | None = None
    ai: AIVetoResult | None = None
    governor: GovernorDecision | None = None
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "signal": None if self.signal is None else {
                "strategy": self.signal.strategy,
                "setup_id": self.signal.setup_id,
                "direction": self.signal.direction,
                "entry": self.signal.entry,
                "stop": self.signal.stop,
                "target": self.signal.target,
                "rr": self.signal.rr,
                "confidence": self.signal.confidence,
                "regime": self.signal.regime,
                "session": self.signal.session,
            },
            "plan": None if self.plan is None else {
                "volume": self.plan.volume,
                "sl": self.plan.sl,
                "tp": self.plan.tp,
                "reason": self.plan.reason,
            },
            "ai": None if self.ai is None else self.ai.as_dict(),
            "governor": None if self.governor is None else self.governor.as_dict(),
            "reasons": list(self.reasons),
            "rejected": (0 if self.arbitration is None
                         else len(self.arbitration.rejected)),
        }


class StrategyPipeline:
    def __init__(self, cfg: dict, *,
                 strategies: dict,
                 arbiter: StrategyArbiter,
                 risk,
                 governor: RiskGovernor,
                 ai_veto: AIVeto | None = None,
                 approved: Iterable[str] | None = None,
                 status_path: str | None = None,
                 current_digest: str | None = None):
        self.cfg = cfg or {}
        self.strategies = dict(strategies or {})
        self.arbiter = arbiter
        self.risk = risk
        self.governor = governor
        self.ai = ai_veto
        if approved is None:
            approved = approved_engines(
                self.cfg, status_path, current_digest=current_digest)
        self.approved = {str(name) for name in (approved or ())}
        self._last_entries: dict[str, float] = {}
        self.last_decision: PipelineDecision | None = None

    # ------------------------------------------------------------------ decide
    def decide(self, ctx: StrategyContext, *, account, positions: Iterable,
               quote, atr: float, info: dict,
               contract_sizes: dict[str, float] | None = None,
               open_setup_ids: Iterable[str] | None = None,
               now: float | None = None) -> PipelineDecision:
        now = ctx.bar_time if now is None else float(now)
        positions = list(positions or [])
        signals: list[StrategySignal] = []
        reasons: list[str] = []
        for name in sorted(self.approved):
            strategy = self.strategies.get(name)
            if strategy is None or not getattr(strategy, "enabled", True):
                reasons.append(f"{name}: not built/enabled")
                continue
            try:
                proposals = strategy.evaluate(ctx) or []
            except Exception as exc:                 # noqa: BLE001
                reasons.append(f"{name}: evaluation error ({exc})")
                log.warning("strategy %s failed on %s: %s", name,
                            ctx.symbol, exc)
                continue
            signals.extend(proposals)

        if not signals:
            return self._flat(None, None, None, None,
                              reasons + [f"no proposals from "
                                         f"{sorted(self.approved) or 'no approved engines'}"])

        open_ids = {str(row.get("setup_id")) for row in self.governor_setups(
            positions) if row.get("setup_id")}
        open_ids.update(str(x) for x in (open_setup_ids or ()) if x)
        result = self.arbiter.arbitrate(
            signals, now, allowed_engines=self.approved,
            open_setup_ids=open_ids, last_entries=self._last_entries,
            max_signals=1)
        if not result.selected:
            why = [f"{r.signal.strategy}: {r.reason}" for r in result.rejected[:6]]
            return self._flat(None, result, None, None,
                              reasons + (why or ["arbiter selected nothing"]))

        signal = result.selected[0]
        entry = _num(getattr(quote, "ask", 0.0)) if signal.direction > 0 \
            else _num(getattr(quote, "bid", 0.0))
        if entry <= 0:
            entry = signal.entry
        if not self._stop_valid(signal, entry):
            return self._flat(signal, result, None, None,
                              reasons + ["live entry is outside the planned "
                                         "stop/target"])

        ai_result = None
        if self.ai is not None:
            ai_result = self.ai.evaluate(self._features(ctx, signal, atr, quote,
                                                        info))
            if not ai_result.allowed:
                return self._flat(signal, result, ai_result, None,
                                  reasons + [f"AI veto: {ai_result.reason}"])

        side = 1 if signal.direction > 0 else -1
        market_ctx = SimpleNamespace(
            symbol=ctx.symbol, bid=_num(getattr(quote, "bid", 0.0)),
            ask=_num(getattr(quote, "ask", 0.0)),
            spread_points=_num(getattr(quote, "spread_points", 0.0)),
            point=_num(info.get("point"), ctx.point), digits=ctx.digits)
        stop_distance = abs(entry - signal.stop)
        volume = self.risk.size_position(
            market_ctx, info, _num(getattr(account, "equity", 0.0)),
            atr, sl_distance=stop_distance, entry=entry, side=side,
            free_margin=_num(getattr(account, "free_margin", 0.0)))
        if volume <= 0:
            return self._flat(signal, result, ai_result, None,
                              reasons + ["risk sizing returned zero volume"])

        if hasattr(self.risk, "risk_amount"):
            risk_amount = _num(self.risk.risk_amount(
                ctx.symbol, side, volume, entry, signal.stop, info=info))
        else:
            risk_amount = stop_distance * volume * _num(
                info.get("trade_contract_size"), 1.0)

        contract_size = _num(info.get("trade_contract_size"), 1.0) or 1.0
        sizes = {str(k).upper(): _num(v) for k, v in
                 dict(contract_sizes or {}).items()}
        sizes.setdefault(ctx.symbol.upper(), contract_size)
        new_notional = volume * contract_size * entry
        open_notional = 0.0
        for position in positions:
            symbol = str(getattr(position, "symbol", "") or "").upper()
            price = _num(getattr(position, "price_open",
                                 getattr(position, "price_current", 0.0)))
            open_notional += (_num(getattr(position, "volume", 0.0)) * price
                              * sizes.get(symbol, 1.0))

        governor = self.governor.evaluate(
            account=account, positions=positions,
            plan=_plan_stub(signal, volume, entry), quote=quote, atr=atr,
            entry_price=entry, risk_amount=risk_amount,
            open_notional_usd=open_notional, new_notional_usd=new_notional,
            signal_entry=signal.entry, open_setup_ids=open_ids, now=now)
        if not governor.approved:
            return self._flat(signal, result, ai_result, governor,
                              reasons + list(governor.reasons))
        if governor.scale < 1.0:
            volume = self.risk.round_volume(volume * governor.scale, info)
            if volume <= 0:
                return self._flat(signal, result, ai_result, governor,
                                  reasons + ["scaled volume fell below the "
                                             "broker minimum"])

        plan = self._plan(signal, volume, entry, ctx, ai_result)
        decision = PipelineDecision(
            action="trade", signal=signal, plan=plan, arbitration=result,
            ai=ai_result, governor=governor,
            reasons=reasons + ([] if governor.scale >= 1.0 else
                               [f"size scaled to {governor.scale:.2f}"]))
        self.last_decision = decision
        return decision

    def note_entry(self, signal: StrategySignal, when: float) -> None:
        """Record a confirmed entry for cooldowns and the governor."""
        key = f"{signal.strategy}|{signal.symbol}"
        self._last_entries[key] = float(when)
        self.governor.note_entry(signal.symbol, signal.setup_id, now=when)

    # ------------------------------------------------------------------ helpers
    def governor_setups(self, positions: Iterable) -> list[dict]:
        """Open setup attribution, if the journal/positions expose it."""
        out = []
        for position in positions:
            setup = getattr(position, "setup_id", None)
            if setup:
                out.append({"setup_id": str(setup)})
        return out

    @staticmethod
    def _stop_valid(signal: StrategySignal, entry: float) -> bool:
        if entry <= 0:
            return False
        if signal.direction > 0:
            return signal.stop < entry < signal.target
        return signal.target < entry < signal.stop

    def _features(self, ctx: StrategyContext, signal: StrategySignal,
                  atr: float, quote, info: dict) -> dict:
        row = {}
        try:
            row.update({str(k): v for k, v in ctx.row.to_dict().items()})
        except Exception:                            # noqa: BLE001
            pass
        atr_series = ctx.frame["atr"].tail(96) if "atr" in ctx.frame else None
        baseline = 0.0
        if atr_series is not None and len(atr_series):
            try:
                baseline = float(atr_series.median())
            except Exception:                        # noqa: BLE001
                baseline = 0.0
        point = _num(info.get("point"), ctx.point) or ctx.point
        spread_points = _num(getattr(quote, "spread_points", 0.0))
        session = str(getattr(signal, "session", "") or "")
        row.update({
            "atr": atr,
            "atr_ratio": atr / baseline if baseline > 0 else 0.0,
            "spread_atr": (spread_points * point / atr) if atr > 0 else 0.0,
            "spread_points": spread_points,
            "rr": signal.rr,
            "confidence": signal.confidence,
            "direction": signal.direction,
            "setup_risk": abs(signal.entry - signal.stop),
            "session_code": _SESSION_CODE.get(session.lower(), 0),
            "regime_code": _REGIME_CODE.get(str(signal.regime).lower(), 0),
            "bar_time": signal.bar_time,
        })
        return row

    def _plan(self, signal: StrategySignal, volume: float, entry: float,
              ctx: StrategyContext, ai: AIVetoResult | None) -> TradePlan:
        consensus = Consensus(
            direction=signal.direction,
            strength=signal.confidence * signal.direction,
            confidence=signal.confidence,
            signals=[Signal(signal.strategy, signal.direction, 1.0,
                            signal.confidence,
                            "; ".join(signal.evidence) or "strategy signal")])
        return TradePlan(
            symbol=signal.symbol, action="buy" if signal.direction > 0 else "sell",
            direction=signal.direction, volume=volume, sl=signal.stop,
            tp=signal.target, atr=ctx.atr, entry_hint=entry,
            consensus=consensus,
            reason=(f"{signal.strategy} {signal.setup_id}: "
                    f"conf {signal.confidence:.2f}, rr {signal.rr:.2f}"
                    + (f", AI p={ai.probability:.2f}" if ai and
                       ai.probability is not None else "")),
            strategy=signal.strategy, setup_id=signal.setup_id,
            regime=signal.regime, session=signal.session,
            ai_confidence=ai.probability if ai else None,
            ai_verdict=("allow" if ai and ai.allowed else
                        "reject" if ai else ""),
            ai_reason=ai.reason if ai else "")

    def _flat(self, signal, arbitration, ai, governor,
              reasons: list[str]) -> PipelineDecision:
        decision = PipelineDecision(
            action="flat", signal=signal, plan=None,
            arbitration=arbitration, ai=ai, governor=governor,
            reasons=[str(reason) for reason in reasons if reason])
        self.last_decision = decision
        return decision


def _plan_stub(signal: StrategySignal, volume: float, entry: float) -> TradePlan:
    """Minimal plan for the governor before the final plan is built."""
    return TradePlan(
        symbol=signal.symbol, action="buy" if signal.direction > 0 else "sell",
        direction=signal.direction, volume=volume, sl=signal.stop,
        tp=signal.target, entry_hint=entry, setup_id=signal.setup_id)


__all__ = ["PipelineDecision", "StrategyPipeline"]
