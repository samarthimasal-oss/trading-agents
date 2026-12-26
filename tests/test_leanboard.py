"""Tests for the read-only Lean Ledger observatory (leanboard)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.models import Signal
from leanboard.app import create_app
from leanboard.consensus_quality import diagnose_consensus
from leanboard.data import (
    build_board,
    build_symbol_view,
    compute_voices,
    load_research_dossier,
)


def _bars(count: int = 320, *, slope: float = 0.5, start: float = 3500.0,
          last_override: dict | None = None) -> list[dict]:
    rows = []
    price = start
    for index in range(count):
        open_ = price
        close = price + slope
        high = max(open_, close) + 0.25
        low = min(open_, close) - 0.25
        rows.append({
            "time": 1_790_000_000.0 + index * 900.0,
            "open": round(open_, 5),
            "high": round(high, 5),
            "low": round(low, 5),
            "close": round(close, 5),
            "tick_volume": 1000.0 + index,
        })
        price = close
    if last_override:
        rows[-1].update(last_override)
    return rows


def _quote(bid: float = 3660.0, ask: float = 3660.15, point: float = 0.01,
           digits: int = 2) -> dict:
    return {
        "symbol": "XAUUSD", "bid": bid, "ask": ask, "point": point,
        "digits": digits, "spread_points": (ask - bid) / point,
        "time": 1_790_300_000.0,
    }


def _config(**overrides) -> dict:
    cfg = {
        "trading": {
            "symbol": "XAUUSD",
            "symbols": ["XAUUSD", "EURUSD"],
            "timeframe": "M15",
            "magic": 260101,
            "comment": "TOP_SECRET_COMMENT",
        },
        "agents": {
            "ema_fast": 12, "ema_slow": 34, "rsi_period": 14,
            "atr_period": 14, "rsi_oversold": 30, "rsi_overbought": 70,
            "consensus_threshold": 0.05, "breakout_lookback": 24,
            "atr_sl_mult": 1.5, "atr_tp_mult": 3.0,
            "weight_trend": 5.0, "weight_momentum": 0.01,
            "weight_reversion": 0.01, "weight_breakout": 0.01,
            "weight_pullback": 0.01, "weight_kronos": 1.1,
        },
        "risk": {
            "profile": "standard",
            "risk_percent_per_trade": 0.5,
            "max_positions": 2,
            "max_open_same_symbol": 1,
            "max_spread_points": 40,
            "max_spread_points_by_symbol": {"XAUUSD": 80, "EURUSD": 20},
            "max_notional_leverage_per_position": 2.5,
            "max_daily_loss_percent": 3.0,
            "max_equity_drawdown_percent": 15.0,
            # Removed behaviour stays accepted in config but must not surface
            # as active risk limits on the lean dashboard.
            "breakeven_atr": 1.0,
            "trailing_atr": 1.0,
            "partial_close_enabled": True,
            "partial_close_at_r": 1.0,
            "time_stop_minutes": 30,
            "dead_market_atr_ratio": 0.62,
            "trading_hours_utc": [7, 16],
            "min_gap_seconds_between_same_symbol_trades": 300,
        },
        "mt5": {
            "login": 123456,
            "password": "TOP_SECRET_PASSWORD",
            "server": "TOP_SECRET_SERVER",
        },
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key] = {**cfg[key], **value}
        else:
            cfg[key] = value
    return cfg


class FakeConfig:
    def __init__(self, cfg):
        self._cfg = cfg

    def raw(self):
        return self._cfg


class FakeMT5:
    def __init__(self, *, bars=None, quote=None):
        self._bars = bars if bars is not None else _bars()
        self._quote = quote if quote is not None else _quote()
        self.quote_calls = 0
        self.candle_calls = 0

    def quote(self, symbol):
        self.quote_calls += 1
        data = dict(self._quote)
        data["symbol"] = symbol
        return data

    def candles(self, symbol, timeframe="M15", bars=120):
        self.candle_calls += 1
        return [dict(row) for row in self._bars]

    def account(self):
        return {
            "currency": "USD", "balance": 10000.0, "equity": 10050.0,
            "margin": 12.0, "free_margin": 10038.0, "profit": 50.0,
        }

    def positions(self, symbol=None, magic=None):
        return [{
            "ticket": 77, "symbol": "XAUUSD", "side": "buy", "type": 0,
            "volume": 0.1, "price_open": 3640.0, "price_current": 3660.0,
            "sl": 3625.0, "tp": 3685.0, "profit": 20.0, "swap": -0.5,
            "comment": "secret-position-comment", "magic": magic or 0,
        }]


class FakeRisk:
    def __init__(self, cfg, mt5):
        self._cfg = cfg
        self._mt5 = mt5

    def snapshot(self):
        return {
            "limits": self._cfg["risk"],
            "guardian": {
                "available": True, "day": "2026-12-22",
                "day_start_equity": 10000.0, "halted_day": None,
                "halt_reason": "", "updated": 1.0,
            },
            "governor": {
                "available": True, "emergency": False, "emergency_reason": "",
                "locked_out": False, "lockout_until": 0.0, "loss_streak": 0,
                "trades_today": 2, "day": "2026-12-22",
                "pending_stop": False, "pending_resume": False,
                "limits": {"max_daily_trades": 8, "min_rr": 1.2},
            },
            "account": self._mt5.account(),
            "open_positions": 1,
            "equity": 10050.0,
            "day": "2026-12-22",
            "daily_loss_limit_usd": 301.5,
            "daily_pnl": 50.0,
            "daily_pnl_source": "MT5 deals today + floating",
            "peak_equity": 10100.0,
            "drawdown_from_peak_pct": 0.495,
            "magic": 260101,
            "runner": {"mode": "stopped", "pid": None, "started": None, "stale": False},
        }


class FakeRunner:
    def status(self):
        return {"mode": "stopped", "pid": None, "started": None, "stale": False}


class FakeJournal:
    def __init__(self, available=True):
        self._available = available

    def stats(self):
        if not self._available:
            return {"available": False, "reason": "the runner journal does not exist yet"}
        return {
            "available": True, "decisions": 12, "executed": 3,
            "filled_orders": 3, "equity_points": 20, "fill_requests": 3,
            "filled_fills": 3, "avg_slippage_points": 0.4,
            "p90_slippage_points": 0.9, "avg_latency_ms": 120.0,
        }

    def decisions(self, limit=10, symbol=None, since=None):
        if not self._available:
            return []
        return [{
            "ts": 1_790_300_000.0, "symbol": "XAUUSD", "action": "dry-run buy",
            "direction": 1, "volume": 0.1, "price": 3650.0, "sl": 3640.0,
            "tp": 3670.0, "confidence": 0.5, "reason": "dry run",
            "executed": 0, "raw_secret": "TOP_SECRET_ROW",
        }]

    def events(self, limit=10, kind=None, symbol=None):
        if not self._available:
            return []
        return [{
            "ts": 1_790_300_000.0, "kind": "ORDER_FILLED", "symbol": "XAUUSD",
            "detail": "filled", "retcode": 10009, "price": 3650.0, "volume": 0.1,
        }]


class FakeTrial:
    def status(self):
        return {
            "available": True, "registered": True, "decision": "pending",
            "trial_id": "trial-1", "cutoff_utc": "2026-12-16 23:59:00",
            "earliest_evaluation_utc": "2027-01-27 23:59:00",
            "evaluation_open": False, "source_digest_matches": False,
        }


class FakeCommittee:
    def __init__(self, snapshot=None):
        self._snapshot = snapshot if snapshot is not None else {
            "available": False,
            "reason": "state/live.json has not been written by the runner",
            "stale": True, "age_seconds": None, "symbols": {},
        }

    def snapshot(self):
        return self._snapshot


def _services(**kwargs) -> SimpleNamespace:
    cfg = kwargs.pop("config", _config())
    mt5 = kwargs.pop("mt5", FakeMT5())
    return SimpleNamespace(
        config=FakeConfig(cfg),
        mt5=mt5,
        risk=FakeRisk(cfg, mt5),
        runner=FakeRunner(),
        journal=kwargs.pop("journal", FakeJournal()),
        trial=FakeTrial(),
        committee=kwargs.pop("committee", FakeCommittee()),
        bridge_check=lambda: {"listening": False, "host": "127.0.0.1",
                              "port": 8765, "detail": "timed out"},
    )


# --------------------------------------------------------- consensus quality
def _signal(name, direction, weight, confidence):
    return Signal(name=name, direction=direction, weight=weight,
                  confidence=confidence, reason="test")


def test_consensus_quality_flags_single_voice_and_flat_confidence_inclusion():
    signals = [
        _signal("trend", 1, 1.1, 0.90),
        _signal("momentum", 0, 0.9, 0.50),
        _signal("reversion", 0, 0.4, 0.50),
        _signal("breakout", 0, 1.0, 0.50),
        _signal("pullback", 0, 0.6, 0.50),
    ]
    quality = diagnose_consensus(signals, 0.30)
    assert quality["available"] is True
    assert quality["passed"] is True
    assert quality["direction"] == 1
    assert quality["structure"] == "single_voice"
    assert quality["severity"] == "high"
    assert quality["active_count"] == 1
    assert quality["flat_count"] == 4
    assert quality["single_voice_clears"] is True
    assert quality["clearer_voices"] == ["trend"]
    assert quality["leave_one_out_holds"] is False
    assert quality["critical_voices"] == ["trend"]
    assert quality["confidence_is_probability"] is False
    assert quality["independent_votes"] is False
    assert quality["flat_confidence_contribution"] > 0
    assert quality["confidence_gap"] < 0
    assert "single_voice_clears_threshold" in quality["flags"]
    assert "blended_confidence_includes_flat_voices" in quality["flags"]
    assert any("One voice alone clears" in note for note in quality["caveats"])
    assert any("not a win probability" in note for note in quality["caveats"])


def test_consensus_quality_detects_weighted_minority_without_single_clearer():
    signals = [
        _signal("trend", 1, 1.0, 0.20),
        _signal("breakout", 1, 1.0, 0.20),
        _signal("momentum", -1, 1.0, 0.05),
        _signal("reversion", -1, 1.0, 0.05),
        _signal("pullback", 0, 1.0, 0.40),
    ]
    quality = diagnose_consensus(signals, 0.25)
    assert quality["passed"] is True
    assert quality["structure"] == "minority"
    assert quality["severity"] == "high"
    assert quality["single_voice_clears"] is False
    assert quality["active_majority"] is False
    assert quality["agree_count"] == 2
    assert quality["oppose_count"] == 2
    assert quality["opposition_present"] is True
    assert "direction_lacks_active_majority" in quality["flags"]
    assert "opposing_voices_active" in quality["flags"]
    assert "fragile_leave_one_out" in quality["flags"]


# --------------------------------------------------------------- compute voices
def test_compute_voices_uses_five_agents_and_ignores_forming_bar():
    cfg = _config()["agents"]
    base = compute_voices(_bars(), cfg, quote=_quote(), risk_cfg=_config()["risk"],
                          symbol="XAUUSD")
    assert base["available"] is True
    assert base["closed_bars_only"] is True
    assert [v["key"] for v in base["voices"]] == [
        "trend", "momentum", "reversion", "breakout", "pullback"]
    assert all(v["ordinal"].isdigit() for v in base["voices"])
    assert base["tally"]["long"] + base["tally"]["short"] + base["tally"]["flat"] == 5
    assert base["consensus"]["formula"] == "tanh(sum(weight * confidence * direction))"
    assert base["last_closed_ts"] == pytest.approx(1_790_000_000.0 + 318 * 900.0)

    # A wild still-forming last candle must not move indicators or votes.
    altered = _bars(last_override={
        "high": 99_999.0, "low": 1.0, "close": 5000.0, "open": 4999.0,
    })
    changed = compute_voices(altered, cfg, quote=_quote(), risk_cfg=_config()["risk"],
                             symbol="XAUUSD")
    assert changed["last_closed_ts"] == base["last_closed_ts"]
    assert changed["voices"] == base["voices"]
    assert changed["consensus"] == base["consensus"]
    assert changed["indicators"] == base["indicators"]


def test_compute_voices_signal_state_and_geometry():
    cfg = _config()["agents"]
    view = compute_voices(_bars(slope=0.5), cfg, quote=_quote(),
                          risk_cfg=_config()["risk"], symbol="XAUUSD")
    assert view["decision"]["state"] == "signal"
    assert view["decision"]["label"] == "LONG CONSENSUS"
    assert view["decision"]["would_trade"] is False
    assert view["consensus"]["direction"] == 1
    assert view["consensus"]["strength"] > view["consensus"]["threshold"]
    geo = view["geometry"]
    assert geo["available"] is True
    assert geo["stop"] < geo["reference"] < geo["target"]
    assert geo["stop_distance"] == pytest.approx(
        view["indicators"]["atr"] * cfg["atr_sl_mult"], rel=1e-3)
    assert geo["target_distance"] == pytest.approx(
        view["indicators"]["atr"] * cfg["atr_tp_mult"], rel=1e-3)
    assert geo["rr"] == pytest.approx(2.0, rel=1e-3)
    assert view["candles"] and len(view["candles"]) == 64
    assert set(view["candles"][0]) == {
        "time", "open", "high", "low", "close", "ema_fast", "ema_slow"}
    quality = view["consensus_quality"]
    assert quality["available"] is True
    assert quality["passed"] is True
    assert quality["confidence_is_probability"] is False
    assert quality["independent_votes"] is False
    assert quality["threshold"] == pytest.approx(0.05)
    assert quality["caveats"]

    persistence = view["consensus_persistence"]
    assert persistence["available"] is True
    assert persistence["edge_evidence"] is False
    assert persistence["current_direction"] == view["consensus"]["direction"]
    assert persistence["history"][-1] == view["consensus"]["direction"]
    assert persistence["lookback_bars"] == 24
    assert "not a forecast" in persistence["caveat"]

    hurdle = view["cost_hurdle"]
    spread_price = 15 * 0.01
    assert hurdle["available"] is True
    assert hurdle["is_gate"] is False
    assert hurdle["spread_points"] == 15.0
    assert hurdle["spread_price"] == pytest.approx(spread_price)
    assert hurdle["spread_to_stop_pct"] == pytest.approx(
        round(spread_price / geo["stop_distance"] * 100.0, 2))
    assert hurdle["spread_to_target_pct"] == pytest.approx(
        round(spread_price / geo["target_distance"] * 100.0, 2))
    assert hurdle["spread_fraction_of_stop_r"] == pytest.approx(
        round(spread_price / geo["stop_distance"], 4))
    assert "commission" in hurdle["excludes"]


def test_compute_voices_short_geometry_and_no_consensus_threshold():
    cfg = _config()["agents"]
    short = compute_voices(_bars(slope=-0.5), cfg, quote=_quote(bid=3000.0, ask=3000.15),
                           risk_cfg=_config()["risk"], symbol="XAUUSD")
    assert short["consensus"]["direction"] == -1
    assert short["decision"]["label"] == "SHORT CONSENSUS"
    assert short["geometry"]["target"] < short["geometry"]["reference"] < short["geometry"]["stop"]

    strict = {**cfg, "consensus_threshold": 1.0}
    none = compute_voices(_bars(slope=0.5), strict, quote=_quote(),
                          risk_cfg=_config()["risk"], symbol="XAUUSD")
    assert none["consensus"]["direction"] == 0
    assert none["decision"]["state"] == "none"
    assert none["decision"]["label"] == "NO CONSENSUS"
    assert none["geometry"]["available"] is False
    assert "no directional consensus" in none["geometry"]["reason"]
    assert none["cost_hurdle"]["available"] is False
    assert none["cost_hurdle"]["reason"] == "no directional consensus"
    assert none["consensus_persistence"]["available"] is True
    assert none["consensus_persistence"]["current_direction"] == 0
    assert none["consensus_persistence"]["pass_rate_pct"] == 0.0


def test_consensus_quality_aligned_and_split_states():
    aligned = [
        _signal("trend", 1, 1.0, 0.25),
        _signal("momentum", 1, 1.0, 0.25),
        _signal("breakout", 1, 1.0, 0.25),
        _signal("reversion", 0, 1.0, 0.60),
        _signal("pullback", 0, 1.0, 0.10),
    ]
    quality = diagnose_consensus(aligned, 0.30)
    assert quality["passed"] is True
    assert quality["single_voice_clears"] is False
    assert quality["leave_one_out_holds"] is True
    assert quality["active_majority"] is True
    assert quality["structure"] == "aligned"
    assert quality["severity"] == "low"

    split = [
        _signal("trend", 1, 1.0, 0.25),
        _signal("momentum", 1, 1.0, 0.25),
        _signal("breakout", 1, 1.0, 0.25),
        _signal("reversion", -1, 0.01, 0.01),
        _signal("pullback", 0, 1.0, 0.10),
    ]
    split_quality = diagnose_consensus(split, 0.30)
    assert split_quality["passed"] is True
    assert split_quality["single_voice_clears"] is False
    assert split_quality["active_majority"] is True
    assert split_quality["opposition_present"] is True
    assert split_quality["structure"] == "split"
    assert split_quality["severity"] == "medium"
    assert "opposing_voices_active" in split_quality["flags"]


def test_consensus_quality_below_threshold_and_flat_states():
    weak = [
        _signal("trend", 1, 1.1, 0.10),
        _signal("momentum", 0, 0.9, 0.50),
    ]
    below = diagnose_consensus(weak, 0.30)
    assert below["passed"] is False
    assert below["structure"] == "below_threshold"
    assert below["severity"] == "none"
    assert "below_threshold" in below["flags"]

    flat = diagnose_consensus([
        _signal("trend", 0, 1.1, 0.70),
        _signal("momentum", 0, 0.9, 0.10),
    ], 0.30)
    assert flat["passed"] is False
    assert flat["structure"] == "flat"
    assert "all_flat" in flat["flags"]


@pytest.mark.parametrize("quote,reason_fragment", [
    ({"bid": 3600.0, "ask": 3599.0, "point": 0.01, "digits": 2}, "crossed quote"),
    ({"bid": 3600.0, "ask": 3602.0, "point": 0.01, "digits": 2}, "spread"),
    ({"bid": 0.0, "ask": 3600.0, "point": 0.01, "digits": 2}, "non-positive quote"),
    ({}, "quote unavailable"),
])
def test_compute_voices_quarantines_bad_quotes(quote, reason_fragment):
    view = compute_voices(_bars(), _config()["agents"], quote=quote,
                          risk_cfg=_config()["risk"], symbol="XAUUSD")
    assert view["available"] is True
    assert view["feed"]["ok"] is False
    assert reason_fragment in (view["feed"]["reason"] or "")
    assert view["decision"]["state"] == "blocked"
    assert view["decision"]["label"] == "FEED QUARANTINED"
    assert view["geometry"]["available"] is False
    assert view["cost_hurdle"]["available"] is False
    assert "quarantined" in view["cost_hurdle"]["reason"]


def test_compute_voices_reports_insufficient_history_honestly():
    view = compute_voices(_bars(count=100), _config()["agents"], quote=_quote(),
                          risk_cfg=_config()["risk"], symbol="XAUUSD")
    assert view["available"] is False
    assert "need at least" in view["reason"]
    assert view["voices"] == []
    assert view["consensus_quality"]["available"] is False
    assert view["consensus_persistence"]["available"] is False
    assert view["cost_hurdle"]["available"] is False


# ----------------------------------------------------------------------- board
def test_board_is_read_only_and_does_not_leak_secrets():
    services = _services()
    board = build_board(services, now=1_790_300_000.0)
    text = json.dumps(board, allow_nan=False)
    for secret in ("TOP_SECRET_PASSWORD", "TOP_SECRET_SERVER",
                   "TOP_SECRET_COMMENT", "TOP_SECRET_ROW",
                   "secret-position-comment"):
        assert secret not in text
    assert board["meta"]["read_only"] is True
    assert board["meta"]["live_enabled"] is False
    assert board["meta"]["paper_only"] is True
    assert board["meta"]["branch"] == "simplify/agent-filters"
    assert board["meta"]["symbols"] == ["XAUUSD", "EURUSD"]
    assert board["account"]["available"] is True
    assert board["account"]["equity"] == 10050.0
    assert board["positions"]["available"] is True
    assert board["positions"]["rows"][0]["ticket"] == 77
    assert "comment" not in board["positions"]["rows"][0]
    # Removed risk keys are not advertised as active limits.
    for removed in ("breakeven_atr", "trailing_atr", "partial_close_enabled",
                    "time_stop_minutes", "dead_market_atr_ratio",
                    "trading_hours_utc", "min_gap_seconds_between_same_symbol_trades"):
        assert removed not in board["risk"]["limits"]
    assert board["risk"]["limits"]["max_spread_points_by_symbol"] == {
        "XAUUSD": 80, "EURUSD": 20}
    assert board["trial"]["decision"] == "pending"
    assert board["trial"]["earliest_evaluation_utc"] == "2027-01-27 23:59:00"
    assert board["journal"]["available"] is True
    assert board["journal"]["decisions"][0]["action"] == "dry-run buy"
    assert "raw_secret" not in board["journal"]["decisions"][0]
    research = board["research"]
    assert research["available"] is True
    assert research["verdict"] == "NO VALIDATED POSITIVE EDGE"
    assert research["trials"]["passed"] == 0
    assert research["trials"]["failed"] == 5
    assert research["trials"]["pending"] == 1
    assert research["labs"]["available"] is True
    assert len(research["labs"]["rows"]) == 5
    assert all(row["status"] == "rejected" for row in research["labs"]["rows"])
    assert research["validation_gate"]["available"] is True
    assert research["validation_gate"]["live_enabled"] is False
    assert research["validation_gate"]["auto_promotion"] is False
    assert len(research["validation_gate"]["thresholds"]) == 15
    assert len(research["repos"]) >= 10
    assert all(repo["url"].startswith("https://github.com/")
               for repo in research["repos"])
    removed_keys = {item["key"] for item in board["engine"]["removed_layers"]}
    assert removed_keys == {
        "dead_market", "trading_hours", "cooldown", "news",
        "kronos_vote", "exit_management",
    }
    assert len(board["engine"]["kept_layers"]) >= 6


def test_board_survives_unavailable_sections():
    services = _services(journal=FakeJournal(available=False))
    board = build_board(services)
    assert board["ok"] is True
    assert board["journal"]["available"] is False
    assert "runner journal" in board["journal"]["reason"]
    assert board["journal"]["decisions"] == []


def test_board_reports_missing_research_dossier_honestly(monkeypatch, tmp_path):
    import leanboard.data as data_module

    monkeypatch.setattr(data_module, "EXTERNAL_REPOS_PATH", tmp_path / "missing.json")
    board = build_board(_services())
    assert board["ok"] is True
    research = board["research"]
    assert research["available"] is False
    assert "research dossier" in research["reason"]
    assert research["verdict"] == "UNKNOWN"
    assert research["repos"] == []


def test_research_dossier_loader_validates_shape(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"repos": [{"name": "x", "url": "file:///etc/passwd"}]}),
                   encoding="utf-8")
    with pytest.raises(ValueError):
        load_research_dossier(bad)
    loaded = load_research_dossier()
    assert loaded["verdict"] == "NO VALIDATED POSITIVE EDGE"
    assert loaded["repos"]
    assert all(repo["url"].startswith("https://github.com/") for repo in loaded["repos"])
    assert all(repo.get("license") for repo in loaded["repos"])


def test_lab_evidence_catalog_matches_saved_holdout_outputs():
    root = Path(__file__).resolve().parents[1]
    loaded = load_research_dossier()
    labs = loaded["labs"]
    assert labs["available"] is True
    assert labs["reason"] is None
    assert labs["as_of"] == "2026-12-26"
    rows = labs["rows"]
    assert len(rows) == 5
    assert {row["id"] for row in rows} == {
        "tsmom-d1", "xsmom-etf", "lowvol-sector", "xsmom-trend", "fxcarry",
    }
    for row in rows:
        assert row["status"] == "rejected"
        assert row["verdict"] == "FAILED PRE-REGISTERED HOLDOUT"
        assert row["promoted"] is False
        assert row["forward_trial"] is False
        assert row["retuned"] is False
        for key in ("preregistration", "report", "result_json"):
            assert (root / row[key]).is_file(), row[key]
        result = json.loads((root / row["result_json"]).read_text(encoding="utf-8"))
        metrics = result["metrics"]
        assert result["all_gates_passed"] is False
        assert row["net_cagr_pct"] == pytest.approx(metrics["cagr_pct"])
        assert row["sharpe"] == pytest.approx(metrics["sharpe"])
        assert row["max_drawdown_pct"] == pytest.approx(metrics["max_drawdown_pct"])
        assert row["t_stat"] == pytest.approx(metrics["t_stat"])
        assert row["observations"] == metrics["n"]
        assert row["observations"] == result.get("months", result.get("weeks"))
        boot_key = "ci_low_month_pct" if "months" in result else "ci_low_week_pct"
        assert row["bootstrap_ci_low_pct"] == pytest.approx(
            result["bootstrap"][boot_key])
        assert row["gates_total"] == len(result["gates"])
        assert row["gates_passed"] == sum(
            1 for gate in result["gates"].values() if gate.get("passed"))
        expected_failed = {
            name for name, gate in result["gates"].items()
            if not gate.get("passed")
        }
        assert {gate["gate"] for gate in row["failed_gates"]} == expected_failed
        for gate in row["failed_gates"]:
            raw_gate = result["gates"][gate["gate"]]
            assert raw_gate["passed"] is False
            assert raw_gate["threshold"] == pytest.approx(gate["threshold"])
            assert raw_gate["value"] == pytest.approx(gate["value"])
            assert gate["label"]


def test_research_dossier_survives_missing_lab_catalog(tmp_path):
    loaded = load_research_dossier(labs_path=tmp_path / "missing.json")
    assert loaded["verdict"] == "NO VALIDATED POSITIVE EDGE"
    assert loaded["repos"]
    assert loaded["labs"]["available"] is False
    assert loaded["labs"]["rows"] == []
    assert "lab catalog unavailable" in loaded["labs"]["reason"]


def test_lab_catalog_loader_rejects_empty_catalog(tmp_path):
    path = tmp_path / "labs.json"
    path.write_text(json.dumps({"labs": []}), encoding="utf-8")
    loaded = load_research_dossier(labs_path=path)
    assert loaded["labs"]["available"] is False
    assert loaded["labs"]["rows"] == []
    assert "no valid lab rows" in loaded["labs"]["reason"]


def test_validation_gate_policy_catalog_matches_module_policy():
    from validation_gate import (
        GATE_VERSION,
        SEALED_TRIAL_IDS,
        SEALED_TRIAL_UNTIL_UTC,
        policy_summary,
    )

    root = Path(__file__).resolve().parents[1]
    loaded = load_research_dossier()
    gate = loaded["validation_gate"]
    assert gate["available"] is True
    assert gate["reason"] is None
    assert gate["as_of"] == "2026-12-24"
    assert gate["policy_version"] == GATE_VERSION
    assert gate["paper_only"] is True
    assert gate["live_enabled"] is False
    assert gate["auto_promotion"] is False
    assert gate["live_effect"] == "none"
    assert gate["sealed"]["trial_ids"] == sorted(SEALED_TRIAL_IDS)
    assert gate["sealed"]["until_utc"] == SEALED_TRIAL_UNTIL_UTC
    status = gate["candidate_status"]
    assert status["evaluated"] == 0
    assert status["passed"] == 0
    assert status["rejected"] == 0
    assert "0 passed" in status["note"]
    assert (root / gate["report"]).is_file()

    policy = policy_summary()
    assert len(gate["thresholds"]) == len(policy["thresholds"])
    assert {row["id"] for row in gate["thresholds"]} == set(policy["thresholds"])
    for row in gate["thresholds"]:
        assert row["label"]
        assert row["rule"]
        assert row["value"] == pytest.approx(policy["thresholds"][row["id"]])

    expected_sources = [
        (source["key"], source["citation"], source["url"])
        for source in policy["sources"]
    ]
    actual_sources = [
        (source["key"], source["citation"], source["url"])
        for source in gate["sources"]
    ]
    assert actual_sources == expected_sources
    assert all(url.startswith("https://") for _, _, url in actual_sources)


def test_research_dossier_survives_missing_or_unsafe_policy(tmp_path):
    root = Path(__file__).resolve().parents[1]
    loaded = load_research_dossier(policy_path=tmp_path / "missing.json")
    assert loaded["verdict"] == "NO VALIDATED POSITIVE EDGE"
    assert loaded["repos"]
    assert loaded["validation_gate"]["available"] is False
    assert loaded["validation_gate"]["thresholds"] == []
    assert loaded["validation_gate"]["live_enabled"] is False
    assert "validation policy unavailable" in loaded["validation_gate"]["reason"]

    raw = json.loads(
        (root / "docs" / "validation-gate-policy-2026-12-24.json").read_text(
            encoding="utf-8"))
    raw["live_enabled"] = True
    bad = tmp_path / "live-policy.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    loaded = load_research_dossier(policy_path=bad)
    assert loaded["verdict"] == "NO VALIDATED POSITIVE EDGE"
    assert loaded["validation_gate"]["available"] is False
    assert loaded["validation_gate"]["live_enabled"] is False
    assert "paper-only" in loaded["validation_gate"]["reason"]


def test_static_ui_surfaces_lab_evidence(client):
    test_client, _ = client
    js = test_client.get("/static/app.js").get_data(as_text=True)
    css = test_client.get("/static/style.css").get_data(as_text=True)
    assert "Pre-registered lab evidence" in js
    assert "research.labs" in js
    assert "Failed gates:" in js
    assert ".research-labs" in css
    assert ".lab-failed" in css


def test_static_ui_surfaces_validation_gate_policy(client):
    test_client, _ = client
    js = test_client.get("/static/app.js").get_data(as_text=True)
    css = test_client.get("/static/style.css").get_data(as_text=True)
    assert "Validation gate policy" in js
    assert "research.validation_gate" in js
    assert "paper only — no live switch" in js
    assert "A PASS is manual paper/forward review only" in js
    assert ".validation-gate" in css
    assert ".validation-table" in css


def test_symbol_view_merges_runner_board_and_kronos_telemetry():
    cfg = _config()
    board_snapshot = {
        "available": True, "stale": False, "age_seconds": 2.0,
        "mode": "dry-run", "equity": 10050.0, "daily_pnl": 50.0,
        "symbols": {"XAUUSD": {
            "price": 3660.0, "atr": 2.0, "spread": 15.0, "regime": 1.1,
            "direction": 1, "strength": 0.4, "confidence": 0.5,
            "agents": {"trend": 1}, "action": "dry-run buy", "why": "dry run",
            "kronos_direction": 1, "kronos_summary": "mild up",
            "kronos_agreement": 0.7, "kronos_runs": 3,
            "forecast_candles": [{"close": 1}],
        }},
    }
    services = _services(committee=FakeCommittee(board_snapshot),
                         mt5=FakeMT5())
    view = build_symbol_view(services, "xauusd")
    assert view["available"] is True
    assert view["timeframe"] == "M15"
    assert view["digits"] == 2
    assert view["runner_board"]["available"] is True
    assert view["runner_board"]["row"]["action"] == "dry-run buy"
    assert "forecast_candles" not in view["runner_board"]["row"]
    assert view["kronos"]["available"] is True
    assert view["kronos"]["direction"] == 1
    assert view["kronos"]["display_only"] is True


def test_symbol_view_without_runner_board_is_honest():
    services = _services()
    view = build_symbol_view(services, "XAUUSD")
    assert view["available"] is True
    assert view["runner_board"]["available"] is False
    assert "live.json" in view["runner_board"]["reason"]
    assert view["kronos"]["available"] is False
    assert view["kronos"]["display_only"] is True


def test_symbol_view_handles_mt5_failure():
    class BrokenMT5(FakeMT5):
        def candles(self, *args, **kwargs):
            raise RuntimeError("terminal shut down")

        def quote(self, *args, **kwargs):
            raise RuntimeError("terminal shut down")

    services = _services(mt5=BrokenMT5())
    view = build_symbol_view(services, "XAUUSD")
    assert view["available"] is False
    assert "terminal shut down" in view["reason"]
    assert view["runner_board"]["available"] is False


# ------------------------------------------------------------------- flask app
@pytest.fixture()
def client():
    services = _services()
    app = create_app(services=services, cache_seconds=0)
    app.testing = True
    with app.test_client() as test_client:
        yield test_client, services


def test_static_shell_and_health(client):
    test_client, _ = client
    root = test_client.get("/")
    assert root.status_code == 200
    assert b"The Lean Ledger" in root.data
    health = test_client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["read_only"] is True
    assert health.get_json()["live_enabled"] is False
    for asset in ("/static/style.css", "/static/app.js", "/favicon.svg"):
        response = test_client.get(asset)
        assert response.status_code == 200
        assert response.data


def test_security_headers(client):
    test_client, _ = client
    response = test_client.get("/")
    csp = response.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Cache-Control"] == "no-store"


def test_board_endpoint_is_json_safe(client):
    test_client, _ = client
    response = test_client.get("/api/board")
    assert response.status_code == 200
    data = response.get_json()
    assert data["ok"] is True
    assert data["meta"]["read_only"] is True
    text = response.get_data(as_text=True)
    assert "TOP_SECRET" not in text


def test_voices_endpoint_and_unknown_symbol(client):
    test_client, _ = client
    ok = test_client.get("/api/voices/xauusd")
    assert ok.status_code == 200
    data = ok.get_json()
    assert data["available"] is True
    assert data["consensus_quality"]["available"] is True
    assert data["consensus_persistence"]["available"] is True
    assert data["cost_hurdle"]["available"] is True
    assert [v["key"] for v in data["voices"]] == [
        "trend", "momentum", "reversion", "breakout", "pullback"]
    missing = test_client.get("/api/voices/NOPE")
    assert missing.status_code == 404
    body = missing.get_json()
    assert body["error"] == "unknown_symbol"
    assert body["allowed"] == ["XAUUSD", "EURUSD"]


def test_no_mutation_routes(client):
    test_client, services = client
    before = services.mt5.quote_calls
    for method in ("post", "put", "patch", "delete"):
        response = getattr(test_client, method)("/api/board")
        assert response.status_code == 405
        body = response.get_json()
        assert body["error"] == "read_only"
    assert services.mt5.quote_calls == before


def test_route_cache_can_be_reset():
    services = _services()
    app = create_app(services=services, cache_seconds=30)
    app.testing = True
    with app.test_client() as test_client:
        assert test_client.get("/api/voices/XAUUSD").status_code == 200
        before = services.mt5.candle_calls
        assert test_client.get("/api/voices/XAUUSD").status_code == 200
        assert services.mt5.candle_calls == before  # served from the TTL cache
        app.extensions["leanboard_cache_reset"]()
        assert test_client.get("/api/voices/XAUUSD").status_code == 200
        assert services.mt5.candle_calls == before + 1
