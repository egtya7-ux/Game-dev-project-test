"""
FileOrganizer Native 3D Library Sync & Dry-Run Planner
======================================================
Runs FileOrganizer's exact native 3D classification + DryRunPlan engine against
G:\\Games-dev\\Assets without changing FileOrganizer's classification logic,
while protecting `manual_user_locked = 1` assets and atomically syncing any
approved moves back to `knowledge.db` so GALLERY.html and thumbnails stay intact.

Default mode is strictly READ-ONLY (`--preview`). No files are moved unless
`--apply-plan <plan.json>` is explicitly invoked.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
FO_DIR = ROOT / "FileOrganizer"
PLANS_DIR = PIPE / "reorg_plans"

for p in (str(PIPE), str(PIPE / "integrations"), str(FO_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import studio_core
from integrations.fileorganizer_3d import FILEORGANIZER_AVAILABLE as FO_AVAILABLE, classify_3d_asset, extract_3d_metadata
from fileorganizer.dry_run_planner import DryRunPlan, FileOperation
from fileorganizer.path_safety import PathSafetyError, validate_move

try:
    import undo_ledger
except Exception:
    undo_ledger = None

# Canonical destination root & studio tracks inside G:\Games-dev\Assets
DEST_LIBRARY_ROOT = ROOT
LOW_CONFIDENCE_THRESHOLD = 65
REVIEW_FOLDER_NAME = "_Review"

STUDIO_TOP_TRACKS = {
    "01_2D_Assets",
    "02_3D_Assets",
    "03_Animations_Rigging",
    "04_Audio_Music",
    "05_Textures_Materials",
    "06_Engine_Packages_Tools",
}

EXT_TO_STUDIO_TRACK = {
    ".blend": "02_3D_Assets",
    ".fbx": "02_3D_Assets",
    ".glb": "02_3D_Assets",
    ".gltf": "02_3D_Assets",
    ".obj": "02_3D_Assets",
    ".usdz": "02_3D_Assets",
    ".dae": "02_3D_Assets",
    ".stl": "02_3D_Assets",
    ".wav": "04_Audio_Music",
    ".mp3": "04_Audio_Music",
    ".ogg": "04_Audio_Music",
    ".flac": "04_Audio_Music",
    ".aiff": "04_Audio_Music",
    ".exr": "05_Textures_Materials",
    ".hdr": "05_Textures_Materials",
    ".sbsar": "05_Textures_Materials",
    ".unitypackage": "06_Engine_Packages_Tools",
    ".uasset": "06_Engine_Packages_Tools",
    ".bvh": "03_Animations_Rigging",
}


def _load_locked_paths() -> set[str]:
    """Return normalized lowercase paths of assets with manual_user_locked=1."""
    locked: set[str] = set()
    try:
        with studio_core.get_db_connection() as conn:
            rows = conn.execute(
                "SELECT path FROM assets WHERE manual_user_locked = 1"
            ).fetchall()
            for r in rows:
                if r["path"]:
                    locked.add(os.path.normcase(os.path.abspath(r["path"])))
    except Exception:
        pass
    return locked


def _load_db_assets(limit: int = 50, loose_only: bool = False) -> list[dict[str, Any]]:
    """Fetch candidate assets from knowledge.db (or loose_category_models)."""
    if loose_only:
        audit_path = PIPE / "folder_audit_report.json"
        if audit_path.exists():
            data = json.loads(audit_path.read_text(encoding="utf-8"))
            items = data.get("loose_category_models", [])[:limit]
            return [
                {"path": item.get("path") or item.get("file"), "name": Path(item.get("path") or item.get("file")).name, "top_cat": "", "sub_cat": ""}
                for item in items
                if (item.get("path") or item.get("file"))
            ]

    with studio_core.get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT asset_id, name, top_cat, sub_cat, track, path, is_dir, manual_user_locked
            FROM assets
            WHERE COALESCE(manual_user_locked, 0) = 0
              AND path IS NOT NULL AND path != ''
            ORDER BY asset_id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def _safe_folder_name(name: str) -> str:
    cleaned = "".join(c if c not in '<>:"/\\|?*' else "_" for c in name).strip(" .")
    return cleaned or "Unnamed_Asset"


def _detect_studio_track(src: Path) -> str | None:
    """Constraint 1: Respect studio's primary top-level track or true file extension."""
    ext_track = EXT_TO_STUDIO_TRACK.get(src.suffix.lower()) if src.is_file() else None
    try:
        rel_parts = src.resolve().relative_to(ROOT.resolve()).parts
        if rel_parts and rel_parts[0] in STUDIO_TOP_TRACKS:
            # If a 3D file (.blend/.fbx/...) was accidentally dropped inside 01_2D_Assets, flag its true track
            if ext_track and ext_track != rel_parts[0] and rel_parts[0] == "01_2D_Assets":
                return ext_track
            return rel_parts[0]
    except ValueError:
        pass
    return ext_track


def _compute_dest_path(src: Path, item: dict[str, Any], top_cat: str, sub_cat: str, confidence: int) -> tuple[Path, str, str]:
    """Compute canonical destination path respecting Constraint 1 (studio track) & Constraint 2 (3D metadata + isolation)."""
    studio_track = _detect_studio_track(src)

    # Case A: Loose file (e.g. loose 3D model inside a shared category folder)
    if src.is_file():
        try:
            rel_parts = src.resolve().relative_to(ROOT.resolve()).parts
        except ValueError:
            rel_parts = ()

        if studio_track and rel_parts and rel_parts[0] == studio_track:
            # Already inside the right studio track: isolate loose file into its own folder in-place
            dest = src.parent / _safe_folder_name(src.stem) / src.name
            cat_label = "/".join(rel_parts[:2]) if len(rel_parts) >= 2 else studio_track
            return dest, cat_label, "isolate_loose_in_studio_category"

        if studio_track:
            # Track mismatch (e.g. .blend inside 01_2D_Assets) or from 00_Inbox_Downloads
            dest = DEST_LIBRARY_ROOT / studio_track / "_Review_Unsorted" / _safe_folder_name(src.stem) / src.name
            return dest, f"{studio_track}/_Review_Unsorted", "track_corrected_by_extension"

    # Case B: Folder already inside a valid studio top-level track
    if studio_track:
        # Never move an already-organized studio folder into Stock Photos / Country Music / Fireworks
        return src, f"{item.get('top_cat') or studio_track}/{item.get('sub_cat') or ''}".strip("/"), "already_in_studio_track"

    # Case C: Unorganized folder (e.g. 00_Inbox_Downloads) — use FileOrganizer + 3D metadata
    if confidence < LOW_CONFIDENCE_THRESHOLD:
        return DEST_LIBRARY_ROOT / REVIEW_FOLDER_NAME / _safe_folder_name(src.name), "_Review", "low_confidence_review"

    top = _safe_folder_name(top_cat or "02_3D_Assets")
    sub = _safe_folder_name(sub_cat) if sub_cat else ""
    target_dir = DEST_LIBRARY_ROOT / top / sub if sub else DEST_LIBRARY_ROOT / top
    return target_dir / _safe_folder_name(src.name), f"{top}/{sub}".strip("/"), "fo_classified"


def build_dry_run_plan(
    *,
    limit: int = 30,
    loose_only: bool = False,
    target_root: Path | None = None,
    use_ollama: bool = False,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Generate a FileOrganizer DryRunPlan JSON without touching any files."""
    if not FO_AVAILABLE:
        return {"ok": False, "error": "FileOrganizer Python core is unavailable"}

    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    locked_paths = _load_locked_paths()
    operations: list[FileOperation] = []
    skipped: list[dict[str, str]] = []

    if target_root is not None:
        candidates = [{"path": str(p), "name": p.name, "top_cat": "", "sub_cat": ""} for p in sorted(target_root.iterdir())][:limit]
    else:
        candidates = _load_db_assets(limit=limit, loose_only=loose_only)

    for idx, item in enumerate(candidates, start=1):
        src = Path(item["path"])
        if not src.exists():
            skipped.append({"path": str(src), "reason": "missing_on_disk"})
            continue

        norm_src = os.path.normcase(os.path.abspath(str(src)))
        if norm_src in locked_paths:
            skipped.append({"path": str(src), "reason": "manual_user_locked"})
            continue

        res = classify_3d_asset(src, use_ollama=use_ollama)
        conf_pct = int(round((res.confidence or 0.0) * 100))
        meta_3d = res.metadata.get("metadata_3d") or (extract_3d_metadata(src) if src.is_dir() else {})
        dest, cat_label, rule_tag = _compute_dest_path(src, item, res.category, res.subcategory, conf_pct)

        if os.path.normcase(os.path.abspath(str(dest))) == norm_src:
            skipped.append({"path": str(src), "reason": rule_tag})
            continue

        method = res.metadata.get("method", res.source)
        detail = res.metadata.get("detail", "")
        meta_note = ""
        if isinstance(meta_3d, dict) and meta_3d.get("formats"):
            meta_note = f" | 3D:{','.join(meta_3d.get('formats', []))}"
        operations.append(
            FileOperation(
                id=f"op_{idx:04d}_{uuid.uuid4().hex[:6]}",
                type="move",
                source_path=str(src),
                dest_path=str(dest),
                category=cat_label,
                confidence=max(conf_pct, 85 if rule_tag == "isolate_loose_in_studio_category" else conf_pct),
                reason=f"[{rule_tag}/{method}] {detail}{meta_note}".strip(),
                enabled=True,
            )
        )

    PLANS_DIR.mkdir(parents=True, exist_ok=True)
    if out_path is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        mode_tag = "loose" if loose_only else "sample"
        out_path = PLANS_DIR / f"fo_reorg_{mode_tag}_{stamp}.json"

    plan = DryRunPlan(
        version="1.0",
        timestamp=datetime.now(timezone.utc).isoformat(),
        source=str(target_root or ("loose_category_models" if loose_only else "knowledge.db")),
        dest_root=str(DEST_LIBRARY_ROOT),
        operations=operations,
    )
    out_path.write_text(
        json.dumps(
            {
                "version": plan.version,
                "timestamp": plan.timestamp,
                "source": plan.source,
                "dest_root": plan.dest_root,
                "operations": [op.to_dict() for op in plan.operations],
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    studio_core.record_audit_event(
        "fo_library_preview",
        started_at,
        "OK",
        reason=f"planned={len(operations)}, skipped={len(skipped)}, loose_only={loose_only}",
        changed=False,
        details={"plan_path": str(out_path)},
    )
    return {
        "ok": True,
        "plan_path": str(out_path),
        "candidates_checked": len(candidates),
        "planned_moves": len(operations),
        "skipped": len(skipped),
        "sample_operations": [op.to_dict() for op in operations[:10]],
        "skipped_reasons": skipped[:10],
    }


def apply_plan(plan_path: Path) -> dict[str, Any]:
    """Execute enabled operations in a DryRunPlan and atomically update knowledge.db."""
    if not plan_path.exists():
        return {"ok": False, "error": f"Plan file not found: {plan_path}"}

    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    ops = [op for op in data.get("operations", []) if op.get("enabled", True)]
    locked_paths = _load_locked_paths()

    moved = 0
    errors: list[dict[str, str]] = []
    db_updates: list[tuple[str, str, str, str]] = []

    for op in ops:
        src = Path(op["source_path"])
        dest = Path(op["dest_path"])
        if not src.exists():
            errors.append({"source": str(src), "error": "source_missing"})
            continue

        norm_src = os.path.normcase(os.path.abspath(str(src)))
        if norm_src in locked_paths:
            errors.append({"source": str(src), "error": "manual_user_locked"})
            continue

        try:
            validate_move(str(src), str(dest), source_root=str(ROOT), dest_root=str(ROOT))
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            if undo_ledger is not None:
                try:
                    undo_ledger.record_move(str(src), str(dest), reason=op.get("reason", "fo_reorg"))
                except Exception:
                    pass
            cat_parts = (op.get("category") or "").split("/", 1)
            top_cat = cat_parts[0] if cat_parts else ""
            sub_cat = cat_parts[1] if len(cat_parts) > 1 else ""
            db_updates.append((str(dest), top_cat, sub_cat, str(src)))
            moved += 1
        except (PathSafetyError, OSError) as exc:
            errors.append({"source": str(src), "error": str(exc)})

    if db_updates:
        with studio_core.get_db_connection() as conn:
            for new_path, top_cat, sub_cat, old_path in db_updates:
                conn.execute(
                    """
                    UPDATE assets
                    SET path = ?,
                        top_cat = CASE WHEN ? != '' THEN ? ELSE top_cat END,
                        sub_cat = CASE WHEN ? != '' THEN ? ELSE sub_cat END
                    WHERE path = ?
                    """,
                    (new_path, top_cat, top_cat, sub_cat, sub_cat, old_path),
                )
            conn.commit()

    studio_core.record_audit_event(
        "fo_library_apply",
        started_at,
        "OK" if not errors else "PARTIAL",
        reason=f"moved={moved}, errors={len(errors)}",
        changed=moved > 0,
        details={"plan_path": str(plan_path)},
    )
    return {"ok": len(errors) == 0, "moved": moved, "db_updated": len(db_updates), "errors": errors}


def sync_organize_moves_db(moves_db_path: Path) -> dict[str, Any]:
    """Sync completed moves from FileOrganizer's native organize_moves.db into knowledge.db."""
    if not moves_db_path.exists():
        return {"ok": False, "error": f"organize_moves.db not found: {moves_db_path}"}

    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    src_conn = sqlite3.connect(str(moves_db_path))
    src_conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "moves" not in tables:
            return {"ok": False, "error": "No 'moves' table in organize_moves.db"}
        rows = src_conn.execute(
            "SELECT source_path, dest_path, category FROM moves WHERE status = 'applied'"
        ).fetchall()
    finally:
        src_conn.close()

    synced = 0
    with studio_core.get_db_connection() as conn:
        for r in rows:
            cur = conn.execute(
                "UPDATE assets SET path = ? WHERE path = ?",
                (r["dest_path"], r["source_path"]),
            )
            synced += cur.rowcount
        conn.commit()

    studio_core.record_audit_event(
        "fo_sync_moves_db",
        started_at,
        "OK",
        reason=f"checked={len(rows)}, synced={synced}",
        changed=synced > 0,
    )
    return {"ok": True, "checked_moves": len(rows), "db_rows_synced": synced}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FileOrganizer Native 3D Library Sync & Dry-Run Planner")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", default=True, help="Generate Dry-Run plan only (default)")
    mode.add_argument("--apply-plan", type=Path, help="Execute an approved DryRunPlan JSON and sync knowledge.db")
    mode.add_argument("--sync-journal", type=Path, help="Sync FileOrganizer organize_moves.db into knowledge.db")
    parser.add_argument("--limit", type=int, default=25, help="Max candidate items to preview")
    parser.add_argument("--loose-only", action="store_true", help="Target loose_category_models from folder_audit_report.json")
    parser.add_argument("--root", type=Path, default=None, help="Optional folder root to preview")
    parser.add_argument("--ollama", action="store_true", help="Enable Ollama fallback for ambiguous items")
    args = parser.parse_args(argv)

    if args.apply_plan:
        result = apply_plan(args.apply_plan)
    elif args.sync_journal:
        result = sync_organize_moves_db(args.sync_journal)
    else:
        result = build_dry_run_plan(
            limit=args.limit,
            loose_only=args.loose_only,
            target_root=args.root,
            use_ollama=args.ollama,
        )

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
