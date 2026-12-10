"""Read-only supervisor for the Games-dev parallel agent worktrees.

Polls per-agent status files and git state. It reports whether the shared Kilo
host process exists, but deliberately does not infer individual agent liveness
from that shared process. It never sends prompts or mutates Git state.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"G:\Games-dev")
COORD = ROOT / "_parallel_research"
OUT = COORD / "agent_supervisor_snapshot.json"
AGENTS = {
    "A": (ROOT / ".kilo/worktrees/aquamarine-creek/STATUS.md", ROOT / ".kilo/worktrees/aquamarine-creek"),
    "B": (ROOT / ".kilo/worktrees/graceful-principle/STATUS.md", ROOT / ".kilo/worktrees/graceful-principle"),
    "C": (ROOT / ".kilo/worktrees/warm-fontina/STATUS.md", ROOT / ".kilo/worktrees/warm-fontina"),
}

def run(args: list[str], cwd: Path | None = None) -> str:
    try:
        p = subprocess.run(args, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=15)
        return (p.stdout or p.stderr).strip()
    except Exception as exc:
        return f"ERROR: {exc}"

def git_state(path: Path) -> dict:
    if not path.is_dir():
        return {"exists": False}
    branch = run(["git", "branch", "--show-current"], path)
    head = run(["git", "rev-parse", "--short", "HEAD"], path)
    status = run(["git", "status", "--short"], path)
    return {"exists": True, "branch": branch, "head": head,
            "dirty_entries": len(status.splitlines()) if status else 0,
            "status_preview": status.splitlines()[:20]}

def snapshot() -> dict:
    tasks = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True) if __import__("os").name == "nt" else None
    process_text = tasks.stdout.lower() if tasks else ""
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "main": git_state(ROOT),
        "shared_hosts": {"kilo_server_present": "kilo.exe" in process_text,
                         "hermes_gateway_present": "python.exe" in process_text},
        "agents": {},
        "safety": {"read_only": True, "git_mutations": False, "prompts_sent": False},
    }
    for key, (status_path, worktree) in AGENTS.items():
        body = status_path.read_text(encoding="utf-8-sig", errors="replace") if status_path.exists() else ""
        result["agents"][key] = {
            "status_file_exists": status_path.exists(),
            "status_mtime": datetime.fromtimestamp(status_path.stat().st_mtime, timezone.utc).isoformat() if status_path.exists() else None,
            "status_excerpt": body[:1600],
            "worktree": git_state(worktree),
        }
    return result

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()
    while True:
        data = snapshot()
        OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{data['generated_at']}] main={data['main'].get('head')} " +
              ", ".join(f"{k}:{v['worktree'].get('dirty_entries', 0)} dirty/status={'yes' if v['status_file_exists'] else 'no'}" for k, v in data["agents"].items()))
        if not args.watch:
            break
        time.sleep(max(10, args.interval))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

