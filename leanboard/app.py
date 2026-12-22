"""Flask app for the read-only Lean Ledger observatory.

Only GET routes exist.  The app binds to loopback by default in ``__main__``
and never exposes config secrets: board and symbol payloads are built from
whitelisted fields in ``leanboard.data``.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request, send_from_directory

from leanboard.data import build_board, build_symbol_view

log = logging.getLogger("leanboard")

STATIC_DIR = Path(__file__).resolve().parent / "static"

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)


class _TTLCache:
    def __init__(self, ttl: float):
        self.ttl = max(0.0, float(ttl))
        self._lock = threading.Lock()
        self._values: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any:
        if self.ttl <= 0:
            return None
        with self._lock:
            item = self._values.get(key)
            if not item:
                return None
            stamp, value = item
            if time.monotonic() - stamp > self.ttl:
                self._values.pop(key, None)
                return None
            return value

    def put(self, key: str, value: Any) -> Any:
        if self.ttl > 0:
            with self._lock:
                self._values[key] = (time.monotonic(), value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._values.clear()


def _configured_symbols(services: Any) -> list[str]:
    try:
        cfg = services.config.raw()
    except Exception:  # noqa: BLE001
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    trading = cfg.get("trading") if isinstance(cfg.get("trading"), dict) else {}
    raw = trading.get("symbols")
    if isinstance(raw, list):
        symbols = [str(s).strip().upper() for s in raw if str(s).strip()]
    else:
        symbols = []
    if not symbols:
        single = str(trading.get("symbol") or "XAUUSD").strip().upper()
        symbols = [single] if single else ["XAUUSD"]
    return list(dict.fromkeys(symbols))


def create_app(
    *,
    services: Any = None,
    settings: Any = None,
    cache_seconds: float = 3.0,
) -> Flask:
    """Create the read-only dashboard app.

    ``services`` can be injected for tests; otherwise the same service
    container as the rest of the project is built from ``settings``.
    """
    if services is None:
        from api.factory import build_services
        from api.services import ApiSettings

        settings = settings or ApiSettings.load()
        services = build_services(settings)

    app = Flask(
        __name__,
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )
    app.json.sort_keys = False
    app.config["LEANBOARD_SERVICES"] = services

    board_cache = _TTLCache(cache_seconds)
    views_cache = _TTLCache(cache_seconds)
    caches: dict[str, _TTLCache] = {
        "board": board_cache,
        "views": views_cache,
    }

    def cached(name: str, key: str, builder) -> Any:
        store = caches[name]
        hit = store.get(key)
        if hit is not None:
            return hit
        value = builder()
        return store.put(key, value)

    @app.after_request
    def _headers(response):
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        return response

    @app.get("/")
    def index():
        return send_from_directory(STATIC_DIR, "index.html", mimetype="text/html")

    @app.get("/favicon.svg")
    def favicon():
        return send_from_directory(STATIC_DIR, "favicon.svg", mimetype="image/svg+xml")

    @app.get("/api/health")
    def api_health():
        return jsonify({
            "ok": True,
            "service": "lean-ledger",
            "read_only": True,
            "live_enabled": False,
            "ts": time.time(),
        })

    @app.get("/api/board")
    def api_board():
        try:
            payload = cached(
                "board", "board",
                lambda: build_board(services),
            )
            return jsonify(payload)
        except Exception:  # noqa: BLE001
            log.exception("board build failed")
            return jsonify({
                "ok": False,
                "error": "board_unavailable",
                "message": "the Lean Ledger could not assemble a board snapshot",
            }), 503

    @app.get("/api/voices/<symbol>")
    def api_voices(symbol: str):
        wanted = str(symbol or "").strip().upper()
        allowed = _configured_symbols(services)
        if wanted not in allowed:
            return jsonify({
                "ok": False,
                "error": "unknown_symbol",
                "message": f"{wanted or 'symbol'} is not configured on this branch",
                "allowed": allowed,
            }), 404
        try:
            payload = cached(
                "views", wanted,
                lambda: build_symbol_view(services, wanted),
            )
            return jsonify(payload)
        except Exception:  # noqa: BLE001
            log.exception("voices build failed for %s", wanted)
            return jsonify({
                "ok": False,
                "available": False,
                "symbol": wanted,
                "error": "voices_unavailable",
                "message": "the five-voice snapshot could not be computed",
            }), 503

    @app.errorhandler(404)
    def _not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify({
                "ok": False,
                "error": "not_found",
                "read_only": True,
            }), 404
        return send_from_directory(STATIC_DIR, "index.html", mimetype="text/html"), 404

    @app.errorhandler(405)
    def _not_allowed(_error):
        return jsonify({
            "ok": False,
            "error": "read_only",
            "message": "this dashboard exposes GET routes only; there is no trade or live control",
            "method": request.method,
        }), 405

    # Expose the cache clear hook for tests/ops without leaking services publicly.
    app.extensions["leanboard_cache_reset"] = lambda: (
        board_cache.clear(), views_cache.clear()
    )
    return app


__all__ = ["create_app", "STATIC_DIR"]
