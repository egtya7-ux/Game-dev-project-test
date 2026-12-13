"""
Unified Studio Control Center (Port 8787)
=========================================
verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Command Center UI for Games-dev Studio:
- Live service monitoring & responsive Start/Stop controls
- Asynchronous Task Dispatch Engine with live counters (total/done/remaining/succeeded/failed)
- Conditional dispatch buttons (hidden when queue=0 or while running)
- Mandatory Admission Gate status display
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent
ASSETS_ROOT = Path(r"G:\Games-dev\Assets")
PIPE_DIR = ASSETS_ROOT / "_Pipeline"
INBOX_DIR = ASSETS_ROOT / "00_Inbox_Downloads"
KNOWLEDGE_DB = PIPE_DIR / "knowledge.db"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
VENV_PYTHONW = PROJECT_ROOT / ".venv" / "Scripts" / "pythonw.exe"
SYS_PYTHON = Path(r"C:\Users\mrfad\AppData\Local\Programs\Python\Python311\python.exe")

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.compliance_gate import audit_all_agents_and_quarantine
from tools.inbox_policy import inbox_auto_processing_enabled
from tools.gpu_guard import GPU_LOCK, INHERIT_ENV, gpu_job, is_unhealthy as gpu_is_unhealthy
from tools.process_ownership import (
    ProcessOwnershipRegistry,
    process_identity_matches,
    query_windows_process_identity,
)

PORT = 8787
_CONTROL_CENTER_OWNERSHIP_FILE = PROJECT_ROOT / "logs" / "control_center_owned_processes.json"
_PROCESS_OWNERSHIP = ProcessOwnershipRegistry(PROJECT_ROOT)
_DISPATCH_LOCK = threading.Lock()

SERVICES: dict[str, dict[str, Any]] = {
    "autonomous_supervisor": {
        "label": "AutonomousPipeline Supervisor (SDK 0.1.24)",
        "match": "AutonomousPipeline\\supervisor.py",
        "cmd": [str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON), str(PROJECT_ROOT / "supervisor.py"), "--daemon"],
        "cwd": str(PROJECT_ROOT),
        "log": str(PROJECT_ROOT / "logs" / "autonomous_pipeline.log"),
        "port": None,
        "controllable": True,
    },
    "hybrid_gateway": {
        "label": "Hybrid AI Gateway (8788 — تناوب وحماية)",
        "match": "hybrid_gateway.py",
        "cmd": [str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON), str(PROJECT_ROOT / "hybrid_gateway.py")],
        "cwd": str(PROJECT_ROOT),
        "log": str(PROJECT_ROOT / "logs" / "hybrid_gateway.jsonl"),
        "port": 8788,
        "controllable": True,
    },
    "gallery_server": {
        "label": "Studio Gallery Server (8765)",
        "match": "studio_gallery_server.py",
        "cmd": [str(SYS_PYTHON), str(PIPE_DIR / "studio_gallery_server.py")],
        "cwd": str(PIPE_DIR),
        "log": str(PIPE_DIR / "gallery_server.log"),
        "port": 8765,
        "controllable": True,
    },
    "txtai_search_service": {
        "label": "Persistent Semantic Search (txtai CPU — 8789)",
        "match": "txtai_search_service.py",
        "cmd": [
            r"G:\Games-dev\Tools\ComfyUI\.venv\Scripts\pythonw.exe",
            str(PROJECT_ROOT / "tools" / "txtai_search_service.py"),
        ],
        "cwd": str(PROJECT_ROOT),
        "log": str(PROJECT_ROOT / "logs" / "txtai_search_service.log"),
        "port": 8789,
        "controllable": True,
    },
    "watchdog_inbox": {
        "label": "Inbox Watchdog",
        "match": "watchdog_inbox.py",
        "cmd": [str(SYS_PYTHON), str(PIPE_DIR / "watchdog_inbox.py")],
        "cwd": str(PIPE_DIR),
        "log": str(PIPE_DIR / "watchdog_inbox.log"),
        "port": None,
        "controllable": True,
    },
    "comfyui_hunyuan3d": {
        "label": "ComfyUI cu130 + Hunyuan3D 2.1 + GGUF + Manager (8188)",
        "match": "ComfyUI\\main.py",
        "cmd": [
            r"G:\Games-dev\Tools\ComfyUI\.venv_cu130\Scripts\pythonw.exe",
            r"G:\Games-dev\Tools\ComfyUI\main.py",
            "--lowvram",
            "--disable-auto-launch",
            "--listen",
            "127.0.0.1",
            "--port",
            "8188",
        ],
        "cwd": r"G:\Games-dev\Tools\ComfyUI",
        "log": str(PROJECT_ROOT / "logs" / "comfyui_service" / "comfyui.log"),
        "port": 8188,
        "controllable": True,
    },
    "ollama": {
        "label": "Ollama Local AI (11434)",
        "match": "ollama",
        "port": 11434,
        "controllable": False,
    },
    "blenderwright_mcp": {
        "label": "Blenderwright MCP (9876)",
        "match": "blenderwright",
        "port": 9876,
        "controllable": False,
    },
    "visual_studio_mcp": {
        "label": "Visual Studio 2026 MCP (3001)",
        "match": "vs_mcp",
        "port": 3001,
        "controllable": False,
    },
    "unity_editor": {
        "label": "Unity Editor (7800 - Standby)",
        "match": "Unity.exe",
        "port": 7800,
        "controllable": False,
    },
}

DISPATCH_JOBS: dict[str, dict[str, Any]] = {
    "inbox": {
        "label": "فرز صندوق الوارد",
        "agent": "inbox_curator",
        "status": "idle",
        "total": 0,
        "done": 0,
        "remaining": 0,
        "succeeded": 0,
        "failed": 0,
        "message": "في الانتظار",
        "updated_at": None,
    },
    "visual_qa": {
        "label": "فاحص الصور والـ Flagged",
        "agent": "asset_qa_auditor",
        "status": "idle",
        "total": 0,
        "done": 0,
        "remaining": 0,
        "succeeded": 0,
        "failed": 0,
        "message": "في الانتظار",
        "updated_at": None,
    },
    "prep_near4": {
        "label": "ترقية أولويات التجهيز (4/5 → 5/5)",
        "agent": "asset_qa_auditor",
        "status": "idle",
        "total": 0,
        "done": 0,
        "remaining": 0,
        "succeeded": 0,
        "failed": 0,
        "message": "في الانتظار",
        "updated_at": None,
    },
    "relink": {
        "label": "إعادة ربط الأصول المفقودة (Relink)",
        "agent": "asset_qa_auditor",
        "status": "idle",
        "total": 0,
        "done": 0,
        "remaining": 0,
        "succeeded": 0,
        "failed": 0,
        "message": "في الانتظار",
        "updated_at": None,
    },
    "supervisor_once": {
        "label": "دورة المشرف الفورية (Supervisor --once)",
        "agent": "supervisor",
        "status": "idle",
        "total": 1,
        "done": 0,
        "remaining": 1,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز للتشغيل",
        "updated_at": None,
    },
    "team_3d": {
        "label": "فريق الإكساء 3D المستقل (SDK + Blenderwright)",
        "agent": "3d_factory_team",
        "status": "idle",
        "total": 0,
        "done": 0,
        "remaining": 0,
        "succeeded": 0,
        "failed": 0,
        "batch_size": 3,
        "message": "جاهز للتشغيل الفوري أو الجدولة",
        "updated_at": None,
    },
    "siglip2_batch": {
        "label": "تصنيف أصول 3D بالرؤية الذكية (SigLIP 2)",
        "agent": "semantic_classifier",
        "status": "idle",
        "total": 100,
        "done": 0,
        "remaining": 100,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لتصحيح الأوسمة والأدوار",
        "updated_at": None,
    },
    "clap_batch": {
        "label": "تصنيف الصوتيات بالمعنى (LAION CLAP)",
        "agent": "semantic_classifier",
        "status": "idle",
        "total": 50,
        "done": 0,
        "remaining": 50,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لتصنيف الصوتيات",
        "updated_at": None,
    },
    "txtai_rebuild": {
        "label": "تحديث فهرس البحث الدلالي (txtai + FAISS)",
        "agent": "txtai_search_engine",
        "status": "idle",
        "total": 1,
        "done": 0,
        "remaining": 1,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لتحديث الفهرس",
        "updated_at": None,
    },
    "studio_factory_defects": {
        "label": "مصنع Blender 5.3 — معالجة العيوب (Batch)",
        "agent": "batch_studio_factory",
        "status": "idle",
        "total": 20,
        "done": 0,
        "remaining": 20,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لمعالجة طابور العيوب",
        "updated_at": None,
    },
    "studio_factory_unify5": {
        "label": "توحيد أصول 3D (5/5 → GLB + Vision QA)",
        "agent": "batch_studio_factory",
        "status": "idle",
        "total": 20,
        "done": 0,
        "remaining": 20,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لتصدير GLB وفحص الرؤية",
        "updated_at": None,
    },
    "rescue_corrupt": {
        "label": "إنقاذ وإعادة تصنيف الأصول المعزولة (Rescue Corrupt)",
        "agent": "rescue_corrupt_assets",
        "status": "idle",
        "total": 1,
        "done": 0,
        "remaining": 1,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لإعادة التصنيف وإنقاذ OBJ (CPU فقط)",
        "updated_at": None,
    },
    "close_non3d": {
        "label": "إغلاق فجوات غير الـ 3D (صوت / 2D / PBR / حزم)",
        "agent": "close_non3d_gaps",
        "status": "idle",
        "total": 1,
        "done": 0,
        "remaining": 1,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز للتحقق من الأدلة وترقية غير الـ 3D (CPU فقط)",
        "updated_at": None,
    },
    "legacy_audit": {
        "label": "تدقيق المعايير الاحترافية وطابور إعادة المعالجة (Phase 1 Audit)",
        "agent": "legacy_audit",
        "status": "idle",
        "total": 1,
        "done": 0,
        "remaining": 1,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز للتدقيق بدون GPU",
        "updated_at": None,
    },
    "reprocess_worker": {
        "label": "معالج طابور إعادة المعالجة الموحّد (Phase 2 Queue Worker)",
        "agent": "reprocess_queue_worker",
        "status": "idle",
        "total": 5,
        "done": 0,
        "remaining": 5,
        "succeeded": 0,
        "failed": 0,
        "message": "جاهز لتنفيذ الطابور بالترتيب الإلزامي (Rig → UV → Paint → QA)",
        "updated_at": None,
    },
}

SCHEDULE_TASK_NAME = "GamesDev_3D_Factory_Nightly"


def _port_open(port: int | None) -> bool:
    if not port:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _find_pids(substring: str) -> list[int]:
    if not substring:
        return []
    ps_cmd = (
        "Get-CimInstance Win32_Process | "
        f"Where-Object {{ $_.CommandLine -like '*{substring}*' -or $_.Name -like '*{substring}*' }} | "
        "Select-Object -ExpandProperty ProcessId"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            text=True,
            timeout=5,
            creationflags=_NO_WINDOW,
        )
        return [int(x.strip()) for x in out.splitlines() if x.strip().isdigit()]
    except Exception:
        return []


def _find_service_pids_snapshot() -> dict[str, list[int]]:
    """Enumerate Windows processes once, then match every service in memory."""
    result = {key: [] for key in SERVICES}
    ps_cmd = "Get-CimInstance Win32_Process | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_cmd], text=True,
            timeout=4, creationflags=_NO_WINDOW,
        )
        rows = json.loads(out) if out.strip() else []
        if isinstance(rows, dict):
            rows = [rows]
        for key, svc in SERVICES.items():
            if not svc.get("controllable"):
                continue
            pattern = str(svc.get("match") or "").casefold()
            if not pattern:
                continue
            result[key] = [
                int(row["ProcessId"]) for row in rows
                if row.get("ProcessId") is not None
                and (pattern in str(row.get("CommandLine") or "").casefold()
                     or pattern in str(row.get("Name") or "").casefold())
            ]
    except Exception:
        return result
    return result


def _load_control_center_ownership() -> dict[str, dict[str, Any]]:
    """Read only Control Center-owned records from the shared registry."""
    try:
        return _PROCESS_OWNERSHIP.read_owner("control_center")
    except Exception:
        # Registry errors never grant authority to stop a process.
        return {}


def _save_control_center_ownership(records: dict[str, dict[str, Any]]) -> None:
    _PROCESS_OWNERSHIP.replace_owner("control_center", records)


def _query_process_identity(pid: int) -> dict[str, Any] | None:
    return query_windows_process_identity(pid)


def _record_control_center_process(key: str, pid: int) -> bool:
    identity = _query_process_identity(pid)
    try:
        return _PROCESS_OWNERSHIP.record_process("control_center", key, int(pid), identity)
    except Exception as exc:
        print(f"WARNING: could not persist Control Center ownership for {key} PID={pid}: {exc}", flush=True)
        return False


def _control_center_owns_current_process(key: str) -> tuple[bool, int | None]:
    record = _load_control_center_ownership().get(key)
    if not record or record.get("verified") is not True:
        return False, None
    try:
        pid = int(record["pid"])
    except (KeyError, TypeError, ValueError):
        return False, None
    current = _query_process_identity(pid)
    return process_identity_matches(record, current, expected_pid=pid), pid


def _remove_control_center_process_record(key: str) -> None:
    _PROCESS_OWNERSHIP.remove_process("control_center", key)


def _tail_lines(path_str: str | None, n: int = 8) -> list[str]:
    if not path_str:
        return []
    p = Path(path_str)
    if not p.is_file():
        return []
    try:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except Exception:
        return []


def _scan_inbox_count() -> int:
    if not INBOX_DIR.exists():
        return 0
    ignore = {"README_INBOX.txt", "report.md", "selection.json", "Site-background-dark"}
    valid = {".zip", ".rar", ".7z", ".gma", ".iso", ".exr", ".hdr", ".fbx", ".blend"}
    cnt = 0
    for entry in INBOX_DIR.iterdir():
        if entry.name in ignore or entry.suffix.lower() == ".crdownload":
            continue
        if entry.is_dir() or entry.suffix.lower() in valid:
            cnt += 1
    return cnt


def get_db_summary() -> dict[str, Any]:
    if not KNOWLEDGE_DB.exists():
        return {"error": "knowledge.db not found"}
    try:
        conn = sqlite3.connect(f"file:{KNOWLEDGE_DB}?mode=ro", uri=True, timeout=3.0)
        c = conn.cursor()
        total = c.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
        qa_verified = c.execute("SELECT COUNT(*) FROM assets WHERE COALESCE(qa_verified,0)=1").fetchone()[0]
        flagged = c.execute("SELECT COUNT(*) FROM assets WHERE COALESCE(user_flagged,0)=1").fetchone()[0]
        qa_issues = c.execute(
            "SELECT COUNT(*) FROM assets WHERE COALESCE(user_flagged,0)=1 OR vision_qa_status LIKE 'REJECT:%' OR vision_qa_status = 'NEEDS_REAL_PREVIEW'"
        ).fetchone()[0]
        near4 = c.execute("SELECT COUNT(*) FROM assets WHERE score = 4").fetchone()[0]
        relink_failed = c.execute("SELECT COUNT(*) FROM assets WHERE relink_status='RELINK_FAILED'").fetchone()[0]
        size_gb = round((c.execute("SELECT COALESCE(SUM(size_mb),0) FROM assets").fetchone()[0] or 0) / 1024, 2)
        conn.close()
        return {
            "total_assets": total,
            "size_gb": size_gb,
            "qa_verified": qa_verified,
            "user_flagged": flagged,
            "qa_issues": qa_issues,
            "near4": near4,
            "relink_failed": relink_failed,
            "inbox_count": _scan_inbox_count(),
        }
    except Exception as exc:
        return {"error": str(exc)}


def get_3d_texturing_stats() -> dict[str, Any]:
    """Return live 3D texturing counts and recent asset previews from knowledge.db."""
    if not KNOWLEDGE_DB.exists():
        return {"total_3d": 0, "textured_ok": 0, "untextured_or_failed": 0, "relink_failed": 0, "recent_previews": []}
    try:
        conn = sqlite3.connect(f"file:{KNOWLEDGE_DB}?mode=ro", uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        total_3d = c.execute(
            "SELECT COUNT(*) FROM assets WHERE track IN ('3D_CHARACTER', '3D_ASSET')"
        ).fetchone()[0]
        textured_ok = c.execute(
            """
            SELECT COUNT(*) FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND (relink_status = 'RELINKED_PASS' OR (vision_qa_status = 'PASS' AND COALESCE(relink_status, '') != 'RELINK_FAILED'))
            """
        ).fetchone()[0]
        untextured_or_failed = c.execute(
            """
            SELECT COUNT(*) FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND (
                relink_status = 'RELINK_FAILED'
                OR vision_qa_status LIKE 'REJECT:%'
                OR vision_qa_status = 'NEEDS_REAL_PREVIEW'
                OR COALESCE(user_flagged, 0) = 1
              )
            """
        ).fetchone()[0]
        relink_failed = c.execute(
            "SELECT COUNT(*) FROM assets WHERE track IN ('3D_CHARACTER', '3D_ASSET') AND relink_status = 'RELINK_FAILED'"
        ).fetchone()[0]
        rows = c.execute(
            """
            SELECT asset_id, name, track, score, relink_status, vision_qa_status, preview_rel
            FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND preview_rel IS NOT NULL AND TRIM(preview_rel) != ''
            ORDER BY
              CASE WHEN relink_status = 'RELINKED_PASS' THEN 0
                   WHEN relink_status = 'RELINK_FAILED' THEN 1
                   ELSE 2 END,
              COALESCE(user_flagged, 0) DESC,
              score DESC
            LIMIT 6
            """
        ).fetchall()
        conn.close()
        previews = [
            {
                "asset_id": r["asset_id"],
                "name": r["name"],
                "track": r["track"],
                "score": r["score"],
                "relink_status": r["relink_status"] or "UNCHECKED",
                "vision_qa_status": r["vision_qa_status"] or "UNCHECKED",
                "preview_url": "http://127.0.0.1:8765/" + str(r["preview_rel"]).replace("\\", "/").lstrip("/"),
            }
            for r in rows
        ]
        return {
            "total_3d": total_3d,
            "textured_ok": textured_ok,
            "untextured_or_failed": untextured_or_failed,
            "relink_failed": relink_failed,
            "recent_previews": previews,
        }
    except Exception as exc:
        return {"total_3d": 0, "textured_ok": 0, "untextured_or_failed": 0, "relink_failed": 0, "recent_previews": [], "error": str(exc)}


def get_3d_schedule_status() -> dict[str, Any]:
    """Query Windows Task Scheduler for the 3D Factory scheduled task."""
    try:
        proc = subprocess.run(
            ["schtasks", "/Query", "/TN", SCHEDULE_TASK_NAME, "/FO", "LIST"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=_NO_WINDOW,
        )
        if proc.returncode != 0:
            return {"scheduled": False, "task_name": SCHEDULE_TASK_NAME, "next_run": None}
        next_run = None
        for ln in proc.stdout.splitlines():
            if "Next Run Time" in ln or "وقت التشغيل التالي" in ln:
                next_run = ln.split(":", 1)[-1].strip()
                break
        return {"scheduled": True, "task_name": SCHEDULE_TASK_NAME, "next_run": next_run}
    except Exception as exc:
        return {"scheduled": False, "task_name": SCHEDULE_TASK_NAME, "error": str(exc)}


def schedule_3d_team(time_hhmm: str = "02:00", batch_size: int = 3) -> dict[str, Any]:
    """Create or update daily Windows Task Scheduler entry for run_3d_team.py."""
    clean_time = time_hhmm.strip()
    if len(clean_time) != 5 or clean_time[2] != ":" or not (clean_time[:2].isdigit() and clean_time[3:].isdigit()):
        return {"ok": False, "error": "صيغة الوقت غير صالحة (استخدم HH:MM مثل 02:00)"}
    batch = max(1, min(int(batch_size), 20))
    pyw = str(VENV_PYTHONW if VENV_PYTHONW.exists() else VENV_PYTHON)
    tr = f'"{pyw}" "{PROJECT_ROOT / "run_3d_team.py"}" --batch {batch}'
    proc = subprocess.run(
        ["schtasks", "/Create", "/TN", SCHEDULE_TASK_NAME, "/TR", tr, "/SC", "DAILY", "/ST", clean_time, "/F"],
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=_NO_WINDOW,
    )
    _invalidate_slow_cache()
    if proc.returncode == 0:
        return {"ok": True, "message": f"تمت جدولة فريق الإكساء 3D يومياً الساعة {clean_time} (دفعة {batch})"}
    return {"ok": False, "error": (proc.stderr or proc.stdout).strip() or "فشلت الجدولة"}


def unschedule_3d_team() -> dict[str, Any]:
    """Delete the daily Windows Task Scheduler entry for run_3d_team.py."""
    proc = subprocess.run(
        ["schtasks", "/Delete", "/TN", SCHEDULE_TASK_NAME, "/F"],
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=_NO_WINDOW,
    )
    _invalidate_slow_cache()
    if proc.returncode == 0:
        return {"ok": True, "message": "تم إلغاء الجدولة اليومية لفريق الإكساء 3D"}
    return {"ok": False, "error": (proc.stderr or proc.stdout).strip() or "لا توجد جدولة نشطة"}


def _refresh_queue_counts(db: dict[str, Any], stats_3d: dict[str, Any]) -> None:
    with _DISPATCH_LOCK:
        mappings = {
            "inbox": int(db.get("inbox_count", 0)),
            "visual_qa": int(db.get("qa_issues", 0)),
            "prep_near4": int(db.get("near4", 0)),
            "relink": int(db.get("relink_failed", 0)),
            "team_3d": int(stats_3d.get("untextured_or_failed", 0)),
        }
        for key, live_rem in mappings.items():
            job = DISPATCH_JOBS[key]
            if job["status"] != "running":
                job["remaining"] = live_rem
                if job["status"] == "idle":
                    job["total"] = live_rem


_SLOW_CACHE: dict[str, Any] = {"ts": 0.0, "gate": None, "schedule": None, "pids": {}}
_GPU_TRACKS = {"team_3d", "visual_qa", "relink", "siglip2_batch", "clap_batch", "studio_factory_defects", "studio_factory_unify5", "reprocess_worker"}
_ACTIVE_PROCS: dict[str, subprocess.Popen[str]] = {}
COMFY_PYTHON = Path(r"G:\Games-dev\Tools\ComfyUI\.venv\Scripts\python.exe")


def _invalidate_slow_cache() -> None:
    _SLOW_CACHE["ts"] = 0.0


def cancel_dispatch(track: str) -> dict[str, Any]:
    """Terminate an active dispatch subprocess cleanly if running."""
    with _DISPATCH_LOCK:
        proc = _ACTIVE_PROCS.get(track)
    if proc is None or proc.poll() is not None:
        return {"ok": False, "error": f"No active process for track: {track}"}
    try:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        with _DISPATCH_LOCK:
            DISPATCH_JOBS[track]["status"] = "cancelled"
            DISPATCH_JOBS[track]["message"] = "تم إلغاء المهمة بناءً على الطلب"
            DISPATCH_JOBS[track]["updated_at"] = time.strftime("%H:%M:%S")
        return {"ok": True, "track": track, "message": "تم إلغاء المهمة"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _run_dispatch_worker(track: str, batch_size: int = 3) -> None:
    if track == "inbox" and not inbox_auto_processing_enabled():
        with _DISPATCH_LOCK:
            job = DISPATCH_JOBS[track]
            job["status"] = "waiting_approval"
            job["failed"] = 0
            job["message"] = "معالجة الـInbox التلقائية معطلة؛ يلزم تفعيل صريح ومراجعة بشرية"
            job["updated_at"] = time.strftime("%H:%M:%S")
        return

    with _DISPATCH_LOCK:
        job = DISPATCH_JOBS[track]
        start_rem = max(job["remaining"], 1 if track in ("supervisor_once", "rescue_corrupt", "close_non3d", "legacy_audit", "reprocess_worker") else job["remaining"])
        job["status"] = "running"
        job["total"] = start_rem
        job["done"] = 0
        job["succeeded"] = 0
        job["failed"] = 0
        job["batch_size"] = batch_size
        job["message"] = "في طابور الـ GPU بانتظار دور التنفيذ..." if track in _GPU_TRACKS else "جاري الإرسال والتنفيذ..."
        job["updated_at"] = time.strftime("%H:%M:%S")

    cmd_map: dict[str, tuple[list[str], Path]] = {
        "inbox": ([str(SYS_PYTHON), str(PIPE_DIR / "fast_pipeline.py")], PIPE_DIR),
        "visual_qa": ([str(SYS_PYTHON), str(PIPE_DIR / "batch_certify_5of5_qa.py")], PIPE_DIR),
        "prep_near4": ([str(SYS_PYTHON), str(PIPE_DIR / "studio_folder_audit.py")], PIPE_DIR),
        "relink": ([str(SYS_PYTHON), str(PIPE_DIR / "strict_original_relink.py")], PIPE_DIR),
        "supervisor_once": ([str(VENV_PYTHON), str(PROJECT_ROOT / "supervisor.py"), "--once", "--no-llm"], PROJECT_ROOT),
        "team_3d": ([str(VENV_PYTHON), str(PROJECT_ROOT / "run_3d_team.py"), "--batch", str(max(1, min(batch_size, 20)))], PROJECT_ROOT),
        "siglip2_batch": ([str(COMFY_PYTHON), str(PROJECT_ROOT / "tools" / "semantic_classifier.py"), "--batch-3d", "100"], PROJECT_ROOT),
        "clap_batch": ([str(COMFY_PYTHON), str(PROJECT_ROOT / "tools" / "semantic_classifier.py"), "--batch-audio", "50"], PROJECT_ROOT),
        "txtai_rebuild": ([str(COMFY_PYTHON), str(PROJECT_ROOT / "tools" / "txtai_search_engine.py"), "--build"], PROJECT_ROOT),
        "studio_factory_defects": ([str(VENV_PYTHON), str(PROJECT_ROOT / "tools" / "batch_studio_factory.py"), "--mode", "defects", "--limit", "20"], PROJECT_ROOT),
        "studio_factory_unify5": ([str(VENV_PYTHON), str(PROJECT_ROOT / "tools" / "batch_studio_factory.py"), "--mode", "unify5", "--limit", "20"], PROJECT_ROOT),
        "rescue_corrupt": ([str(COMFY_PYTHON), str(PROJECT_ROOT / "tools" / "rescue_corrupt_assets.py")], PROJECT_ROOT),
        "close_non3d": ([str(VENV_PYTHON), str(PROJECT_ROOT / "tools" / "close_non3d_gaps.py")], PROJECT_ROOT),
        "legacy_audit": ([str(VENV_PYTHON), str(PROJECT_ROOT / "tools" / "legacy_audit.py"), "--audit", "--apply"], PROJECT_ROOT),
        "reprocess_worker": ([str(VENV_PYTHON), str(PROJECT_ROOT / "tools" / "reprocess_queue_worker.py"), "--limit", str(max(1, min(batch_size, 20)))], PROJECT_ROOT),
    }

    cmd, cwd = cmd_map[track]
    use_gpu_lock = track in _GPU_TRACKS
    import contextlib
    lock_cm = gpu_job(owner=f"control_center:{track}", uses_comfyui=False) if use_gpu_lock else contextlib.nullcontext()
    try:
        with lock_cm as gpu_info:
            with _DISPATCH_LOCK:
                DISPATCH_JOBS[track]["message"] = "جاري التشغيل الحي..."
                DISPATCH_JOBS[track]["updated_at"] = time.strftime("%H:%M:%S")

            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            if use_gpu_lock:
                env[INHERIT_ENV] = str(os.getpid())
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                creationflags=flags,
            )
            if use_gpu_lock and isinstance(gpu_info, dict) and callable(gpu_info.get("register_child")):
                gpu_info["register_child"](proc.pid)
            with _DISPATCH_LOCK:
                _ACTIVE_PROCS[track] = proc
            out_lines: list[str] = []
            deadline = time.time() + 900
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                ln = raw_line.strip()
                if ln:
                    out_lines.append(ln)
                    if len(out_lines) > 200:
                        out_lines = out_lines[-200:]
                    if not ln.startswith(("{", "}", "Traceback", "File ")):
                        with _DISPATCH_LOCK:
                            DISPATCH_JOBS[track]["message"] = f"⚡ {ln[:140]}"
                            DISPATCH_JOBS[track]["updated_at"] = time.strftime("%H:%M:%S")
                if time.time() > deadline:
                    proc.kill()
                    raise TimeoutError("تجاوزت المهمة الحد الأقصى (15 دقيقة)")
            proc.wait(timeout=15)

        db_after = get_db_summary()
        stats_3d_after = get_3d_texturing_stats()
        after_map = {
            "inbox": int(db_after.get("inbox_count", 0)),
            "visual_qa": int(db_after.get("qa_issues", 0)),
            "prep_near4": int(db_after.get("near4", 0)),
            "relink": int(db_after.get("relink_failed", 0)),
            "supervisor_once": 0 if proc.returncode == 0 else 1,
            "team_3d": int(stats_3d_after.get("untextured_or_failed", 0)),
            "siglip2_batch": 0 if proc.returncode == 0 else 1,
            "clap_batch": 0 if proc.returncode == 0 else 1,
            "txtai_rebuild": 0 if proc.returncode == 0 else 1,
            "studio_factory_defects": 0 if proc.returncode == 0 else 1,
            "studio_factory_unify5": 0 if proc.returncode == 0 else 1,
            "rescue_corrupt": 0 if proc.returncode == 0 else 1,
            "close_non3d": 0 if proc.returncode == 0 else 1,
            "legacy_audit": 0 if proc.returncode == 0 else 1,
            "reprocess_worker": 0 if proc.returncode == 0 else 1,
        }
        new_rem = after_map[track]
        one_shot_tracks = {
            "supervisor_once", "siglip2_batch", "clap_batch", "txtai_rebuild",
            "studio_factory_defects", "studio_factory_unify5",
            "rescue_corrupt", "close_non3d", "legacy_audit", "reprocess_worker",
        }
        done_delta = max(0, start_rem - new_rem) if track not in one_shot_tracks else (1 if proc.returncode == 0 else 0)
        out_tail = out_lines[-1][:140] if out_lines else ""
        with _DISPATCH_LOCK:
            job = DISPATCH_JOBS[track]
            if job["status"] == "cancelled":
                return
            job["done"] = done_delta
            job["remaining"] = new_rem
            if proc.returncode == 0:
                job["status"] = "completed"
                job["succeeded"] = done_delta
                job["failed"] = 0
                if done_delta > 0:
                    job["message"] = f"تم إنجاز {done_delta} بنجاح (المتبقي: {new_rem})"
                else:
                    detail = f" — {out_tail}" if out_tail else ""
                    job["message"] = f"اكتمل الفحص (المتبقي: {new_rem}){detail}"
            else:
                job["status"] = "failed"
                job["succeeded"] = done_delta
                job["failed"] = 1
                job["message"] = f"فشل التنفيذ: {out_tail or proc.returncode}"
            job["updated_at"] = time.strftime("%H:%M:%S")
    except Exception as exc:
        with _DISPATCH_LOCK:
            job = DISPATCH_JOBS[track]
            job["status"] = "failed"
            job["failed"] = 1
            job["message"] = f"خطأ أثناء التنفيذ: {exc}"
            job["updated_at"] = time.strftime("%H:%M:%S")
    finally:
        with _DISPATCH_LOCK:
            _ACTIVE_PROCS.pop(track, None)


def dispatch_track(track: str, batch_size: int = 3) -> dict[str, Any]:
    if track not in DISPATCH_JOBS:
        return {"ok": False, "error": f"Unknown track: {track}"}
    if track == "inbox" and not inbox_auto_processing_enabled():
        return {
            "ok": False,
            "status": "WAITING_APPROVAL",
            "error": (
                "معالجة الـInbox التلقائية معطلة افتراضياً لحماية الملفات. "
                "تحتاج إلى إصلاح آلية العزل والحذف ثم تفعيلها صراحةً من الإعدادات."
            ),
        }
    if track == "team_3d":
        if not _port_open(9876):
            return {"ok": False, "error": "Blenderwright MCP (9876) غير شغّال — افتح Blender وشغّل Start Server أولاً"}
        if not _port_open(11434):
            return {"ok": False, "error": "Ollama (11434) غير شغّال — شغّل Ollama لتفعيل وكلاء فريق 3D"}
    with _DISPATCH_LOCK:
        job = DISPATCH_JOBS[track]
        if job["status"] == "running":
            return {"ok": False, "error": "المهمة قيد التنفيذ بالفعل"}
        if track not in ("supervisor_once", "team_3d") and job["remaining"] <= 0:
            return {"ok": False, "error": "لا توجد مهام معلقة للإرسال"}
    t = threading.Thread(target=_run_dispatch_worker, args=(track, batch_size), daemon=True)
    t.start()
    return {"ok": True, "track": track, "message": f"تم تفعيل الإدخال — جاري الإرسال الآن (دفعة {batch_size})"}


def get_phase3_status(probe_live: bool = False) -> dict[str, Any]:
    """Read-only visibility into Phase 3 Quality Framework, Tool Capabilities, and Production Workflows."""
    from tools.production_pipeline import PIPELINE_VERSION, WORKFLOW_SPECS
    from tools.quality_framework import FRAMEWORK_VERSION, QUALITY_PROFILES, summarize_quality_validations
    from tools.tool_capability_registry import build_capability_registry

    quality_summary = summarize_quality_validations(KNOWLEDGE_DB)
    cap_reg = build_capability_registry(probe_live=probe_live)
    return {
        "framework_version": FRAMEWORK_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "profile_count": len(QUALITY_PROFILES),
        "profiles": sorted(QUALITY_PROFILES.keys()),
        "quality_summary": quality_summary,
        "workflow_families": {
            wid: {"family": w["family"], "status": w["status"], "uses_comfyui": w["uses_comfyui"], "gpu_budget_gb": w["gpu_budget_gb"]}
            for wid, w in WORKFLOW_SPECS.items()
        },
        "tool_capabilities": cap_reg,
        "gpu_state": {"gpu_lock": GPU_LOCK.exists(), "gpu_unhealthy": gpu_is_unhealthy()},
        "worker_lifecycle": {"track": "reprocess_worker", "mode": "on_demand", "status": DISPATCH_JOBS["reprocess_worker"]["status"]},
    }


def get_full_status() -> dict[str, Any]:
    db = get_db_summary()
    stats_3d = get_3d_texturing_stats()
    _refresh_queue_counts(db, stats_3d)

    now = time.time()
    if (now - float(_SLOW_CACHE["ts"])) > 30.0 or _SLOW_CACHE["gate"] is None:
        _SLOW_CACHE["gate"] = audit_all_agents_and_quarantine(PROJECT_ROOT)
        _SLOW_CACHE["schedule"] = get_3d_schedule_status()
        _SLOW_CACHE["pids"] = _find_service_pids_snapshot()
        _SLOW_CACHE["ts"] = now

    gate = _SLOW_CACHE["gate"]
    schedule = _SLOW_CACHE["schedule"]
    cached_pids = _SLOW_CACHE["pids"]

    services_out: dict[str, Any] = {}
    for key, svc in SERVICES.items():
        port_up = _port_open(svc.get("port"))
        pids = cached_pids.get(key, [])
        services_out[key] = {
            "label": svc["label"],
            "running": port_up or bool(pids),
            "port": svc.get("port"),
            "pids": pids,
            "controllable": svc["controllable"],
            "log_tail": _tail_lines(svc.get("log"), 6),
        }

    with _DISPATCH_LOCK:
        dispatches = {k: dict(v) for k, v in DISPATCH_JOBS.items()}

    p3 = get_phase3_status(probe_live=False)
    return {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "admission_gate": gate,
        "gpu_lock": GPU_LOCK.exists(),
        "gpu_unhealthy": gpu_is_unhealthy(),
        "db": db,
        "team_3d_stats": stats_3d,
        "team_3d_schedule": schedule,
        "dispatches": dispatches,
        "services": services_out,
        "phase3_summary": {
            "framework_version": p3["framework_version"],
            "profile_count": p3["profile_count"],
            "quality_summary": p3["quality_summary"],
            "tool_capabilities_summary": p3["tool_capabilities"]["summary"],
            "workflow_count": len(p3["workflow_families"]),
        },
    }


def start_service(key: str) -> dict[str, Any]:
    if key == "comfyui_hunyuan3d":
        from start_all_services import start_comfyui_managed
        return start_comfyui_managed()
    svc = SERVICES.get(key)
    if not svc or not svc["controllable"]:
        return {"ok": False, "error": "خدمة للمراقبة فقط"}
    if key == "autonomous_supervisor":
        gate = audit_all_agents_and_quarantine(PROJECT_ROOT)
        if not gate["passed"]:
            return {"ok": False, "error": f"بوابة القبول رفضت التشغيل: {gate['violations']}"}
    if _find_pids(svc["match"]) or _port_open(svc.get("port")):
        return {"ok": True, "message": "الخدمة تعمل بالفعل"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.Popen(svc["cmd"], cwd=svc["cwd"], creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    verified = _record_control_center_process(key, proc.pid)
    if not verified:
        return {
            "ok": True, "pid": proc.pid, "owned": False,
            "message": f"تم بدء الخدمة (PID={proc.pid})، لكن تعذّر إثبات هوية العملية؛ لن توقفها اللوحة تلقائياً.",
        }
    return {"ok": True, "pid": proc.pid, "owned": True, "message": f"تم التشغيل وتسجيل الملكية (PID={proc.pid})"}


def stop_service(key: str) -> dict[str, Any]:
    """Stop only a process started by this Control Center and still matching its identity."""
    if key == "comfyui_hunyuan3d":
        from start_all_services import stop_comfyui_managed
        return stop_comfyui_managed()
    svc = SERVICES.get(key)
    if not svc or not svc["controllable"]:
        return {"ok": False, "error": "خدمة للمراقبة فقط"}

    owned, pid = _control_center_owns_current_process(key)
    if not owned or pid is None:
        return {
            "ok": False,
            "owned": False,
            "pid": pid,
            "error": "لا توجد هوية عملية مؤكدة بدأتها هذه اللوحة. لم يتم إيقاف أي عملية خارجية.",
        }
    # Revalidate the exact recorded identity immediately before the PID-scoped stop.
    still_owned, current_pid = _control_center_owns_current_process(key)
    if not still_owned or current_pid != pid:
        return {"ok": False, "owned": False, "pid": pid,
                "error": "تغيّرت هوية العملية قبل الإيقاف؛ تم الإلغاء حفاظاً على السلامة."}

    try:
        proc = subprocess.run(
            ["taskkill", "/PID", str(pid), "/F"],
            capture_output=True, text=True, timeout=8, creationflags=_NO_WINDOW,
        )
        if proc.returncode != 0:
            return {
                "ok": False, "owned": True, "pid": pid,
                "error": (proc.stderr or proc.stdout).strip() or "فشل Windows في إيقاف العملية",
            }
        _remove_control_center_process_record(key)
        _invalidate_slow_cache()
        return {"ok": True, "owned": True, "killed_pids": [pid], "message": f"تم إيقاف العملية المملوكة للوحة (PID={pid})"}
    except Exception as exc:
        return {"ok": False, "owned": True, "pid": pid, "error": str(exc)}


HTML_PAGE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Games-dev Command Center (8787)</title>
<style>
  :root {
    --bg: #050a14; --surface: rgba(15, 23, 42, 0.88); --surface-2: rgba(11, 19, 36, 0.92);
    --border: rgba(148, 163, 184, 0.16); --text: #f1f5f9; --muted: #94a3b8;
    --cyan: #38bdf8; --blue: #60a5fa; --green: #34d399; --amber: #fbbf24; --red: #fb7185;
    --shadow: 0 20px 50px rgba(0, 0, 0, 0.45), 0 1px 0 rgba(56, 189, 248, 0.08) inset;
  }
  * { box-sizing: border-box; }
  body {
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    background: radial-gradient(circle at 12% 0%, rgba(56,189,248,0.12), transparent 42%),
                radial-gradient(circle at 88% 15%, rgba(167,139,250,0.10), transparent 38%),
                var(--bg);
    color: var(--text); margin: 0; padding: 24px; line-height: 1.5; min-height: 100vh;
  }
  .wrap { max-width: 1440px; margin: 0 auto; display: flex; flex-direction: column; gap: 22px; }
  .header {
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px;
    background: var(--surface); backdrop-filter: blur(18px); border: 1px solid var(--border);
    border-radius: 22px; padding: 20px 24px; box-shadow: var(--shadow);
  }
  .header h1 { margin: 0; font-size: 1.35rem; color: var(--cyan); letter-spacing: 0.2px; }
  .meta-line { color: var(--muted); font-size: 0.85rem; margin-top: 4px; font-variant-numeric: tabular-nums; }
  .nav-group { display: flex; gap: 12px; flex-wrap: wrap; }
  a.btn, button.btn {
    display: inline-flex; align-items: center; gap: 8px; padding: 9px 16px; border-radius: 8px;
    font-size: 0.88rem; font-weight: 600; cursor: pointer; text-decoration: none;
    border: 1px solid transparent; color: #fff; background: #0284c7;
    transition-property: transform, opacity, background-color, border-color;
    transition-duration: 150ms; transition-timing-function: ease-out;
    -webkit-tap-highlight-color: transparent;
  }
  button.btn:active:not(:disabled), a.btn:active { transform: scale(0.96); }
  button.btn:disabled { opacity: 0.55; cursor: not-allowed; }
  .btn-start { background: #15803d; border-color: rgba(34,197,94,0.4); }
  .btn-start:hover:not(:disabled) { background: #16a34a; }
  .btn-stop { background: #b91c1c; border-color: rgba(239,68,68,0.4); }
  .btn-stop:hover:not(:disabled) { background: #dc2626; }
  .btn-sec { background: #1e293b; border-color: var(--border); color: var(--text); }
  .btn-sec:hover:not(:disabled) { background: #334155; }
  .btn-purple { background: #6d28d9; border-color: rgba(167,139,250,0.4); }

  .metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 16px; }
  .metric {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 14px 18px; box-shadow: var(--shadow); font-variant-numeric: tabular-nums;
  }
  .metric .v { font-size: 1.5rem; font-weight: 700; color: var(--cyan); }
  .metric .k { font-size: 0.82rem; color: var(--muted); margin-top: 2px; }

  .section-title { margin: 0 0 12px 0; font-size: 1.05rem; color: var(--blue); padding-inline-start: 10px; border-inline-start: 3px solid var(--cyan); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 18px; box-shadow: var(--shadow); min-width: 0; display: flex; flex-direction: column; gap: 12px;
  }
  .card-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  .badge {
    display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 999px;
    font-size: 0.78rem; font-weight: 700; font-variant-numeric: tabular-nums;
    white-space: nowrap; flex-shrink: 0;
  }
  .st-idle { background: rgba(245,158,11,0.16); color: var(--amber); border: 1px solid rgba(245,158,11,0.35); }
  .st-running { background: rgba(56,189,248,0.18); color: var(--cyan); border: 1px solid rgba(0,229,255,0.45); }
  .st-completed { background: rgba(34,197,94,0.18); color: var(--green); border: 1px solid rgba(34,197,94,0.4); }
  .st-failed { background: rgba(239,68,68,0.18); color: var(--red); border: 1px solid rgba(239,68,68,0.4); }

  .counters {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 10px;
    font-variant-numeric: tabular-nums; text-align: center;
  }
  .counters .c-num { font-size: 1.05rem; font-weight: 700; }
  .counters .c-lbl { font-size: 0.72rem; color: var(--muted); }
  .bar-track { height: 6px; background: #091322; border-radius: 999px; overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; background: linear-gradient(90deg, var(--blue), var(--green)); transition-property: width; transition-duration: 250ms; }
  pre {
    background: #020617; border: 1px solid var(--border); padding: 10px; border-radius: 8px;
    font-size: 0.75rem; overflow-x: auto; color: #cbd5e1; max-height: 110px; direction: ltr; text-align: left; margin: 0;
  }
  .toast {
    position: fixed; bottom: 20px; inset-inline-start: 20px; background: #0f172a; color: var(--cyan);
    border: 1px solid var(--cyan); padding: 10px 16px; border-radius: 10px; box-shadow: var(--shadow);
    display: none; z-index: 999; font-weight: 600; font-size: 0.9rem;
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition-duration: 0.01ms !important; }
  }
</style>
</head>
<body>
<div class="wrap">
  <header class="header">
    <div>
      <h1>غرفة عمليات الاستوديو الموحدة — Command Center</h1>
      <div id="ts" class="meta-line">جاري الاتصال بالخادم...</div>
    </div>
    <div class="nav-group">
      <a class="btn" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">المعرض (8765)</a>
      <a class="btn btn-purple" href="http://127.0.0.1:8188/" target="_blank">ComfyUI 3D (8188)</a>
      <a class="btn btn-sec" href="http://127.0.0.1:8765/ARCHITECTURE_VISUAL.html" target="_blank">مخطط Archify</a>
      <button id="btnSupOnce" class="btn btn-sec" onclick="dispatchTask('supervisor_once', this)">تشغيل دورة فورية</button>
      <button class="btn btn-sec" onclick="refresh(true)">تحديث</button>
    </div>
  </header>

  <section id="metrics" class="metrics"></section>

  <section class="card" style="border-color:rgba(0,229,255,0.4);">
    <div class="card-head">
      <h2 class="section-title" style="margin:0;">مصنع الإكساء ثلاثي الأبعاد المستقل (3D Factory SDK + Blenderwright 9876)</h2>
      <span id="schedBadge" class="badge st-idle">جاري الفحص...</span>
    </div>
    <div id="stats3d" class="metrics"></div>
    <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;background:var(--surface-2);border:1px solid var(--border);border-radius:10px;padding:12px 14px;">
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
        <label style="font-size:0.85rem;color:var(--muted);">حجم الدفعة:</label>
        <select id="batch3d" style="background:#030a16;color:var(--text);border:1px solid var(--border);border-radius:8px;padding:7px 10px;">
          <option value="1">1 نموذج</option>
          <option value="3" selected>3 نماذج</option>
          <option value="5">5 نماذج</option>
          <option value="10">10 نماذج</option>
        </select>
        <span id="team3dActionWrap"></span>
      </div>
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
        <label style="font-size:0.85rem;color:var(--muted);">جدولة يومية:</label>
        <input id="schedTime" type="time" value="02:00" style="background:#030a16;color:var(--text);border:1px solid var(--border);border-radius:8px;padding:6px 10px;" />
        <button class="btn btn-purple" onclick="schedule3D(this)">حفظ الجدولة</button>
        <button class="btn btn-sec" onclick="unschedule3D(this)">إلغاء الجدولة</button>
      </div>
    </div>
    <div id="team3dMsg" style="font-size:0.84rem;color:var(--muted);"></div>
    <div>
      <div style="font-size:0.86rem;color:var(--blue);font-weight:700;margin-bottom:8px;">معاينة حية لمخرجات وطابور النماذج ثلاثية الأبعاد (مرتبطة بالمعرض 8765):</div>
      <div id="previews3d" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;"></div>
    </div>
  </section>

  <section>
    <h2 class="section-title">توجيه وإرسال العملاء للمهام (Live Task Dispatch)</h2>
    <div id="dispatches" class="grid"></div>
  </section>

  <section>
    <h2 class="section-title">الخدمات والمنافذ النشطة (Services & Ports)</h2>
    <div id="services" class="grid"></div>
  </section>
</div>

<div id="toast" class="toast"></div>

<script>
const STATUS_MAP = {
  idle: { cls: 'st-idle', text: 'في الانتظار' },
  running: { cls: 'st-running', text: 'جاري التنفيذ...' },
  completed: { cls: 'st-completed', text: 'مكتمل' },
  failed: { cls: 'st-failed', text: 'فشل / مرفوض' },
};

function showToast(msg, isErr=false) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.borderColor = isErr ? '#ef4444' : '#00e5ff';
  t.style.color = isErr ? '#fca5a5' : '#00e5ff';
  t.style.display = 'block';
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { t.style.display = 'none'; }, 3500);
}

async function api(path, method='GET') {
  const r = await fetch(path, { method });
  const data = await r.json();
  if (!r.ok || data.ok === false) {
    throw new Error(data.error || ('HTTP ' + r.status));
  }
  return data;
}

async function svcAction(key, act, btn) {
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'جاري التفعيل...';
  try {
    const res = await api(`/api/${act}/${key}`, 'POST');
    showToast(res.message || 'تم التنفيذ بنجاح');
    await refresh();
  } catch (e) {
    showToast('خطأ: ' + e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

async function dispatchTask(track, btn, extraQuery='') {
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'جاري الإرسال...';
  try {
    const res = await api(`/api/dispatch/${track}${extraQuery}`, 'POST');
    showToast(res.message || 'تم تفعيل الإدخال — جاري الإرسال');
    await refresh();
  } catch (e) {
    showToast('تعذر الإرسال: ' + e.message, true);
    btn.disabled = false;
    btn.textContent = orig;
  }
}

async function run3DNow(btn) {
  const b = document.getElementById('batch3d').value || '3';
  await dispatchTask('team_3d', btn, `?batch=${encodeURIComponent(b)}`);
}

async function schedule3D(btn) {
  const t = document.getElementById('schedTime').value || '02:00';
  const b = document.getElementById('batch3d').value || '3';
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'جاري الحفظ...';
  try {
    const res = await api(`/api/schedule/team_3d?time=${encodeURIComponent(t)}&batch=${encodeURIComponent(b)}`, 'POST');
    showToast(res.message || 'تمت الجدولة بنجاح');
    await refresh();
  } catch (e) {
    showToast('فشلت الجدولة: ' + e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

async function unschedule3D(btn) {
  const orig = btn.textContent;
  btn.disabled = true;
  try {
    const res = await api('/api/unschedule/team_3d', 'POST');
    showToast(res.message || 'تم إلغاء الجدولة');
    await refresh();
  } catch (e) {
    showToast('خطأ: ' + e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

async function refresh(manual=false) {
  try {
    const d = await api('/api/status');
    const gateOk = d.admission_gate && d.admission_gate.passed;
    document.getElementById('ts').textContent =
      `آخر تحديث: ${d.timestamp} | بوابة القبول: ${gateOk ? 'معتمدة' : 'مرفوضة'} | GPU Lock: ${d.gpu_lock ? 'مشغول' : 'متاح'}`;

    const db = d.db || {};
    document.getElementById('metrics').innerHTML = `
      <div class="metric"><div class="v">${db.total_assets ?? '-'}</div><div class="k">إجمالي الأصول</div></div>
      <div class="metric"><div class="v">${db.size_gb ?? '-'} GB</div><div class="k">الحجم الكلي</div></div>
      <div class="metric"><div class="v" style="color:var(--green)">${db.qa_verified ?? '-'}</div><div class="k">معتمد QA</div></div>
      <div class="metric"><div class="v" style="color:var(--amber)">${db.near4 ?? '-'}</div><div class="k">أولويات التجهيز (4/5)</div></div>
      <div class="metric"><div class="v" style="color:var(--red)">${db.qa_issues ?? '-'}</div><div class="k">بحاجة لفحص الصور</div></div>
      <div class="metric"><div class="v" style="color:var(--blue)">${db.relink_failed ?? '-'}</div><div class="k">Relink Failed</div></div>
    `;

    const s3 = d.team_3d_stats || {};
    const sch = d.team_3d_schedule || {};
    const sb = document.getElementById('schedBadge');
    sb.className = 'badge ' + (sch.scheduled ? 'st-completed' : 'st-idle');
    sb.textContent = sch.scheduled ? `مجدول يومياً (${sch.next_run || 'نشط'})` : 'غير مجدول (يدوي)';

    document.getElementById('stats3d').innerHTML = `
      <div class="metric"><div class="v">${s3.total_3d ?? '-'}</div><div class="k">إجمالي النماذج 3D</div></div>
      <div class="metric"><div class="v" style="color:var(--green)">${s3.textured_ok ?? '-'}</div><div class="k">نماذج مكسوّة وسليمة</div></div>
      <div class="metric"><div class="v" style="color:var(--red)">${s3.untextured_or_failed ?? '-'}</div><div class="k">غير مكسوّة / بحاجة إكساء</div></div>
      <div class="metric"><div class="v" style="color:var(--amber)">${s3.relink_failed ?? '-'}</div><div class="k">مقطوعة الإكساء (RELINK_FAILED)</div></div>
    `;

    const j3d = (d.dispatches || {}).team_3d || {};
    const wrap3d = document.getElementById('team3dActionWrap');
    if (j3d.status === 'running') {
      wrap3d.innerHTML = `<span class="badge st-running">⏳ جاري تشغيل فريق 3D الآن...</span>`;
    } else if ((s3.untextured_or_failed || 0) > 0) {
      wrap3d.innerHTML = `<button class="btn btn-start" onclick="run3DNow(this)">▶ تشغيل فريق الإكساء 3D الآن</button>`;
    } else {
      wrap3d.innerHTML = `<span class="badge st-completed">✓ جميع النماذج مكسوّة</span>`;
    }
    document.getElementById('team3dMsg').textContent = `الحالة: ${j3d.message || 'جاهز'}${j3d.updated_at ? ' • ' + j3d.updated_at : ''}`;

    const prevBox = document.getElementById('previews3d');
    prevBox.innerHTML = (s3.recent_previews || []).map(p => `
      <a href="http://127.0.0.1:8765/GALLERY.html?asset=${encodeURIComponent(p.asset_id)}" target="_blank" style="text-decoration:none;color:inherit;background:#091322;border:1px solid var(--border);border-radius:10px;padding:8px;display:flex;flex-direction:column;gap:6px;">
        <img src="${p.preview_url}" alt="${p.name}" style="width:100%;height:96px;object-fit:contain;background:#030a16;border-radius:6px;outline:1px solid oklch(1 0 0 / 0.1);outline-offset:-1px;" />
        <div style="font-size:0.78rem;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;direction:ltr;text-align:left;">${p.name}</div>
        <div style="font-size:0.72rem;color:var(--muted);">${p.relink_status} • ${p.score}/5</div>
      </a>
    `).join('');

    const dispBox = document.getElementById('dispatches');
    dispBox.innerHTML = '';
    let anyRunning = false;
    for (const [k, j] of Object.entries(d.dispatches || {})) {
      if (j.status === 'running') anyRunning = true;
      const st = STATUS_MAP[j.status] || STATUS_MAP.idle;
      const pct = j.total > 0 ? Math.min(100, Math.round((j.done / j.total) * 100)) : 0;
      const showBtn = (j.status !== 'running') && (k === 'supervisor_once' || j.remaining > 0);
      const actionHtml = showBtn
        ? `<button class="btn btn-start" onclick="dispatchTask('${k}', this)">▶ إرسال المهمة (${j.remaining})</button>`
        : (j.status === 'running'
            ? `<div style="color:var(--cyan);font-size:0.85rem;font-weight:600;">⏳ جاري الإرسال والتنفيذ بواسطة (${j.agent})...</div>`
            : `<div style="color:var(--green);font-size:0.85rem;">✓ لا توجد مهام معلقة حالياً</div>`);

      dispBox.innerHTML += `
        <div class="card">
          <div class="card-head">
            <strong>${j.label}</strong>
            <span class="badge ${st.cls}">${st.text}</span>
          </div>
          <div class="counters">
            <div><div class="c-num">${j.done}</div><div class="c-lbl">المنجز</div></div>
            <div><div class="c-num" style="color:var(--amber)">${j.remaining}</div><div class="c-lbl">المتبقي</div></div>
            <div><div class="c-num" style="color:var(--green)">${j.succeeded}</div><div class="c-lbl">ناجح/معتمد</div></div>
            <div><div class="c-num" style="color:var(--red)">${j.failed}</div><div class="c-lbl">غير معتمد</div></div>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          <div style="font-size:0.82rem;color:var(--muted);">${j.message}${j.updated_at ? ' • ' + j.updated_at : ''}</div>
          ${actionHtml}
        </div>`;
    }

    const svcBox = document.getElementById('services');
    svcBox.innerHTML = '';
    for (const [k, s] of Object.entries(d.services || {})) {
      const badge = s.running
        ? '<span class="badge st-completed">● يعمل</span>'
        : '<span class="badge st-failed">○ متوقف</span>';
      const btns = s.controllable
        ? `<div style="display:flex;gap:12px;">
             <button class="btn btn-start" onclick="svcAction('${k}','start', this)" ${s.running ? 'disabled' : ''}>▶ تشغيل</button>
             <button class="btn btn-stop" onclick="svcAction('${k}','stop', this)" ${!s.running ? 'disabled' : ''}>■ إيقاف</button>
           </div>`
        : `<div style="color:var(--muted);font-size:0.82rem;">مراقبة فقط ${s.port ? '(منفذ ' + s.port + ')' : ''}</div>`;
      const logs = (s.log_tail && s.log_tail.length) ? `<pre>${s.log_tail.join('\\n')}</pre>` : '';
      svcBox.innerHTML += `<div class="card"><div class="card-head"><strong>${s.label}</strong>${badge}</div>${btns}${logs}</div>`;
    }

    window._pollMs = anyRunning ? 1500 : 5000;
    if (manual) showToast('تم تحديث الحالة');
  } catch (e) {
    showToast('تعذر جلب الحالة: ' + e.message, true);
  }
}

async function loop() {
  await refresh();
  setTimeout(loop, window._pollMs || 5000);
}
loop();
</script>
</body>
</html>
"""


UNIFIED_HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>استوديو Games-dev — لوحة التحكم الموحّدة</title>
<style>
  :root {
    --bg: #0e1014;
    --panel: #151820;
    --panel-2: #1b1f29;
    --border: #262b36;
    --border-strong: #3a4152;
    --text: #f2f4f8;
    --muted: #98a1b2;
    --dim: #6e7787;
    --btn-bg: #202531;
    --btn-primary-bg: #f2f4f8;
    --btn-primary-text: #0e1014;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; padding: 0; background: var(--bg); color: var(--text); font-family: "Cairo", "Tajawal", "Segoe UI", Tahoma, Arial, sans-serif; line-height: 1.6; }
  body { display: flex; min-height: 100vh; }

  .sidebar {
    width: 260px; flex-shrink: 0; background: #11141b; border-left: 1px solid var(--border);
    padding: 24px 16px; display: flex; flex-direction: column; gap: 6px;
    position: sticky; top: 0; height: 100vh;
  }
  .brand { padding: 0 10px 18px; border-bottom: 1px solid var(--border); margin-bottom: 10px; }
  .brand-title { font-size: 16px; font-weight: 700; letter-spacing: 0.2px; color: var(--text); }
  .brand-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }

  .nav-btn {
    width: 100%; text-align: right; background: transparent; border: 1px solid transparent;
    color: var(--muted); padding: 10px 12px; border-radius: 8px; cursor: pointer;
    font-size: 14px; font-family: inherit; transition: background .15s, color .15s, border-color .15s;
  }
  .nav-btn:hover { background: var(--panel); color: var(--text); }
  .nav-btn.active { background: var(--panel-2); border-color: var(--border-strong); color: var(--text); font-weight: 600; }

  .sidebar-footer { margin-top: auto; padding-top: 14px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }

  .main { flex: 1; min-width: 0; padding: 28px 34px; max-width: 1280px; margin: 0 auto; width: 100%; overflow-x: hidden; }
  .section { display: none; }
  .section.active { display: block; }

  .page-head { margin-bottom: 22px; padding-bottom: 14px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
  .page-title { font-size: 22px; font-weight: 700; margin: 0; }
  .page-desc { font-size: 14px; color: var(--muted); margin: 4px 0 0; max-width: 720px; }

  .grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; margin-bottom: 18px; }

  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; }
  .card-title { font-size: 15px; font-weight: 700; margin: 0 0 6px; }
  .kpi-label { font-size: 12px; color: var(--muted); }
  .kpi-val { font-size: 24px; font-weight: 700; margin-top: 4px; color: var(--text); }
  .kpi-note { font-size: 12px; color: var(--muted); margin-top: 4px; }

  .btn-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .btn {
    background: var(--btn-bg); color: var(--text); border: 1px solid var(--border);
    padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 13px;
    font-family: inherit; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
  }
  .btn:hover { border-color: var(--border-strong); background: #262c3a; }
  .btn.primary { background: var(--btn-primary-bg); color: var(--btn-primary-text); border-color: var(--btn-primary-bg); font-weight: 600; }
  .btn.primary:hover { background: #dce0e8; }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }

  .status-text { font-size: 13px; font-weight: 600; color: var(--text); }
  .muted { color: var(--muted); font-size: 13px; }
  .meta-line { font-size: 12px; color: var(--muted); margin-top: 6px; }

  .meter { height: 6px; background: #232834; border-radius: 99px; overflow: hidden; margin-top: 10px; }
  .meter > div { height: 100%; background: #d5dbe6; }

  .notice { background: var(--panel-2); border: 1px solid var(--border-strong); border-radius: 8px; padding: 10px 14px; font-size: 13px; color: var(--text); margin-bottom: 16px; display: none; }
  .notice.show { display: block; }

  table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 10px; table-layout: auto; }
  th, td { text-align: right; padding: 10px 10px; border-bottom: 1px solid var(--border); vertical-align: top; word-break: break-word; }
  th { color: var(--muted); font-weight: 600; font-size: 12px; }

  input[type=search], select {
    background: var(--bg); color: var(--text); border: 1px solid var(--border);
    padding: 8px 12px; border-radius: 8px; font-size: 13px; font-family: inherit;
  }
  details { margin-top: 16px; background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px 16px; overflow-x: auto; max-width: 100%; }
  summary { cursor: pointer; font-weight: 600; font-size: 13px; color: var(--muted); }
  pre { background: #0a0c10; border: 1px solid var(--border); padding: 12px; border-radius: 8px; font-size: 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; max-width: 100%; direction: ltr; text-align: left; color: #cfd6e3; }

  @media (max-width: 1120px) {
    .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 860px) {
    body { flex-direction: column; }
    .sidebar { width: 100%; height: auto; position: static; border-left: none; border-bottom: 1px solid var(--border); }
    .main { padding: 18px 16px; }
    .grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>

<aside class="sidebar">
  <div class="brand">
    <div class="brand-title">استوديو Games-dev</div>
    <div class="brand-sub">لوحة التحكم الموحّدة</div>
  </div>
  <button class="nav-btn active" data-tab="overview" onclick="showTab('overview')">1. الرئيسية</button>
  <button class="nav-btn" data-tab="assets" onclick="showTab('assets')">2. مكتبة الأصول</button>
  <button class="nav-btn" data-tab="generation" onclick="showTab('generation')">3. مركز التوليد</button>
  <button class="nav-btn" data-tab="pipeline" onclick="showTab('pipeline')">4. خط الإنتاج</button>
  <button class="nav-btn" data-tab="resources" onclick="showTab('resources')">5. موارد الجهاز</button>
  <button class="nav-btn" data-tab="services" onclick="showTab('services')">6. الأدوات والخدمات</button>
  <button class="nav-btn" data-tab="settings" onclick="showTab('settings')">7. الإعدادات</button>

  <div class="sidebar-footer">
    <a class="btn" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">فتح معرض الأصول</a>
    <a class="btn" href="http://127.0.0.1:8188/" target="_blank">فتح ComfyUI</a>
    <button class="btn" onclick="refreshAll()">تحديث الحالة</button>
  </div>
</aside>

<main class="main">
  <div id="global-notice" class="notice"></div>

  <!-- 1. الرئيسية -->
  <section id="sec-overview" class="section active">
    <div class="page-head">
      <div>
        <h2 class="page-title">الرئيسية</h2>
        <p class="page-desc">نقطة الانطلاق الموحّدة لإدارة الاستوديو: راقب جاهزية الجهاز والخدمات، شغّل ComfyUI بضغطة واحدة، وانتقل مباشرة إلى مكتبة الأصول أو مركز التوليد.</p>
      </div>
      <div class="btn-row">
        <a class="btn primary" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">فتح مكتبة الأصول</a>
        <button class="btn" onclick="showTab('generation')">الانتقال إلى مركز التوليد</button>
      </div>
    </div>

    <div class="grid" id="overview-kpis"></div>

    <div class="card" style="margin-bottom:16px;">
      <div class="card-title">التحكم السريع في ComfyUI</div>
      <p class="muted" id="overview-comfy-desc" style="margin:0 0 12px;">جاري فحص حالة ComfyUI...</p>
      <div class="btn-row">
        <button class="btn primary" onclick="comfyAction('start')">تشغيل ComfyUI</button>
        <button class="btn" onclick="comfyAction('stop')">إيقاف آمن</button>
        <button class="btn" onclick="comfyAction('restart')">إعادة تشغيل</button>
        <a class="btn" id="btn-open-comfy" href="http://127.0.0.1:8188/" target="_blank">فتح واجهة ComfyUI</a>
        <button class="btn" onclick="freeComfy()">تفريغ ذاكرة كرت الشاشة</button>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-title">ما يمكنك فعله الآن</div>
        <p class="muted">تصفح الأصول والبحث الدلالي، تجهيز المجسمات بـ LOD ومصادمات UCX، ضغط ملفات GLB لـ Unity، وفحص جاهزية الموارد قبل أي مهمة ثقيلة.</p>
      </div>
      <div class="card">
        <div class="card-title">ما يتوقف على تشغيل برنامج أو موافقة</div>
        <p class="muted">تلوين PBR عبر Hunyuan3D يحتاج تشغيل ComfyUI (مع إغلاق Unity)، وتنزيل أوزان FLUX أو UniRig أو تفعيل LocalAI ينتظر موافقتك الصريحة.</p>
      </div>
    </div>
  </section>

  <!-- 2. مكتبة الأصول -->
  <section id="sec-assets" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">مكتبة الأصول</h2>
        <p class="page-desc">تضم المكتبة 3,131 أصلاً محفوظاً دون تعديل قسري. يمكنك فتح المعرض التفاعلي أو مدير الأصول المكتبي المعدّل، ومراجعة خطة المعالجة المنظمة للطابور.</p>
      </div>
      <div class="btn-row">
        <a class="btn primary" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">فتح المعرض التفاعلي</a>
        <button class="btn" onclick="openGameAssetManager()">فتح Game Asset Manager</button>
      </div>
    </div>
    <div class="grid" id="asset-kpis"></div>
    <div class="card">
      <div class="card-title">خطة المعالجة المرحلية للطابور (قراءة فقط — دون تنفيذ تلقائي)</div>
      <table id="queue-table"></table>
    </div>
  </section>

  <!-- 3. مركز التوليد -->
  <section id="sec-generation" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">مركز التوليد</h2>
        <p class="page-desc">جميع عمليات التوليد والتجهيز مرتبة حسب المهمة. الأدوات غير الجاهزة موضحة بصراحة دون أزرار وهمية، سواء كانت تعمل عبر ComfyUI أو كأدوات مستقلة.</p>
      </div>
      <div class="btn-row">
        <button class="btn primary" onclick="comfyAction('start')">تشغيل ComfyUI</button>
        <a class="btn" href="http://127.0.0.1:8188/" target="_blank">فتح ComfyUI</a>
      </div>
    </div>
    <div class="grid-2" id="gen-tasks-grid"></div>
  </section>

  <!-- 4. خط الإنتاج -->
  <section id="sec-pipeline" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">خط الإنتاج</h2>
        <p class="page-desc">الأدوات المتحققة فعلياً لتجهيز الأصول من Blender إلى Unity: التنظيف، توليد LOD، المصادمات، ضغط GLB، والتحقق البرمجي والبصري.</p>
      </div>
    </div>
    <div class="grid-2" id="pipeline-grid"></div>
  </section>

  <!-- 5. موارد الجهاز -->
  <section id="sec-resources" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">موارد الجهاز</h2>
        <p class="page-desc">مراقبة حية لذاكرة كرت الشاشة (RTX 5060 — 8 جيجابايت) والذاكرة العشوائية (32 جيجابايت) مع فحص الجاهزية قبل تشغيل أي مهمة ثقيلة.</p>
      </div>
      <div class="btn-row">
        <button class="btn" onclick="freeComfy()">تفريغ ذاكرة ComfyUI</button>
        <button class="btn" onclick="refreshAll()">تحديث القياسات</button>
      </div>
    </div>
    <div class="grid" id="res-kpis"></div>
    <div class="card">
      <div class="card-title">فحص جاهزية مهمة قبل التشغيل</div>
      <p class="muted" style="margin:0 0 12px;">اختر مهمة للتحقق مما إذا كانت الذاكرة المتاحة والترخيص وحالة البرامج تسمح بتشغيلها الآن.</p>
      <div class="btn-row" style="margin-bottom:12px;">
        <select id="workload-select"></select>
        <button class="btn primary" onclick="runPreflight()">فحص الجاهزية الآن</button>
      </div>
      <div id="preflight-summary" class="status-text">اختر مهمة واضغط «فحص الجاهزية الآن».</div>
      <details>
        <summary>التفاصيل التقنية لفحص الجاهزية</summary>
        <pre id="preflight-raw">{}</pre>
      </details>
    </div>
  </section>

  <!-- 6. الأدوات والخدمات -->
  <section id="sec-services" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">الأدوات والخدمات</h2>
        <p class="page-desc">حالة خدمات الاستوديو بلغة واضحة مع أزرار التشغيل والفتح المدعومة فعلياً. التفاصيل التقنية والمنافذ محفوظة في القسم المتقدم بالأسفل.</p>
      </div>
    </div>
    <div class="card">
      <table id="services-table"></table>
    </div>
    <details>
      <summary>التفاصيل التقنية المتقدمة (المنافذ، البروتوكولات، وسجل الأدوات القابل للبحث)</summary>
      <div style="margin:12px 0;">
        <input id="tool-search" type="search" placeholder="ابحث في سجل الأدوات..." oninput="renderTools()" style="width:100%;max-width:380px;" />
      </div>
      <table id="tools-table"></table>
    </details>
  </section>

  <!-- 7. الإعدادات -->
  <section id="sec-settings" class="section">
    <div class="page-head">
      <div>
        <h2 class="page-title">الإعدادات والصيانة</h2>
        <p class="page-desc">معلومات بيئة ComfyUI وتفسير تحذير CUDA 13.0، حالة بوابة الامتثال، والملفات المعزولة في الحجر العكسي.</p>
      </div>
    </div>
    <div class="card" style="margin-bottom:16px;">
      <div class="card-title">بيئة ComfyUI وتحذير CUDA 13.0</div>
      <div id="comfy-env-box" class="muted">جاري التحميل...</div>
    </div>
    <div class="card" style="margin-bottom:16px;">
      <div class="card-title">بوابة الامتثال والمكونات المعزولة (الحجر العكسي)</div>
      <div id="compliance-box" class="muted" style="margin-bottom:10px;"></div>
      <table id="quarantine-table"></table>
    </div>
    <details>
      <summary>سجل تشغيل ComfyUI الأخير (للتشخيص المتقدم)</summary>
      <pre id="comfy-log-tail">لا يوجد سجل بعد.</pre>
    </details>
  </section>
</main>

<script>
let SNAP = null;
const SVC_AR = {
  control_center: ["لوحة التحكم الموحّدة", "الواجهة الرئيسية لإدارة الاستوديو بالكامل"],
  studio_gallery: ["معرض مكتبة الأصول", "تصفح الأصول والبحث الدلالي والمعاينة التفاعلية"],
  hybrid_gateway: ["بوابة الذكاء الاصطناعي الهجينة", "توجيه الطلبات بين النماذج المحلية والسحابية"],
  txtai_search: ["محرك البحث الدلالي", "بحث فوري بالمعنى بالعربية والإنجليزية على المعالج"],
  comfyui_api: ["محرك التوليد ComfyUI", "تلوين PBR ثلاثي الأبعاد وتشغيل مسارات التوليد"],
  ollama: ["نماذج Ollama المحلية", "الفحص البصري والمساعدة النصية محلياً"],
  unity_mcp_editor: ["محرر Unity (جسر MCP)", "اتصال مباشر بمشروع UnityAssetLab"],
  unity_cli_pipeline: ["واجهة أوامر Unity CLI", "تنفيذ أوامر الفحص والمشهد عبر سطر الأوامر"],
  ai_game_developer_relay: ["جسر AI Game Developer", "استعلامات المشهد والتقاط الصور داخل Unity"],
  blenderwright_mcp: ["جسر Blender 5.3", "التحكم التفاعلي في Blender للمجسمات والخامات"],
  visualstudio_mcp: ["محرر Visual Studio 2026", "بناء وتشخيص شيفرة C# وC++"],
  localai_selective: ["LocalAI (مخطط اختياري)", "تجربة مستقبلية للحركة النصية والصوت المحلي"],
  game_asset_manager: ["مدير الأصول المكتبي", "تطبيق Game-Asset-Manager المعدّل"],
};

function stateAr(st){
  const map = {
    running: "يعمل",
    verified_operational: "جاهز للتشغيل",
    available: "متاح",
    installed: "مثبّت (يحتاج إعداداً)",
    waiting_for_tool: "متوقف",
    waiting_for_user_approval: "بانتظار موافقتك",
    integration_incomplete: "يحتاج إعداداً",
    resource_blocked: "يتجاوز ذاكرة الجهاز حالياً",
    license_review_required: "يحتاج مراجعة ترخيص",
    external_server_only: "يتطلب خادماً خارجياً",
    disabled: "غير مفعّل",
    obsolete_quarantined: "معزول في الحجر العكسي"
  };
  return map[st] || st;
}

function showNotice(msg){
  const el = document.getElementById("global-notice");
  el.textContent = msg;
  el.classList.add("show");
}

function showTab(id){
  document.querySelectorAll(".section").forEach(s => s.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.remove("active"));
  const sec = document.getElementById("sec-" + id);
  const btn = document.querySelector('.nav-btn[data-tab="' + id + '"]');
  if(sec) sec.classList.add("active");
  if(btn) btn.classList.add("active");
  if(location.hash !== "#" + id) history.replaceState(null, "", "#" + id);
}

async function comfyAction(act){
  showNotice("جاري تنفيذ العملية على ComfyUI...");
  try {
    const r = await fetch("/api/comfy/" + act, { method: "POST" });
    const d = await r.json();
    showNotice(d.message || JSON.stringify(d));
    setTimeout(refreshAll, 1200);
  } catch(e){
    showNotice("تعذر تنفيذ العملية: " + e);
  }
}

async function freeComfy(){
  showNotice("جاري تفريغ ذاكرة ComfyUI...");
  try {
    const r = await fetch("/api/unified/comfy-free", { method: "POST" });
    const d = await r.json();
    showNotice(d.ok ? "تم تفريغ ذاكرة كرت الشاشة بنجاح." : ("تعذر تفريغ الذاكرة: " + (d.error || "ComfyUI غير متصل")));
    refreshAll();
  } catch(e){ showNotice("خطأ: " + e); }
}

async function openGameAssetManager(){
  try {
    const r = await fetch("http://127.0.0.1:8765/api/open-tool", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({tool: "gam"})
    });
    const d = await r.json();
    showNotice(d.ok ? "تم إرسال أمر فتح Game Asset Manager." : "تعذر فتح التطبيق من المعرض.");
  } catch(e){
    showNotice("تأكد من تشغيل معرض الأصول أولاً، أو شغّل START_GAME_ASSET_MANAGER.bat.");
  }
}

async function runPreflight(){
  const w = document.getElementById("workload-select").value;
  const r = await fetch("/api/unified/preflight?workload=" + encodeURIComponent(w));
  const d = await r.json();
  const stateMap = {
    READY: "جاهز للتشغيل الآن",
    READY_WITH_LOWVRAM_OFFLOAD: "جاهز للتشغيل بوضع توفير الذاكرة",
    WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS: "بانتظار موافقتك لإغلاق البرامج المفتوحة أولاً",
    BLOCKED_INSUFFICIENT_VRAM: "غير متاح الآن — ذاكرة كرت الشاشة المتاحة غير كافية",
    BLOCKED_INSUFFICIENT_RAM: "غير متاح الآن — الذاكرة العشوائية المتاحة غير كافية",
    BLOCKED_GPU_LOCK_HELD: "متوقف مؤقتاً — توجد مهمة أخرى تستخدم كرت الشاشة حالياً",
    EXTERNAL_SERVER_ONLY: "يتطلب خادماً خارجياً بذاكرة أكبر من 8 جيجابايت",
    LICENSE_REVIEW_REQUIRED: "يحتاج مراجعة الترخيص قبل الاستخدام التجاري"
  };
  document.getElementById("preflight-summary").textContent = (stateMap[d.state] || d.state) + " — " + (d.reason || "");
  document.getElementById("preflight-raw").textContent = JSON.stringify(d, null, 2);
}

function renderTools(){
  if(!SNAP) return;
  const q = (document.getElementById("tool-search").value || "").toLowerCase();
  const rows = SNAP.tools.tools.filter(t => !q || (t.name + t.category + t.state + t.license).toLowerCase().includes(q));
  document.getElementById("tools-table").innerHTML =
    "<tr><th>الأداة</th><th>التصنيف</th><th>الحالة</th><th>الترخيص</th><th>المسار</th></tr>" +
    rows.map(t => `<tr><td>${t.name}</td><td class="muted">${t.category}</td><td class="status-text">${stateAr(t.state)}</td><td class="muted">${t.license}</td><td class="muted" style="direction:ltr;text-align:left;">${t.entrypoint}</td></tr>`).join("");
}

async function refreshAll(){
  const r = await fetch("/api/unified/snapshot");
  SNAP = await r.json();
  const res = SNAP.resources, srv = SNAP.services, qp = SNAP.queue_plan, comfy = SNAP.comfyui, gen = SNAP.generation;
  const vramPct = res.vram_total_mb ? Math.round(100 * res.vram_used_mb / res.vram_total_mb) : 0;
  const ramUsed = Math.max(0, res.ram_total_mb - res.ram_free_mb);
  const ramPct = res.ram_total_mb ? Math.round(100 * ramUsed / res.ram_total_mb) : 0;

  document.getElementById("overview-kpis").innerHTML = `
    <div class="card"><div class="kpi-label">الخدمات النشطة</div><div class="kpi-val">${srv.running_count} من ${srv.total}</div><div class="kpi-note">فحص حي مباشر</div></div>
    <div class="card"><div class="kpi-label">مكتبة الأصول</div><div class="kpi-val">${qp.total_assets}</div><div class="kpi-note">${qp.total_queued} في الطابور · ${qp.manual_user_locked} مقفلة يدوياً</div></div>
    <div class="card"><div class="kpi-label">ذاكرة كرت الشاشة المتاحة</div><div class="kpi-val">${(res.vram_free_mb/1024).toFixed(1)} GB</div><div class="meter"><div style="width:${vramPct}%"></div></div><div class="kpi-note">${res.gpu_name}</div></div>
    <div class="card"><div class="kpi-label">الذاكرة العشوائية المتاحة</div><div class="kpi-val">${(res.ram_free_mb/1024).toFixed(1)} GB</div><div class="meter"><div style="width:${ramPct}%"></div></div><div class="kpi-note">من إجمالي ${(res.ram_total_mb/1024).toFixed(1)} GB</div></div>`;

  document.getElementById("overview-comfy-desc").textContent =
    `الحالة الحالية: ${comfy.status_ar}` +
    (comfy.reachable ? ` — متصل وجاهز (${gen.live_node_count} عقدة محمّلة، منها ${gen.hy3d_live_nodes} لـ Hunyuan3D).` : " — اضغط «تشغيل ComfyUI» لبدء المحرك في الخلفية بوضع توفير الذاكرة.");

  document.getElementById("asset-kpis").innerHTML = `
    <div class="card"><div class="kpi-label">إجمالي الأصول</div><div class="kpi-val">${qp.total_assets}</div></div>
    <div class="card"><div class="kpi-label">مهام الطابور</div><div class="kpi-val">${qp.total_queued}</div></div>
    <div class="card"><div class="kpi-label">أصول مقفلة يدوياً</div><div class="kpi-val">${qp.manual_user_locked}</div></div>
    <div class="card"><div class="kpi-label">تحتاج فرز ترخيص</div><div class="kpi-val">${qp.unknown_license_count}</div></div>`;

  document.getElementById("queue-table").innerHTML =
    "<tr><th>المرحلة</th><th>المهمة</th><th>الأداة المسؤولة</th><th>الوصف</th></tr>" +
    (qp.recommended_order || []).map(x => `<tr><td>${x.stage}</td><td>${x.action}</td><td class="muted">${x.worker}</td><td class="muted">${x.note}</td></tr>`).join("");

  document.getElementById("gen-tasks-grid").innerHTML = (SNAP.generation_tasks || []).map(t => {
    let actionHtml = "";
    if(t.action_type === "open_comfyui"){
      actionHtml = `<a class="btn primary" href="http://127.0.0.1:8188/" target="_blank">فتح في ComfyUI</a>`;
    } else if(t.action_type === "start_comfyui"){
      actionHtml = `<button class="btn" onclick="comfyAction('start')">تشغيل ComfyUI أولاً</button>`;
    } else if(t.action_type === "open_gallery"){
      actionHtml = `<a class="btn primary" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">تشغيل من مكتبة الأصول</a>`;
    }
    return `<div class="card">
      <div class="card-title">${t.title_ar}</div>
      <p class="muted" style="margin:0 0 8px;">${t.desc_ar}</p>
      <div class="meta-line"><strong>المدخل:</strong> ${t.input_ar}</div>
      <div class="meta-line"><strong>المخرج:</strong> ${t.output_ar}</div>
      <div class="meta-line"><strong>آلية التنفيذ:</strong> ${t.engine_ar}</div>
      <div class="meta-line"><strong>الحالة:</strong> <span class="status-text">${t.status_ar}</span></div>
      ${actionHtml ? `<div class="btn-row" style="margin-top:12px;">${actionHtml}</div>` : ""}
    </div>`;
  }).join("");

  const verifiedPipe = SNAP.tools.tools.filter(t => t.state === "verified_operational");
  document.getElementById("pipeline-grid").innerHTML = verifiedPipe.map(t => `
    <div class="card">
      <div class="card-title">${t.name}</div>
      <div class="meta-line"><strong>الحالة:</strong> <span class="status-text">${stateAr(t.state)}</span></div>
      <div class="meta-line"><strong>المدخلات:</strong> ${t.inputs.join("، ")}</div>
      <div class="meta-line"><strong>المخرجات:</strong> ${t.outputs.join("، ")}</div>
      <div class="meta-line"><strong>الترخيص:</strong> ${t.license}</div>
    </div>`).join("");

  document.getElementById("res-kpis").innerHTML = `
    <div class="card"><div class="kpi-label">ذاكرة كرت الشاشة المستخدمة</div><div class="kpi-val">${res.vram_used_mb} / ${res.vram_total_mb} MiB</div><div class="meter"><div style="width:${vramPct}%"></div></div></div>
    <div class="card"><div class="kpi-label">الذاكرة العشوائية المتاحة</div><div class="kpi-val">${(res.ram_free_mb/1024).toFixed(1)} / ${(res.ram_total_mb/1024).toFixed(1)} GB</div><div class="meter"><div style="width:${ramPct}%"></div></div></div>
    <div class="card"><div class="kpi-label">قفل كرت الشاشة الموحّد</div><div class="kpi-val">${res.gpu_lock_held ? "مشغول" : "متاح"}</div></div>
    <div class="card"><div class="kpi-label">محرر Unity</div><div class="kpi-val">${res.unity_port_open ? "مفتوح" : "مغلق"}</div></div>`;

  const sel = document.getElementById("workload-select");
  if(!sel.options.length){
    sel.innerHTML = SNAP.workloads.map(w => `<option value="${w}">${w}</option>`).join("");
  }

  document.getElementById("services-table").innerHTML =
    "<tr><th>الخدمة</th><th>الوظيفة</th><th>الحالة</th><th>إجراء</th></tr>" +
    srv.services.map(s => {
      const pair = SVC_AR[s.id] || [s.name, ""];
      let act = '<span class="muted">—</span>';
      if(s.id === "comfyui_api"){
        act = s.reachable
          ? `<div class="btn-row"><a class="btn" href="http://127.0.0.1:8188/" target="_blank">فتح</a><button class="btn" onclick="comfyAction('stop')">إيقاف</button></div>`
          : `<button class="btn" onclick="comfyAction('start')">تشغيل</button>`;
      } else if(s.id === "studio_gallery" && s.reachable){
        act = `<a class="btn" href="http://127.0.0.1:8765/GALLERY.html" target="_blank">فتح المعرض</a>`;
      } else if(s.id === "game_asset_manager"){
        act = `<button class="btn" onclick="openGameAssetManager()">فتح التطبيق</button>`;
      }
      return `<tr><td><strong>${pair[0]}</strong></td><td class="muted">${pair[1]}</td><td class="status-text">${stateAr(s.state)}</td><td>${act}</td></tr>`;
    }).join("");

  renderTools();

  document.getElementById("comfy-env-box").innerHTML = `
    <p style="margin:0 0 8px;"><strong>البيئة النشطة حالياً:</strong> ${comfy.active_venv}</p>
    <p style="margin:0 0 8px;"><strong>البيئة المعزولة الحديثة:</strong> ${comfy.isolated_venv_cu130}</p>
    <p style="margin:0;"><strong>توضيح تحذير CUDA 13.0:</strong> ${comfy.cuda_warning_explanation_ar}</p>`;

  document.getElementById("compliance-box").textContent =
    SNAP.compliance.passed ? "بوابة الامتثال: ناجحة دون أي مخالفات." : ("مخالفات: " + JSON.stringify(SNAP.compliance.violations));

  document.getElementById("quarantine-table").innerHTML =
    "<tr><th>الملف المعزول</th><th>مسار الحجر العكسي</th><th>الحجم</th></tr>" +
    (SNAP.quarantine || []).map(q => `<tr><td>${q.name}</td><td class="muted" style="direction:ltr;text-align:left;">${q.rel_path}</td><td class="muted">${q.size_bytes} B</td></tr>`).join("");

  document.getElementById("comfy-log-tail").textContent = comfy.log_tail || "لم يُسجل تشغيل من لوحة التحكم بعد.";
}

const initialHash = (location.hash || "").replace("#", "");
if(initialHash && document.getElementById("sec-" + initialHash)){ showTab(initialHash); }
refreshAll();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 200 * 1024 * 1024))
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _send_job_json(self, result: dict[str, Any], body: dict[str, Any], operation: str) -> None:
        """Persist caller/asset correlation on the existing job record immediately after dispatch."""
        if isinstance(result, dict) and result.get("id"):
            try:
                import uuid
                from tools.studio_job_runner import _update_job
                supplied = body.get("asset_context") if isinstance(body.get("asset_context"), dict) else {}
                asset_id = str(body.get("asset_id") or supplied.get("asset_id") or result.get("asset_id") or "").strip()
                asset_ids = body.get("asset_ids") or result.get("asset_ids") or []
                source_page = str(body.get("source_page") or supplied.get("source_page") or "command_center")
                correlation_id = str(body.get("correlation_id") or supplied.get("correlation_id") or uuid.uuid4().hex)
                dry_run = bool(body.get("dry_run", supplied.get("dry_run", False)))
                approval_state = str(body.get("approval_state") or supplied.get("approval_state") or (
                    "pending" if asset_id and result.get("status") in {"awaiting_approval", "staged"} else "not_required"
                ))
                context = {
                    "asset_id": asset_id or None,
                    "asset_ids": asset_ids if isinstance(asset_ids, list) else [],
                    "source_page": source_page,
                    "operation": str(body.get("operation") or operation),
                    "correlation_id": correlation_id,
                    "dry_run": dry_run,
                    "approval_state": approval_state,
                }
                if asset_id:
                    from tools.studio_contracts import build_asset_context
                    context["asset_context"] = build_asset_context(
                        asset_id, name=str(supplied.get("asset_name") or body.get("asset_name") or ""),
                        source_page=source_page, operation=context["operation"],
                        correlation_id=correlation_id, dry_run=dry_run, approval_state=approval_state,
                    )
                _update_job(str(result["id"]), **context)
                result.update(context)
            except Exception as exc:
                result["context_persist_warning"] = str(exc)
        self._send_json(result)

    def _get_services_live(self) -> dict[str, Any]:
        import socket
        from tools.resource_orchestrator import sample_live_resources
        from tools.studio_job_runner import _list_local_checkpoints
        from tools.studio_registry import get_asset_queue_plan

        def _up(port: int) -> bool:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.25)
                    return s.connect_ex(("127.0.0.1", port)) == 0
            except Exception:
                return False

        res = sample_live_resources()
        qp = get_asset_queue_plan()
        ckpts = _list_local_checkpoints()
        services = [
            {"id": "comfyui", "name_ar": "توليد وإكساء (ComfyUI)", "desc_ar": "توليد الصور وإكساء المجسمات بخامات PBR محلياً", "running": _up(8188), "stoppable": True, "open_url": "http://127.0.0.1:8188/"},
            {"id": "localai", "name_ar": "تشغيل النماذج على الرام (LocalAI)", "desc_ar": "تشغيل النماذج اللغوية والصوتية والحركية محلياً على 32GB رام", "running": _up(8080), "stoppable": True, "open_url": "http://127.0.0.1:8080/"},
            {"id": "ollama", "name_ar": "الذكاء البصري واللغوي (Ollama)", "desc_ar": "فاحص الصور الذكي والنماذج المحلية السريعة", "running": _up(11434), "stoppable": True, "open_url": ""},
            {"id": "gallery", "name_ar": "مكتبة الأصول (المعرض)", "desc_ar": "تصفح 3,131 أصل ومعاينة 3D والبحث الدلالي", "running": _up(8765), "stoppable": True, "open_url": "http://127.0.0.1:8765/GALLERY.html"},
            {"id": "gateway", "name_ar": "بوابة الذكاء", "desc_ar": "توجيه الطلبات بين النماذج المحلية والسحابية", "running": _up(8788), "stoppable": True, "open_url": ""},
            {"id": "txtai", "name_ar": "البحث الدلالي بالمعنى", "desc_ar": "بحث فوري داخل المكتبة بالعربي والإنجليزي (CPU)", "running": _up(8789), "stoppable": True, "open_url": ""},
            {"id": "blender", "name_ar": "برنامج Blender 5.3", "desc_ar": "تجهيز المجسمات والهيكل والتحريك والـ UV", "running": _up(9876), "stoppable": False, "open_url": ""},
            {"id": "unity", "name_ar": "محرر Unity 6", "desc_ar": "فتح مشروع UnityAssetLab مباشرة", "running": _up(7800), "stoppable": False, "open_url": ""},
        ]
        return {
            "services": services,
            "gpu": res,
            "ram": res,
            "assets_total": qp.get("total_assets", 3131),
            "assets_queued": qp.get("total_queued", 975),
            "assets_locked": qp.get("manual_user_locked", 8),
            "image_checkpoints": ckpts,
            "image_checkpoints_count": len(ckpts),
        }

    def do_GET(self) -> None:
        from urllib.parse import unquote
        import mimetypes
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path in ("/", "/index.html"):
            from studio_dashboard_ui import UNIFIED_HTML_PAGE as ACTION_DASHBOARD_HTML
            body = ACTION_DASHBOARD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/unified":
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
        elif path == "/api/studio/services-live":
            self._send_json(self._get_services_live())
        elif path == "/api/intake/manifests":
            from tools.asset_intake_workflow import list_manifests
            intake_root = PIPE_DIR / "asset_intake_workflow" / "manifests"
            decisions = PIPE_DIR / "asset_intake_workflow" / "review_decisions.jsonl"
            self._send_json(list_manifests(intake_root, decisions))
        elif path == "/api/intake/review":
            from tools.asset_intake_workflow import get_review_queue, IntakeWorkflowError
            intake_root = PIPE_DIR / "asset_intake_workflow" / "manifests"
            decisions = PIPE_DIR / "asset_intake_workflow" / "review_decisions.jsonl"
            try:
                self._send_json(get_review_queue(
                    qs.get("manifest", [""])[0], intake_root, decisions,
                    limit=int(qs.get("limit", ["500"])[0]),
                    status=qs.get("status", ["all"])[0],
                ))
            except (IntakeWorkflowError, ValueError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/models/catalog":
            from tools.studio_repair_engine import get_model_catalog
            self._send_json(get_model_catalog())
        elif path == "/api/repair/inspect":
            from tools.studio_repair_engine import smart_inspect_asset
            from tools.studio_contracts import build_asset_context
            aid = qs.get("asset_id", [""])[0]
            result = smart_inspect_asset(aid)
            if result.get("ok") and aid:
                result["asset_context"] = build_asset_context(
                    aid, name=result.get("name", ""),
                    source_page=qs.get("source_page", ["command_center"])[0],
                    operation="smart_inspect",
                    correlation_id=qs.get("correlation_id", [None])[0],
                    dry_run=True,
                )
            self._send_json(result)
        elif path == "/api/repair/inventory":
            from tools.studio_job_runner import get_repair_inventory
            q = qs.get("q", [""])[0]
            src = qs.get("source", ["all_issues"])[0]
            lim = int(qs.get("limit", ["40"])[0])
            self._send_json(get_repair_inventory(query=q, source=src, limit=lim))
        elif path == "/api/gateway/live":
            try:
                with urllib.request.urlopen("http://127.0.0.1:8788/health", timeout=4) as r:
                    self._send_json(json.loads(r.read().decode("utf-8")))
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)})
        elif path == "/api/library/smart-queues":
            from tools.studio_job_runner import get_smart_library_queues
            self._send_json(get_smart_library_queues())
        elif path == "/api/library/assets":
            from tools.studio_job_runner import list_library_assets
            q = qs.get("q", [""])[0]
            tr = qs.get("track", ["all"])[0]
            iss = qs.get("issue", ["all"])[0]
            lim = int(qs.get("limit", ["36"])[0])
            self._send_json(list_library_assets(query=q, track=tr, filter_issue=iss, limit=lim))
        elif path == "/api/localai/status":
            from tools.studio_job_runner import get_localai_status_and_models
            self._send_json(get_localai_status_and_models())
        elif path.startswith("/api/templates/thumb/"):
            from tools.studio_repair_engine import resolve_template_media_file
            key = unquote(path.split("/api/templates/thumb/", 1)[1])
            fpath = resolve_template_media_file(key)
            if not fpath or not fpath.is_file():
                self._send_json({"ok": False, "error": "Thumb not found"}, 404)
                return
            raw = fpath.read_bytes()
            mime = mimetypes.guess_type(str(fpath))[0] or ("audio/mpeg" if fpath.suffix.lower() == ".mp3" else "image/webp")
            self.send_response(200)
            self._send_cors()
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path == "/api/templates/comfy":
            from tools.studio_repair_engine import get_rich_comfy_templates
            q = qs.get("q", [""])[0]
            cat = qs.get("category", ["all"])[0]
            acc = qs.get("access", ["all"])[0]
            lim = int(qs.get("limit", ["300"])[0])
            self._send_json(get_rich_comfy_templates(query=q, category=cat, access=acc, limit=lim))
        elif path == "/api/jobs/recent":
            from tools.studio_job_runner import list_recent_jobs
            self._send_json({"jobs": list_recent_jobs(15)})
        elif path.startswith("/api/jobs/output/"):
            from tools.studio_job_runner import JOBS_DIR
            parts = path.split("/api/jobs/output/", 1)[1].split("/", 1)
            if len(parts) != 2:
                self._send_json({"ok": False, "error": "Invalid path"}, 400)
                return
            jid, fname = unquote(parts[0]), os.path.basename(unquote(parts[1]))
            fpath = JOBS_DIR / jid / fname
            if not fpath.is_file():
                self._send_json({"ok": False, "error": "File not found"}, 404)
                return
            raw = fpath.read_bytes()
            mime = mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path.startswith("/api/jobs/"):
            from tools.studio_job_runner import get_job
            jid = unquote(path.split("/api/jobs/", 1)[1])
            job = get_job(jid)
            if not job:
                self._send_json({"ok": False, "error": "Job not found"}, 404)
                return
            self._send_json(job)
        elif path == "/api/status":
            self._send_json(get_full_status())
        elif path == "/api/comfy/status":
            from tools.studio_registry import get_comfyui_environment_info
            self._send_json(get_comfyui_environment_info(probe_live=True))
        elif path == "/api/unified/snapshot":
            from tools.studio_registry import get_unified_dashboard_snapshot
            self._send_json(get_unified_dashboard_snapshot(probe_live=True))
        elif path == "/api/unified/services":
            from tools.studio_registry import get_service_registry
            self._send_json(get_service_registry(probe_live=True))
        elif path == "/api/unified/generation":
            from tools.studio_registry import get_generation_catalog
            self._send_json(get_generation_catalog(probe_live=True))
        elif path == "/api/unified/tools":
            from tools.studio_registry import get_unified_tool_registry
            self._send_json(get_unified_tool_registry(probe_live=True))
        elif path == "/api/unified/resources":
            from tools.resource_orchestrator import sample_live_resources
            self._send_json(sample_live_resources())
        elif path == "/api/unified/queue-plan":
            from tools.studio_registry import get_asset_queue_plan
            self._send_json(get_asset_queue_plan())
        elif path == "/api/unified/preflight":
            from tools.resource_orchestrator import preflight_check
            wid = qs.get("workload", ["game_asset_prep"])[0]
            self._send_json(preflight_check(wid))
        elif path == "/api/phase3-status":
            self._send_json(get_phase3_status(probe_live=True))
        elif path == "/api/unity-portal":
            from tools.tool_capability_registry import discover_unity_portal
            self._send_json(discover_unity_portal(probe_live=True))
        elif path == "/api/vs-portal":
            from tools.tool_capability_registry import discover_visualstudio_portal
            self._send_json(discover_visualstudio_portal(probe_live=True))
        elif path == "/api/capabilities":
            from tools.tool_capability_registry import build_capability_registry
            self._send_json(build_capability_registry(probe_live=True))
        elif path == "/api/workflows":
            from tools.cross_portal_workflows import get_workflows_status
            self._send_json(get_workflows_status(probe_live=False))
        else:
            self._send_json({"ok": False, "error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if path == "/api/intake/scan":
            from asset_intake.cli import run_intake
            import uuid
            body = self._read_json_body()
            source_raw = str(body.get("source_dir") or "").strip()
            if not source_raw:
                self._send_json({"ok": False, "error": "source_dir is required"}, 400)
                return
            source = Path(source_raw).expanduser().resolve()
            if not source.is_dir():
                self._send_json({"ok": False, "error": "source_dir must be an existing directory"}, 400)
                return
            intake_root = PIPE_DIR / "asset_intake_workflow" / "manifests"
            intake_root.mkdir(parents=True, exist_ok=True)
            output = intake_root / ("intake_" + uuid.uuid4().hex + ".json")
            try:
                max_files = int(body.get("max_files") or 50000)
                if max_files < 1 or max_files > 50000:
                    raise ValueError("max_files must be between 1 and 50000")
                manifest = run_intake(
                    source_dir=source, output_path=output,
                    knowledge_db=KNOWLEDGE_DB if KNOWLEDGE_DB.is_file() else None,
                    max_files=max_files, follow_symlinks=False, verbose=False,
                )
                self._send_json({"ok": True, "manifest": output.name,
                    "source_root": str(source), "summary": manifest.to_dict().get("summary", {}),
                    "cross_library_check": manifest.cross_library_check,
                    "read_only_sources": True, "database_writes": False})
            except (ValueError, OSError) as exc:
                output.unlink(missing_ok=True)
                self._send_json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/intake/review/decision":
            from tools.asset_intake_workflow import record_review_decision, IntakeWorkflowError
            body = self._read_json_body()
            intake_root = PIPE_DIR / "asset_intake_workflow" / "manifests"
            decisions = PIPE_DIR / "asset_intake_workflow" / "review_decisions.jsonl"
            try:
                self._send_json(record_review_decision(
                    str(body.get("manifest") or ""), str(body.get("asset_key") or ""),
                    str(body.get("decision") or ""), intake_root, decisions,
                    reason=str(body.get("reason") or ""), reviewer="local_operator"))
            except (IntakeWorkflowError, ValueError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
        elif path == "/api/intake/review/fileorganizer-dry-run":
            from tools.asset_intake_workflow import build_fileorganizer_dry_run, IntakeWorkflowError
            body = self._read_json_body()
            intake_root = PIPE_DIR / "asset_intake_workflow" / "manifests"
            decisions = PIPE_DIR / "asset_intake_workflow" / "review_decisions.jsonl"
            try:
                self._send_json(build_fileorganizer_dry_run(str(body.get("manifest") or ""), intake_root, decisions))
            except (IntakeWorkflowError, ValueError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
        elif path.startswith("/api/svc/start/"):
            from start_all_services import start_service_by_id
            sid = path.split("/api/svc/start/", 1)[1]
            self._send_json(start_service_by_id(sid))
        elif path.startswith("/api/svc/stop/"):
            from start_all_services import stop_service_by_id
            sid = path.split("/api/svc/stop/", 1)[1]
            self._send_json(stop_service_by_id(sid))
        elif path.endswith("/approve") and path.startswith("/api/jobs/"):
            from tools.studio_repair_engine import approve_staged_job
            jid = path.split("/api/jobs/", 1)[1].rsplit("/approve", 1)[0]
            self._send_json(approve_staged_job(jid))
        elif path.endswith("/discard") and path.startswith("/api/jobs/"):
            from tools.studio_repair_engine import discard_staged_job
            jid = path.split("/api/jobs/", 1)[1].rsplit("/discard", 1)[0]
            self._send_json(discard_staged_job(jid))
        elif path == "/api/jobs/mesh-cleanup":
            from tools.studio_job_runner import start_mesh_operation_job
            body = self._read_json_body()
            self._send_job_json(start_mesh_operation_job(
                asset_id=str(body.get("asset_id") or ""),
                model_id=str(body.get("model_id") or ""),
            ), body, "mesh_cleanup")
        elif path == "/api/jobs/auto-rigify":
            from tools.studio_job_runner import start_auto_rigify_job
            body = self._read_json_body()
            self._send_job_json(start_auto_rigify_job(asset_id=str(body.get("asset_id") or "")), body, "auto_rigify")
        elif path == "/api/jobs/run-queue-batch":
            from tools.studio_job_runner import start_batch_queue_job
            body = self._read_json_body()
            self._send_job_json(start_batch_queue_job(
                bucket_id=str(body.get("bucket_id") or ""),
                batch_size=int(body.get("batch_size") or 3),
            ), body, "batch_queue")
        elif path == "/api/jobs/image-gen":
            from tools.studio_job_runner import start_image_gen_job
            body = self._read_json_body()
            self._send_json(start_image_gen_job(
                prompt_text=str(body.get("prompt") or ""),
                negative_text=str(body.get("negative") or ""),
                width=int(body.get("width") or 512),
                height=int(body.get("height") or 512),
                steps=int(body.get("steps") or 4),
            ))
        elif path == "/api/jobs/pbr-paint":
            from tools.studio_job_runner import start_pbr_paint_job
            body = self._read_json_body()
            self._send_json(start_pbr_paint_job(
                asset_id=str(body.get("asset_id") or ""),
                image_b64=str(body.get("image_b64") or ""),
                image_name=str(body.get("image_name") or "ref.png"),
                mesh_b64=str(body.get("mesh_b64") or ""),
                mesh_name=str(body.get("mesh_name") or "model.glb"),
                model_id=str(body.get("model_id") or "hy3d_fast"),
                style_prompt=str(body.get("style_prompt") or ""),
                confirm_low_vram=bool(body.get("confirm_low_vram", False)),
            ))
        elif path == "/api/jobs/mesh-optimize":
            from tools.studio_job_runner import start_mesh_optimize_job
            body = self._read_json_body()
            self._send_json(start_mesh_optimize_job(
                asset_id=str(body.get("asset_id") or ""),
                mesh_b64=str(body.get("mesh_b64") or ""),
                mesh_name=str(body.get("mesh_name") or "asset.glb"),
                generate_lods=bool(body.get("generate_lods", True)),
                compress_glb=bool(body.get("compress_glb", True)),
            ))
        elif path == "/api/jobs/material-prep":
            from tools.studio_job_runner import start_material_prep_job
            body = self._read_json_body()
            self._send_json(start_material_prep_job(
                asset_id=str(body.get("asset_id") or ""),
                metallic_b64=str(body.get("metallic_b64") or ""),
                ao_b64=str(body.get("ao_b64") or ""),
                roughness_b64=str(body.get("roughness_b64") or ""),
                base_name=str(body.get("base_name") or "material"),
            ))
        elif path == "/api/export-unity":
            from tools.unity_lod_bundle import (
                find_latest_approved_lod_bundle,
                copy_approved_lod_bundle,
            )
            body = self._read_json_body()
            asset_id = str(body.get("asset_id") or "").strip()
            jobs_dir_raw = str(body.get("jobs_dir") or "").strip()
            destination_raw = str(body.get("destination_dir") or "").strip()
            if not asset_id:
                self._send_json({"ok": False, "error": "asset_id is required"}, 400)
                return
            jobs_dir = Path(jobs_dir_raw).expanduser().resolve() if jobs_dir_raw else (PIPE_DIR / "studio_jobs")
            if not jobs_dir.is_dir():
                self._send_json({"ok": False, "error": "jobs_dir must be an existing directory"}, 400)
                return
            bundle = find_latest_approved_lod_bundle(jobs_dir, asset_id)
            if bundle is None:
                self._send_json({"ok": False, "error": "No explicitly approved LOD bundle found for asset"}, 404)
                return
            destination = Path(destination_raw).expanduser().resolve() if destination_raw else (Path("G:/Games-dev/UnityAssetLab/Assets/StudioImport") / asset_id)
            try:
                copied = copy_approved_lod_bundle(bundle, destination)
            except (ValueError, FileExistsError, OSError) as exc:
                self._send_json({"ok": False, "error": str(exc)}, 409)
                return
            self._send_json({
                "ok": True,
                "asset_id": asset_id,
                "job_id": bundle.get("job_id"),
                "destination": str(destination),
                "files": copied,
                "count": len(copied),
                "idempotent": copied == sorted(bundle.get("files", {}).keys(), key=str.casefold),
            })
        elif path in ("/api/jobs/vision-qa", "/api/jobs/qa-audit-fix"):
            from tools.studio_job_runner import start_qa_audit_and_fix_job
            body = self._read_json_body()
            self._send_json(start_qa_audit_and_fix_job(
                asset_id=str(body.get("asset_id") or ""),
                max_fix=int(body.get("max_fix") or 5),
                image_b64=str(body.get("image_b64") or ""),
                image_name=str(body.get("image_name") or "preview.png"),
            ))
        elif path == "/api/jobs/localai-asset":
            from tools.studio_job_runner import start_localai_library_job
            body = self._read_json_body()
            self._send_json(start_localai_library_job(
                asset_id=str(body.get("asset_id") or ""),
                prompt_text=str(body.get("prompt") or ""),
                model_id=str(body.get("model_id") or "localai_qwen"),
            ))
        elif path == "/api/localai/install-model":
            from tools.studio_job_runner import install_localai_fast_model
            body = self._read_json_body()
            self._send_json(install_localai_fast_model(str(body.get("model") or "qwen2.5-3b-instruct")))
        elif path == "/api/templates/comfy/use":
            from tools.studio_job_runner import launch_template_in_comfy
            body = self._read_json_body()
            self._send_json(launch_template_in_comfy(str(body.get("template_id") or "")))
        elif path == "/api/unified/comfy-free":
            from tools.gpu_guard import comfy_free
            self._send_json(comfy_free())
        elif path == "/api/comfy/start":
            from start_all_services import start_comfyui_managed
            self._send_json(start_comfyui_managed())
        elif path == "/api/comfy/stop":
            from start_all_services import stop_comfyui_managed
            self._send_json(stop_comfyui_managed())
        elif path == "/api/comfy/restart":
            from start_all_services import start_comfyui_managed, stop_comfyui_managed
            stop_res = stop_comfyui_managed()
            if not stop_res.get("ok"):
                self._send_json(stop_res)
                return
            time.sleep(1.0)
            self._send_json(start_comfyui_managed())
        elif path.startswith("/api/start/"):
            key = path.split("/api/start/", 1)[1]
            self._send_json(start_service(key))
        elif path.startswith("/api/stop/"):
            key = path.split("/api/stop/", 1)[1]
            self._send_json(stop_service(key))
        elif path.startswith("/api/dispatch-cancel/"):
            track = path.split("/api/dispatch-cancel/", 1)[1]
            self._send_json(cancel_dispatch(track))
        elif path.startswith("/api/dispatch/"):
            track = path.split("/api/dispatch/", 1)[1]
            batch = int(qs.get("batch", ["3"])[0]) if qs.get("batch") else 3
            self._send_json(dispatch_track(track, batch_size=batch))
        elif path == "/api/schedule/team_3d":
            t = qs.get("time", ["02:00"])[0]
            b = int(qs.get("batch", ["3"])[0])
            self._send_json(schedule_3d_team(t, b))
        elif path == "/api/unschedule/team_3d":
            self._send_json(unschedule_3d_team())
        elif path == "/api/run_once":
            self._send_json(dispatch_track("supervisor_once"))
        else:
            self._send_json({"ok": False, "error": "Not found"}, 404)

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Studio Control Center listening on http://127.0.0.1:{PORT}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
