"""End-to-End Integration Tests for Games-dev Connected Studio Ecosystem.

Verifies that Gallery (8765), Control Center (8787), Hybrid Gateway (8788),
ComfyUI Hunyuan3D-2.1 (8188), mesh_optimizer (xatlas), and UnityAutoPrefabImporter
are all wired and healthy together.
"""

from __future__ import annotations

import json
import sys
import unittest
from unittest import mock
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.comfyui_hunyuan_paint import check_comfyui_hunyuan
from tools.mesh_optimizer import check_tools


def _http_json(url: str, timeout: int = 8) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        assert r.status == 200
        return json.loads(r.read().decode("utf-8"))


class TestStudioE2EIntegration(unittest.TestCase):
    def test_gallery_corrupt_audit_and_health_endpoints(self):
        health = _http_json("http://127.0.0.1:8765/api/library-health")
        self.assertTrue(health.get("ok"))
        self.assertGreater(health.get("db_total", 0), 3000)

        audit = _http_json("http://127.0.0.1:8765/api/corrupt-audit")
        self.assertTrue(audit.get("ok"))
        self.assertIsInstance(audit.get("count"), int)

    def test_control_center_exposes_new_batch_factory_tracks(self):
        status = _http_json("http://127.0.0.1:8787/api/status", timeout=15)
        self.assertIn("dispatches", status)
        self.assertIn("studio_factory_defects", status["dispatches"])
        self.assertIn("studio_factory_unify5", status["dispatches"])
        self.assertIn("siglip2_batch", status["dispatches"])

    def test_comfyui_hunyuan_paint_bridge_ready(self):
        from tools.comfyui_hunyuan_paint import STUDIO_WF
        self.assertTrue(STUDIO_WF.is_file(), f"Studio workflow missing: {STUDIO_WF}")
        chk = check_comfyui_hunyuan()
        if chk.get("native_ready"):
            self.assertTrue(chk.get("native_model_present"))
            self.assertTrue(chk.get("studio_workflow_installed"))
            self.assertEqual(chk.get("native_hunyuan3d_missing"), [])
            self.assertTrue(chk.get("paint_extension_ready"))
            self.assertTrue(chk.get("paint_model_present"))
            self.assertTrue(chk.get("dinov2_model_present"))
            self.assertTrue(all(chk.get("paint_model_files", {}).values()))
            self.assertEqual(chk.get("paint_dependencies_missing"), [])
            self.assertIsNone(chk.get("paint_dependency_probe_error"))
            self.assertTrue(chk.get("paint_ready"))
            self.assertFalse(chk.get("license_review_required"))
            self.assertTrue(chk.get("license_accepted"))
            self.assertTrue(chk.get("notice_file_present"))
            self.assertTrue(chk.get("low_vram_test_approval_required"))
        else:
            # When ComfyUI is stopped or the native pipeline is incomplete, fail closed.
            self.assertIn("error", chk)

    def test_pbr_paint_requires_explicit_license_and_low_vram_approval(self):
        from tools.comfyui_hunyuan_paint import submit_paint_job

        with mock.patch("tools.comfyui_hunyuan_paint.license_acceptance_status", return_value={"accepted": False}):
            blocked = submit_paint_job("unused.glb", "unused.png", "approval_guard_test")
        self.assertEqual(blocked.get("error"), "HUNYUAN_LICENSE_ACCEPTANCE_REQUIRED")

        with mock.patch("tools.comfyui_hunyuan_paint.license_acceptance_status", return_value={"accepted": True}):
            low_vram_blocked = submit_paint_job(
                "unused.glb",
                "unused.png",
                "approval_guard_test",
            )
        self.assertEqual(low_vram_blocked.get("error"), "LOW_VRAM_TEST_APPROVAL_REQUIRED")

    def test_mesh_optimizer_and_unity_auto_prefab_importer_present(self):
        tools_chk = check_tools()
        self.assertTrue(tools_chk.get("blender_53"))
        self.assertTrue(tools_chk.get("unirig_installed"))
        self.assertTrue(tools_chk.get("material_maker_installed"))
        unity_script = Path(r"G:\Games-dev\UnityAssetLab\Assets\Editor\StudioAutoPrefabImporter.cs")
        self.assertTrue(unity_script.is_file(), "StudioAutoPrefabImporter.cs missing in UnityAssetLab")


if __name__ == "__main__":
    unittest.main()
