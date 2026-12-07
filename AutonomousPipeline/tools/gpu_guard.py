"""Shared GPU isolation guard for every GPU-contending job (Blender 5.3, ComfyUI 8188, Ollama 11434).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Rules enforced here (AGENTS.md section 4 + Phase 2 GPU Resource Control):
  * ONE lock only: ``Assets/_Pipeline/gpu.lock`` through ``studio_core.acquire_lock`` /
    ``studio_core.release_lock`` (PID-verified, stale-lock recovery). No second lock is created.
  * Tracks child GPU process PIDs registered via ``info["register_child"](pid)``.
  * NEVER releases ``gpu.lock`` while a tracked child GPU process is still alive:
    waits up to ``child_wait_sec``, optionally terminates orphan children, and if a child
    still refuses to exit, marks the GPU unhealthy and keeps the lock held!
  * After ComfyUI work ONLY (``uses_comfyui=True``), calls ``POST http://127.0.0.1:8188/free``.
    If cleanup fails while ComfyUI is reachable, marks GPU unhealthy until ``health_check()`` passes.
  * Unity Editor (port 7800) must be stopped while a GPU job runs.
  * A parent that already owns the lock passes ``STUDIO_GPU_LOCK_HELD_BY=<pid>`` so its child
    inherits the single lock without creating a duplicate.
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterator

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core  # noqa: E402

GPU_LOCK = studio_core.GPU_LOCK
UNHEALTHY_FLAG = PIPE / "gpu_unhealthy.json"
COMFY_URL = "http://127.0.0.1:8188"
UNITY_PORT = 7800
INHERIT_ENV = "STUDIO_GPU_LOCK_HELD_BY"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_LOCAL_LOCK_GUARD = threading.Lock()
_LOCAL_OWNED_LOCKS: dict[Path, int] = {}


class GpuBusyError(RuntimeError):
    """Another GPU job (or Unity Editor) currently owns the RTX 5060."""


class GpuUnhealthyError(RuntimeError):
    """A previous cleanup failed or an orphan GPU child survived; run health_check()."""


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    """Return True if a TCP listener answers on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0


def pid_is_alive(pid: int) -> bool:
    """Check whether an OS process PID is currently alive."""
    return studio_core._pid_is_alive(int(pid))


def terminate_pid(pid: int) -> bool:
    """Force-terminate an orphaned child process tree on Windows."""
    if pid <= 0 or not pid_is_alive(pid):
        return True
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/F", "/T"],
            capture_output=True,
            timeout=5,
            creationflags=_NO_WINDOW,
        )
    except Exception:
        pass
    return not pid_is_alive(pid)


def comfy_free(url: str = COMFY_URL, timeout: float = 15.0) -> dict[str, Any]:
    """POST /free with unload_models + free_memory. ComfyUI not running counts as already free."""
    try:
        req = urllib.request.Request(
            f"{url}/free",
            data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": resp.status == 200, "status": resp.status}
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (ConnectionRefusedError, socket.timeout, TimeoutError, OSError)) and not port_open(8188):
            return {"ok": True, "skipped": "comfyui_not_running"}
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def mark_unhealthy(reason: str) -> None:
    """Persist an unhealthy marker that blocks subsequent GPU jobs."""
    UNHEALTHY_FLAG.write_text(
        json.dumps({"reason": reason, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "pid": os.getpid()}),
        encoding="utf-8",
    )


def is_unhealthy() -> bool:
    return UNHEALTHY_FLAG.exists()


def gpu_memory_used_mib() -> int | None:
    """Return used VRAM in MiB via nvidia-smi, or None when unavailable."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            timeout=10,
            stderr=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        return int(out.strip().splitlines()[0])
    except Exception:
        return None


def health_check(max_used_mib: int = 2500) -> dict[str, Any]:
    """Confirm safe operation (free succeeds, VRAM low, no lock held) and clear the unhealthy flag."""
    free = comfy_free()
    used = gpu_memory_used_mib()
    lock_free = not GPU_LOCK.exists()
    safe = bool(free.get("ok")) and lock_free and (used is None or used <= max_used_mib)
    if safe and UNHEALTHY_FLAG.exists():
        UNHEALTHY_FLAG.unlink(missing_ok=True)
    return {
        "safe": safe,
        "comfy_free": free,
        "vram_used_mib": used,
        "lock_free": lock_free,
        "unhealthy_flag": is_unhealthy(),
    }


def _inherited_lock_ok(lock_path: Path) -> bool:
    held_by = os.environ.get(INHERIT_ENV, "").strip()
    if not held_by.isdigit() or not lock_path.exists():
        return False
    pid, _owner = studio_core._read_lock_info(lock_path)
    return pid == int(held_by) and studio_core._pid_is_alive(pid)


def is_lock_owned_by_current_process(lock_path: Path = GPU_LOCK) -> bool:
    """Return True when this process or its verified parent owns the shared lock."""
    resolved_lock = lock_path.resolve()
    with _LOCAL_LOCK_GUARD:
        if _LOCAL_OWNED_LOCKS.get(resolved_lock, 0) > 0:
            return True
    return _inherited_lock_ok(lock_path)


def _ensure_children_stopped(
    child_pids: list[int],
    *,
    wait_sec: float = 3.0,
    terminate_orphans: bool = True,
) -> list[int]:
    """Wait briefly for tracked child PIDs, terminate orphans if requested, return any still-alive PIDs."""
    if not child_pids:
        return []
    deadline = time.time() + max(0.0, wait_sec)
    alive = [p for p in dict.fromkeys(child_pids) if p > 0 and pid_is_alive(p)]
    while alive and time.time() < deadline:
        time.sleep(0.15)
        alive = [p for p in alive if pid_is_alive(p)]
    if alive and terminate_orphans:
        for p in list(alive):
            terminate_pid(p)
        alive = [p for p in alive if pid_is_alive(p)]
    return alive


@contextlib.contextmanager
def gpu_job(
    owner: str,
    uses_comfyui: bool = False,
    require_unity_stopped: bool = True,
    lock_path: Path = GPU_LOCK,
    child_wait_sec: float = 3.0,
    terminate_orphans: bool = True,
) -> Iterator[dict[str, Any]]:
    """Context manager wrapping any GPU workload with the shared lock, child/orphan safety, and cleanup."""
    if is_unhealthy():
        raise GpuUnhealthyError(f"GPU marked unhealthy ({UNHEALTHY_FLAG}); run health_check() first")
    if require_unity_stopped and port_open(UNITY_PORT):
        raise GpuBusyError(f"Unity Editor is listening on {UNITY_PORT}; stop it before GPU work")
    acquired = False
    note = "inherited_from_parent"
    resolved_lock = lock_path.resolve()
    with _LOCAL_LOCK_GUARD:
        in_proc_owned = _LOCAL_OWNED_LOCKS.get(resolved_lock, 0) > 0
        if in_proc_owned:
            _LOCAL_OWNED_LOCKS[resolved_lock] += 1
            note = "inherited_in_process"
    if not in_proc_owned and not _inherited_lock_ok(lock_path):
        ok, note = studio_core.acquire_lock(lock_path, owner)
        if not ok:
            raise GpuBusyError(note)
        acquired = True
        with _LOCAL_LOCK_GUARD:
            _LOCAL_OWNED_LOCKS[resolved_lock] = 1

    child_pids: list[int] = []

    def register_child(pid: int) -> None:
        if pid and pid > 0:
            child_pids.append(int(pid))

    info: dict[str, Any] = {
        "owner": owner,
        "lock_note": note,
        "acquired": acquired,
        "child_pids": child_pids,
        "register_child": register_child,
        "surviving_children": [],
    }
    try:
        yield info
    finally:
        surviving: list[int] = []
        try:
            surviving = _ensure_children_stopped(
                child_pids,
                wait_sec=child_wait_sec,
                terminate_orphans=terminate_orphans,
            )
            info["surviving_children"] = surviving
            if surviving:
                mark_unhealthy(f"orphan GPU child PIDs still alive after {owner}: {surviving}")
            if uses_comfyui:
                res = comfy_free()
                info["comfy_free"] = res
                if not res.get("ok"):
                    mark_unhealthy(f"comfy /free failed after {owner}: {res.get('error')}")
            torch = sys.modules.get("torch")
            if torch is not None and getattr(torch, "cuda", None) is not None:
                try:
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass
        finally:
            with _LOCAL_LOCK_GUARD:
                if resolved_lock in _LOCAL_OWNED_LOCKS:
                    _LOCAL_OWNED_LOCKS[resolved_lock] -= 1
                    if _LOCAL_OWNED_LOCKS[resolved_lock] <= 0:
                        _LOCAL_OWNED_LOCKS.pop(resolved_lock, None)
            # NEVER release the GPU lock if a tracked child GPU process is still alive!
            if acquired and not surviving:
                studio_core.release_lock(lock_path)
