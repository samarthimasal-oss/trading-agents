"""CLI entry point: ``python -m leanboard --config config.json --port 8767``."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from leanboard.app import create_app
from leanboard.data import BRANCH

ROOT = Path(__file__).resolve().parents[1]
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _resolve_config(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    cwd_path = (Path.cwd() / path).resolve()
    if cwd_path.exists():
        return cwd_path
    return (ROOT / path).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The Lean Ledger — read-only five-voice observatory")
    parser.add_argument("--config", default=os.path.join(ROOT, "config.json"),
                        help="path to the runtime config (default: config.json)")
    parser.add_argument("--port", type=int, default=8767,
                        help="loopback port (default: 8767)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="loopback host only (default: 127.0.0.1)")
    args = parser.parse_args(argv)

    if args.host not in LOOPBACK:
        print("Lean Ledger refuses non-loopback hosts; use an SSH tunnel instead.",
              file=sys.stderr)
        return 2
    host = "127.0.0.1" if args.host in ("localhost", "::1") else args.host
    config_path = _resolve_config(args.config)
    if not config_path.exists():
        print(f"Config not found: {config_path}", file=sys.stderr)
        return 2

    from api.factory import build_services
    from api.services import ApiSettings

    settings = ApiSettings.load(root=ROOT, config_path=config_path)
    services = build_services(settings)
    app = create_app(services=services)

    print(f"Lean Ledger: http://{host}:{args.port}")
    print(f"Branch:      {BRANCH} (read-only, paper-only; no live switch)")
    print("API:         /api/board, /api/voices/<symbol>, /api/health")
    try:
        app.run(host=host, port=int(args.port), debug=False, threaded=True)
    finally:
        for close in getattr(services, "closeables", []) or []:
            try:
                close()
            except Exception:  # noqa: BLE001
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
