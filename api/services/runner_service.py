"""Process runner used by the dashboard.

Only DRY-RUN starts are exposed.  Live trading is intentionally not reachable
from this service: the walk-forward gate failed and no engine has been
promoted.  The class keeps the legacy pid-file protocol so the Flask
dashboard and a manually started runner remain visible.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from api.errors import APIError


def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int,
                                         ctypes.c_uint32]
        kernel32.GetExitCodeProcess.restype = ctypes.c_int
        kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p,
                                                ctypes.POINTER(ctypes.c_ulong)]
        kernel32.CloseHandle.restype = ctypes.c_int
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        # PROCESS_QUERY_LIMITED_INFORMATION is enough for GetExitCodeProcess;
        # WaitForSingleObject would need SYNCHRONIZE and fails with error 5.
        handle = kernel32.OpenProcess(0x1000, 0, int(pid))
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(
                    handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


class RunnerService:
    def __init__(self, root: str | Path, pid_file: str | Path,
                 log_file: str | Path, python: str | None = None):
        self.root = Path(root)
        self.pid_file = Path(pid_file)
        self.log_file = Path(log_file)
        self.python = python or sys.executable
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ status
    def status(self) -> dict:
        with self._lock:
            state: dict = {"mode": "stopped", "pid": None, "started": None,
                           "stale": False}
            if self.pid_file.exists():
                try:
                    loaded = json.loads(self.pid_file.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        state.update(loaded)
                except (OSError, ValueError):
                    state["stale"] = True
            pid = state.get("pid")
            if pid and not pid_alive(int(pid)):
                state.update({"mode": "stopped", "pid": None, "started": None,
                              "stale": True})
                try:
                    self.pid_file.unlink()
                except OSError:
                    pass
            return state

    # ------------------------------------------------------------------- start
    def _resolve_config(self, config_path: str | None) -> str | None:
        """Allow only a config*.json file directly under the project root."""
        if not config_path:
            return None
        name = str(config_path).strip()
        if (name != os.path.basename(name) or ".." in name
                or not name.startswith("config") or not name.endswith(".json")):
            raise APIError(422, "validation_error",
                           "config must be a config*.json file in the project root")
        if not (self.root / name).is_file():
            raise APIError(422, "validation_error",
                           f"config file not found: {name}")
        return name

    def start(self, dry_run: bool = True,
              config_path: str | None = None) -> dict:
        if not dry_run:
            raise APIError(403, "live_disabled",
                           "live runner start is disabled until the walk-forward "
                           "gate passes and an engine is promoted")
        with self._lock:
            current = self.status()
            if current.get("mode") not in (None, "stopped") or current.get("pid"):
                raise APIError(409, "runner_already_running",
                               "a runner is already active",
                               {"mode": current.get("mode"), "pid": current.get("pid")})
            config_name = self._resolve_config(config_path)
            self.pid_file.parent.mkdir(parents=True, exist_ok=True)
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            cmd = [self.python, "-u", str(self.root / "main.py"), "run", "--dry-run"]
            if config_name:
                cmd += ["--config", str(self.root / config_name)]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            with open(self.log_file, "ab") as log_handle:
                proc = subprocess.Popen(
                    cmd, cwd=str(self.root), stdout=log_handle,
                    stderr=subprocess.STDOUT, creationflags=creationflags)
            payload = {"pid": int(proc.pid), "mode": "dry-run",
                       "started": time.time()}
            if config_name:
                payload["config"] = config_name
            tmp = self.pid_file.with_suffix(self.pid_file.suffix + ".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, self.pid_file)
            return self.status()

    # -------------------------------------------------------------------- stop
    def stop(self) -> dict:
        with self._lock:
            current = self.status()
            pid: Optional[int] = current.get("pid")
            if not pid:
                return current
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, text=True, timeout=20)
            else:
                try:
                    os.kill(int(pid), 15)
                except OSError:
                    pass
            try:
                self.pid_file.unlink()
            except OSError:
                pass
            return {"mode": "stopped", "pid": None, "started": None, "stale": False,
                    "stopped_pid": pid}


__all__ = ["RunnerService", "pid_alive"]
