from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a Pyblish-backed game-asset publish gate (dry-run only)."
    )
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--staging-root", required=True, type=Path)
    parser.add_argument(
        "--pyblish-path",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "vendor" / "pyblish-base",
        help="Path to the isolated pyblish-base checkout (no install required).",
    )
    args = parser.parse_args()

    pyblish_path = args.pyblish_path.resolve()
    if not (pyblish_path / "pyblish" / "api.py").is_file():
        parser.error(f"pyblish-base source not found under: {pyblish_path}")
    sys.path.insert(0, str(pyblish_path))

    try:
        from publish_gate_prototype.pipeline import run_publish, PublishGateError
        result = run_publish(args.manifest, args.input_root, args.staging_root)
    except PublishGateError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2

    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
