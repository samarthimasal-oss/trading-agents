"""Safety regressions for the legacy Flask dashboard runner control.

The FastAPI console already refuses live runner starts.  The legacy Flask
dashboard must enforce the same promotion gate instead of exposing a live
button that bypasses it.
"""
from __future__ import annotations

import json

import dashboard


class _FakeProc:
    pid = 424242


def _point_dashboard_at(dashboard_module, tmp_path, monkeypatch):
    monkeypatch.setattr(dashboard_module, "ROOT", str(tmp_path))
    monkeypatch.setattr(
        dashboard_module, "PID_FILE",
        str(tmp_path / "state" / "dashboard.json"))
    (tmp_path / "state").mkdir(parents=True, exist_ok=True)


def test_legacy_dashboard_refuses_live_runner_start(tmp_path, monkeypatch):
    _point_dashboard_at(dashboard, tmp_path, monkeypatch)

    def forbidden_popen(*args, **kwargs):
        raise AssertionError("live start must not spawn a runner")

    monkeypatch.setattr(dashboard.subprocess, "Popen", forbidden_popen)
    result = dashboard.start_runner("live")
    assert result["ok"] is False
    assert result["error"].startswith("live_disabled")
    assert not (tmp_path / "state" / "dashboard.json").exists()


def test_legacy_dashboard_api_start_returns_403_for_live(tmp_path,
                                                         monkeypatch):
    _point_dashboard_at(dashboard, tmp_path, monkeypatch)
    monkeypatch.setattr(
        dashboard.subprocess, "Popen",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("live start must not spawn a runner")))
    client = dashboard.app.test_client()
    response = client.post("/api/start", json={"mode": "live"})
    assert response.status_code == 403
    payload = response.get_json()
    assert payload["ok"] is False
    assert payload["error"].startswith("live_disabled")


def test_legacy_dashboard_dry_start_always_uses_dry_run_flag(tmp_path,
                                                              monkeypatch):
    _point_dashboard_at(dashboard, tmp_path, monkeypatch)
    captured = {}

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = list(cmd)
        captured["kwargs"] = kwargs
        return _FakeProc()

    monkeypatch.setattr(dashboard.subprocess, "Popen", fake_popen)
    try:
        result = dashboard.start_runner("dry")
        assert result == {"ok": True, "pid": 424242, "mode": "dry"}
        assert "--dry-run" in captured["cmd"]
        pid_file = tmp_path / "state" / "dashboard.json"
        assert pid_file.exists()
        assert json.loads(pid_file.read_text(encoding="utf-8"))["mode"] == "dry-run"
    finally:
        dashboard._runner_proc = None
