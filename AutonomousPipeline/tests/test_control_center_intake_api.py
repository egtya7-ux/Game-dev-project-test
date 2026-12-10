import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from unittest import mock

from AutonomousPipeline import control_center


class ControlCenterIntakeApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.pipe = self.base / "pipeline"
        self.source = self.base / "source"
        self.source.mkdir()
        (self.source / "tree.fbx").write_bytes(b"fbx-data")
        self.patcher_pipe = mock.patch.object(control_center, "PIPE_DIR", self.pipe)
        self.patcher_db = mock.patch.object(control_center, "KNOWLEDGE_DB", self.base / "missing.db")
        self.patcher_pipe.start()
        self.patcher_db.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), control_center.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.patcher_db.stop()
        self.patcher_pipe.stop()
        self.tmp.cleanup()

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = Request(self.base_url + path, data=data,
                     headers={"Content-Type": "application/json"} if data else {})
        with urlopen(req, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    def test_scan_review_decide_and_dry_run_end_to_end(self):
        scanned = self.request("/api/intake/scan", {"source_dir": str(self.source), "max_files": 100})
        self.assertTrue(scanned["ok"])
        self.assertEqual(scanned["summary"]["total_files"], 1)
        listed = self.request("/api/intake/manifests")
        self.assertEqual(len(listed["manifests"]), 1)
        manifest = scanned["manifest"]
        queue = self.request(f"/api/intake/review?manifest={manifest}")
        self.assertEqual(queue["total"], 1)
        asset = queue["assets"][0]
        decision = self.request("/api/intake/review/decision", {
            "manifest": manifest, "asset_key": asset["asset_key"],
            "decision": "approve", "reason": "approved in API test",
        })
        self.assertTrue(decision["ok"])
        plan = self.request("/api/intake/review/fileorganizer-dry-run", {"manifest": manifest})
        self.assertEqual(plan["planned"], 1)
        self.assertFalse(plan["executed"])
        self.assertFalse(plan["knowledge_db_modified"])
        self.assertEqual((self.source / "tree.fbx").read_bytes(), b"fbx-data")

    def test_scan_requires_explicit_existing_source(self):
        with self.assertRaises(Exception):
            self.request("/api/intake/scan", {"source_dir": str(self.base / "does-not-exist")})


if __name__ == "__main__":
    unittest.main()
