"""Phase 2 Final Acceptance Gate — Targeted Operational Verification (Isolated, Read-Only on Production Data).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hybrid_gateway  # noqa: E402
import studio_core  # noqa: E402
import unified_search  # noqa: E402
from tools import gpu_guard, reprocess_queue_worker, semantic_classifier, txtai_search_service  # noqa: E402
from tools.legacy_audit import ensure_audit_schema  # noqa: E402


def _make_temp_db(tmp_dir: str) -> Path:
    db_path = Path(tmp_dir) / "acceptance_gate.db"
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
            themes_json TEXT,
            role TEXT,
            preview_rel TEXT,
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


class TestGate1UnifiedGateway(unittest.TestCase):
    def _make_ctrl(self, cb_sec: float = 0.25) -> hybrid_gateway.HybridRouteController:
        ctrl = hybrid_gateway.HybridRouteController(
            cooldown_seconds=0.0,
            circuit_breaker_seconds=cb_sec,
            dedup_ttl_seconds=30.0,
        )
        ctrl.upstreams = [
            {"name": "ollama_local", "kind": "ollama_local", "base_url": "http://127.0.0.1:19990/v1", "api_key": "ollama", "supports_tools": True, "cooldown": 0.0},
            {"name": "cloud_a", "kind": "cloud", "base_url": "http://127.0.0.1:19991/v1", "api_key": "ka", "supports_tools": True, "cooldown": 0.0},
            {"name": "cloud_b", "kind": "cloud", "base_url": "http://127.0.0.1:19992/v1", "api_key": "kb", "supports_tools": True, "cooldown": 0.0},
        ]
        return ctrl

    def test_1a_local_failure_triggers_cloud_fallback_and_bounded_retries(self) -> None:
        ctrl = self._make_ctrl()
        calls: list[str] = []

        def fake_req(up: dict, payload: dict, timeout_sec: float):
            calls.append(up["name"])
            if up["name"] == "ollama_local":
                return 503, b'{"error":"local down"}'
            return 200, b'{"choices":[{"message":{"content":"CLOUD_OK"}}]}'

        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            code, raw, src = ctrl.execute_chat_completion(
                {"model": "auto", "messages": [{"role": "user", "content": "ping"}]},
                max_attempts=3,
                request_fn=fake_req,
            )
        self.assertEqual(code, 200)
        self.assertEqual(src, "cloud_a")
        self.assertEqual(calls, ["ollama_local", "cloud_a"])

        # All providers fail -> bounded strictly by max_attempts (no uncontrolled retry loop)
        calls2: list[str] = []

        def all_fail(up: dict, payload: dict, timeout_sec: float):
            calls2.append(up["name"])
            return 502, b'{"error":"down"}'

        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            code2, _raw2, _src2 = ctrl.execute_chat_completion(
                {"model": "auto", "messages": [{"role": "user", "content": "allfail"}]},
                max_attempts=2,
                use_dedup=False,
                request_fn=all_fail,
            )
        self.assertEqual(code2, 502)
        self.assertEqual(len(calls2), 2)

    def test_1b_circuit_breaker_opens_and_recovers_after_cooldown(self) -> None:
        ctrl = self._make_ctrl(cb_sec=0.15)
        ctrl.record_failure("cloud_a")
        self.assertFalse(ctrl.is_circuit_open("cloud_a"))  # threshold is 2
        ctrl.record_failure("cloud_a")
        self.assertTrue(ctrl.is_circuit_open("cloud_a"))
        time.sleep(0.20)
        self.assertFalse(ctrl.is_circuit_open("cloud_a"))  # recovered after cooldown

    def test_1c_dedup_sequential_and_concurrent_identical_requests(self) -> None:
        ctrl = self._make_ctrl()
        calls: list[str] = []
        calls_lock = threading.Lock()

        def slow_ok(up: dict, payload: dict, timeout_sec: float):
            with calls_lock:
                calls.append(up["name"])
            time.sleep(0.12)
            return 200, b'{"choices":[{"message":{"content":"OK"}}]}'

        payload = {"model": "auto", "messages": [{"role": "user", "content": "same-concurrent-prompt"}]}
        results: list[tuple[int, str]] = []
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            c, _b, s = ctrl.execute_chat_completion(payload, timeout_sec=5.0, request_fn=slow_ok)
            results.append((c, s))

        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(len(results), 4)
            self.assertTrue(all(c == 200 for c, _ in results))
            concurrent_calls = len(calls)

            # Now sequential repeat MUST hit cache (0 additional calls)
            c_seq, _b_seq, s_seq = ctrl.execute_chat_completion(payload, timeout_sec=5.0, request_fn=slow_ok)
        self.assertEqual(c_seq, 200)
        self.assertTrue(s_seq.endswith(":cache"))
        self.assertEqual(len(calls), concurrent_calls)
        # Assert whether concurrent identical requests were coalesced to 1 upstream call
        self.assertEqual(
            concurrent_calls,
            1,
            f"CONCURRENT_DEDUP_GAP: 4 concurrent identical requests triggered {concurrent_calls} upstream calls (no in-flight singleflight coalescing)",
        )
        self.assertEqual(ctrl.status_snapshot()["inflight_count"], 0)

    def test_1e_singleflight_independent_keys_failure_recovery_and_timeout_cleanup(self) -> None:
        ctrl = self._make_ctrl()
        active = 0
        max_parallel = 0
        mu = threading.Lock()

        def parallel_req(up: dict, payload: dict, timeout_sec: float):
            nonlocal active, max_parallel
            with mu:
                active += 1
                max_parallel = max(max_parallel, active)
            time.sleep(0.10)
            with mu:
                active -= 1
            return 200, b'{"ok":true}'

        # 1) Different request keys execute independently in parallel (no global lock held during I/O)
        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            b2 = threading.Barrier(2)
            def run_key(k: str):
                b2.wait()
                c, _, _ = ctrl.execute_chat_completion({"model": "m", "messages": [{"role": "user", "content": k}]}, request_fn=parallel_req)
                self.assertEqual(c, 200)
            t1 = threading.Thread(target=run_key, args=("key_A",))
            t2 = threading.Thread(target=run_key, args=("key_B",))
            t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(max_parallel, 2)
        self.assertEqual(ctrl.status_snapshot()["inflight_count"], 0)

        # 2) Failed in-flight request cleans up and subsequent request succeeds
        ctrl2 = self._make_ctrl(cb_sec=60.0)
        attempt = {"n": 0}
        def fail_then_ok(up: dict, payload: dict, timeout_sec: float):
            attempt["n"] += 1
            if attempt["n"] <= 3:
                return 503, b'{"error":"temp"}'
            return 200, b'{"ok":true}'

        p_fail = {"model": "m", "messages": [{"role": "user", "content": "recover_me"}]}
        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            c_fail, _, _ = ctrl2.execute_chat_completion(p_fail, max_attempts=3, request_fn=fail_then_ok)
            self.assertEqual(c_fail, 503)
            self.assertEqual(ctrl2.status_snapshot()["inflight_count"], 0)
            c_ok, _, _ = ctrl2.execute_chat_completion(p_fail, max_attempts=3, request_fn=fail_then_ok)
            self.assertEqual(c_ok, 200)
            self.assertEqual(ctrl2.status_snapshot()["inflight_count"], 0)

        # 3) Timeout exception cleans up in-flight entry cleanly
        def raise_timeout(up: dict, payload: dict, timeout_sec: float):
            raise TimeoutError("simulated timeout")

        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            c_to, _, _ = ctrl2.execute_chat_completion(
                {"model": "m", "messages": [{"role": "user", "content": "timeout_case"}]},
                max_attempts=1,
                request_fn=raise_timeout,
            )
            # Explicit upstream timeouts are normalized to HTTP 504 (Gateway Timeout).
            self.assertEqual(c_to, 504)
            self.assertEqual(ctrl2.status_snapshot()["inflight_count"], 0)

    def test_1d_timeout_passthrough_api_compat_and_health(self) -> None:
        ctrl = self._make_ctrl()
        seen_timeouts: list[float] = []

        def check_timeout(up: dict, payload: dict, timeout_sec: float):
            seen_timeouts.append(timeout_sec)
            return 200, b'{"ok":true}'

        with mock.patch.object(hybrid_gateway, "GPU_LOCK", Path(r"G:\Games-dev\Assets\_Pipeline\_nonexistent_test_gpu.lock")):
            ctrl.execute_chat_completion(
                {"model": "m", "messages": [{"role": "user", "content": "t"}]},
                timeout_sec=12.5,
                request_fn=check_timeout,
            )
        self.assertEqual(seen_timeouts, [12.5])
        with mock.patch.object(hybrid_gateway.HybridRouteController, "_tcp_reachable", return_value=False):
            snap = ctrl.status_snapshot()
        self.assertIn("upstreams", snap)
        self.assertEqual(len(snap["upstreams"]), 3)
        local_u = snap["upstreams"][0]
        self.assertTrue(local_u["configured"])
        self.assertFalse(local_u["reachable"])
        self.assertFalse(local_u["available"])
        self.assertIsNone(snap["upstreams"][1]["reachable"])
        self.assertTrue(callable(hybrid_gateway.route_unified_ai))
        self.assertTrue(callable(ctrl.pick_upstream))


class TestGate2GpuResourceControl(unittest.TestCase):
    def test_2a_two_competing_processes_cannot_hold_lock_simultaneously(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            unhealthy_path = Path(td) / "gpu_unhealthy.json"
            ready_file = Path(td) / "ready.flag"
            release_file = Path(td) / "release.flag"
            helper_code = (
                "import sys, time; from pathlib import Path; "
                f"sys.path.insert(0, {str(PIPE_DIR)!r}); import studio_core; "
                f"lp = Path({str(lock_path)!r}); "
                "ok, note = studio_core.acquire_lock(lp, 'child_proc'); "
                "assert ok, note; "
                f"Path({str(ready_file)!r}).write_text('1'); "
                f"t0=time.time()\nwhile not Path({str(release_file)!r}).exists() and time.time()-t0 < 10: time.sleep(0.05)\n"
                "studio_core.release_lock(lp)"
            )
            proc = subprocess.Popen([sys.executable, "-c", helper_code])
            try:
                t0 = time.time()
                while not ready_file.exists() and time.time() - t0 < 5.0:
                    time.sleep(0.05)
                self.assertTrue(ready_file.exists(), "Isolated lock-holder subprocess did not acquire lock")
                with (
                    mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                    mock.patch.object(gpu_guard, "port_open", return_value=False),
                ):
                    with self.assertRaises(gpu_guard.GpuBusyError):
                        with gpu_guard.gpu_job(owner="competing_parent", lock_path=lock_path):
                            pass
                release_file.write_text("1")
                proc.wait(timeout=5)
                self.assertEqual(proc.returncode, 0)
                self.assertFalse(lock_path.exists())
                # Now parent can acquire and cleanly release
                with (
                    mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                    mock.patch.object(gpu_guard, "port_open", return_value=False),
                ):
                    with gpu_guard.gpu_job(owner="competing_parent", lock_path=lock_path):
                        self.assertTrue(lock_path.exists())
                self.assertFalse(lock_path.exists())
            finally:
                if proc.poll() is None:
                    proc.kill()

    def test_2b_stale_lock_recovery_does_not_terminate_unrelated_process(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            # Write dead PID (999999) in studio_core JSON format -> stale lock recovered safely
            lock_path.write_text(json.dumps({"pid": 999999, "owner": "dead_worker"}), encoding="utf-8")
            ok, note = studio_core.acquire_lock(lock_path, "fresh_owner")
            self.assertTrue(ok, note)
            self.assertEqual(studio_core._read_lock_info(lock_path)[0], os.getpid())
            studio_core.release_lock(lock_path)

            # Write live unrelated process PID (parent process) -> MUST NOT kill it, MUST refuse
            ppid = os.getppid()
            lock_path.write_text(json.dumps({"pid": ppid, "owner": "unrelated_live"}), encoding="utf-8")
            ok2, note2 = studio_core.acquire_lock(lock_path, "intruder")
            self.assertFalse(ok2, f"Expected refusal for live unrelated PID {ppid}, got: {note2}")
            self.assertTrue(studio_core._pid_is_alive(ppid))
            lock_path.unlink(missing_ok=True)

    def test_2c_gpu_entrypoints_use_shared_guard(self) -> None:
        files = [
            PROJECT_ROOT / "control_center.py",
            PIPE_DIR / "studio_gallery_server.py",
            PROJECT_ROOT / "tools" / "semantic_classifier.py",
            PROJECT_ROOT / "tools" / "reprocess_queue_worker.py",
            PROJECT_ROOT / "tools" / "comfyui_hunyuan_paint.py",
            PROJECT_ROOT / "run_3d_team.py",
            PROJECT_ROOT / "tools" / "batch_studio_factory.py",
        ]
        for f in files:
            txt = f.read_text(encoding="utf-8", errors="replace")
            self.assertIn("gpu_job", txt, f"{f.name} does not use shared gpu_guard.gpu_job")

    def test_2d_nested_managed_and_direct_cli_no_deadlock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_path = Path(td) / "gpu.lock"
            unhealthy_path = Path(td) / "gpu_unhealthy.json"
            with (
                mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                mock.patch.object(gpu_guard, "port_open", return_value=False),
                mock.patch.object(gpu_guard, "comfy_free", return_value={"ok": True}) as mock_free,
            ):
                # Outer managed caller (e.g. Gallery / Queue Worker) acquires lock once
                with gpu_guard.gpu_job(owner="managed_outer", uses_comfyui=False, lock_path=lock_path) as outer:
                    self.assertTrue(outer["acquired"])
                    self.assertTrue(lock_path.exists())
                    # Inner tool (e.g. comfyui_hunyuan_paint or run_blender_factory_worker) inherits without deadlock!
                    with gpu_guard.gpu_job(owner="inner_tool", uses_comfyui=True, lock_path=lock_path) as inner:
                        self.assertFalse(inner["acquired"])
                        self.assertEqual(inner["lock_note"], "inherited_in_process")
                    # Outer lock MUST still be held until outer exits!
                    self.assertTrue(lock_path.exists())
                # Outer exited -> lock cleanly released; comfy_free called exactly once (for inner uses_comfyui=True)
                self.assertFalse(lock_path.exists())
                mock_free.assert_called_once()


class TestGate3ReprocessQueueWorker(unittest.TestCase):
    def _seed_4stages(self, db: Path, aid: str, locked: int = 0) -> None:
        conn = sqlite3.connect(str(db))
        conn.execute(
            "INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES (?, ?, '3D_Asset', '', ?)",
            (aid, f"Asset_{aid}", locked),
        )
        conn.executemany(
            "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?, 'queued', '2026-12-06', '2026-12-06')",
            [
                (aid, "regenerate_preview", 1, "stage4"),
                (aid, "hunyuan_paint", 1, "stage3"),
                (aid, "factory_rerun_cleanup", 2, "stage2"),
                (aid, "professional_rerig", 3, "stage1"),
            ],
        )
        conn.commit()
        conn.close()

    def test_3a_complete_4stage_synthetic_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            self._seed_4stages(db, "syn_full")
            ran: list[str] = []
            res = reprocess_queue_worker.run_worker_batch(
                db_path=db,
                limit=10,
                max_retries=2,
                executor_fn=lambda t: (ran.append(t["action"]), {"ok": True})[1],
                use_gpu_guard=False,
            )
            self.assertEqual(ran, ["professional_rerig", "factory_rerun_cleanup", "hunyuan_paint", "regenerate_preview"])
            self.assertEqual(res["completed"], 4)
            conn = sqlite3.connect(str(db))
            statuses = dict(conn.execute("SELECT action, status FROM reprocess_queue WHERE asset_id='syn_full'").fetchall())
            runs = conn.execute("SELECT COUNT(*) FROM reprocess_queue_runs WHERE asset_id='syn_full' AND status='completed'").fetchone()[0]
            conn.close()
            self.assertTrue(all(v == "completed" for v in statuses.values()))
            self.assertEqual(runs, 4)

    def test_3b_stage_failure_blocking_matrix(self) -> None:
        # 1) Failed Rig blocks Topology, Materials, Preview
        # 2) Failed Topology blocks Materials, Preview
        # 3) Failed Materials blocks Preview
        cases = [
            ("fail_rig", "professional_rerig", ["professional_rerig", "professional_rerig"]),
            ("fail_topo", "factory_rerun_cleanup", ["professional_rerig", "factory_rerun_cleanup", "factory_rerun_cleanup"]),
            ("fail_mat", "hunyuan_paint", ["professional_rerig", "factory_rerun_cleanup", "hunyuan_paint", "hunyuan_paint"]),
        ]
        for aid, fail_action, expected_seq in cases:
            with tempfile.TemporaryDirectory() as td:
                db = _make_temp_db(td)
                self._seed_4stages(db, aid)
                ran: list[str] = []

                def exec_fn(task: dict, _fa=fail_action, _ran=ran) -> dict:
                    _ran.append(task["action"])
                    if task["action"] == _fa:
                        return {"ok": False, "error": f"FAIL_{_fa}"}
                    return {"ok": True}

                reprocess_queue_worker.run_worker_batch(
                    db_path=db, limit=10, max_retries=2, executor_fn=exec_fn, use_gpu_guard=False
                )
                self.assertEqual(ran, expected_seq, f"Wrong execution sequence for {aid}")
                conn = sqlite3.connect(str(db))
                st = dict(conn.execute("SELECT action, status FROM reprocess_queue WHERE asset_id=?", (aid,)).fetchall())
                conn.close()
                self.assertEqual(st[fail_action], "failed")
                self.assertEqual(st["regenerate_preview"], "queued")  # NEVER ran or completed!

    def test_3c_restart_recovery_and_independent_assets_and_locked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.executemany(
                "INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES (?, ?, '3D_Asset', '', ?)",
                [("asset_x", "X", 0), ("asset_y", "Y", 0), ("asset_locked", "L", 1)],
            )
            conn.executemany(
                "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?,?, '2026-12-06', '2026-12-06')",
                [
                    ("asset_x", "regenerate_preview", 1, "interrupted", "in_progress"),
                    ("asset_y", "regenerate_preview", 1, "ready", "queued"),
                    ("asset_locked", "regenerate_preview", 1, "locked", "queued"),
                ],
            )
            conn.commit()
            conn.close()

            # Simulate worker restart: recovers asset_x from in_progress -> queued and processes both asset_x & asset_y, skipping asset_locked
            ran: list[str] = []
            res = reprocess_queue_worker.run_worker_batch(
                db_path=db,
                limit=5,
                max_retries=2,
                executor_fn=lambda t: (ran.append(t["asset_id"]), {"ok": True})[1],
                use_gpu_guard=False,
            )
            self.assertEqual(res["recovered_interrupted"], 1)
            self.assertEqual(sorted(ran), ["asset_x", "asset_y"])

            # Verify independent concurrent processing of two different assets succeeds
            t_done: list[str] = []

            def run_one(aid: str):
                r = reprocess_queue_worker.process_one_task(
                    {"asset_id": aid, "action": "regenerate_preview"},
                    db_path=db,
                    dry_run=True,
                    use_gpu_guard=False,
                )
                if r["ok"]:
                    t_done.append(aid)

            t1 = threading.Thread(target=run_one, args=("asset_x",))
            t2 = threading.Thread(target=run_one, args=("asset_y",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()
            self.assertEqual(sorted(t_done), ["asset_x", "asset_y"])


class TestGate4SemanticClassifier(unittest.TestCase):
    def test_4a_cache_unload_gateway_and_deterministic_fallback_and_db_safety(self) -> None:
        semantic_classifier.unload_models()
        # Verify cache avoids repeated loading
        semantic_classifier._MODEL_CACHE["siglip2:test-id"] = ("proc", "mdl", "cpu")
        self.assertEqual(semantic_classifier._get_siglip2("test-id"), ("proc", "mdl", "cpu"))
        semantic_classifier.unload_models()
        self.assertEqual(semantic_classifier._MODEL_CACHE, {})

        # Gateway fallback (mocked HTTP 200 from 8788)
        fake_resp = mock.MagicMock()
        fake_resp.read.return_value = json.dumps(
            {"choices": [{"message": {"content": '{"top_theme": "Fantasy/Medieval", "top_role": "sword"}'}}]}
        ).encode("utf-8")
        fake_resp.__enter__.return_value = fake_resp
        with mock.patch("urllib.request.urlopen", return_value=fake_resp):
            gw = semantic_classifier._gateway_text_fallback("Iron Broadsword")
        self.assertTrue(gw["ok"])
        self.assertEqual(gw["provider"], "hybrid_gateway_8788")
        self.assertEqual(gw["top_theme"], "Fantasy/Medieval")

        # Deterministic fallback when both local and gateway are unavailable
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            det = semantic_classifier._gateway_text_fallback("Cyberpunk Mech Laser")
        self.assertTrue(det["ok"])
        self.assertEqual(det["provider"], "deterministic_keyword_fallback")
        self.assertEqual(det["top_theme"], "Sci-Fi")

        # Approved write path + manual_user_locked=1 protection on temp DB
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, preview_rel, manual_user_locked) VALUES ('l1', 'Locked', '3D_Asset', '', 'dummy.png', 1)")
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('u1', 'Unlocked', '3D_Asset', '', 0)")
            conn.commit()
            conn.close()
            r_locked = semantic_classifier.fix_asset_tags_in_db("l1", db_path=db)
            self.assertFalse(r_locked.get("ok"))
            self.assertIn("LOCKED", str(r_locked.get("error", "")).upper())
            ro = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
            l_row = ro.execute("SELECT themes_json, role FROM assets WHERE asset_id='l1'").fetchone()
            ro.close()
            self.assertIsNone(l_row[0])  # locked asset untouched!


class TestGate5PersistentTxtai(unittest.TestCase):
    def test_5a_isolated_instance_health_restart_and_cpu_only(self) -> None:
        # Spin up an isolated test HTTP server on ephemeral port 0 (does NOT touch production 8789)
        fake_emb = mock.MagicMock()
        fake_emb.search.return_value = [("a_100", 0.88)]
        eng = txtai_search_service.PersistentTxtaiEngine()
        eng._emb = fake_emb
        eng._loaded_at = time.time()

        with mock.patch.object(txtai_search_service, "ENGINE", eng):
            srv = ThreadingHTTPServer(("127.0.0.1", 0), txtai_search_service.TxtaiHandler)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    h = json.loads(r.read())
                self.assertTrue(h["loaded"])
                self.assertEqual(h["device"], "cpu")
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/search?q=sword&limit=5", timeout=2) as r:
                    s = json.loads(r.read())
                self.assertTrue(s["ok"])
                self.assertEqual(s["ids"], ["a_100"])
            finally:
                srv.shutdown()
                srv.server_close()

            # Controlled restart on new ephemeral port -> recovers cleanly
            srv2 = ThreadingHTTPServer(("127.0.0.1", 0), txtai_search_service.TxtaiHandler)
            port2 = srv2.server_address[1]
            th2 = threading.Thread(target=srv2.serve_forever, daemon=True)
            th2.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port2}/health", timeout=2) as r:
                    h2 = json.loads(r.read())
                self.assertTrue(h2["ok"])
            finally:
                srv2.shutdown()
                srv2.server_close()

    def test_5b_fast_fallback_when_txtai_unavailable_and_schema_compat(self) -> None:
        # Point unified_search at closed port 19999 -> must fail fast (<3s) and fall back to FTS5 + BM25
        t0 = time.time()
        out = unified_search.unified_search(
            "magnum",
            mode="hybrid",
            limit=5,
            semantic_fn=lambda q, lim: unified_search._default_semantic(q, lim, service_url="http://127.0.0.1:19999"),
        )
        elapsed = time.time() - t0
        self.assertTrue(out["ok"])
        self.assertLess(elapsed, 3.0)
        self.assertIn("fts5", out["engines_used"])
        self.assertIn("scene_bm25", out["engines_used"])
        self.assertIn("txtai", out["engines_unavailable"])
        # Result structure compatibility
        for key in ("ok", "query", "mode", "count", "ids", "results", "engines_used", "engines_unavailable"):
            self.assertIn(key, out)

    def test_5c_start_all_services_txtai_idempotent_and_cpu_only(self) -> None:
        import start_all_services

        # Already running -> does NOT spawn duplicate
        with (
            mock.patch.object(start_all_services, "_port_open", return_value=True),
            mock.patch.object(start_all_services, "_http_healthy", return_value=True),
            mock.patch.object(start_all_services, "_spawn_silent") as mock_spawn,
        ):
            r1 = start_all_services.ensure_txtai_search_service()
            self.assertFalse(r1["started"])
            self.assertTrue(r1["already_running"])
            mock_spawn.assert_not_called()

        # Not running -> spawns once with CUDA_VISIBLE_DEVICES=""
        with (
            mock.patch.object(start_all_services, "_port_open", return_value=False),
            mock.patch.object(start_all_services, "_proc_running", return_value=False),
            mock.patch.object(start_all_services, "_spawn_silent", return_value=4242) as mock_spawn2,
        ):
            r2 = start_all_services.ensure_txtai_search_service()
            self.assertTrue(r2["started"])
            self.assertEqual(r2["device"], "cpu")
            mock_spawn2.assert_called_once()
            passed_env = mock_spawn2.call_args.kwargs.get("env") or {}
            self.assertEqual(passed_env.get("CUDA_VISIBLE_DEVICES"), "")


class TestGate6IntegrationAndSafety(unittest.TestCase):
    def test_6a_live_gallery_search_and_control_center_reporting(self) -> None:
        with urllib.request.urlopen("http://127.0.0.1:8765/api/search?mode=hybrid&q=magnum&limit=3", timeout=5) as r:
            gs = json.loads(r.read())
        self.assertTrue(gs["ok"])
        self.assertIn("txtai", gs["engines_used"])

        with urllib.request.urlopen("http://127.0.0.1:8787/api/status", timeout=5) as r:
            cc = json.loads(r.read())
        self.assertIn("txtai_search_service", cc.get("services", {}))
        self.assertTrue(cc["services"]["txtai_search_service"]["running"])
        self.assertIn("reprocess_worker", cc.get("dispatches", {}))

    def test_6b_production_db_safety_queue_unchanged_and_gpu_lock_free(self) -> None:
        ro = sqlite3.connect("file:G:/Games-dev/Assets/_Pipeline/knowledge.db?mode=ro", uri=True)
        try:
            self.assertEqual(ro.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(ro.execute("SELECT COUNT(*) FROM assets").fetchone()[0], 3131)
            q_rows = ro.execute("SELECT status, COUNT(*) FROM reprocess_queue GROUP BY status").fetchall()
            self.assertEqual(q_rows, [("queued", 975)])
        finally:
            ro.close()
        self.assertFalse(gpu_guard.GPU_LOCK.exists())


if __name__ == "__main__":
    unittest.main()
