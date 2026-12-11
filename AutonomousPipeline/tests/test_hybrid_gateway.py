"""TDD test suite for Hybrid AI Gateway (8788) and 4-Station 3D Factory."""

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from hybrid_gateway import HybridRouteController
from tools.routing_policy import BudgetGuard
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


class TestHybridGatewayPerModelCircuitAndBudget(unittest.TestCase):
    def _ollama_controller(self):
        ctrl = HybridRouteController(cooldown_seconds=15.0, circuit_breaker_seconds=600.0)
        return ctrl

    def _rf_401(self, upstream, payload, timeout_sec):
        return 401, b'{"error":"unauthorized"}'

    def _rf_429(self, upstream, payload, timeout_sec):
        return 429, b'{"error":"rate limited"}'

    def test_per_model_auth_circuit_trips_then_blocks_all_upstreams(self):
        ctrl = self._ollama_controller()
        res1 = ctrl._run_upstream_loop(
            {"model": "ollama::qwen", "messages": [{"role": "user", "content": "hi"}]},
            timeout_sec=5, max_attempts=1, dedup_key="", request_fn=self._rf_401,
        )
        self.assertEqual(res1[0], 401)
        self.assertTrue(ctrl.is_model_circuit_open("ollama_local", "qwen"))
        res2 = ctrl._run_upstream_loop(
            {"model": "ollama::qwen", "messages": [{"role": "user", "content": "hi"}]},
            timeout_sec=5, max_attempts=1, dedup_key="", request_fn=self._rf_401,
        )
        self.assertEqual(res2[0], 503)
        self.assertIn("ALL_MODEL_CIRCUITS_OPEN", res2[1].decode("utf-8"))

    def test_budget_exceeded_returns_429_without_calling_upstream(self):
        # ADAPT-1: merged semantics apply BudgetGuard to remote/cloud upstreams only
        # (routing branch D3), not to local pin. Use a configured cloud upstream.
        ctrl = self._ollama_controller()
        ctrl.budget_guard = BudgetGuard(max_requests=1)
        ctrl.budget_guard.record_usage()
        for u in ctrl.upstreams:
            if u["name"] == "openrouter_cloud":
                u["api_key"] = "test-key"
        calls = []

        def _rf(upstream, payload, timeout_sec):
            calls.append(upstream["name"])
            return 401, b'{"error":"unauthorized"}'

        res = ctrl._run_upstream_loop(
            {"model": "openrouter::qwen", "messages": [{"role": "user", "content": "hi"}]},
            timeout_sec=5, max_attempts=1, dedup_key="", request_fn=_rf,
        )
        self.assertEqual(res[0], 429)
        self.assertIn("BUDGET_EXCEEDED", res[1].decode("utf-8"))
        self.assertEqual(calls, [])

    def test_429_sets_per_model_retry_after_cooldown(self):
        ctrl = self._ollama_controller()
        res = ctrl._run_upstream_loop(
            {"model": "ollama::qwen", "messages": [{"role": "user", "content": "hi"}]},
            timeout_sec=5, max_attempts=1, dedup_key="", request_fn=self._rf_429,
        )
        self.assertEqual(res[0], 429)
        self.assertTrue(ctrl.is_model_circuit_open("ollama_local", "qwen"))


if __name__ == "__main__":
    unittest.main()
