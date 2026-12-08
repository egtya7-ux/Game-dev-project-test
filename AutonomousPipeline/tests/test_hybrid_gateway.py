"""TDD test suite for Hybrid AI Gateway (8788) and 4-Station 3D Factory."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_gateway import HybridRouteController
from run_3d_team import STATION_SPECS, build_station_agent


class TestHybridGatewayAndStations(unittest.TestCase):
    def test_hybrid_controller_enforces_cooldown_and_circuit_breaker(self):
        ctrl = HybridRouteController(cooldown_seconds=15.0, circuit_breaker_seconds=600.0)
        p1 = ctrl.pick_upstream(has_tools=False, gpu_locked=False)
        self.assertIsNotNone(p1)
        ctrl.record_failure(p1["name"])
        ctrl.record_failure(p1["name"])
        self.assertTrue(ctrl.is_circuit_open(p1["name"]))

    def test_hybrid_controller_prefers_localai_and_keeps_ollama_fallback_when_gpu_free(self):
        ctrl = HybridRouteController()
        picked = ctrl.pick_candidates(has_tools=True, gpu_locked=False)
        self.assertGreaterEqual(len(picked), 2)
        self.assertEqual(picked[0]["kind"], "localai_ram")
        self.assertIn("ollama_local", [item["kind"] for item in picked])

    def test_four_independent_stations_have_compact_toolsets_and_personas(self):
        expected = {
            "mesh_uv_inspector",
            "pbr_material_artist",
            "lookdev_photographer",
            "visual_qa_judge",
        }
        self.assertEqual(set(STATION_SPECS.keys()), expected)
        for name in expected:
            agent = build_station_agent(name)
            cfg = agent._config
            self.assertEqual(len(cfg.mcp_servers), 1)
            self.assertEqual(cfg.mcp_servers[0].name, "blenderwright")
            ts_arg = cfg.mcp_servers[0].args[-1]
            self.assertLessEqual(
                len(ts_arg.split(",")),
                5,
                f"Station {name} should have <= 5 toolsets, got: {ts_arg}",
            )
            self.assertIn("NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE", cfg.system_instructions)


if __name__ == "__main__":
    unittest.main()
