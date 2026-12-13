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
from run_3d_team import (
    _artifact_targets_for_item,
    _clear_fresh_preview_before_worker,
    _cleanup_fresh_preview,
    _load_config,
    _validate_3d_model_runtime,
    run_blender_factory_worker,
)  # noqa: E402
from tools.gpu_guard import gpu_job  # noqa: E402
from tools.legacy_audit import run_audit as run_legacy_audit  # noqa: E402
from tools.agent_model_runtime import build_3d_execution_context  # noqa: E402
from tools.resource_orchestrator import run_orchestrated_job  # noqa: E402
from tools.pbr_tools import (  # noqa: E402
    commit_3d_asset_result,
    inspect_asset_and_plan_materials,
    inspect_render_with_vision_model,
    _resolve_vision_model_route,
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

    targets = _artifact_targets_for_item(item, cfg, fresh_preview=True)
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
        _clear_fresh_preview_before_worker(item, targets, cfg)
        wres = run_blender_factory_worker(plan, targets, t3d, camera_angle="hero")
    except Exception as exc:
        _cleanup_fresh_preview(item, targets, cfg)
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

    if (
        not wres.get("ok")
        or not wres.get("rendered")
        or not wres.get("glb_exported")
        or not Path(targets["preview_png"]).is_file()
    ):
        _cleanup_fresh_preview(item, targets, cfg)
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
    verdict = str(qa.get("verdict", "REJECT")).upper()
    reason = str(qa.get("reason", ""))

    if verdict != "PASS":
        retry_targets = _artifact_targets_for_item(item, cfg, fresh_preview=True)
        try:
            _clear_fresh_preview_before_worker(item, retry_targets, cfg)
            wres2 = run_blender_factory_worker(plan, retry_targets, t3d, camera_angle="closeup")
            if (
                wres2.get("ok")
                and wres2.get("rendered")
                and wres2.get("glb_exported")
                and Path(retry_targets["preview_png"]).is_file()
            ):
                qa2 = inspect_render_with_vision_model(retry_targets["preview_png"], name)
                _cleanup_fresh_preview(item, targets, cfg)
                targets = retry_targets
                wres = wres2
                qa = qa2
                verdict = str(qa2.get("verdict", "REJECT")).upper()
                reason = str(qa2.get("reason", ""))
            else:
                _cleanup_fresh_preview(item, retry_targets, cfg)
        except Exception:
            _cleanup_fresh_preview(item, retry_targets, cfg)

    commit = commit_3d_asset_result(
        asset_id=asset_id,
        preview_path=targets["preview_png"],
        vision_verdict=verdict,
        notes=reason,
        rebuild_gallery=False,
    )
    if commit.get("ok"):
        _cleanup_fresh_preview(item, targets, cfg)

    return {
        "asset_id": asset_id,
        "name": name,
        "status": verdict if commit.get("ok") else "COMMIT_FAILED",
        "glb_exported": bool(wres.get("glb_exported")),
        "slots_wired": int(wres.get("slots_wired", 0) or 0),
        "reason": reason[:140],
        "commit_ok": bool(commit.get("ok")),
        "commit_error": commit.get("error"),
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


def _commit_prepared_preview_without_vision(
    item: dict[str, Any],
    targets: dict[str, str],
    cfg: dict[str, Any],
    *,
    has_rig: bool,
    needs_ai_paint: bool,
) -> dict[str, Any]:
    """Point the DB at a fresh render without falsely certifying Vision QA.

    The manual lock is rechecked inside an IMMEDIATE transaction. The previous
    thumbnail is deleted only after the new pointer commits.
    """
    assets_root = Path(cfg["paths"]["assets_root"]).resolve()
    thumbs_root = (assets_root / "_Thumbnails").resolve()
    safe_id = "".join(ch for ch in str(item["asset_id"])[:12] if ch.isalnum() or ch in ("_", "-"))
    preview = Path(str(targets.get("preview_png") or ""))
    try:
        resolved_preview = preview.resolve(strict=True)
    except (OSError, RuntimeError):
        return {"ok": False, "error": "INVALID_OR_MISSING_FRESH_PREVIEW"}
    if (
        not preview.is_absolute()
        or preview.parent.resolve() != thumbs_root
        or preview.is_symlink()
        or resolved_preview.parent != thumbs_root
        or not preview.name.startswith(f"bw_{safe_id}_")
        or preview.suffix.lower() != ".png"
        or not preview.is_file()
    ):
        return {"ok": False, "error": "INVALID_OR_MISSING_FRESH_PREVIEW"}

    preview_rel = preview.resolve().relative_to(assets_root).as_posix()
    old_preview_rel = ""
    conn = studio_core.get_db_connection(DB_PATH)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            """
            SELECT preview_rel, COALESCE(manual_user_locked, 0)
            FROM assets
            WHERE asset_id = ?
            """,
            (item["asset_id"],),
        ).fetchone()
        if existing is None:
            conn.rollback()
            return {"ok": False, "error": "ASSET_NOT_FOUND"}
        if int(existing[1] or 0) == 1:
            conn.rollback()
            return {"ok": False, "error": "ASSET_MANUALLY_LOCKED"}
        old_preview_rel = str(existing[0] or "")
        cursor = conn.execute(
            """
            UPDATE assets
            SET preview_rel = ?,
                has_preview = 1,
                rigged = CASE WHEN ? = 1 THEN 1 ELSE rigged END,
                relink_status = CASE WHEN ? = 1 THEN 'NEEDS_HY3D_PAINT' ELSE 'RELINK_PENDING' END,
                vision_qa_status = 'NEEDS_REAL_PREVIEW',
                qa_verified = 0,
                score = CASE WHEN COALESCE(score, 0) > 4 THEN 4 ELSE COALESCE(score, 0) END
            WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
            """,
            (
                preview_rel,
                1 if has_rig else 0,
                1 if needs_ai_paint else 0,
                item["asset_id"],
            ),
        )
        if int(cursor.rowcount) != 1:
            conn.rollback()
            return {"ok": False, "error": "ASSET_LOCKED_OR_MISSING"}
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    superseded_deleted = False
    cleanup_warning = None
    if old_preview_rel.startswith("_Thumbnails/") and old_preview_rel != preview_rel:
        try:
            old_path = (assets_root / old_preview_rel).resolve()
            if (
                old_path.parent == thumbs_root
                and old_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
                and old_path.is_file()
                and old_path != preview.resolve()
            ):
                old_path.unlink()
                superseded_deleted = True
        except (OSError, RuntimeError) as exc:
            cleanup_warning = f"{type(exc).__name__}: {exc}"[:500]

    return {
        "ok": True,
        "preview_rel": preview_rel,
        "superseded_preview_deleted": superseded_deleted,
        "cleanup_warning": cleanup_warning,
        "vision_status": "NEEDS_REAL_PREVIEW",
    }


def run_mode_repair_all(limit: int) -> dict[str, Any]:
    """Prepare fresh previews/rigs, but never mark Vision QA PASS without actual Vision QA."""
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    corrupt_audit = _load_corrupt_audit()
    paint_queue_path = PROJECT_ROOT / "logs" / "needs_hunyuan_paint_queue.json"
    # Keep previously queued work until a downstream paint worker explicitly
    # acknowledges it. A new repair-all run must never erase pending items.
    previous_queue: dict[str, dict[str, Any]] = {}
    queue_read_error = None
    if paint_queue_path.is_file():
        try:
            payload = json.loads(paint_queue_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                raise ValueError("Existing paint queue must be an object containing an items list")
            for queued in payload["items"]:
                if not isinstance(queued, dict) or not queued.get("asset_id"):
                    raise ValueError("Existing paint queue contains an invalid item; preserving original")
                previous_queue[str(queued["asset_id"])] = queued
        except (OSError, ValueError, TypeError) as exc:
            # Never replace an unreadable existing queue with an empty one.
            queue_read_error = f"{type(exc).__name__}: {exc}"[:500]
    paint_queue: dict[str, dict[str, Any]] = dict(previous_queue)

    rows = _query_assets(
        """
        SELECT asset_id, name, path, track, score, rigged, relink_status, vision_qa_status, preview_rel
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
    prepared_cnt = 0
    preserved_cnt = 0
    rigged_cnt = 0
    glb_cnt = 0
    failed_cnt = 0
    total = len(rows)
    print(
        f"[FACTORY:repair-all] Preparing {total} active 3D assets; "
        "Vision QA remains pending until a separate visual verification pass.",
        flush=True,
    )

    for idx, item in enumerate(rows, 1):
        aid = item["asset_id"]
        targets = _artifact_targets_for_item(item, cfg, fresh_preview=True)
        plan = inspect_asset_and_plan_materials(item["path"], item["name"])
        if not plan.get("model_file") or not Path(str(plan.get("model_file"))).is_file():
            failed_cnt += 1
            _cleanup_fresh_preview(item, targets, cfg)
            continue
        if item["track"] == "3D_CHARACTER" and not item.get("rigged"):
            plan["auto_rig_character"] = True

        try:
            _clear_fresh_preview_before_worker(item, targets, cfg)
            wres = run_blender_factory_worker(plan, targets, t3d, camera_angle="hero")
        except Exception as exc:
            failed_cnt += 1
            _cleanup_fresh_preview(item, targets, cfg)
            print(
                f"[FACTORY:repair-all] Blender failed for {aid}: {type(exc).__name__}: {exc}",
                flush=True,
            )
            continue

        if not wres.get("ok") or not wres.get("rendered") or not wres.get("glb_exported"):
            failed_cnt += 1
            _cleanup_fresh_preview(item, targets, cfg)
            continue

        has_rig = bool(wres.get("has_armature") or wres.get("auto_rigged"))
        needs_ai_paint = bool(wres.get("needs_ai_paint"))
        commit = _commit_prepared_preview_without_vision(
            item,
            targets,
            cfg,
            has_rig=has_rig,
            needs_ai_paint=needs_ai_paint,
        )
        if not commit.get("ok"):
            failed_cnt += 1
            # Keep the fresh preview when a concurrent manual lock blocks the commit;
            # it is an uncommitted artifact for manual inspection, not the library preview.
            if commit.get("error") not in {"ASSET_MANUALLY_LOCKED", "ASSET_LOCKED_OR_MISSING"}:
                _cleanup_fresh_preview(item, targets, cfg)
            continue

        prepared_cnt += 1
        if int(wres.get("slots_preserved", 0) or 0) > 0:
            preserved_cnt += 1
        if has_rig:
            rigged_cnt += 1
        if wres.get("glb_exported"):
            glb_cnt += 1
        if needs_ai_paint:
            paint_queue[aid] = {
                "asset_id": aid,
                "name": item["name"],
                "track": item["track"],
                "path": item["path"],
                "model_file": plan.get("model_file"),
                "preview_png": targets["preview_png"],
                "preview_rel": commit["preview_rel"],
                "glb": targets["out_glb"],
                "queue_state": "pending",
                "queued_at": datetime.now(timezone.utc).isoformat(),
            }

        if idx % 20 == 0 or idx == total:
            elapsed = round(time.time() - t0, 1)
            print(
                f"[FACTORY:repair-all] {idx}/{total} ({elapsed}s) | "
                f"PREPARED={prepared_cnt} PRESERVED={preserved_cnt} RIGGED={rigged_cnt} "
                f"GLB={glb_cnt} AI_PAINT_Q={len(paint_queue)} FAIL={failed_cnt}",
                flush=True,
            )

    queue_write_error = queue_read_error
    tmp_queue: Path | None = None
    try:
        if queue_read_error:
            raise OSError("Existing paint queue could not be read; preserved original file")
        paint_queue_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_queue = paint_queue_path.with_suffix(paint_queue_path.suffix + ".tmp")
        tmp_queue.write_text(
            json.dumps({
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "count": len(paint_queue),
                "items": list(paint_queue.values()),
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_queue.replace(paint_queue_path)
    except OSError as exc:
        if tmp_queue is not None:
            try:
                tmp_queue.unlink(missing_ok=True)
            except OSError:
                pass
        queue_write_error = f"{type(exc).__name__}: {exc}"[:500]
    summary = {
        "mode": "repair-all",
        "processed": total,
        "prepared": prepared_cnt,
        "awaiting_vision_qa": prepared_cnt,
        "preserved_artist_materials": preserved_cnt,
        "rigged_confirmed_or_added": rigged_cnt,
        "glb_exported": glb_cnt,
        "needs_hunyuan_paint": sum(1 for x in paint_queue.values() if x.get("queue_state", "pending") == "pending"),
        "new_paint_queue_items": len(paint_queue) - len(previous_queue),
        "paint_queue_file": str(paint_queue_path),
        "paint_queue_write_error": queue_write_error,
        "failed": failed_cnt,
        "elapsed_sec": round(time.time() - t0, 1),
        "vision_qa_policy": "NOT_RUN_BY_REPAIR_ALL",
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

    upgraded_summary = {"attempted": 0, "passed": 0, "rejected": 0, "corrupt": 0, "failed": 0}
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
            "failed": res["failed"],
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
    failed = 0
    errors: list[dict[str, str]] = []
    glb_count = 0
    total = len(rows)
    print(f"[FACTORY:{mode_name}] Starting batch of {total} assets...", flush=True)

    for idx, item in enumerate(rows, 1):
        try:
            res = _process_3d_asset(item, cfg, t3d, corrupt_audit)
        except Exception as exc:
            failed += 1
            st = "JOB_ERROR"
            errors.append({
                "asset_id": str(item.get("asset_id") or ""),
                "name": str(item.get("name") or ""),
                "error": f"{type(exc).__name__}: {exc}"[:500],
            })
            res = {"status": st}
        st = res.get("status", "")
        if st == "PASS":
            passed += 1
        elif st == "CORRUPT" or st == "SKIPPED_KNOWN_CORRUPT":
            corrupt += 1
        elif st in {"JOB_ERROR", "COMMIT_FAILED"}:
            if st == "COMMIT_FAILED":
                failed += 1
                errors.append({"asset_id": str(item.get("asset_id") or ""), "name": str(item.get("name") or ""), "error": str(res.get("commit_error") or "COMMIT_FAILED")[:500]})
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
        "failed": failed,
        "errors": errors[:100],
        "glb_exported": glb_count,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return summary


def _batch_result_is_success(result: Any) -> bool:
    """Only report a completed batch when its structured summary has no failures."""
    if not isinstance(result, dict):
        return False
    summary = result.get("summary", result)
    if not isinstance(summary, dict):
        return False
    if summary.get("paint_queue_write_error"):
        return False
    try:
        failed = int(summary.get("failed", 0) or 0)
        upgrade = summary.get("upgrade_pass")
        if isinstance(upgrade, dict):
            failed += int(upgrade.get("failed", 0) or 0)
        return failed == 0
    except (TypeError, ValueError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Batch Studio Factory Runner (Tasks 2 & 3)")
    parser.add_argument(
        "--mode",
        choices=["defects", "near4", "unify5", "rescued", "repair-all", "legacy-audit", "triage-low"],
        required=True,
    )
    parser.add_argument("--limit", type=int, default=500, help="Max assets to process in this run (1..5000)")
    parser.add_argument("--no-upgrade", action="store_true", help="For triage-low: audit only without running Blender")
    parser.add_argument("--apply", action="store_true", help="For legacy-audit: persist findings & queue")
    parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="Explicitly allow configured local models for non-commercial R&D only.",
    )
    args = parser.parse_args()
    if args.limit < 1 or args.limit > 5000:
        parser.error("--limit must be between 1 and 5000")

    # These modes do not launch Blender or invoke the configured Vision model.
    # Keep their read/audit behavior outside the GPU workload profile.
    if args.mode == "legacy-audit":
        result = run_legacy_audit(
            apply=args.apply,
            limit=args.limit if args.limit and args.limit < 5000 else None,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str), flush=True)
        return 0

    if args.mode == "triage-low" and args.no_upgrade:
        result = run_mode_triage_low(args.limit, upgrade_3d=False)
        print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)
        return 0

    cfg = _load_config()
    vision_active = args.mode != "repair-all"
    vision_route = (
        _resolve_vision_model_route(cfg.get("team_3d_settings", {}))
        if vision_active
        else None
    )
    execution_context = build_3d_execution_context(
        cfg,
        vision_route=vision_route,
        vision_active=vision_active,
    )
    execution_context.update({
        "workload": "batch_studio_factory",
        "mode": args.mode,
        "limit": args.limit,
        "vision_qa_active": vision_active,
        "repair_all_policy": (
            "PREPARE_ONLY_NEEDS_REAL_PREVIEW" if args.mode == "repair-all" else None
        ),
        "non_commercial_opt_in": args.allow_non_commercial,
    })

    def _execute_batch() -> dict[str, Any]:
        # Resource Orchestrator has already completed admission. This workload
        # owns the one shared GPU guard for its complete serial batch; the
        # per-worker helper registers each Blender child in its own nested,
        # re-entrant scope.
        with gpu_job(owner=f"batch_studio_factory:{args.mode}", uses_comfyui=False):
            model_validation = _validate_3d_model_runtime(
                cfg,
                station=None,
                execution_context=execution_context,
            )
            if args.mode == "defects":
                result = run_mode_defects(args.limit)
            elif args.mode == "near4":
                result = run_mode_near4(args.limit)
            elif args.mode == "unify5":
                result = run_mode_unify5(args.limit)
            elif args.mode == "rescued":
                result = run_mode_rescued(args.limit)
            elif args.mode == "repair-all":
                result = run_mode_repair_all(args.limit)
            elif args.mode == "triage-low":
                result = run_mode_triage_low(args.limit, upgrade_3d=True)
            else:
                raise ValueError(f"Unsupported Blender factory mode: {args.mode}")

        return {
            "mode": args.mode,
            "summary": result,
            "model_validation": model_validation,
        }

    try:
        orchestrated = run_orchestrated_job(
            "blender_studio_factory",
            _execute_batch,
            allow_non_commercial=args.allow_non_commercial,
            manage_gpu_guard=False,
            execution_context=execution_context,
            result_is_success=_batch_result_is_success,
        )
    except Exception as exc:
        print(
            json.dumps({
                "ok": False,
                "state": "JOB_FAILED",
                "mode": args.mode,
                "error": f"{type(exc).__name__}: {exc}",
            }, ensure_ascii=False),
            file=sys.stderr,
            flush=True,
        )
        return 1

    if not orchestrated.get("ok"):
        print(json.dumps(orchestrated, indent=2, ensure_ascii=False), flush=True)
        return 2

    print(json.dumps(orchestrated.get("result"), indent=2, ensure_ascii=False), flush=True)
    return 0



if __name__ == "__main__":
    raise SystemExit(main())
