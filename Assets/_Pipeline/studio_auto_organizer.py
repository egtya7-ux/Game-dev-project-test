"""
Studio Auto Organizer (`_Pipeline\\studio_auto_organizer.py`)
==============================================================
Unified, lock-safe automation for the remaining unautomated library maintenance tasks:
  1. Clean genuinely empty directories across organized tracks (logging to studio_audit.jsonl).
  2. Re-audit and isolate any remaining loose 3D models via FileOrganizer's DryRunPlan + DB sync.
  3. Route Game-Dev items in 00_Inbox_Downloads using extension + Game-Dev taxonomy rules
     (with --apply flag; defaults to safe --preview).
  4. Configure FileOrganizer Watch Mode on 00_Inbox_Downloads safely.
  5. Re-sync SQLite FTS5 search index (`studio_fts5_search.db`) and refresh `folder_audit_report.json`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
INBOX = ROOT / "00_Inbox_Downloads"

for p in (str(PIPE), str(PIPE / "integrations")):
    if p not in sys.path:
        sys.path.insert(0, p)

import studio_core
from integrations import fileorganizer_tools as ft
from integrations import fileorganizer_library_sync as fls

PROTECTED_TOP_DIRS = {
    "_Pipeline",
    "_Review",
    "_Quarantine",
    "00_Inbox_Downloads",
    "FileOrganizer",
    "SenseTree",
    ".git",
}

GAMEDEV_INBOX_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(locomotion|anim(ation)?|mocap|mixamo|parkour|climb|dance|breakdance|capoeira)", re.I), "03_Animations_Rigging"),
    (re.compile(r"(character|creature|monster|npc|hero|warrior|zombie|humanoid|base_?mesh)", re.I), "02_3D_Assets/01_Characters"),
    (re.compile(r"(shooter|weapon|gun|rifle|pistol|sword|blade|shield|ammo|bullet)", re.I), "02_3D_Assets/03_Weapons_Props"),
    (re.compile(r"(vehicle|car|truck|tank|ship|plane|spaceship|mech)", re.I), "02_3D_Assets/04_Vehicles"),
    (re.compile(r"(environment|building|architecture|farming|medieval|dungeon|forest|ruins|sci[-_ ]?fi|city|village|adventure)", re.I), "02_3D_Assets/02_Environments_Architecture"),
    (re.compile(r"(sfx|sound|audio|music|ambien|foley|voice)", re.I), "04_Audio_Music"),
    (re.compile(r"(pbr|texture|material|hdri|skybox|decal|normal)", re.I), "05_Textures_Materials"),
    (re.compile(r"(ui|gui|hud|icon|2d|sprite|tilemap|font)", re.I), "01_2D_Assets"),
]

TOOL_INSTALLER_EXTS = {".exe", ".msi", ".unitypackage", ".uasset"}
INBOX_IGNORE_NAMES = {"README_INBOX.txt", "report.md", "selection.json", "Site-background-dark"}


def _is_mixamo_zip(zip_path: Path) -> bool:
    """Detect Mixamo animation packs by peeking inside the zip archive (0 extraction)."""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = zf.namelist()[:25]
            lowered = [n.lower() for n in names]
            if any("x bot.fbx" in n or "y bot.fbx" in n for n in lowered):
                return True
            fbx_count = sum(1 for n in lowered if n.endswith(".fbx"))
            return fbx_count >= 3 and any(k in zip_path.name.lower() for k in ("pack", "locomotion", "anim"))
    except Exception:
        return False


def clean_empty_dirs(dry_run: bool = False) -> dict[str, Any]:
    """Remove genuinely empty directories bottom-up inside organized library tracks."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    removed: list[str] = []
    errors: list[dict[str, str]] = []

    for entry in sorted(ROOT.iterdir()):
        if not entry.is_dir() or entry.name in PROTECTED_TOP_DIRS or entry.name.startswith("."):
            continue
        for dirpath, dirnames, filenames in os.walk(entry, topdown=False):
            dp = Path(dirpath)
            if dp == entry:
                continue
            try:
                if not any(dp.iterdir()):
                    if not dry_run:
                        dp.rmdir()
                    removed.append(str(dp))
            except OSError as exc:
                errors.append({"path": str(dp), "error": str(exc)})

    studio_core.record_audit_event(
        "auto_clean_empty_dirs",
        started_at,
        "OK" if not errors else "PARTIAL",
        reason=f"dry_run={dry_run}, removed={len(removed)}, errors={len(errors)}",
        changed=(not dry_run and len(removed) > 0),
        details={"sample": removed[:20]},
    )
    return {"ok": len(errors) == 0, "dry_run": dry_run, "removed_count": len(removed), "removed": removed[:30], "errors": errors}


def run_folder_audit() -> dict[str, Any]:
    """Refresh folder_audit_report.json using studio_folder_audit.py."""
    audit_script = PIPE / "studio_folder_audit.py"
    if not audit_script.exists():
        return {"ok": False, "error": "studio_folder_audit.py missing"}
    proc = subprocess.run(
        [sys.executable, str(audit_script)],
        cwd=str(PIPE),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    report_path = PIPE / "folder_audit_report.json"
    summary = {}
    if report_path.exists():
        try:
            summary = json.loads(report_path.read_text(encoding="utf-8")).get("summary", {})
        except Exception:
            pass
    return {"ok": proc.returncode == 0, "summary": summary}


def isolate_remaining_loose(apply: bool = True, limit: int = 300) -> dict[str, Any]:
    """Re-audit and isolate any remaining loose category models cleanly."""
    run_folder_audit()
    plan_res = fls.build_dry_run_plan(limit=limit, loose_only=True, use_ollama=False)
    if not plan_res.get("ok"):
        return plan_res
    if not apply or plan_res.get("planned_moves", 0) == 0:
        return {"ok": True, "mode": "preview", **plan_res}
    apply_res = fls.apply_plan(Path(plan_res["plan_path"]))
    return {"ok": True, "mode": "applied", "plan_path": plan_res["plan_path"], **apply_res}


def route_inbox_items(apply: bool = False, limit: int = 100) -> dict[str, Any]:
    """Classify 00_Inbox_Downloads items with Game-Dev rules + FileOrganizer safety."""
    if not INBOX.exists():
        return {"ok": False, "error": "00_Inbox_Downloads missing"}

    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    planned: list[dict[str, str]] = []
    moved = 0
    errors: list[dict[str, str]] = []

    for item in sorted(INBOX.iterdir())[:limit]:
        if item.name.startswith(".") or item.name in INBOX_IGNORE_NAMES or item.suffix.lower() == ".crdownload":
            continue
        dest_rel = None
        ext = item.suffix.lower()
        if item.is_file() and ext == ".zip" and _is_mixamo_zip(item):
            dest_rel = "03_Animations_Rigging/Mixamo_Packs"
        elif item.is_file() and ext in TOOL_INSTALLER_EXTS:
            dest_rel = "06_Engine_Packages_Tools/Tools_Installers"
        elif item.is_file() and ext in fls.EXT_TO_STUDIO_TRACK:
            dest_rel = f"{fls.EXT_TO_STUDIO_TRACK[ext]}/_Inbox_Sorted"
        else:
            for pattern, target_rel in GAMEDEV_INBOX_RULES:
                if pattern.search(item.name):
                    dest_rel = target_rel
                    break

        if not dest_rel:
            dest_rel = "_Review/Inbox_Unsorted"

        dest_dir = ROOT / dest_rel
        dest_path = dest_dir / item.name
        planned.append({"source": str(item), "dest": str(dest_path), "category": dest_rel})

        if apply:
            try:
                if dest_path.exists():
                    errors.append({"source": str(item), "error": "destination_exists"})
                    continue
                dest_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(item), str(dest_path))
                moved += 1
            except OSError as exc:
                errors.append({"source": str(item), "error": str(exc)})

    studio_core.record_audit_event(
        "auto_route_inbox",
        started_at,
        "OK" if not errors else "PARTIAL",
        reason=f"apply={apply}, planned={len(planned)}, moved={moved}, errors={len(errors)}",
        changed=(apply and moved > 0),
    )
    return {"ok": len(errors) == 0, "apply": apply, "planned_count": len(planned), "moved": moved, "sample": planned[:15], "errors": errors}


CRYPTIC_NAME_PAT = re.compile(r"^(\d[\d_.-]*|new[_ ]?folder.*|untitled.*|asset[_-]?\d+|pack[_-]?\d+)$", re.I)


def suggest_smart_renames(limit: int = 25) -> dict[str, Any]:
    """Preview descriptive rename suggestions for cryptic folder/asset names (Offline-AI-File-Organizer style)."""
    suggestions: list[dict[str, str]] = []
    with studio_core.get_db_connection() as conn:
        rows = conn.execute(
            "SELECT asset_id, name, path, tech_desc, style_desc, sub_cat FROM assets WHERE COALESCE(manual_user_locked, 0) = 0"
        ).fetchall()
    for r in rows:
        nm = (r["name"] or "").strip()
        if not nm or not CRYPTIC_NAME_PAT.match(nm):
            continue
        hint = (r["tech_desc"] or r["style_desc"] or r["sub_cat"] or "").strip()
        if not hint:
            continue
        words = [w for w in re.split(r"[^A-Za-z0-9]+", hint) if len(w) > 2][:4]
        if not words:
            continue
        proposed = "_".join(words)
        suggestions.append({"asset_id": r["asset_id"], "current_name": nm, "proposed_name": proposed, "path": r["path"]})
        if len(suggestions) >= limit:
            break
    return {"ok": True, "count": len(suggestions), "suggestions": suggestions}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Studio Auto Organizer")
    parser.add_argument("--apply-maintenance", action="store_true", help="Clean empty dirs + isolate remaining loose models + sync FTS5")
    parser.add_argument("--route-inbox", action="store_true", help="Preview (or apply with --apply-inbox) Game-Dev inbox routing")
    parser.add_argument("--apply-inbox", action="store_true", help="Actually move 00_Inbox_Downloads items")
    parser.add_argument("--configure-watch", action="store_true", help="Configure FileOrganizer Watch Mode on 00_Inbox_Downloads")
    parser.add_argument("--suggest-renames", action="store_true", help="Preview smart descriptive renames for cryptic asset names")
    args = parser.parse_args(argv)

    report: dict[str, Any] = {}

    if args.apply_maintenance:
        report["empty_dirs"] = clean_empty_dirs(dry_run=False)
        report["loose_isolation"] = isolate_remaining_loose(apply=True)
        report["fts5_sync"] = ft.sync_fts5_from_knowledge_db()
        report["post_audit"] = run_folder_audit()

    if args.route_inbox or args.apply_inbox:
        report["inbox_routing"] = route_inbox_items(apply=args.apply_inbox)

    if args.configure_watch:
        report["watch_config"] = ft.configure_watch(
            [{"src": str(INBOX), "dest": str(ROOT / "_Review" / "Inbox_Watched")}],
            debounce_sec=30,
        )

    if args.suggest_renames:
        report["smart_renames"] = suggest_smart_renames()

    if not report:
        report["empty_dirs_preview"] = clean_empty_dirs(dry_run=True)
        report["inbox_preview"] = route_inbox_items(apply=False)
        report["audit"] = run_folder_audit()

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
