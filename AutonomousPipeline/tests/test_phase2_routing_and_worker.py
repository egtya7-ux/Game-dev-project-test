"""Phase 2 Unit Tests — Unified AI Routing, GPU Resource Control, Queue Worker, Semantic Classifier, Persistent txtai.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = PROJECT_ROOT.parent / "Assets" / "_Pipeline"
for _p in (str(PIPE_DIR), str(PROJECT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hybrid_gateway  # noqa: E402
import unified_search  # noqa: E402
from tools import gpu_guard, reprocess_queue_worker, semantic_classifier, txtai_search_service  # noqa: E402
from tools.legacy_audit import ensure_audit_schema  # noqa: E402


def _make_temp_db(tmp_dir: str) -> Path:
    db_path = Path(tmp_dir) / "test_phase2.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE assets (
            asset_id TEXT PRIMARY KEY,
            name TEXT,
            track TEXT,
            path TEXT,
            category TEXT,
            tags TEXT,
            qa_notes TEXT,
            manual_user_locked INTEGER DEFAULT 0
        );
        """
    )
    ensure_audit_schema(conn)
    reprocess_queue_worker.ensure_worker_schema(conn)
    conn.commit()
    conn.close()
    return db_path


class TestPhase2UnifiedGateway(unittest.TestCase):
    def setUp(self) -> None:
        self.ctrl = hybrid_gateway.HybridRouteController(
            cooldown_seconds=0.0,
            circuit_breaker_seconds=60.0,
            dedup_ttl_seconds=60.0,
        )
        self.ctrl.upstreams = [
            {
                "name": "primary_bad",
                "kind": "cloud",
                "base_url": "http://127.0.0.1:19991/v1",
                "api_key": "k1",
                "supports_tools": True,
                "cooldown": 0.0,
            },
            {
                "name": "secondary_good",
                "kind": "cloud",
                "base_url": "http://127.0.0.1:19992/v1",
                "api_key": "k2",
                "supports_tools": True,
                "cooldown": 0.0,
            },
        ]

    def test_01_failover_circuit_breaker_and_dedup_cache(self) -> None:
        calls: list[str] = []

        def fake_request(up: dict, payload: dict, timeout_sec: float):
            calls.append(up["name"])
            if up["name"] == "primary_bad":
                return 503, json.dumps({"error": "upstream down"}).encode("utf-8")
            body = {
                "id": "chatcmpl-test",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK_FROM_SECONDARY"}}],
            }
            return 200, json.dumps(body).encode("utf-8")

        payload = {"model": "auto", "messages": [{"role": "user", "content": "classify sword"}]}
        status1, raw1, src1 = self.ctrl.execute_chat_completion(payload, timeout_sec=10.0, request_fn=fake_request)
        self.assertEqual(status1, 200)
        self.assertEqual(src1, "secondary_good")
        self.assertEqual(json.loads(raw1)["choices"][0]["message"]["content"], "OK_FROM_SECONDARY")
        self.assertEqual(calls, ["primary_bad", "secondary_good"])

        # Identical request hits dedup cache -> zero new upstream calls!
        status2, _raw2, src2 = self.ctrl.execute_chat_completion(payload, timeout_sec=10.0, request_fn=fake_request)
        self.assertEqual(status2, 200)
        self.assertEqual(src2, "secondary_good:cache")
        self.assertEqual(len(calls), 2)

        # Force a second failure on primary_bad to trip its circuit breaker
        self.ctrl.record_failure("primary_bad")
        self.assertTrue(self.ctrl.is_circuit_open("primary_bad"))

        # Different payload skips tripped primary_bad and goes straight to secondary_good
        payload3 = {"model": "auto", "messages": [{"role": "user", "content": "classify shield"}]}
        status3, _raw3, src3 = self.ctrl.execute_chat_completion(payload3, timeout_sec=10.0, request_fn=fake_request)
        self.assertEqual(status3, 200)
        self.assertEqual(src3, "secondary_good")
        self.assertEqual(calls, ["primary_bad", "secondary_good", "secondary_good"])


    def test_02_gpu_lock_excludes_local_backends_but_keeps_cloud_routes(self) -> None:
        self.ctrl.upstreams = [
            {
                "name": "localai_ram",
                "kind": "localai_ram",
                "base_url": "http://127.0.0.1:8080/v1",
                "api_key": "localai",
                "supports_tools": True,
                "resource_class": "gpu",
                "cooldown": 0.0,
            },
            {
                "name": "ollama_local",
                "kind": "ollama_local",
                "base_url": "http://127.0.0.1:11434/v1",
                "api_key": "ollama",
                "supports_tools": True,
                "resource_class": "gpu",
                "cooldown": 0.0,
            },
            {
                "name": "remote_cloud",
                "kind": "cloud",
                "base_url": "https://example.invalid/v1",
                "api_key": "remote-key",
                "supports_tools": True,
                "resource_class": "remote",
                "cooldown": 0.0,
            },
        ]

        candidates = self.ctrl.pick_candidates(gpu_locked=True)

        self.assertEqual([item["name"] for item in candidates], ["remote_cloud"])

    def test_03_explicit_cpu_local_backend_can_run_during_gpu_lock(self) -> None:
        self.ctrl.upstreams = [
            {
                "name": "localai_cpu",
                "kind": "localai_ram",
                "base_url": "http://127.0.0.1:8080/v1",
                "api_key": "localai",
                "supports_tools": True,
                "resource_class": "cpu",
                "cooldown": 0.0,
            },
            {
                "name": "ollama_gpu",
                "kind": "ollama_local",
                "base_url": "http://127.0.0.1:11434/v1",
                "api_key": "ollama",
                "supports_tools": True,
                "resource_class": "gpu",
                "cooldown": 0.0,
            },
        ]

        candidates = self.ctrl.pick_candidates(gpu_locked=True)

        self.assertEqual([item["name"] for item in candidates], ["localai_cpu"])

    def test_04_no_eligible_route_fails_closed_instead_of_falling_back_locally(self) -> None:
        self.ctrl.upstreams = [
            {
                "name": "localai_ram",
                "kind": "localai_ram",
                "base_url": "http://127.0.0.1:8080/v1",
                "api_key": "localai",
                "supports_tools": True,
                "resource_class": "gpu",
                "cooldown": 0.0,
            },
            {
                "name": "ollama_local",
                "kind": "ollama_local",
                "base_url": "http://127.0.0.1:11434/v1",
                "api_key": "ollama",
                "supports_tools": True,
                "resource_class": "gpu",
                "cooldown": 0.0,
            },
        ]
        calls: list[str] = []

        def fake_request(up: dict, payload: dict, timeout_sec: float):
            calls.append(up["name"])
            return 200, b'{"choices": []}'

        self.assertIsNone(self.ctrl.pick_upstream(gpu_locked=True))
        with mock.patch.object(hybrid_gateway, "GPU_LOCK") as gpu_lock:
            gpu_lock.exists.return_value = True
            code, body, source = self.ctrl.execute_chat_completion(
                {"model": "auto", "messages": [{"role": "user", "content": "hello"}]},
                request_fn=fake_request,
            )

        self.assertEqual(code, 503)
        self.assertEqual(source, "none")
        self.assertEqual(json.loads(body)["error"], "NO_ELIGIBLE_UPSTREAM")
        self.assertEqual(calls, [])

    def test_05_tool_requests_exclude_providers_without_tool_support(self) -> None:
        self.ctrl.upstreams = [
            {
                "name": "no_tools",
                "kind": "cloud",
                "base_url": "https://no-tools.invalid/v1",
                "api_key": "key-a",
                "supports_tools": False,
                "resource_class": "remote",
                "cooldown": 0.0,
            },
            {
                "name": "tools_ok",
                "kind": "cloud",
                "base_url": "https://tools-ok.invalid/v1",
                "api_key": "key-b",
                "supports_tools": True,
                "resource_class": "remote",
                "cooldown": 0.0,
            },
        ]

        candidates = self.ctrl.pick_candidates(has_tools=True, gpu_locked=True)

        self.assertEqual([item["name"] for item in candidates], ["tools_ok"])


class TestPhase2GpuResourceControl(unittest.TestCase):
    def test_01_current_process_gpu_lock_ownership_includes_verified_parent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            local_key = lock_path.resolve()
            with (
                mock.patch.object(gpu_guard, "_LOCAL_OWNED_LOCKS", {local_key: 1}),
                mock.patch.object(gpu_guard, "_inherited_lock_ok", return_value=False),
            ):
                self.assertTrue(gpu_guard.is_lock_owned_by_current_process(lock_path))

            with (
                mock.patch.object(gpu_guard, "_LOCAL_OWNED_LOCKS", {}),
                mock.patch.object(gpu_guard, "_inherited_lock_ok", return_value=True),
            ):
                self.assertTrue(gpu_guard.is_lock_owned_by_current_process(lock_path))

            with (
                mock.patch.object(gpu_guard, "_LOCAL_OWNED_LOCKS", {}),
                mock.patch.object(gpu_guard, "_inherited_lock_ok", return_value=False),
            ):
                self.assertFalse(gpu_guard.is_lock_owned_by_current_process(lock_path))

    def test_02_child_pid_survives_blocks_lock_release_and_marks_unhealthy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            unhealthy_path = Path(td) / "gpu_unhealthy.json"
            with (
                mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                mock.patch.object(gpu_guard, "port_open", return_value=False),
                mock.patch.object(gpu_guard, "pid_is_alive", return_value=True),
                mock.patch.object(gpu_guard, "terminate_pid", return_value=False),
                mock.patch.object(gpu_guard, "comfy_free") as mock_free,
            ):
                with gpu_guard.gpu_job(
                    owner="test_orphan",
                    uses_comfyui=False,
                    lock_path=lock_path,
                    child_wait_sec=0.05,
                    terminate_orphans=True,
                ) as info:
                    info["register_child"](999999)
                    self.assertTrue(lock_path.exists())

                # Because child PID stayed alive, lock MUST remain held and GPU marked unhealthy
                self.assertTrue(lock_path.exists())
                self.assertTrue(unhealthy_path.exists())
                self.assertEqual(info["surviving_children"], [999999])
                # uses_comfyui=False -> comfy_free MUST NOT be called
                mock_free.assert_not_called()

    def test_03_clean_child_exit_releases_lock_and_comfy_free_only_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            unhealthy_path = Path(td) / "gpu_unhealthy.json"
            with (
                mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                mock.patch.object(gpu_guard, "port_open", return_value=False),
                mock.patch.object(gpu_guard, "pid_is_alive", return_value=False),
                mock.patch.object(gpu_guard, "comfy_free", return_value={"ok": True, "status": 200}) as mock_free,
            ):
                with gpu_guard.gpu_job(
                    owner="test_comfy",
                    uses_comfyui=True,
                    lock_path=lock_path,
                    child_wait_sec=0.05,
                ) as info:
                    info["register_child"](888888)
                    self.assertTrue(lock_path.exists())

                self.assertFalse(lock_path.exists())
                self.assertFalse(unhealthy_path.exists())
                mock_free.assert_called_once()


class TestPhase2ReprocessQueueWorker(unittest.TestCase):
    def _seed_single_task(self, tmp_dir: str, asset_id: str, action: str) -> Path:
        db = _make_temp_db(tmp_dir)
        conn = sqlite3.connect(str(db))
        conn.execute(
            "INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES (?, ?, '3D_Asset', '', 0)",
            (asset_id, asset_id),
        )
        conn.execute(
            "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) "
            "VALUES (?, ?, 1, 'orchestrator-test', 'queued', '2026-12-06', '2026-12-06')",
            (asset_id, action),
        )
        conn.commit()
        conn.close()
        return db

    def test_04_strict_stage_order_and_gating(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('a1', 'Hero', '3D_Asset', '', 0)")
            # Insert out-of-order priorities: hunyuan_paint has priority 1, rig has priority 3!
            conn.executemany(
                "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?, 'queued', '2026-12-06', '2026-12-06')",
                [
                    ("a1", "regenerate_preview", 1, "stage4"),
                    ("a1", "hunyuan_paint", 1, "stage3"),
                    ("a1", "factory_rerun_cleanup", 2, "stage2"),
                    ("a1", "professional_rerig", 3, "stage1"),
                ],
            )
            conn.commit()
            conn.close()

            executed: list[str] = []

            def ok_exec(task: dict) -> dict:
                executed.append(task["action"])
                return {"ok": True}

            res = reprocess_queue_worker.run_worker_batch(
                db_path=db, limit=10, max_retries=2, executor_fn=ok_exec, use_gpu_guard=False
            )
            self.assertTrue(res["ok"])
            self.assertEqual(
                executed,
                ["professional_rerig", "factory_rerun_cleanup", "hunyuan_paint", "regenerate_preview"],
            )

    def test_05_failed_earlier_stage_blocks_downstream_and_never_marks_completed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('a2', 'Prop', '3D_Asset', '', 0)")
            conn.executemany(
                "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?, 'queued', '2026-12-06', '2026-12-06')",
                [
                    ("a2", "factory_rerun_cleanup", 2, "stage2"),
                    ("a2", "hunyuan_paint", 1, "stage3"),
                ],
            )
            conn.commit()
            conn.close()

            executed: list[str] = []

            def failing_exec(task: dict) -> dict:
                executed.append(task["action"])
                return {"ok": False, "error": "SIMULATED_BLENDER_CRASH"}

            # max_retries=2 -> runs stage2 twice, marks it failed, NEVER runs stage3 (hunyuan_paint)!
            reprocess_queue_worker.run_worker_batch(
                db_path=db, limit=5, max_retries=2, executor_fn=failing_exec, use_gpu_guard=False
            )
            self.assertEqual(executed, ["factory_rerun_cleanup", "factory_rerun_cleanup"])

            conn = sqlite3.connect(str(db))
            rows = dict(conn.execute("SELECT action, status FROM reprocess_queue WHERE asset_id='a2'").fetchall())
            runs = conn.execute("SELECT COUNT(*) FROM reprocess_queue_runs WHERE asset_id='a2' AND action='factory_rerun_cleanup'").fetchone()[0]
            conn.close()
            self.assertEqual(rows["factory_rerun_cleanup"], "failed")
            self.assertEqual(rows["hunyuan_paint"], "queued")
            self.assertEqual(runs, 2)

    def test_06_crash_recovery_and_locked_asset_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('a3', 'Interrupted', '3D_Asset', '', 0)")
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('a_lock', 'Locked', '3D_Asset', '', 1)")
            conn.execute("INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES ('a3', 'regenerate_preview', 1, 'crash', 'in_progress', '2026-12-06', '2026-12-06')")
            conn.execute("INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES ('a_lock', 'regenerate_preview', 1, 'locked', 'queued', '2026-12-06', '2026-12-06')")
            conn.commit()
            conn.close()

            # Crash recovery restores a3 from in_progress -> queued
            recovered = reprocess_queue_worker.recover_interrupted_jobs(db)
            self.assertEqual(recovered, 1)

            # Locked asset is excluded from selection AND refused by process_one_task
            eligible = reprocess_queue_worker.select_next_eligible_tasks(db, limit=10)
            self.assertEqual([t["asset_id"] for t in eligible], ["a3"])

            called = []
            r_lock = reprocess_queue_worker.process_one_task(
                {"asset_id": "a_lock", "action": "regenerate_preview"},
                db_path=db,
                executor_fn=lambda t: (called.append(t), {"ok": True})[1],
                use_gpu_guard=False,
            )
            self.assertEqual(r_lock["status"], "skipped_locked")
            self.assertEqual(called, [])

    def test_07_per_asset_lock_prevents_concurrent_execution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('a_busy', 'Busy', '3D_Asset', '', 0)")
            conn.execute("INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES ('a_busy', 'regenerate_preview', 1, 'busy', 'queued', '2026-12-06', '2026-12-06')")
            conn.commit()
            conn.close()

            lk = reprocess_queue_worker._get_asset_lock("a_busy")
            lk.acquire()
            try:
                res = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_busy", "action": "regenerate_preview"},
                    db_path=db,
                    use_gpu_guard=False,
                )
                self.assertEqual(res["status"], "skipped_asset_busy")
            finally:
                lk.release()


    def test_08_blender_factory_action_uses_resource_orchestrator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_orch_blender", "factory_rerun_cleanup")
            executed = []
            orchestration_calls = []

            def executor(task: dict) -> dict:
                executed.append(task["action"])
                return {"ok": True, "worker": {"rendered": True}}

            def orchestrate(workload_id, fn, **kwargs):
                orchestration_calls.append((workload_id, kwargs))
                return {"ok": True, "result": fn()}

            with mock.patch.object(
                reprocess_queue_worker,
                "run_orchestrated_job",
                side_effect=orchestrate,
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_orch_blender", "action": "factory_rerun_cleanup"},
                    db_path=db,
                    executor_fn=executor,
                    use_gpu_guard=True,
                    allow_non_commercial=True,
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(executed, ["factory_rerun_cleanup"])
            self.assertEqual(
                orchestration_calls,
                [("blender_studio_factory", {"allow_non_commercial": True, "manage_gpu_guard": True, "pass_gpu_info": False})],
            )

    def test_09_blender_factory_license_review_blocks_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_blender_license_gate", "factory_rerun_cleanup")
            executed = []
            with mock.patch.object(
                reprocess_queue_worker,
                "run_orchestrated_job",
                return_value={
                    "ok": False,
                    "state": "LICENSE_REVIEW_REQUIRED",
                    "reason": "configured PBR Art Director model license is not cleared",
                },
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_blender_license_gate", "action": "factory_rerun_cleanup"},
                    db_path=db,
                    executor_fn=lambda task: (executed.append(task), {"ok": True})[1],
                    use_gpu_guard=True,
                )

            self.assertEqual(result["status"], "needs_manual_review")
            self.assertEqual(executed, [])

    def test_10_hunyuan_license_review_blocks_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_hy3d_gate", "hunyuan_paint")
            executed = []
            orchestration_calls = []

            def orchestrate(workload_id, fn, **kwargs):
                orchestration_calls.append((workload_id, kwargs))
                return {
                    "ok": False,
                    "state": "LICENSE_REVIEW_REQUIRED",
                    "reason": "commercial clearance is pending",
                }

            with mock.patch.object(
                reprocess_queue_worker,
                "run_orchestrated_job",
                side_effect=orchestrate,
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_hy3d_gate", "action": "hunyuan_paint"},
                    db_path=db,
                    executor_fn=lambda task: (executed.append(task), {"ok": True})[1],
                    use_gpu_guard=True,
                )

            self.assertEqual(result["status"], "needs_manual_review")
            self.assertEqual(executed, [])
            self.assertEqual(
                orchestration_calls,
                [("hunyuan3d_paint", {"allow_non_commercial": False, "manage_gpu_guard": True, "pass_gpu_info": False})],
            )

    def test_11_resource_preflight_defers_without_consuming_retry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_resource_gate", "factory_rerun_cleanup")
            executed = []

            with mock.patch.object(
                reprocess_queue_worker,
                "run_orchestrated_job",
                return_value={
                    "ok": False,
                    "state": "BLOCKED_INSUFFICIENT_RAM",
                    "reason": "less than required free RAM",
                },
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_resource_gate", "action": "factory_rerun_cleanup"},
                    db_path=db,
                    executor_fn=lambda task: (executed.append(task), {"ok": True})[1],
                    use_gpu_guard=True,
                )

            self.assertEqual(result["status"], "deferred_resource_blocked")
            self.assertEqual(executed, [])
            conn = sqlite3.connect(str(db))
            status = conn.execute(
                "SELECT status FROM reprocess_queue WHERE asset_id='a_resource_gate'"
            ).fetchone()[0]
            attempts = conn.execute(
                "SELECT COUNT(*) FROM reprocess_queue_runs WHERE asset_id='a_resource_gate'"
            ).fetchone()[0]
            conn.close()
            self.assertEqual(status, "queued")
            self.assertEqual(attempts, 0)

    def test_12_default_blender_executor_reuses_orchestrator_child_registrar(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_parent_guard", "factory_rerun_cleanup")
            observed = {}
            parent_info = {"register_child": lambda pid: observed.setdefault("registered_pid", pid)}

            def fake_default_executor(task, *, gpu_info=None, use_gpu_guard=True):
                observed["task"] = task["action"]
                observed["gpu_info"] = gpu_info
                observed["use_gpu_guard"] = use_gpu_guard
                gpu_info["register_child"](7654321)
                return {"ok": True, "worker": {"rendered": True}}

            def fake_orchestrator(workload_id, fn, **kwargs):
                observed["workload_id"] = workload_id
                observed["orchestrator_kwargs"] = kwargs
                result = fn(parent_info) if kwargs.get("pass_gpu_info") else fn()
                return {"ok": True, "result": result}

            with (
                mock.patch.object(reprocess_queue_worker, "_default_executor", side_effect=fake_default_executor),
                mock.patch.object(reprocess_queue_worker, "run_orchestrated_job", side_effect=fake_orchestrator),
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_parent_guard", "action": "factory_rerun_cleanup"},
                    db_path=db,
                    use_gpu_guard=True,
                    allow_non_commercial=True,
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(observed["workload_id"], "blender_studio_factory")
            self.assertTrue(observed["orchestrator_kwargs"]["manage_gpu_guard"])
            self.assertTrue(observed["orchestrator_kwargs"]["pass_gpu_info"])
            self.assertIs(observed["gpu_info"], parent_info)
            self.assertFalse(observed["use_gpu_guard"])
            self.assertEqual(observed["registered_pid"], 7654321)

    def test_13_default_hunyuan_executor_uses_its_own_comfyui_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_hy3d_inner_guard", "hunyuan_paint")
            observed = {}

            def fake_default_executor(task):
                observed["executed"] = task["action"]
                return {"ok": True, "painted": True}

            def fake_orchestrator(workload_id, fn, **kwargs):
                observed["workload_id"] = workload_id
                observed["orchestrator_kwargs"] = kwargs
                return {"ok": True, "result": fn()}

            with (
                mock.patch.object(reprocess_queue_worker, "_default_executor", side_effect=fake_default_executor),
                mock.patch.object(reprocess_queue_worker, "run_orchestrated_job", side_effect=fake_orchestrator),
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_hy3d_inner_guard", "action": "hunyuan_paint"},
                    db_path=db,
                    use_gpu_guard=True,
                    allow_non_commercial=True,
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(observed["executed"], "hunyuan_paint")
            self.assertEqual(observed["workload_id"], "hunyuan3d_paint")
            self.assertFalse(observed["orchestrator_kwargs"]["manage_gpu_guard"])
            self.assertFalse(observed["orchestrator_kwargs"]["pass_gpu_info"])

    def test_14_non_commercial_approval_is_explicitly_propagated(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = self._seed_single_task(td, "a_hy3d_approved", "hunyuan_paint")
            orchestration_calls = []

            def orchestrate(workload_id, fn, **kwargs):
                orchestration_calls.append((workload_id, kwargs))
                return {"ok": True, "result": fn()}

            with mock.patch.object(
                reprocess_queue_worker,
                "run_orchestrated_job",
                side_effect=orchestrate,
            ):
                result = reprocess_queue_worker.process_one_task(
                    {"asset_id": "a_hy3d_approved", "action": "hunyuan_paint"},
                    db_path=db,
                    executor_fn=lambda task: {"ok": True, "painted": True},
                    use_gpu_guard=True,
                    allow_non_commercial=True,
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(
                orchestration_calls,
                [("hunyuan3d_paint", {"allow_non_commercial": True, "manage_gpu_guard": True, "pass_gpu_info": False})],
            )


class TestPhase2SemanticClassifierAndTxtai(unittest.TestCase):
    def test_08_semantic_classifier_cache_unload_and_gateway_fallback(self) -> None:
        semantic_classifier.unload_models()
        semantic_classifier._MODEL_CACHE["siglip2"] = ("fake_model", "fake_proc", "cpu")
        self.assertIn("siglip2", semantic_classifier._MODEL_CACHE)
        semantic_classifier.unload_models()
        self.assertEqual(semantic_classifier._MODEL_CACHE, {})

        # Fallback works deterministically even when gateway is unreachable
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            fb = semantic_classifier._gateway_text_fallback("AK47 Rifle Weapon Pack")
            self.assertTrue(fb["ok"])
            self.assertEqual(fb["top_theme"], "Military/Tactical")
            self.assertIn("rifle", fb["top_role"])

    def test_09_persistent_txtai_engine_and_unified_search_fast_fallback(self) -> None:
        eng = txtai_search_service.PersistentTxtaiEngine()
        fake_emb = mock.MagicMock()
        fake_emb.search.return_value = [("asset_1", 0.91)]
        eng._emb = fake_emb
        eng._loaded_at = time.time()

        st = eng.status()
        self.assertTrue(st["loaded"])
        self.assertEqual(st["device"], "cpu")

        res = eng.search("medieval sword", limit=5)
        self.assertTrue(res["ok"])
        self.assertEqual(res["ids"], ["asset_1"])
        self.assertEqual(res["scores"]["asset_1"], 0.91)

        # When 8789 is down, unified_search fails fast and still returns ok=True via fts5 + scene_bm25
        out = unified_search.unified_search(
            "magnum",
            mode="hybrid",
            limit=5,
            semantic_fn=lambda q, lim: {"ok": False, "error": "TXTAI_SERVICE_UNAVAILABLE:refused", "ids": []},
        )
        self.assertTrue(out["ok"])
        self.assertIn("fts5", out["engines_used"])
        self.assertIn("txtai", out["engines_unavailable"])


if __name__ == "__main__":
    unittest.main()
