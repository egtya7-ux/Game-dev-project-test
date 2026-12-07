"""Unified Master Switch for Games-dev Studio.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Single authoritative startup & safe shutdown entry point:
1. Enforces the Mandatory Admission Gate (compliance_gate).
2. Starts Control Center (8787), Hybrid Gateway (8788), Gallery Server (8765),
   Persistent CPU txtai Search Service (8789), Watchdog, Supervisor (--daemon),
   and optionally ComfyUI (8188 --lowvram) when `--with-comfyui` is passed.
3. Avoids duplicate instances, tracks ONLY PIDs owned by this launcher in
   `logs/studio_owned_pids.json`, waits for real HTTP readiness, and supports
   `--stop-owned` to stop ONLY launcher-owned processes (never touches Unity or
   unrelated user processes).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
ASSETS_PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
COMFY_ROOT = Path(r"G:\Games-dev\Tools\ComfyUI")
VENV_PYW = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
VENV_PY = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
SYS_PYW = Path(r"C:\Users\mrfad\AppData\Local\Programs\Python\Python311\pythonw.exe")
SYS_PY = Path(r"C:\Users\mrfad\AppData\Local\Programs\Python\Python311\python.exe")
COMFY_PYW = COMFY_ROOT / ".venv" / "Scripts" / "pythonw.exe"
COMFY_PY = COMFY_ROOT / ".venv" / "Scripts" / "python.exe"
LOG_FILE = PROJECT_ROOT / "logs" / "boot_launcher.log"
COMFY_LOG = PROJECT_ROOT / "logs" / "comfyui_launcher.log"
OWNED_PIDS_FILE = PROJECT_ROOT / "logs" / "studio_owned_pids.json"
OWNED_PROCESS_META_FILE = PROJECT_ROOT / "logs" / "studio_owned_processes.json"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.compliance_gate import audit_all_agents_and_quarantine  # noqa: E402


def _log(msg: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _load_owned_pids() -> dict[str, int]:
    if OWNED_PIDS_FILE.is_file():
        try:
            data = json.loads(OWNED_PIDS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): int(v) for k, v in data.items() if isinstance(v, int)}
        except Exception:
            pass
    return {}


def _save_owned_pids(pids: dict[str, int]) -> None:
    OWNED_PIDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    OWNED_PIDS_FILE.write_text(json.dumps(pids, indent=2), encoding="utf-8")


def _load_owned_processes() -> dict[str, dict[str, Any]]:
    if OWNED_PROCESS_META_FILE.is_file():
        try:
            data = json.loads(OWNED_PROCESS_META_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): v for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            pass
    return {}


def _save_owned_processes(records: dict[str, dict[str, Any]]) -> None:
    OWNED_PROCESS_META_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_path = OWNED_PROCESS_META_FILE.with_suffix(".tmp")
    temp_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    os.replace(temp_path, OWNED_PROCESS_META_FILE)


def _query_process_identity(pid: int) -> dict[str, Any] | None:
    """Read stable Windows process identity fields for PID-reuse-safe shutdown."""
    script = (
        f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}'; "
        "if ($p) { $p | Select-Object ProcessId,CreationDate,ExecutablePath,CommandLine | "
        "ConvertTo-Json -Compress }"
    )
    try:
        raw = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", script],
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        ).strip()
        if not raw:
            return None
        item = json.loads(raw)
        if not isinstance(item, dict) or int(item.get("ProcessId", 0)) != int(pid):
            return None
        if not item.get("CreationDate") or not item.get("ExecutablePath") or not item.get("CommandLine"):
            return None
        return {
            "pid": int(pid),
            "creation_date": str(item["CreationDate"]),
            "executable_path": str(item["ExecutablePath"]).casefold(),
            "command_line": str(item["CommandLine"]),
        }
    except Exception:
        return None


def _owned_process_is_current(service_id: str, pid: int) -> bool:
    """Fail closed unless the current PID still matches the recorded process identity."""
    record = _load_owned_processes().get(service_id)
    if not record or record.get("verified") is not True or int(record.get("pid", 0)) != int(pid):
        return False
    current = _query_process_identity(pid)
    if not current:
        return False
    return all(
        record.get(key) == current.get(key)
        for key in ("creation_date", "executable_path", "command_line")
    )


def _record_owned_pid(service_id: str, pid: int) -> None:
    pids = _load_owned_pids()
    pids[service_id] = int(pid)
    _save_owned_pids(pids)

    identity = _query_process_identity(pid)
    records = _load_owned_processes()
    if identity:
        records[service_id] = {"verified": True, **identity}
    else:
        # Keep the legacy PID visible for diagnostics, but never treat it as safe to kill.
        records[service_id] = {"verified": False, "pid": int(pid)}
    _save_owned_processes(records)


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _pid_alive(pid: int) -> bool:
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"],
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        return str(pid) in out
    except Exception:
        return False


def _proc_running(match: str) -> bool:
    ps = (
        "Get-CimInstance Win32_Process | "
        f"Where-Object {{ $_.CommandLine -like '*{match}*' }} | "
        "Select-Object -First 1 -ExpandProperty ProcessId"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        ).strip()
        return bool(out)
    except Exception:
        return False


def _http_healthy(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _wait_ready(url: str, timeout_sec: float = 10.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if _http_healthy(url, timeout=1.0):
            return True
        time.sleep(0.4)
    return False


def _wait_process(match: str, timeout_sec: float = 8.0) -> bool:
    """Wait until a named background service process is visible."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if _proc_running(match):
            return True
        time.sleep(0.4)
    return False


def _summarize_readiness(checks: dict[str, bool]) -> dict[str, Any]:
    """Return a deterministic startup result; every supplied check is required."""
    failed = [name for name, ready in checks.items() if not ready]
    return {"ok": not failed, "failed": failed, "checks": dict(checks)}


def _watchdog_manual_approval_guard_present() -> bool:
    """Only launch the Inbox Watchdog when its monitor/approval policy is present."""
    policy_path = PROJECT_ROOT / "tools" / "inbox_policy.py"
    watchdog_path = ASSETS_PIPE / "watchdog_inbox.py"
    try:
        if not policy_path.is_file() or not watchdog_path.is_file():
            return False
        source = watchdog_path.read_text(encoding="utf-8", errors="replace")
        return "from tools.inbox_policy import inbox_auto_processing_enabled" in source
    except OSError:
        return False


def _spawn_silent(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, log_path: Path | None = None) -> int:
    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    )
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(log_path, "a", encoding="utf-8")
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, creationflags=flags, stdout=fh, stderr=fh)
        fh.close()
    else:
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return proc.pid


def ensure_txtai_search_service() -> dict[str, object]:
    """Start CPU-only persistent txtai search service (8789) if not already running (idempotent, no duplicates)."""
    if _port_open(8789) or _proc_running("txtai_search_service.py"):
        ready = _wait_ready("http://127.0.0.1:8789/health", timeout_sec=12.0)
        _log(f"Persistent txtai Search Service (8789) already running (ready={ready}).")
        return {"started": False, "already_running": True, "ready": ready, "device": "cpu"}
    py_txtai = str(COMFY_PYW if COMFY_PYW.exists() else COMFY_PY)
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = ""
    pid = _spawn_silent([py_txtai, str(PROJECT_ROOT / "tools" / "txtai_search_service.py")], PROJECT_ROOT, env=env)
    _record_owned_pid("txtai_search", pid)
    _log(f"Started Persistent CPU txtai Search Service (8789) PID={pid}")
    ready = _wait_ready("http://127.0.0.1:8789/health", timeout_sec=20.0)
    _log(f"Persistent txtai Search Service readiness: {ready}")
    return {"started": True, "already_running": False, "pid": pid, "ready": ready, "device": "cpu"}


def start_comfyui_managed() -> dict[str, Any]:
    """Start ComfyUI 8188 (--lowvram) safely without duplicating running instances or clashing with Unity 7800."""
    if _port_open(8188):
        return {"ok": True, "started": False, "already_running": True, "message": "ComfyUI يعمل بالفعل على المنفذ 8188."}
    if _port_open(7800):
        return {
            "ok": False,
            "started": False,
            "state": "waiting_for_user_approval",
            "message": "محرر Unity مفتوح حالياً. يرجى إغلاق Unity أولاً للحفاظ على ذاكرة كرت الشاشة قبل تشغيل ComfyUI.",
        }
    if not COMFY_PY.is_file():
        return {"ok": False, "started": False, "message": f"لم يتم العثور على بيئة ComfyUI في {COMFY_PY}"}
    pid = _spawn_silent(
        [str(COMFY_PY), "main.py", "--lowvram", "--listen", "127.0.0.1", "--port", "8188"],
        COMFY_ROOT,
        log_path=COMFY_LOG,
    )
    _record_owned_pid("comfyui_api", pid)
    _log(f"Started ComfyUI (8188 --lowvram) PID={pid}")
    return {"ok": True, "started": True, "pid": pid, "message": "بدأ تشغيل ComfyUI في الخلفية؛ قد يستغرق التحميل 10-20 ثانية."}


def stop_comfyui_managed() -> dict[str, Any]:
    """Stop ComfyUI ONLY if its PID is owned by this studio launcher (never kills external user processes)."""
    pids = _load_owned_pids()
    pid = pids.get("comfyui_api")
    if not _port_open(8188):
        pids.pop("comfyui_api", None)
        _save_owned_pids(pids)
        records = _load_owned_processes()
        records.pop("comfyui_api", None)
        _save_owned_processes(records)
        return {"ok": True, "stopped": False, "message": "ComfyUI متوقف بالفعل."}
    if not pid or not _pid_alive(pid) or not _owned_process_is_current("comfyui_api", pid):
        return {
            "ok": False,
            "stopped": False,
            "owned": False,
            "message": "تعذّر إثبات هوية عملية ComfyUI المسجلة؛ لن يتم إيقافها حفاظاً على عمليات المستخدم.",
        }
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8188/free",
            data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=4).read()
    except Exception:
        pass
    if not _owned_process_is_current("comfyui_api", pid):
        return {"ok": False, "stopped": False, "owned": False,
                "message": "تغيّرت هوية عملية ComfyUI قبل الإيقاف؛ تم الإلغاء."}
    try:
        proc = subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            capture_output=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
    except Exception as exc:
        return {"ok": False, "stopped": False, "owned": True, "pid": pid, "message": str(exc)}
    if proc.returncode != 0:
        return {"ok": False, "stopped": False, "owned": True, "pid": pid,
                "message": (proc.stderr or proc.stdout).strip() or "فشل Windows في إيقاف ComfyUI."}
    pids.pop("comfyui_api", None)
    _save_owned_pids(pids)
    records = _load_owned_processes()
    records.pop("comfyui_api", None)
    _save_owned_processes(records)
    _log(f"Stopped studio-owned ComfyUI PID={pid}")
    return {"ok": True, "stopped": True, "pid": pid, "message": "تم إيقاف ComfyUI وتفريغ الذاكرة بأمان."}


LOCALAI_EXE = Path(r"G:\Games-dev\Tools\LocalAI\local-ai.exe")
LOCALAI_MODELS = Path(r"G:\Games-dev\Tools\LocalAI\models")
LOCALAI_LOG = PROJECT_ROOT / "logs" / "localai_launcher.log"
OLLAMA_EXE = Path(r"C:\Users\mrfad\AppData\Local\Programs\Ollama\ollama.exe")
BLENDER_EXE = Path(r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe")
UNITY_EXE = Path(r"C:\Program Files\Unity\Hub\Editor\6000.6.10f1\Editor\Unity.exe")
UNITY_PROJECT = Path(r"G:\Games-dev\UnityAssetLab")


def start_localai_managed() -> dict[str, Any]:
    """Start LocalAI (8080) locally using 32GB DDR5 RAM + CPU/GPU threads."""
    if _port_open(8080):
        return {"ok": True, "started": False, "already_running": True, "message": "LocalAI يعمل بالفعل على المنفذ 8080."}
    if not LOCALAI_EXE.is_file():
        return {"ok": False, "started": False, "message": f"ملف LocalAI غير موجود في {LOCALAI_EXE}"}
    LOCALAI_MODELS.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["LOCALAI_THREADS"] = "8"
    env["LOCALAI_MODELS_PATH"] = str(LOCALAI_MODELS)
    pid = _spawn_silent(
        [
            str(LOCALAI_EXE),
            "run",
            "--address", "127.0.0.1:8080",
            "--models-path", str(LOCALAI_MODELS),
            "--backends-path", str(LOCALAI_EXE.parent / "backends"),
            "--threads", "8",
        ],
        LOCALAI_EXE.parent,
        env=env,
        log_path=LOCALAI_LOG,
    )
    _record_owned_pid("localai", pid)
    _log(f"Started LocalAI (8080) PID={pid}")
    return {"ok": True, "started": True, "pid": pid, "message": "تم تشغيل LocalAI محلياً على المنفذ 8080 (مع استغلال الرام)."}


def stop_service_by_id(service_id: str) -> dict[str, Any]:
    """Stop any studio-owned service cleanly from the dashboard."""
    if service_id == "comfyui":
        return stop_comfyui_managed()
    if service_id == "all":
        return stop_all_owned_services()
    port_map = {
        "localai": 8080,
        "gallery": 8765,
        "gateway": 8788,
        "txtai": 8789,
        "ollama": 11434,
    }
    pids = _load_owned_pids()
    pid_key = service_id if service_id in pids else f"{service_id}_search"
    pid = pids.get(pid_key)
    port = port_map.get(service_id)
    if port and not _port_open(port):
        if pid and not _pid_alive(pid):
            pids.pop(pid_key, None)
            _save_owned_pids(pids)
            records = _load_owned_processes()
            records.pop(pid_key, None)
            _save_owned_processes(records)
        return {"ok": True, "stopped": False, "message": "الخدمة متوقفة بالفعل."}
    if pid and _pid_alive(pid):
        if not _owned_process_is_current(pid_key, pid):
            return {
                "ok": False, "stopped": False, "owned": False, "pid": pid,
                "message": "تعذّر التحقق من هوية العملية المسجلة؛ لم يتم إيقاف أي عملية.",
            }
        # Re-read identity immediately before issuing the PID-scoped termination.
        if not _owned_process_is_current(pid_key, pid):
            return {"ok": False, "stopped": False, "owned": False, "pid": pid,
                    "message": "تغيّرت هوية العملية قبل الإيقاف؛ تم الإلغاء حفاظاً على السلامة."}
        proc = subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            capture_output=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        if proc.returncode != 0:
            return {"ok": False, "stopped": False, "owned": True, "pid": pid,
                    "message": (proc.stderr or proc.stdout).strip() or "فشل Windows في إيقاف العملية."}
        pids.pop(pid_key, None)
        _save_owned_pids(pids)
        records = _load_owned_processes()
        records.pop(pid_key, None)
        _save_owned_processes(records)
        _log(f"Stopped verified service {service_id} PID={pid}")
        return {"ok": True, "stopped": True, "pid": pid, "message": f"تم إيقاف {service_id} بنجاح."}
    return {"ok": False, "stopped": False, "message": "تم تشغيل هذه الخدمة من خارج لوحة التحكم؛ أغلقها من نافذتها مباشرة."}


def start_service_by_id(service_id: str) -> dict[str, Any]:
    """One-click start for ANY studio service directly from the dashboard."""
    py_sdk = str(VENV_PYW if VENV_PYW.exists() else VENV_PY)
    py_sys = str(SYS_PYW if SYS_PYW.exists() else SYS_PY)

    if service_id == "comfyui":
        return start_comfyui_managed()
    if service_id == "localai":
        return start_localai_managed()
    if service_id == "gallery":
        if _port_open(8765):
            return {"ok": True, "already_running": True, "message": "مكتبة الأصول تعمل بالفعل."}
        pid = _spawn_silent([py_sys, str(ASSETS_PIPE / "studio_gallery_server.py")], ASSETS_PIPE)
        _record_owned_pid("gallery", pid)
        return {"ok": True, "started": True, "pid": pid, "message": "تم تشغيل مكتبة الأصول."}
    if service_id == "gateway":
        if _port_open(8788):
            return {"ok": True, "already_running": True, "message": "بوابة الذكاء تعمل بالفعل."}
        pid = _spawn_silent([py_sdk, str(PROJECT_ROOT / "hybrid_gateway.py")], PROJECT_ROOT)
        _record_owned_pid("gateway", pid)
        return {"ok": True, "started": True, "pid": pid, "message": "تم تشغيل بوابة الذكاء."}
    if service_id == "txtai":
        res = ensure_txtai_search_service()
        return {"ok": True, **res, "message": "تم تشغيل البحث الدلالي."}
    if service_id == "ollama":
        if _port_open(11434):
            return {"ok": True, "already_running": True, "message": "Ollama يعمل بالفعل."}
        if not OLLAMA_EXE.is_file():
            return {"ok": False, "message": "ملف Ollama غير موجود."}
        pid = _spawn_silent([str(OLLAMA_EXE), "serve"], OLLAMA_EXE.parent)
        _record_owned_pid("ollama", pid)
        return {"ok": True, "started": True, "pid": pid, "message": "تم تشغيل خادم Ollama المحلي."}
    if service_id == "blender":
        if not BLENDER_EXE.is_file():
            return {"ok": False, "message": f"Blender غير موجود في {BLENDER_EXE}"}
        subprocess.Popen([str(BLENDER_EXE)], cwd=str(PROJECT_ROOT.parent))
        return {"ok": True, "started": True, "message": "تم فتح برنامج Blender 5.3."}
    if service_id == "unity":
        if not UNITY_EXE.is_file():
            return {"ok": False, "message": f"Unity غير موجود في {UNITY_EXE}"}
        subprocess.Popen([str(UNITY_EXE), "-projectPath", str(UNITY_PROJECT)], cwd=str(UNITY_PROJECT))
        return {"ok": True, "started": True, "message": "تم فتح محرر Unity لمشروع UnityAssetLab."}
    if service_id == "all":
        results = {}
        for sid in ("gallery", "gateway", "txtai", "localai", "comfyui"):
            results[sid] = start_service_by_id(sid)
        return {"ok": True, "results": results, "message": "تم تشغيل جميع خدمات الاستوديو الأساسية."}
    return {"ok": False, "message": f"خدمة غير معروفة: {service_id}"}


def stop_all_owned_services() -> dict[str, Any]:
    """Safely stop ONLY processes recorded in studio_owned_pids.json (never touches Unity/Blender/user apps)."""
    pids = _load_owned_pids()
    records = _load_owned_processes()
    stopped: list[str] = []
    skipped: list[str] = []
    for svc, pid in list(pids.items()):
        if not _pid_alive(pid):
            pids.pop(svc, None)
            records.pop(svc, None)
            continue
        if not _owned_process_is_current(svc, pid):
            skipped.append(f"{svc}:{pid}:identity_unverified")
            continue
        if not _owned_process_is_current(svc, pid):
            skipped.append(f"{svc}:{pid}:identity_changed_before_stop")
            continue
        try:
            proc = subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"],
                capture_output=True,
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
        except Exception as exc:
            skipped.append(f"{svc}:{pid}:stop_error:{type(exc).__name__}")
            continue
        if proc.returncode != 0:
            skipped.append(f"{svc}:{pid}:taskkill_failed")
            continue
        stopped.append(f"{svc}:{pid}")
        pids.pop(svc, None)
        records.pop(svc, None)
    _save_owned_pids(pids)
    _save_owned_processes(records)
    _log(f"Safe shutdown completed; stopped={stopped}; skipped={skipped}")
    return {"ok": not skipped, "stopped": stopped, "skipped": skipped}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Games-dev Studio Unified Launcher")
    parser.add_argument("--with-comfyui", action="store_true", help="Also start ComfyUI (8188 --lowvram)")
    parser.add_argument("--stop-owned", action="store_true", help="Stop only processes started by this launcher")
    args = parser.parse_args(argv)

    if args.stop_owned:
        res = stop_all_owned_services()
        print(json.dumps(res, ensure_ascii=False))
        return 0

    gate = audit_all_agents_and_quarantine(PROJECT_ROOT)
    if not gate["passed"]:
        _log(f"BLOCKED: Admission Gate failed: {gate['violations']}")
        return 1
    _log("PASS: Mandatory Admission Gate verified.")

    py_sdk = str(VENV_PYW if VENV_PYW.exists() else VENV_PY)
    py_sys = str(SYS_PYW if SYS_PYW.exists() else SYS_PY)

    if not _port_open(8787):
        pid = _spawn_silent([py_sdk, str(PROJECT_ROOT / "control_center.py")], PROJECT_ROOT)
        _record_owned_pid("control_center", pid)
        _log(f"Started Control Center (8787) PID={pid}")
    else:
        _log("Control Center (8787) already listening.")

    if not _port_open(8788):
        pid = _spawn_silent([py_sdk, str(PROJECT_ROOT / "hybrid_gateway.py")], PROJECT_ROOT)
        _record_owned_pid("hybrid_gateway", pid)
        _log(f"Started Hybrid AI Gateway (8788) PID={pid}")
    else:
        _log("Hybrid AI Gateway (8788) already listening.")

    if not _port_open(8765):
        pid = _spawn_silent([py_sys, str(ASSETS_PIPE / "studio_gallery_server.py")], ASSETS_PIPE)
        _record_owned_pid("studio_gallery", pid)
        _log(f"Started Gallery Server (8765) PID={pid}")
    else:
        _log("Gallery Server (8765) already listening.")

    txtai_result = ensure_txtai_search_service()

    if _watchdog_manual_approval_guard_present():
        if not _proc_running("watchdog_inbox.py"):
            pid = _spawn_silent([py_sys, str(ASSETS_PIPE / "watchdog_inbox.py")], ASSETS_PIPE)
            _record_owned_pid("watchdog_inbox", pid)
            _log(f"Started Inbox Watchdog (manual-approval policy present) PID={pid}")
        else:
            _log("Inbox Watchdog already running (manual-approval policy present).")
    else:
        _log(
            "SAFETY: Inbox Watchdog was not started because its monitor/approval guard is missing. "
            "Apply the Inbox manual-approval change before enabling this service."
        )

    if not _proc_running("AutonomousPipeline\\supervisor.py"):
        pid = _spawn_silent([py_sdk, str(PROJECT_ROOT / "supervisor.py"), "--daemon"], PROJECT_ROOT)
        _record_owned_pid("supervisor", pid)
        _log(f"Started AutonomousPipeline Supervisor (--daemon) PID={pid}")
    else:
        _log("AutonomousPipeline Supervisor already running.")

    checks = {
        "control_center": _wait_ready("http://127.0.0.1:8787/api/status", timeout_sec=15.0),
        "hybrid_gateway": _wait_ready("http://127.0.0.1:8788/health", timeout_sec=15.0),
        "gallery": _wait_ready("http://127.0.0.1:8765/GALLERY.html", timeout_sec=15.0),
        "txtai_search": bool(txtai_result.get("ready")) or _wait_ready(
            "http://127.0.0.1:8789/health", timeout_sec=10.0
        ),
        "supervisor": _wait_process("AutonomousPipeline\\supervisor.py", timeout_sec=8.0),
    }
    if _watchdog_manual_approval_guard_present():
        checks["watchdog_inbox"] = _wait_process("watchdog_inbox.py", timeout_sec=8.0)
    else:
        _log("NOTICE: Inbox Watchdog remains disabled until its manual-approval guard is installed.")

    if args.with_comfyui:
        c_res = start_comfyui_managed()
        _log(f"ComfyUI startup result: {c_res}")
        checks["comfyui"] = bool(c_res.get("ok")) and _wait_ready(
            "http://127.0.0.1:8188/system_stats", timeout_sec=45.0
        )

    readiness = _summarize_readiness(checks)
    _log(f"Startup readiness: {json.dumps(readiness, ensure_ascii=False)}")
    if not readiness["ok"]:
        _log("ERROR: One or more required services did not become ready; dashboard success is not reported.")
        return 1
    _log("PASS: All required studio services reached their readiness conditions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
