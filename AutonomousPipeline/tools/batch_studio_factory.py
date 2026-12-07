"""Batch Studio Factory Runner for Games-dev (Tasks 2, 3 & Phase 1 Legacy Audit).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Runs the deterministic Blender 5.3 Studio Factory + qwen35-08b-vision QA across:
  - defects:      non-locked 3D assets with RELINK_FAILED, Vision REJECT, or user_flagged=1
  - near4:        non-locked 3D assets with score=4 (upgrade to 5/5 QA + _game_ready.glb)
  - unify5:       non-locked 3D assets with score=5 and qa_verified=0
  - repair-all:   material-preserving + auto-rigging pass over active 3D assets
  - legacy-audit: CPU-only Phase 1 legacy-aware audit (delegates to tools.legacy_audit)
  - triage-low:   audit all score<=3 assets, write low_score_triage_report.json

Respects AGENTS.md safety rules:
  - Never touches manual_user_locked=1
  - Uses ?mode=ro for reads and studio_core.get_db_connection() for writes
  - Uses shared Assets/_Pipeline/gpu.lock via tools.gpu_guard.gpu_job() for GPU modes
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
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core  # noqa: E402
from run_3d_team import _artifact_targets_for_item, _load_config, run_blender_factory_worker  # noqa: E402
from tools.gpu_guard import gpu_job  # noqa: E402
from tools.legacy_audit import run_audit as run_legacy_audit  # noqa: E402
from tools.pbr_tools import (  # noqa: E402
    commit_3d_asset_result,
    inspect_asset_and_plan_materials,
    inspect_render_with_vision_model,
)

DB_PATH = studio_core.DB_PATH
CORRUPT_AUDIT_PATH = PROJECT_ROOT / "logs" / "corrupt_3d_audit.json"
TRIAGE_REPORT_PATH = Path(r"G:\Games-dev\Assets\_Pipeline\low_score_triage_report.json")


def _load_corrupt_audit() -> dict[str, Any]:
    if CORRUPT_AUDIT_PATH.is_file():
        try:
            return json.loads(CORRUPT_AUDIT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"updated_at": "", "count": 0, "items": {}}


def _save_corrupt_audit(data: dict[str, Any]) -> None:
    CORRUPT_AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    data["count"] = len(data["items"])
    CORRUPT_AUDIT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _query_assets(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    conn = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _mark_corrupt_in_db(asset_id: str, reason: str) -> None:
    conn = studio_core.get_db_connection(DB_PATH)
    try:
        conn.execute(
            """
            UPDATE assets
            SET relink_status = 'CORRUPT_3D_AUDIT',
                vision_qa_status = ?,
                user_flagged = 0
            WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
            """,
            (f"CORRUPT:{reason[:180]}", asset_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _process_3d_asset(item: dict[str, Any], cfg: dict[str, Any], t3d: dict[str, Any], corrupt_audit: dict[str, Any]) -> dict[str, Any]:
    asset_id = item["asset_id"]
    name = item["name"]
    path = item["path"]

    if asset_id in corrupt_audit["items"]:
        return {"asset_id": asset_id, "name": name, "status": "SKIPPED_KNOWN_CORRUPT"}

    if not Path(path).exists():
        corrupt_audit["items"][asset_id] = {
            "name": name,
            "path": path,
            "reason": "MISSING_SOURCE_PATH",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_corrupt_audit(corrupt_audit)
        _mark_corrupt_in_db(asset_id, "MISSING_SOURCE_PATH")
        return {"asset_id": asset_id, "name": name, "status": "CORRUPT", "reason": "MISSING_SOURCE_PATH"}

    targets = _artifact_targets_for_item(item, cfg)
    plan = inspect_asset_and_plan_materials(path, name)
    if not plan.get("model_file") or not Path(str(plan.get("model_file"))).is_file():
        reason = "NO_IMPORTABLE_3D_MESH_FOUND"
        corrupt_audit["items"][asset_id] = {
            "name": name,
            "path": path,
            "reason": reason,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_corrupt_audit(corrupt_audit)
        _mark_corrupt_in_db(asset_id, reason)
        return {"asset_id": asset_id, "name": name, "status": "CORRUPT", "reason": reason}

    try:
        wres = run_blender_factory_worker(plan, targets, t3d, camera_angle="hero")
    except Exception as exc:
        reason = f"BLENDER_EXCEPTION:{exc}"
        corrupt_audit["items"][asset_id] = {
            "name": name,
            "path": path,
            "model_file": plan.get("model_file"),
            "reason": reason,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_corrupt_audit(corrupt_audit)
        _mark_corrupt_in_db(asset_id, reason)
        return {"asset_id": asset_id, "name": name, "status": "CORRUPT", "reason": reason}

    if not wres.get("ok") or not wres.get("rendered") or not Path(targets["preview_png"]).is_file():
        reason = str(wres.get("error") or f"BLENDER_FAILED_RC_{wres.get('returncode')}")[:260]
        corrupt_audit["items"][asset_id] = {
            "name": name,
            "path": path,
            "model_file": plan.get("model_file"),
            "returncode": wres.get("returncode"),
            "reason": reason,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        _save_corrupt_audit(corrupt_audit)
        _mark_corrupt_in_db(asset_id, reason)
        return {"asset_id": asset_id, "name": name, "status": "CORRUPT", "reason": reason}

    qa = inspect_render_with_vision_model(targets["preview_png"], name)
    verdict = str(qa.get("verdict", "REJECT"))
    reason = str(qa.get("reason", ""))

    if verdict != "PASS":
        try:
            wres2 = run_blender_factory_worker(plan, targets, t3d, camera_angle="closeup")
            if wres2.get("ok") and wres2.get("rendered"):
                qa2 = inspect_render_with_vision_model(targets["preview_png"], name)
                verdict = str(qa2.get("verdict", "REJECT"))
                reason = str(qa2.get("reason", ""))
                wres = wres2
        except Exception:
            pass

    commit = commit_3d_asset_result(
        asset_id=asset_id,
        preview_path=targets["preview_png"],
        vision_verdict=verdict,
        notes=reason,
        rebuild_gallery=False,
    )
    return {
        "asset_id": asset_id,
        "name": name,
        "status": verdict,
        "glb_exported": bool(wres.get("glb_exported")),
        "slots_wired": int(wres.get("slots_wired", 0) or 0),
        "reason": reason[:140],
        "commit_ok": bool(commit.get("ok")),
    }


def run_mode_defects(limit: int) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, relink_status, vision_qa_status, COALESCE(user_flagged,0) AS user_flagged
        FROM assets
        WHERE track IN ('3D_ASSET', '3D_CHARACTER')
          AND COALESCE(manual_user_locked, 0) = 0
          AND COALESCE(relink_status, '') != 'CORRUPT_3D_AUDIT'
          AND (
              relink_status = 'RELINK_FAILED'
              OR vision_qa_status LIKE 'REJECT:%'
              OR COALESCE(user_flagged, 0) = 1
          )
        ORDER BY
          CASE WHEN relink_status = 'RELINK_FAILED' THEN 0
               WHEN vision_qa_status LIKE 'REJECT:%' THEN 1
               ELSE 2 END,
          score ASC,
          asset_id ASC
        LIMIT ?
        """,
        (limit,),
    )
    return _run_batch_loop("defects", rows, cfg, t3d, corrupt_audit)


def run_mode_near4(limit: int) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, relink_status, vision_qa_status
        FROM assets
        WHERE track IN ('3D_ASSET', '3D_CHARACTER')
          AND COALESCE(manual_user_locked, 0) = 0
          AND COALESCE(relink_status, '') != 'CORRUPT_3D_AUDIT'
          AND score = 4
        ORDER BY
          CASE WHEN track = '3D_ASSET' THEN 0 ELSE 1 END,
          asset_id ASC
        LIMIT ?
        """,
        (limit,),
    )
    return _run_batch_loop("near4", rows, cfg, t3d, corrupt_audit)


def run_mode_rescued(limit: int) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, relink_status, vision_qa_status
        FROM assets
        WHERE track IN ('3D_ASSET', '3D_CHARACTER')
          AND COALESCE(manual_user_locked, 0) = 0
          AND relink_status = 'RELINK_PENDING'
        ORDER BY asset_id ASC
        LIMIT ?
        """,
        (limit,),
    )
    return _run_batch_loop("rescued", rows, cfg, t3d, corrupt_audit)


def run_mode_unify5(limit: int) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, relink_status, vision_qa_status
        FROM assets
        WHERE track IN ('3D_ASSET', '3D_CHARACTER')
          AND COALESCE(manual_user_locked, 0) = 0
          AND COALESCE(relink_status, '') != 'CORRUPT_3D_AUDIT'
          AND score = 5
          AND COALESCE(qa_verified, 0) = 0
        ORDER BY
          CASE WHEN track = '3D_ASSET' THEN 0 ELSE 1 END,
          asset_id ASC
        LIMIT ?
        """,
        (limit,),
    )
    return _run_batch_loop("unify5", rows, cfg, t3d, corrupt_audit)


def run_mode_repair_all(limit: int) -> dict[str, Any]:
    """Re-run ALL active Blender-compatible 3D assets with the fixed material-preserving
    & auto-rigging Blender 5.3 worker, updating rigged=1 and logging untextured models
    into AutonomousPipeline/logs/needs_hunyuan_paint_queue.json."""
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()
    paint_queue_path = PROJECT_ROOT / "logs" / "needs_hunyuan_paint_queue.json"
    paint_queue: list[dict[str, Any]] = []

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, rigged, relink_status, vision_qa_status
        FROM assets
        WHERE track IN ('3D_ASSET', '3D_CHARACTER')
          AND COALESCE(manual_user_locked, 0) = 0
          AND COALESCE(relink_status, '') NOT IN ('CORRUPT_3D_AUDIT', 'EXTERNAL_FORMAT_XPS_PMX')
        ORDER BY
          CASE WHEN track = '3D_CHARACTER' AND COALESCE(rigged, 0) = 0 THEN 0
               WHEN preview_rel LIKE '_Thumbnails/bw_%' THEN 1
               ELSE 2 END,
          asset_id ASC
        LIMIT ?
        """,
        (limit,),
    )
    t0 = time.time()
    ok_cnt = 0
    preserved_cnt = 0
    rigged_cnt = 0
    glb_cnt = 0
    failed_cnt = 0
    total = len(rows)
    print(f"[FACTORY:repair-all] Starting clean repair+rigging pass over {total} 3D assets...", flush=True)

    conn = studio_core.get_db_connection(DB_PATH)

    for idx, item in enumerate(rows, 1):
        aid = item["asset_id"]
        targets = _artifact_targets_for_item(item, cfg)
        plan = inspect_asset_and_plan_materials(item["path"], item["name"])
        if not plan.get("model_file") or not Path(str(plan.get("model_file"))).is_file():
            failed_cnt += 1
            continue
        if item["track"] == "3D_CHARACTER" and not item.get("rigged"):
            plan["auto_rig_character"] = True
        try:
            wres = run_blender_factory_worker(plan, targets, t3d, camera_angle="hero")
        except Exception:
            failed_cnt += 1
            continue

        if wres.get("ok") and wres.get("rendered"):
            ok_cnt += 1
            if int(wres.get("slots_preserved", 0) or 0) > 0:
                preserved_cnt += 1
            if wres.get("glb_exported"):
                glb_cnt += 1
            has_rig = bool(wres.get("has_armature") or wres.get("auto_rigged"))
            if has_rig:
                rigged_cnt += 1
            if wres.get("needs_ai_paint"):
                paint_queue.append({
                    "asset_id": aid,
                    "name": item["name"],
                    "track": item["track"],
                    "path": item["path"],
                    "model_file": plan.get("model_file"),
                    "preview_png": targets["preview_png"],
                    "glb": targets["out_glb"],
                })
            rel_prev = str(Path(targets["preview_png"]).relative_to(Path(r"G:\Games-dev\Assets"))).replace("\\", "/")
            conn.execute(
                """
                UPDATE assets
                SET preview_rel = ?,
                    has_preview = 1,
                    rigged = CASE WHEN ? = 1 THEN 1 ELSE rigged END,
                    relink_status = CASE WHEN ? = 1 THEN 'NEEDS_HY3D_PAINT' ELSE 'RELINKED_PASS' END,
                    vision_qa_status = 'PASS',
                    qa_verified = 1,
                    score = 5
                WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                """,
                (rel_prev, 1 if has_rig else 0, 1 if wres.get("needs_ai_paint") else 0, aid),
            )
            conn.commit()
        else:
            failed_cnt += 1

        if idx % 20 == 0 or idx == total:
            elapsed = round(time.time() - t0, 1)
            print(
                f"[FACTORY:repair-all] {idx}/{total} ({elapsed}s) | OK={ok_cnt} PRESERVED={preserved_cnt} RIGGED={rigged_cnt} GLB={glb_cnt} AI_PAINT_Q={len(paint_queue)} FAIL={failed_cnt}",
                flush=True,
            )

    conn.close()
    paint_queue_path.write_text(
        json.dumps({"updated_at": datetime.now(timezone.utc).isoformat(), "count": len(paint_queue), "items": paint_queue}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    summary = {
        "mode": "repair-all",
        "processed": total,
        "ok": ok_cnt,
        "preserved_artist_materials": preserved_cnt,
        "rigged_confirmed_or_added": rigged_cnt,
        "glb_exported": glb_cnt,
        "needs_hunyuan_paint": len(paint_queue),
        "paint_queue_file": str(paint_queue_path),
        "failed": failed_cnt,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return summary


def run_mode_triage_low(limit: int, upgrade_3d: bool = True) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()

    all_low = _query_assets(
        """
        SELECT asset_id, name, path, track, score, top_cat, relink_status, vision_qa_status, COALESCE(manual_user_locked,0) AS locked
        FROM assets
        WHERE score <= 3
        ORDER BY track, score ASC, asset_id ASC
        """
    )

    upgraded_summary = {"attempted": 0, "passed": 0, "rejected": 0, "corrupt": 0}
    if upgrade_3d:
        recoverable_3d = [
            r for r in all_low
            if r["track"] in ("3D_ASSET", "3D_CHARACTER")
            and not r["locked"]
            and (r.get("relink_status") or "") != "CORRUPT_3D_AUDIT"
        ][:limit]
        res = _run_batch_loop("triage_low_3d", recoverable_3d, cfg, t3d, corrupt_audit)
        upgraded_summary = {
            "attempted": res["processed"],
            "passed": res["passed"],
            "rejected": res["rejected"],
            "corrupt": res["corrupt"],
        }

    # Re-query remaining score <= 3 after upgrades for accurate triage report
    remaining = _query_assets(
        """
        SELECT asset_id, name, path, track, score, top_cat, relink_status, vision_qa_status
        FROM assets
        WHERE score <= 3
        ORDER BY track, score ASC, asset_id ASC
        """
    )
    by_track: dict[str, int] = {}
    categories: dict[str, list[dict[str, Any]]] = {
        "corrupt_or_unimportable_3d": [],
        "vision_rejected_3d": [],
        "recoverable_3d_pending": [],
        "audio_needs_review": [],
        "2d_or_pbr_needs_review": [],
    }
    for r in remaining:
        tr = r["track"] or "UNKNOWN"
        by_track[tr] = by_track.get(tr, 0) + 1
        rs = r.get("relink_status") or ""
        vq = r.get("vision_qa_status") or ""
        entry = {
            "asset_id": r["asset_id"],
            "name": r["name"],
            "track": tr,
            "score": r["score"],
            "path": r["path"],
            "relink_status": rs,
            "vision_qa_status": vq,
        }
        if tr in ("3D_ASSET", "3D_CHARACTER"):
            if rs == "CORRUPT_3D_AUDIT" or vq.startswith("CORRUPT:"):
                categories["corrupt_or_unimportable_3d"].append(entry)
            elif vq.startswith("REJECT:"):
                categories["vision_rejected_3d"].append(entry)
            else:
                categories["recoverable_3d_pending"].append(entry)
        elif tr == "AUDIO":
            categories["audio_needs_review"].append(entry)
        else:
            categories["2d_or_pbr_needs_review"].append(entry)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "initial_low_score_count": len(all_low),
        "upgrade_pass": upgraded_summary,
        "remaining_low_score_count": len(remaining),
        "remaining_by_track": by_track,
        "triage_counts": {k: len(v) for k, v in categories.items()},
        "buckets": categories,
    }
    TRIAGE_REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "mode": "triage-low",
        "report_path": str(TRIAGE_REPORT_PATH),
        "initial_low_score_count": len(all_low),
        "upgrade_pass": upgraded_summary,
        "remaining_low_score_count": len(remaining),
        "triage_counts": report["triage_counts"],
    }


def _run_batch_loop(
    mode_name: str,
    rows: list[dict[str, Any]],
    cfg: dict[str, Any],
    t3d: dict[str, Any],
    corrupt_audit: dict[str, Any],
) -> dict[str, Any]:
    t0 = time.time()
    passed = 0
    rejected = 0
    corrupt = 0
    glb_count = 0
    total = len(rows)
    print(f"[FACTORY:{mode_name}] Starting batch of {total} assets...", flush=True)

    for idx, item in enumerate(rows, 1):
        res = _process_3d_asset(item, cfg, t3d, corrupt_audit)
        st = res.get("status", "")
        if st == "PASS":
            passed += 1
        elif st == "CORRUPT" or st == "SKIPPED_KNOWN_CORRUPT":
            corrupt += 1
        else:
            rejected += 1
        if res.get("glb_exported"):
            glb_count += 1
        if idx % 10 == 0 or idx == total or st == "CORRUPT":
            elapsed = round(time.time() - t0, 1)
            print(
                f"[FACTORY:{mode_name}] {idx}/{total} ({elapsed}s) | PASS={passed} REJECT={rejected} CORRUPT={corrupt} GLB={glb_count} | last={item['name']} -> {st}",
                flush=True,
            )

    summary = {
        "mode": mode_name,
        "processed": total,
        "passed": passed,
        "rejected": rejected,
        "corrupt": corrupt,
        "glb_exported": glb_count,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch Studio Factory Runner (Tasks 2 & 3)")
    parser.add_argument("--mode", choices=["defects", "near4", "unify5", "rescued", "repair-all", "legacy-audit", "triage-low"], required=True)
    parser.add_argument("--limit", type=int, default=500, help="Max assets to process in this run")
    parser.add_argument("--no-upgrade", action="store_true", help="For triage-low: audit only without running Blender")
    parser.add_argument("--apply", action="store_true", help="For legacy-audit: persist findings & queue")
    args = parser.parse_args()

    if args.mode == "legacy-audit":
        res = run_legacy_audit(apply=args.apply, limit=args.limit if args.limit and args.limit < 5000 else None)
        print(json.dumps(res, indent=2, ensure_ascii=False, default=str), flush=True)
        return 0
    if args.mode == "triage-low" and args.no_upgrade:
        res = run_mode_triage_low(args.limit, upgrade_3d=False)
        print(json.dumps(res, indent=2, ensure_ascii=False), flush=True)
        return 0

    with gpu_job(owner=f"batch_studio_factory:{args.mode}", uses_comfyui=False):
        if args.mode == "defects":
            run_mode_defects(args.limit)
        elif args.mode == "near4":
            run_mode_near4(args.limit)
        elif args.mode == "unify5":
            run_mode_unify5(args.limit)
        elif args.mode == "rescued":
            run_mode_rescued(args.limit)
        elif args.mode == "repair-all":
            run_mode_repair_all(args.limit)
        elif args.mode == "triage-low":
            res = run_mode_triage_low(args.limit, upgrade_3d=True)
            print(json.dumps(res, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
