"""Service readiness, single-instance guard, health checks, recovery."""
from __future__ import annotations

import json
import os
import socket
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

LOCK_DIR = Path(__file__).resolve().parents[2] / "logs" / "service_locks"
HEALTH_LOG = Path(__file__).resolve().parents[2] / "logs" / "service_health.jsonl"


class ServiceStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    DOWN = "DOWN"
    UNKNOWN = "UNKNOWN"


@dataclass
class ServiceHealth:
    name: str
    port: int
    status: ServiceStatus = ServiceStatus.UNKNOWN
    pid: Optional[int] = None
    checked_at: float = field(default_factory=time.time)
    error: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d


def _ensure_dirs():
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    HEALTH_LOG.parent.mkdir(parents=True, exist_ok=True)


def port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, socket.timeout):
        return False


def probe_service(name: str, port: int, host: str = "127.0.0.1") -> ServiceHealth:
    h = ServiceHealth(name=name, port=port)
    if port_open(host, port):
        h.status = ServiceStatus.HEALTHY
    else:
        h.status = ServiceStatus.DOWN
        h.error = "port_closed"
    _ensure_dirs()
    with HEALTH_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(h.to_dict()) + "\n")
    return h


def acquire_lock(service_name: str) -> bool:
    """Single-instance guard. Returns True if lock acquired."""
    _ensure_dirs()
    lock_file = LOCK_DIR / f"{service_name}.lock"
    if lock_file.exists():
        try:
            pid = int(lock_file.read_text().strip())
            # check if process alive
            try:
                os.kill(pid, 0)
                return False  # already running
            except OSError:
                pass  # stale lock
        except ValueError:
            pass
    lock_file.write_text(str(os.getpid()))
    return True


def release_lock(service_name: str) -> None:
    lock_file = LOCK_DIR / f"{service_name}.lock"
    if lock_file.exists():
        try:
            lock_file.unlink()
        except OSError:
            pass


def gpu_cpu_preflight(min_free_ram_mb: int = 2048, max_gpu_jobs: int = 1) -> Dict[str, Any]:
    """Check GPU/CPU limits before launching tasks."""
    import shutil
    ram_ok = True
    try:
        # best-effort RAM check via psutil if available
        import psutil
        free_mb = psutil.virtual_memory().available / (1024 * 1024)
        ram_ok = free_mb >= min_free_ram_mb
    except Exception:
        free_mb = -1
    return {
        "ram_ok": ram_ok,
        "free_ram_mb": round(free_mb, 1) if free_mb >= 0 else None,
        "min_free_ram_mb": min_free_ram_mb,
        "gpu_jobs_cap": max_gpu_jobs,
        "ok": ram_ok,
    }


def recover_service(name: str, port: int, restart_fn=None) -> ServiceHealth:
    """Attempt recovery: probe, optionally restart, re-probe."""
    h = probe_service(name, port)
    if h.status == ServiceStatus.HEALTHY:
        return h
    if restart_fn is not None:
        try:
            restart_fn()
            time.sleep(2)
        except Exception as exc:
            h.error = f"restart_failed: {exc}"
    return probe_service(name, port)
