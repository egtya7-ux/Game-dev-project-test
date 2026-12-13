"""Focused tests for Phase 10 Unified Studio Registry & Control Center Integration.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools import studio_registry as reg  # noqa: E402


class TestUnifiedStudioRegistry(unittest.TestCase):
    """Verify service separation, real workflow discovery, standardized states, and DB safety."""

    def test_01_service_registry_separates_unity_ports_and_no_duplicates(self) -> None:
        data = reg.get_service_registry(probe_live=False)
        ids = [s["id"] for s in data["services"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("unity_mcp_editor", ids)
        self.assertIn("unity_cli_pipeline", ids)
        self.assertIn("ai_game_developer_relay", ids)
        ports = [s["port"] for s in data["services"] if s["port"] is not None]
        self.assertEqual(len(ports), len(set(ports)), "Duplicate port registration detected")
        by_id = {s["id"]: s for s in data["services"]}
        self.assertEqual(by_id["unity_mcp_editor"]["port"], 7800)
        self.assertEqual(by_id["unity_cli_pipeline"]["port"], 7801)
        self.assertIsNone(by_id["ai_game_developer_relay"]["port"])

    def test_02_generation_catalog_discovers_real_comfyui_nodes_and_workflows(self) -> None:
        cat = reg.get_generation_catalog(probe_live=False)
        active_names = {n["name"] for n in cat["custom_nodes"]}
        disabled_names = {n["name"] for n in cat["disabled_custom_nodes"]}
        discovered_names = active_names | disabled_names
        self.assertIn("ComfyUI-Hunyuan3d-2-1", discovered_names)
        self.assertIn("ComfyUI-GGUF", discovered_names)
        for node in cat["disabled_custom_nodes"]:
            self.assertEqual(node["state"], "disabled")
        wf_names = [w["name"] for w in cat["workflows"]]
        self.assertIn("Hunyuan3D_Paint_Studio.json", wf_names)

    def test_03_tool_registry_uses_standardized_states_only(self) -> None:
        tr = reg.get_unified_tool_registry(probe_live=False)
        self.assertGreaterEqual(tr["total"], 10)
        for t in tr["tools"]:
            self.assertIn(t["state"], reg.STANDARD_TOOL_STATES)

    def test_04_asset_queue_plan_preserves_production_baseline_readonly(self) -> None:
        qp = reg.get_asset_queue_plan()
        self.assertTrue(qp["ok"])
        self.assertEqual(qp["total_assets"], 3131)
        self.assertEqual(qp["manual_user_locked"], 8)
        self.assertEqual(qp["total_queued"], 975)

    def test_05_control_center_exposes_unified_routes(self) -> None:
        cc_src = (_PIPELINE_ROOT / "control_center.py").read_text(encoding="utf-8")
        for route in (
            "/unified",
            "/api/unified/snapshot",
            "/api/unified/preflight",
            "/api/unified/comfy-free",
            "/api/comfy/status",
            "/api/comfy/start",
            "/api/comfy/stop",
            "/api/comfy/restart",
            'dir="rtl"',
            'lang="ar"',
        ):
            self.assertIn(route, cc_src)

    def test_06_practical_generation_tasks_and_comfy_env_info(self) -> None:
        tasks = reg.get_practical_generation_tasks(probe_live=False)
        self.assertEqual(len(tasks), 10)
        for task in tasks:
            self.assertIn("title_ar", task)
            self.assertIn("status_ar", task)
            self.assertIn("can_run_now", task)
        env_info = reg.get_comfyui_environment_info(probe_live=False)
        self.assertIn("active_venv", env_info)
        self.assertIn("cuda_warning_explanation_ar", env_info)


if __name__ == "__main__":
    unittest.main()
