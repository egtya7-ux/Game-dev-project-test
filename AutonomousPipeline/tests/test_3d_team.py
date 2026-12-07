"""TDD test suite for the standalone 3D Asset Factory SDK Team."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.pbr_tools import (
    commit_3d_asset_result,
    find_matching_pbr_materials,
    get_next_relink_or_qa_batch,
    inspect_render_with_vision_model,
    record_subagent_memory,
)
from run_3d_team import STATION_SPECS, _artifact_targets_for_item, _load_config, _resolve_station_model, build_3d_factory_agent


class Test3DTeamSDK(unittest.TestCase):
    def test_station_uses_its_configured_model(self):
        cfg = {
            "models": {"supervisor_model": "supervisor-fallback"},
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "qwen-mesh-specialist"},
                {"name": "pbr_material_artist", "model": "qwen-pbr-specialist"},
            ],
        }

        self.assertEqual(_resolve_station_model("pbr_material_artist", cfg), "qwen-pbr-specialist")

    def test_station_model_falls_back_only_when_station_model_is_missing(self):
        cfg = {
            "models": {"supervisor_model": "supervisor-fallback"},
            "team_3d_subagents": [
                {"name": "pbr_material_artist", "model": ""},
            ],
        }

        self.assertEqual(_resolve_station_model("pbr_material_artist", cfg), "supervisor-fallback")

    def test_pbr_lookup_finds_real_textures_in_knowledge_db(self):
        res = find_matching_pbr_materials("wood", limit=3)
        self.assertGreater(res["count"], 0, "Expected matching wood PBR packs in knowledge.db")
        self.assertTrue(all("path" in item for item in res["matches"]))

    def test_next_batch_returns_real_queue_items(self):
        res = get_next_relink_or_qa_batch(limit=3)
        self.assertIsInstance(res.get("count"), int)
        self.assertGreaterEqual(res["count"], 0)
        self.assertIsInstance(res.get("items"), list)
        self.assertEqual(len(res["items"]), res["count"])
        for item in res["items"]:
            self.assertIn("asset_id", item)
            self.assertIn("path", item)

    def test_3d_factory_agent_builds_with_blenderwright_mcp_and_4_subagents(self):
        agent = build_3d_factory_agent()
        cfg = agent._config
        mcp_names = [m.name for m in cfg.mcp_servers]
        self.assertIn("blenderwright", mcp_names)
        sub_names = {s.name for s in cfg.subagents}
        for required in (
            "mesh_uv_inspector",
            "pbr_material_artist",
            "lookdev_photographer",
            "visual_qa_judge",
        ):
            self.assertIn(required, sub_names)
        for sub in cfg.subagents:
            self.assertIsNotNone(sub.skills_config, f"Subagent {sub.name} missing skills_config")

    def test_control_center_exposes_3d_team_stats_and_dispatch(self):
        import control_center

        self.assertIn("team_3d", control_center.DISPATCH_JOBS)
        stats = control_center.get_3d_texturing_stats()
        self.assertGreater(stats["total_3d"], 0)
        self.assertIn("textured_ok", stats)
        self.assertIn("untextured_or_failed", stats)
        self.assertIn("recent_previews", stats)

    def test_vision_qa_and_db_commit_tools_wired_to_station_4(self):
        st4_tools = STATION_SPECS["visual_qa_judge"]["tools"]
        self.assertIn(inspect_render_with_vision_model, st4_tools)
        self.assertIn(commit_3d_asset_result, st4_tools)
        res = inspect_render_with_vision_model(r"G:\Games-dev\Assets\_Thumbnails\does_not_exist_123.png", "Test")
        self.assertFalse(res["ok"])
        self.assertEqual(res["verdict"], "REJECT")
        targets = _artifact_targets_for_item(
            {"asset_id": "abc12345-9999", "path": r"G:\Games-dev\Assets\02_3D_Assets\Test\model.fbx"},
            _load_config(),
        )
        self.assertTrue(targets["preview_png"].endswith("bw_abc12345-999.png"))
        self.assertTrue(targets["out_blend"].endswith("model_textured.blend"))


if __name__ == "__main__":
    unittest.main()
