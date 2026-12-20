"""Public system routes plus authenticated overview and logs."""
from __future__ import annotations

import json
import platform
import sys
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from api.auth import auth_enabled, require_auth, token_matches
from api.errors import APIError
from api.services import Services, config_shape_errors
from api.services.overview import build_overview

router = APIRouter()


class LoginRequest(BaseModel):
    token: str = ""


def _services(request: Request) -> Services:
    return request.app.state.services


def _config_health(path: Path) -> dict:
    if not path.exists():
        return {"ok": False, "path": str(path), "detail": "missing"}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "path": str(path), "detail": f"unreadable: {exc}"}
    try:
        config = json.loads(raw)
    except ValueError as exc:
        return {"ok": False, "path": str(path), "detail": f"invalid JSON: {exc}"}
    errors = config_shape_errors(config)
    if errors:
        return {"ok": False, "path": str(path),
                "detail": "invalid shape: " + "; ".join(errors)}
    return {"ok": True, "path": str(path)}


@router.get("/health")
def health(request: Request) -> dict:
    services = _services(request)
    checks: dict[str, dict] = {}

    try:
        checks["database"] = {"ok": bool(services.store.ping())}
    except Exception as exc:                            # noqa: BLE001
        checks["database"] = {"ok": False, "detail": str(exc)}

    try:
        mt5_health = services.mt5.health()
        if not isinstance(mt5_health, dict):
            mt5_health = {"ok": bool(mt5_health)}
        checks["mt5"] = mt5_health
    except Exception as exc:                            # noqa: BLE001
        checks["mt5"] = {"ok": False, "detail": str(exc)}

    try:
        checks["bridge"] = services.bridge_check()
    except Exception as exc:                            # noqa: BLE001
        checks["bridge"] = {"listening": False, "detail": str(exc)}

    try:
        runner = services.runner.status()
        checks["runner"] = {"ok": runner.get("available") is not False, **runner}
    except Exception as exc:                            # noqa: BLE001
        checks["runner"] = {"ok": False, "detail": str(exc)}

    auth_required = auth_enabled(services.settings)
    checks["token"] = {
        "ok": bool(services.settings.dashboard_token) if auth_required else True,
        "required": auth_required,
    }
    checks["config"] = _config_health(services.settings.config_path)

    degraded = (
        not checks["database"].get("ok")
        or not checks["mt5"].get("ok")
        or not checks["bridge"].get("listening")
        or not checks["token"].get("ok")
        or not checks["runner"].get("ok")
        or not checks["config"].get("ok")
    )
    return {
        "status": "degraded" if degraded else "ok",
        "ts": services.clock(),
        "uptime_seconds": max(0.0, services.clock() - services.started_at),
        "checks": checks,
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request) -> dict:
    services = _services(request)
    if not auth_enabled(services.settings):
        return {"ok": True, "token_type": "none", "scope": "local",
                "auth_required": False}
    if not token_matches(services.settings.dashboard_token, payload.token.strip()):
        raise APIError(401, "unauthorized", "the dashboard token is not valid")
    return {"ok": True, "token_type": "bearer", "scope": "local",
            "auth_required": True}


@router.get("/auth/me", dependencies=[Depends(require_auth)])
def me(request: Request) -> dict:
    services = _services(request)
    return {
        "authenticated": True,
        "auth_required": auth_enabled(services.settings),
        "scope": "local",
        "mode": services.runner.status().get("mode"),
        "token_file": str(services.settings.token_file),
    }


@router.get("/overview", dependencies=[Depends(require_auth)])
def overview(request: Request) -> dict:
    return build_overview(_services(request))


@router.get("/system/info", dependencies=[Depends(require_auth)])
def system_info(request: Request) -> dict:
    services = _services(request)
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "auth_required": auth_enabled(services.settings),
        "root": str(services.settings.root),
        "config_path": str(services.settings.config_path),
        "database": str(services.settings.db_path),
        "token_file": str(services.settings.token_file),
        "bridge": {"host": services.settings.bridge_host,
                   "port": services.settings.bridge_port},
        "ws_interval": services.settings.ws_interval,
        "static_dir": str(services.settings.static_dir) if services.settings.static_dir else None,
        "time": time.time(),
    }


@router.get("/ai", dependencies=[Depends(require_auth)])
def ai_status(request: Request) -> dict:
    """Read-only status of the reject-only AI veto."""
    service = _services(request).ai
    if service is None:
        raise APIError(503, "ai_unavailable", "AI status is not configured")
    return {"ai": service.status()}


@router.get("/system/logs", dependencies=[Depends(require_auth)])
def system_logs(request: Request, lines: int = Query(80, ge=1, le=500)) -> dict:
    services = _services(request)
    files = []
    for raw_path in services.settings.log_paths:
        path = Path(raw_path)
        entry = {
            "path": str(path),
            "name": path.name,
            "available": False,
            "lines": [],
        }
        if path.exists():
            try:
                stat = path.stat()
                with open(path, "r", encoding="utf-8",
                          errors="replace") as handle:
                    # Read only the tail, never the whole file into memory.
                    entry["lines"] = [
                        line.rstrip("\r\n")
                        for line in deque(handle, maxlen=lines)
                    ]
                entry["available"] = True
                entry["size_bytes"] = int(stat.st_size)
                entry["modified"] = float(stat.st_mtime)
            except OSError as exc:
                entry["available"] = False
                entry["reason"] = str(exc)
        files.append(entry)
    return {"files": files, "requested_lines": lines}
