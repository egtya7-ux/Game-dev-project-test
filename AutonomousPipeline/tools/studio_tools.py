"""Studio tools exposed to the AutonomousPipeline Supervisor and Subagents."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"

from tools.inbox_policy import INBOX_MUTATING_SCRIPTS, inbox_auto_processing_enabled


def _load_config() -> dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _check_http(url: str, timeout: float = 2.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except Exception:
        return False


def get_studio_health() -> dict[str, Any]:
    """Return current health of Ollama, Gallery, locks, and knowledge.db metrics."""
    cfg = _load_config()
    paths = cfg["paths"]
    pipe_dir = Path(paths["pipeline_dir"])
    db_path = Path(paths["knowledge_db"])

    health: dict[str, Any] = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ollama_alive": _check_http("http://127.0.0.1:11434/api/tags"),
        "gallery_alive": _check_http("http://127.0.0.1:8765/GALLERY.html"),
        "gpu_lock_present": (pipe_dir / "gpu.lock").exists(),
        "legacy_daemon_lock_present": (pipe_dir / "daemon.lock").exists(),
        "db_metrics": {},
    }

    if db_path.exists():
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
            cur = conn.cursor()
            total = cur.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
            flagged = cur.execute(
                "SELECT COUNT(*) FROM assets WHERE COALESCE(user_flagged, 0) = 1"
            ).fetchone()[0]
            relink_failed = cur.execute(
                "SELECT COUNT(*) FROM assets WHERE relink_status = 'RELINK_FAILED'"
            ).fetchone()[0]
            conn.close()
            health["db_metrics"] = {
                "total_assets": total,
                "user_flagged": flagged,
                "relink_failed": relink_failed,
            }
        except Exception as exc:
            health["db_metrics"] = {"error": str(exc)}

    return health


def scan_inbox_status() -> dict[str, Any]:
    """Scan 00_Inbox_Downloads for ready items while ignoring partial downloads."""
    cfg = _load_config()
    inbox_dir = Path(cfg["paths"]["inbox_dir"])
    auto_enabled = inbox_auto_processing_enabled(cfg)
    automation_mode = "automatic" if auto_enabled else "monitor_only"
    if not inbox_dir.exists():
        return {
            "exists": False,
            "ready_items": [],
            "count": 0,
            "auto_processing_enabled": auto_enabled,
            "automation_mode": automation_mode,
        }

    ignore_names = {"README_INBOX.txt", "report.md", "selection.json", "Site-background-dark"}
    valid_suffixes = {".zip", ".rar", ".7z", ".gma", ".iso", ".exr", ".hdr", ".fbx", ".blend"}
    ready_items: list[str] = []

    for entry in inbox_dir.iterdir():
        if entry.name in ignore_names or entry.suffix.lower() == ".crdownload":
            continue
        if entry.is_dir() or entry.suffix.lower() in valid_suffixes:
            ready_items.append(entry.name)

    return {
        "exists": True,
        "ready_items": sorted(ready_items)[:50],
        "count": len(ready_items),
        "auto_processing_enabled": auto_enabled,
        "automation_mode": automation_mode,
    }


def run_legacy_pipeline_step(script_name: str, extra_args: list[str] | None = None) -> dict[str, Any]:
    """Run an allowlisted legacy script in Assets/_Pipeline and capture output."""
    cfg = _load_config()
    if script_name in INBOX_MUTATING_SCRIPTS and not inbox_auto_processing_enabled(cfg):
        return {
            "status": "BLOCKED_MANUAL_REVIEW_REQUIRED",
            "reason": (
                "Automatic inbox processing is disabled. Review inbox items and enable "
                "workflows.auto_run_inbox_on_new_items explicitly before running this script."
            ),
        }

    allowed = set(cfg.get("workflows", {}).get("allowed_legacy_scripts", []))
    if script_name not in allowed:
        return {
            "status": "DENIED",
            "reason": f"Script '{script_name}' is not in workflows.allowed_legacy_scripts",
        }

    pipe_dir = Path(cfg["paths"]["pipeline_dir"])
    script_path = pipe_dir / script_name
    if not script_path.is_file():
        return {"status": "MISSING", "reason": f"Not found: {script_path}"}

    cmd = [sys.executable, str(script_path)] + (extra_args or [])
    started = time.time()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(pipe_dir),
            capture_output=True,
            text=True,
            timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        return {
            "status": "OK" if proc.returncode == 0 else "FAILED",
            "returncode": proc.returncode,
            "duration_sec": round(time.time() - started, 2),
            "stdout_tail": proc.stdout.splitlines()[-10:],
            "stderr_tail": proc.stderr.splitlines()[-10:],
        }
    except Exception as exc:
        return {
            "status": "ERROR",
            "duration_sec": round(time.time() - started, 2),
            "reason": str(exc),
        }


def update_work_log(summary: str, status: str = "OK") -> dict[str, str]:
    """Append a structured work-log entry to logs/work_log.jsonl."""
    log_path = PROJECT_ROOT / "logs" / "work_log.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": status,
        "summary": summary,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"logged": "true", "timestamp": record["timestamp"]}


def run_studio_maintenance_cycle() -> dict[str, Any]:
    """Run the decoupled studio maintenance cycle under the new AutonomousPipeline."""
    from workflows.studio_cycle import run_maintenance_cycle

    cfg = _load_config()
    inbox = scan_inbox_status()
    return run_maintenance_cycle(cfg, inbox_count=int(inbox.get("count", 0)))
