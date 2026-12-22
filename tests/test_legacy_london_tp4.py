"""Pre-registered London + 4-ATR forward trial: collector and evaluator.

All tests use synthetic caches/trades.  Nothing here fetches MT5 data, reads
``config.paper-candidate.json`` or looks at any forward-trial result.
"""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research import manifest
from research import trials
from scripts import legacy_london_tp4 as trial


# ------------------------------------------------------------------ fixtures
def _frame(n: int = 600, start: str = "2026-12-12 00:00") -> pd.DataFrame:
    times = pd.date_range(start, periods=n, freq="15min")
    return pd.DataFrame({
        "time": times,
        "open": [2000.0] * n,
        "high": [2001.0] * n,
        "low": [1999.0] * n,
        "close": [2000.0] * n,
        "spread": [15.0] * n,
        "atr": [2.0] * n,
    })


def _cache(n: int = 600) -> dict:
    frame = _frame(n)
    return {
        "df": frame,
        "agents": ["trend"],
        "votes": np.zeros((n, 1), dtype=np.int8),
        "confs": np.zeros((n, 1), dtype=np.float32),
        "timeframe": "M15",
        "time_basis": "utc",
        "server_timezone": "Europe/Athens",
        "server_utc_offset_seconds": 7200,
    }


def _cfg() -> dict:
    return {
        "agents": {
            "ema_fast": 12,
            "ema_slow": 34,
            "rsi_period": 14,
            "atr_period": 14,
            "rsi_overbought": 70,
            "rsi_oversold": 30,
            "breakout_lookback": 24,
            "atr_sl_mult": 1.5,
            "atr_tp_mult": 3.0,
            "consensus_threshold": 0.3,
            "weight_trend": 1.1,
            "weight_momentum": 0.9,
            "weight_reversion": 0.4,
            "weight_breakout": 1.0,
            "weight_pullback": 0.6,
        },
        "risk": {
            "risk_percent_per_trade": 0.5,
            "fixed_lot": 0.0,
            "max_notional_leverage_per_position": 2.5,
            "max_positions": 2,
            "max_open_same_symbol": 1,
            "breakeven_atr": 1.0,
            "trailing_atr": 1.0,
            "trailing_step_atr": 0.25,
            "partial_close_enabled": True,
            "partial_close_at_r": 1.0,
            "partial_close_pct": 50.0,
            "time_stop_minutes": 0.0,
            "dead_market_atr_ratio": 0.62,
            "trading_hours_utc": [0, 24],
            "min_gap_seconds_between_same_symbol_trades": 300,
        },
    }


def _trades(rs, pnls=None) -> list[dict]:
    pnls = list(pnls if pnls is not None else [r * 100 for r in rs])
    rows = []
    for i, (r, pnl) in enumerate(zip(rs, pnls)):
        rows.append({
            "symbol": "XAUUSD", "side": 1, "entry_bar": i, "exit_bar": i + 1,
            "entry_time": f"2026-12-17 {i % 24:02d}:00:00",
            "exit_time": f"2026-12-18 {i % 24:02d}:00:00",
            "exit_why": "tp" if pnl > 0 else "sl",
            "r_multiple": float(r), "pnl": float(pnl),
            "pnl_gross": float(pnl), "commission": 0.0,
            "bars_held": 1, "session": "london", "regime": "normal_vol",
        })
    return rows


def _curve(nbars: int, pnls) -> list[float]:
    curve = [100000.0] * nbars
    equity = 100000.0
    for index, pnl in enumerate(pnls):
        if index < nbars:
            equity += float(pnl)
            curve[index] = equity
    if nbars:
        curve[-1] = equity
    return curve


def _market(baseline=None, candidate=None):
    calls = []

    def fake_replay(frame, info, cfg, votes, confs, names, weights, threshold,
                    **kwargs):
        variant = ("candidate" if float(cfg["agents"]["atr_tp_mult"]) == 4.0
                   else "baseline")
        calls.append({
            "variant": variant, "session_allow": kwargs.get("session_allow"),
            "start": kwargs.get("start"), "end": kwargs.get("end"),
            "spread_median": float(frame["spread"].median()),
            "spread_max": float(frame["spread"].max()),
            "commission": kwargs.get("commission_per_lot"),
            "slippage": kwargs.get("slippage_points"),
            "floor": kwargs.get("spread_floor_points"),
            "hours": list(cfg["risk"]["trading_hours_utc"]),
            "threshold": threshold,
        })
        chosen = candidate if variant == "candidate" else baseline
        if isinstance(chosen, dict):
            trades = copy.deepcopy(chosen["trades"])
        else:
            trades = copy.deepcopy(chosen or [])
        if callable(chosen):
            trades = copy.deepcopy(chosen(frame, kwargs))
        nbars = int(kwargs["end"]) - int(kwargs["start"])
        start_equity = kwargs.get("start_equity") or 100000.0
        curve = [float(start_equity)] * max(0, nbars)
        equity = float(start_equity)
        for index, trade in enumerate(trades):
            if index < len(curve):
                equity += float(trade.get("pnl") or 0.0)
                curve[index] = equity
        if curve:
            for index in range(len(curve)):
                if index >= len(trades):
                    curve[index] = equity
            curve[-1] = equity
        return {"trades": trades, "curve": curve,
                "start_equity": float(start_equity)}

    return fake_replay, calls


def _evaluate(baseline=None, candidate=None, *, cache=None, tick_stats=None,
              cfg=None):
    replay_fn, calls = _market(baseline, candidate)
    report = trial.evaluate(
        cache or _cache(), cfg or _cfg(), replay_fn=replay_fn,
        settings_fn=lambda symbol: {"point": 0.01, "digits": 2},
        tick_stats=tick_stats)
    return report, calls


# ------------------------------------------------------------------- window
def test_window_summary_uses_bars_strictly_after_the_cutoff():
    summary = trial.window_summary(_frame(600))
    assert summary["start_index"] == 480
    assert summary["bars"] == 120
    assert summary["warmup_bars"] == 480
    assert summary["period"] == ["2026-12-17 00:00:00",
                                 "2026-12-18 05:45:00"]


def test_window_summary_rejects_missing_fresh_bars_and_short_warmup():
    with pytest.raises(ValueError, match="strictly after"):
        trial.window_summary(_frame(100))
    with pytest.raises(ValueError, match="warmup"):
        trial.window_summary(_frame(200, start="2026-12-15 12:00"))


def test_collection_days_always_includes_warmup_before_the_cutoff():
    assert trial.collection_days("2026-12-17 00:10") >= 12
    assert trial.collection_days("2027-01-28 00:00") >= 54
    assert trial.collection_days("2027-02-15 00:00") > 60


def test_evaluation_is_refused_before_the_pre_registered_date():
    with pytest.raises(RuntimeError, match="2027-01-27"):
        trial.check_evaluation_open("2027-01-27 23:58:59")
    trial.check_evaluation_open("2027-01-27 23:59:00")
    trial.check_evaluation_open("2027-01-28 00:00:00")


# ------------------------------------------------------------------ variants
def test_apply_variant_changes_only_the_two_frozen_candidate_values():
    cfg = _cfg()
    original = copy.deepcopy(cfg)
    base = trial.apply_variant(cfg, "baseline")
    cand = trial.apply_variant(cfg, "candidate")
    assert cfg == original
    assert base["agents"]["atr_tp_mult"] == 3.0
    assert base["risk"]["trading_hours_utc"] == [0, 24]
    assert cand["agents"]["atr_tp_mult"] == 4.0
    assert cand["risk"]["trading_hours_utc"] == [7, 16]
    assert cand["agents"]["atr_sl_mult"] == base["agents"]["atr_sl_mult"]
    with pytest.raises(ValueError):
        trial.apply_variant(cfg, "other")


def test_apply_variant_fails_loudly_when_a_frozen_parameter_drifted():
    cfg = _cfg()
    cfg["agents"]["atr_sl_mult"] = 2.0
    with pytest.raises(ValueError, match="atr_sl_mult"):
        trial.apply_variant(cfg, "baseline")


@pytest.mark.parametrize("key,value", [
    ("ema_fast", 8),
    ("ema_slow", 50),
    ("rsi_period", 21),
    ("atr_period", 20),
    ("rsi_overbought", 75),
    ("rsi_oversold", 25),
    ("breakout_lookback", 30),
])
def test_apply_variant_fails_loudly_when_a_frozen_vote_input_drifted(
        key, value):
    cfg = _cfg()
    cfg["agents"][key] = value
    with pytest.raises(ValueError, match=key):
        trial.apply_variant(cfg, "candidate")


# ------------------------------------------------------------------ evaluate
def test_evaluate_replays_both_variants_with_pinned_costs_and_gates_pass():
    candidate = _trades([0.5] * 100, [100.0] * 100)
    baseline = _trades([-1.0] * 100, [-100.0] * 100)
    report, calls = _evaluate(baseline, candidate)

    assert report["trial_id"] == trial.TRIAL_ID
    assert report["period"] == ["2026-12-17 00:00:00",
                                "2026-12-18 05:45:00"]
    assert report["bars"] == 120
    assert report["decision"] == "pass"
    assert report["candidate"] is True
    by_gate = {row["name"]: row for row in report["gates"]}
    assert all(row["passed"] for row in report["gates"]
               if row["required"])
    assert by_gate["tick_spread_sensitivity"]["required"] is False
    assert by_gate["tick_spread_sensitivity"]["status"] == "not_applicable"

    assert len(calls) == 2
    base_call = next(row for row in calls if row["variant"] == "baseline")
    cand_call = next(row for row in calls if row["variant"] == "candidate")
    assert base_call["session_allow"] is None
    assert base_call["hours"] == [0, 24]
    assert cand_call["session_allow"] == {"london", "overlap"}
    assert cand_call["hours"] == [7, 16]
    for call in calls:
        assert call["start"] == 480
        assert call["end"] == 600
        assert call["commission"] == 7.0
        assert call["slippage"] == 2.0
        assert call["floor"] == 20.0

    assert report["candidate_metrics"]["trades"] == 100
    assert report["baseline_metrics"]["trades"] == 100
    assert report["candidate_metrics"]["expectancy_r"] == pytest.approx(0.5)
    assert report["baseline_metrics"]["expectancy_r"] == pytest.approx(-1.0)
    assert report["bootstrap_candidate_mean_r"]["n"] == 100
    assert report["bootstrap_candidate_mean_r"]["n_bootstrap"] == 5000
    assert report["bootstrap_candidate_mean_r"]["seed"] == 42
    assert report["bootstrap_candidate_mean_r"]["low"] > -0.05
    assert report["manifest"]["data"]["XAUUSD"]["bars"] == 120
    assert report["manifest"]["split"]["cache_tag"] == "trial1"
    script = report["manifest"]["inputs"]["evaluator_script"]
    assert script["source"] == "scripts/legacy_london_tp4.py"
    assert script["exists"] is True and script["sha256"]


def test_evaluate_fails_when_fewer_than_100_candidate_trades():
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100),
                          _trades([0.5] * 99, [100.0] * 99))
    assert report["decision"] == "fail"
    assert report["candidate"] is False
    gate = {row["name"]: row for row in report["gates"]}["min_closed_trades"]
    assert gate["passed"] is False
    assert gate["status"] == "fail"


def test_evaluate_gate_profit_factor_uses_the_usd_profit_factor():
    candidate = _trades([0.5] * 51 + [-0.5] * 49,
                        [100.0] * 51 + [-100.0] * 49)
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100), candidate)
    gate = {row["name"]: row for row in report["gates"]}["candidate_profit_factor"]
    assert report["candidate_metrics"]["expectancy_r"] > 0
    assert report["candidate_metrics"]["profit_factor"] < 1.10
    assert gate["passed"] is False
    assert report["decision"] == "fail"


def test_evaluate_fails_when_candidate_does_not_beat_baseline_expectancy():
    candidate = _trades([0.3] * 100, [100.0] * 100)
    baseline = _trades([0.5] * 100, [100.0] * 100)
    baseline[0]["r_multiple"] = -1.0
    baseline[0]["pnl"] = -100.0
    baseline[1:] = _trades([0.5] * 99, [100.0] * 99)
    report, _ = _evaluate(baseline, candidate)
    gate = {row["name"]: row for row in report["gates"]}[
        "candidate_beats_baseline_expectancy_r"]
    assert report["baseline_metrics"]["expectancy_r"] > \
        report["candidate_metrics"]["expectancy_r"]
    assert gate["passed"] is False


def test_evaluate_fails_when_candidate_drawdown_is_not_lower():
    candidate = _trades([-1.0] + [0.3] * 99, [-100.0] + [100.0] * 99)
    baseline = _trades([0.1] * 100, [10.0] * 100)
    report, _ = _evaluate(baseline, candidate)
    gate = {row["name"]: row for row in report["gates"]}[
        "candidate_lower_max_drawdown"]
    assert report["candidate_metrics"]["max_drawdown"] >= \
        report["baseline_metrics"]["max_drawdown"]
    assert gate["passed"] is False


def test_evaluate_fails_when_bootstrap_ci_lower_is_not_above_minus_0_05():
    candidate = _trades([1.0] * 50 + [-0.9] * 50,
                        [100.0] * 50 + [-90.0] * 50)
    baseline = _trades([-1.0] * 100, [-100.0] * 100)
    report, _ = _evaluate(baseline, candidate)
    gate = {row["name"]: row for row in report["gates"]}[
        "candidate_bootstrap_ci_lower"]
    assert report["candidate_metrics"]["expectancy_r"] > 0
    assert report["bootstrap_candidate_mean_r"]["low"] <= -0.05
    assert gate["passed"] is False
    assert report["decision"] == "fail"


def test_evaluate_fails_when_positive_expectancy_is_not_above_zero():
    candidate = _trades([-0.5] * 100, [-100.0] * 100)
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100), candidate)
    gate = {row["name"]: row for row in report["gates"]}[
        "positive_candidate_expectancy_r"]
    assert gate["passed"] is False


def test_tick_median_sensitivity_gate_fails_when_candidate_turns_negative():
    from scripts.tick_spread_audit import bar_server_epochs, server_zone

    cache = _cache()
    fresh = cache["df"].iloc[480:].reset_index(drop=True)
    zone = server_zone("Europe/Athens")
    tick_stats = pd.DataFrame({
        "server_bar": bar_server_epochs(fresh, zone),
        "spread_median": [50.0] * len(fresh),
        "tick_count": [10] * len(fresh),
    })

    def tick_candidate(frame, kwargs):
        if float(frame["spread"].max()) > 20.0:
            return _trades([-0.5] * 100, [-100.0] * 100)
        return _trades([0.5] * 100, [100.0] * 100)

    report, calls = _evaluate(
        _trades([-1.0] * 100, [-100.0] * 100), tick_candidate,
        cache=cache, tick_stats=tick_stats)
    gate = {row["name"]: row for row in report["gates"]}[
        "tick_spread_sensitivity"]
    assert report["tick_spread_sensitivity"]["covered_bars"] == 120
    assert report["tick_spread_sensitivity"]["coverage_pct"] == 100.0
    assert gate["required"] is True
    assert gate["passed"] is False
    assert report["decision"] == "fail"
    tick_calls = [call for call in calls if call["spread_max"] == 50.0]
    assert len(tick_calls) == 1 and tick_calls[0]["variant"] == "candidate"


def test_tick_median_sensitivity_gate_passes_with_positive_candidate():
    from scripts.tick_spread_audit import bar_server_epochs

    cache = _cache()
    fresh = cache["df"].iloc[480:].reset_index(drop=True)
    tick_stats = pd.DataFrame({
        "server_bar": bar_server_epochs(fresh),
        "spread_median": [50.0] * len(fresh),
        "tick_count": [10] * len(fresh),
    })
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100),
                          _trades([0.5] * 100, [100.0] * 100),
                          cache=cache, tick_stats=tick_stats)
    gate = {row["name"]: row for row in report["gates"]}[
        "tick_spread_sensitivity"]
    assert gate["required"] is True and gate["passed"] is True
    assert report["decision"] == "pass"


# ---------------------------------------------------------------- collection
def test_collect_refuses_before_the_cutoff():
    with pytest.raises(RuntimeError, match="cutoff"):
        trial.collect_trial(
            now="2026-12-16 23:59:00",
            fetch_fn=lambda *args: _frame(600),
            signals_fn=lambda days: None,
            load_signals_fn=lambda *args: _cache())
    with pytest.raises(RuntimeError, match="cutoff"):
        trial.collect_trial(
            now="2026-12-16 12:00:00",
            fetch_fn=lambda *args: _frame(600),
            signals_fn=lambda days: None,
            load_signals_fn=lambda *args: _cache())


def test_collect_fetches_after_cutoff_then_builds_and_validates_signals():
    calls = []

    def fetch(symbol, days, timeframe, tag):
        calls.append(("fetch", symbol, days, timeframe, tag))
        return _frame(600)

    def signals(days):
        calls.append(("signals", days))

    def load_signals(symbol, timeframe, tag):
        calls.append(("load", symbol, timeframe, tag))
        return _cache(600)

    info = trial.collect_trial(
        now="2026-12-17 00:10", fetch_fn=fetch, signals_fn=signals,
        load_signals_fn=load_signals)
    assert info["bars"] == 600
    assert info["fresh_bars"] == 120
    assert info["period"] == ["2026-12-17 00:00:00",
                              "2026-12-18 05:45:00"]
    assert info["cache_tag"] == "trial1"
    assert info["source_basis"] == "utc"
    assert info["data_fingerprint"] == manifest.data_fingerprint(
        _cache(600)["df"].iloc[480:])
    assert calls[0][0] == "fetch" and calls[1][0] == "signals"
    assert calls[2][0] == "load"
    assert calls[0][2] >= 12


def test_collect_stops_before_building_signals_when_no_fresh_bars_exist():
    called = []
    with pytest.raises(ValueError, match="strictly after"):
        trial.collect_trial(
            now="2026-12-17 00:10",
            fetch_fn=lambda *args: _frame(100),
            signals_fn=lambda days: called.append("signals"),
            load_signals_fn=lambda *args: _cache())
    assert called == []


def test_collect_rejects_a_non_utc_signal_cache():
    bad = _cache(600)
    bad["time_basis"] = "server"
    with pytest.raises(ValueError, match="UTC"):
        trial.collect_trial(
            now="2026-12-17 00:10",
            fetch_fn=lambda *args: _frame(600),
            signals_fn=lambda days: None,
            load_signals_fn=lambda *args: bad)


# ---------------------------------------------------------------- recording
def _register_pending(path, *, code_digest: str) -> None:
    pending = trials.new_trial(
        trial_id=trial.TRIAL_ID,
        created_at="2026-12-16T10:50:00Z",
        hypothesis=trial.HYPOTHESIS,
        family=trial.FAMILY,
        symbols=["XAUUSD"],
        timeframe="M15",
        period=["2026-12-16 23:59:00", "2027-01-27 23:59:00"],
        data_fingerprint="pending-forward-bars:strictly-after-2026-12-16T23:59:00Z",
        code_digest=code_digest,
        config={"protocol": "docs"},
        seeds=[42],
        decision="pending",
    )
    trials.register_trial(pending, path=str(path))


def test_record_evaluation_appends_revision_and_refuses_a_second_record(
        tmp_path):
    path = tmp_path / "trials.jsonl"
    _register_pending(path, code_digest=manifest.source_digest(trial.ROOT))
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100),
                          _trades([0.5] * 100, [100.0] * 100))
    updated = trial.record_evaluation(report, path=str(path),
                                      now="2027-01-28 00:05")
    assert updated["trial_id"] == trial.TRIAL_ID
    assert updated["revision"] == 2
    assert updated["decision"] == "pass"
    assert updated["metrics"]["candidate"]["trades"] == 100
    assert updated["metrics"]["baseline"]["trades"] == 100
    assert updated["metrics"]["bootstrap_candidate_mean_r"]["low"] > -0.05
    assert updated["gate"]["candidate"] is True
    assert updated["gate"]["gates"][0]["name"] == "min_closed_trades"
    assert updated["data_fingerprint"] == \
        report["manifest"]["data"]["XAUUSD"]["sha256"]
    assert updated["code_digest"] == \
        report["manifest"]["code"]["source_sha256"]
    assert updated["period"] == report["period"]
    assert len(trials.load_trials(path=str(path))) == 1
    assert len(trials.load_history(path=str(path))) == 2
    with pytest.raises(RuntimeError, match="already"):
        trial.record_evaluation(report, path=str(path),
                                now="2027-01-28 00:06")


def test_record_evaluation_refuses_before_the_evaluation_date(tmp_path):
    path = tmp_path / "trials.jsonl"
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100),
                          _trades([0.5] * 100, [100.0] * 100))
    with pytest.raises(RuntimeError, match="2027-01-27"):
        trial.record_evaluation(report, path=str(path),
                                now="2027-01-27 23:58:59")


def test_record_evaluation_refuses_report_from_drifted_source(tmp_path):
    path = tmp_path / "trials.jsonl"
    _register_pending(path, code_digest="registered-digest")
    report, _ = _evaluate(_trades([-1.0] * 100, [-100.0] * 100),
                          _trades([0.5] * 100, [100.0] * 100))
    with pytest.raises(RuntimeError, match="code digest"):
        trial.record_evaluation(report, path=str(path),
                                now="2027-01-28 00:05")
    assert len(trials.load_history(path=str(path))) == 1
    assert trials.load_trials(path=str(path))[0]["decision"] == "pending"


# ------------------------------------------------------------- source guard
def test_source_digest_guard_accepts_matching_pending_trial(tmp_path,
                                                             monkeypatch):
    path = tmp_path / "trials.jsonl"
    _register_pending(path, code_digest="digest-abc")
    monkeypatch.setattr(trial.repro, "source_digest",
                        lambda root: "digest-abc")
    assert trial.check_source_digest(root="ignored", path=str(path)) == \
        "digest-abc"


def test_source_digest_guard_refuses_drifted_source(tmp_path, monkeypatch):
    path = tmp_path / "trials.jsonl"
    _register_pending(path, code_digest="registered-digest")
    monkeypatch.setattr(trial.repro, "source_digest",
                        lambda root: "drifted-digest")
    with pytest.raises(RuntimeError, match="source digest drift"):
        trial.check_source_digest(root="ignored", path=str(path))


def test_source_digest_guard_refuses_missing_trial(tmp_path, monkeypatch):
    monkeypatch.setattr(trial.repro, "source_digest", lambda root: "digest")
    with pytest.raises(RuntimeError, match="missing from the registry"):
        trial.check_source_digest(path=str(tmp_path / "missing.jsonl"))


def test_source_digest_guard_refuses_registration_without_digest(
        tmp_path, monkeypatch):
    path = tmp_path / "trials.jsonl"
    _register_pending(path, code_digest="")
    monkeypatch.setattr(trial.repro, "source_digest", lambda root: "digest")
    with pytest.raises(RuntimeError, match="no registered code_digest"):
        trial.check_source_digest(path=str(path))


def test_evaluate_cli_refuses_source_digest_drift_without_touching_caches(
        monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise AssertionError("cache/config must not be touched on drift")

    def drift(*args, **kwargs):
        raise RuntimeError("source digest drift: frozen source changed")

    monkeypatch.setattr(trial, "check_source_digest", drift)
    monkeypatch.setattr(trial, "load_pinned_config", fail)
    monkeypatch.setattr(trial, "collect_trial", fail)
    monkeypatch.setattr(trial.bt, "load_signals", fail)
    with pytest.raises(SystemExit) as exc:
        trial.main(["evaluate"], now_fn=lambda: "2027-01-28 00:05")
    assert exc.value.code != 0
    assert "source digest drift" in capsys.readouterr().err


def test_status_payload_reports_source_digest_and_cache_files(
        monkeypatch, tmp_path):
    digest = "current-digest"
    row = {"trial_id": trial.TRIAL_ID, "decision": "pending",
           "code_digest": digest}
    monkeypatch.setattr(trial.trial_registry, "load_trials",
                        lambda path=None: [row])
    monkeypatch.setattr(trial.repro, "source_digest", lambda root: digest)
    monkeypatch.setattr(trial.bt, "bars_path",
                        lambda *args, **kwargs: str(tmp_path / "bars.csv"))
    monkeypatch.setattr(trial.bt, "signals_path",
                        lambda *args, **kwargs: str(tmp_path / "sig.pkl"))
    payload = trial._status_payload(now="2026-12-17 00:15")
    assert payload["registered"] is True
    assert payload["decision"] == "pending"
    assert payload["source_digest_matches"] is True
    assert payload["bar_cache_exists"] is False
    assert payload["signal_cache_exists"] is False
    (tmp_path / "sig.pkl").write_bytes(b"x")
    assert trial._status_payload(now="2026-12-17 00:15")[
        "signal_cache_exists"] is True
    row["code_digest"] = "different-digest"
    assert trial._status_payload(now="2026-12-17 00:15")[
        "source_digest_matches"] is False


def test_evaluation_inputs_refresh_ticks_online_and_reuse_offline(
        monkeypatch, tmp_path):
    cache = _cache(600)
    monkeypatch.setattr(trial, "load_pinned_config", lambda path: _cfg())
    monkeypatch.setattr(trial, "collect_trial",
                        lambda **kwargs: {"fresh_bars": 1})
    monkeypatch.setattr(trial, "COLLECTION_OUT",
                        str(tmp_path / "collection.json"))
    monkeypatch.setattr(trial.bt, "load_signals", lambda *a, **k: cache)
    monkeypatch.setattr(trial, "check_cache_fresh", lambda *a, **k: None)
    stats_path = tmp_path / "ticks.csv"
    stats_path.write_text("server_bar,tick_count,spread_median\n",
                          encoding="utf-8")
    monkeypatch.setattr(trial, "TICK_STATS_OUT", str(stats_path))
    calls = []

    def fake_load_ticks(cache_arg, path, *, refresh):
        calls.append(refresh)
        return pd.DataFrame({"server_bar": [1], "tick_count": [1],
                             "spread_median": [25.0]}), []

    monkeypatch.setattr(trial, "_load_ticks", fake_load_ticks)
    now = pd.Timestamp("2027-01-28 00:05")
    online = SimpleNamespace(config="cfg", days=None, offline=False,
                             tick_stats=None, refresh_ticks=False)
    cfg, loaded, stats, missing, used_path = \
        trial._prepare_evaluation_inputs(online, now)
    assert calls == [True]
    assert cfg == _cfg()
    assert loaded is cache
    assert stats is not None and missing == []
    assert used_path == str(stats_path)

    offline = SimpleNamespace(config="cfg", days=None, offline=True,
                              tick_stats=None, refresh_ticks=False)
    trial._prepare_evaluation_inputs(offline, now)
    assert calls == [True, False]

    stats_path.unlink()
    _, _, stats, _, _ = trial._prepare_evaluation_inputs(offline, now)
    assert calls == [True, False]
    assert stats is None


def test_evaluation_refuses_a_stale_partial_cache():
    cache = _cache(600)  # last bar 2026-12-18 05:45
    with pytest.raises(RuntimeError, match="stale"):
        trial.check_cache_fresh(cache, now="2027-01-27 23:59:00")
    trial.check_cache_fresh(cache, now="2026-12-18 08:00:00")


def _current_branch() -> str:
    import subprocess
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=trial.ROOT, capture_output=True, text=True, check=True)
    except Exception:                                # noqa: BLE001
        return ""
    return out.stdout.strip()


def test_registered_pending_trial_matches_the_frozen_identifier():
    rows = {row["trial_id"]: row
            for row in trials.load_trials()}
    assert trial.TRIAL_ID in rows
    row = rows[trial.TRIAL_ID]
    assert row["decision"] == "pending"
    assert row["family"] == trial.FAMILY
    assert row["hypothesis"] == trial.HYPOTHESIS
    if row["decision"] == "pending":
        if row["code_digest"] == manifest.source_digest(trial.ROOT):
            assert trial.check_source_digest() == row["code_digest"]
        else:
            # An isolated feature branch may intentionally carry different
            # code, but main must keep the pending trial's frozen source, and
            # the registered trial must refuse to run on a drifted tree.
            assert _current_branch() not in ("main", "master"), (
                "frozen pending trial source drifted on main")
            with pytest.raises(RuntimeError, match="source digest drift"):
                trial.check_source_digest()


def test_evaluate_cli_refuses_before_the_evaluation_date_without_touching_caches(
        monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise AssertionError("cache/config must not be touched before the date")

    monkeypatch.setattr(trial, "load_pinned_config", fail)
    monkeypatch.setattr(trial.bt, "load_signals", fail)
    with pytest.raises(SystemExit) as exc:
        trial.main(["evaluate"], now_fn=lambda: "2027-01-27 23:58:00")
    assert exc.value.code != 0
    assert "2027-01-27" in capsys.readouterr().err


def test_load_ticks_fails_loudly_when_any_chunk_fetch_fails(
        monkeypatch, tmp_path):
    from scripts import tick_spread_audit

    def fake_fetch(symbol, start, end, *, chunk_hours=6.0, zone=None):
        return pd.DataFrame(), ["2026-12-17 00:00:00"]

    monkeypatch.setattr(tick_spread_audit, "fetch_tick_stats", fake_fetch)
    stats_path = tmp_path / "ticks.csv"
    with pytest.raises(RuntimeError, match="tick archive fetch failed"):
        trial._load_ticks(_cache(), str(stats_path), refresh=True)
    assert not stats_path.exists()


def test_load_ticks_writes_stats_when_fetch_completes(monkeypatch, tmp_path):
    from scripts import tick_spread_audit

    def fake_fetch(symbol, start, end, *, chunk_hours=6.0, zone=None):
        return pd.DataFrame({"server_bar": [1], "tick_count": [5],
                             "spread_median": [30.0]}), []

    monkeypatch.setattr(tick_spread_audit, "fetch_tick_stats", fake_fetch)
    stats_path = tmp_path / "ticks.csv"
    stats, missing = trial._load_ticks(_cache(), str(stats_path), refresh=True)
    assert missing == []
    assert len(stats) == 1
    assert stats_path.exists()


def test_bootstrap_interval_is_deterministic_and_constant_for_constant_r():
    result = trial.bootstrap_candidate_ci([0.25] * 100)
    assert result["low"] == pytest.approx(0.25)
    assert result["high"] == pytest.approx(0.25)
    assert result["n_bootstrap"] == 5000
    assert result["seed"] == 42
    assert result["block_size"] == 1
    first = trial.bootstrap_candidate_ci([1.0] * 50 + [-0.4] * 50)
    second = trial.bootstrap_candidate_ci([1.0] * 50 + [-0.4] * 50)
    assert first == second
