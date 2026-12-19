"""Tests for the read-only AI-veto status service."""
from __future__ import annotations

import json
import os
import pickle

from api.services.ai_service import AIService


class _Model:
    def __init__(self, probability: float = 0.6):
        self.probability = probability

    def predict_proba(self, rows):
        return [[1.0 - self.probability, self.probability] for _ in rows]


def _meta(auc: float = 0.62) -> dict:
    return {
        "version": "test-veto",
        "feature_names": ["atr_ratio", "adx"],
        "threshold": 0.55,
        "trained_at": "2026-01-01T00:00:00Z",
        "positive_class": 1,
        "oos": {"auc": auc, "trades": 400, "period": "test"},
    }


def _write(tmp_path, auc: float = 0.62):
    model = tmp_path / "model.joblib"
    metadata = tmp_path / "model.json"
    with open(model, "wb") as handle:
        pickle.dump(_Model(), handle)
    metadata.write_text(json.dumps(_meta(auc)), encoding="utf-8")
    return str(model), str(metadata)


def test_disabled_status_has_no_live_influence(tmp_path):
    service = AIService(tmp_path, lambda: {"ai": {"enabled": False}})
    status = service.status()

    assert status["enabled"] is False
    assert status["loaded"] is False
    assert status["role"] == "reject-only"
    assert status["live"]["available"] is False
    assert status["config_error"] == ""
    assert os.path.isabs(status["model_path"])
    assert status["model_path"].endswith("ai_veto.joblib")


def test_enabled_model_exposes_the_metadata_gate(tmp_path):
    model, metadata = _write(tmp_path)
    config = {"ai": {"enabled": True, "model_path": model,
                     "metadata_path": metadata}}
    status = AIService(tmp_path, lambda: config).status()

    assert status["enabled"] is True
    assert status["loaded"] is True
    assert status["version"] == "test-veto"
    assert status["threshold"] == 0.55
    assert status["oos"]["auc"] == 0.62
    assert status["oos"]["trades"] == 400
    assert status["trained_at"] == "2026-01-01T00:00:00Z"
    assert status["feature_names"] == ["atr_ratio", "adx"]
    assert status["error"] == ""


def test_low_oos_auc_is_refused_and_fail_closed_is_visible(tmp_path):
    model, metadata = _write(tmp_path, auc=0.50)
    config = {"ai": {"enabled": True, "model_path": model,
                     "metadata_path": metadata}}
    status = AIService(tmp_path, lambda: config).status()

    assert status["enabled"] is True
    assert status["loaded"] is False
    assert status["fail_closed"] is True
    assert "AUC" in status["error"]


def test_config_read_failure_is_reported_not_raised(tmp_path):
    def broken():
        raise RuntimeError("config unreadable")

    status = AIService(tmp_path, broken).status()
    assert status["enabled"] is False
    assert status["config_error"] == "config unreadable"


def test_live_snapshot_merges_runner_counters(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "live.json").write_text(json.dumps({
        "ts": 1000.0,
        "mode": "dry-run",
        "ai": {"evaluations": 7, "vetoes": 2, "allows": 5,
               "last_reason": "below threshold"},
        "v2": {"enabled": True, "approved": []},
    }), encoding="utf-8")
    service = AIService(tmp_path, lambda: {"ai": {"enabled": False}},
                        clock=lambda: 1030.0)

    live = service.status()["live"]
    assert live["available"] is True
    assert live["mode"] == "dry-run"
    assert live["age_seconds"] == 30.0
    assert live["stale"] is False
    assert live["ai"]["evaluations"] == 7
    assert live["v2"]["enabled"] is True

    stale = AIService(tmp_path, lambda: {"ai": {"enabled": False}},
                      clock=lambda: 2000.0).status()["live"]
    assert stale["age_seconds"] == 1000.0
    assert stale["stale"] is True


def test_missing_live_snapshot_is_labelled_unavailable(tmp_path):
    live = AIService(tmp_path, lambda: {"ai": {"enabled": False}}).status()["live"]
    assert live["available"] is False
    assert "has not been written" in live["reason"]
    assert live["ai"] is None
    assert live["stale"] is True


def test_corrupt_live_snapshot_reports_the_reason(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "live.json").write_text("{broken", encoding="utf-8")
    live = AIService(tmp_path, lambda: {"ai": {"enabled": False}}).status()["live"]
    assert live["available"] is False
    assert "unreadable" in live["reason"]
    assert live["ai"] is None


def test_non_object_live_snapshot_reports_the_reason(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "live.json").write_text("[]", encoding="utf-8")
    live = AIService(tmp_path, lambda: {"ai": {"enabled": False}}).status()["live"]
    assert live["available"] is False
    assert "unknown shape" in live["reason"]


def test_config_changes_rebuild_the_veto(tmp_path):
    config = {"ai": {"enabled": False}}
    service = AIService(tmp_path, lambda: config)
    assert service.status()["enabled"] is False

    config["ai"]["enabled"] = True
    status = service.status()
    assert status["enabled"] is True
    assert status["loaded"] is False
    assert "not found" in status["error"]
