"""Market, committee, learning and backtest read surfaces."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from api.auth import require_auth
from api.services import Services
from api.services.journal_adapter import journal_availability

router = APIRouter(dependencies=[Depends(require_auth)])


def _services(request: Request) -> Services:
    return request.app.state.services


@router.get("/market/quote")
def quote(request: Request, symbol: str = Query(..., min_length=1)) -> dict:
    return _services(request).market.quote(symbol)


@router.get("/market/candles")
def candles(request: Request, symbol: str = Query(..., min_length=1),
            timeframe: str = "M15", bars: int = Query(120, ge=1, le=1500)) -> dict:
    return _services(request).market.candles(symbol, timeframe=timeframe, bars=bars)


@router.get("/market/overview")
def market_overview(request: Request, symbol: str = Query(..., min_length=1),
                    timeframe: str = "M15") -> dict:
    return _services(request).market.overview(symbol, timeframe=timeframe)


@router.get("/committee")
def committee(request: Request) -> dict:
    services = _services(request)
    payload = services.committee.snapshot()
    try:
        rows = services.journal.decisions(limit=40)
    except Exception as exc:                            # noqa: BLE001
        payload["decisions"] = []
        payload["decisions_available"] = False
        payload["decisions_reason"] = f"decision journal unavailable: {exc}"
        return payload
    decisions = [{
        "ts": row.get("ts"),
        "symbol": row.get("symbol"),
        "action": row.get("action"),
        "direction": row.get("direction"),
        "volume": row.get("volume"),
        "reason": row.get("reason"),
        "executed": row.get("executed"),
    } for row in rows]
    payload["decisions"] = decisions
    available, reason = journal_availability(services.journal)
    payload["decisions_available"] = available
    if not available:
        payload["decisions_reason"] = reason or "the runner journal is not readable"
    elif not decisions:
        payload["decisions_reason"] = "no decision has been recorded in the journal"
    return payload


@router.get("/funnel")
def funnel(request: Request, hours: int = Query(24, ge=1, le=720),
           symbol: str | None = Query(None, min_length=1)) -> dict:
    """Real-data conversion funnel: signals → agents → Kronos → risk
    → execution → closed trades, with the recorded rejection reasons."""
    services = _services(request)
    service = services.funnel
    if service is None:                 # tests / older wiring: build on demand
        from api.services.funnel_service import FunnelService
        service = FunnelService(services.journal, services.mt5)
    return service.snapshot(hours=hours, symbol=symbol)


@router.get("/learning/summary")
def learning_summary(request: Request) -> dict:
    return _services(request).learning.summary()


@router.get("/learning/trades")
def learning_trades(request: Request, limit: int = Query(100, ge=1, le=1000)) -> dict:
    return _services(request).learning.trades(limit=limit)


@router.get("/learning/kronos-scorecard")
def kronos_scorecard(request: Request) -> dict:
    """Read-only forecast accuracy scorecard, per horizon and calibration."""
    services = _services(request)
    service = services.kronos_score
    if service is None:                 # tests / older wiring: build on demand
        from api.services.kronos_score_service import KronosScoreService
        service = KronosScoreService(services.settings.root)
    return service.snapshot()


@router.get("/trial/status")
def trial_status(request: Request) -> dict:
    """Operational coverage only for the pending pre-registered trial.

    Never returns trades, expectancy or P&L; interim results stay hidden until
    the pre-registered evaluation opens.
    """
    services = _services(request)
    service = services.trial
    if service is None:                 # tests / older wiring: build on demand
        from api.services.trial_service import TrialService
        service = TrialService(services.settings.root)
    return service.status()


@router.get("/edge/status")
def edge_status(request: Request) -> dict:
    """Read-only edge verdict, trial registry summary and adaptation settings.

    Never replays bars or exposes pending-trial trades, expectancy or P&L.
    """
    services = _services(request)
    service = getattr(services, "edge", None)
    if service is None:                 # tests / older wiring: build on demand
        from api.services.edge_service import EdgeService
        config_loader = getattr(services.config, "raw", None)
        service = EdgeService(services.settings.root,
                              config_loader=config_loader)
    return service.status()


@router.get("/math/diagnostics")
def math_diagnostics(request: Request,
                     dataset: str | None = Query(None)) -> dict:
    """Read-only descriptive statistics over allow-listed spent caches.

    Never reads `trial1`, replays trades, or treats the result as edge
    evidence.  Unsupported or trial datasets are rejected with 422.
    """
    services = _services(request)
    service = getattr(services, "math", None)
    if service is None:                 # tests / older wiring: build on demand
        from api.services.math_service import MathDiagnosticsService
        service = MathDiagnosticsService(services.settings.root)
    return service.diagnostics(dataset)


@router.get("/backtests")
def backtests(request: Request) -> dict:
    return _services(request).backtests.list()


@router.get("/backtests/{job_id}")
def backtest_job(job_id: str, request: Request) -> dict:
    return {"job": _services(request).backtests.get(job_id)}


@router.get("/backtests/{job_id}/report")
def backtest_report(job_id: str, request: Request) -> dict:
    return _services(request).backtests.report(job_id)
