"""Managed ComfyUI service lifecycle for Games-dev Studio.

Runs ComfyUI bound to loopback only, records ownership, captures logs, and
checks API readiness rather than trusting process existence or an open port.
It does not enqueue workflows or download model weights.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STUDIO_ROOT = Path(os.environ.get("GAMES_DEV_ROOT", r"G:\Games-dev"))
COMFY_ROOT = Path(os.environ.get("GAMES_DEV_COMFY_ROOT", str(STUDIO_ROOT / "Tools" / "ComfyUI")))
COMFY_PYTHON = COMFY_ROOT / ".venv_cu130" / "Scripts" / "python.exe"
if not COMFY_PYTHON.is_file():
    COMFY_PYTHON = COMFY_ROOT / ".venv" / "Scripts" / "python.exe"
COMFY_MAIN = COMFY_ROOT / "main.py"
HOST = "127.0.0.1"
PORT = int(os.environ.get("COMFYUI_PORT", "8188"))
BASE_URL = f"http://{HOST}:{PORT}"
AI_MODELS_ROOT = Path(r"G:\AI\Models")
HF_HOME = AI_MODELS_ROOT / "HuggingFace"
HF_HUB_CACHE = HF_HOME / "hub"
TRANSFORMERS_CACHE = HF_HOME / "transformers"
TORCH_HOME = AI_MODELS_ROOT / "Torch"
STATE_DIR = PROJECT_ROOT / "logs" / "comfyui_service"
PID_FILE = STATE_DIR / "service.json"
LOG_FILE = STATE_DIR / "comfyui.log"
ERR_LOG_FILE = STATE_DIR / "comfyui.stderr.log"


def _build_service_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Pin all model caches to the dedicated G: model store, overriding stale inherited paths."""
    env = dict(os.environ if base is None else base)
    env.update({
        "HF_HOME": str(HF_HOME),
        "HF_HUB_CACHE": str(HF_HUB_CACHE),
        "HUGGINGFACE_HUB_CACHE": str(HF_HUB_CACHE),
        "TRANSFORMERS_CACHE": str(TRANSFORMERS_CACHE),
        "TORCH_HOME": str(TORCH_HOME),
    })
    return env


def _get_json(path: str, timeout: float = 3.0) -> dict[str, Any]:
    with urllib.request.urlopen(f"{BASE_URL}{path}", timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"unexpected JSON response for {path}")
    return data


def health_check() -> dict[str, Any]:
    """Verify the live API and expose node count, queue state and device telemetry."""
    try:
        stats = _get_json("/system_stats")
        nodes = _get_json("/object_info")
        queue = _get_json("/queue")
        return {
            "ok": True,
            "url": BASE_URL,
            "node_count": len(nodes),
            "queue_running": len(queue.get("queue_running") or []),
            "queue_pending": len(queue.get("queue_pending") or []),
            "system": stats,
        }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": BASE_URL, "error": f"{type(exc).__name__}: {exc}"}


def _pid_alive(pid: int) -> bool:
    """Windows-safe liveness check; os.kill(pid, 0) can raise SystemError on stale PIDs."""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            result = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                    capture_output=True, text=True, timeout=5,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return result.returncode == 0 and f'"{pid}"' in (result.stdout or "")
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, SystemError, ValueError):
        return False


def _read_state() -> dict[str, Any] | None:
    try:
        value = json.loads(PID_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _find_managed_pid() -> int | None:
    """Return the PID bound to ComfyUI's listening port (the actual Python host)."""
    if os.name != "nt":
        return None
    ps = (
        f"$p=Get-NetTCPConnection -State Listen -LocalPort {PORT} -ErrorAction SilentlyContinue "
        "| Where-Object {$_.LocalAddress -eq '127.0.0.1'} "
        "| Select-Object -First 1 -ExpandProperty OwningProcess; if($p){[Console]::Write($p)}"
    )
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                text=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        value = (result.stdout or "").strip()
        return int(value) if result.returncode == 0 and value.isdigit() else None
    except Exception:  # noqa: BLE001
        return None


def _find_parent_pid(pid: int) -> int | None:
    if os.name != "nt" or pid <= 0:
        return None
    ps = f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}' | Select-Object -ExpandProperty ParentProcessId; if($p){{[Console]::Write($p)}}"
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                text=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        value = (result.stdout or "").strip()
        return int(value) if result.returncode == 0 and value.isdigit() else None
    except Exception:  # noqa: BLE001
        return None


def status() -> dict[str, Any]:
    state = _read_state()
    pid = int(state.get("pid", 0)) if state else 0
    live = health_check()
    # The Windows venv launcher can outlive the cmd wrapper, or vice versa.
    # Recover the exact ComfyUI Python PID by executable + main.py + port.
    if live.get("ok") and (not pid or not _pid_alive(pid)):
        found = _find_managed_pid()
        if found:
            state = dict(state or {})
            state["launcher_pid"] = _find_parent_pid(found) or state.get("launcher_pid") or pid or None
            state["pid"] = found
            state["cwd"] = str(COMFY_ROOT)
            PID_FILE.parent.mkdir(parents=True, exist_ok=True)
            PID_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
            pid = found
    return {
        "ok": bool(live.get("ok")),
        "service": "comfyui",
        "managed_pid": pid or None,
        "managed_process_alive": _pid_alive(pid) if pid else False,
        "ownership_record": state,
        "health": live,
        "log_file": str(LOG_FILE),
    }


def start(*, timeout_sec: int = 300) -> dict[str, Any]:
    """Start one detached loopback-only low-VRAM server and wait for API readiness."""
    current = health_check()
    if current.get("ok"):
        recovered = status()
        return {"ok": True, "already_running": True, "health": current,
                "pid": recovered.get("managed_pid"), "managed": recovered.get("managed_process_alive", False)}
    if not COMFY_MAIN.is_file() or not COMFY_PYTHON.is_file():
        return {"ok": False, "error": "COMFYUI_INSTALL_OR_VENV_MISSING", "root": str(COMFY_ROOT)}
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    env = _build_service_env()

    if os.name == "nt":
        # Start-Process creates a detached process tree that survives the short-lived
        # Control Center request worker. We later record the actual Python leaf PID.
        args = ["-u", str(COMFY_MAIN), "--lowvram", "--disable-auto-launch", "--listen", HOST, "--port", str(PORT)]
        ps_args = ",".join("'" + a.replace("'", "''") + "'" for a in args)
        ps = (
            f"$p=Start-Process -FilePath '{str(COMFY_PYTHON)}' -ArgumentList @({ps_args}) "
            f"-WorkingDirectory '{str(COMFY_ROOT)}' -RedirectStandardOutput '{str(LOG_FILE)}' "
            f"-RedirectStandardError '{str(ERR_LOG_FILE)}' -WindowStyle Hidden -PassThru; "
            "[Console]::Write($p.Id)"
        )
        try:
            launched = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                                      text=True, timeout=20, env=env,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            launcher_pid = int((launched.stdout or "").strip()) if launched.returncode == 0 else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"START_FAILED:{type(exc).__name__}:{exc}"}
        if launcher_pid <= 0:
            return {"ok": False, "error": "START_FAILED_NO_PID", "detail": launched.stderr or launched.stdout}
    else:
        command = [str(COMFY_PYTHON), "-u", str(COMFY_MAIN), "--lowvram", "--disable-auto-launch", "--listen", HOST, "--port", str(PORT)]
        log = LOG_FILE.open("a", encoding="utf-8", buffering=1)
        try:
            proc = subprocess.Popen(command, cwd=str(COMFY_ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, close_fds=True)
        except Exception as exc:  # noqa: BLE001
            log.close()
            return {"ok": False, "error": f"START_FAILED:{type(exc).__name__}:{exc}"}
        launcher_pid = proc.pid

    PID_FILE.write_text(json.dumps({"pid": launcher_pid, "launcher_pid": launcher_pid,
                                    "command": [str(COMFY_PYTHON), "-u", str(COMFY_MAIN), "--lowvram",
                                                "--disable-auto-launch", "--listen", HOST, "--port", str(PORT)],
                                    "cwd": str(COMFY_ROOT), "started_at": time.time(),
                                    "host": HOST, "port": PORT}, indent=2), encoding="utf-8")
    deadline = time.monotonic() + max(1, timeout_sec)
    while time.monotonic() < deadline:
        live = health_check()
        if live.get("ok"):
            managed_pid = _find_managed_pid() or launcher_pid
            state = _read_state() or {}
            state.update({"pid": managed_pid, "launcher_pid": _find_parent_pid(managed_pid) or launcher_pid, "cwd": str(COMFY_ROOT),
                          "host": HOST, "port": PORT})
            PID_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
            return {"ok": True, "pid": managed_pid, "launcher_pid": launcher_pid,
                    "health": live, "log_file": str(LOG_FILE)}
        if os.name == "nt":
            managed_pid = _find_managed_pid()
            launcher_alive = _pid_alive(launcher_pid)
            if not launcher_alive and not managed_pid:
                PID_FILE.unlink(missing_ok=True)
                return {"ok": False, "error": "COMFYUI_EXITED_BEFORE_READY", "launcher_pid": launcher_pid,
                        "log_file": str(LOG_FILE), "health": live}
        else:
            if proc.poll() is not None:
                PID_FILE.unlink(missing_ok=True)
                return {"ok": False, "error": f"COMFYUI_EXITED:{proc.returncode}", "pid": proc.pid,
                        "log_file": str(LOG_FILE)}
        time.sleep(1)

    # Never leave a half-started GPU server after readiness timeout.
    pid = _find_managed_pid() or launcher_pid
    if _pid_alive(pid):
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, text=True, timeout=20)
            else:
                os.kill(pid, 15)
        except Exception:  # noqa: BLE001
            pass
    PID_FILE.unlink(missing_ok=True)
    return {"ok": False, "error": "READINESS_TIMEOUT", "pid": pid,
            "health": health_check(), "log_file": str(LOG_FILE)}


def stop() -> dict[str, Any]:
    """Stop only a process recorded by this manager; refuse while queue has work."""
    state = _read_state()
    if not state:
        return {"ok": False, "error": "NO_MANAGED_PROCESS_RECORD"}
    live = health_check()
    if live.get("ok") and (live.get("queue_running") or live.get("queue_pending")):
        return {"ok": False, "error": "QUEUE_NOT_EMPTY", "queue_running": live["queue_running"],
                "queue_pending": live["queue_pending"]}
    pid = int(state.get("pid", 0))
    if (pid <= 0 or not _pid_alive(pid)) and live.get("ok"):
        pid = _find_managed_pid() or 0
        if pid:
            state["pid"] = pid
            PID_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    if pid <= 0 or not _pid_alive(pid):
        PID_FILE.unlink(missing_ok=True)
        return {"ok": True, "already_stopped": True}
    # Verify that the recorded process still belongs to this ComfyUI installation.
    if str(state.get("cwd", "")).casefold() != str(COMFY_ROOT).casefold():
        return {"ok": False, "error": "OWNERSHIP_MISMATCH_REFUSING_TO_STOP"}
    if os.name == "nt":
        result = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                                text=True, timeout=15)
        if result.returncode not in (0, 128):
            return {"ok": False, "error": "TASKKILL_FAILED", "detail": result.stderr or result.stdout}
        launcher_pid = int(state.get("launcher_pid", 0) or 0)
        if launcher_pid and launcher_pid != pid and _pid_alive(launcher_pid):
            subprocess.run(["taskkill", "/PID", str(launcher_pid), "/T", "/F"],
                           capture_output=True, text=True, timeout=15)
    else:
        os.kill(pid, 15)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and _pid_alive(pid):
        time.sleep(0.25)
    if _pid_alive(pid):
        return {"ok": False, "error": "PROCESS_DID_NOT_EXIT", "pid": pid}
    PID_FILE.unlink(missing_ok=True)
    return {"ok": True, "stopped_pid": pid}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "start", "stop", "health"))
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    result = {"status": status, "health": health_check, "start": lambda: start(timeout_sec=args.timeout),
              "stop": stop}[args.action]()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
