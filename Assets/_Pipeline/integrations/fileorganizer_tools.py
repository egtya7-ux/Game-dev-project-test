"""
FileOrganizer Sidecar Tools Wrapper (`_Pipeline\\integrations\\fileorganizer_tools.py`)
======================================================================================
Clean, safe Python wrapper around FileOrganizer's NDJSON runners:
  1. dedup_run.py      (files SHA-256 progressive dedup & images pHash BK-tree)
  2. cleanup_run.py    (empty_folders, empty_files, temp_files, broken_files, big_files, old_downloads)
  3. files_run.py      (extension-based routing in preview/apply mode)
  4. clip_index_run.py (CLIP visual index & nearest-neighbor image search)

All operations default to READ-ONLY / PREVIEW mode and log events to studio_audit.jsonl.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
FO_DIR = ROOT / "FileOrganizer"
CLIP_DB = PIPE / "clip_visual_index.db"
REVIEW_DB = PIPE / "fileorganizer_review.db"

if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core


def _run_sidecar(script_name: str, args: list[str], timeout_sec: int = 300) -> dict[str, Any]:
    """Execute a FileOrganizer NDJSON sidecar and parse its streamed events."""
    script = FO_DIR / script_name
    if not script.exists():
        return {"ok": False, "error": f"MISSING_SCRIPT:{script}"}

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{FO_DIR};{existing_pp}" if existing_pp else str(FO_DIR)

    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(FO_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
    )
    elapsed = round(time.perf_counter() - t0, 3)

    events: list[dict] = []
    errors: list[dict] = []
    complete_event: dict | None = None
    items: list[dict] = []

    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        events.append(ev)
        etype = ev.get("event")
        if etype == "error":
            errors.append(ev)
        elif etype == "complete":
            complete_event = ev
        elif etype in ("item", "group", "match"):
            items.append(ev)

    return {
        "ok": proc.returncode == 0 and not errors,
        "returncode": proc.returncode,
        "elapsed_sec": elapsed,
        "complete": complete_event,
        "items_count": len(items),
        "items": items[:200],
        "errors": errors,
        "stderr": proc.stderr[:400] if proc.returncode != 0 else "",
    }


def run_dedup_scan(mode: str = "files", target_root: Path = ROOT, min_size: int = 1024, threshold: int = 5) -> dict:
    """Read-only duplicate scan (files: progressive SHA-256; images: pHash BK-tree)."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--mode", mode, "--root", str(target_root), "--review-db", str(REVIEW_DB)]
    if mode == "files":
        args += ["--min-size", str(min_size)]
    else:
        args += ["--threshold", str(threshold)]
    res = _run_sidecar("dedup_run.py", args)
    studio_core.record_audit_event(
        f"fo_dedup_{mode}",
        started_at,
        "OK" if res["ok"] else "FAILED",
        reason=f"groups={res.get('items_count', 0)}, elapsed={res.get('elapsed_sec')}s",
        changed=False,
        details=res.get("complete") or {},
    )
    return res


def run_cleanup_scan(scanner: str = "broken_files", target_root: Path = ROOT) -> dict:
    """Read-only cleanup scan: empty_folders, empty_files, temp_files, broken_files, big_files, old_downloads."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--scanner", scanner, "--root", str(target_root), "--review-db", str(REVIEW_DB)]
    res = _run_sidecar("cleanup_run.py", args)
    studio_core.record_audit_event(
        f"fo_cleanup_{scanner}",
        started_at,
        "OK" if res["ok"] else "FAILED",
        reason=f"found={res.get('items_count', 0)}, elapsed={res.get('elapsed_sec')}s",
        changed=False,
        details=res.get("complete") or {},
    )
    return res


def run_files_sort(source_root: Path, dest_root: Path, apply: bool = False) -> dict:
    """Extension-based file organizer (defaults strictly to Preview mode unless apply=True)."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--root", str(source_root), "--dest", str(dest_root)]
    if apply:
        args.append("--apply")
    res = _run_sidecar("files_run.py", args)
    studio_core.record_audit_event(
        "fo_files_sort",
        started_at,
        "OK" if res["ok"] else "FAILED",
        reason=f"apply={apply}, items={res.get('items_count', 0)}",
        changed=bool(apply and res["ok"]),
        details=res.get("complete") or {},
    )
    return res


def run_clip_index(image_root: Path | None = None, query_image: Path | None = None, limit: int = 10, rebuild: bool = False) -> dict:
    """Index thumbnails with CLIP or query nearest visual matches."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--db", str(CLIP_DB), "--limit", str(limit)]
    if image_root is not None:
        args += ["--root", str(image_root)]
        if rebuild:
            args.append("--rebuild")
    elif query_image is not None:
        args += ["--query", str(query_image)]
    else:
        return {"ok": False, "error": "Provide image_root or query_image"}

    res = _run_sidecar("clip_index_run.py", args, timeout_sec=600)
    studio_core.record_audit_event(
        "fo_clip_index",
        started_at,
        "OK" if res["ok"] else "FAILED",
        reason=f"items={res.get('items_count', 0)}, elapsed={res.get('elapsed_sec')}s",
        changed=bool(image_root and res["ok"]),
        details=res.get("complete") or {},
    )
    return res


def run_provenance_inspect(plan_path: Path | None = None, limit: int = 20) -> dict:
    """Inspect classification provenance records via provenance_run.py."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--limit", str(limit)]
    if plan_path is not None:
        args += ["--plan", str(plan_path)]
    res = _run_sidecar("provenance_run.py", args)
    studio_core.record_audit_event("fo_provenance", started_at, "OK" if res["ok"] else "FAILED", f"items={res.get('items_count', 0)}", False)
    return res


def run_quality_gate(check_only: bool = True) -> dict:
    """Run FileOrganizer's static-analysis quality gate against baseline."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--check"] if check_only else []
    res = _run_sidecar("quality_gate.py", args)
    studio_core.record_audit_event("fo_quality_gate", started_at, "OK" if res["ok"] else "FAILED", f"rc={res.get('returncode')}", False)
    return res


def run_music_scan(audio_root: Path, apply: bool = False) -> dict:
    """Inspect/tag audio files via FileOrganizer's music_run.py (preview by default)."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    args = ["--root", str(audio_root)]
    if apply:
        args.append("--apply")
    res = _run_sidecar("music_run.py", args)
    studio_core.record_audit_event("fo_music_scan", started_at, "OK" if res["ok"] else "FAILED", f"items={res.get('items_count', 0)}", bool(apply and res["ok"]))
    return res


def get_asset_db_info() -> dict:
    """Verify FileOrganizer's asset_db.py community fingerprint module is importable."""
    if str(FO_DIR) not in sys.path:
        sys.path.insert(0, str(FO_DIR))
    try:
        import asset_db
        return {"ok": True, "module": str(FO_DIR / "asset_db.py"), "has_lookup": hasattr(asset_db, "lookup_fingerprint") or hasattr(asset_db, "AssetDB")}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ── Watch Mode, USN Incremental Index, Scheduled Profiles, SQLite FTS5 ────────

USN_DB = PIPE / "studio_usn_index.db"
FTS5_DB = PIPE / "studio_fts5_search.db"


def _run_cli_json(script_name: str, args: list[str], timeout_sec: int = 60) -> dict[str, Any]:
    """Run a FileOrganizer CLI script that prints a single JSON object."""
    script = FO_DIR / script_name
    if not script.exists():
        return {"ok": False, "error": f"MISSING_SCRIPT:{script}"}

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{FO_DIR};{existing_pp}" if existing_pp else str(FO_DIR)

    t0 = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(FO_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
    )
    elapsed = round(time.perf_counter() - t0, 3)
    try:
        payload = json.loads(proc.stdout.strip()) if proc.stdout.strip() else {}
    except Exception:
        payload = {"raw_stdout": proc.stdout[:500]}

    return {
        "ok": proc.returncode == 0 and "error" not in payload,
        "returncode": proc.returncode,
        "elapsed_sec": elapsed,
        "data": payload,
        "stderr": proc.stderr[:400] if proc.returncode != 0 else "",
    }


def get_watch_status() -> dict[str, Any]:
    """Inspect FileOrganizer Watch Mode configuration & scheduled logon task status."""
    return _run_cli_json("watch_task_run.py", ["--status"])


def configure_watch(watches: list[dict[str, str]], debounce_sec: int = 30) -> dict[str, Any]:
    """Save Watch Mode folder pairs safely (does NOT register Windows logon task automatically)."""
    for pair in watches:
        src = Path(pair.get("src", "")).resolve()
        if src == ROOT.resolve():
            return {"ok": False, "error": "Refusing to watch library root directly; watch 00_Inbox_Downloads instead."}
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    res = _run_cli_json(
        "watch_task_run.py",
        ["--configure", "--watches", json.dumps(watches), "--debounce", str(debounce_sec)],
    )
    studio_core.record_audit_event("fo_watch_configure", started_at, "OK" if res["ok"] else "FAILED", f"pairs={len(watches)}", bool(res["ok"]))
    return res


def run_usn_checkpoint(target_root: Path = ROOT, db_path: Path = USN_DB) -> dict[str, Any]:
    """Run FileOrganizer's NTFS USN Change Journal incremental checkpoint."""
    if str(FO_DIR) not in sys.path:
        sys.path.insert(0, str(FO_DIR))
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    t0 = time.perf_counter()
    try:
        from fileorganizer.usn_index import resume_usn_changes
        res = resume_usn_changes(str(target_root), str(db_path))
        elapsed = round(time.perf_counter() - t0, 3)
        studio_core.record_audit_event(
            "fo_usn_checkpoint",
            started_at,
            "OK",
            reason=f"mode={res.get('mode')}, events={len(res.get('events', []))}, reason={res.get('reason')}",
            changed=False,
        )
        return {"ok": True, "elapsed_sec": elapsed, **res}
    except Exception as e:
        studio_core.record_audit_event("fo_usn_checkpoint", started_at, "FAILED", str(e), False)
        return {"ok": False, "error": str(e)}


def get_schedule_status() -> dict[str, Any]:
    """Inspect FileOrganizer's available scan profiles and active schedules."""
    return _run_cli_json("schedule_task_run.py", ["--status"])


def sync_fts5_from_knowledge_db(limit: int | None = None, db_path: Path = FTS5_DB) -> dict[str, Any]:
    """Index studio assets from knowledge.db into FileOrganizer's SQLite FTS5 search index."""
    if str(FO_DIR) not in sys.path:
        sys.path.insert(0, str(FO_DIR))
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    t0 = time.perf_counter()
    try:
        from fileorganizer.library_search import index_entries
        sql = "SELECT path, top_cat, sub_cat, is_dir, arabic_summary, tech_desc, style_desc FROM assets WHERE path IS NOT NULL AND path != ''"
        params: tuple = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (limit,)
        with studio_core.get_db_connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        entries = []
        for r in rows:
            cat = f"{r['top_cat'] or ''}/{r['sub_cat'] or ''}".strip("/")
            desc = " | ".join(p for p in (r["arabic_summary"], r["tech_desc"], r["style_desc"]) if p)
            entries.append({
                "path": r["path"],
                "library_root": str(ROOT),
                "category": cat,
                "description": desc,
                "kind": "folder" if r["is_dir"] else "file",
            })

        count = index_entries(entries, db_path=str(db_path))
        elapsed = round(time.perf_counter() - t0, 3)
        studio_core.record_audit_event("fo_fts5_sync", started_at, "OK", f"indexed={count}", True)
        return {"ok": True, "indexed": count, "elapsed_sec": elapsed, "db_path": str(db_path)}
    except Exception as e:
        studio_core.record_audit_event("fo_fts5_sync", started_at, "FAILED", str(e), False)
        return {"ok": False, "error": str(e)}


def search_fts5(query: str, limit: int = 20, db_path: Path = FTS5_DB) -> dict[str, Any]:
    """Query FileOrganizer's local SQLite FTS5 + BM25 index (supports `category:...` filters)."""
    if str(FO_DIR) not in sys.path:
        sys.path.insert(0, str(FO_DIR))
    try:
        from fileorganizer.library_search import search_library
        hits = search_library(query, library_root=str(ROOT), limit=limit, db_path=str(db_path))
        return {"ok": True, "count": len(hits), "results": hits}
    except Exception as e:
        return {"ok": False, "error": str(e)}
