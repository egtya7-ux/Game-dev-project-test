"""Phase 2 Safe Reprocess Queue Worker for Games-dev Studio.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Executes `reprocess_queue` safely with:
  1. Strict per-asset stage ordering via `legacy_audit.order_asset_actions()`:
       Rig verification/repair -> Topology cleanup & UV -> Materials/Hunyuan Paint -> Preview/QA
  2. Explicit stage-gating: never executes a downstream stage for an `asset_id` while
     any earlier-stage task for that asset is still `queued`, `in_progress`, or `failed`.
  3. Per-asset mutex (`_ASSET_LOCKS`) + transactional `in_progress` claim so the same
     asset can never be processed concurrently.
  4. Crash recovery (`recover_interrupted_jobs`): resets stale `in_progress` rows back to
     `queued` on startup so no tasks are lost across restarts.
  5. Bounded retries (`max_retries`) recorded in additive `reprocess_queue_runs` table;
     failed tasks are NEVER marked `completed`.
  6. Strict `manual_user_locked=1` protection (marked `skipped_locked`, never executed).
  7. Shared GPU isolation via `gpu_guard.gpu_job()` (`Assets/_Pipeline/gpu.lock`), with
     `uses_comfyui=True` ONLY for `hunyuan_paint`.
  8. Strictly `?mode=ro` reads and `studio_core.get_db_connection()` transactional writes.

Usage:
    python reprocess_queue_worker.py --dry-run --limit 20
    python reprocess_queue_worker.py --limit 5 [--asset-id <id>]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core  # noqa: E402
from tools.gpu_guard import GpuBusyError, GpuUnhealthyError  # noqa: E402
from tools.resource_orchestrator import run_orchestrated_job  # noqa: E402
from tools.legacy_audit import (  # noqa: E402
    ACTION_STAGE_ORDER,
    ensure_audit_schema,
    open_ro,
    order_asset_actions,
)

DB_PATH = studio_core.DB_PATH
GPU_ACTIONS = {
    "professional_rerig",
    "verify_rig_in_original_then_rerun",
    "restore_from_original_rerun",
    "factory_rerun_cleanup",
    "factory_rerun_uv_unwrap",
    "factory_rerun_relink_textures",
    "hunyuan_paint",
    "factory_rerun",
    "regenerate_preview",
}
DEFERRAL_STATUSES = frozenset({
    "deferred",
    "unsupported_format",
    "optional_tool_unavailable",
    "not_economically_viable",
    "needs_manual_review",
})


class ResourcePreflightDeferredError(RuntimeError):
    """Temporary resource/approval gate: keep the queue task queued without a retry."""


class _ExecutorResultFailure(RuntimeError):
    """Carry a structured executor failure through orchestrator exception telemetry."""

    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result
        message = str(result.get("error") or "EXECUTOR_RETURNED_NOT_OK")
        super().__init__(message)


_ASSET_LOCKS_GUARD = threading.Lock()
_ASSET_LOCKS: dict[str, threading.Lock] = {}


def _get_asset_lock(asset_id: str) -> threading.Lock:
    with _ASSET_LOCKS_GUARD:
        lk = _ASSET_LOCKS.get(asset_id)
        if lk is None:
            lk = threading.Lock()
            _ASSET_LOCKS[asset_id] = lk
        return lk


def ensure_worker_schema(conn: sqlite3.Connection) -> None:
    """Additive execution-log table; never modifies existing `reprocess_queue` columns."""
    ensure_audit_schema(conn)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS reprocess_queue_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            worker_run_id TEXT NOT NULL,
            asset_id TEXT NOT NULL,
            action TEXT NOT NULL,
            attempt INTEGER NOT NULL,
            status TEXT NOT NULL,
            error TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rq_runs_asset_action ON reprocess_queue_runs(asset_id, action);
        """
    )


def recover_interrupted_jobs(db_path: Path = DB_PATH) -> int:
    """Reset any `in_progress` queue rows left by a crashed/stopped worker back to `queued`."""
    conn = studio_core.get_db_connection(db_path)
    try:
        ensure_worker_schema(conn)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("BEGIN")
        n = conn.execute(
            "UPDATE reprocess_queue SET status = 'queued', updated_at = ? WHERE status = 'in_progress'",
            (now,),
        ).rowcount
        conn.execute("COMMIT")
        return int(n)
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def select_next_eligible_tasks(
    db_path: Path = DB_PATH,
    *,
    limit: int = 10,
    asset_id: str | None = None,
) -> list[dict[str, Any]]:
    """Select at most ONE next stage-ready queued task per asset, ordered by `legacy_audit.order_asset_actions()`.

    Enforces strict stage gating:
      - If an asset has an earlier-stage task that is `in_progress` or `failed`, NO downstream
        task for that asset is returned.
      - If an asset has multiple `queued` tasks, ONLY the earliest stage task is returned.
      - Locked assets (`manual_user_locked=1`) are excluded.
    """
    ro = open_ro(db_path)
    try:
        sql = """
            SELECT q.asset_id, q.action, q.priority, q.reason, q.status,
                   a.name, a.track, a.path, COALESCE(a.manual_user_locked, 0) AS locked
            FROM reprocess_queue q
            LEFT JOIN assets a ON a.asset_id = q.asset_id
            WHERE q.status IN (
                'queued', 'in_progress', 'failed', 'needs_manual_review',
                'deferred', 'unsupported_format', 'optional_tool_unavailable', 'not_economically_viable'
            )
        """
        params: tuple[Any, ...] = ()
        if asset_id:
            sql += " AND q.asset_id = ?"
            params = (asset_id,)
        rows = [dict(r) for r in ro.execute(sql, params).fetchall()]
    finally:
        ro.close()

    by_asset: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_asset.setdefault(r["asset_id"], []).append(r)

    eligible: list[dict[str, Any]] = []
    for aid, tasks in by_asset.items():
        if any(t["locked"] for t in tasks):
            continue
        ordered_names = order_asset_actions([t["action"] for t in tasks])
        by_action = {t["action"]: t for t in tasks}
        # Walk strictly in stage order: the first non-completed task governs eligibility
        first_action = ordered_names[0]
        first_task = by_action[first_action]
        if first_task["status"] != "queued":
            # Earlier stage is still in_progress or failed -> block all downstream stages!
            continue
        first_task["stage_rank"] = ACTION_STAGE_ORDER.get(first_action, 99)
        eligible.append(first_task)

    eligible.sort(key=lambda t: (t["stage_rank"], int(t["priority"] or 99), t["asset_id"]))
    return eligible[: max(1, int(limit))]


def _count_attempts(db_path: Path, asset_id: str, action: str) -> int:
    ro = open_ro(db_path)
    try:
        tbl = ro.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reprocess_queue_runs'").fetchone()
        if not tbl:
            return 0
        return int(
            ro.execute(
                "SELECT COUNT(*) FROM reprocess_queue_runs WHERE asset_id = ? AND action = ?",
                (asset_id, action),
            ).fetchone()[0]
        )
    finally:
        ro.close()


def _default_executor(
    task: dict[str, Any],
    *,
    gpu_info: dict[str, Any] | None = None,
    use_gpu_guard: bool = True,
) -> dict[str, Any]:
    """Dispatch one queue task, optionally reusing the orchestrator's child-aware GPU guard."""
    action = task["action"]
    aid = task["asset_id"]
    path = task.get("path") or ""
    name = task.get("name") or aid

    if action == "hunyuan_paint":
        from tools.comfyui_hunyuan_paint import submit_paint_job

        src = Path(path)
        folder = src.parent if src.is_file() else src
        cands = sorted(folder.rglob("*_game_ready.glb")) + sorted(folder.rglob("*.obj")) if folder.is_dir() else []
        if not cands:
            return {"ok": False, "error": "NO_MESH_FOR_HY3D_PAINT"}
        thumbs = sorted((PIPE_DIR.parent / "_Thumbnails").glob(f"*{aid[:10]}*.png"))
        if not thumbs:
            return {"ok": False, "error": "NO_REFERENCE_PREVIEW_FOR_HY3D_PAINT"}
        return submit_paint_job(str(cands[0]), str(thumbs[0]), f"{aid[:16]}_hy3d")

    if action in (
        "professional_rerig",
        "verify_rig_in_original_then_rerun",
        "restore_from_original_rerun",
        "factory_rerun_cleanup",
        "factory_rerun_uv_unwrap",
        "factory_rerun_relink_textures",
        "factory_rerun",
        "regenerate_preview",
    ):
        from run_3d_team import _artifact_targets_for_item, _load_config, run_blender_factory_worker
        from tools.pbr_tools import inspect_asset_and_plan_materials

        cfg = _load_config()
        t3d = cfg.get("team_3d_settings", {})
        item = {"asset_id": aid, "name": name, "path": path}
        targets = _artifact_targets_for_item(item, cfg)
        plan = inspect_asset_and_plan_materials(path, name)
        if not plan.get("model_file") or not Path(str(plan.get("model_file"))).is_file():
            return {"ok": False, "error": "NO_IMPORTABLE_3D_MESH"}
        if action in ("professional_rerig", "verify_rig_in_original_then_rerun"):
            plan["auto_rig_character"] = True
        wres = run_blender_factory_worker(
            plan,
            targets,
            t3d,
            camera_angle="hero",
            gpu_info=gpu_info,
            use_gpu_guard=use_gpu_guard,
        )
        return {"ok": bool(wres.get("ok") and wres.get("rendered")), "worker": wres, "error": wres.get("error", "")}

    return {"ok": False, "error": f"UNSUPPORTED_ACTION:{action}"}


def process_one_task(
    task: dict[str, Any],
    *,
    db_path: Path = DB_PATH,
    max_retries: int = 2,
    dry_run: bool = False,
    executor_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    quality_validator_fn: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    worker_run_id: str | None = None,
    use_gpu_guard: bool = True,
    allow_non_commercial: bool = False,
) -> dict[str, Any]:
    """Execute one stage-ready task with per-asset locking, preflight, GPU guard, and DB audit."""
    aid = task["asset_id"]
    action = task["action"]
    run_id = worker_run_id or f"rqw-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")

    asset_lock = _get_asset_lock(aid)
    if not asset_lock.acquire(blocking=False):
        return {"ok": False, "asset_id": aid, "action": action, "status": "skipped_asset_busy"}

    try:
        # Re-check manual_user_locked via ?mode=ro right before claiming
        ro = open_ro(db_path)
        try:
            row = ro.execute("SELECT COALESCE(manual_user_locked, 0) FROM assets WHERE asset_id = ?", (aid,)).fetchone()
            locked = bool(row and row[0])
        finally:
            ro.close()

        if locked:
            if not dry_run:
                conn = studio_core.get_db_connection(db_path)
                try:
                    ensure_worker_schema(conn)
                    conn.execute("BEGIN")
                    conn.execute(
                        "UPDATE reprocess_queue SET status = 'skipped_locked', updated_at = ? WHERE asset_id = ? AND action = ?",
                        (time.strftime("%Y-%m-%d %H:%M:%S"), aid, action),
                    )
                    conn.execute("COMMIT")
                except Exception:
                    conn.execute("ROLLBACK")
                    raise
                finally:
                    conn.close()
            return {"ok": True, "asset_id": aid, "action": action, "status": "skipped_locked"}

        if dry_run:
            return {"ok": True, "dry_run": True, "asset_id": aid, "action": action, "status": "would_run"}

        # Claim task atomically as `in_progress`
        conn = studio_core.get_db_connection(db_path)
        try:
            ensure_worker_schema(conn)
            conn.execute("BEGIN")
            claimed = conn.execute(
                "UPDATE reprocess_queue SET status = 'in_progress', updated_at = ? WHERE asset_id = ? AND action = ? AND status = 'queued'",
                (started_at, aid, action),
            ).rowcount
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        if claimed == 0:
            return {"ok": False, "asset_id": aid, "action": action, "status": "already_claimed"}

        exec_fn = executor_fn or _default_executor
        prior_attempts = _count_attempts(db_path, aid, action)
        attempt = prior_attempts + 1
        needs_gpu = use_gpu_guard and (action in GPU_ACTIONS)

        exec_ok = False
        err_msg = ""
        res: dict[str, Any] = {}
        try:
            if needs_gpu:
                workload_id = "hunyuan3d_paint" if action == "hunyuan_paint" else "blender_studio_factory"

                uses_default_executor = executor_fn is None

                def _execute_and_require_success(gpu_info: dict[str, Any] | None = None) -> dict[str, Any]:
                    if uses_default_executor and action != "hunyuan_paint":
                        result = _default_executor(task, gpu_info=gpu_info, use_gpu_guard=False)
                    else:
                        result = exec_fn(task)
                    if not isinstance(result, dict):
                        raise _ExecutorResultFailure({
                            "ok": False,
                            "error": "EXECUTOR_RETURNED_INVALID_RESULT",
                        })
                    if not result.get("ok"):
                        raise _ExecutorResultFailure(result)
                    return result

                # The default Hunyuan executor already owns the ComfyUI-aware guard.
                # Reuse it directly to avoid duplicate /free calls.
                # Blender planning may invoke a local Ollama model before spawning Blender, so
                # the orchestrator owns the outer guard and passes its child registrar into the
                # factory worker. This avoids nested guard scopes losing child PID visibility.
                manage_gpu_guard = not (action == "hunyuan_paint" and uses_default_executor)
                pass_gpu_info = uses_default_executor and action != "hunyuan_paint"
                orchestration = run_orchestrated_job(
                    workload_id,
                    _execute_and_require_success,
                    allow_non_commercial=allow_non_commercial,
                    manage_gpu_guard=manage_gpu_guard,
                    pass_gpu_info=pass_gpu_info,
                )
                if not orchestration.get("ok"):
                    state = str(orchestration.get("state") or "ORCHESTRATOR_BLOCKED")
                    reason = str(orchestration.get("reason") or orchestration.get("message") or "No further details.")
                    if state == "LICENSE_REVIEW_REQUIRED":
                        # Keep the action visible for manual/license review; never silently opt in.
                        res = {
                            "ok": False,
                            "error": f"{state}: {reason}",
                            "defer_status": "needs_manual_review",
                        }
                    else:
                        raise ResourcePreflightDeferredError(f"{state}: {reason}")
                else:
                    result = orchestration.get("result")
                    if not isinstance(result, dict):
                        raise RuntimeError("Resource Orchestrator returned an invalid executor result.")
                    res = result
            else:
                res = exec_fn(task)

            exec_ok = bool(res and res.get("ok"))
            if not exec_ok:
                err_msg = str((res or {}).get("error") or "EXECUTOR_RETURNED_NOT_OK")[:300]
        except _ExecutorResultFailure as exc:
            # The orchestrator has already recorded job_failed; preserve the worker's structured result.
            res = exc.result
            exec_ok = False
            err_msg = str((res or {}).get("error") or str(exc))[:300]
        except (GpuBusyError, GpuUnhealthyError, ResourcePreflightDeferredError) as exc:
            # Temporary resource contention/preflight blocks do not consume a task retry.
            conn = studio_core.get_db_connection(db_path)
            try:
                conn.execute("BEGIN")
                conn.execute(
                    "UPDATE reprocess_queue SET status = 'queued', updated_at = ? WHERE asset_id = ? AND action = ?",
                    (time.strftime("%Y-%m-%d %H:%M:%S"), aid, action),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()
            deferred_status = (
                "deferred_resource_blocked"
                if isinstance(exc, ResourcePreflightDeferredError)
                else "deferred_gpu_busy"
            )
            return {
                "ok": False,
                "asset_id": aid,
                "action": action,
                "status": deferred_status,
                "error": str(exc),
            }
        except Exception as exc:
            exec_ok = False
            err_msg = f"{type(exc).__name__}: {exc}"[:300]

        quality_result: dict[str, Any] | None = None
        needs_manual = False
        if exec_ok and quality_validator_fn is not None:
            try:
                quality_result = quality_validator_fn(task, res) or {}
                q_state = str(quality_result.get("decision_state") or "rejected")
                if q_state == "ready":
                    exec_ok = True
                elif q_state == "needs_manual_review":
                    exec_ok = False
                    needs_manual = True
                    err_msg = str(quality_result.get("explanation") or "NEEDS_MANUAL_REVIEW")[:300]
                else:
                    exec_ok = False
                    err_msg = str(quality_result.get("explanation") or f"QUALITY_GATE_{q_state.upper()}")[:300]
            except Exception as exc:
                exec_ok = False
                err_msg = f"QUALITY_VALIDATOR_ERROR:{type(exc).__name__}: {exc}"[:300]

        finished_at = time.strftime("%Y-%m-%d %H:%M:%S")
        explicit_defer = str((res or {}).get("defer_status") or "").strip()
        if exec_ok:
            final_status = "completed"
        elif needs_manual:
            final_status = "needs_manual_review"
        elif explicit_defer in DEFERRAL_STATUSES:
            # Terminal non-blocking deferral: never retry endlessly, never mark completed, unrelated assets continue!
            final_status = explicit_defer
        elif attempt < max_retries:
            final_status = "queued"  # eligible for bounded retry
        else:
            final_status = "failed"  # retries exhausted; NEVER marked completed

        conn = studio_core.get_db_connection(db_path)
        try:
            ensure_worker_schema(conn)
            conn.execute("BEGIN")
            conn.execute(
                "UPDATE reprocess_queue SET status = ?, updated_at = ? WHERE asset_id = ? AND action = ?",
                (final_status, finished_at, aid, action),
            )
            conn.execute(
                "INSERT INTO reprocess_queue_runs(worker_run_id,asset_id,action,attempt,status,error,started_at,finished_at) VALUES (?,?,?,?,?,?,?,?)",
                (run_id, aid, action, attempt, "completed" if exec_ok else final_status, err_msg, started_at, finished_at),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        return {
            "ok": exec_ok,
            "asset_id": aid,
            "action": action,
            "attempt": attempt,
            "status": final_status,
            "error": err_msg,
            "quality": quality_result,
        }
    finally:
        asset_lock.release()


def run_worker_batch(
    *,
    db_path: Path = DB_PATH,
    limit: int = 5,
    max_retries: int = 2,
    dry_run: bool = False,
    asset_id: str | None = None,
    executor_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    quality_validator_fn: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]] | None = None,
    use_gpu_guard: bool = True,
    allow_non_commercial: bool = False,
) -> dict[str, Any]:
    """Recover interrupted tasks, select stage-ready work, and execute sequentially."""
    t0 = time.time()
    recovered = 0 if dry_run else recover_interrupted_jobs(db_path)
    run_id = f"rqw-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    results: list[dict[str, Any]] = []

    if dry_run:
        tasks = select_next_eligible_tasks(db_path, limit=limit, asset_id=asset_id)
        for t in tasks:
            results.append(process_one_task(
                t,
                db_path=db_path,
                dry_run=True,
                worker_run_id=run_id,
                allow_non_commercial=allow_non_commercial,
            ))
    else:
        for _ in range(max(1, int(limit))):
            nxt = select_next_eligible_tasks(db_path, limit=1, asset_id=asset_id)
            if not nxt:
                break
            r = process_one_task(
                nxt[0],
                db_path=db_path,
                max_retries=max_retries,
                dry_run=False,
                executor_fn=executor_fn,
                quality_validator_fn=quality_validator_fn,
                worker_run_id=run_id,
                use_gpu_guard=use_gpu_guard,
                allow_non_commercial=allow_non_commercial,
            )
            results.append(r)
            if r.get("status") in {"deferred_gpu_busy", "deferred_resource_blocked"}:
                break

    return {
        "ok": True,
        "worker_run_id": run_id,
        "dry_run": dry_run,
        "recovered_interrupted": recovered,
        "processed": len(results),
        "completed": sum(1 for r in results if r.get("status") == "completed"),
        "failed": sum(1 for r in results if r.get("status") == "failed"),
        "requeued_for_retry": sum(1 for r in results if r.get("status") == "queued"),
        "results": results,
        "elapsed_sec": round(time.time() - t0, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 2 Safe Reprocess Queue Worker")
    parser.add_argument("--dry-run", action="store_true", help="Show next stage-ready tasks without executing")
    parser.add_argument("--limit", type=int, default=5, help="Max tasks to execute in this run")
    parser.add_argument("--max-retries", type=int, default=2, help="Bounded retries per (asset_id, action)")
    parser.add_argument("--asset-id", default=None, help="Process only one specific asset_id")
    parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="Explicitly allow workloads whose model license is non-commercial/research-only; default is fail-closed.",
    )
    args = parser.parse_args()
    res = run_worker_batch(
        limit=args.limit,
        max_retries=args.max_retries,
        dry_run=args.dry_run,
        asset_id=args.asset_id,
        allow_non_commercial=args.allow_non_commercial,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
