import json
import unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from comfyui_audio_adapter import ComfyUIAudioAdapter, ComfyUIError


def mock_resp(body, status=200):
    m = MagicMock()
    m.__enter__.return_value = m
    m.status = status
    m.read.return_value = json.dumps(body).encode()
    return m


class Tests(unittest.TestCase):
    def test_health_ok_and_aggregates_runtime(self):
        adapter = ComfyUIAudioAdapter()
        bodies = [
            {"system": {"comfyui_version": "0.47.0", "pytorch_version": "2.7.1+cu128"}, "devices": [{"name": "RTX 5060"}]},
            {"queue_running": [[1]], "queue_pending": [[2], [3]]},
            {"KSampler": {}, "SaveImage": {}},
        ]
        with patch("urllib.request.urlopen", side_effect=[mock_resp(x) for x in bodies]):
            r = adapter.health()
        self.assertTrue(r["ok"])
        self.assertEqual(r["node_count"], 2)
        self.assertEqual(r["queue_pending"], 2)
        self.assertEqual(r["comfyui_version"], "0.47.0")

    def test_health_failure_is_explicit(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            r = adapter.health()
        self.assertFalse(r["ok"])
        self.assertIn("COMFY_UNREACHABLE", r["error"])

    def test_queue_counts(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"queue_running": [[1]], "queue_pending": []})):
            r = adapter.queue()
        self.assertEqual(r["running_count"], 1)
        self.assertEqual(r["pending_count"], 0)

    def test_validate_graph_passes_known_nodes(self):
        adapter = ComfyUIAudioAdapter()
        graph = {"1": {"class_type": "KSampler", "inputs": {}}, "2": {"class_type": "SaveImage", "inputs": {}}}
        self.assertTrue(adapter.validate_graph(graph, object_info={"KSampler": {}, "SaveImage": {}})["ok"])

    def test_validate_graph_reports_missing_node_types(self):
        adapter = ComfyUIAudioAdapter()
        graph = {"1": {"class_type": "Hy3D21LoadMesh", "inputs": {}}}
        result = adapter.validate_graph(graph, object_info={"KSampler": {}})
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing_node_types"], ["Hy3D21LoadMesh"])

    def test_validate_graph_rejects_malformed_node(self):
        adapter = ComfyUIAudioAdapter()
        result = adapter.validate_graph({"1": {"inputs": []}}, object_info={})
        self.assertFalse(result["ok"])

    def test_submit(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"prompt_id": "abc123"})):
            r = adapter.submit("flux", {"1": {}})
        self.assertEqual(r["prompt_id"], "abc123")

    def test_submit_rejects_missing_prompt_id(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"node_errors": {}})):
            with self.assertRaises(ComfyUIError):
                adapter.submit("bad", {"1": {}})

    def test_submit_validates_before_queue(self):
        adapter = ComfyUIAudioAdapter()
        graph = {"1": {"class_type": "MissingNode", "inputs": {}}}
        with patch.object(adapter, "object_info", return_value={"KSampler": {}}), patch("urllib.request.urlopen") as call:
            with self.assertRaises(ComfyUIError):
                adapter.submit("bad", graph, validate=True)
            call.assert_not_called()

    def test_poll_done(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"abc123": {"status": {"status_str": "success", "completed": True}, "outputs": {"9": {"images": [{"filename": "x.png"}]}}}})), patch("comfyui_audio_adapter.time.sleep", lambda x: None):
            r = adapter.poll("abc123", timeout=1)
        self.assertEqual(r["status"], "done")
        self.assertIn("9", r["outputs"])

    def test_poll_error(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"abc123": {"status": {"status_str": "error", "messages": ["oom"]}, "outputs": {}}})):
            r = adapter.poll("abc123", timeout=1)
        self.assertEqual(r["status"], "error")

    def test_poll_rejects_invalid_prompt_id(self):
        adapter = ComfyUIAudioAdapter()
        with self.assertRaises(ValueError):
            adapter.poll("../../bad", timeout=1)

    def test_free_endpoint(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"status": "ok"})) as call:
            self.assertEqual(adapter.free(), {"status": "ok"})
            self.assertTrue(call.called)


if __name__ == "__main__":
    unittest.main()
