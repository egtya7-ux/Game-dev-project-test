from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
PIPE = ROOT / "Assets" / "_Pipeline"
for path in (PIPE, ROOT / "AutonomousPipeline"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import ai_router

class TestExplicitLocalRoute(unittest.TestCase):
    def _router(self):
        return ai_router.HybridAIRouter()

    def test_force_local_model_missing_fails_closed_without_cloud(self):
        router = self._router()
        with (
            mock.patch.object(ai_router, "is_gpu_locked", return_value=(False, "free")),
            mock.patch.object(ai_router, "get_free_ram_gb", return_value=12.0),
            mock.patch.object(ai_router, "is_ollama_alive", return_value=True),
            mock.patch.object(ai_router, "get_local_registered_models", return_value={"another-model"}),
            mock.patch.object(router.cloud, "call_cloud") as cloud_call,
            mock.patch.object(ai_router.studio_core, "record_audit_event"),
        ):
            result = router.route_and_call("arabic_enrich", "hello", force_route="local")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "FORCED_LOCAL_MODEL_UNAVAILABLE")
        self.assertEqual(result["route_used"], "local")
        cloud_call.assert_not_called()

    def test_force_local_respects_gpu_lock_without_cloud_fallback(self):
        router = self._router()
        with (
            mock.patch.object(ai_router, "is_gpu_locked", return_value=(True, "locked_by_pid=123(blender)")),
            mock.patch.object(ai_router, "get_free_ram_gb", return_value=12.0),
            mock.patch.object(ai_router, "is_ollama_alive", return_value=True),
            mock.patch.object(router.cloud, "call_cloud") as cloud_call,
            mock.patch.object(ai_router.studio_core, "record_audit_event"),
        ):
            result = router.route_and_call("arabic_enrich", "hello", force_route="local")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "FORCED_LOCAL_ROUTE_FAILED")
        self.assertIn("gpu_busy", result["route_reason"])
        cloud_call.assert_not_called()

    def test_force_local_respects_low_ram_without_cloud_fallback(self):
        router = self._router()
        with (
            mock.patch.object(ai_router, "is_gpu_locked", return_value=(False, "free")),
            mock.patch.object(ai_router, "get_free_ram_gb", return_value=2.0),
            mock.patch.object(ai_router, "is_ollama_alive", return_value=True),
            mock.patch.object(router.cloud, "call_cloud") as cloud_call,
            mock.patch.object(ai_router.studio_core, "record_audit_event"),
        ):
            result = router.route_and_call("arabic_enrich", "hello", force_route="local")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "FORCED_LOCAL_ROUTE_FAILED")
        self.assertIn("low_ram", result["route_reason"])
        cloud_call.assert_not_called()

    def test_force_local_execution_error_does_not_fall_back_to_cloud(self):
        router = self._router()
        with (
            mock.patch.object(ai_router, "is_gpu_locked", return_value=(False, "free")),
            mock.patch.object(ai_router, "get_free_ram_gb", return_value=12.0),
            mock.patch.object(ai_router, "is_ollama_alive", return_value=True),
            mock.patch.object(ai_router, "get_local_registered_models", return_value={ai_router.LOCAL_TASK_MODELS["arabic_enrich"]}),
            mock.patch.object(ai_router.urllib.request, "urlopen", side_effect=OSError("local runtime unavailable")),
            mock.patch.object(router.cloud, "call_cloud") as cloud_call,
            mock.patch.object(ai_router.studio_core, "record_audit_event"),
        ):
            result = router.route_and_call("arabic_enrich", "hello", force_route="local")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "FORCED_LOCAL_ROUTE_FAILED")
        self.assertEqual(result["route_used"], "local")
        cloud_call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
