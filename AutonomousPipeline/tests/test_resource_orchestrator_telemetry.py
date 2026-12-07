"""Regression tests for resource-orchestrator outcome telemetry."""
from __future__ import annotations

import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import resource_orchestrator


class TestRunOrchestratedJobTelemetry(unittest.TestCase):
    def setUp(self):
        self.preflight = {
            "ok": True,
            "state": "READY",
            "resources": {
                "vram_free_mb": 6000,
                "ram_free_mb": 12000,
            },
        }

    def _guard(self):
        @contextmanager
        def gpu_job(**_kwargs):
            yield {}
        return gpu_job

    def test_success_records_completion_and_returns_result(self):
        records = []
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=self.preflight),
            mock.patch.object(resource_orchestrator.gpu_guard, "gpu_job", self._guard()),
            mock.patch.object(resource_orchestrator, "sample_live_resources", return_value={
                "vram_free_mb": 5000, "ram_free_mb": 10000,
            }),
            mock.patch.object(resource_orchestrator, "_append_telemetry", side_effect=lambda record, _path: records.append(record)),
        ):
            result = resource_orchestrator.run_orchestrated_job("game_asset_prep", lambda: "output")

        self.assertTrue(result["ok"])
        self.assertEqual(result["result"], "output")
        self.assertEqual(records[0]["event"], "job_completed")

    def test_workload_exception_records_failure_and_is_reraised(self):
        records = []
        failure = RuntimeError("worker crashed")
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=self.preflight),
            mock.patch.object(resource_orchestrator.gpu_guard, "gpu_job", self._guard()),
            mock.patch.object(resource_orchestrator, "sample_live_resources", return_value={
                "vram_free_mb": 5500, "ram_free_mb": 11000,
            }),
            mock.patch.object(resource_orchestrator, "_append_telemetry", side_effect=lambda record, _path: records.append(record)),
        ):
            with self.assertRaisesRegex(RuntimeError, "worker crashed") as raised:
                resource_orchestrator.run_orchestrated_job(
                    "game_asset_prep",
                    lambda: (_ for _ in ()).throw(failure),
                )

        self.assertIs(raised.exception, failure)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["event"], "job_failed")
        self.assertEqual(records[0]["error_type"], "RuntimeError")
        self.assertEqual(records[0]["error"], "worker crashed")

    def test_pre_guarded_workload_skips_nested_gpu_guard_but_keeps_telemetry(self):
        records = []
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=self.preflight),
            mock.patch.object(
                resource_orchestrator.gpu_guard,
                "gpu_job",
                side_effect=AssertionError("orchestrator must not acquire a nested GPU guard"),
            ) as nested_guard,
            mock.patch.object(resource_orchestrator, "sample_live_resources", return_value={
                "vram_free_mb": 5100, "ram_free_mb": 10500,
            }),
            mock.patch.object(resource_orchestrator, "_append_telemetry", side_effect=lambda record, _path: records.append(record)),
        ):
            result = resource_orchestrator.run_orchestrated_job(
                "blender_headless_geometry",
                lambda: "already-guarded",
                manage_gpu_guard=False,
            )

        nested_guard.assert_not_called()
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"], "already-guarded")
        self.assertEqual(records[0]["event"], "job_completed")

    def test_success_is_preserved_when_telemetry_write_fails(self):
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=self.preflight),
            mock.patch.object(resource_orchestrator.gpu_guard, "gpu_job", self._guard()),
            mock.patch.object(resource_orchestrator, "sample_live_resources", return_value={
                "vram_free_mb": 5000, "ram_free_mb": 10000,
            }),
            mock.patch.object(
                resource_orchestrator,
                "_append_telemetry",
                side_effect=OSError("disk unavailable"),
            ),
        ):
            result = resource_orchestrator.run_orchestrated_job("game_asset_prep", lambda: "output")

        self.assertTrue(result["ok"])
        self.assertEqual(result["result"], "output")
        self.assertIn("disk unavailable", result["telemetry_warning"])

    def test_preflight_block_is_preserved_when_telemetry_write_fails(self):
        blocked = {
            "ok": False,
            "state": "BLOCKED_INSUFFICIENT_RAM",
            "reason": "Not enough free RAM.",
        }
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=blocked),
            mock.patch.object(
                resource_orchestrator,
                "_append_telemetry",
                side_effect=OSError("disk unavailable"),
            ),
        ):
            result = resource_orchestrator.run_orchestrated_job(
                "game_asset_prep",
                lambda: self.fail("blocked workload must not run"),
            )

        self.assertFalse(result["ok"])
        self.assertEqual(result["state"], "BLOCKED_INSUFFICIENT_RAM")
        self.assertIn("disk unavailable", result["telemetry_warning"])

    def test_telemetry_failure_does_not_mask_original_workload_exception(self):
        failure = RuntimeError("original failure")
        with (
            mock.patch.object(resource_orchestrator, "preflight_check", return_value=self.preflight),
            mock.patch.object(resource_orchestrator.gpu_guard, "gpu_job", self._guard()),
            mock.patch.object(resource_orchestrator, "sample_live_resources", return_value={}),
            mock.patch.object(resource_orchestrator, "_append_telemetry", side_effect=OSError("disk unavailable")),
        ):
            with self.assertRaisesRegex(RuntimeError, "original failure") as raised:
                resource_orchestrator.run_orchestrated_job(
                    "game_asset_prep",
                    lambda: (_ for _ in ()).throw(failure),
                )

        self.assertIs(raised.exception, failure)


if __name__ == "__main__":
    unittest.main()
