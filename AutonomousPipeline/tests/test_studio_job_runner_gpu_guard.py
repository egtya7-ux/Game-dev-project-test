"""Regression tests for guarded headless Blender jobs in the studio job runner."""
from __future__ import annotations

import subprocess
import sys
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import resource_orchestrator, studio_job_runner


class TestMeshOperationDispatch(unittest.TestCase):
    def test_lod_engine_selection_routes_to_lod_optimizer(self):
        with (
            mock.patch.object(studio_job_runner, "start_mesh_optimize_job", return_value={"id": "opt-job"}) as optimize,
            mock.patch.object(studio_job_runner, "start_mesh_cleanup_smooth_job") as cleanup,
        ):
            result = studio_job_runner.start_mesh_operation_job("asset-1", "blender_lod_meshopt")

        self.assertEqual(result, {"id": "opt-job"})
        optimize.assert_called_once_with(asset_id="asset-1", generate_lods=True, compress_glb=True)
        cleanup.assert_not_called()

    def test_smooth_uv_selection_and_legacy_request_route_to_cleanup(self):
        for model_id in ("blender_smooth_uv", ""):
            with (
                mock.patch.object(
                    studio_job_runner,
                    "start_mesh_cleanup_smooth_job",
                    return_value={"id": "cleanup-job"},
                ) as cleanup,
                mock.patch.object(studio_job_runner, "start_mesh_optimize_job") as optimize,
            ):
                result = studio_job_runner.start_mesh_operation_job("asset-1", model_id)

            self.assertEqual(result, {"id": "cleanup-job"})
            cleanup.assert_called_once_with(asset_id="asset-1")
            optimize.assert_not_called()

    def test_unknown_mesh_model_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported mesh operation model"):
            studio_job_runner.start_mesh_operation_job("asset-1", "unknown-engine")

    def test_mesh_optimizer_requests_meshopt_compression(self):
        source = Path("vehicle.glb")
        output = Path("vehicle_optimized.glb")

        with mock.patch.object(studio_job_runner, "GLTF_TRANSFORM_CMD", Path("gltf-transform.cmd")):
            command = studio_job_runner._gltf_optimize_command(source, output)

        self.assertEqual(
            command,
            ["gltf-transform.cmd", "optimize", "vehicle.glb", "vehicle_optimized.glb", "--compress", "meshopt"],
        )


class _FakeProcess:
    pid = 43210
    returncode = 0

    def __init__(self, communicate_result=("", "")):
        self.communicate_result = communicate_result
        self.communicate_calls = 0
        self.killed = False

    def communicate(self, timeout=None):
        self.communicate_calls += 1
        if isinstance(self.communicate_result, list):
            result = self.communicate_result.pop(0)
            if isinstance(result, BaseException):
                raise result
            return result
        return self.communicate_result

    def kill(self):
        self.killed = True


class TestGuardedBlenderRunner(unittest.TestCase):
    def _orchestrate_inline(self, calls):
        def run_orchestrated_job(workload_id, fn, **kwargs):
            calls.append((workload_id, kwargs))
            return {"ok": True, "result": fn()}
        return run_orchestrated_job

    def _fake_gpu_guard(self, registered, entered):
        @contextmanager
        def gpu_job(**kwargs):
            entered.append(kwargs)
            yield {"register_child": registered.append}

        module = types.ModuleType("tools.gpu_guard")
        module.gpu_job = gpu_job

        def comfy_free():
            entered.append({"comfy_free": True})
            return {"ok": True}

        module.comfy_free = comfy_free
        return module

    def test_blender_child_is_registered_inside_shared_gpu_guard(self):
        registered = []
        entered = []
        process = _FakeProcess(("done", ""))
        fake_guard = self._fake_gpu_guard(registered, entered)
        command = ["blender.exe", "-b", "--python", "cleanup.py"]

        orchestrator_calls = []
        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(
                resource_orchestrator,
                "run_orchestrated_job",
                side_effect=self._orchestrate_inline(orchestrator_calls),
            ),
            mock.patch.object(studio_job_runner.subprocess, "Popen", return_value=process) as popen,
        ):
            result = studio_job_runner._run_guarded_blender(
                command,
                owner="test:mesh-cleanup",
                timeout_sec=45,
            )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "done")
        self.assertEqual(registered, [process.pid])
        self.assertEqual(entered, [{"owner": "test:mesh-cleanup", "uses_comfyui": False}])
        self.assertEqual(orchestrator_calls, [("blender_headless_geometry", {"manage_gpu_guard": False})])
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], command)

    def test_timeout_kills_child_and_raises_timeout_error(self):
        registered = []
        entered = []
        command = ["blender.exe", "-b", "--python", "rig.py"]
        process = _FakeProcess([
            subprocess.TimeoutExpired(command, 30),
            ("", "terminated"),
        ])
        fake_guard = self._fake_gpu_guard(registered, entered)

        orchestrator_calls = []
        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(
                resource_orchestrator,
                "run_orchestrated_job",
                side_effect=self._orchestrate_inline(orchestrator_calls),
            ),
            mock.patch.object(studio_job_runner.subprocess, "Popen", return_value=process),
        ):
            with self.assertRaises(subprocess.TimeoutExpired):
                studio_job_runner._run_guarded_blender(
                    command,
                    owner="test:rigging",
                    timeout_sec=30,
                )

        self.assertTrue(process.killed)
        self.assertEqual(registered, [process.pid])
        self.assertEqual(process.communicate_calls, 2)

    def test_lock_acquisition_failure_prevents_blender_spawn(self):
        @contextmanager
        def blocked_gpu_job(**_kwargs):
            raise RuntimeError("GPU_LOCK_HELD")
            yield {}

        fake_guard = types.ModuleType("tools.gpu_guard")
        fake_guard.gpu_job = blocked_gpu_job
        fake_guard.comfy_free = lambda: {"ok": True}
        orchestrator_calls = []
        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(
                resource_orchestrator,
                "run_orchestrated_job",
                side_effect=self._orchestrate_inline(orchestrator_calls),
            ),
            mock.patch.object(studio_job_runner.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(RuntimeError, "GPU_LOCK_HELD"):
                studio_job_runner._run_guarded_blender(
                    ["blender.exe", "-b"],
                    owner="test:blocked",
                )

        popen.assert_not_called()

    def test_orchestrator_preflight_block_prevents_blender_spawn(self):
        fake_guard = self._fake_gpu_guard([], [])
        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(
                resource_orchestrator,
                "run_orchestrated_job",
                return_value={
                    "ok": False,
                    "state": "BLOCKED_INSUFFICIENT_RAM",
                    "reason": "not enough available RAM",
                },
            ) as orchestrated,
            mock.patch.object(studio_job_runner.subprocess, "Popen") as popen,
        ):
            with self.assertRaisesRegex(RuntimeError, "BLOCKED_INSUFFICIENT_RAM"):
                studio_job_runner._run_guarded_blender(
                    ["blender.exe", "-b"],
                    owner="test:preflight-block",
                )

        orchestrated.assert_called_once()
        args, kwargs = orchestrated.call_args
        self.assertEqual(args[0], "blender_headless_geometry")
        self.assertFalse(kwargs["manage_gpu_guard"])
        popen.assert_not_called()


class TestGuardedComfyRunner(unittest.TestCase):
    def test_comfy_prompt_is_queued_and_polled_inside_gpu_guard(self):
        entered = []
        events = []

        @contextmanager
        def gpu_job(**kwargs):
            entered.append(kwargs)
            events.append("lock_enter")
            try:
                yield {}
            finally:
                events.append("lock_exit")

        fake_guard = types.ModuleType("tools.gpu_guard")
        fake_guard.gpu_job = gpu_job
        fake_guard.comfy_free = lambda: {"ok": True}
        expected_outputs = [{"filename": "result.png"}]

        def queue(_graph):
            events.append("queue")
            return "prompt-123"

        def poll(job_id, prompt_id, out_dir, timeout_sec):
            events.append("poll")
            self.assertEqual(job_id, "job-123")
            self.assertEqual(prompt_id, "prompt-123")
            self.assertEqual(timeout_sec, 60)
            return expected_outputs

        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(studio_job_runner, "_comfy_queue_prompt", side_effect=queue),
            mock.patch.object(studio_job_runner, "_comfy_poll_until_done", side_effect=poll),
        ):
            result = studio_job_runner._run_guarded_comfy_prompt(
                "job-123",
                {"1": {"class_type": "TestNode"}},
                Path("output"),
                owner="test:comfy",
                timeout_sec=60,
            )

        self.assertEqual(result, expected_outputs)
        self.assertEqual(
            entered,
            [{"owner": "test:comfy", "uses_comfyui": True}],
        )
        self.assertEqual(events, ["lock_enter", "queue", "poll", "lock_exit"])


    def test_optional_comfy_cleanup_runs_inside_gpu_guard(self):
        entered = []
        events = []

        @contextmanager
        def gpu_job(**kwargs):
            entered.append(kwargs)
            events.append("lock_enter")
            try:
                yield {}
            finally:
                events.append("lock_exit")

        def comfy_free():
            events.append("free")
            return {"ok": True}

        fake_guard = types.ModuleType("tools.gpu_guard")
        fake_guard.gpu_job = gpu_job
        fake_guard.comfy_free = comfy_free

        with (
            mock.patch.dict(sys.modules, {"tools.gpu_guard": fake_guard}),
            mock.patch.object(studio_job_runner, "_comfy_queue_prompt", side_effect=lambda _graph: events.append("queue") or "prompt"),
            mock.patch.object(studio_job_runner, "_comfy_poll_until_done", side_effect=lambda *_a, **_k: []),
        ):
            studio_job_runner._run_guarded_comfy_prompt(
                "job",
                {},
                Path("output"),
                owner="test:pbr-reference",
                free_before=True,
            )

        self.assertEqual(events, ["lock_enter", "free", "queue", "lock_exit"])


if __name__ == "__main__":
    unittest.main()
