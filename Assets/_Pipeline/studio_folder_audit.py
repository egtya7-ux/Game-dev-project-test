"""
Studio Folder Audit & Dry-Run Organizer (`_Pipeline\\studio_folder_audit.py`)
=============================================================================
Combines SenseTree's Folder Audit + FileOrganizer's Dry-Run Planner + undo_ledger.py:
  1. Detects empty folders (excluding protected system/inbox folders).
  2. Detects excessive nesting (depth >= 6).
  3. Detects loose 3D/asset files sitting directly in shared category folders
     alongside unrelated asset subfolders (e.g. 05_Fantasy_Medieval_Props/*.blend).
  4. Outputs a Dry-Run JSON plan (no destructive changes unless --apply-safe-empty
     or explicit move plan is approved, with full undo_ledger rollback support).
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core
import undo_ledger

PROTECTED_DIRS = {
    "00_Inbox_Downloads",
    "_Pipeline",
    "_Thumbnails",
    "_Quarantine",
    "FileOrganizer",
    "SenseTree",
    ".git",
}
MODEL_EXTS = {".fbx", ".blend", ".glb", ".gltf", ".obj"}
REPORT_PATH = PIPE / "folder_audit_report.json"


def run_folder_audit(max_depth_warn: int = 6) -> dict:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    empty_dirs: list[str] = []
    deep_dirs: list[dict] = []
    loose_category_files: list[dict] = []

    for top in ROOT.iterdir():
        if not top.is_dir() or top.name in PROTECTED_DIRS or top.name.startswith("."):
            continue

        for root_str, dirs, files in os.walk(top):
            cur = Path(root_str)
            rel_parts = cur.relative_to(ROOT).parts
            depth = len(rel_parts)

            if not dirs and not files:
                empty_dirs.append(str(cur))

            if depth >= max_depth_warn:
                deep_dirs.append({"path": str(cur), "depth": depth})

            # Detect loose 3D models sitting directly in a category folder (depth <= 3) alongside other asset dirs
            if depth <= 3 and len(dirs) >= 2:
                for fname in files:
                    fp = cur / fname
                    if fp.suffix.lower() in MODEL_EXTS:
                        loose_category_files.append({
                            "file": str(fp),
                            "category_dir": str(cur),
                            "proposed_folder": str(cur / fp.stem),
                            "action": "ISOLATE_LOOSE_MODEL_TO_OWN_FOLDER",
                        })

    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {
            "empty_dirs": len(empty_dirs),
            "deep_dirs": len(deep_dirs),
            "loose_category_models": len(loose_category_files),
        },
        "empty_dirs": empty_dirs[:100],
        "deep_dirs": deep_dirs[:100],
        "loose_category_models": loose_category_files[:100],
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    studio_core.record_audit_event(
        "studio_folder_audit",
        started_at,
        "OK",
        reason=f"empty={len(empty_dirs)}, deep={len(deep_dirs)}, loose_models={len(loose_category_files)}",
        changed=False,
        details=report["summary"],
    )
    return report


def apply_remove_empty_dirs(dry_run: bool = True) -> dict:
    """Safely remove empty directories with undo_ledger recording."""
    rep = run_folder_audit()
    removed = []
    if not dry_run:
        ledger = undo_ledger.get_ledger()
        for d in rep["empty_dirs"]:
            p = Path(d)
            if p.exists() and p.is_dir() and not any(p.iterdir()):
                ledger.record("delete_empty_dir", str(p), "", {"reason": "empty_dir_cleanup"})
                p.rmdir()
                removed.append(str(p))
    return {"dry_run": dry_run, "candidates": len(rep["empty_dirs"]), "removed": len(removed)}


import os

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Studio Folder Audit (Dry-Run + Undo)")
    ap.add_argument("--apply-empty", action="store_true", help="Remove verified empty dirs (recorded in undo_ledger)")
    args = ap.parse_args()
    if args.apply_empty:
        print(json.dumps(apply_remove_empty_dirs(dry_run=False), indent=2, ensure_ascii=False))
    else:
        rep = run_folder_audit()
        print(json.dumps(rep["summary"], indent=2, ensure_ascii=False))
