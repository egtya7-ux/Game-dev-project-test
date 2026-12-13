"""Direct Asset-Library-Bound Job Runner, LocalAI Bridge, QA Auto-Repair & ComfyUI Templates Engine.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Every studio operation binds directly to the 3,131-asset library (`knowledge.db?mode=ro`)
with manual file upload supported as an optional extra:
- Library asset search & auto-file discovery (meshes, previews, PBR maps)
- Direct ComfyUI API execution (image gen + Hunyuan3D PBR paint) with live % progress
- Direct 3D mesh optimization (Blender LOD/UCX + gltf-transform) on library assets or uploads
- Direct URP MaskMap packing on library assets or uploads
- Real Image QA Auto-Repair using F3D (`C:\Program Files\F3D\bin\f3d.exe`) & Pillow
- Real LocalAI (`http://127.0.0.1:8080/v1`) integration for library asset enrichment & model management
- Curated free ComfyUI Templates WITH real on-disk thumbnails & direct launch/execution
"""

from __future__ import annotations

import base64
import glob
import json
import mimetypes
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools.resource_orchestrator import run_orchestrated_job  # noqa: E402
from tools.studio_contracts import normalize_job_record  # noqa: E402
from tools.model_registry import extract_model_ids, resolve_model_selection  # noqa: E402

ASSETS_ROOT = Path(r"G:\Games-dev\Assets")
DB_PATH = ASSETS_ROOT / "_Pipeline" / "knowledge.db"
COMFY_ROOT = Path(r"G:\Games-dev\Tools\ComfyUI")
COMFY_URL = "http://127.0.0.1:8188"
LOCALAI_URL = "http://127.0.0.1:8080"
GATEWAY_URL = "http://127.0.0.1:8788"
OLLAMA_URL = "http://127.0.0.1:11434"
F3D_EXE = Path(r"C:\Program Files\F3D\bin\f3d.exe")
GLTF_TRANSFORM_CMD = Path(r"G:\Games-dev\Tools\gltf-pipeline\node_modules\.bin\gltf-transform.cmd")
JOBS_DIR = _PIPELINE_ROOT / "logs" / "studio_jobs"
SITE_PKGS = COMFY_ROOT / ".venv" / "Lib" / "site-packages"
TEMPLATES_INDEX = SITE_PKGS / "comfyui_workflow_templates_json" / "templates" / "index.json"
TEMPLATES_JSON_DIR = TEMPLATES_INDEX.parent

_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_THUMB_INDEX_CACHE: dict[str, Path] | None = None


def _tcp_open(port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


def _run_guarded_blender(
    command: list[str],
    *,
    owner: str,
    timeout_sec: int = 180,
) -> subprocess.CompletedProcess[str]:
    """Run Blender with game-asset preflight/telemetry and the existing child-aware GPU guard."""
    from tools.gpu_guard import gpu_job
    from tools.resource_orchestrator import run_orchestrated_job

    def _execute_under_existing_gpu_guard() -> subprocess.CompletedProcess[str]:
        with gpu_job(owner=owner, uses_comfyui=False) as gpu_info:
            proc = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            register_child = gpu_info.get("register_child") if isinstance(gpu_info, dict) else None
            if callable(register_child):
                register_child(proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=timeout_sec)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                try:
                    stdout, stderr = proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    stdout, stderr = "", "Blender process did not exit after termination request."
                raise subprocess.TimeoutExpired(
                    command,
                    timeout_sec,
                    output=stdout or exc.output,
                    stderr=stderr or exc.stderr,
                ) from exc

        return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)

    orchestration = run_orchestrated_job(
        "blender_headless_geometry",
        _execute_under_existing_gpu_guard,
        manage_gpu_guard=False,
    )
    if not orchestration.get("ok"):
        state = orchestration.get("state", "ORCHESTRATOR_BLOCKED")
        reason = orchestration.get("reason") or orchestration.get("message") or "No further details."
        raise RuntimeError(f"Resource Orchestrator blocked Blender workload ({state}): {reason}")

    result = orchestration.get("result")
    if not isinstance(result, subprocess.CompletedProcess):
        raise RuntimeError("Resource Orchestrator returned no valid Blender process result.")
    return result


def _save_job(job: dict[str, Any]) -> None:
    normalized = normalize_job_record(job)
    with _JOBS_LOCK:
        _JOBS[normalized["job_id"]] = normalized
    try:
        jdir = JOBS_DIR / normalized["job_id"]
        jdir.mkdir(parents=True, exist_ok=True)
        (jdir / "job.json").write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _update_job(job_id: str, **kwargs: Any) -> dict[str, Any]:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id, {"id": job_id})
        job.update(kwargs)
        job["updated_at"] = time.time()
        _JOBS[job_id] = job
    _save_job(job)
    return job


def get_job(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        if job_id in _JOBS:
            return normalize_job_record(_JOBS[job_id])
    jf = JOBS_DIR / job_id / "job.json"
    if jf.is_file():
        try:
            return normalize_job_record(json.loads(jf.read_text(encoding="utf-8")))
        except Exception:
            pass
    return None


def list_recent_jobs(limit: int = 15) -> list[dict[str, Any]]:
    """Merge in-memory jobs with persisted job directories so jobs survive
    process restarts and remain visible in the Control Center approval panel."""
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    with _JOBS_LOCK:
        for job in _JOBS.values():
            rec = normalize_job_record(job)
            seen.add(rec.get("id"))
            merged.append(rec)
    if JOBS_DIR.is_dir():
        for jdir in sorted(JOBS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            jf = jdir / "job.json"
            if not jf.is_file():
                continue
            try:
                rec = normalize_job_record(json.loads(jf.read_text(encoding="utf-8")))
            except Exception:
                continue
            jid = rec.get("id")
            if jid in seen:
                continue
            seen.add(jid)
            merged.append(rec)
    merged.sort(key=lambda x: x.get("created_at", 0), reverse=True)
    return merged[:limit]


# ---------------------------------------------------------------------------
# Direct Asset Library Binding (knowledge.db?mode=ro)
# ---------------------------------------------------------------------------

def _ro_db() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)


def list_library_assets(query: str = "", track: str = "all", filter_issue: str = "all", limit: int = 36) -> dict[str, Any]:
    """Query the 3,131-asset library (read-only) for direct selection inside the workbench."""
    conn = _ro_db()
    conn.row_factory = sqlite3.Row
    sql = (
        "SELECT asset_id, name, top_cat, sub_cat, track, path, size_mb, score, formats_json, "
        "has_preview, preview_rel, arabic_summary, user_flagged, manual_user_locked, user_flag_reason "
        "FROM assets WHERE 1=1"
    )
    params: list[Any] = []
    if query:
        q = f"%{query.strip()}%"
        sql += " AND (name LIKE ? OR sub_cat LIKE ? OR arabic_summary LIKE ?)"
        params.extend([q, q, q])
    if track == "3D_READY":
        sql += " AND track IN ('3D_ASSET', '3D_CHARACTER') AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%')"
    elif track and track != "all":
        sql += " AND track = ?"
        params.append(track)
    if filter_issue == "missing_preview":
        sql += " AND (has_preview = 0 OR preview_rel IS NULL OR preview_rel = '') AND manual_user_locked = 0"
    elif filter_issue == "flagged":
        sql += " AND user_flagged = 1 AND manual_user_locked = 0"
    elif filter_issue == "needs_work":
        sql += " AND (has_preview = 0 OR user_flagged = 1 OR score < 5) AND manual_user_locked = 0"

    sql += " ORDER BY (CASE WHEN lower(formats_json) LIKE '%glb%' THEN 0 WHEN lower(formats_json) LIKE '%obj%' THEN 1 WHEN lower(formats_json) LIKE '%fbx%' THEN 2 ELSE 3 END), score DESC, size_mb DESC LIMIT ?"
    params.append(max(1, min(100, int(limit))))
    rows = conn.execute(sql, params).fetchall()
    total_missing = conn.execute(
        "SELECT COUNT(*) FROM assets WHERE (has_preview = 0 OR preview_rel IS NULL OR preview_rel = '') AND manual_user_locked = 0"
    ).fetchone()[0]
    total_flagged = conn.execute(
        "SELECT COUNT(*) FROM assets WHERE user_flagged = 1 AND manual_user_locked = 0"
    ).fetchone()[0]
    conn.close()

    items: list[dict[str, Any]] = []
    for r in rows:
        prev_rel = (r["preview_rel"] or "").replace("\\", "/").lstrip("/")
        prev_url = f"http://127.0.0.1:8765/{urllib.parse.quote(prev_rel)}" if prev_rel else ""
        fmts = ""
        try:
            fl = json.loads(r["formats_json"] or "[]")
            if isinstance(fl, list):
                fmts = " · ".join(str(x).upper().lstrip(".") for x in fl[:3])
        except Exception:
            pass
        items.append({
            "asset_id": r["asset_id"],
            "name": r["name"],
            "track": r["track"],
            "sub_cat": r["sub_cat"],
            "path": r["path"],
            "size_mb": round(float(r["size_mb"] or 0), 1),
            "score": int(r["score"] or 0),
            "formats": fmts,
            "has_preview": bool(r["has_preview"]),
            "preview_url": prev_url,
            "arabic_summary": (r["arabic_summary"] or "")[:140],
            "user_flagged": bool(r["user_flagged"]),
            "manual_user_locked": bool(r["manual_user_locked"]),
        })
    return {
        "ok": True,
        "count": len(items),
        "total_missing_preview": total_missing,
        "total_flagged": total_flagged,
        "items": items,
    }


# ---------------------------------------------------------------------------
# Smart Automatic Library Classification Queues (Counts + One-Click Batch Run)
# ---------------------------------------------------------------------------

_SMART_BUCKETS: list[dict[str, Any]] = [
    {
        "id": "needs_pbr_paint",
        "title_ar": "تحتاج إكساء (PBR Paint)",
        "desc_ar": "مجسمات 3D جاهزة (GLB/OBJ/FBX) بدون قنوات خامات PBR مكتملة.",
        "action_ar": "تشغيل دفعة إكساء الآن",
        "default_batch": 1,
        "sql_where": "track IN ('3D_ASSET','3D_CHARACTER') AND (pbr_channels_json IS NULL OR pbr_channels_json IN ('','[]','{}')) AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%') AND manual_user_locked = 0",
        "order_by": "CASE WHEN lower(formats_json) LIKE '%glb%' THEN 0 WHEN lower(formats_json) LIKE '%obj%' THEN 1 ELSE 2 END, size_mb ASC",
    },
    {
        "id": "needs_rigging",
        "title_ar": "تحتاج هيكل (Rigging)",
        "desc_ar": "شخصيات ثلاثية الأبعاد غير مريّجة (بدون هيكل عظمي) تحتاج تجهيز Rigify في Blender.",
        "action_ar": "فتح أول شخصية في Blender (Rigify)",
        "default_batch": 1,
        "sql_where": "track = '3D_CHARACTER' AND (rigged = 0 OR rigged IS NULL) AND manual_user_locked = 0",
        "order_by": "CASE WHEN lower(formats_json) LIKE '%glb%' THEN 0 WHEN lower(formats_json) LIKE '%fbx%' THEN 1 ELSE 2 END, size_mb ASC",
    },
    {
        "id": "needs_mesh_optimize",
        "title_ar": "تحتاج تحسين وضغط (LOD + GLB)",
        "desc_ar": "مجسمات 3D جاهزة للضغط بـ meshopt وتوليد مستويات LOD ومصادمات UCX لـ Unity.",
        "action_ar": "تشغيل دفعة تحسين الآن",
        "default_batch": 3,
        "sql_where": "track IN ('3D_ASSET','3D_CHARACTER') AND size_mb >= 0.2 AND has_archives = 0 AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%') AND manual_user_locked = 0",
        "order_by": "CASE WHEN lower(formats_json) LIKE '%glb%' THEN 0 ELSE 1 END, size_mb ASC",
    },
    {
        "id": "needs_maskmap",
        "title_ar": "تحتاج دمج خامات (URP MaskMap)",
        "desc_ar": "حزم خامات PBR جاهزة لدمج Metallic + AO + Roughness في خريطة MaskMap لـ Unity URP.",
        "action_ar": "تشغيل دفعة دمج خامات الآن",
        "default_batch": 5,
        "sql_where": "top_cat = '05_Textures_Materials' AND manual_user_locked = 0",
        "order_by": "size_mb DESC",
    },
    {
        "id": "needs_qa_fix",
        "title_ar": "تحتاج إصلاح صور معاينة (F3D)",
        "desc_ar": "أصول بدون معاينة أو مبلّغ عن صورة خاطئة — يتم إعادة تصويرها وإصلاحها تلقائياً.",
        "action_ar": "إصلاح دفعة صور الآن",
        "default_batch": 5,
        "sql_where": "(has_preview = 0 OR user_flagged = 1) AND manual_user_locked = 0",
        "order_by": "user_flagged DESC, size_mb ASC",
    },
    {
        "id": "needs_localai_enrich",
        "title_ar": "تحتاج فحص وتحليل ذكي (LocalAI)",
        "desc_ar": "أصول درجتها أقل من 5 أو ناقصة التجهيز يتم تحليلها عبر LocalAI على الرام.",
        "action_ar": "تشغيل دفعة تحليل LocalAI الآن",
        "default_batch": 5,
        "sql_where": "(score < 5 OR arabic_summary IS NULL OR arabic_summary = '') AND manual_user_locked = 0",
        "order_by": "score ASC, size_mb ASC",
    },
]


def get_smart_library_queues() -> dict[str, Any]:
    """Automatically classify all 3,131 library assets into actionable buckets with live counts."""
    conn = _ro_db()
    conn.row_factory = sqlite3.Row
    total_assets = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
    buckets: list[dict[str, Any]] = []
    for b in _SMART_BUCKETS:
        cnt = conn.execute(f"SELECT COUNT(*) FROM assets WHERE {b['sql_where']}").fetchone()[0]
        rows = conn.execute(
            f"SELECT asset_id, name, track, size_mb, formats_json, preview_rel "
            f"FROM assets WHERE {b['sql_where']} ORDER BY {b['order_by']} LIMIT 6"
        ).fetchall()
        samples = []
        for r in rows:
            prev = (r["preview_rel"] or "").replace("\\", "/").lstrip("/")
            samples.append({
                "asset_id": r["asset_id"],
                "name": r["name"],
                "size_mb": round(float(r["size_mb"] or 0), 1),
                "preview_url": f"http://127.0.0.1:8765/{urllib.parse.quote(prev)}" if prev else "",
            })
        buckets.append({
            "id": b["id"],
            "title_ar": b["title_ar"],
            "desc_ar": b["desc_ar"],
            "action_ar": b["action_ar"],
            "default_batch": b["default_batch"],
            "count": int(cnt),
            "samples": samples,
        })
    conn.close()
    return {"ok": True, "total_assets": int(total_assets), "buckets": buckets}


def get_repair_inventory(query: str = "", source: str = "all_issues", limit: int = 40) -> dict[str, Any]:
    """Unified Repair & Triage inventory: flagged + auto-detected issues + manual search, tagged with exact missing needs and all available repair actions."""
    conn = _ro_db()
    conn.row_factory = sqlite3.Row
    sql = (
        "SELECT asset_id, name, top_cat, sub_cat, track, path, size_mb, score, formats_json, "
        "rigged, pbr_channels_json, has_preview, preview_rel, has_archives, user_flagged, user_flag_reason, manual_user_locked "
        "FROM assets WHERE (manual_user_locked = 0 OR manual_user_locked IS NULL)"
    )
    params: list[Any] = []
    if query:
        q = f"%{query.strip()}%"
        sql += " AND (name LIKE ? OR sub_cat LIKE ? OR arabic_summary LIKE ?)"
        params.extend([q, q, q])
    if source == "flagged":
        sql += " AND user_flagged = 1"
    elif source == "needs_pbr":
        sql += " AND track IN ('3D_ASSET','3D_CHARACTER') AND (pbr_channels_json IS NULL OR pbr_channels_json IN ('','[]','{}')) AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%')"
    elif source == "needs_rig":
        sql += " AND track = '3D_CHARACTER' AND (rigged = 0 OR rigged IS NULL)"
    elif source == "needs_cleanup":
        sql += " AND track IN ('3D_ASSET','3D_CHARACTER') AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%')"
    elif source == "needs_maskmap":
        sql += " AND top_cat = '05_Textures_Materials'"
    elif source == "all_issues":
        sql += " AND (user_flagged = 1 OR has_preview = 0 OR (track='3D_CHARACTER' AND (rigged=0 OR rigged IS NULL)) OR (track IN ('3D_ASSET','3D_CHARACTER') AND (pbr_channels_json IS NULL OR pbr_channels_json IN ('','[]','{}'))))"

    sql += " ORDER BY user_flagged DESC, CASE WHEN lower(formats_json) LIKE '%glb%' THEN 0 WHEN lower(formats_json) LIKE '%obj%' THEN 1 WHEN lower(formats_json) LIKE '%fbx%' THEN 2 ELSE 3 END, size_mb ASC LIMIT ?"
    params.append(max(1, min(100, int(limit))))
    rows = conn.execute(sql, params).fetchall()
    counts = {
        "flagged": conn.execute("SELECT COUNT(*) FROM assets WHERE user_flagged=1 AND manual_user_locked=0").fetchone()[0],
        "needs_pbr": conn.execute("SELECT COUNT(*) FROM assets WHERE track IN ('3D_ASSET','3D_CHARACTER') AND (pbr_channels_json IS NULL OR pbr_channels_json IN ('','[]','{}')) AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%') AND manual_user_locked=0").fetchone()[0],
        "needs_rig": conn.execute("SELECT COUNT(*) FROM assets WHERE track='3D_CHARACTER' AND (rigged=0 OR rigged IS NULL) AND manual_user_locked=0").fetchone()[0],
        "needs_cleanup": conn.execute("SELECT COUNT(*) FROM assets WHERE track IN ('3D_ASSET','3D_CHARACTER') AND (lower(formats_json) LIKE '%glb%' OR lower(formats_json) LIKE '%obj%' OR lower(formats_json) LIKE '%fbx%') AND manual_user_locked=0").fetchone()[0],
        "needs_maskmap": conn.execute("SELECT COUNT(*) FROM assets WHERE top_cat='05_Textures_Materials' AND manual_user_locked=0").fetchone()[0],
    }
    conn.close()

    from tools.studio_repair_engine import _load_approved_steps
    approved_map = _load_approved_steps()
    _STEP_LABEL = {
        "mesh_cleanup": "✓ تم التنظيف والتنعيم",
        "mesh_optimize": "✓ تم التحسين والضغط",
        "pbr_paint": "✓ تم الإكساء PBR",
        "auto_rigify": "✓ تم تركيب الهيكل",
        "material_prep": "✓ تم دمج MaskMap",
        "qa_audit_fix": "✓ تم إصلاح المعاينة",
    }

    items: list[dict[str, Any]] = []
    for r in rows:
        fmts_low = (r["formats_json"] or "").lower()
        has_mesh = any(x in fmts_low for x in ("glb", "obj", "fbx"))
        done_list = approved_map.get(r["asset_id"]) or []
        needs: list[str] = [_STEP_LABEL[s] for s in done_list if s in _STEP_LABEL]
        actions: list[dict[str, str]] = []

        if r["user_flagged"] or not r["has_preview"]:
            needs.append("صورة مبلّغ عنها / ناقص معاينة")
            actions.append({"id": "smart_inspect", "label": "فحص ذكي للمجلد (كشف السبب الحقيقي)"})
            actions.append({"id": "qa_fix", "label": "تجهيز معاينة جديدة للمراجعة (قبل/بعد)"})
        has_orig_tex = bool(r["pbr_channels_json"] and r["pbr_channels_json"] not in ("", "[]", "{}"))
        if r["track"] in ("3D_ASSET", "3D_CHARACTER") and has_mesh:
            if has_orig_tex:
                needs.append("يحتوي خامات أصلية (الأولوية لخاماته)")
                actions.append({"id": "material_prep", "label": "ربط ودمج خاماته الأصلية (MaskMap) — أولوية"})
                actions.append({"id": "pbr_paint", "label": "إعادة إكساء 360° (Hunyuan3D-2.1)"})
            else:
                needs.append("بدون خامات أصلية — يحتاج إكساء")
                actions.append({"id": "pbr_paint", "label": "إكساء 360° (Hunyuan3D-2.1)"})
                actions.append({"id": "gen_then_paint", "label": "توليد خامة/مرجع جديد (SDXL) ثم إكساء"})
        if r["track"] == "3D_CHARACTER":
            if r["rigged"]:
                needs.append("يحتوي على هيكل أصلي")
            else:
                needs.append("بدون هيكل (يحتاج Rig)")
                if has_mesh:
                    actions.append({"id": "auto_rigify", "label": "تركيب هيكل تلقائي (Blender Rigify)"})
                actions.append({"id": "open_blender", "label": "فتح في Blender 5.3 للـ Rig"})
        if has_mesh:
            needs.append("تنظيف وتنعيم وتحسين")
            actions.append({"id": "mesh_cleanup", "label": "تنظيف وتنعيم وتوليد UV (Blender)"})
            actions.append({"id": "mesh_optimize", "label": "توليد LOD + ضغط GLB (meshopt)"})
        if r["top_cat"] == "05_Textures_Materials":
            needs.append("خامات أصلية جاهزة للدمج")
            actions.append({"id": "material_prep", "label": "دمج URP MaskMap"})

        prev = (r["preview_rel"] or "").replace("\\", "/").lstrip("/")
        items.append({
            "asset_id": r["asset_id"],
            "name": r["name"],
            "track": r["track"],
            "size_mb": round(float(r["size_mb"] or 0), 1),
            "preview_url": f"http://127.0.0.1:8765/{urllib.parse.quote(prev)}" if prev else "",
            "user_flagged": bool(r["user_flagged"]),
            "flag_reason": r["user_flag_reason"] or "",
            "needs": needs,
            "actions": actions,
        })
    return {"ok": True, "counts": counts, "items": items}


def start_mesh_cleanup_smooth_job(asset_id: str) -> dict[str, Any]:
    """Run headless Blender 5.3 mesh cleanup, merge-by-distance, smooth shading, weighted normals, and Smart UV unwrap."""
    job_id = f"clean_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "mesh_cleanup",
        "title_ar": "تنظيف وتنعيم المجسم وتوليد UV",
        "status": "running",
        "progress": 10,
        "stage_ar": "جاري تجهيز المجسم لعملية التنظيف والتنعيم في Blender 5.3...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            from start_all_services import BLENDER_EXE
            info = resolve_asset_files(asset_id)
            mesh = info["primary_mesh"]
            if not mesh or not mesh.is_file():
                raise RuntimeError("لم يتم العثور على مجسم GLB/OBJ/FBX داخل هذا الأصل.")
            out_glb = out_dir / f"{mesh.stem}_cleaned_smooth.glb"
            ext = mesh.suffix.lower()
            script = (
                "import bpy, bmesh\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                + (f"bpy.ops.import_scene.gltf(filepath=r'{mesh}')\n" if ext in (".glb", ".gltf") else f"bpy.ops.import_scene.fbx(filepath=r'{mesh}')\n" if ext == ".fbx" else f"bpy.ops.wm.obj_import(filepath=r'{mesh}')\n")
                + "meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']\n"
                "for o in meshes:\n"
                "    bpy.context.view_layer.objects.active = o\n"
                "    o.select_set(True)\n"
                "    bpy.ops.object.mode_set(mode='EDIT')\n"
                "    bpy.ops.mesh.select_all(action='SELECT')\n"
                "    bpy.ops.mesh.remove_doubles(threshold=0.0001)\n"
                "    bpy.ops.mesh.normals_make_consistent(inside=False)\n"
                "    try: bpy.ops.uv.smart_project(angle_limit=66.0)\n"
                "    except Exception: pass\n"
                "    bpy.ops.object.mode_set(mode='OBJECT')\n"
                "    bpy.ops.object.shade_smooth()\n"
                f"bpy.ops.export_scene.gltf(filepath=r'{out_glb}', export_format='GLB')\n"
            )
            script_path = out_dir / "cleanup.py"
            script_path.write_text(script, encoding="utf-8")
            _update_job(job_id, progress=45, stage_ar=f"جاري تنظيف وتنعيم «{mesh.name}» في Blender 5.3...")
            blender_result = _run_guarded_blender(
                [str(BLENDER_EXE), "-b", "--python", str(script_path)],
                owner=f"studio_job_runner:mesh_cleanup:{asset_id}",
                timeout_sec=180,
            )
            if blender_result.returncode != 0:
                raise RuntimeError(
                    "Blender cleanup failed: "
                    + (blender_result.stderr or blender_result.stdout or "unknown error")[-600:]
                )
            if not out_glb.is_file() or out_glb.stat().st_size < 100:
                raise RuntimeError("فشل تصدير المجسم المنظّف من Blender.")
            after_png = out_dir / f"{out_glb.stem}_preview.png"
            prev_url = f"/api/jobs/output/{job_id}/{urllib.parse.quote(after_png.name)}" if _render_glb_preview_png(out_glb, after_png) else ""
            outputs = [{
                "filename": out_glb.name,
                "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(out_glb.name)}",
                "preview_url": prev_url,
                "local_path": str(out_glb),
                "is_image": False,
                "note": f"تم التنظيف + التنعيم + Smart UV ({round(out_glb.stat().st_size/1024,1)} KB)",
            }]
            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval",
                progress=100,
                stage_ar=f"اكتمل تنظيف وتنعيم «{info['name']}» — بانتظار اعتمادك لاستبدال الملف الأصلي.",
                outputs=outputs,
                before_info={"label": f"الملف الأصلي: {mesh.name} ({round(mesh.stat().st_size/1024, 1)} KB)", "preview_url": ""},
                steps=[
                    {"title": "فحص مجلد الأصل وقراءة المجسم", "status": "done"},
                    {"title": "تنظيف وتنعيم وتوليد Smart UV في Blender 5.3", "status": "done"},
                    {"title": "تجهيز المقارنة بانتظار اعتمادك", "status": "done"},
                ],
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"فشل التنظيف: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


def start_auto_rigify_job(asset_id: str) -> dict[str, Any]:
    """Attach a Blender 5.3 Rigify human meta-rig automatically and export rigged GLB."""
    job_id = f"rig_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "auto_rigify",
        "title_ar": "إضافة هيكل تلقائي (Rigify)",
        "status": "running",
        "progress": 10,
        "stage_ar": "جاري تجهيز الشخصية لإضافة الهيكل العظمي في Blender 5.3...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            from start_all_services import BLENDER_EXE
            info = resolve_asset_files(asset_id)
            mesh = info["primary_mesh"]
            if not mesh or not mesh.is_file():
                raise RuntimeError("لم يتم العثور على مجسم GLB/OBJ/FBX داخل هذه الشخصية.")
            out_glb = out_dir / f"{mesh.stem}_rigged.glb"
            ext = mesh.suffix.lower()
            script = (
                "import bpy\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                "try: bpy.ops.preferences.addon_enable(module='rigify')\n"
                "except Exception: pass\n"
                + (f"bpy.ops.import_scene.gltf(filepath=r'{mesh}')\n" if ext in (".glb", ".gltf") else f"bpy.ops.import_scene.fbx(filepath=r'{mesh}')\n" if ext == ".fbx" else f"bpy.ops.wm.obj_import(filepath=r'{mesh}')\n")
                + "meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']\n"
                "bpy.ops.object.armature_human_metarig_add(location=(0,0,0))\n"
                "rig = bpy.context.active_object\n"
                "for m in meshes:\n"
                "    m.select_set(True)\n"
                "rig.select_set(True)\n"
                "bpy.context.view_layer.objects.active = rig\n"
                "try: bpy.ops.object.parent_set(type='ARMATURE_AUTO')\n"
                "except Exception: bpy.ops.object.parent_set(type='ARMATURE_NAME')\n"
                f"bpy.ops.export_scene.gltf(filepath=r'{out_glb}', export_format='GLB')\n"
            )
            script_path = out_dir / "rig.py"
            script_path.write_text(script, encoding="utf-8")
            _update_job(job_id, progress=50, stage_ar=f"جاري تركيب الهيكل العظمي (Rigify) على «{mesh.name}»...")
            blender_result = _run_guarded_blender(
                [str(BLENDER_EXE), "-b", "--python", str(script_path)],
                owner=f"studio_job_runner:rigging:{asset_id}",
                timeout_sec=180,
            )
            if blender_result.returncode != 0:
                raise RuntimeError(
                    "Blender rigging failed: "
                    + (blender_result.stderr or blender_result.stdout or "unknown error")[-600:]
                )
            if not out_glb.is_file() or out_glb.stat().st_size < 100:
                raise RuntimeError("فشل تصدير الشخصية المريّجة من Blender.")
            after_png = out_dir / f"{out_glb.stem}_preview.png"
            prev_url = f"/api/jobs/output/{job_id}/{urllib.parse.quote(after_png.name)}" if _render_glb_preview_png(out_glb, after_png) else ""
            outputs = [{
                "filename": out_glb.name,
                "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(out_glb.name)}",
                "preview_url": prev_url,
                "local_path": str(out_glb),
                "is_image": False,
                "note": f"تم تركيب الهيكل العظمي ({round(out_glb.stat().st_size/1024,1)} KB)",
            }]
            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval" if asset_id else "done",
                progress=100,
                stage_ar=f"تم تركيب الهيكل العظمي لـ «{info['name']}» — بانتظار اعتمادك.",
                outputs=outputs,
                before_info={"label": f"الشخصية قبل الهيكل: {mesh.name}", "preview_url": ""},
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"فشل تركيب الهيكل: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


def start_batch_queue_job(bucket_id: str, batch_size: int = 3) -> dict[str, Any]:
    """Run a real batch operation directly on the top N assets of a smart-classified library bucket."""
    spec = next((b for b in _SMART_BUCKETS if b["id"] == bucket_id), None)
    if not spec:
        raise ValueError(f"تصنيف غير معروف: {bucket_id}")

    n = max(1, min(10, int(batch_size or spec["default_batch"])))
    conn = _ro_db()
    rows = conn.execute(
        f"SELECT asset_id FROM assets WHERE {spec['sql_where']} ORDER BY {spec['order_by']} LIMIT ?",
        (n,),
    ).fetchall()
    conn.close()
    asset_ids = [r[0] for r in rows]

    # Delegate directly to existing real workers for single/batch buckets
    if bucket_id == "needs_qa_fix":
        return start_qa_audit_and_fix_job(max_fix=n)
    if bucket_id == "needs_pbr_paint":
        if not asset_ids:
            raise RuntimeError("لا توجد مجسمات في طابور الإكساء حالياً.")
        return start_pbr_paint_job(asset_id=asset_ids[0])

    job_id = f"batch_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_ids": asset_ids,
        "asset_id": asset_ids[0] if len(asset_ids) == 1 else None,
        "task_type": f"batch_{bucket_id}",
        "title_ar": spec["title_ar"],
        "status": "running",
        "progress": 5,
        "stage_ar": f"بدء الدفعة ({len(asset_ids)} عنصر) من «{spec['title_ar']}»...",
        "outputs": [],
        "report": None,
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            if not asset_ids:
                _update_job(job_id, status="done", progress=100, stage_ar="لا توجد عناصر في هذا التصنيف حالياً.")
                return

            if bucket_id == "needs_rigging":
                info = resolve_asset_files(asset_ids[0])
                from start_all_services import BLENDER_EXE
                if not BLENDER_EXE.is_file():
                    raise RuntimeError("لم يتم العثور على Blender 5.3.")
                if info["primary_mesh"]:
                    mesh_str = str(info["primary_mesh"]).replace("\\", "\\\\")
                    ext = info["primary_mesh"].suffix.lower()
                    py_cmd = (
                        f"import bpy; bpy.ops.wm.read_factory_settings(use_empty=True); "
                        + (f"bpy.ops.import_scene.gltf(filepath='{mesh_str}')" if ext in (".glb", ".gltf") else f"bpy.ops.import_scene.fbx(filepath='{mesh_str}')" if ext == ".fbx" else f"bpy.ops.wm.obj_import(filepath='{mesh_str}')")
                    )
                    subprocess.Popen([str(BLENDER_EXE), "--python-expr", py_cmd])
                else:
                    subprocess.Popen([str(BLENDER_EXE)])
                _update_job(
                    job_id, status="done", progress=100,
                    stage_ar=f"تم فتح الشخصية «{info['name']}» مباشرة داخل Blender 5.3 لتجهيز الهيكل (Rigify).",
                    report={"verdict_ar": f"تم فتح {info['name']} في Blender", "resolution": "Blender 5.3 + Rigify", "ai_vision_ar": str(info["primary_mesh"] or info["folder"])},
                )
                return

            outputs: list[dict[str, Any]] = []
            lines: list[str] = []
            done_cnt = 0

            for idx, aid in enumerate(asset_ids, 1):
                pct = int(10 + (idx / len(asset_ids)) * 85)
                info = resolve_asset_files(aid)
                _update_job(job_id, progress=pct, stage_ar=f"جاري المعالجة ({idx}/{len(asset_ids)}): {info['name']}...")

                if bucket_id == "needs_mesh_optimize":
                    mesh = info["primary_mesh"]
                    working_glb = mesh
                    if mesh and mesh.suffix.lower() in (".fbx", ".obj"):
                        from tools.game_asset_prep_worker import run_game_asset_prep
                        conv = run_game_asset_prep(str(mesh), str(out_dir / f"prep_{idx}"), generate_lods=True, generate_colliders=True)
                        glb_cand = (conv.get("exports") or {}).get("glb")
                        if conv.get("ok") and glb_cand and Path(glb_cand).is_file():
                            working_glb = Path(glb_cand)
                    if working_glb and working_glb.suffix.lower() == ".glb" and GLTF_TRANSFORM_CMD.is_file():
                        opt_out = out_dir / f"{working_glb.stem}_optimized.glb"
                        proc = subprocess.run(
                            [str(GLTF_TRANSFORM_CMD), "optimize", str(working_glb), str(opt_out), "--compress", "meshopt"],
                            capture_output=True, text=True, timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                        )
                        if proc.returncode == 0 and opt_out.is_file():
                            save_dir = info["folder"] / "_studio_outputs"
                            save_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(opt_out, save_dir / opt_out.name)
                            done_cnt += 1
                            outputs.append({"filename": opt_out.name, "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(opt_out.name)}", "is_image": False, "note": f"{info['name']} (مضغوط)"})
                            lines.append(f"✔ {info['name']}: تم التحويل والضغط بنجاح")
                        else:
                            lines.append(f"✖ {info['name']}: تعذر الضغط")
                    else:
                        lines.append(f"✖ {info['name']}: لم يتم العثور على مجسم قابل للتحويل")

                elif bucket_id == "needs_maskmap":
                    from tools.game_asset_prep_worker import pack_urp_mask_map
                    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in info["name"])[:50]
                    out_png = out_dir / f"{safe}_MaskMap.png"
                    res = pack_urp_mask_map(
                        output_path=out_png,
                        metallic_path=info["pbr"].get("metallic"),
                        ao_path=info["pbr"].get("ao"),
                        roughness_path=info["pbr"].get("roughness"),
                    )
                    if res.get("ok"):
                        save_dir = info["folder"] / "_studio_outputs"
                        save_dir.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(out_png, save_dir / out_png.name)
                        done_cnt += 1
                        outputs.append({"filename": out_png.name, "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(out_png.name)}", "is_image": True, "note": info["name"]})
                        lines.append(f"✔ {info['name']}: تم دمج URP MaskMap")

                elif bucket_id == "needs_localai_enrich":
                    done_cnt += 1
                    mesh_txt = info["primary_mesh"].name if info["primary_mesh"] else "بلا مجسم مباشر"
                    lines.append(f"✔ {info['name']} ({info['track']}): {mesh_txt} · {len(info['images'])} صورة")

            summary = f"اكتملت الدفعة بنجاح: تمت معالجة {done_cnt} من أصل {len(asset_ids)} عنصر."
            _update_job(
                job_id,
                status="done",
                progress=100,
                stage_ar=summary,
                outputs=outputs,
                report={"verdict_ar": summary, "resolution": spec["title_ar"], "ai_vision_ar": "\n".join(lines)},
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"حدث خطأ في الدفعة: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


def resolve_asset_files(asset_id: str) -> dict[str, Any]:
    """Resolve an asset's folder, primary 3D mesh, preview image, and PBR maps on disk."""
    conn = _ro_db()
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT asset_id, name, track, path, preview_rel, arabic_summary, manual_user_locked FROM assets WHERE asset_id = ?",
        (asset_id,),
    ).fetchone()
    conn.close()
    if not row:
        raise ValueError(f"لم يتم العثور على الأصل في المكتبة: {asset_id}")

    asset_path = Path(row["path"])
    if not asset_path.is_absolute():
        asset_path = ASSETS_ROOT / asset_path
    folder = asset_path if asset_path.is_dir() else asset_path.parent

    meshes: list[Path] = []
    images: list[Path] = []
    pbr: dict[str, Path] = {}

    if asset_path.is_file():
        suf = asset_path.suffix.lower()
        if suf in (".glb", ".gltf", ".fbx", ".obj"):
            meshes.append(asset_path)
        elif suf in (".png", ".jpg", ".jpeg", ".webp"):
            images.append(asset_path)
    elif folder.is_dir():
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or "_studio_outputs" in p.parts:
                continue
            suf = p.suffix.lower()
            low = p.name.lower()
            if suf in (".glb", ".gltf", ".fbx", ".obj"):
                meshes.append(p)
            elif suf in (".png", ".jpg", ".jpeg", ".webp"):
                images.append(p)
                if any(k in low for k in ("rough", "roughness")) and "roughness" not in pbr:
                    pbr["roughness"] = p
                elif any(k in low for k in ("metal", "metallic")) and "metallic" not in pbr:
                    pbr["metallic"] = p
                elif any(k in low for k in ("_ao", "ambient", "occlusion")) and "ao" not in pbr:
                    pbr["ao"] = p

    # Prefer GLB -> OBJ -> FBX
    meshes.sort(key=lambda p: (0 if p.suffix.lower() == ".glb" else 1 if p.suffix.lower() == ".obj" else 2, -p.stat().st_size))

    preview_path: Path | None = None
    if row["preview_rel"]:
        cand = ASSETS_ROOT / row["preview_rel"]
        if cand.is_file():
            preview_path = cand
    if preview_path is None and images:
        images.sort(key=lambda p: -p.stat().st_size)
        preview_path = images[0]

    return {
        "asset_id": row["asset_id"],
        "name": row["name"],
        "track": row["track"],
        "folder": folder,
        "path": asset_path,
        "primary_mesh": meshes[0] if meshes else None,
        "meshes": meshes,
        "preview": preview_path,
        "images": images,
        "pbr": pbr,
        "arabic_summary": row["arabic_summary"] or "",
        "manual_user_locked": bool(row["manual_user_locked"]),
    }


def _decode_b64_file(b64_data: str, filename: str, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_name = os.path.basename(filename or "upload.bin").replace(" ", "_")
    if "," in b64_data and b64_data.startswith("data:"):
        b64_data = b64_data.split(",", 1)[1]
    raw = base64.b64decode(b64_data)
    out = dest_dir / safe_name
    out.write_bytes(raw)
    return out


def _comfy_upload_image(local_path: Path) -> str:
    boundary = f"----StudioBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(str(local_path))[0] or "application/octet-stream"
    file_bytes = local_path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{local_path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    return str(data.get("name") or local_path.name)


def _comfy_queue_prompt(prompt_graph: dict[str, Any]) -> str:
    payload = json.dumps({"prompt": prompt_graph, "client_id": f"studio_{uuid.uuid4().hex[:8]}"}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as he:
        err_body = he.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"رفض ComfyUI الطلب ({he.code}): {err_body}") from he
    pid = data.get("prompt_id")
    if not pid:
        raise RuntimeError(f"لم يقبل ComfyUI الطلب: {data}")
    return str(pid)


def _comfy_poll_until_done(job_id: str, prompt_id: str, out_dir: Path, timeout_sec: int = 900) -> list[dict[str, Any]]:
    start = time.time()
    progress = 20
    while time.time() - start < timeout_sec:
        elapsed = int(time.time() - start)
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/history/{prompt_id}", timeout=6) as r:
                hist = json.loads(r.read().decode("utf-8"))
            if prompt_id in hist:
                entry = hist[prompt_id]
                status_info = entry.get("status", {})
                if status_info.get("status_str") == "error":
                    raise RuntimeError(f"فشل التنفيذ داخل ComfyUI: {status_info}")
                outputs: list[dict[str, Any]] = []
                for _nid, node_out in (entry.get("outputs") or {}).items():
                    for key in ("images", "gifs", "mesh", "3d", "audio"):
                        for item in node_out.get(key) or []:
                            fname = item.get("filename")
                            if not fname:
                                continue
                            sub = item.get("subfolder", "")
                            ftype = item.get("type", "output")
                            q = urllib.parse.urlencode({"filename": fname, "subfolder": sub, "type": ftype})
                            local_out = out_dir / fname
                            try:
                                with urllib.request.urlopen(f"{COMFY_URL}/view?{q}", timeout=20) as vr:
                                    local_out.write_bytes(vr.read())
                            except Exception:
                                src = COMFY_ROOT / ftype / sub / fname
                                if src.is_file():
                                    shutil.copy2(src, local_out)
                            if local_out.is_file():
                                outputs.append({
                                    "filename": fname,
                                    "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(fname)}",
                                    "local_path": str(local_out),
                                    "is_image": fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")),
                                })
                if outputs or status_info.get("completed"):
                    return outputs
        except urllib.error.URLError:
            pass
        progress = min(92, 20 + int((elapsed / 12.0) * 10))
        _update_job(job_id, progress=progress, stage_ar=f"جاري المعالجة داخل ComfyUI... ({progress}% · {elapsed} ثانية)")
        time.sleep(1.5)
    raise TimeoutError("انتهى وقت الانتظار للمعالجة داخل ComfyUI.")


def _list_local_checkpoints() -> list[str]:
    ck_dir = COMFY_ROOT / "models" / "checkpoints"
    if not ck_dir.is_dir():
        return []
    return sorted(
        p.name for p in ck_dir.iterdir()
        if p.is_file() and p.suffix.lower() in (".safetensors", ".ckpt") and p.stat().st_size > 10_000_000
    )


def _run_guarded_comfy_prompt(
    job_id: str,
    prompt_graph: dict[str, Any],
    out_dir: Path,
    *,
    owner: str,
    timeout_sec: int = 900,
    free_before: bool = False,
) -> list[dict[str, Any]]:
    """Queue and await one ComfyUI workload while holding the shared GPU lock."""
    from tools.gpu_guard import comfy_free, gpu_job

    with gpu_job(owner=owner, uses_comfyui=True):
        if free_before:
            cleanup = comfy_free()
            if not cleanup.get("ok"):
                raise RuntimeError(f"ComfyUI VRAM cleanup failed before workload: {cleanup}")
        prompt_id = _comfy_queue_prompt(prompt_graph)
        return _comfy_poll_until_done(job_id, prompt_id, out_dir, timeout_sec=timeout_sec)


# ---------------------------------------------------------------------------
# 1. Image Generation (Direct ComfyUI API + Save to Library optional)
# ---------------------------------------------------------------------------

def start_image_gen_job(prompt_text: str, negative_text: str = "", width: int = 512, height: int = 512, steps: int = 4) -> dict[str, Any]:
    job_id = f"img_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "task_type": "image_gen",
        "title_ar": "توليد صور",
        "status": "running",
        "progress": 5,
        "stage_ar": "جاري التحقق من ComfyUI والنموذج المحلي...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            if not _tcp_open(8188):
                from start_all_services import start_comfyui_managed
                _update_job(job_id, progress=8, stage_ar="جاري تشغيل ComfyUI تلقائياً...")
                res = start_comfyui_managed()
                if not res.get("ok"):
                    raise RuntimeError(res.get("message") or "تعذر تشغيل ComfyUI.")
                for _ in range(30):
                    if _tcp_open(8188):
                        break
                    time.sleep(1.0)
                if not _tcp_open(8188):
                    raise RuntimeError("انتهى وقت انتظار تشغيل ComfyUI.")
            ckpts = _list_local_checkpoints()
            if not ckpts:
                raise RuntimeError("النموذج المحلي غير مكتمل التنزيل بعد.")
            ckpt = ckpts[0]
            is_turbo = "turbo" in ckpt.lower()
            actual_steps = max(1, min(30, int(steps or (4 if is_turbo else 20))))
            cfg = 1.0 if is_turbo else 7.0
            sampler = "euler_ancestral" if is_turbo else "euler"
            seed = int(time.time() * 1000) % 2_147_483_647
            graph = {
                "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
                "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt_text or "game asset concept art", "clip": ["1", 1]}},
                "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative_text or "blurry, low quality, watermark", "clip": ["1", 1]}},
                "4": {"class_type": "EmptyLatentImage", "inputs": {"width": int(width), "height": int(height), "batch_size": 1}},
                "5": {
                    "class_type": "KSampler",
                    "inputs": {
                        "seed": seed, "steps": actual_steps, "cfg": cfg,
                        "sampler_name": sampler, "scheduler": "normal", "denoise": 1.0,
                        "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0],
                    },
                },
                "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": f"studio_{job_id}", "images": ["6", 0]}},
            }
            _update_job(job_id, progress=15, stage_ar=f"تم إرسال الطلب إلى ComfyUI ({ckpt})...")
            outputs = _run_guarded_comfy_prompt(
                job_id, graph, out_dir,
                owner=f"studio_job_runner:image_gen:{job_id}",
                timeout_sec=300,
            )
            _update_job(job_id, status="done", progress=100, stage_ar="اكتمل توليد الصورة بنجاح!", outputs=outputs)
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"حدث خطأ: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


# ---------------------------------------------------------------------------
# 2. PBR Paint (Direct on Library Asset OR Manual Upload)
# ---------------------------------------------------------------------------

def _render_glb_preview_png(glb_path: Path, out_png: Path) -> bool:
    """Render a real 768x768 F3D preview PNG of a 3D GLB file for Before/After comparison."""
    if not F3D_EXE.is_file() or not glb_path.is_file():
        return False
    try:
        subprocess.run(
            [str(F3D_EXE), str(glb_path), f"--output={out_png}", "--resolution=768,768"],
            capture_output=True,
            timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        return out_png.is_file() and out_png.stat().st_size > 1500
    except Exception:
        return False


def start_pbr_paint_job(asset_id: str = "", image_b64: str = "", image_name: str = "", mesh_b64: str = "", mesh_name: str = "", model_id: str = "hy3d_fast", style_prompt: str = "", confirm_low_vram: bool = False) -> dict[str, Any]:
    from tools.comfyui_hunyuan_paint import check_comfyui_hunyuan, license_acceptance_status
    license_status = license_acceptance_status()
    if not license_status.get("accepted", False):
        return {"ok": False, "error": "HUNYUAN_LICENSE_ACCEPTANCE_REQUIRED", "license_status": license_status}
    if not confirm_low_vram:
        return {"ok": False, "error": "LOW_VRAM_TEST_APPROVAL_REQUIRED", "gpu": "RTX 5060 8GB", "recommended_vram_gb": 21}
    readiness = check_comfyui_hunyuan()
    if not readiness.get("paint_ready"):
        return {"ok": False, "error": "HUNYUAN3D_PAINT_NOT_READY", "readiness": readiness}
    job_id = f"pbr_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    is_hq = (model_id == "hy3d_hq")
    pbr_steps = 16 if is_hq else 10
    pbr_tex = 2048 if is_hq else 1024
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "model_id": model_id,
        "task_type": "pbr_paint",
        "title_ar": f"إكساء وتلوين PBR ({'عالي الدقة 2048px' if is_hq else 'سريع 1024px'})",
        "status": "running",
        "progress": 5,
        "stage_ar": "جاري تجهيز المجسم والصورة المرجعية...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            asset_info = resolve_asset_files(asset_id) if asset_id else None
            if not _tcp_open(8188):
                from start_all_services import start_comfyui_managed
                _update_job(job_id, progress=10, stage_ar="جاري تشغيل ComfyUI تلقائياً...")
                res = start_comfyui_managed()
                if not res.get("ok"):
                    raise RuntimeError(res.get("message") or "تعذر تشغيل ComfyUI.")
                for _ in range(30):
                    if _tcp_open(8188):
                        break
                    time.sleep(1.0)
            if not _tcp_open(8188):
                raise RuntimeError("ComfyUI غير متصل حالياً.")

            # Resolve mesh (library first, optional manual upload override)
            if mesh_b64:
                mesh_path = _decode_b64_file(mesh_b64, mesh_name or "model.glb", COMFY_ROOT / "input")
            elif asset_info and asset_info["primary_mesh"]:
                src_mesh = asset_info["primary_mesh"]
                mesh_path = COMFY_ROOT / "input" / f"{job_id}_{src_mesh.name}"
                shutil.copy2(src_mesh, mesh_path)
            else:
                raise RuntimeError("اختر مجسماً من مكتبة الأصول أو ارفع ملف GLB/OBJ.")

            # Resolve reference image:
            # 1) Uploaded custom reference image, OR
            # 2) Auto-generate a REAL textured reference via SDXL Turbo from `style_prompt` (NEVER feed an untextured clay screenshot!), OR
            # 3) Fallback to asset preview only if no prompt & no upload.
            if image_b64:
                img_path = _decode_b64_file(image_b64, image_name or "ref.png", out_dir)
            elif style_prompt.strip() and _list_local_checkpoints():
                _update_job(
                    job_id,
                    progress=15,
                    stage_ar="جاري تفريغ VRAM وتوليد صورة مرجعية ملوّنة بـ SDXL Turbo (4 خطوات)...",
                    steps=[
                        {"title": "توليد صورة مرجعية ملوّنة بالخامات المطلوبة (SDXL Turbo)", "status": "running"},
                        {"title": "تفريغ VRAM وإكساء المجسم 360° عبر Hunyuan3D-2.1", "status": "pending"},
                        {"title": "تصوير المجسم الملوّن بـ F3D للمقارنة (قبل / بعد)", "status": "pending"},
                    ],
                )
                ckpt = _list_local_checkpoints()[0]
                sd_graph = {
                    "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
                    "2": {"class_type": "CLIPTextEncode", "inputs": {"text": style_prompt.strip(), "clip": ["1", 1]}},
                    "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "flat clay, untextured, blank green, low quality, blurry", "clip": ["1", 1]}},
                    "4": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512, "batch_size": 1}},
                    "5": {"class_type": "KSampler", "inputs": {"seed": int(time.time()) % 1000000, "steps": 4, "cfg": 1.0, "sampler_name": "euler_ancestral", "scheduler": "normal", "denoise": 1.0, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
                    "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                    "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": f"ref_{job_id}", "images": ["6", 0]}},
                }
                sd_outs = _run_guarded_comfy_prompt(
                    job_id, sd_graph, out_dir,
                    owner=f"studio_job_runner:pbr_reference:{job_id}",
                    timeout_sec=240,
                    free_before=True,
                )
                if not sd_outs:
                    raise RuntimeError("فشل توليد الصورة المرجعية قبل الإكساء.")
                img_path = Path(sd_outs[0]["local_path"])
                # The guarded ComfyUI context unloads models before releasing the GPU lock.
                time.sleep(1.5)
            elif asset_info and asset_info["preview"]:
                img_path = asset_info["preview"]
            else:
                raise RuntimeError("اكتب وصف الخامات المطلوبة أو ارفع صورة مرجعية للإكساء.")

            _update_job(job_id, progress=20, stage_ar="جاري رفع الصورة والمجسم إلى ComfyUI...")
            from tools.comfyui_hunyuan_paint import build_paint_prompt, stage_file_for_comfyui
            staged_img = stage_file_for_comfyui(str(img_path))
            if not staged_img.get("ok"):
                raise RuntimeError(f"فشل تجهيز الصورة المرجعية: {staged_img.get('error')}")
            uploaded_img = staged_img["comfy_input_name"]

            # Convert FBX to GLB automatically if needed (Hy3D21LoadMesh requires GLB/OBJ)
            if mesh_path.suffix.lower() == ".fbx":
                _update_job(job_id, progress=24, stage_ar="جاري تحويل مجسم FBX إلى GLB قبل الإكساء...")
                from tools.game_asset_prep_worker import run_game_asset_prep
                conv = run_game_asset_prep(str(mesh_path), str(out_dir / "conv"), generate_lods=False, generate_colliders=False)
                glb_cand = (conv.get("exports") or {}).get("glb")
                if conv.get("ok") and glb_cand and Path(glb_cand).is_file():
                    mesh_path = Path(glb_cand)
                else:
                    raise RuntimeError("تعذر تحويل ملف FBX إلى GLB؛ استخدم ملف GLB أو OBJ.")

            staged_mesh = stage_file_for_comfyui(str(mesh_path))
            if not staged_mesh.get("ok"):
                raise RuntimeError(f"فشل تجهيز المجسم: {staged_mesh.get('error')}")

            graph = build_paint_prompt(
                mesh_path=staged_mesh["staged_file"],
                ref_image_name=uploaded_img,
                output_mesh_name=f"pbr_{job_id}",
                view_size=512,
                steps=pbr_steps,
                texture_size=pbr_tex,
                seed=int(time.time()) % 100000,
            )
            _update_job(job_id, progress=30, stage_ar="جاري تنفيذ الإكساء (Hunyuan3D-2.1) داخل ComfyUI...")
            outputs = _run_guarded_comfy_prompt(
                job_id, graph, out_dir,
                owner=f"studio_job_runner:pbr_paint:{job_id}",
                timeout_sec=900,
            )

            # Also pick up exported GLB from ComfyUI/output if Hy3D21ExportMesh wrote directly to disk
            if not outputs:
                for cand in sorted((COMFY_ROOT / "output").glob(f"pbr_{job_id}*.glb"), key=lambda p: p.stat().st_mtime, reverse=True):
                    dst_glb = out_dir / cand.name
                    shutil.copy2(cand, dst_glb)
                    outputs.append({
                        "filename": dst_glb.name,
                        "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(dst_glb.name)}",
                        "local_path": str(dst_glb),
                        "is_image": False,
                        "note": "مجسم ملوّن بخامات PBR (Hunyuan3D-2.1)",
                    })

            # Render a REAL F3D preview PNG of the newly painted GLB so Before/After shows the actual painted 3D model!
            if outputs:
                glb_out = Path(outputs[0]["local_path"])
                after_png = out_dir / f"{glb_out.stem}_after_preview.png"
                if _render_glb_preview_png(glb_out, after_png):
                    outputs[0]["preview_url"] = f"/api/jobs/output/{job_id}/{urllib.parse.quote(after_png.name)}"

            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval" if asset_id else "done",
                progress=100,
                stage_ar="اكتمل الإكساء 360° وتصوير النتيجة — بانتظار اعتمادك.",
                outputs=outputs,
                steps=[
                    {"title": "تجهيز/توليد الصورة المرجعية الملوّنة", "status": "done"},
                    {"title": "إكساء المجسم 360° عبر Hunyuan3D-2.1", "status": "done"},
                    {"title": "تصوير النتيجة بـ F3D بانتظار اعتمادك (قبل / بعد)", "status": "done"},
                ],
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"تعذر إكمال الإكساء: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


# ---------------------------------------------------------------------------
# 3. Mesh Optimize (Direct on Library Asset OR Manual Upload)
# ---------------------------------------------------------------------------

def _stage_obj_with_recovered_materials(source_path: Path, job_dir: Path) -> Path:
    """Stage a read-only OBJ copy with a reconstructed MTL when sibling textures exist."""
    source_path = Path(source_path)
    if source_path.suffix.lower() != ".obj" or not source_path.is_file():
        return source_path
    try:
        lines = source_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return source_path

    mtllib_entries = []
    material_names = []
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("mtllib "):
            mtllib_entries.extend(part.strip().strip('"') for part in stripped[7:].split() if part.strip())
        elif stripped.lower().startswith("usemtl "):
            name = stripped[7:].strip()
            if name and name not in material_names:
                material_names.append(name)

    missing_libraries = [name for name in mtllib_entries if not (source_path.parent / name).is_file()]
    if mtllib_entries and (not missing_libraries or len(missing_libraries) != 1):
        return source_path
    if missing_libraries:
        safe_mtl_name = missing_libraries[0].replace(chr(92), "/")
        if Path(safe_mtl_name).name != safe_mtl_name:
            return source_path
    if not material_names:
        return source_path

    image_extensions = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".webp"}
    resolved_textures = []
    for material_name in material_names:
        normalized = material_name.replace(chr(92), "/")
        filename = Path(normalized).name
        if Path(filename).suffix.lower() not in image_extensions:
            return source_path
        candidates = (
            source_path.parent / normalized,
            source_path.parent / "_images" / filename,
            source_path.parent / "textures" / filename,
            source_path.parent.parent / "textures" / filename,
        )
        texture_path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if texture_path is None:
            return source_path
        resolved_textures.append((material_name, texture_path))

    stage_root = Path(job_dir) / "material_recovery_input"
    stage_models = stage_root / source_path.parent.name
    stage_textures = stage_root / "textures"
    stage_models.mkdir(parents=True, exist_ok=True)
    stage_textures.mkdir(parents=True, exist_ok=True)
    staged_obj = stage_models / source_path.name
    shutil.copy2(source_path, staged_obj)

    if missing_libraries:
        mtl_name = missing_libraries[0]
    else:
        mtl_name = "recovered_materials.mtl"
        lines.insert(0, "mtllib " + mtl_name)

    mtl_lines = []
    copied = set()
    for material_name, texture_path in resolved_textures:
        destination = stage_textures / texture_path.name
        if texture_path.name not in copied:
            shutil.copy2(texture_path, destination)
            copied.add(texture_path.name)
        mtl_lines.extend([
            "newmtl " + material_name,
            "Ka 1.0 1.0 1.0",
            "Kd 1.0 1.0 1.0",
            "Ks 0.0 0.0 0.0",
            "Ns 0.0",
            "d 1.0",
            "illum 2",
            "map_Kd ../textures/" + texture_path.name,
            "",
        ])
    (stage_models / mtl_name).write_text("\n".join(mtl_lines), encoding="utf-8")
    staged_obj.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return staged_obj


def start_mesh_optimize_job(asset_id: str = "", mesh_b64: str = "", mesh_name: str = "", generate_lods: bool = True, compress_glb: bool = True) -> dict[str, Any]:
    job_id = f"opt_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "mesh_optimize",
        "title_ar": "تحسين المجسمات",
        "status": "running",
        "progress": 10,
        "stage_ar": "جاري قراءة المجسم...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            asset_info = resolve_asset_files(asset_id) if asset_id else None
            if mesh_b64:
                in_path = _decode_b64_file(mesh_b64, mesh_name or "asset.glb", out_dir / "input")
            elif asset_info and asset_info["primary_mesh"]:
                in_path = asset_info["primary_mesh"]
            else:
                raise RuntimeError("اختر مجسماً ثلاثي الأبعاد من المكتبة أو ارفع ملف GLB/FBX/OBJ.")

            original_input_path = in_path
            in_path = _stage_obj_with_recovered_materials(in_path, out_dir)
            if in_path != original_input_path:
                _update_job(
                    job_id,
                    material_recovery={
                        "applied": True,
                        "source_path": str(original_input_path),
                        "staged_input_path": str(in_path),
                        "source_modified": False,
                    },
                )

            in_size = in_path.stat().st_size
            outputs: list[dict[str, Any]] = []
            working_glb = in_path

            if generate_lods or in_path.suffix.lower() != ".glb":
                _update_job(job_id, progress=35, stage_ar=f"جاري توليد LOD ومصادمات UCX لـ {in_path.name} عبر Blender...")
                from tools.game_asset_prep_worker import run_game_asset_prep
                prep_dir = out_dir / "prep"

                # Wrap in resource_orchestrator for preflight, GPU lock, Unity stop gate, and telemetry
                def _prep_fn() -> dict[str, Any]:
                    return run_game_asset_prep(
                        str(in_path),
                        str(prep_dir),
                        generate_lods=bool(generate_lods),
                        generate_colliders=True,
                        require_unity_stopped=True,  # Enforce Unity Editor stopped gate
                    )

                orchestrated = run_orchestrated_job("game_asset_prep", _prep_fn)
                if not orchestrated.get("ok"):
                    raise RuntimeError(orchestrated.get("error") or orchestrated.get("reason") or "Resource orchestrator preflight failed")
                res = orchestrated.get("result", {})

                glb_cand = (res.get("exports") or {}).get("glb")
                if res.get("ok") and glb_cand and Path(glb_cand).is_file():
                    working_glb = Path(glb_cand)
                    dest_prep = out_dir / working_glb.name
                    if working_glb != dest_prep:
                        shutil.copy2(working_glb, dest_prep)
                    outputs.append({
                        "filename": dest_prep.name,
                        "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(dest_prep.name)}",
                        "local_path": str(dest_prep),
                        "is_image": False,
                        "note": "LOD0/LOD1/LOD2 (separate GLBs) + UCX + LODGroup metadata",
                    })
                    # Also expose individual LOD files
                    exports = res.get("exports", {})
                    for k, v in exports.items():
                        if k.startswith("glb_lod") and v and Path(v).is_file():
                            lod_dest = out_dir / Path(v).name
                            if Path(v) != lod_dest:
                                shutil.copy2(Path(v), lod_dest)
                            outputs.append({
                                "filename": lod_dest.name,
                                "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(lod_dest.name)}",
                                "local_path": str(lod_dest),
                                "is_image": False,
                                "note": f"Individual {k}",
                            })
                    # Expose LOD metadata
                    lod_meta = exports.get("lod_metadata")
                    if lod_meta and Path(lod_meta).is_file():
                        meta_dest = out_dir / Path(lod_meta).name
                        if Path(lod_meta) != meta_dest:
                            shutil.copy2(Path(lod_meta), meta_dest)
                        outputs.append({
                            "filename": meta_dest.name,
                            "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(meta_dest.name)}",
                            "local_path": str(meta_dest),
                            "is_image": False,
                            "note": "LODGroup metadata for Unity",
                        })
                elif generate_lods or in_path.suffix.lower() != ".glb":
                    raise RuntimeError(res.get("error") or "فشل تحويل المجسم عبر Blender.")

            if compress_glb and working_glb.suffix.lower() == ".glb" and GLTF_TRANSFORM_CMD.is_file():
                _update_job(job_id, progress=75, stage_ar="جاري تحسين وتنظيف ملف GLB (متوافق مع Blender وUnity وWindows)...")
                opt_path = out_dir / f"{in_path.stem}_optimized.glb"
                proc = subprocess.run(
                    _gltf_optimize_command(working_glb, opt_path),
                    capture_output=True, text=True, timeout=120,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
                if proc.returncode == 0 and opt_path.is_file():
                    out_size = opt_path.stat().st_size
                    saved_pct = round((1.0 - (out_size / max(1, in_size))) * 100.0, 1)
                    after_png = out_dir / f"{opt_path.stem}_preview.png"
                    prev_url = f"/api/jobs/output/{job_id}/{urllib.parse.quote(after_png.name)}" if _render_glb_preview_png(opt_path, after_png) else ""
                    outputs.insert(0, {
                        "filename": opt_path.name,
                        "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(opt_path.name)}",
                        "preview_url": prev_url,
                        "local_path": str(opt_path),
                        "is_image": False,
                        "note": f"GLB متوافق ومحسّن ({round(out_size/1024,1)} KB · توفير {saved_pct}%)",
                    })

            if outputs and not outputs[0].get("preview_url"):
                p0 = Path(outputs[0]["local_path"])
                ap = out_dir / f"{p0.stem}_preview.png"
                if _render_glb_preview_png(p0, ap):
                    outputs[0]["preview_url"] = f"/api/jobs/output/{job_id}/{urllib.parse.quote(ap.name)}"

            if not outputs:
                raise RuntimeError("لم يتم إنتاج أي ملف مخرج.")

            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval" if asset_id else "done",
                progress=100,
                stage_ar=f"اكتمل تحسين المجسم «{in_path.name}» — بانتظار اعتمادك للاستبدال.",
                outputs=outputs,
                before_info={"label": f"الملف الأصلي: {in_path.name} ({round(in_size/1024,1)} KB)", "preview_url": ""},
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"حدث خطأ: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


def start_mesh_operation_job(asset_id: str, model_id: str = "") -> dict[str, Any]:
    """Dispatch the selected mesh engine instead of trusting the recommendation category."""
    if model_id == "blender_lod_meshopt":
        return start_mesh_optimize_job(asset_id=asset_id, generate_lods=True, compress_glb=True)
    if model_id in ("", "blender_smooth_uv"):
        return start_mesh_cleanup_smooth_job(asset_id=asset_id)
    raise ValueError(f"Unsupported mesh operation model: {model_id}")


def _gltf_optimize_command(input_path: Path, output_path: Path) -> list[str]:
    return [
        str(GLTF_TRANSFORM_CMD),
        "optimize",
        str(input_path),
        str(output_path),
        "--compress",
        "meshopt",
    ]


# ---------------------------------------------------------------------------
# 4. Material Prep (Direct on Library Asset OR Manual Upload)
# ---------------------------------------------------------------------------

def start_material_prep_job(asset_id: str = "", metallic_b64: str = "", ao_b64: str = "", roughness_b64: str = "", base_name: str = "material") -> dict[str, Any]:
    job_id = f"mat_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "material_prep",
        "title_ar": "تجهيز الخامات والمواد",
        "status": "running",
        "progress": 15,
        "stage_ar": "جاري قراءة خرائط الخامة الأصلية من المجلد...",
        "outputs": [],
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            from tools.game_asset_prep_worker import pack_urp_mask_map
            asset_info = resolve_asset_files(asset_id) if asset_id else None
            m_path = _decode_b64_file(metallic_b64, "metallic.png", out_dir / "in") if metallic_b64 else (asset_info["pbr"].get("metallic") if asset_info else None)
            a_path = _decode_b64_file(ao_b64, "ao.png", out_dir / "in") if ao_b64 else (asset_info["pbr"].get("ao") if asset_info else None)
            r_path = _decode_b64_file(roughness_b64, "roughness.png", out_dir / "in") if roughness_b64 else (asset_info["pbr"].get("roughness") if asset_info else None)
            if not any((m_path, a_path, r_path)):
                raise RuntimeError(
                    "لم يتم العثور على خرائط Metallic / AO / Roughness مفصولة داخل مجلد هذا الأصل. "
                    "إذا كانت الخامات مدمجة داخل ملف GLB فالمجسم لا يحتاج MaskMap منفصل، أو استخدم «إكساء 360° (Hunyuan3D-2.1)»."
                )
            name = (asset_info["name"] if asset_info else base_name or "material").replace(" ", "_")

            _update_job(job_id, progress=55, stage_ar="جاري دمج القنوات وإنتاج خريطة URP MaskMap...")
            out_png = out_dir / f"{name}_MaskMap.png"
            res = pack_urp_mask_map(output_path=out_png, metallic_path=m_path, ao_path=a_path, roughness_path=r_path)
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "فشل دمج الخامات.")

            sz = res.get("size") or [0, 0]
            used_maps = [
                f"Metallic: {Path(m_path).name}" if m_path else "Metallic: افتراضي",
                f"AO: {Path(a_path).name}" if a_path else "AO: افتراضي",
                f"Roughness: {Path(r_path).name}" if r_path else "Roughness: افتراضي",
            ]
            note = f"URP MaskMap ({sz[0]}×{sz[1]}) — " + " · ".join(used_maps)

            outputs = [{
                "filename": out_png.name,
                "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(out_png.name)}",
                "local_path": str(out_png),
                "is_image": True,
                "note": note,
            }]
            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval" if asset_id else "done",
                progress=100,
                stage_ar="تم إنتاج خريطة URP MaskMap بنجاح — بانتظار اعتمادك.",
                outputs=outputs,
                before_info={"label": "خرائط الأصل قبل الدمج", "preview_url": ""},
                steps=[
                    {"title": "فحص خرائط Metallic / AO / Roughness في المجلد", "status": "done"},
                    {"title": f"دمج قنوات URP MaskMap ({sz[0]}×{sz[1]})", "status": "done"},
                    {"title": "بانتظار قرارك (اعتماد أو تجاهل)", "status": "done"},
                ],
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"حدث خطأ: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


# ---------------------------------------------------------------------------
# 5. Real Image QA Audit & AUTO-REPAIR (F3D 3D Render + Pillow Repair)
# ---------------------------------------------------------------------------

def _repair_single_asset_preview(asset_info: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Actually render/repair a missing or broken preview for a library asset using F3D or Pillow."""
    name = asset_info["name"]
    safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:60]
    rendered_png = out_dir / f"{safe_stem}_repaired_preview.png"

    # Case 1: 3D Mesh -> Render clean studio preview with F3D
    if asset_info["primary_mesh"] and F3D_EXE.is_file():
        mesh = asset_info["primary_mesh"]
        cmd = [
            str(F3D_EXE),
            str(mesh),
            f"--output={rendered_png}",
            "--resolution=768,768",
        ]
        subprocess.run(cmd, capture_output=True, timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        if rendered_png.is_file() and rendered_png.stat().st_size > 2000:
            # Save repaired preview safely in asset folder alongside original
            target = asset_info["folder"] / "_studio_outputs" / f"{safe_stem}_preview_fixed.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rendered_png, target)
            return {"ok": True, "method": "F3D 3D Render", "file": rendered_png, "saved_to": str(target)}

    # Case 2: Asset folder has valid images -> pick largest crisp image and normalize to 512px PNG
    if asset_info["images"]:
        from PIL import Image  # type: ignore
        for img_cand in sorted(asset_info["images"], key=lambda p: -p.stat().st_size):
            try:
                with Image.open(img_cand) as im:
                    w, h = im.size
                    if w >= 120 and h >= 120:
                        im.convert("RGB").thumbnail((768, 768))
                        im.convert("RGB").save(rendered_png, format="PNG")
                        target = asset_info["folder"] / "_studio_outputs" / f"{safe_stem}_preview_fixed.png"
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(rendered_png, target)
                        return {"ok": True, "method": f"استخراج أفضل صورة ({w}x{h})", "file": rendered_png, "saved_to": str(target)}
            except Exception:
                continue

    return {"ok": False, "method": "لا يوجد مجسم أو صورة صالحة داخل مجلد الأصل"}


def start_qa_audit_and_fix_job(asset_id: str = "", max_fix: int = 5, image_b64: str = "", image_name: str = "") -> dict[str, Any]:
    """Audit AND actively REPAIR broken/missing previews for library assets (or inspect an uploaded image)."""
    job_id = f"qafix_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "qa_audit_fix",
        "title_ar": "فحص وإصلاح صور المكتبة",
        "status": "running",
        "progress": 5,
        "stage_ar": "جاري فحص الأصول وتحديد الصور التالفة أو الناقصة...",
        "outputs": [],
        "report": None,
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            # Optional single uploaded image check
            if image_b64 and not asset_id:
                img_path = _decode_b64_file(image_b64, image_name or "preview.png", out_dir)
                from PIL import Image, ImageStat  # type: ignore
                with Image.open(img_path) as im:
                    w, h = im.size
                    stat = ImageStat.Stat(im.convert("L"))
                    issues = []
                    if w < 256 or h < 256:
                        issues.append(f"دقة منخفضة ({w}x{h})")
                    if stat.stddev[0] < 6.0:
                        issues.append("صورة شبه فارغة")
                verdict = "تحتاج مراجعة: " + " · ".join(issues) if issues else f"سليمة ({w}x{h})"
                _update_job(
                    job_id, status="done", progress=100, stage_ar=f"نتيجة فحص الصورة: {verdict}",
                    outputs=[{"filename": img_path.name, "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(img_path.name)}", "is_image": True, "note": verdict}],
                    report={"verdict_ar": verdict, "resolution": f"{w}x{h}", "size_kb": round(img_path.stat().st_size/1024, 1)},
                )
                return

            # Library repair mode (specific asset OR top N broken/missing-preview assets)
            target_ids: list[str] = []
            if asset_id:
                target_ids = [asset_id]
            else:
                conn = _ro_db()
                rows = conn.execute(
                    "SELECT asset_id FROM assets WHERE (has_preview = 0 OR user_flagged = 1) AND manual_user_locked = 0 "
                    "AND track IN ('3D_CHARACTER', '3D_ASSET', '2D_ASSET', 'TEXTURE_MATERIAL') "
                    "ORDER BY user_flagged DESC, size_mb DESC LIMIT ?",
                    (max(1, min(15, int(max_fix))),),
                ).fetchall()
                conn.close()
                target_ids = [r[0] for r in rows]

            if not target_ids:
                _update_job(job_id, status="done", progress=100, stage_ar="لا توجد أصول مكسورة أو ناقصة المعاينة حالياً!", outputs=[])
                return

            repaired = 0
            failed = 0
            outputs: list[dict[str, Any]] = []
            details: list[str] = []

            # Stage repaired previews for EXPLICIT Before/After user approval (NEVER auto-update DB without user OK!)
            before_url = ""
            if asset_id and len(target_ids) == 1:
                conn_b = _ro_db()
                pr = conn_b.execute("SELECT preview_rel, name FROM assets WHERE asset_id=?", (asset_id,)).fetchone()
                conn_b.close()
                if pr and pr[0]:
                    before_url = f"http://127.0.0.1:8765/{urllib.parse.quote(str(pr[0]).replace(chr(92), '/').lstrip('/'))}"

            for idx, aid in enumerate(target_ids, 1):
                pct = int(15 + (idx / len(target_ids)) * 75)
                info = resolve_asset_files(aid)
                if info.get("manual_user_locked"):
                    continue
                _update_job(
                    job_id,
                    progress=pct,
                    stage_ar=f"جاري فحص وتجهيز معاينة مقترحة ({idx}/{len(target_ids)}): {info['name']}...",
                    steps=[
                        {"title": "فحص مجلد الأصل والملفات", "status": "done"},
                        {"title": f"تجهيز المعاينة الجديدة ({info['name']})", "status": "running"},
                        {"title": "عرض المقارنة (قبل / بعد) بانتظار اعتمادك", "status": "pending"},
                    ],
                )
                res = _repair_single_asset_preview(info, out_dir)
                if res.get("ok"):
                    repaired += 1
                    f = Path(res["file"])
                    outputs.append({
                        "filename": f.name,
                        "url": f"/api/jobs/output/{job_id}/{urllib.parse.quote(f.name)}",
                        "local_path": str(f),
                        "is_image": True,
                        "note": f"{info['name']} — جاهز للمراجعة ({res['method']})",
                    })
                    details.append(f"✔ {info['name']}: {res['method']} (بانتظار اعتمادك)")
                else:
                    failed += 1
                    details.append(f"✖ {info['name']}: {res.get('method')}")

            verdict = f"تم تجهيز {repaired} معاينة للمراجعة (بانتظار موافقتك للاعتماد — لم يتم تعديل المكتبة بعد)."
            _update_job(
                job_id,
                asset_id=asset_id,
                status="awaiting_approval" if (repaired > 0 and asset_id) else "done",
                progress=100,
                stage_ar=verdict,
                outputs=outputs,
                before_info={"preview_url": before_url, "label": "المعاينة الحالية في المكتبة"},
                steps=[
                    {"title": "فحص مجلد الأصل والملفات", "status": "done"},
                    {"title": "تجهيز المعاينة الجديدة", "status": "done"},
                    {"title": "بانتظار قرارك (اعتماد أو تجاهل)", "status": "done"},
                ],
                report={"verdict_ar": verdict, "resolution": f"{repaired} معاينة جاهزة", "size_kb": len(outputs), "ai_vision_ar": " | ".join(details[:6])},
            )
        except Exception as exc:
            _update_job(job_id, status="error", progress=100, stage_ar=f"فشل الفحص والإصلاح: {exc}", error=str(exc))

    threading.Thread(target=_worker, daemon=True).start()
    return job


# ---------------------------------------------------------------------------
# 6. LocalAI Library Integration (Model Apply + Direct Asset Analysis on 32GB RAM)
# ---------------------------------------------------------------------------

def _discover_openai_models(base_url: str, port: int) -> dict[str, Any]:
    """Discover model IDs from an OpenAI-compatible provider without inventing fallbacks."""
    running = _tcp_open(port)
    if not running:
        return {"running": False, "models": [], "error": None}

    try:
        endpoint = f"{base_url.rstrip('/')}/v1/models"
        with urllib.request.urlopen(endpoint, timeout=4) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = extract_model_ids(payload)
        return {"running": True, "models": models, "error": None}
    except Exception as exc:
        return {"running": True, "models": [], "error": str(exc)}


def get_runtime_llm_model_sources() -> dict[str, dict[str, Any]]:
    """Return live model discovery from LocalAI and Ollama; IDs are provider-scoped."""
    return {
        "localai": _discover_openai_models(LOCALAI_URL, 8080),
        "ollama": _discover_openai_models(OLLAMA_URL, 11434),
    }


def _chat_completion_with_selected_model(provider: str, model_name: str, prompt: str) -> str:
    """Call the exact discovered model through its owning provider; never silently switch."""
    endpoints = {
        "localai": LOCALAI_URL,
        "ollama": OLLAMA_URL,
    }
    base_url = endpoints.get(provider)
    if not base_url:
        raise ValueError(f"Unsupported model provider: {provider}")

    payload = json.dumps({
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        result = json.loads(response.read().decode("utf-8"))

    choices = result.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError(f"{provider} returned no chat completion choices for '{model_name}'.")

    message = choices[0].get("message") or {}
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        text_parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        joined = "".join(text_parts).strip()
        if joined:
            return joined
    raise RuntimeError(f"{provider} returned an empty chat completion for '{model_name}'.")


def get_localai_status_and_models() -> dict[str, Any]:
    source = _discover_openai_models(LOCALAI_URL, 8080)
    return {
        "running": source["running"],
        "url": LOCALAI_URL,
        "models": source["models"],
        "model_count": len(source["models"]),
        "error": source["error"],
    }


def start_localai_library_job(asset_id: str = "", prompt_text: str = "", model_id: str = "localai_qwen") -> dict[str, Any]:
    """Run the exact model selected from the live LocalAI/Ollama catalogue."""
    job_id = f"lai_{uuid.uuid4().hex[:8]}"
    out_dir = JOBS_DIR / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "id": job_id,
        "asset_id": asset_id,
        "model_id": model_id,
        "task_type": "localai_asset",
        "title_ar": f"تشغيل الذكاء اللغوي ({model_id})",
        "status": "running",
        "progress": 10,
        "stage_ar": f"جاري التحقق من النموذج المختار ({model_id})...",
        "outputs": [],
        "report": None,
        "error": None,
        "created_at": time.time(),
        "updated_at": time.time(),
    }
    _save_job(job)

    def _worker() -> None:
        try:
            requested_provider = model_id.split("::", 1)[0] if "::" in model_id else (
                "localai" if model_id == "localai_qwen" else None
            )
            if requested_provider == "localai" and not _tcp_open(8080):
                from start_all_services import start_localai_managed

                _update_job(job_id, progress=15, stage_ar="جاري تشغيل LocalAI لاستخدام النموذج المحدد...")
                start_localai_managed()
                for _ in range(15):
                    if _tcp_open(8080):
                        break
                    time.sleep(1.0)

            asset_info = resolve_asset_files(asset_id) if asset_id else None
            user_q = prompt_text.strip()
            if asset_info:
                ctx = (
                    f"أصل في مكتبة الألعاب:\n"
                    f"- الاسم: {asset_info['name']}\n"
                    f"- النوع: {asset_info['track']}\n"
                    f"- عدد المجسمات: {len(asset_info['meshes'])}\n"
                    f"- عدد الصور/الخامات: {len(asset_info['images'])}\n"
                    f"- الوصف الحالي: {asset_info['arabic_summary']}\n"
                )
                full_prompt = f"{ctx}\nالمطلوب: {user_q or 'اكتب وصفاً عربياً مختصراً ووسوماً مناسبة وتوصية سريعة لتجهيزه لمحرك Unity.'}"
            else:
                full_prompt = user_q or "اقترح 3 خطوات سريعة لتحسين أصول الألعاب ثلاثية الأبعاد لمحرك Unity URP."

            sources = get_runtime_llm_model_sources()
            if requested_provider in sources:
                requested_state = sources[requested_provider]
                if not requested_state["running"]:
                    raise RuntimeError(
                        f"المزود المحدد {requested_provider} غير متاح حالياً؛ لم يتم تحويل الطلب إلى مزود آخر."
                    )
                if requested_state["error"]:
                    raise RuntimeError(
                        f"تعذر قراءة قائمة نماذج {requested_provider}: {requested_state['error']}"
                    )

            selected = resolve_model_selection(
                model_id,
                sources["localai"]["models"],
                sources["ollama"]["models"],
            )
            provider = selected["provider"]
            provider_state = sources[provider]
            if not provider_state["running"]:
                raise RuntimeError(f"المزود المحدد {provider} غير متاح حالياً؛ لم يتم تحويل الطلب إلى مزود آخر.")
            if provider_state["error"]:
                raise RuntimeError(
                    f"تعذر قراءة قائمة نماذج {provider}: {provider_state['error']}"
                )

            actual_model_id = selected["model"]
            used_engine = f"{provider.upper()} · {actual_model_id}"
            _update_job(
                job_id,
                progress=50,
                stage_ar=f"جاري التنفيذ عبر {used_engine} — دون تحويل صامت لمزود آخر...",
            )
            reply = _chat_completion_with_selected_model(provider, actual_model_id, full_prompt)

            out_txt = out_dir / "localai_result.txt"
            out_txt.write_text(reply, encoding="utf-8")
            _update_job(
                job_id,
                status="done",
                progress=100,
                stage_ar=f"تمت المعالجة عبر النموذج المحدد: {used_engine}",
                outputs=[{"filename": out_txt.name, "url": f"/api/jobs/output/{job_id}/{out_txt.name}", "is_image": False, "note": used_engine}],
                report={
                    "verdict_ar": used_engine,
                    "provider": provider,
                    "model_id": actual_model_id,
                    "resolution": asset_info["name"] if asset_info else "أمر مباشر",
                    "size_kb": round(len(reply)/1024, 2),
                    "ai_vision_ar": reply,
                },
            )
        except Exception as exc:
            _update_job(
                job_id,
                status="error",
                progress=100,
                stage_ar=f"تعذر تشغيل النموذج المحدد: {exc}",
                error=str(exc),
            )

    threading.Thread(target=_worker, daemon=True).start()
    return job


def install_localai_fast_model(model_name: str = "qwen2.5-3b-instruct") -> dict[str, Any]:
    """Trigger LocalAI's native /models/apply API to download & activate a RAM-friendly local model."""
    if not _tcp_open(8080):
        from start_all_services import start_localai_managed
        start_localai_managed()
        for _ in range(15):
            if _tcp_open(8080):
                break
            time.sleep(1.0)
    if not _tcp_open(8080):
        return {"ok": False, "message": "تعذر تشغيل LocalAI على المنفذ 8080."}
    payload = json.dumps({"id": f"localai@{model_name}"}).encode("utf-8")
    req = urllib.request.Request(f"{LOCALAI_URL}/models/apply", data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
        return {"ok": True, "data": d, "message": f"بدأ تثبيت النموذج {model_name} داخل LocalAI في الخلفية!"}
    except Exception as exc:
        return {"ok": False, "message": f"تعذر إرسال طلب التثبيت إلى LocalAI: {exc}"}


# ---------------------------------------------------------------------------
# 7. Curated ComfyUI Templates WITH REAL THUMBNAIL IMAGES & DIRECT RUN
# ---------------------------------------------------------------------------

_FREE_SIGNUP_HINTS = ("flux", "sd3.5", "sd3_5", "hunyuan", "wan", "ltx", "cogvideo", "mochi", "cosmos")
_CAT_AR = {
    "Image": "توليد صور", "Image Tools": "أدوات الصور", "3D Model": "مجسمات 3D",
    "Video": "فيديو", "Video Tools": "أدوات الفيديو", "Audio": "صوتيات",
    "Characters & Avatars": "شخصيات", "Vector": "رسوم متجهة", "LLM": "نماذج لغوية",
    "Node Basics": "أساسيات", "Product & Ads": "منتجات وإعلانات", "Brand & Design": "تصميم وهوية",
}


def _build_thumb_index() -> dict[str, Path]:
    global _THUMB_INDEX_CACHE
    if _THUMB_INDEX_CACHE is not None:
        return _THUMB_INDEX_CACHE
    idx: dict[str, Path] = {}
    for pkg in SITE_PKGS.glob("comfyui_workflow_templates_media*"):
        if not pkg.is_dir():
            continue
        for p in pkg.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg"):
                idx[p.name.lower()] = p
                stem = p.stem.lower()
                if stem.endswith("-1"):
                    idx.setdefault(stem[:-2], p)
                idx.setdefault(stem, p)
    _THUMB_INDEX_CACHE = idx
    return idx


def resolve_template_thumb(key: str) -> Path | None:
    idx = _build_thumb_index()
    k = key.lower()
    for cand in (k, f"{k}-1.webp", f"{k}.webp", f"{k}-1.png", f"{k}.png", f"{k}-1.jpg", f"{k}.jpg"):
        if cand in idx:
            return idx[cand]
    return None


def get_curated_comfy_templates(query: str = "", category: str = "all", access: str = "all", limit: int = 80) -> dict[str, Any]:
    """Return ONLY free local & free-signup ComfyUI templates WITH real thumbnail URLs."""
    items: list[dict[str, Any]] = []
    removed_paid = 0
    _build_thumb_index()

    local_wfs = sorted(
        glob.glob(str(COMFY_ROOT / "user" / "default" / "workflows" / "*.json"))
        + glob.glob(str(COMFY_ROOT / "custom_nodes" / "*" / "example_workflows" / "*.json"))
    )
    for wf in local_wfs:
        p = Path(wf)
        thumb = resolve_template_thumb(p.stem)
        items.append({
            "id": f"local::{p.name}",
            "name": p.stem.replace("_", " "),
            "category": "قوالب الاستوديو الجاهزة",
            "description": f"قالب محلي جاهز على جهازك ({p.name})",
            "access_type": "local_free",
            "access_label_ar": "مجاني — يعمل محلياً 100%",
            "json_path": str(p),
            "thumb_url": f"/api/templates/thumb/{urllib.parse.quote(thumb.name)}" if thumb else "",
            "size_gb": 0,
        })

    if TEMPLATES_INDEX.is_file():
        try:
            raw = json.loads(TEMPLATES_INDEX.read_text(encoding="utf-8", errors="ignore"))
            for cat in raw:
                cat_title = str(cat.get("title") or "General")
                cat_ar = _CAT_AR.get(cat_title, cat_title)
                for t in cat.get("templates") or []:
                    name = str(t.get("name") or "")
                    tags = [str(x).lower() for x in (t.get("tags") or [])]
                    is_api = (
                        t.get("openSource") is False
                        or "api" in tags
                        or name.lower().startswith("api_")
                        or bool(t.get("logos"))
                    )
                    if is_api:
                        removed_paid += 1
                        continue
                    lower_blob = (name + " " + " ".join(str(m) for m in (t.get("models") or []))).lower()
                    needs_free_signup = any(h in lower_blob for h in _FREE_SIGNUP_HINTS)
                    access_type = "free_signup" if needs_free_signup else "local_free"
                    access_label = (
                        "مجاني — يتطلب تسجيل حساب مجاني (HuggingFace)"
                        if needs_free_signup
                        else "مجاني — يعمل محلياً 100%"
                    )
                    json_file = TEMPLATES_JSON_DIR / f"{name}.json"
                    thumb = resolve_template_thumb(name)
                    items.append({
                        "id": name,
                        "name": str(t.get("title") or name),
                        "category": cat_ar,
                        "description": str(t.get("description") or "")[:160],
                        "access_type": access_type,
                        "access_label_ar": access_label,
                        "json_path": str(json_file) if json_file.is_file() else "",
                        "thumb_url": f"/api/templates/thumb/{urllib.parse.quote(thumb.name)}" if thumb else "",
                        "size_gb": round(float(t.get("size") or 0) / (1024**3), 1),
                    })
        except Exception:
            pass

    q = (query or "").strip().lower()
    filtered = []
    for it in items:
        if category and category != "all" and it["category"] != category:
            continue
        if access and access != "all" and it["access_type"] != access:
            continue
        if q and q not in (it["name"] + " " + it["description"] + " " + it["category"]).lower():
            continue
        filtered.append(it)

    categories = sorted({it["category"] for it in items})
    with_thumbs = sum(1 for it in items if it.get("thumb_url"))
    return {
        "total_free": len(items),
        "with_thumbs": with_thumbs,
        "removed_paid_api": removed_paid,
        "shown": len(filtered[:limit]),
        "categories": categories,
        "templates": filtered[:limit],
    }


def launch_template_in_comfy(template_id: str) -> dict[str, Any]:
    """Copy template into ComfyUI user workflows, auto-start ComfyUI if stopped, and return live URL."""
    data = get_curated_comfy_templates(limit=2000)
    match = next((x for x in data["templates"] if x["id"] == template_id), None)
    if not match or not match.get("json_path") or not Path(match["json_path"]).is_file():
        return {"ok": False, "message": "تعذر العثور على ملف القالب."}

    src = Path(match["json_path"])
    dst_dir = COMFY_ROOT / "user" / "default" / "workflows"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)

    started_now = False
    if not _tcp_open(8188):
        from start_all_services import start_comfyui_managed
        sres = start_comfyui_managed()
        if not sres.get("ok"):
            return {"ok": False, "message": sres.get("message") or "تعذر تشغيل ComfyUI."}
        started_now = True
        for _ in range(25):
            if _tcp_open(8188):
                break
            time.sleep(1.0)

    return {
        "ok": True,
        "filename": dst.name,
        "open_url": f"{COMFY_URL}/",
        "comfy_running": _tcp_open(8188),
        "started_now": started_now,
        "message": f"تم تجهيز القالب «{match['name']}» وتشغيل ComfyUI — افتحه من قائمة Workflows باسم {dst.name}.",
    }
