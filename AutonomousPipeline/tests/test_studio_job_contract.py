"""Contract compatibility tests for cross-page asset/job identity."""
from __future__ import annotations
import sys, unittest, tempfile, json
from unittest import mock
from pathlib import Path
TOOLS = Path(r"G:\Games-dev\AutonomousPipeline\tools")
if str(TOOLS.parent) not in sys.path: sys.path.insert(0, str(TOOLS.parent))
from tools.studio_contracts import build_asset_context, normalize_job_record
from tools import studio_job_runner

class TestStudioContracts(unittest.TestCase):
    def test_asset_context_has_stable_identity_and_safe_defaults(self):
        c=build_asset_context("asset-123", name="Test Asset", source_page="asset_library", operation="browse_and_preview")
        self.assertEqual(c["asset_id"], "asset-123")
        self.assertEqual(c["source_page"], "asset_library")
        self.assertTrue(c["dry_run"])
        self.assertTrue(c["correlation_id"])

    def test_job_normalization_is_backward_compatible(self):
        old={"id":"job-123","task_type":"mesh_cleanup","status":"awaiting_approval","progress":130,"stage_ar":"Review","outputs":[{"filename":"preview.png"}],"created_at":1700000000,"updated_at":1700000001}
        new=normalize_job_record(old)
        self.assertEqual(new["id"], old["id"]); self.assertEqual(new["job_id"], "job-123")
        self.assertEqual(new["approval_state"], "pending"); self.assertEqual(new["progress"],100)
        self.assertEqual(new["operation"],"mesh_cleanup"); self.assertEqual(new["evidence"],old["outputs"])
        self.assertEqual(new["correlation_id"],"job-123"); self.assertEqual(new["source_page"],"command_center")
        self.assertEqual(new["contract_version"],"studio-job-v1")
        self.assertNotIn("job_id", old)

    def test_existing_job_runner_persists_normalized_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(studio_job_runner, "JOBS_DIR", Path(tmp)):
                studio_job_runner._save_job({"id":"contract-test-1", "task_type":"thumbnail_repair", "status":"running", "progress":25, "created_at":1700000000, "updated_at":1700000001})
                stored=json.loads((Path(tmp)/"contract-test-1"/"job.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["job_id"],"contract-test-1")
            self.assertEqual(stored["operation"],"thumbnail_repair")
            self.assertEqual(stored["progress"],25)
            self.assertEqual(stored["contract_version"],"studio-job-v1")
            self.assertFalse(stored["cancel_supported"])

    def test_multi_asset_job_keeps_all_asset_ids(self):
        job=normalize_job_record({"id":"batch-1","task_type":"batch_repair","status":"running","asset_ids":["a1","a2","a3"]})
        self.assertEqual(job["asset_ids"],["a1","a2","a3"])
        self.assertIsNone(job["asset_id"])

    def test_explicit_asset_context_and_source_are_preserved(self):
        ctx=build_asset_context("asset-456",source_page="asset_library",operation="thumbnail_repair",correlation_id="trace-9",dry_run=False,approval_state="pending")
        job=normalize_job_record({"id":"job-9","task_type":"thumbnail_repair","status":"running","asset_context":ctx,"resource_profile":"thumbnail_cpu"})
        self.assertEqual(job["asset_id"],"asset-456"); self.assertEqual(job["source_page"],"asset_library")
        self.assertEqual(job["correlation_id"],"trace-9"); self.assertFalse(job["dry_run"])
        self.assertEqual(job["approval_state"],"pending"); self.assertEqual(job["resource_profile"],"thumbnail_cpu")

if __name__ == "__main__": unittest.main()
