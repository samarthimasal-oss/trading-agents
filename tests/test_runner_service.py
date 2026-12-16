"""Regression tests for the dashboard's runner process tracking.

The 64-bit Windows bug these cover was live: ``pid_alive`` used the default
``ctypes`` return type, truncated the process HANDLE and reported every
process as dead.  The API then deleted its own pid file right after a start,
showed "stopped" while the runner worked, and allowed duplicate runners.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from api.errors import APIError
from api.services.runner_service import RunnerService, pid_alive


def _wait_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def test_pid_alive_detects_this_process_and_rejects_a_dead_one():
    assert pid_alive(os.getpid()) is True
    assert pid_alive(2_000_000_000) is False
    assert pid_alive(0) is False


def test_status_preserves_a_live_pid_file_and_refuses_a_second_start(tmp_path: Path):
    pid_file = tmp_path / "state" / "dashboard.json"
    pid_file.parent.mkdir(parents=True)
    pid_file.write_text(json.dumps({"pid": os.getpid(), "mode": "dry-run",
                                    "started": 1.0}), encoding="utf-8")
    service = RunnerService(root=tmp_path, pid_file=pid_file,
                            log_file=tmp_path / "run.log")

    status = service.status()
    assert status == {"pid": os.getpid(), "mode": "dry-run",
                      "started": 1.0, "stale": False}
    assert pid_file.exists()

    with pytest.raises(APIError) as excinfo:
        service.start()
    assert excinfo.value.code == "runner_already_running"


def test_status_clears_a_dead_pid_file(tmp_path: Path):
    pid_file = tmp_path / "state" / "dashboard.json"
    pid_file.parent.mkdir(parents=True)
    pid_file.write_text(json.dumps({"pid": 2_000_000_000,
                                    "mode": "dry-run",
                                    "started": 1.0}), encoding="utf-8")
    service = RunnerService(root=tmp_path, pid_file=pid_file,
                            log_file=tmp_path / "run.log")

    status = service.status()
    assert status["mode"] == "stopped"
    assert status["pid"] is None
    assert status["stale"] is True
    assert not pid_file.exists()


def test_start_tracks_and_stops_a_real_child_process(tmp_path: Path):
    (tmp_path / "main.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8")
    pid_file = tmp_path / "state" / "dashboard.json"
    service = RunnerService(root=tmp_path, pid_file=pid_file,
                            log_file=tmp_path / "run.log")

    started = service.start()
    assert started["mode"] == "dry-run"
    assert started["stale"] is False
    pid = started["pid"]
    assert pid and pid_alive(pid)
    assert pid_file.exists()

    stopped = service.stop()
    assert stopped["mode"] == "stopped"
    assert _wait_until(lambda: not pid_alive(pid))
    assert not pid_file.exists()


def test_start_passes_a_paper_config_to_the_child_process(tmp_path: Path):
    (tmp_path / "main.py").write_text(
        "import pathlib, sys, time\n"
        "pathlib.Path('argv.json').write_text(repr(sys.argv), encoding='utf-8')\n"
        "time.sleep(60)\n", encoding="utf-8")
    (tmp_path / "config.paper-candidate.json").write_text("{}", encoding="utf-8")
    pid_file = tmp_path / "state" / "dashboard.json"
    service = RunnerService(root=tmp_path, pid_file=pid_file,
                            log_file=tmp_path / "run.log")

    started = service.start(config_path="config.paper-candidate.json")
    assert started["config"] == "config.paper-candidate.json"
    argv_file = tmp_path / "argv.json"
    assert _wait_until(argv_file.exists)
    argv = argv_file.read_text(encoding="utf-8")
    assert "--config" in argv
    assert "config.paper-candidate.json" in argv
    assert "--dry-run" in argv
    service.stop()


def test_start_rejects_config_paths_outside_the_project_root(tmp_path: Path):
    service = RunnerService(root=tmp_path,
                            pid_file=tmp_path / "state" / "dashboard.json",
                            log_file=tmp_path / "run.log")
    for bad in ("../config.json", "sub/config.json", "evil.json",
                "config-missing.json", "config.json.bak"):
        with pytest.raises(APIError) as excinfo:
            service.start(config_path=bad)
        assert excinfo.value.code == "validation_error"
    assert not (tmp_path / "state" / "dashboard.json").exists()
