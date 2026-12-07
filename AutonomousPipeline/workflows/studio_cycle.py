"""Decoupled studio maintenance workflow for AutonomousPipeline.

Runs deterministic studio maintenance steps via subprocesses without
intrusively importing legacy daemon modules.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from tools.inbox_policy import inbox_auto_processing_enabled


def _run_script(pipe_dir: Path, script_name: str, args: list[str] | None = None, timeout: int = 300) -> dict[str, Any]:
    script_path = pipe_dir / script_name
    if not script_path.is_file():
        return {"script": script_name, "status": "MISSING"}
    started = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, str(script_path)] + (args or []),
            cwd=str(pipe_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "script": script_name,
            "status": "OK" if proc.returncode == 0 else "FAILED",
            "returncode": proc.returncode,
            "duration_sec": round(time.time() - started, 2),
        }
    except Exception as exc:
        return {
            "script": script_name,
            "status": "ERROR",
            "duration_sec": round(time.time() - started, 2),
            "error": str(exc),
        }


def run_maintenance_cycle(cfg: dict[str, Any], inbox_count: int = 0) -> dict[str, Any]:
    """Execute decoupled maintenance steps respecting gpu.lock."""
    pipe_dir = Path(cfg["paths"]["pipeline_dir"])
    gpu_locked = (pipe_dir / "gpu.lock").exists()
    steps: list[dict[str, Any]] = []

    if inbox_count > 0:
        if inbox_auto_processing_enabled(cfg):
            steps.append(_run_script(pipe_dir, "fast_pipeline.py", timeout=300))
        else:
            steps.append({
                "script": "fast_pipeline.py",
                "status": "SKIPPED_MANUAL_REVIEW_REQUIRED",
                "items_detected": inbox_count,
                "reason": "Automatic inbox processing is disabled by policy.",
            })

    if not gpu_locked:
        steps.append(_run_script(pipe_dir, "studio_folder_audit.py", timeout=180))

    accepted = ("OK", "MISSING", "SKIPPED_MANUAL_REVIEW_REQUIRED")
    has_failure = any(s.get("status") not in accepted for s in steps)
    if has_failure:
        overall = "FAILED"
    elif any(s.get("status") == "SKIPPED_MANUAL_REVIEW_REQUIRED" for s in steps):
        overall = "WAITING_APPROVAL"
    else:
        overall = "OK"
    return {
        "status": overall,
        "gpu_locked": gpu_locked,
        "steps": steps,
    }
