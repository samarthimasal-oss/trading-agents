"""CLI for the fail-closed, paper-only validation gate.

Usage:
  python scripts/validation_gate.py policy
  python scripts/validation_gate.py evaluate --input state/candidate.json
  python scripts/validation_gate.py evaluate --input state/candidate.json --out state/gate_result.json

Exit codes:
  0  PASS (manual paper/forward review only; live remains disabled)
  1  REJECT / INCOMPLETE / SEALED
  2  usage, unsafe path or malformed JSON input

The CLI refuses to read or write frozen paths, ``config.json``, ``.env``
files or the trial registry.  It never imports the live runner, never connects
to MT5 and never places orders.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation_gate import evaluate_candidate, policy_summary  # noqa: E402

FROZEN_NAMES = frozenset({
    "agents", "core", "execution", "market", "research", "strategies",
    "main.py", "runner.py",
})
FORBIDDEN_FILES = frozenset({"config.json", "main.py", "runner.py"})


class UnsafePathError(ValueError):
    """Raised when a CLI path would touch a frozen or secret location."""


def _guard_path(path: Path, role: str) -> Path:
    resolved = path.expanduser().resolve()
    root = ROOT.resolve()
    name = resolved.name.lower()
    if name == ".env" or name.startswith(".env."):
        raise UnsafePathError(f"refusing {role} path that looks like a secret file")
    if root in resolved.parents or resolved == root:
        relative = resolved.relative_to(root)
        parts = relative.parts
        if parts and parts[0].lower() in FROZEN_NAMES:
            raise UnsafePathError(
                f"refusing {role} inside frozen path: {relative.as_posix()}")
        if parts and parts[0].lower() == ".git":
            raise UnsafePathError(f"refusing {role} inside .git")
        if resolved.name.lower() in FORBIDDEN_FILES:
            raise UnsafePathError(
                f"refusing {role} of protected file: {relative.as_posix()}")
    return resolved


def _write_json(path: Path, payload: dict, role: str) -> None:
    target = _guard_path(path, role)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed research validation gate (paper only).")
    sub = parser.add_subparsers(dest="command", required=True)

    eval_cmd = sub.add_parser(
        "evaluate", help="evaluate one candidate evidence JSON file")
    eval_cmd.add_argument("--input", required=True,
                          help="candidate evidence JSON path")
    eval_cmd.add_argument("--out", default=None, help="optional result JSON path")

    policy_cmd = sub.add_parser(
        "policy", help="print the fixed gate policy and thresholds")
    policy_cmd.add_argument("--out", default=None, help="optional policy JSON path")

    args = parser.parse_args(argv)

    try:
        if args.command == "policy":
            result = policy_summary()
            if args.out:
                _write_json(Path(args.out), result, "output")
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        input_path = _guard_path(Path(args.input), "input")
        try:
            raw = json.loads(input_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read candidate JSON: {exc}") from exc
        result = evaluate_candidate(raw)
        if args.out:
            _write_json(Path(args.out), result, "output")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result.get("verdict") == "PASS" else 1
    except (UnsafePathError, ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
