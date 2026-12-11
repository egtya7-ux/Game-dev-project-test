import json, unittest
from unittest.mock import patch, MagicMock
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from comfyui_audio_adapter import ComfyUIAudioAdapter

def mock_resp(body):
    m = MagicMock()
    m.__enter__.return_value = m
    m.status = 200
    m.read.return_value = json.dumps(body).encode()
    return m

class Tests(unittest.TestCase):
    def test_health_ok(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"system":{}})):
            r = adapter.health()
            self.assertTrue(r["ok"])

    def test_submit(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"prompt_id":"abc123"})):
            r = adapter.submit("flux", {"1":{}})
            self.assertEqual(r["prompt_id"], "abc123")

    def test_poll_done(self):
        adapter = ComfyUIAudioAdapter()
        with patch("urllib.request.urlopen", return_value=mock_resp({"abc123":{"status":{"status_str":"success"},"outputs":{}}})):
            import comfyui_audio_adapter as m
            m.time.sleep = lambda x: None
            r = adapter.poll("abc123", timeout=1)
            self.assertEqual(r["status"], "done")

if __name__ == "__main__":
    unittest.main()
