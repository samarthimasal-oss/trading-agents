"""Tests for the append-only research trial registry."""
from __future__ import annotations

import json

import pytest

from research import trials


def _trial(**overrides):
    payload = dict(
        hypothesis="weights beat the baseline on the holdout",
        family="tuning",
        symbols=["XAUUSD", "EURUSD"],
        timeframe="M15",
        period=["2025-01-01T00:00:00", "2025-06-01T00:00:00"],
        data_fingerprint="data-sha",
        code_digest="code-sha",
        config={"winner": "baseline"},
        seeds=[1, 2],
        metrics={"trades": 120, "pnl": 250.0},
        gate={"approved": False},
        decision="pending",
        trial_id="2026-01-01-tuning-weights",
        created_at="2026-01-01T00:00:00Z",
    )
    payload.update(overrides)
    return trials.new_trial(**payload)


def _study_report(*, approved=False, winner="trend_hi:thr0.30:dead0.62:live"):
    return {
        "generated": "2026-01-01 10:00",
        "timeframe": "M15",
        "symbols": ["XAUUSD", "EURUSD"],
        "winner": {"label": winner, "preset": "trend_hi"},
        "holdout": {
            winner: {"metrics": {"trades": 200, "pnl": -50.0,
                                 "profit_factor": 0.9,
                                 "win_rate_pct": 44.0,
                                 "avg_pnl_per_trade": -0.25,
                                 "max_drawdown_sum_per_symbol": 60.0}},
        },
        "gates": [{"name": "holdout_pnl_positive", "passed": approved,
                   "detail": "$-50 < $0"}],
        "approved": approved,
        "reason": "",
        "suggestion": {"agents": {"consensus_threshold": 0.3}},
        "costs": {"commission_per_lot_round_turn": 3.5},
        "top_k": 12,
        "frequency_floor_per_1000_bars": 120.0,
        "min_holdout_pf": 1.05,
        "min_holdout_expectancy": 0.0,
        "split": {"train_start": 210, "train_end": 800},
        "manifest": {
            "timeframe": "M15",
            "symbols": ["XAUUSD", "EURUSD"],
            "code": {"source_sha256": "code-sha"},
            "data": {
                "XAUUSD": {"sha256": "xau-sha",
                           "first": "2025-01-01T00:00:00",
                           "last": "2025-06-01T00:00:00"},
                "EURUSD": {"sha256": "eur-sha",
                           "first": "2025-01-02T00:00:00",
                           "last": "2025-05-30T00:00:00"},
            },
        },
    }


# ------------------------------------------------------------------- schema
def test_new_trial_is_valid_and_pending_by_default():
    trial = _trial(decision="pending")
    assert trial["schema_version"] == trials.SCHEMA_VERSION
    assert trial["revision"] == 1
    assert trial["symbols"] == ["XAUUSD", "EURUSD"]
    assert trial["seeds"] == [1, 2]
    assert trials.validate_trial(trial) == []


@pytest.mark.parametrize("field", ["hypothesis", "family", "data_fingerprint",
                                   "code_digest", "metrics", "gate"])
def test_validation_reports_missing_fields(field):
    trial = _trial()
    trial.pop(field)
    assert any(field in error for error in trials.validate_trial(trial))


def test_new_trial_rejects_empty_hypothesis_and_bad_decision():
    with pytest.raises(ValueError, match="hypothesis"):
        _trial(hypothesis="  ")
    with pytest.raises(ValueError, match="decision"):
        _trial(decision="maybe")


# ---------------------------------------------------------------- registry
def test_register_update_and_load_latest_revision(tmp_path):
    path = tmp_path / "trials.jsonl"
    trial = _trial()
    assert trials.register_trial(trial, path=str(path))["revision"] == 1
    with pytest.raises(ValueError, match="already exists"):
        trials.register_trial(trial, path=str(path))

    updated = trials.update_trial(
        trial["trial_id"], {"metrics": {"trades": 130, "pnl": 300.0}},
        path=str(path), decision="pass", notes="holdout cleared")
    assert updated["revision"] == 2
    assert updated["decision"] == "pass"
    assert updated["notes"] == "holdout cleared"

    latest = trials.load_trials(path=str(path))
    assert len(latest) == 1
    assert latest[0]["revision"] == 2
    assert latest[0]["metrics"]["pnl"] == pytest.approx(300.0)
    assert len(trials.load_history(path=str(path))) == 2

    summary = trials.summary_trials(latest)
    assert summary["total"] == 1
    assert summary["by_decision"] == {"pass": 1}
    assert summary["pending"] == []
    with pytest.raises(KeyError, match="unknown trial"):
        trials.update_trial("missing", {}, path=str(path))


def test_registry_ignores_corrupt_lines(tmp_path):
    path = tmp_path / "trials.jsonl"
    trial = _trial()
    path.write_text(json.dumps(trial) + "\nnot-json\n", encoding="utf-8")
    rows = trials.load_trials(path=str(path))
    assert len(rows) == 1
    assert rows[0]["trial_id"] == trial["trial_id"]


# ---------------------------------------------------------------- reporting
def test_outcome_from_report_maps_gates_and_decision():
    outcome = trials.outcome_from_report(_study_report(approved=True))
    assert outcome["decision"] == "pass"
    assert outcome["gate"]["approved"] is True
    assert outcome["gate"]["gates"][0]["name"] == "holdout_pnl_positive"
    assert outcome["metrics"]["trades"] == 200
    assert outcome["metrics"]["pnl"] == pytest.approx(-50.0)
    assert "approved" not in outcome["metrics"]

    failed = trials.outcome_from_report(_study_report(approved=False))
    assert failed["decision"] == "fail"


def test_trial_from_study_report_carries_reproducibility_fields():
    trial = trials.trial_from_study_report(
        _study_report(), family="tuning", created_at="2026-01-01T00:00:00Z")
    assert trials.validate_trial(trial) == []
    assert trial["symbols"] == ["XAUUSD", "EURUSD"]
    assert trial["period"] == ["2025-01-01T00:00:00", "2025-06-01T00:00:00"]
    assert trial["code_digest"] == "code-sha"
    assert trial["data_fingerprint"]
    assert trial["decision"] == "fail"
    assert trial["config"]["winner"].startswith("trend_hi")
    assert trial["config"]["costs"]["commission_per_lot_round_turn"] == 3.5


def test_trial_from_study_report_falls_back_to_split_dates():
    report = _study_report()
    report["manifest"] = {"code": {"source_sha256": "code-sha"}}
    report["split_dates"] = {
        "train": {"start": "2025-01-01", "end": "2025-03-01"},
        "validation": {"start": "2025-03-02", "end": "2025-05-01"},
        "holdout": {"start": "2025-05-02", "end": "2025-06-01"},
    }
    trial = trials.trial_from_study_report(report)
    assert trial["period"] == ["2025-01-01", "2025-06-01"]


def test_record_study_report_appends_a_revision_for_a_repeat(tmp_path):
    path = tmp_path / "trials.jsonl"
    first = trials.record_study_report(_study_report(), path=str(path))
    second = trials.record_study_report(_study_report(), path=str(path))
    assert first["trial_id"] == second["trial_id"]
    assert first["revision"] == 1
    assert second["revision"] == 2
    assert len(trials.load_history(path=str(path))) == 2


# --------------------------------------------------------------------- CLI
def test_cli_register_list_and_summary(tmp_path, capsys):
    path = tmp_path / "trials.jsonl"
    source = tmp_path / "trial.json"
    source.write_text(json.dumps(_trial()), encoding="utf-8")

    assert trials.main(["--path", str(path), "register", str(source)]) == 0
    assert trials.main(["--path", str(path), "list"]) == 0
    listed = capsys.readouterr().out
    assert "2026-01-01-tuning-weights" in listed

    assert trials.main(["--path", str(path), "summary"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["total"] == 1
    assert summary["by_decision"] == {"pending": 1}
