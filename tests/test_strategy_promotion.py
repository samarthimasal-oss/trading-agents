"""Promotion gate: only explicitly validated engines may reach live."""
from __future__ import annotations

import json

import pytest

from strategies.promotion import (
    approved_engines,
    evaluate_promotions,
    load_status,
    promotion_report,
    record_engine_status,
)


def _status(tmp_path, engine="smc", decision="pass", live=True,
            digest="abc123", trial="T-1"):
    path = tmp_path / "status.json"
    record_engine_status(engine, decision=decision, live=live,
                         trial_id=trial, code_digest=digest,
                         status_path=path, updated="2026-12-12")
    return path


def _cfg(engines):
    return {"strategies": {"live_engines": list(engines)}}


def test_no_explicit_engine_means_nothing_is_approved(tmp_path):
    path = _status(tmp_path)
    assert approved_engines(_cfg([]), path, current_digest="abc123") == set()
    report = promotion_report(_cfg([]), path, current_digest="abc123")
    assert report["approved"] == []


def test_matching_trial_and_digest_approves_only_that_engine(tmp_path):
    path = _status(tmp_path, engine="smc")
    approved = approved_engines(_cfg(["smc"]), path, current_digest="abc123")
    assert approved == {"smc"}
    rows = {row.engine: row for row in evaluate_promotions(
        _cfg(["smc", "trend"]), path, current_digest="abc123")}
    assert rows["smc"].approved
    assert not rows["trend"].approved


def test_digest_mismatch_refuses_promotion(tmp_path):
    path = _status(tmp_path)
    assert approved_engines(_cfg(["smc"]), path,
                            current_digest="different") == set()


def test_missing_running_digest_refuses_promotion(tmp_path):
    path = _status(tmp_path)
    assert approved_engines(_cfg(["smc"]), path, current_digest=None) == set()


def test_research_decision_or_live_false_refuses(tmp_path):
    research = _status(tmp_path, decision="research", live=False)
    assert approved_engines(_cfg(["smc"]), research,
                            current_digest="abc123") == set()
    not_live = _status(tmp_path, decision="pass", live=False)
    assert approved_engines(_cfg(["smc"]), not_live,
                            current_digest="abc123") == set()


def test_missing_status_file_refuses_everything(tmp_path):
    assert approved_engines(_cfg(["smc"]), tmp_path / "absent.json",
                            current_digest="abc123") == set()


def test_record_is_atomic_and_readable(tmp_path):
    path = _status(tmp_path, engine="trend", decision="fail", live=False,
                   digest="", trial="T-2")
    status = load_status(path)
    assert status["engines"]["trend"]["decision"] == "fail"
    assert json.loads(path.read_text(encoding="utf-8"))["updated"] == "2026-12-12"


def test_unknown_engine_and_invalid_decision_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        record_engine_status("nope", decision="pass", live=True,
                             trial_id="T", code_digest="d",
                             status_path=tmp_path / "s.json")
    with pytest.raises(ValueError):
        record_engine_status("trend", decision="maybe", live=True,
                             trial_id="T", code_digest="d",
                             status_path=tmp_path / "s.json")
