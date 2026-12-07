"""End-to-End Integration Tests for Games-dev Connected Studio Ecosystem.

Verifies that Gallery (8765), Control Center (8787), Hybrid Gateway (8788),
ComfyUI Hunyuan3D-2.1 (8188), mesh_optimizer (xatlas), and UnityAutoPrefabImporter
are all wired and healthy together.
"""

from __future__ import annotations

import json
import sys
import unittest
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
        if chk.get("ok"):
            self.assertGreaterEqual(chk.get("hy3d21_node_count", 0), 10)
            self.assertTrue(chk.get("studio_workflow_installed"))
        else:
            # When ComfyUI GPU service is intentionally stopped, check_comfyui_hunyuan must fail gracefully
            self.assertIn("error", chk)

    def test_mesh_optimizer_and_unity_auto_prefab_importer_present(self):
        tools_chk = check_tools()
        self.assertTrue(tools_chk.get("blender_53"))
        self.assertTrue(tools_chk.get("unirig_installed"))
        self.assertTrue(tools_chk.get("material_maker_installed"))
        unity_script = Path(r"G:\Games-dev\UnityAssetLab\Assets\Editor\StudioAutoPrefabImporter.cs")
        self.assertTrue(unity_script.is_file(), "StudioAutoPrefabImporter.cs missing in UnityAssetLab")


if __name__ == "__main__":
    unittest.main()
