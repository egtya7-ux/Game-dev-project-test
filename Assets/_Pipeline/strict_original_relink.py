"""
Gate 3: STRICT Original-Only Texture Relinking (Decoupled from Legacy & Cloud)
=============================================================================
- ZERO imports from _archive_legacy, Hermes_Texturing_Work, or NVIDIA cloud.
- ONLY touches models that have THEIR OWN original colored diffuse textures inside
  their own folder (or immediate Textures/Mat/Img subfolder).
- NEVER applies any generic PBR library texture and NEVER touches manual_user_locked=1.
- Prioritizes user_flagged=1 (P0_FLAGGED_USER) before standard untextured 3D models.
- Respects gpu.lock, uses WAL SQLite via studio_core.py, verifies every render with
  PIL + qwen35-08b-vision:latest (verify_before_completion), uses cache-busting
  filenames, keeps score at 4/5 (never auto-inflates to 5/5), and logs to studio_audit.jsonl.
"""

import argparse
from contextlib import closing
import json
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image, ImageStat

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
THUMBS = ROOT / "_Thumbnails"
BLENDER = r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
WORKER = PIPE / "_blender_lookdev_worker_v2.py"
JOBS_JSON = PIPE / "_strict_relink_jobs.json"

if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core
import studio_image_agent as img_agent
from master_studio_thumbnail_factory import find_primary_model


def is_purple_normal_map(img_path: Path) -> bool:
    try:
        with Image.open(img_path) as im:
            st = ImageStat.Stat(im.convert("RGB").resize((48, 48)))
            r, g, b = st.mean
            return b > 175 and (b - r) > 55 and (b - g) > 55
    except Exception:
        return False


def pixel_saturation(img_path: Path) -> float:
    try:
        with Image.open(img_path) as im:
            small = im.convert("RGB").resize((64, 48))
            px = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())
            fg = [
                p for p in px
                if not (80 <= p[0] <= 130 and 100 <= p[1] <= 150 and 125 <= p[2] <= 180)
                and not (p[0] < 35 and p[1] < 45 and p[2] < 65)
            ]
            if not fg:
                return 0.0
            return sum(max(p) - min(p) for p in fg) / len(fg)
    except Exception:
        return 0.0


def is_shared_category_folder(folder: Path) -> bool:
    """
    Detect if a folder is a top-level category folder containing multiple unrelated asset subfolders.
    Examples: 05_Fantasy_Medieval_Props/, 01_Firearms_Modern_Tactical/
    Returns True if folder has >= 3 subdirectories that look like separate asset packages.
    """
    if not folder.exists() or not folder.is_dir():
        return False
    try:
        subdirs = [d for d in folder.iterdir() if d.is_dir()]
        # Count subdirectories that look like asset packages (not texture folders)
        asset_like_dirs = 0
        for d in subdirs:
            low = d.name.lower()
            # Skip obvious texture/material folders
            if any(k in low for k in ("tex", "mat", "img", "map", "skin", "texture", "material")):
                continue
            # Skip hidden/system folders
            if low.startswith(".") or low.startswith("_"):
                continue
            asset_like_dirs += 1
        # If 3 or more asset-like subdirectories, it's a shared category folder
        return asset_like_dirs >= 3
    except Exception:
        return False


def collect_own_folder_textures(model_file: Path) -> tuple[list[str], list[str], list[str]]:
    """Collect ONLY textures inside the model's own folder + immediate tex/mat/img subfolder.
    
    CRITICAL GUARD: If the model file sits directly inside a shared category folder
    (e.g., 05_Fantasy_Medieval_Props/locker.blend), restrict lookup to filename-matching
    textures ONLY — never scan sibling asset subfolders.
    """
    base = model_file.parent
    diffs, norms, roughs = [], [], []
    if not base.exists():
        return diffs, norms, roughs

    # Shared-category folder guard: detect top-level category folders
    is_shared = is_shared_category_folder(base)
    model_stem = model_file.stem.lower()

    dirs_to_check = [base]
    try:
        for d in base.iterdir():
            if d.is_dir() and any(k in d.name.lower() for k in ("tex", "mat", "img", "map", "skin")):
                dirs_to_check.append(d)
    except Exception:
        pass

    for d in dirs_to_check:
        try:
            entries = list(d.iterdir())[:120]
        except Exception:
            continue
        for f in entries:
            if not f.is_file() or f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".tga"):
                continue
            low = f.name.lower()
            
            # In shared category folders, ONLY accept textures matching the model filename
            if is_shared:
                # Must match model stem (e.g., locker_*.png, locker-diffuse.*, etc.)
                if not (low.startswith(model_stem + "_") or low.startswith(model_stem + "-") or model_stem in low):
                    continue
            
            if any(b in low for b in ("_n.", "_nrm", "normal", "bump", "norm")):
                norms.append(str(f))
            elif any(b in low for b in ("rough", "_r.")):
                roughs.append(str(f))
            elif any(b in low for b in ("metal", "_m.", "spec", "_s.", "ao", "mask", "aomo", "amms", "emiss", "preview", "render", "-pre")):
                continue
            elif not is_purple_normal_map(f):
                try:
                    with Image.open(f) as im:
                        st = ImageStat.Stat(im.convert("RGB").resize((40, 40)))
                        if max(st.mean) - min(st.mean) >= 14.0:
                            diffs.append(str(f))
                except Exception:
                    pass
    diffs.sort(
        key=lambda x: (
            0 if any(g in Path(x).name.lower() for g in ("diff", "albedo", "color", "_d.")) else 1,
            -Path(x).stat().st_size,
        )
    )
    return diffs, norms, roughs


def scan_relink_candidates(limit: int = 15) -> list[dict]:
    """Find untextured/rejected 3D models with own original textures (P0 user_flagged first)."""
    with closing(studio_core.get_db_connection()) as conn:
        rows = conn.execute(
            """
            SELECT asset_id, name, track, sub_cat, path, preview_rel, user_flagged, vision_qa_status
            FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND manual_user_locked = 0
              AND relink_status != 'RELINKED_PASS'
            ORDER BY user_flagged DESC, size_mb DESC
            """
        ).fetchall()

    plans = []
    ts = int(time.time())
    for r in rows:
        aid = r["asset_id"]
        prel = r["preview_rel"] or ""
        fp = ROOT / prel if prel else Path("")
        vqa = str(r["vision_qa_status"] or "")
        needs_relink = ("STILL_WHITE" in vqa) or ("BAD_UV_GLARE" in vqa) or (int(r["user_flagged"] or 0) == 1)

        if not needs_relink and fp.exists() and not prel.startswith("_Thumbnails/card_"):
            try:
                with Image.open(fp) as im:
                    small = im.convert("RGB").resize((64, 48))
                    px = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())
                    fg = [
                        p for p in px
                        if not (80 <= p[0] <= 130 and 100 <= p[1] <= 150 and 125 <= p[2] <= 180)
                        and not (p[0] < 35 and p[1] < 45 and p[2] < 65)
                    ]
                    if len(fg) <= 40:
                        continue
                    sat = sum(max(p) - min(p) for p in fg) / len(fg)
                    bright = sum((p[0] + p[1] + p[2]) / 3.0 for p in fg) / len(fg)
                    if not (sat < 14.0 and bright > 110.0):
                        continue
            except Exception:
                continue

        src_path = Path(r["path"])
        if not src_path.is_absolute():
            src_path = ROOT / src_path
        mp = find_primary_model(src_path)
        if not mp:
            continue
        diffs, norms, roughs = collect_own_folder_textures(mp)
        if not diffs:
            continue

        plans.append({
            "asset_id": aid,
            "name": r["name"],
            "track": r["track"],
            "sub_cat": r["sub_cat"],
            "path": str(src_path),
            "old_prev": prel,
            "model_file": str(mp),
            "out_png": str(THUMBS / f"origrelink_{aid[:14]}_{ts}.png"),
            "out_blend": str(mp.parent / (mp.stem + "_OrigRelinked.blend")),
            "mode": "RELINK_ORIGINAL",
            "texture_catalog": {"diffuse": diffs[:40], "normal": norms[:30], "roughness": roughs[:30]},
            "materials": {
                "primary_diffuse": diffs[0],
                "primary_normal": norms[0] if norms else "",
                "primary_roughness": roughs[0] if roughs else "",
            },
            "projection": "UV",
        })
        if len(plans) >= limit:
            break
    return plans


def main(limit: int = 15, dry_run: bool = False) -> dict:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    if not WORKER.exists():
        studio_core.record_audit_event("strict_original_relink", started_at, "FAILED", "worker_missing", False)
        return {"status": "FAILED", "reason": f"Missing {WORKER}"}

    plans = scan_relink_candidates(limit=limit)
    print(f"[GATE 3 STRICT RELINK] Candidates found: {len(plans)} (dry_run={dry_run})", flush=True)
    if dry_run or not plans:
        studio_core.record_audit_event(
            "strict_original_relink",
            started_at,
            "OK" if dry_run else "SKIPPED",
            f"candidates={len(plans)}, dry_run={dry_run}",
            False,
        )
        return {"status": "OK" if dry_run else "SKIPPED", "candidates": len(plans)}

    acquired, lock_msg = studio_core.acquire_lock(studio_core.GPU_LOCK, "strict_original_relink")
    if not acquired:
        studio_core.record_audit_event("strict_original_relink", started_at, "SKIPPED", lock_msg, False)
        return {"status": "SKIPPED", "reason": lock_msg}

    passed_items = []
    failed_items = []
    memory = img_agent.StudioMemoryStore()

    try:
        JOBS_JSON.write_text(json.dumps(plans, ensure_ascii=False, indent=2), encoding="utf-8")
        res = subprocess.run(
            [BLENDER, "-b", "--factory-startup", "-P", str(WORKER), "--", str(JOBS_JSON)],
            capture_output=True,
            text=True,
            timeout=360,
        )
        out_f = Path(str(JOBS_JSON) + ".out.json")
        outputs = json.loads(out_f.read_text(encoding="utf-8")) if out_f.exists() else []
        pmap = {p["asset_id"]: p for p in plans}

        for o in outputs:
            aid = o["asset_id"]
            pl = pmap.get(aid)
            if not pl:
                continue
            rp = Path(o.get("render_path", ""))
            if o.get("status") != "RENDERED" or not rp.is_file():
                Path(pl["out_blend"]).unlink(missing_ok=True)
                failed_items.append({"asset_id": aid, "reason": o.get("status", "RENDER_FAILED")})
                continue

            img_agent.ensure_target_profile(rp, profile="gallery")
            sat = pixel_saturation(rp)
            if sat < 14.0:
                rp.unlink(missing_ok=True)
                Path(pl["out_blend"]).unlink(missing_ok=True)
                failed_items.append({"asset_id": aid, "reason": f"LOW_SATURATION({sat:.1f})"})
                continue

            rel_str = f"_Thumbnails/{rp.name}"
            verified, vres = img_agent.verify_before_completion(aid, pl["name"], pl["track"], rp, rel_str, profile="gallery")
            if verified:
                passed_items.append((pl, rp, rel_str, sat))
                memory.record_episode(aid, pl["track"], "RELINK_ORIGINAL", "blender_lookdev+vlm", "PASS", "verified_pass")
            else:
                rp.unlink(missing_ok=True)
                Path(pl["out_blend"]).unlink(missing_ok=True)
                failed_items.append({"asset_id": aid, "reason": vres.get("defect", "VLM_REJECT")})
                memory.record_episode(aid, pl["track"], "RELINK_ORIGINAL", "blender_lookdev+vlm", "FAILED", vres.get("root_cause", ""))
    finally:
        studio_core.release_lock(studio_core.GPU_LOCK)

    with closing(studio_core.get_db_connection()) as conn:
        for pl, rp, rel_str, sat in passed_items:
            conn.execute(
                """
                UPDATE assets
                SET preview_rel = ?,
                    has_preview = 1,
                    vision_qa_status = 'PASS',
                    relink_status = 'RELINKED_PASS',
                    user_flagged = 0
                WHERE asset_id = ? AND manual_user_locked = 0
                """,
                (rel_str, pl["asset_id"]),
            )
            img_agent.delete_superseded_thumb(pl["old_prev"], rel_str)
        for fi in failed_items:
            conn.execute(
                "UPDATE assets SET relink_status = 'RELINK_FAILED' WHERE asset_id = ?",
                (fi["asset_id"],),
            )
        conn.commit()

    memory.save()
    if passed_items:
        subprocess.run([sys.executable, str(PIPE / "layer3_build_studio_gallery.py")], capture_output=True, text=True)

    studio_core.record_audit_event(
        "strict_original_relink",
        started_at,
        "OK",
        reason=f"candidates={len(plans)}, passed={len(passed_items)}, failed={len(failed_items)}",
        changed=len(passed_items) > 0,
        details={"passed": len(passed_items), "failed": len(failed_items)},
    )
    return {"status": "OK", "candidates": len(plans), "passed": len(passed_items), "failed": len(failed_items)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Gate 3: Strict Original-Only Relink")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    print(json.dumps(main(limit=args.limit, dry_run=args.dry_run), indent=2))
