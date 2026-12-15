"""Calibrated AI setup veto.

The model may only answer one question: *should this already-selected setup be
rejected?*  It never chooses a direction, an entry, a stop, a target or a
size.  A missing model is a normal state (AI is off); an enabled model that
cannot be trusted fails closed.

Artifact contract
-----------------
``model_path``          pickled estimator with ``predict_proba``
``metadata_path``       JSON with:

    {
      "version": "xauusd-veto-2026-12-12",
      "feature_names": ["atr_ratio", "adx", ...],
      "threshold": 0.55,
      "trained_at": "2026-12-01T00:00:00Z",
      "positive_class": 1,
      "oos": {"auc": 0.58, "trades": 480, "period": "2026-06..2026-11"}
    }

The loader refuses a model whose metadata has no out-of-sample AUC, no
feature list, no training date or an AUC below ``min_oos_auc``.
"""
from __future__ import annotations

import json
import logging
import math
import os
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

log = logging.getLogger("ai_veto")

_REQUIRED_META = ("feature_names", "threshold", "trained_at", "oos")


@dataclass(frozen=True)
class AIVetoResult:
    allowed: bool
    probability: float | None
    threshold: float
    reason: str
    model_version: str = ""

    def as_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "probability": None if self.probability is None
            else round(self.probability, 4),
            "threshold": self.threshold,
            "reason": self.reason,
            "model_version": self.model_version,
        }


def _load_artifact(path: str):
    try:
        import joblib  # type: ignore
        return joblib.load(path)
    except Exception:                                # noqa: BLE001
        with open(path, "rb") as fh:
            return pickle.load(fh)


class AIVeto:
    def __init__(self, cfg: dict | None = None, *,
                 model_path: str | None = None,
                 metadata_path: str | None = None,
                 enabled: bool | None = None,
                 threshold: float | None = None,
                 fail_closed: bool | None = None,
                 min_oos_auc: float | None = None,
                 loader=None):
        section = dict(((cfg or {}).get("ai") or {}))
        self.enabled = bool(section.get("enabled", False)
                            if enabled is None else enabled)
        self.model_path = str(model_path or section.get("model_path")
                              or "models/ai_veto.joblib")
        self.metadata_path = str(
            metadata_path or section.get("metadata_path")
            or str(Path(self.model_path).with_suffix(".json")))
        self.threshold_override = (section.get("threshold")
                                   if threshold is None else threshold)
        self.fail_closed = bool(section.get("fail_closed", True)
                                if fail_closed is None else fail_closed)
        self.min_oos_auc = float(section.get("min_oos_auc", 0.55)
                                 if min_oos_auc is None else min_oos_auc)
        self._loader = loader or _load_artifact
        self._model = None
        self._metadata: dict = {}
        self._threshold = float(self.threshold_override or 0.55)
        self._version = ""
        self._error = ""
        self._loaded = False
        self._evaluations = 0
        self._vetoes = 0
        self._allows = 0
        self._last_reason = ""
        if self.enabled:
            self.load()

    # ------------------------------------------------------------------ loading
    def load(self) -> bool:
        """Load and validate the artifact; never raises."""
        self._loaded = False
        self._error = ""
        try:
            if not os.path.isfile(self.model_path):
                raise FileNotFoundError(f"model not found: {self.model_path}")
            if not os.path.isfile(self.metadata_path):
                raise FileNotFoundError(
                    f"metadata not found: {self.metadata_path}")
            with open(self.metadata_path, "r", encoding="utf-8") as fh:
                meta = json.load(fh)
            if not isinstance(meta, dict):
                raise ValueError("metadata must be a JSON object")
            missing = [key for key in _REQUIRED_META
                       if key not in meta or meta[key] in (None, "", [])]
            if missing:
                raise ValueError(
                    "metadata is missing " + ", ".join(missing))
            names = meta.get("feature_names")
            if not isinstance(names, list) or not names or not all(
                    isinstance(name, str) and name.strip() for name in names):
                raise ValueError("metadata.feature_names must be a non-empty "
                                 "list of strings")
            oos = meta.get("oos")
            if not isinstance(oos, dict):
                raise ValueError("metadata.oos must be an object")
            if oos.get("auc") is None:
                raise ValueError("metadata.oos.auc is required")
            auc = float(oos["auc"])
            if not math.isfinite(auc) or auc < self.min_oos_auc:
                raise ValueError(
                    f"OOS AUC {auc:.3f} is below the required "
                    f"{self.min_oos_auc:.3f}")
            trades = int(oos.get("trades") or 0)
            if trades <= 0:
                raise ValueError("metadata.oos.trades must be positive")
            model = self._loader(self.model_path)
            if not hasattr(model, "predict_proba"):
                raise ValueError("model has no predict_proba")
            self._model = model
            self._metadata = meta
            self._threshold = float(self.threshold_override
                                    or meta.get("threshold") or 0.55)
            self._version = str(meta.get("version") or "unversioned")
            self._loaded = True
            log.info("AI veto loaded: %s (AUC %.3f, threshold %.2f)",
                     self._version, auc, self._threshold)
            return True
        except Exception as exc:                     # noqa: BLE001
            self._model = None
            self._metadata = {}
            self._loaded = False
            self._error = str(exc)
            log.warning("AI veto unavailable: %s", exc)
            return False

    # ------------------------------------------------------------------ decision
    def evaluate(self, features: Mapping[str, Any] | None) -> AIVetoResult:
        """Return allow/reject for an already-selected setup."""
        self._evaluations += 1
        if not self.enabled:
            self._allows += 1
            return self._result(True, None, "disabled")
        if not self._loaded:
            return self._unavailable()
        names = list(self._metadata.get("feature_names") or [])
        values: list[float] = []
        missing: list[str] = []
        for name in names:
            value = (features or {}).get(name)
            try:
                number = float(value)
            except (TypeError, ValueError):
                missing.append(name)
                continue
            if not math.isfinite(number):
                missing.append(name)
                continue
            values.append(number)
        if missing:
            if self.fail_closed:
                self._vetoes += 1
                return self._result(
                    False, None,
                    "missing model features: " + ", ".join(missing[:6]))
            self._allows += 1
            return self._result(
                True, None, "missing features (fail-open): "
                + ", ".join(missing[:6]))
        try:
            proba = self._model.predict_proba([values])[0]
            index = int(self._metadata.get("positive_class", 1) or 0)
            index = max(0, min(index, len(proba) - 1))
            probability = float(proba[index])
        except Exception as exc:                     # noqa: BLE001
            return self._unavailable(str(exc))
        if probability < self._threshold:
            self._vetoes += 1
            return self._result(
                False, probability,
                f"model probability {probability:.3f} < "
                f"threshold {self._threshold:.3f}")
        self._allows += 1
        return self._result(
            True, probability,
            f"model probability {probability:.3f} >= "
            f"threshold {self._threshold:.3f}")

    def _unavailable(self, detail: str = "") -> AIVetoResult:
        reason = self._error or detail or "model unavailable"
        if self.fail_closed:
            self._vetoes += 1
            return self._result(False, None, f"AI veto unavailable: {reason}")
        self._allows += 1
        return self._result(True, None, f"AI veto unavailable (fail-open): {reason}")

    def _result(self, allowed: bool, probability: float | None,
                reason: str) -> AIVetoResult:
        self._last_reason = reason
        return AIVetoResult(allowed=bool(allowed), probability=probability,
                            threshold=self._threshold, reason=reason,
                            model_version=self._version)

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        oos = self._metadata.get("oos") or {}
        return {
            "enabled": self.enabled,
            "loaded": self._loaded,
            "model_path": self.model_path,
            "metadata_path": self.metadata_path,
            "version": self._version,
            "threshold": self._threshold,
            "fail_closed": self.fail_closed,
            "min_oos_auc": self.min_oos_auc,
            "oos": oos,
            "trained_at": str(self._metadata.get("trained_at") or ""),
            "feature_names": list(self._metadata.get("feature_names") or []),
            "error": self._error,
            "evaluations": self._evaluations,
            "vetoes": self._vetoes,
            "allows": self._allows,
            "last_reason": self._last_reason,
            "role": "reject-only",
        }

    @staticmethod
    def feature_vector(row: Mapping[str, Any],
                       feature_names: Iterable[str]) -> dict:
        """Select the model's feature contract from one feature row."""
        return {name: row.get(name) for name in feature_names}


__all__ = ["AIVeto", "AIVetoResult"]
