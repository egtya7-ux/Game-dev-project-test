"""Rescue & Reclassify Corrupt 3D Audit Assets (Phase 1 — Step 4).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Audits entries in AutonomousPipeline/logs/corrupt_3d_audit.json:
  1. Reclassifies misclassified non-3D assets (AUDIO / 2D_ASSET / PACKAGE_TOOL)
     to their true track in knowledge.db (skipping manual_user_locked=1) and
     records every category change in asset_audit_history.
  2. Converts eligible OBJ/PLY/STL/GLTF meshes via trimesh into derivative
     *_rescued.glb files (NEVER overwriting originals).
  3. Supports --dry-run for safe inspection without mutating DB or disk.
  4. Uses ?mode=ro for reads and studio_core.get_db_connection() inside a
     transaction with rollback on failure for all writes.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
ASSETS_ROOT = PIPE.parent
for p in (str(PROJECT_ROOT), str(PIPE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import studio_core  # noqa: E402
from tools.legacy_audit import ensure_audit_schema, looks_like_image, open_ro  # noqa: E402

DB_PATH = studio_core.DB_PATH
CORRUPT_AUDIT_PATH = PROJECT_ROOT / "logs" / "corrupt_3d_audit.json"

AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".gif", ".svg"}
MESH_EXTS = {".glb", ".gltf", ".fbx", ".obj", ".blend", ".dae", ".stl", ".ply", ".3ds", ".mesh"}
PKG_EXTS = {".unitypackage", ".zip", ".rar", ".7z", ".gz", ".tar", ".tgz", ".pdf", ".txt", ".md", ".cs", ".py"}


def _collect_files(p: Path) -> list[Path]:
    if p.is_file():
        return [p]
    if p.is_dir():
        out: list[Path] = []
        for f in p.rglob("*"):
            if f.is_file():
                out.append(f)
                if len(out) >= 300:
                    break
        return out
    return []


def _rel_to_assets(p: Path, assets_root: Path = ASSETS_ROOT) -> str | None:
    try:
        return str(p.resolve().relative_to(assets_root.resolve())).replace("\\", "/")
    except Exception:
        return None


def rescue_corrupt_assets(
    *,
    dry_run: bool = False,
    limit: int | None = None,
    db_path: Path = DB_PATH,
    audit_path: Path = CORRUPT_AUDIT_PATH,
    assets_root: Path = ASSETS_ROOT,
) -> dict[str, Any]:
    """Run idempotent, bounded, non-destructive rescue & reclassification over corrupt_3d_audit.json."""
    t0 = time.time()
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    if not audit_path.is_file():
        return {"ok": True, "dry_run": dry_run, "message": "No corrupt_3d_audit.json found", "reclassified_total": 0, "rescued_3d_to_glb": 0}

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    items: dict[str, Any] = audit.get("items", {})
    initial_count = len(items)
    entries = list(items.items())
    if limit is not None and limit > 0:
        entries = entries[:limit]
    processed_keys = {k for k, _ in entries}

    # Read-only lookup of current DB state
    ro = open_ro(db_path)
    try:
        db_rows = {
            r["asset_id"]: dict(r)
            for r in ro.execute(
                "SELECT asset_id, name, path, track, score, preview_rel, audio_sample_rel, COALESCE(manual_user_locked,0) AS locked FROM assets"
            ).fetchall()
        }
    finally:
        ro.close()

    try:
        import trimesh
    except Exception:
        trimesh = None

    reclassified = {"AUDIO": 0, "2D_ASSET": 0, "PACKAGE_TOOL": 0}
    rescued_obj_glb = 0
    locked_skipped = 0
    remaining_items: dict[str, Any] = {k: v for k, v in items.items() if k not in processed_keys}
    rescued_3d_ids: list[str] = []
    planned_db_ops: list[dict[str, Any]] = []

    for aid, info in entries:
        row = db_rows.get(aid)
        if not row or row["locked"]:
            if row and row["locked"]:
                locked_skipped += 1
            remaining_items[aid] = info
            continue

        p = Path(row["path"])
        if not p.is_absolute():
            p = assets_root / p
        files = _collect_files(p)
        exts = {f.suffix.lower() for f in files}

        has_mesh = bool(exts & MESH_EXTS)
        audio_files = [f for f in files if f.suffix.lower() in AUDIO_EXTS and f.stat().st_size > 0]
        img_files = [f for f in files if f.suffix.lower() in IMG_EXTS and f.stat().st_size > 0]
        pkg_files = [f for f in files if f.suffix.lower() in PKG_EXTS and f.stat().st_size > 0]

        if not has_mesh:
            if audio_files:
                sample_rel = _rel_to_assets(audio_files[0], assets_root)
                planned_db_ops.append({
                    "kind": "reclassify", "asset_id": aid, "old_track": row["track"], "new_track": "AUDIO",
                    "sample_rel": sample_rel, "reason": "no_3d_mesh_found; playable audio files present",
                })
                reclassified["AUDIO"] += 1
                continue
            if img_files and any(f.suffix.lower() in (".tga", ".svg", ".gif") or looks_like_image(str(f)) for f in img_files[:5]):
                prev_rel = _rel_to_assets(img_files[0], assets_root)
                planned_db_ops.append({
                    "kind": "reclassify", "asset_id": aid, "old_track": row["track"], "new_track": "2D_ASSET",
                    "prev_rel": prev_rel, "reason": "no_3d_mesh_found; valid 2D image files present",
                })
                reclassified["2D_ASSET"] += 1
                continue
            if pkg_files or not files:
                planned_db_ops.append({
                    "kind": "reclassify", "asset_id": aid, "old_track": row["track"], "new_track": "PACKAGE_TOOL",
                    "reason": "no_3d_mesh_found; package or archive files only",
                })
                reclassified["PACKAGE_TOOL"] += 1
                continue

        reason = str(info.get("reason", ""))
        rescued = False
        if trimesh is not None and ("OBJ Import" in reason or "NO_IMPORTABLE" in reason):
            cands = [f for f in files if f.suffix.lower() in (".obj", ".ply", ".stl", ".glb", ".gltf")]
            for cand in cands[:2]:
                try:
                    loaded = trimesh.load(str(cand), force="mesh", process=False)
                    if isinstance(loaded, trimesh.Scene):
                        geoms = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh) and len(g.faces) > 0]
                        mesh = trimesh.util.concatenate(geoms) if geoms else None
                    else:
                        mesh = loaded if isinstance(loaded, trimesh.Trimesh) and len(loaded.faces) > 0 else None
                    if mesh is not None and len(mesh.faces) > 0:
                        out_glb = cand.with_name(f"{cand.stem}_rescued.glb")
                        if not dry_run:
                            mesh.export(str(out_glb))
                        if dry_run or (out_glb.is_file() and out_glb.stat().st_size > 200):
                            planned_db_ops.append({
                                "kind": "rescued_glb", "asset_id": aid, "old_track": row["track"],
                                "out_glb": str(out_glb), "reason": f"converted {cand.name} -> {out_glb.name}",
                            })
                            rescued = True
                            rescued_obj_glb += 1
                            rescued_3d_ids.append(aid)
                            break
                except Exception:
                    continue

        if not rescued:
            remaining_items[aid] = info

    if not dry_run and planned_db_ops:
        run_id = f"rescue-{time.strftime('%Y%m%d-%H%M%S')}"
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        conn = studio_core.get_db_connection(db_path)
        try:
            ensure_audit_schema(conn)
            conn.execute("BEGIN")
            for op in planned_db_ops:
                aid = op["asset_id"]
                if op["kind"] == "reclassify":
                    nt = op["new_track"]
                    if nt == "AUDIO":
                        conn.execute(
                            """
                            UPDATE assets
                            SET track = 'AUDIO',
                                audio_sample_rel = COALESCE(NULLIF(audio_sample_rel, ''), ?),
                                relink_status = 'RESCUED_RECLASSIFIED',
                                vision_qa_status = 'UNCHECKED'
                            WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                            """,
                            (op.get("sample_rel"), aid),
                        )
                    elif nt == "2D_ASSET":
                        conn.execute(
                            """
                            UPDATE assets
                            SET track = '2D_ASSET',
                                preview_rel = COALESCE(NULLIF(preview_rel, ''), ?),
                                has_preview = 1,
                                relink_status = 'RESCUED_RECLASSIFIED',
                                vision_qa_status = 'UNCHECKED'
                            WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                            """,
                            (op.get("prev_rel"), aid),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE assets
                            SET track = 'PACKAGE_TOOL',
                                relink_status = 'RESCUED_RECLASSIFIED',
                                vision_qa_status = 'UNCHECKED'
                            WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                            """,
                            (aid,),
                        )
                    conn.execute(
                        "INSERT INTO asset_audit_history(audit_run_id,asset_id,changed_at,field,old_value,new_value,note) VALUES (?,?,?,?,?,?,?)",
                        (run_id, aid, now, "assets.track", op["old_track"], nt, op["reason"]),
                    )
                elif op["kind"] == "rescued_glb":
                    conn.execute(
                        """
                        UPDATE assets
                        SET relink_status = 'RELINK_PENDING',
                            vision_qa_status = 'UNCHECKED'
                        WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                        """,
                        (aid,),
                    )
                    conn.execute(
                        "INSERT INTO asset_audit_history(audit_run_id,asset_id,changed_at,field,old_value,new_value,note) VALUES (?,?,?,?,?,?,?)",
                        (run_id, aid, now, "assets.relink_status", "CORRUPT_3D_AUDIT", "RELINK_PENDING", op["reason"]),
                    )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        audit["updated_at"] = datetime.now(timezone.utc).isoformat()
        audit["count"] = len(remaining_items)
        audit["items"] = remaining_items
        audit_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            studio_core.record_audit_event(
                "rescue_corrupt_assets", started_at, "OK",
                reason=f"reclassified={sum(reclassified.values())}, rescued={rescued_obj_glb}",
                changed=True, details={"reclassified": reclassified, "rescued_3d_to_glb": rescued_obj_glb},
            )
        except Exception:
            pass

    return {
        "ok": True,
        "dry_run": dry_run,
        "initial_corrupt_count": initial_count,
        "reclassified": reclassified,
        "reclassified_total": sum(reclassified.values()),
        "rescued_3d_to_glb": rescued_obj_glb,
        "rescued_3d_ids": rescued_3d_ids,
        "locked_skipped": locked_skipped,
        "remaining_true_corrupt": len(remaining_items),
        "elapsed_sec": round(time.time() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Rescue & Reclassify Corrupt 3D Audit Assets")
    parser.add_argument("--dry-run", action="store_true", help="Inspect only; do not write DB or files")
    parser.add_argument("--limit", type=int, default=None, help="Maximum audit entries to process")
    args = parser.parse_args()
    res = rescue_corrupt_assets(dry_run=args.dry_run, limit=args.limit)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
