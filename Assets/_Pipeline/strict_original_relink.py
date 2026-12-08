"""
Gate 3: STRICT Original-Only Texture Relinking (Decoupled from Legacy & Cloud)
=============================================================================
- ZERO imports from _archive_legacy, Hermes_Texturing_Work, or NVIDIA cloud.
- ONLY touches models that have THEIR OWN original colored diffuse textures inside
  their own folder (or immediate Textures/Mat/Img subfolder).
- NEVER applies any generic PBR library texture and NEVER touches manual_user_locked=1.
- Prioritizes user_flagged=1 (P0_FLAGGED_USER) before standard untextured 3D models.
- Uses Resource Orchestrator + the shared gpu_guard, registers the Blender child PID,
  and records completion/failure telemetry.
- Uses WAL SQLite via studio_core.py, verifies every render with the local vision
  verifier, uses cache-busted output paths, preserves score at 4/5, and logs to studio_audit.jsonl.
- Requires explicit non-commercial CLI opt-in until exact local vision-model manifests are verified.
"""

import argparse
from contextlib import closing
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path
from PIL import Image, ImageStat

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
THUMBS = ROOT / "_Thumbnails"
BLENDER = r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
WORKER = PIPE / "_blender_lookdev_worker_v2.py"
JOBS_JSON = PIPE / "_strict_relink_jobs.json"
PROJECT_ROOT = Path(__file__).resolve().parents[2] / "AutonomousPipeline"

for _path in (str(PROJECT_ROOT), str(PIPE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import studio_core
import studio_image_agent as img_agent
from master_studio_thumbnail_factory import find_primary_model
from tools.resource_orchestrator import run_orchestrated_job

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
              AND COALESCE(manual_user_locked, 0) = 0
              AND COALESCE(relink_status, '') != 'RELINKED_PASS'
            ORDER BY user_flagged DESC, size_mb DESC
            """
        ).fetchall()

    plans = []
    ts = f"{int(time.time())}_{uuid.uuid4().hex[:8]}"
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
            "run_token": ts,
            "out_png": str(THUMBS / f"origrelink_{aid[:14]}_{ts}.png"),
            "out_blend": str(mp.parent / (mp.stem + f"_OrigRelinked_{ts}.blend")),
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


def _run_relink_blender(plans: list[dict], register_child) -> tuple[list[dict], dict]:
    """Run the EEVEE worker under the orchestrator's GPU guard and track its child PID."""
    if not callable(register_child):
        raise RuntimeError("The orchestrator did not provide a GPU child-process registrar.")

    JOBS_JSON.parent.mkdir(parents=True, exist_ok=True)
    THUMBS.mkdir(parents=True, exist_ok=True)
    output_file = Path(str(JOBS_JSON) + ".out.json")
    output_file.unlink(missing_ok=True)
    JOBS_JSON.write_text(json.dumps(plans, ensure_ascii=False, indent=2), encoding="utf-8")

    proc = subprocess.Popen(
        [BLENDER, "-b", "--factory-startup", "-P", str(WORKER), "--", str(JOBS_JSON)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
    )
    register_child(proc.pid)

    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=360)
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        try:
            stdout, stderr = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"Blender PID={proc.pid} remained alive after its timeout termination request."
            ) from exc

    if not output_file.is_file():
        raise RuntimeError(
            "Blender did not write its result manifest. "
            f"returncode={proc.returncode}, timed_out={timed_out}, "
            f"stderr={(stderr or '')[-1200:]}"
        )

    try:
        outputs = json.loads(output_file.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Blender result manifest is invalid: {exc}") from exc
    if not isinstance(outputs, list):
        raise RuntimeError("Blender result manifest must contain a JSON list.")

    worker_status = {
        "pid": proc.pid,
        "returncode": proc.returncode,
        "timed_out": timed_out,
        "stdout_tail": (stdout or "")[-1200:],
        "stderr_tail": (stderr or "")[-1200:],
    }
    return outputs, worker_status


def _cleanup_generated_outputs(plan: dict) -> None:
    """Delete only cache-busted artifacts generated for this exact relink plan."""
    expected_render = Path(str(plan.get("out_png") or ""))
    try:
        if (
            expected_render.is_absolute()
            and expected_render.parent.resolve() == THUMBS.resolve()
            and expected_render.name.startswith("origrelink_")
            and expected_render.suffix.lower() == ".png"
        ):
            expected_render.unlink(missing_ok=True)
    except (OSError, RuntimeError):
        pass

    expected_blend = Path(str(plan.get("out_blend") or ""))
    try:
        resolved_root = ROOT.resolve()
        resolved_blend = expected_blend.resolve()
        if (
            expected_blend.is_absolute()
            and resolved_blend.is_relative_to(resolved_root)
            and expected_blend.name.endswith(f"_OrigRelinked_{plan.get('run_token', '')}.blend")
            and bool(plan.get("run_token"))
            and expected_blend.suffix.lower() == ".blend"
        ):
            expected_blend.unlink(missing_ok=True)
    except (OSError, RuntimeError):
        pass


def _commit_relink_results(
    passed_items: list[tuple[dict, Path, str, float]],
    failed_items: list[dict],
    memory,
) -> dict:
    """Commit only still-unlocked assets; delete superseded previews only after a successful row update."""
    committed_passes: list[tuple[dict, Path, str, float]] = []
    committed_failures: list[dict] = []
    skipped_locked: list[str] = []

    conn = studio_core.get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        for plan, render_path, rel_str, saturation in passed_items:
            cursor = conn.execute(
                """
                UPDATE assets
                SET preview_rel = ?,
                    has_preview = 1,
                    vision_qa_status = 'PASS',
                    relink_status = 'RELINKED_PASS',
                    user_flagged = 0
                WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                """,
                (rel_str, plan["asset_id"]),
            )
            if cursor.rowcount == 1:
                committed_passes.append((plan, render_path, rel_str, saturation))
            else:
                skipped_locked.append(str(plan["asset_id"]))

        for item in failed_items:
            cursor = conn.execute(
                """
                UPDATE assets
                SET relink_status = 'RELINK_FAILED'
                WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                """,
                (item["asset_id"],),
            )
            if cursor.rowcount == 1:
                committed_failures.append(item)
            else:
                skipped_locked.append(str(item["asset_id"]))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    memory_warnings: list[str] = []
    for plan, _render_path, rel_str, _saturation in committed_passes:
        # The new DB pointer is committed before the old thumbnail can be removed.
        try:
            img_agent.delete_superseded_thumb(plan.get("old_prev", ""), rel_str)
        except Exception as exc:
            memory_warnings.append(
                f"old_thumbnail_cleanup:{plan['asset_id']}:{type(exc).__name__}"
            )
        try:
            memory.record_episode(
                plan["asset_id"],
                plan["track"],
                "RELINK_ORIGINAL",
                "blender_lookdev+vlm",
                "PASS",
                "verified_pass",
            )
        except Exception as exc:
            memory_warnings.append(
                f"memory_pass:{plan['asset_id']}:{type(exc).__name__}"
            )

    for item in committed_failures:
        try:
            memory.record_episode(
                item["asset_id"],
                item.get("track", ""),
                "RELINK_ORIGINAL",
                "blender_lookdev+vlm",
                "FAILED",
                item.get("reason", ""),
            )
        except Exception as exc:
            memory_warnings.append(
                f"memory_failure:{item['asset_id']}:{type(exc).__name__}"
            )

    try:
        memory.save()
    except Exception as exc:
        memory_warnings.append(f"memory_save:{type(exc).__name__}")

    return {
        "committed_passes": committed_passes,
        "committed_failures": committed_failures,
        "skipped_locked_or_missing": sorted(set(skipped_locked)),
        "memory_warnings": memory_warnings,
    }


def _run_strict_original_relink_workload(plans: list[dict], gpu_info: dict) -> dict:
    """Render, verify and commit original-only relinks inside one shared GPU guard."""
    workload_started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    memory = img_agent.StudioMemoryStore()
    register_child = gpu_info.get("register_child") if isinstance(gpu_info, dict) else None
    try:
        outputs, worker_status = _run_relink_blender(plans, register_child)
    except Exception:
        for plan in plans:
            _cleanup_generated_outputs(plan)
        raise

    plan_by_id = {str(plan["asset_id"]): plan for plan in plans}
    output_by_id = {
        str(item.get("asset_id")): item
        for item in outputs
        if isinstance(item, dict) and item.get("asset_id") is not None
    }

    passed_items: list[tuple[dict, Path, str, float]] = []
    failed_items: list[dict] = []
    for asset_id, plan in plan_by_id.items():
        item = output_by_id.get(asset_id)
        if item is None:
            failed_items.append({
                "asset_id": asset_id,
                "track": plan["track"],
                "reason": "NO_WORKER_RESULT",
                "plan": plan,
            })
            continue

        expected_render = Path(plan["out_png"])
        reported_render = Path(str(item.get("render_path") or ""))
        try:
            render_matches_plan = (
                expected_render.is_absolute()
                and reported_render.resolve() == expected_render.resolve()
                and expected_render.parent.resolve() == THUMBS.resolve()
            )
        except (OSError, RuntimeError):
            render_matches_plan = False

        if item.get("status") != "RENDERED" or not render_matches_plan or not expected_render.is_file():
            failed_items.append({
                "asset_id": asset_id,
                "track": plan["track"],
                "reason": str(item.get("status") or "RENDER_FAILED"),
                "plan": plan,
            })
            continue

        ok_profile, profile_message = img_agent.ensure_target_profile(
            expected_render,
            profile="gallery",
        )
        if not ok_profile:
            failed_items.append({
                "asset_id": asset_id,
                "track": plan["track"],
                "reason": f"TARGET_PROFILE_FAILED:{profile_message}",
                "plan": plan,
            })
            continue

        saturation = pixel_saturation(expected_render)
        if saturation < 14.0:
            failed_items.append({
                "asset_id": asset_id,
                "track": plan["track"],
                "reason": f"LOW_SATURATION({saturation:.1f})",
                "plan": plan,
            })
            continue

        rel_str = f"_Thumbnails/{expected_render.name}"
        verified, verification_result = img_agent.verify_before_completion(
            asset_id,
            plan["name"],
            plan["track"],
            expected_render,
            rel_str,
            profile="gallery",
        )
        if verified:
            passed_items.append((plan, expected_render, rel_str, saturation))
        else:
            failed_items.append({
                "asset_id": asset_id,
                "track": plan["track"],
                "reason": str(
                    verification_result.get("defect")
                    or verification_result.get("root_cause")
                    or "VLM_REJECT"
                ),
                "plan": plan,
            })

    try:
        committed = _commit_relink_results(passed_items, failed_items, memory)
    except Exception:
        # The transaction is rolled back; remove only this run's unique generated outputs.
        for plan in plans:
            _cleanup_generated_outputs(plan)
        raise
    committed_passes = committed["committed_passes"]
    committed_failures = committed["committed_failures"]
    skipped_ids = set(committed["skipped_locked_or_missing"])

    committed_ids = {
        str(plan["asset_id"])
        for plan, _render, _rel, _sat in committed_passes
    }
    failed_committed_ids = {str(item["asset_id"]) for item in committed_failures}

    # Never remove the old preview when an UPDATE was rejected due to a manual lock.
    for asset_id, plan in plan_by_id.items():
        if asset_id in committed_ids:
            continue
        if asset_id in failed_committed_ids or asset_id in skipped_ids or any(
            str(item["asset_id"]) == asset_id for item in failed_items
        ):
            _cleanup_generated_outputs(plan)

    gallery_status = {"attempted": False, "ok": True}
    if committed_passes:
        gallery_status["attempted"] = True
        try:
            gallery = subprocess.run(
                [sys.executable, str(PIPE / "layer3_build_studio_gallery.py")],
                capture_output=True,
                text=True,
                timeout=180,
            )
            gallery_status.update({
                "ok": gallery.returncode == 0,
                "returncode": gallery.returncode,
                "message": (gallery.stdout or gallery.stderr or "")[-1000:],
            })
        except Exception as exc:
            gallery_status.update({
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}"[:500],
            })

    passed_count = len(committed_passes)
    failed_count = len(committed_failures)
    skipped_count = len(skipped_ids)
    warnings = list(committed["memory_warnings"])
    if worker_status.get("returncode") != 0 or worker_status.get("timed_out"):
        warnings.append("blender_worker_nonzero_or_timeout")
    if not gallery_status["ok"]:
        warnings.append("gallery_rebuild_failed")

    status = "OK" if not failed_count and not skipped_count and not warnings else "PARTIAL"
    summary = {
        "status": status,
        "candidates": len(plans),
        "worker_results": len(outputs),
        "passed": passed_count,
        "failed": failed_count,
        "skipped_locked_or_missing": sorted(skipped_ids),
        "failed_details": [
            {"asset_id": item["asset_id"], "reason": item["reason"]}
            for item in committed_failures
        ],
        "worker": worker_status,
        "gallery": gallery_status,
        "warnings": warnings,
    }
    try:
        studio_core.record_audit_event(
            "strict_original_relink",
            workload_started_at,
            "OK" if status == "OK" else "FAILED",
            reason=(
                f"candidates={len(plans)}, passed={passed_count}, "
                f"failed={failed_count}, skipped={skipped_count}"
            ),
            changed=passed_count > 0,
            details=summary,
        )
    except Exception as exc:
        summary["warnings"].append(f"audit_write:{type(exc).__name__}")
        summary["status"] = "PARTIAL"
    return summary


def main(
    limit: int = 15,
    dry_run: bool = False,
    allow_non_commercial: bool = False,
) -> dict:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    if not WORKER.is_file():
        reason = f"Missing Blender worker: {WORKER}"
        try:
            studio_core.record_audit_event(
                "strict_original_relink", started_at, "FAILED", reason, False
            )
        except Exception:
            pass
        return {"status": "FAILED", "reason": reason}

    plans = scan_relink_candidates(limit=limit)
    print(
        f"[GATE 3 STRICT RELINK] Candidates found: {len(plans)} "
        f"(dry_run={dry_run}, allow_non_commercial={allow_non_commercial})",
        flush=True,
    )
    if dry_run or not plans:
        status = "OK" if dry_run else "SKIPPED"
        try:
            studio_core.record_audit_event(
                "strict_original_relink",
                started_at,
                status,
                f"candidates={len(plans)}, dry_run={dry_run}",
                False,
            )
        except Exception:
            pass
        return {"status": status, "candidates": len(plans)}

    try:
        orchestrated = run_orchestrated_job(
            "strict_original_relink",
            lambda gpu_info: _run_strict_original_relink_workload(plans, gpu_info),
            result_is_success=lambda result: (
                isinstance(result, dict) and result.get("status") == "OK"
            ),
            allow_non_commercial=allow_non_commercial,
            pass_gpu_info=True,
        )
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        try:
            studio_core.record_audit_event(
                "strict_original_relink", started_at, "FAILED", reason, False
            )
        except Exception:
            pass
        return {
            "status": "FAILED",
            "candidates": len(plans),
            "reason": reason,
        }

    if not orchestrated.get("ok"):
        state = str(orchestrated.get("state") or "PREFLIGHT_BLOCKED")
        workload_result = orchestrated.get("result")
        if state == "JOB_PARTIAL" and isinstance(workload_result, dict):
            return {
                **workload_result,
                "orchestrator_state": state,
                "telemetry_warning": orchestrated.get("telemetry_warning"),
            }
        reason = str(orchestrated.get("reason") or state)
        try:
            studio_core.record_audit_event(
                "strict_original_relink",
                started_at,
                "SKIPPED",
                reason,
                False,
                {"state": state, "orchestrator": orchestrated},
            )
        except Exception:
            pass
        return {
            "status": "BLOCKED",
            "state": state,
            "reason": reason,
            "candidates": len(plans),
            "orchestrator": orchestrated,
        }

    workload_result = orchestrated.get("result")
    if not isinstance(workload_result, dict):
        return {
            "status": "FAILED",
            "candidates": len(plans),
            "reason": "Resource Orchestrator returned an invalid workload result.",
            "orchestrator": orchestrated,
        }
    return {
        **workload_result,
        "orchestrator_state": orchestrated.get("state"),
        "telemetry_warning": orchestrated.get("telemetry_warning"),
    }


def _exit_code_for_status(status: str) -> int:
    return 0 if status in {"OK", "SKIPPED"} else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Gate 3: Strict Original-Only Relink")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="Explicitly allow the unverified local vision-model aliases for non-commercial R&D only.",
    )
    args = ap.parse_args()
    result = main(
        limit=args.limit,
        dry_run=args.dry_run,
        allow_non_commercial=args.allow_non_commercial,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(_exit_code_for_status(str(result.get("status", ""))))
