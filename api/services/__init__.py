"""API settings and the injectable service container.

Tests build a ``Services`` object with fakes; production builds the same shape
from ``config.json``, MT5 and the dashboard's SQLite store.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parents[2]

# Sections every consumer treats as a JSON object.  A wrong-shaped section
# (for example ``"trading": []``) must not escape as an AttributeError/500.
CONFIG_OBJECT_SECTIONS = (
    "agents", "ai", "backtest", "ea", "kronos", "llm", "logging",
    "market", "mt5", "news", "risk", "strategies", "telegram", "trading",
)


def config_section(config: Any, name: str) -> dict:
    """Return ``config[name]`` only when the config and section are objects."""
    if not isinstance(config, dict):
        return {}
    value = config.get(name)
    return value if isinstance(value, dict) else {}


def config_shape_errors(config: Any) -> list[str]:
    """List top-level sections whose JSON type is not an object."""
    if not isinstance(config, dict):
        return ["top level: config must be a JSON object"]
    errors = []
    for name in CONFIG_OBJECT_SECTIONS:
        if name in config and config[name] is not None and not isinstance(config[name], dict):
            errors.append(f"{name}: must be an object")
    return errors


def ensure_dashboard_token(path: Path) -> str:
    """Read the local dashboard token, creating it on first run."""
    path = Path(path)
    if path.exists():
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(32)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return value


def _parse_auth_toggle(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if not text:
            return None
        if text in ("0", "false", "no", "off", "disabled"):
            return False
        if text in ("1", "true", "yes", "on", "enabled"):
            return True
    return None


def resolve_dashboard_auth(state: Path,
                           auth_enabled: bool | None = None) -> bool:
    """Resolve auth mode: explicit arg, env var, local state file, then on."""
    if auth_enabled is not None:
        return bool(auth_enabled)
    parsed = _parse_auth_toggle(os.environ.get("TRADING_AGENTS_DASHBOARD_AUTH"))
    if parsed is not None:
        return parsed
    try:
        state_data = json.loads(
            (Path(state) / "dashboard_auth.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state_data = None
    if isinstance(state_data, dict):
        parsed = _parse_auth_toggle(state_data.get("enabled"))
        if parsed is not None:
            return parsed
    return True


@dataclass(frozen=True)
class ApiSettings:
    root: Path
    config_path: Path
    db_path: Path
    token_file: Path
    dashboard_token: str
    bridge_host: str = "127.0.0.1"
    bridge_port: int = 8765
    log_paths: tuple[Path, ...] = ()
    static_dir: Optional[Path] = None
    ws_interval: float = 2.0
    auth_enabled: bool = True

    @classmethod
    def load(cls, root: str | Path | None = None,
             config_path: str | Path | None = None, *,
             auth_enabled: bool | None = None) -> "ApiSettings":
        root = Path(root or ROOT)
        config_path = Path(config_path or root / "config.json")
        config: dict = {}
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                config = loaded
        except (OSError, ValueError):
            config = {}
        logging_cfg = config_section(config, "logging")
        ea = config_section(config, "ea")
        host = ea.get("host")
        bridge_host = (host if isinstance(host, str)
                       and host in ("127.0.0.1", "localhost", "::1")
                       else "127.0.0.1")
        raw_port = ea.get("port")
        bridge_port = (raw_port if isinstance(raw_port, int)
                       and not isinstance(raw_port, bool)
                       and 1 <= raw_port <= 65535 else 8765)
        state = root / "state"
        token_file = state / "dashboard_token.txt"
        auth_enabled = resolve_dashboard_auth(state, auth_enabled)
        logs = [
            state / "run.log",
            state / "ea_bridge.err.log",
            state / "dashboard.err.log",
            state / "dashboard.log",
            state / "watchdog.log",
        ]
        log_file = logging_cfg.get("log_file")
        if isinstance(log_file, str) and log_file.strip():
            logs.insert(0, root / log_file)
        static_dir = root / "web" / "dist"
        return cls(
            root=root,
            config_path=config_path,
            db_path=state / "dashboard.sqlite",
            token_file=token_file,
            dashboard_token=(ensure_dashboard_token(token_file)
                             if auth_enabled else ""),
            bridge_host=bridge_host,
            bridge_port=bridge_port,
            log_paths=tuple(dict.fromkeys(Path(p) for p in logs)),
            static_dir=static_dir if static_dir.exists() else None,
            auth_enabled=auth_enabled,
        )


@dataclass
class Services:
    settings: ApiSettings
    store: Any
    mt5: Any
    journal: Any
    runner: Any
    risk: Any
    config: Any
    market: Any
    strategies: Any
    committee: Any
    learning: Any
    backtests: Any
    bridge_check: Callable[[], dict]
    funnel: Any = None
    ai: Any = None
    kronos_score: Any = None
    trial: Any = None
    edge: Any = None
    math: Any = None
    clock: Callable[[], float] = time.time
    started_at: float = field(default_factory=time.time)
    closeables: list[Callable[[], None]] = field(default_factory=list)


__all__ = ["ApiSettings", "CONFIG_OBJECT_SECTIONS", "Services",
           "config_section", "config_shape_errors",
           "ensure_dashboard_token", "resolve_dashboard_auth"]
