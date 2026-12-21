"""Dashboard API foundation: auth, safety rules, redaction, WS and audit."""
from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.errors import APIError
from api.repository import DashboardStore
from api.services import ApiSettings, Services
from api.services.settings_service import SettingsService


class FakeMT5:
    def __init__(self):
        self.closed = 0
        self.close_calls = 0

    def health(self):
        return {"ok": True, "detail": "fake terminal"}

    def account(self):
        return {
            "login": 5057915388,
            "balance": 100149.78,
            "equity": 100149.78,
            "margin": 0.0,
            "free_margin": 100149.78,
            "margin_level": 0.0,
            "profit": 0.0,
            "currency": "USD",
        }

    def positions(self, symbol=None, magic=None):
        return [
            {"ticket": 11, "symbol": "XAUUSD", "type": 0, "volume": 0.10,
             "price_open": 3850.0, "sl": 3840.0, "tp": 3870.0,
             "profit": 12.5, "magic": 260101},
            {"ticket": 12, "symbol": "EURUSD", "type": 1, "volume": 0.20,
             "price_open": 1.10, "sl": 1.11, "tp": 1.08,
             "profit": -3.0, "magic": 260101},
        ]

    def orders(self, symbol=None, magic=None):
        return [{"ticket": 21, "symbol": "XAUUSD", "type": 2,
                 "volume_current": 0.10, "price_open": 3845.0}]

    def quote(self, symbol):
        return {"symbol": symbol, "bid": 3859.9, "ask": 3860.0,
                "digits": 2, "point": 0.01, "spread_points": 10.0,
                "time": 1794500000.0}

    def candles(self, symbol, timeframe="M15", bars=96):
        return [{"time": 1794500000.0 - i * 900, "open": 3850.0 + i,
                 "high": 3852.0 + i, "low": 3849.0 + i,
                 "close": 3851.0 + i, "tick_volume": 100.0}
                for i in range(min(bars, 5))]

    def close_all(self, magic=None):
        self.close_calls += 1
        return 2


class FakeJournal:
    def decisions(self, limit=100, symbol=None, since=None):
        rows = [
            {"ts": 1794490000.0, "symbol": "XAUUSD", "action": "buy",
             "direction": 1, "volume": 0.1, "reason": "consensus",
             "executed": 1},
            {"ts": 1794480000.0, "symbol": "EURUSD", "action": "none",
             "direction": 0, "volume": 0.0, "reason": "no consensus",
             "executed": 0},
        ]
        if symbol:
            rows = [r for r in rows if r["symbol"] == symbol]
        return rows[:limit]

    def events(self, limit=100, kind=None, symbol=None):
        rows = [{"ts": 1794490001.0, "kind": "ORDER_FILLED",
                 "symbol": "XAUUSD", "detail": "filled", "retcode": 10009}]
        if kind:
            rows = [r for r in rows if r["kind"] == kind]
        if symbol:
            rows = [r for r in rows if r["symbol"] == symbol]
        return rows[:limit]

    def equity(self, limit=500):
        return [{"ts": 1794480000.0 + i * 60, "equity": 100000.0 + i,
                 "balance": 100000.0, "margin": 0.0, "floating": float(i)}
                for i in range(min(limit, 5))]

    def guardian(self):
        return {"day": "2026-11-13", "day_start_equity": 100149.78,
                "halted_day": None, "halt_reason": "", "halted_at": None,
                "updated": 1794490000.0}

    def fills(self, limit=100, symbol=None):
        rows = [
            {"ts": 1794490002.5, "symbol": "XAUUSD", "side": "buy",
             "volume": 0.1, "requested_price": 3850.0,
             "filled_price": 3850.5, "spread_points": 15.0,
             "slippage_points": 5.0, "latency_ms": 184.2,
             "retcode": 10009, "status": "filled"},
            {"ts": 1794490002.0, "symbol": "EURUSD", "side": "sell",
             "volume": 0.2, "requested_price": 1.0864,
             "filled_price": 1.0865, "spread_points": 2.0,
             "slippage_points": 1.0, "latency_ms": 96.0,
             "retcode": 10009, "status": "filled"},
        ]
        if symbol:
            rows = [r for r in rows if r["symbol"] == symbol]
        return rows[:limit]

    def stats(self):
        return {"decisions": 107, "executed": 7, "filled_orders": 7,
                "fill_requests": 2, "filled_fills": 2,
                "avg_slippage_points": 3.0, "p90_slippage_points": 5.0,
                "avg_latency_ms": 140.1}

    def trades(self, limit=100, status=None):
        rows = [
            {"id": 1, "position_id": 11, "symbol": "XAUUSD", "side": "buy",
             "volume": 0.10, "entry_price": 3850.0, "exit_price": 3860.0,
             "sl": 3840.0, "tp": 3870.0, "strategy": "smc",
             "setup_id": "setup-1", "status": "closed", "net_pnl": 100.0,
             "r_multiple": 1.0, "exit_reason": "target"},
            {"id": 2, "position_id": 12, "symbol": "EURUSD", "side": "sell",
             "volume": 0.20, "entry_price": 1.10, "exit_price": None,
             "sl": 1.11, "tp": 1.08, "strategy": "legacy",
             "setup_id": "", "status": "open", "net_pnl": None,
             "r_multiple": None, "exit_reason": ""},
        ]
        if status:
            rows = [r for r in rows if r["status"] == status]
        return rows[:limit]

    def open_trades(self):
        return self.trades(status="open")

    def trade_stats(self):
        return {"available": True, "total": 2, "open": 1, "closed": 1,
                "wins": 1, "losses": 0, "win_rate": 100.0,
                "expectancy_r": 1.0, "net_pnl": 100.0}


class FakeRunner:
    def __init__(self):
        self.mode = "stopped"
        self.pid = None
        self.started = 0
        self.stopped = 0
        self.config_path = None

    def status(self):
        return {"mode": self.mode, "pid": self.pid,
                "started": None, "stale": False}

    def start(self, config_path=None):
        self.started += 1
        self.config_path = config_path
        self.mode = "dry-run"
        self.pid = 4242
        return self.status()

    def stop(self):
        self.stopped += 1
        self.mode = "stopped"
        self.pid = None
        return self.status()


class FakeCommittee:
    def snapshot(self):
        return {"available": True, "stale": False, "age_seconds": 12,
                "mode": "LIVE", "symbols": {}}


class FakeMarket:
    def quote(self, symbol):
        return {"symbol": symbol, "bid": 3859.9, "ask": 3860.0,
                "digits": 2, "point": 0.01, "spread_points": 10.0,
                "time": 1794500000.0}

    def overview(self, symbol, timeframe="M15"):
        return {"symbol": symbol, "timeframe": timeframe,
                "quote": {"bid": 1.0, "ask": 1.1},
                "kronos": {"available": False, "reason": "no forecast"},
                "session": "london"}


class FakeStrategies:
    def list(self):
        return {"strategies": [{"name": "trend", "enabled": True,
                                "research_only": True}],
                "research_only": True, "live_path": "legacy"}

    def update(self, name, enabled=None, params=None):
        return {"name": name, "enabled": enabled, "params": params or {}}

    def signals(self, symbol=None, timeframe="M15", bars=400):
        return {"available": True, "symbol": symbol or "XAUUSD",
                "timeframe": timeframe, "bars": bars - 1,
                "closed_bars_only": True, "proposals": [], "selected": [],
                "rejections": {}, "engines": [], "research_only": True}

    def replay(self, symbol=None, timeframe="M15", bars=1500):
        return {"available": True, "symbol": symbol or "XAUUSD",
                "timeframe": timeframe, "bars": bars - 1,
                "closed_bars_only": True, "combined": {"trades": 0},
                "trades": [], "research_only": True,
                "validation": {"walkforward_passed": False}}


class FakeLearning:
    def summary(self):
        return {"available": False, "reason": "no closed-trade store"}

    def trades(self, limit=100):
        return {"trades": [], "available": False,
                "reason": "no closed-trade store"}


class FakeTrial:
    def status(self):
        return {
            "available": True,
            "source": "scripts.legacy_london_tp4 status",
            "trial_id": "trial-1",
            "registered": True,
            "decision": "pending",
            "source_digest_matches": True,
            "evaluation_open": False,
            "fresh_bars": 3,
        }


class FakeKronosScore:
    def snapshot(self):
        return {
            "available": True,
            "source": "state/kronos_score.json",
            "has_data": True,
            "updated": 1797493041.0,
            "graded": 2,
            "hits": 1,
            "hit_rate": 0.5,
            "recent_hit_rate": 0.5,
            "recent_graded": 2,
            "avg_realized_pct": 0.1,
            "avg_error_pct": 0.2,
            "pending": 1,
            "by_tf": {},
            "by_horizon": {
                "1": {"graded": 2, "hits": 1, "hit_rate": 0.5,
                      "avg_realized_pct": 0.1, "avg_error_pct": 0.2},
            },
            "calibration": {"n": 0, "brier": None, "ece": None,
                            "base_rate": None, "bins": []},
            "calibration_by_horizon": {},
            "agreement_split": None,
            "recent": [],
        }


class FakeBacktests:
    def __init__(self):
        self.started = []

    def list(self):
        return {"jobs": [], "artifacts": [], "available": True,
                "queue": {"queued": 0, "running": 0, "cap": 5},
                "note": "walk-forward treats the strategy rules as fixed"}

    def start(self, params, actor="local"):
        self.started.append({"params": params, "actor": actor})
        return {"id": "bt-test1234", "status": "queued",
                "params": params, "pid": None}

    def get(self, job_id):
        if job_id != "bt-test1234":
            raise APIError(404, "job_not_found", f"no backtest job {job_id!r}")
        return {"id": job_id, "status": "done", "artifact": {"name": "x.json"},
                "log_tail": "ok"}

    def report(self, job_id):
        if job_id != "bt-test1234":
            raise APIError(404, "job_not_found", f"no backtest job {job_id!r}")
        return {"passed": False, "gates": []}


@pytest.fixture()
def config_dict():
    return {
        "mt5": {"login": 5057915388, "password": "super-secret",
                "server": "MetaQuotes-Demo", "terminal_path": "",
                "timeout_ms": 60000, "deviation_points": 20},
        "trading": {"symbols": ["XAUUSD", "EURUSD"], "symbol": "XAUUSD",
                    "timeframe": "M15", "magic": 260101, "bars_history": 300,
                    "poll_seconds": 15, "close_on_opposite": True,
                    "comment": "TradingAgents"},
        "agents": {"ema_fast": 12, "ema_slow": 34, "rsi_period": 14,
                   "rsi_overbought": 70, "rsi_oversold": 30, "atr_period": 14,
                   "atr_sl_mult": 1.5, "atr_tp_mult": 3.0,
                   "weight_trend": 1.1, "weight_momentum": 0.9,
                   "weight_reversion": 0.4, "weight_breakout": 1.0,
                   "weight_pullback": 0.6, "breakout_lookback": 24,
                   "weight_kronos": 1.1, "consensus_threshold": 0.3},
        "kronos": {"enabled": True, "ensemble_runs": 3, "timeframes": ["H1"],
                   "lookback": 384, "pred_len": 16, "min_agreement": 0.6,
                   "max_context": 512},
        "news": {"enabled": True},
        "telegram": {"enabled": False, "bot_token": "telegram-secret",
                     "chat_id": 0},
        "risk": {"risk_percent_per_trade": 0.5, "fixed_lot": 0.0,
                 "max_notional_leverage_per_position": 2.5, "max_positions": 2,
                 "max_open_same_symbol": 1, "max_daily_loss_percent": 3.0,
                 "max_equity_drawdown_percent": 15.0, "max_spread_points": 40,
                 "max_spread_points_by_symbol": {"XAUUSD": 80},
                 "breakeven_atr": 1.0, "trailing_atr": 1.0,
                 "trailing_step_atr": 0.25, "partial_close_enabled": True,
                 "partial_close_at_r": 1.0, "partial_close_pct": 50,
                 "time_stop_minutes": 0, "dead_market_atr_ratio": 0.62,
                 "trading_hours_utc": [0, 24],
                 "min_gap_seconds_between_same_symbol_trades": 300},
        "llm": {"enabled": True, "gemini_model": "gemini-3.5-flash",
                "api_key": "gemini-secret", "api_key_file": "",
                "min_seconds_between_reviews": 20, "timeout_seconds": 40},
        "strategies": {"enabled": True, "engines": {}},
        "ea": {"enabled": False, "host": "127.0.0.1", "port": 8765,
               "token_file": "state/ea_token.txt", "allow_live": False},
        "logging": {"db_file": "state/agents.sqlite",
                    "log_file": "state/agents.log"},
    }


@pytest.fixture()
def services(tmp_path, config_dict):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config_dict, indent=2), encoding="utf-8")
    static_dir = tmp_path / "dist"
    (static_dir / "assets").mkdir(parents=True)
    (static_dir / "index.html").write_text(
        "<!doctype html><html><head><title>test console</title></head>"
        "<body><div id=root></div></body></html>", encoding="utf-8")
    settings = ApiSettings(
        root=tmp_path,
        config_path=config_path,
        db_path=tmp_path / "state" / "dashboard.sqlite",
        token_file=tmp_path / "state" / "dashboard_token.txt",
        dashboard_token="test-token-123",
        bridge_host="127.0.0.1",
        bridge_port=8765,
        log_paths=(tmp_path / "run.log",),
        static_dir=static_dir,
        ws_interval=0.05,
    )
    store = DashboardStore(settings.db_path)
    mt5 = FakeMT5()
    journal = FakeJournal()
    runner = FakeRunner()
    settings_service = SettingsService(settings, store)
    risk = __import__("api.services.risk_service", fromlist=["RiskService"]).RiskService(
        settings, store, mt5, journal, runner, settings_service)
    services = Services(
        settings=settings,
        store=store,
        mt5=mt5,
        journal=journal,
        runner=runner,
        risk=risk,
        config=settings_service,
        market=FakeMarket(),
        strategies=FakeStrategies(),
        committee=FakeCommittee(),
        learning=FakeLearning(),
        backtests=FakeBacktests(),
        bridge_check=lambda: {"listening": True, "detail": "fake bridge"},
        kronos_score=FakeKronosScore(),
        trial=FakeTrial(),
    )
    yield services
    store.close()


@pytest.fixture()
def client(services):
    app = create_app(settings=services.settings, services=services)
    with TestClient(app) as test_client:
        yield test_client


AUTH = {"Authorization": "Bearer test-token-123"}
MUTATE = {**AUTH, "X-Dashboard-Request": "1"}


# ------------------------------------------------------------------- health
def test_health_is_public_and_reports_each_check(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] in ("ok", "degraded")
    assert set(payload["checks"]) >= {"mt5", "database", "bridge", "runner", "token"}
    assert payload["checks"]["bridge"]["listening"] is True


def test_spa_routes_serve_the_built_index_with_security_headers(client):
    response = client.get("/settings")
    assert response.status_code == 200
    assert "test console" in response.text
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-frame-options"] == "DENY"


def test_static_files_cannot_escape_the_build_directory(client, tmp_path):
    (tmp_path / "secret.txt").write_text("do-not-serve", encoding="utf-8")
    for path in ("/../secret.txt", "/..%2Fsecret.txt", "/%2e%2e/secret.txt"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "do-not-serve" not in response.text


def test_unknown_asset_is_404_not_the_spa(client):
    response = client.get("/assets/missing.js")
    assert response.status_code == 404


def test_account_requires_a_bearer_token(client):
    response = client.get("/api/v1/account")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_account_returns_the_broker_snapshot(client):
    response = client.get("/api/v1/account", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["login"] == 5057915388
    assert payload["balance"] == pytest.approx(100149.78)


def test_positions_and_orders_are_wrapped_with_counts(client):
    positions = client.get("/api/v1/positions", headers=AUTH).json()
    orders = client.get("/api/v1/orders", headers=AUTH).json()
    assert positions["count"] == 2
    assert positions["positions"][0]["symbol"] == "XAUUSD"
    assert orders["count"] == 1


# -------------------------------------------------------------------- auth
def test_login_accepts_the_local_token_and_rejects_a_wrong_one(client):
    ok = client.post("/api/v1/auth/login", json={"token": "test-token-123"})
    assert ok.status_code == 200 and ok.json()["ok"] is True
    bad = client.post("/api/v1/auth/login", json={"token": "nope"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "unauthorized"


def test_mutation_requires_the_request_header(client):
    response = client.post("/api/v1/runner/start", headers=AUTH, json={})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "missing_request_header"


def test_auth_disabled_mode_allows_requests_and_websocket_without_token(services):
    services.settings = replace(
        services.settings, auth_enabled=False, dashboard_token="")
    app = create_app(settings=services.settings, services=services)
    with TestClient(app) as open_client:
        health = open_client.get("/api/v1/health").json()
        assert health["checks"]["token"] == {"ok": True, "required": False}

        me = open_client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["auth_required"] is False

        login = open_client.post("/api/v1/auth/login", json={"token": ""})
        assert login.status_code == 200
        assert login.json()["auth_required"] is False
        assert login.json()["token_type"] == "none"

        assert open_client.get("/api/v1/account").status_code == 200
        assert open_client.get("/api/v1/overview").status_code == 200
        assert open_client.get(
            "/api/v1/system/info").json()["auth_required"] is False

        # Turning auth off does not weaken the mutation guards.
        blocked = open_client.post("/api/v1/runner/start", json={})
        assert blocked.status_code == 400
        assert blocked.json()["error"]["code"] == "missing_request_header"

        with open_client.websocket_connect("/api/v1/ws") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert hello["auth_required"] is False
            snapshot = ws.receive_json()
            assert snapshot["type"] == "snapshot"


def test_api_settings_auth_toggle_state_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv("TRADING_AGENTS_DASHBOARD_AUTH", raising=False)
    state = tmp_path / "state"
    state.mkdir()

    default = ApiSettings.load(root=tmp_path)
    assert default.auth_enabled is True
    assert default.dashboard_token
    assert default.token_file.exists()

    default.token_file.unlink()
    (state / "dashboard_auth.json").write_text(
        json.dumps({"enabled": False}), encoding="utf-8")
    disabled = ApiSettings.load(root=tmp_path)
    assert disabled.auth_enabled is False
    assert disabled.dashboard_token == ""
    assert not disabled.token_file.exists()

    monkeypatch.setenv("TRADING_AGENTS_DASHBOARD_AUTH", "on")
    enabled_again = ApiSettings.load(root=tmp_path)
    assert enabled_again.auth_enabled is True
    assert enabled_again.dashboard_token

    monkeypatch.setenv("TRADING_AGENTS_DASHBOARD_AUTH", "off")
    env_disabled = ApiSettings.load(root=tmp_path)
    assert env_disabled.auth_enabled is False
    assert env_disabled.dashboard_token == ""

    explicit = ApiSettings.load(root=tmp_path, auth_enabled=True)
    assert explicit.auth_enabled is True
    assert explicit.dashboard_token


def test_api_settings_load_includes_runner_dashboard_and_watchdog_logs(
        tmp_path, monkeypatch):
    monkeypatch.delenv("TRADING_AGENTS_DASHBOARD_AUTH", raising=False)
    (tmp_path / "state").mkdir()
    settings = ApiSettings.load(root=tmp_path)
    names = {path.name for path in settings.log_paths}
    assert {
        "run.log",
        "ea_bridge.err.log",
        "dashboard.err.log",
        "dashboard.log",
        "watchdog.log",
    } <= names


def test_system_logs_tails_file_and_reports_metadata(
        client, services):
    log_path = Path(services.settings.log_paths[0])
    log_path.write_text(
        "\n".join(f"line-{index}" for index in range(1, 151)) + "\n",
        encoding="utf-8")

    unauthenticated = client.get("/api/v1/system/logs")
    assert unauthenticated.status_code == 401

    response = client.get("/api/v1/system/logs?lines=3", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["requested_lines"] == 3
    entry = payload["files"][0]
    assert entry["name"] == "run.log"
    assert entry["available"] is True
    assert entry["lines"] == ["line-148", "line-149", "line-150"]
    assert entry["size_bytes"] == log_path.stat().st_size
    assert entry["modified"] == pytest.approx(log_path.stat().st_mtime)


def test_system_logs_marks_missing_files_unavailable(client):
    response = client.get("/api/v1/system/logs?lines=5", headers=AUTH)
    assert response.status_code == 200
    entry = response.json()["files"][0]
    assert entry["available"] is False
    assert entry["lines"] == []
    assert "modified" not in entry


# ------------------------------------------------------------------ runner
def test_runner_start_defaults_to_dry_run_and_replays_idempotently(client, services):
    headers = {**MUTATE, "Idempotency-Key": "start-1"}
    first = client.post("/api/v1/runner/start", headers=headers, json={})
    second = client.post("/api/v1/runner/start", headers=headers, json={})
    assert first.status_code == 200, first.text
    assert first.json()["runner"]["mode"] == "dry-run"
    assert second.status_code == 200
    assert second.json()["replayed"] is True
    assert services.runner.started == 1


def test_runner_refuses_live_mode(client, services):
    response = client.post(
        "/api/v1/runner/start",
        headers={**MUTATE, "Idempotency-Key": "start-live"},
        json={"mode": "live"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "live_disabled"
    assert services.runner.started == 0


def test_corrupt_runner_pid_file_is_reported_and_blocks_starts_and_settings(
        client, services, tmp_path):
    from api.services.runner_service import RunnerService

    pid_file = tmp_path / "state" / "dashboard.json"
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.write_text("{broken", encoding="utf-8")
    services.runner = RunnerService(
        root=tmp_path, pid_file=pid_file,
        log_file=tmp_path / "state" / "run.log")

    runner = client.get("/api/v1/runner", headers=AUTH).json()["runner"]
    assert runner["available"] is False
    assert runner["mode"] == "unknown"
    assert "unreadable" in runner["reason"]

    health = client.get("/api/v1/health").json()
    assert health["status"] == "degraded"
    assert health["checks"]["runner"]["ok"] is False
    assert health["checks"]["runner"]["mode"] == "unknown"

    start = client.post("/api/v1/runner/start",
                        headers={**MUTATE, "Idempotency-Key": "start-corrupt"},
                        json={})
    assert start.status_code == 409
    assert start.json()["error"]["code"] == "runner_state_unreadable"

    patch = client.patch("/api/v1/settings", headers=MUTATE,
                         json={"trading.timeframe": "M15"})
    assert patch.status_code == 409
    assert patch.json()["error"]["code"] == "runner_state_unreadable"
    assert pid_file.exists()


def test_settings_reject_a_config_file_that_is_not_an_object(client, services):
    services.settings.config_path.write_text("[]", encoding="utf-8")

    response = client.get("/api/v1/settings", headers=AUTH)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "config_invalid"
    assert "unknown shape" in response.json()["error"]["message"]

    patch = client.patch("/api/v1/settings", headers=MUTATE,
                         json={"trading.timeframe": "M15"})
    assert patch.status_code == 503
    assert patch.json()["error"]["code"] == "config_invalid"
    assert services.settings.config_path.read_text(encoding="utf-8") == "[]"


def test_settings_reject_wrong_shaped_config_sections(client, services,
                                                       config_dict):
    broken = {**config_dict, "risk": "not-an-object",
              "trading": ["XAUUSD"]}
    before = json.dumps(broken)
    services.settings.config_path.write_text(before, encoding="utf-8")

    response = client.get("/api/v1/settings", headers=AUTH)
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "config_invalid"
    assert "section shape" in error["message"]
    assert "risk: must be an object" in error["detail"]["errors"]
    assert "trading: must be an object" in error["detail"]["errors"]

    patch = client.patch("/api/v1/settings", headers=MUTATE,
                         json={"trading.timeframe": "M15"})
    assert patch.status_code == 503
    assert patch.json()["error"]["code"] == "config_invalid"
    assert services.settings.config_path.read_text(encoding="utf-8") == before

    risk = client.get("/api/v1/risk", headers=AUTH)
    assert risk.status_code == 503
    assert risk.json()["error"]["code"] == "config_invalid"

    health = client.get("/api/v1/health").json()
    assert health["status"] == "degraded"
    config_check = health["checks"]["config"]
    assert config_check["ok"] is False
    assert "invalid shape" in config_check["detail"]
    assert "risk: must be an object" in config_check["detail"]


def test_health_reports_missing_or_corrupt_config(client, services):
    config_path = services.settings.config_path

    config_path.write_text("{broken", encoding="utf-8")
    health = client.get("/api/v1/health").json()
    assert health["status"] == "degraded"
    assert health["checks"]["config"]["ok"] is False
    assert "invalid JSON" in health["checks"]["config"]["detail"]

    config_path.write_text("[]", encoding="utf-8")
    health = client.get("/api/v1/health").json()
    assert health["checks"]["config"]["ok"] is False
    assert "invalid shape" in health["checks"]["config"]["detail"]

    config_path.unlink()
    health = client.get("/api/v1/health").json()
    assert health["checks"]["config"]["ok"] is False
    assert health["checks"]["config"]["detail"] == "missing"


def test_api_settings_load_tolerates_wrong_shaped_sections(tmp_path,
                                                            monkeypatch):
    monkeypatch.delenv("TRADING_AGENTS_DASHBOARD_AUTH", raising=False)
    (tmp_path / "state").mkdir()
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "logging": ["not", "an", "object"],
        "trading": ["XAUUSD"],
        "ea": {"host": "10.0.0.5", "port": "not-a-port"},
    }), encoding="utf-8")

    settings = ApiSettings.load(root=tmp_path, auth_enabled=False)
    assert settings.bridge_host == "127.0.0.1"
    assert settings.bridge_port == 8765
    assert {path.name for path in settings.log_paths} >= {
        "run.log", "dashboard.err.log",
    }

    config_path.write_text(json.dumps({
        "logging": {"log_file": "state/custom.log"},
        "ea": {"host": "localhost", "port": 99999},
    }), encoding="utf-8")
    settings = ApiSettings.load(root=tmp_path, auth_enabled=False)
    assert settings.bridge_host == "localhost"
    assert settings.bridge_port == 8765
    assert settings.log_paths[0] == tmp_path / "state" / "custom.log"


def test_factory_builds_with_wrong_shaped_config_sections(tmp_path,
                                                           monkeypatch):
    import api.factory as factory
    import core.mt5_client as mt5_client

    monkeypatch.delenv("TRADING_AGENTS_DASHBOARD_AUTH", raising=False)
    monkeypatch.setattr(mt5_client, "MT5_AVAILABLE", False)
    (tmp_path / "state").mkdir()
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "logging": "oops",
        "trading": ["XAUUSD"],
        "risk": ["bad"],
        "mt5": "bad",
        "ea": [],
    }), encoding="utf-8")
    settings = ApiSettings.load(root=tmp_path, auth_enabled=False)
    services = factory.build_services(settings)
    try:
        with pytest.raises(APIError) as excinfo:
            services.config.raw()
        assert excinfo.value.status_code == 503
        assert excinfo.value.code == "config_invalid"
        with pytest.raises(APIError) as mt5_error:
            services.mt5.health()
        assert mt5_error.value.code == "mt5_unavailable"
    finally:
        for closer in reversed(services.closeables):
            closer()


# -------------------------------------------------------------------- risk
def test_risk_exposes_limits_and_guardian_state(client):
    payload = client.get("/api/v1/risk", headers=AUTH).json()
    assert payload["limits"]["risk_percent_per_trade"] == 0.5
    assert payload["guardian"]["day"] == "2026-11-13"
    assert payload["open_positions"] == 2


def test_emergency_close_is_dry_run_by_default_and_audits(client, services):
    headers = {**MUTATE, "Idempotency-Key": "close-dry-1"}
    response = client.post("/api/v1/risk/emergency-close", headers=headers, json={})
    assert response.status_code == 200
    payload = response.json()
    assert payload["dry_run"] is True
    assert payload["positions"] == 2
    assert payload["closed"] == 0
    assert services.mt5.close_calls == 0
    audit = services.store.recent_audit(5)
    assert any(row["action"] == "risk.emergency_close" for row in audit)


def test_emergency_close_requires_confirmation_for_a_real_close(client, services):
    headers = {**MUTATE, "Idempotency-Key": "close-real-1"}
    bad = client.post("/api/v1/risk/emergency-close", headers=headers,
                      json={"dry_run": False, "confirm": "nope"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "confirmation_required"
    assert services.mt5.close_calls == 0

    good_headers = {**MUTATE, "Idempotency-Key": "close-real-2"}
    good = client.post("/api/v1/risk/emergency-close", headers=good_headers,
                       json={"dry_run": False, "confirm": "CLOSE ALL"})
    assert good.status_code == 200
    assert good.json()["closed"] == 2
    assert services.mt5.close_calls == 1


def test_trade_journal_exposes_open_closed_and_stats(client):
    payload = client.get("/api/v1/trades", headers=AUTH).json()
    assert payload["stats"]["closed"] == 1
    assert payload["open"][0]["symbol"] == "EURUSD"
    assert payload["trades"][0]["strategy"] in {"smc", "legacy"}


def test_governor_stop_and_resume_write_flags_only(client, services):
    headers = {**MUTATE, "Idempotency-Key": "gov-stop-1"}
    stop = client.post("/api/v1/risk/governor-stop", headers=headers,
                       json={"reason": "test halt"})
    assert stop.status_code == 200
    assert stop.json()["ok"] is True
    flag = services.settings.root / "state" / "emergency_stop.flg"
    assert flag.read_text(encoding="utf-8") == "test halt"
    audit = services.store.recent_audit(5)
    assert any(row["action"] == "risk.governor_stop" for row in audit)

    resume_headers = {**MUTATE, "Idempotency-Key": "gov-resume-1"}
    resume = client.post("/api/v1/risk/governor-resume", headers=resume_headers)
    assert resume.status_code == 200
    assert (services.settings.root / "state" /
            "emergency_resume.flg").exists()


# ---------------------------------------------------------------- settings
def test_settings_redacts_every_secret(client):
    response = client.get("/api/v1/settings", headers=AUTH)
    assert response.status_code == 200
    text = response.text
    assert "gemini-secret" not in text
    assert "telegram-secret" not in text
    assert "super-secret" not in text
    payload = response.json()
    assert "llm" not in payload["settings"]
    assert payload["settings"]["telegram"]["bot_token_present"] is True
    assert "password" not in payload["settings"]["mt5"]


def test_settings_update_is_blocked_while_the_runner_is_active(client, services):
    services.runner.mode = "dry-run"
    response = client.patch(
        "/api/v1/settings", headers=MUTATE,
        json={"risk.risk_percent_per_trade": 1.0},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "runner_active"


def test_settings_update_writes_config_and_keeps_secrets(client, services):
    response = client.patch(
        "/api/v1/settings", headers=MUTATE,
        json={"risk.risk_percent_per_trade": 1.0,
              "trading.timeframe": "M5"},
    )
    assert response.status_code == 200, response.text
    payload = json.loads(services.settings.config_path.read_text(encoding="utf-8"))
    assert payload["risk"]["risk_percent_per_trade"] == 1.0
    assert payload["trading"]["timeframe"] == "M5"
    assert payload["llm"]["api_key"] == "gemini-secret"
    assert list(services.settings.root.glob("config.json.bak-dashboard-*"))


def test_settings_rejects_unknown_keys_and_out_of_range_values(client):
    unknown = client.patch("/api/v1/settings", headers=MUTATE,
                           json={"llm.api_key": "leak"})
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "validation_error"
    out_of_range = client.patch(
        "/api/v1/settings", headers=MUTATE,
        json={"risk.risk_percent_per_trade": 99.0})
    assert out_of_range.status_code == 422


# ------------------------------------------------------------------ journal
def test_journal_endpoints_filter_and_wrap(client):
    decisions = client.get("/api/v1/decisions?symbol=XAUUSD&limit=10",
                           headers=AUTH).json()
    assert decisions["count"] == 1
    assert decisions["decisions"][0]["symbol"] == "XAUUSD"
    assert decisions["available"] is True
    assert decisions["reason"] is None
    equity = client.get("/api/v1/equity?limit=5", headers=AUTH).json()
    assert equity["count"] == 5
    assert equity["available"] is True
    events = client.get("/api/v1/events?kind=ORDER_FILLED", headers=AUTH).json()
    assert events["count"] == 1
    assert events["available"] is True
    fills = client.get("/api/v1/fills?symbol=XAUUSD&limit=10", headers=AUTH).json()
    assert fills["count"] == 1
    assert fills["fills"][0]["symbol"] == "XAUUSD"
    assert fills["fills"][0]["latency_ms"] == 184.2
    assert fills["available"] is True
    overview = client.get("/api/v1/overview", headers=AUTH).json()
    assert overview["journal"]["p90_slippage_points"] == 5.0
    assert overview["journal"]["avg_latency_ms"] == 140.1
    assert overview["decisions_available"] is True
    assert overview["equity_available"] is True


def test_unreadable_journal_is_reported_across_api_endpoints(client, services,
                                                            tmp_path):
    from api.services.journal_adapter import JournalAdapter

    path = tmp_path / "corrupt.sqlite"
    path.write_bytes(b"this is not a sqlite journal" * 4)
    services.journal = JournalAdapter(path)

    decisions = client.get("/api/v1/decisions", headers=AUTH).json()
    assert decisions["decisions"] == []
    assert decisions["count"] == 0
    assert decisions["available"] is False
    assert "not readable" in decisions["reason"]
    for route, key in (("/api/v1/events", "events"),
                       ("/api/v1/equity", "equity"),
                       ("/api/v1/fills", "fills")):
        payload = client.get(route, headers=AUTH).json()
        assert payload[key] == []
        assert payload["count"] == 0
        assert payload["available"] is False
        assert "not readable" in payload["reason"]

    trades = client.get("/api/v1/trades", headers=AUTH).json()
    assert trades["trades"] == []
    assert trades["open"] == []
    assert trades["stats"]["available"] is False
    assert "not readable" in trades["stats"]["reason"]

    committee = client.get("/api/v1/committee", headers=AUTH).json()
    assert committee["decisions"] == []
    assert committee["decisions_available"] is False
    assert "not readable" in committee["decisions_reason"]
    assert "no decision has been recorded" not in committee["decisions_reason"]

    overview = client.get("/api/v1/overview", headers=AUTH).json()
    assert overview["journal"]["available"] is False
    assert "not readable" in overview["journal"]["reason"]
    assert overview["decisions"] == []
    assert overview["decisions_available"] is False
    assert "not readable" in overview["decisions_reason"]
    assert overview["events_available"] is False
    assert overview["equity_available"] is False


def test_overview_marks_failed_journal_queries_unavailable(client, services):
    def boom(*_args, **_kwargs):
        raise RuntimeError("decisions exploded")

    services.journal.decisions = boom
    services.journal.events = boom
    payload = client.get("/api/v1/overview", headers=AUTH).json()
    assert payload["decisions"] == []
    assert payload["decisions_available"] is False
    assert "decisions exploded" in payload["decisions_reason"]
    assert payload["events"] == []
    assert payload["events_available"] is False
    assert "decisions exploded" in payload["events_reason"]
    assert payload["equity_available"] is True
    assert payload["journal"]["available"] is True


def test_overview_marks_unavailable_positions_and_account(client, services):
    def offline(*_args, **_kwargs):
        raise RuntimeError("MT5 offline")

    services.mt5.positions = offline
    services.mt5.account = offline

    payload = client.get("/api/v1/overview", headers=AUTH).json()
    assert payload["positions"] == []
    assert payload["positions_count"] is None
    assert payload["orders_count"] == 1
    assert payload["account"]["available"] is False
    assert "MT5 offline" in payload["account"]["reason"]
    assert payload["health"]["account"] is False


# -------------------------------------------------------------------- misc
def test_market_and_committee_and_learning_endpoints_exist(client):
    quote = client.get("/api/v1/market/quote?symbol=XAUUSD", headers=AUTH)
    assert quote.status_code == 200
    overview = client.get("/api/v1/market/overview?symbol=XAUUSD", headers=AUTH)
    assert overview.status_code == 200
    committee = client.get("/api/v1/committee", headers=AUTH)
    assert committee.status_code == 200
    learning = client.get("/api/v1/learning/summary", headers=AUTH)
    assert learning.status_code == 200
    strategies = client.get("/api/v1/strategies", headers=AUTH)
    assert strategies.status_code == 200
    assert strategies.json()["research_only"] is True


def test_learning_kronos_scorecard_exposes_horizon_accuracy(client):
    unauthenticated = client.get("/api/v1/learning/kronos-scorecard")
    assert unauthenticated.status_code == 401
    response = client.get("/api/v1/learning/kronos-scorecard", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["has_data"] is True
    assert payload["by_horizon"]["1"]["graded"] == 2
    assert payload["pending"] == 1
    assert payload["source"] == "state/kronos_score.json"


def test_trial_status_is_read_only_and_auth_protected(client):
    unauthenticated = client.get("/api/v1/trial/status")
    assert unauthenticated.status_code == 401
    response = client.get("/api/v1/trial/status", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["decision"] == "pending"
    assert payload["source_digest_matches"] is True
    assert payload["evaluation_open"] is False
    assert "trades" not in payload
    assert "net_pnl" not in payload


def test_edge_status_is_read_only_and_auth_protected(client):
    unauthenticated = client.get("/api/v1/edge/status")
    assert unauthenticated.status_code == 401
    response = client.get("/api/v1/edge/status", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["verdict"]["code"] == "unknown"
    assert payload["evidence"]["available"] is False
    assert payload["engines"]["available"] is False
    assert payload["adaptation"]["available"] is True
    assert payload["adaptation"]["risk"]["risk_per_trade_pct"] == 0.5
    assert payload["trial"]["available"] is True
    assert payload["trial"]["decision"] == "pending"
    encoded = json.dumps(payload)
    assert "super-secret" not in encoded
    assert "gemini-secret" not in encoded


def test_math_diagnostics_is_read_only_allow_listed_and_rejects_trial(client,
                                                                     tmp_path):
    unauthenticated = client.get("/api/v1/math/diagnostics")
    assert unauthenticated.status_code == 401

    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    lines = ["time,open,high,low,close,spread,tick_volume"]
    for index in range(300):
        close = 100.0 + index * 0.002 + ((index % 7) - 3) * 0.05
        lines.append(
            f"2026-01-01 00:{index // 60:02d}:{index % 60:02d},"
            f"{close},{close + 0.2},{close - 0.2},{close},20,100"
        )
    (state / "bt_XAUUSD.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (state / "bt_XAUUSD_trial1.csv").write_text("trial data\n", encoding="utf-8")

    response = client.get("/api/v1/math/diagnostics", headers=AUTH)
    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert payload["source"] == "state/bt_XAUUSD.csv"
    assert payload["spent_cache"] is True
    assert payload["trial_data"] is False
    assert payload["metrics"]["hurst"]["value"] is not None
    assert payload["metrics"]["hurst_dfa"]["method"] == "dfa_order1"
    assert payload["metrics"]["variance_ratio"]
    assert payload["metrics"]["variance_ratio"][0]["se_robust"] > 0
    assert payload["metrics"]["variance_ratio"][0]["p_value_robust"] is not None
    assert payload["metrics"]["bootstrap"]["resamples"] == 200
    assert payload["metrics"]["split_half"]["first"]["returns"] > 0
    assert payload["metrics"]["garman_klass_volatility_pct"] > 0
    assert payload["metrics"]["rogers_satchell_volatility_pct"] > 0
    assert payload["metrics"]["jarque_bera"]["df"] == 2
    assert payload["metrics"]["volatility_dynamics"]["arch_lm"][0]["lags"] == 5
    assert payload["metrics"]["volatility_dynamics"]["squared_autocorrelation"]["lag1"] is not None
    assert payload["metrics"]["tail_risk"]["var_95_pct"] is not None
    assert payload["metrics"]["volatility_scaling"]["arch_lm"][0]["lags"] == 5
    assert payload["metrics"]["volatility_scaling"]["observations"] > 0
    extreme = payload["metrics"]["extreme_tail_risk"]
    assert extreme["observations"] == 299
    assert extreme["loss_observations"] == 42
    assert extreme["loss_hill_tail_index"] is None
    assert extreme["gain_hill_tail_index"] is not None
    assert extreme["evt_var_99_pct"] is None
    keys = [item["key"] for item in payload["datasets"]]
    assert "xauusd_m15_dev" in keys
    assert not any("trial" in key for key in keys)

    rejected = client.get("/api/v1/math/diagnostics?dataset=xauusd_trial1",
                          headers=AUTH)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"


def test_strategy_signals_and_replay_call_the_real_service(client, services):
    signals = client.post("/api/v1/strategies/signals", headers=MUTATE,
                          json={"symbol": "XAUUSD", "timeframe": "M15", "bars": 400})
    assert signals.status_code == 200, signals.text
    assert signals.json()["bars"] == 399
    replay = client.post("/api/v1/strategies/replay", headers=MUTATE,
                         json={"symbol": "XAUUSD", "timeframe": "M15", "bars": 500})
    assert replay.status_code == 200, replay.text
    assert replay.json()["validation"]["walkforward_passed"] is False
    assert replay.json()["bars"] == 499
    assert services.strategies is not None


def test_strategy_scan_rejects_too_few_bars(client):
    response = client.post("/api/v1/strategies/signals", headers=MUTATE,
                           json={"symbol": "XAUUSD", "bars": 100})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_committee_includes_real_journal_decisions(client):
    payload = client.get("/api/v1/committee", headers=AUTH).json()
    assert payload["decisions_available"] is True
    assert len(payload["decisions"]) == 2
    assert payload["decisions"][0]["reason"] == "consensus"
    assert all("llm_action" not in row and "llm_comment" not in row
               for row in payload["decisions"])


def test_backtest_start_requires_mutation_header_and_idempotency(client, services):
    response = client.post("/api/v1/backtests", headers=AUTH,
                           json={"symbol": "XAUUSD"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "missing_request_header"

    headers = {**MUTATE, "Idempotency-Key": "backtest-1"}
    first = client.post("/api/v1/backtests", headers=headers,
                        json={"symbol": "XAUUSD", "bars": 9000})
    assert first.status_code == 200, first.text
    job = first.json()["job"]
    assert job["id"] == "bt-test1234"
    assert job["status"] == "queued"
    assert services.backtests.started[0]["params"]["bars"] == 9000

    replay = client.post("/api/v1/backtests", headers=headers,
                         json={"symbol": "XAUUSD", "bars": 9000})
    assert replay.status_code == 200
    assert replay.json().get("replayed") is True
    assert len(services.backtests.started) == 1


def test_backtest_job_detail_and_report_endpoints(client):
    listing = client.get("/api/v1/backtests", headers=AUTH).json()
    assert listing["available"] is True
    assert listing["queue"]["cap"] == 5

    detail = client.get("/api/v1/backtests/bt-test1234", headers=AUTH)
    assert detail.status_code == 200
    assert detail.json()["job"]["log_tail"] == "ok"

    report = client.get("/api/v1/backtests/bt-test1234/report", headers=AUTH)
    assert report.status_code == 200
    assert report.json()["passed"] is False

    missing = client.get("/api/v1/backtests/bt-nope/report", headers=AUTH)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "job_not_found"


def test_websocket_requires_auth_then_pushes_a_snapshot(client):
    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": "wrong"})
        with pytest.raises(Exception):
            ws.receive_json()

    with client.websocket_connect("/api/v1/ws") as ws:
        ws.send_json({"type": "auth", "token": "test-token-123"})
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert snapshot["account"]["login"] == 5057915388
        assert snapshot["runner"]["mode"] in ("stopped", "dry-run")


def test_ai_status_is_read_only_and_reports_the_veto_role(client, services):
    class FakeAI:
        def status(self):
            return {"enabled": False, "loaded": False, "role": "reject-only",
                    "live": {"available": False}}

    services.ai = FakeAI()
    payload = client.get("/api/v1/ai", headers=AUTH).json()
    assert payload["ai"]["enabled"] is False
    assert payload["ai"]["role"] == "reject-only"
    assert payload["ai"]["live"]["available"] is False


def test_ai_status_is_explicit_when_the_service_is_missing(client, services):
    services.ai = None
    response = client.get("/api/v1/ai", headers=AUTH)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_unavailable"


def test_runner_start_forwards_the_selected_paper_config(client, services):
    headers = {**MUTATE, "Idempotency-Key": "start-cfg-1"}
    response = client.post(
        "/api/v1/runner/start", headers=headers,
        json={"mode": "dry-run", "config": "config.paper-candidate.json"})
    assert response.status_code == 200, response.text
    assert services.runner.config_path == "config.paper-candidate.json"
