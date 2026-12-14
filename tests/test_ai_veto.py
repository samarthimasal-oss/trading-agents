"""AI veto: reject-only, metadata-gated, fail-closed when enabled."""
from __future__ import annotations

import json
import pickle

from core.ai_veto import AIVeto


class _FakeModel:
    def __init__(self, probability: float = 0.8):
        self.probability = float(probability)

    def predict_proba(self, rows):
        p = self.probability
        return [[1.0 - p, p] for _ in rows]


def _meta(**overrides):
    data = {
        "version": "test-veto",
        "feature_names": ["atr_ratio", "adx"],
        "threshold": 0.6,
        "trained_at": "2026-01-01T00:00:00Z",
        "positive_class": 1,
        "oos": {"auc": 0.62, "trades": 400, "period": "test"},
    }
    data.update(overrides)
    return data


def _write(tmp_path, probability=0.8, meta=None):
    model = tmp_path / "model.pkl"
    with open(model, "wb") as fh:
        pickle.dump(_FakeModel(probability), fh)
    metadata = tmp_path / "model.json"
    metadata.write_text(json.dumps(meta if meta is not None else _meta()),
                        encoding="utf-8")
    return str(model), str(metadata)


def test_disabled_is_a_normal_allow():
    veto = AIVeto({"ai": {"enabled": False}})
    result = veto.evaluate({"anything": 1})
    assert result.allowed
    assert result.reason == "disabled"
    assert veto.status()["role"] == "reject-only"


def test_probability_above_threshold_allows(tmp_path):
    model, metadata = _write(tmp_path, 0.8)
    veto = AIVeto(enabled=True, model_path=model, metadata_path=metadata)
    result = veto.evaluate({"atr_ratio": 1.0, "adx": 25.0})
    assert veto.status()["loaded"]
    assert result.allowed
    assert result.probability == 0.8
    assert veto.status()["allows"] == 1


def test_probability_below_threshold_rejects(tmp_path):
    model, metadata = _write(tmp_path, 0.4)
    veto = AIVeto(enabled=True, model_path=model,
                  metadata_path=metadata, threshold=0.6)
    result = veto.evaluate({"atr_ratio": 1.0, "adx": 25.0})
    assert not result.allowed
    assert "below" in result.reason or "<" in result.reason
    assert veto.status()["vetoes"] == 1


def test_missing_features_fail_closed(tmp_path):
    model, metadata = _write(tmp_path)
    veto = AIVeto(enabled=True, model_path=model, metadata_path=metadata)
    result = veto.evaluate({"atr_ratio": 1.0})
    assert not result.allowed
    assert "missing model features" in result.reason


def test_missing_features_can_fail_open(tmp_path):
    model, metadata = _write(tmp_path)
    veto = AIVeto(enabled=True, model_path=model, metadata_path=metadata,
                  fail_closed=False)
    result = veto.evaluate({"atr_ratio": 1.0})
    assert result.allowed
    assert "fail-open" in result.reason


def test_metadata_without_oos_metrics_is_refused(tmp_path):
    model, metadata = _write(tmp_path, meta=_meta(oos={}))
    veto = AIVeto(enabled=True, model_path=model, metadata_path=metadata)
    assert not veto.status()["loaded"]
    assert not veto.evaluate({"atr_ratio": 1.0, "adx": 25.0}).allowed


def test_low_oos_auc_is_refused(tmp_path):
    model, metadata = _write(tmp_path, meta=_meta(oos={"auc": 0.50,
                                                       "trades": 400}))
    veto = AIVeto(enabled=True, model_path=model, metadata_path=metadata)
    assert not veto.status()["loaded"]
    assert "AUC" in veto.status()["error"]


def test_missing_model_is_visible_and_fail_open_is_possible(tmp_path):
    veto = AIVeto(enabled=True,
                  model_path=str(tmp_path / "absent.pkl"),
                  metadata_path=str(tmp_path / "absent.json"),
                  fail_closed=False)
    result = veto.evaluate({"atr_ratio": 1.0, "adx": 25.0})
    assert result.allowed
    assert "fail-open" in result.reason
    assert not veto.status()["loaded"]


def test_feature_vector_uses_the_model_contract():
    row = {"atr_ratio": 1.2, "adx": 30.0, "other": 99}
    vector = AIVeto.feature_vector(row, ["atr_ratio", "adx"])
    assert vector == {"atr_ratio": 1.2, "adx": 30.0}
