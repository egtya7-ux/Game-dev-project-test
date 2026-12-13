"""Deterministic unit tests for Central Hybrid Resource Orchestrator.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools import resource_orchestrator as ro  # noqa: E402


class TestResourceOrchestrator(unittest.TestCase):
    """Verify dynamic VRAM/RAM preflight, license gates, external-server gates, and live telemetry."""

    def test_01_trellis_and_skintokens_blocked_as_external_server_only(self) -> None:
        fake_res = {"vram_free_mb": 7500, "ram_free_mb": 20000, "gpu_lock_held": False, "unity_port_open": False}
        for wid in ("trellis", "skintokens", "gvhmr"):
            res = ro.preflight_check(wid, resources=fake_res, allow_non_commercial=True)
            self.assertFalse(res["ok"])
            self.assertEqual(res["state"], "EXTERNAL_SERVER_ONLY")

    def test_02_hunyuan3d_license_is_accepted_but_low_vram_is_still_guarded(self) -> None:
        fake_res = {"vram_free_mb": 6500, "ram_free_mb": 18000, "gpu_lock_held": False, "unity_port_open": False}
        profile = ro.BACKBONE_PROFILES["hunyuan3d_paint"]
        self.assertTrue(profile.commercial_cleared)
        self.assertEqual(profile.classification, "LICENSE_ACCEPTED_SUBJECT_TO_TERMS")
        allowed = ro.preflight_check("hunyuan3d_paint", resources=fake_res, allow_non_commercial=False)
        self.assertTrue(allowed["ok"])
        self.assertEqual(allowed["state"], "READY_WITH_LOWVRAM_OFFLOAD")

    def test_03_dynamic_vram_and_ram_and_unity_gates(self) -> None:
        low_vram = {"vram_free_mb": 3000, "ram_free_mb": 18000, "gpu_lock_held": False, "unity_port_open": False}
        self.assertEqual(ro.preflight_check("flux1_schnell_q4", resources=low_vram)["state"], "BLOCKED_INSUFFICIENT_VRAM")

        low_ram = {"vram_free_mb": 6500, "ram_free_mb": 4000, "gpu_lock_held": False, "unity_port_open": False}
        self.assertEqual(ro.preflight_check("flux1_schnell_q4", resources=low_ram)["state"], "BLOCKED_INSUFFICIENT_RAM")

        unity_open = {"vram_free_mb": 6500, "ram_free_mb": 18000, "gpu_lock_held": False, "unity_port_open": True}
        self.assertEqual(ro.preflight_check("flux1_schnell_q4", resources=unity_open)["state"], "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS")

        lock_held = {"vram_free_mb": 6500, "ram_free_mb": 18000, "gpu_lock_held": True, "unity_port_open": False}
        self.assertEqual(ro.preflight_check("flux1_schnell_q4", resources=lock_held)["state"], "BLOCKED_GPU_LOCK_HELD")

    def test_blender_headless_profile_enforces_ram_gpu_lock_and_unity_gates(self) -> None:
        profile = ro.BACKBONE_PROFILES["blender_headless_geometry"]
        self.assertEqual(profile.min_free_ram_mb, 2048)
        self.assertEqual(profile.min_vram_mb, 0)
        self.assertTrue(profile.sequential_only)
        self.assertTrue(profile.requires_unity_stopped)
        self.assertFalse(profile.uses_comfyui)

        enough_resources = {
            "vram_free_mb": 0,
            "ram_free_mb": 8192,
            "gpu_lock_held": False,
            "unity_port_open": False,
        }
        self.assertEqual(
            ro.preflight_check("blender_headless_geometry", resources=enough_resources)["state"],
            "READY",
        )

        lock_held = {**enough_resources, "gpu_lock_held": True}
        self.assertEqual(
            ro.preflight_check("blender_headless_geometry", resources=lock_held)["state"],
            "BLOCKED_GPU_LOCK_HELD",
        )

        unity_open = {**enough_resources, "unity_port_open": True}
        self.assertEqual(
            ro.preflight_check("blender_headless_geometry", resources=unity_open)["state"],
            "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS",
        )

    def test_blender_studio_factory_profile_requires_license_opt_in(self) -> None:
        profile = ro.BACKBONE_PROFILES["blender_studio_factory"]
        self.assertFalse(profile.commercial_cleared)
        self.assertIn("models.supervisor_model", profile.model_license)

        fake_resources = {
            "vram_free_mb": 0,
            "ram_free_mb": 8192,
            "gpu_lock_held": False,
            "unity_port_open": False,
        }
        blocked = ro.preflight_check(
            "blender_studio_factory",
            resources=fake_resources,
            allow_non_commercial=False,
        )
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["state"], "LICENSE_REVIEW_REQUIRED")

        opted_in = ro.preflight_check(
            "blender_studio_factory",
            resources=fake_resources,
            allow_non_commercial=True,
        )
        self.assertTrue(opted_in["ok"])

    def test_strict_original_relink_requires_license_opt_in_and_resources(self) -> None:
        profile = ro.BACKBONE_PROFILES["strict_original_relink"]
        self.assertEqual(profile.min_free_ram_mb, 4096)
        self.assertEqual(profile.min_vram_mb, 0)
        self.assertTrue(profile.sequential_only)
        self.assertTrue(profile.requires_unity_stopped)
        self.assertFalse(profile.commercial_cleared)

        ready = {
            "vram_free_mb": 0,
            "ram_free_mb": 8192,
            "gpu_lock_held": False,
            "unity_port_open": False,
        }
        blocked_license = ro.preflight_check(
            "strict_original_relink",
            resources=ready,
            allow_non_commercial=False,
        )
        self.assertFalse(blocked_license["ok"])
        self.assertEqual(blocked_license["state"], "LICENSE_REVIEW_REQUIRED")

        allowed_rnd = ro.preflight_check(
            "strict_original_relink",
            resources=ready,
            allow_non_commercial=True,
        )
        self.assertTrue(allowed_rnd["ok"])
        self.assertEqual(allowed_rnd["state"], "READY")

        low_ram = {**ready, "ram_free_mb": 4095}
        self.assertEqual(
            ro.preflight_check(
                "strict_original_relink",
                resources=low_ram,
                allow_non_commercial=True,
            )["state"],
            "BLOCKED_INSUFFICIENT_RAM",
        )

        unity_open = {**ready, "unity_port_open": True}
        self.assertEqual(
            ro.preflight_check(
                "strict_original_relink",
                resources=unity_open,
                allow_non_commercial=True,
            )["state"],
            "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS",
        )

        lock_held = {**ready, "gpu_lock_held": True}
        self.assertEqual(
            ro.preflight_check(
                "strict_original_relink",
                resources=lock_held,
                allow_non_commercial=True,
            )["state"],
            "BLOCKED_GPU_LOCK_HELD",
        )

    def test_blender_qa_certification_profile_enforces_resource_gates(self) -> None:
        profile = ro.BACKBONE_PROFILES["blender_qa_certification"]
        self.assertEqual(profile.min_free_ram_mb, 4096)
        self.assertEqual(profile.min_vram_mb, 0)
        self.assertTrue(profile.sequential_only)
        self.assertTrue(profile.requires_unity_stopped)

        ready = {
            "vram_free_mb": 0,
            "ram_free_mb": 8192,
            "gpu_lock_held": False,
            "unity_port_open": False,
        }
        self.assertEqual(
            ro.preflight_check("blender_qa_certification", resources=ready)["state"],
            "READY",
        )

        low_ram = {**ready, "ram_free_mb": 4095}
        self.assertEqual(
            ro.preflight_check("blender_qa_certification", resources=low_ram)["state"],
            "BLOCKED_INSUFFICIENT_RAM",
        )

        lock_held = {**ready, "gpu_lock_held": True}
        self.assertEqual(
            ro.preflight_check("blender_qa_certification", resources=lock_held)["state"],
            "BLOCKED_GPU_LOCK_HELD",
        )

        unity_open = {**ready, "unity_port_open": True}
        self.assertEqual(
            ro.preflight_check("blender_qa_certification", resources=unity_open)["state"],
            "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS",
        )

    def test_three_d_team_factory_profile_enforces_license_and_resource_gates(self) -> None:
        profile = ro.BACKBONE_PROFILES["three_d_team_factory"]
        self.assertFalse(profile.commercial_cleared)
        self.assertEqual(profile.min_free_ram_mb, 4096)
        self.assertEqual(profile.min_vram_mb, 0)
        self.assertTrue(profile.sequential_only)
        self.assertTrue(profile.requires_unity_stopped)

        ready = {
            "vram_free_mb": 0,
            "ram_free_mb": 8192,
            "gpu_lock_held": False,
            "unity_port_open": False,
        }
        blocked = ro.preflight_check(
            "three_d_team_factory",
            resources=ready,
            allow_non_commercial=False,
        )
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["state"], "LICENSE_REVIEW_REQUIRED")

        opted_in = ro.preflight_check(
            "three_d_team_factory",
            resources=ready,
            allow_non_commercial=True,
        )
        self.assertTrue(opted_in["ok"])
        self.assertEqual(opted_in["state"], "READY")

        low_ram = {**ready, "ram_free_mb": 4095}
        self.assertEqual(
            ro.preflight_check(
                "three_d_team_factory",
                resources=low_ram,
                allow_non_commercial=True,
            )["state"],
            "BLOCKED_INSUFFICIENT_RAM",
        )

        lock_held = {**ready, "gpu_lock_held": True}
        self.assertEqual(
            ro.preflight_check(
                "three_d_team_factory",
                resources=lock_held,
                allow_non_commercial=True,
            )["state"],
            "BLOCKED_GPU_LOCK_HELD",
        )

        unity_open = {**ready, "unity_port_open": True}
        self.assertEqual(
            ro.preflight_check(
                "three_d_team_factory",
                resources=unity_open,
                allow_non_commercial=True,
            )["state"],
            "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS",
        )

    def test_execution_context_is_returned_and_written_to_telemetry(self) -> None:
        context = {
            "routing_mode": "legacy_unqualified",
            "models": [
                {"role": "vision_qa", "provider": "ollama", "model_id": "vision-model"}
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "telemetry.jsonl"
            ready = {
                "ok": True,
                "state": "READY",
                "resources": {"vram_free_mb": 0, "ram_free_mb": 8192},
            }
            from contextlib import contextmanager

            @contextmanager
            def fake_gpu_job(**_kwargs):
                yield {"owner": "test"}

            with (
                mock.patch.object(ro, "preflight_check", return_value=ready),
                mock.patch.object(ro.gpu_guard, "gpu_job", side_effect=fake_gpu_job),
                mock.patch.object(ro, "sample_live_resources", return_value={
                    "vram_free_mb": 0, "ram_free_mb": 8192,
                }),
            ):
                result = ro.run_orchestrated_job(
                    "game_asset_prep",
                    lambda: {"status": "ok"},
                    telemetry_path=log_file,
                    execution_context=context,
                )
            self.assertEqual(result["execution_context"], context)
            record = json.loads(log_file.read_text(encoding="utf-8").strip())
            self.assertEqual(record["execution_context"], context)

    def test_04_live_resource_sampling_and_cpu_orchestrated_job_telemetry(self) -> None:
        live = ro.sample_live_resources()
        self.assertGreater(live["vram_total_mb"], 0)
        self.assertGreater(live["ram_total_mb"], 0)
        with tempfile.TemporaryDirectory() as tmp:
            log_file = Path(tmp) / "telemetry.jsonl"
            out = ro.run_orchestrated_job("game_asset_prep", lambda: {"status": "ok"}, telemetry_path=log_file)
            self.assertTrue(out["ok"], msg=out)
            self.assertEqual(out["result"], {"status": "ok"})
            lines = log_file.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            rec = json.loads(lines[0])
            self.assertEqual(rec["workload_id"], "game_asset_prep")
            self.assertEqual(rec["event"], "job_completed")


if __name__ == "__main__":
    unittest.main()
