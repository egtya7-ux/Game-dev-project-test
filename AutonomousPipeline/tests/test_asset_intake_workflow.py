import json
import tempfile
import unittest
from pathlib import Path

from tools.asset_intake_workflow import (
    IntakeWorkflowError,
    build_fileorganizer_dry_run,
    get_review_queue,
    get_review_evidence,
    list_manifests,
    record_review_decision,
)


class AssetIntakeWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "manifests"
        self.root.mkdir()
        self.decisions = Path(self.tmp.name) / "review" / "decisions.jsonl"
        self.manifest = self.root / "batch.json"
        self.manifest.write_text(json.dumps({
            "generated_at": "2026-12-10T10:00:00Z",
            "source_root": "E:/incoming",
            "assets": [
                {"rel_path": "models/tree.fbx", "file_name": "tree.fbx",
                 "extension": ".fbx", "size_bytes": 120, "sha256": "abc",
                 "category": "3D Model", "subcategory": "FBX",
                 "status": "READY_FOR_REVIEW"},
                {"rel_path": "textures/tree.png", "file_name": "tree.png",
                 "extension": ".png", "size_bytes": 50, "sha256": "def",
                 "category": "Image", "subcategory": "PNG",
                 "status": "DUPLICATE"},
            ]
        }), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_manifests_reports_review_counts_without_db(self):
        result = list_manifests(self.root, self.decisions)
        self.assertEqual(result["manifests"][0]["review"]["pending"], 2)
        self.assertTrue(result["read_only_sources"])
        self.assertFalse(result["database_writes"])

    def test_decision_is_bound_to_manifest_fingerprint_and_asset(self):
        queue = get_review_queue("batch.json", self.root, self.decisions)
        key = queue["assets"][0]["asset_key"]
        result = record_review_decision("batch.json", key, "approve",
                                        self.root, self.decisions, reason="Looks good")
        self.assertTrue(result["ok"])
        self.assertTrue(result["requires_separate_import_approval"])
        refreshed = get_review_queue("batch.json", self.root, self.decisions)
        self.assertEqual(next(row for row in refreshed["assets"] if row["asset_key"] == key)["decision"], "approve")

    def test_review_evidence_returns_hash_bound_approval(self):
        queue = get_review_queue("batch.json", self.root, self.decisions)
        row = next(row for row in queue["assets"] if row["intake_status"] == "READY_FOR_REVIEW")
        key = row["asset_key"]
        record_review_decision("batch.json", key, "approve", self.root, self.decisions,
                               reason="Approved for separate import review", reviewer="human-reviewer")

        evidence = get_review_evidence("batch.json", key, self.root, self.decisions)

        self.assertEqual(evidence["asset_key"], key)
        self.assertEqual(evidence["manifest_sha256"], queue["manifest_sha256"])
        self.assertEqual(evidence["review_event"]["decision"], "approve")
        self.assertEqual(evidence["review_event"]["reviewer"], "human-reviewer")
        self.assertEqual(len(evidence["review_event_sha256"]), 64)

    def test_review_evidence_rejects_rejected_or_stale_decisions(self):
        queue = get_review_queue("batch.json", self.root, self.decisions)
        row = next(row for row in queue["assets"] if row["intake_status"] == "READY_FOR_REVIEW")
        key = row["asset_key"]
        record_review_decision("batch.json", key, "approve", self.root, self.decisions)
        record_review_decision("batch.json", key, "reject", self.root, self.decisions)
        with self.assertRaises(IntakeWorkflowError):
            get_review_evidence("batch.json", key, self.root, self.decisions)

    def test_rejects_invalid_decision_and_foreign_asset_key(self):
        with self.assertRaises(IntakeWorkflowError):
            record_review_decision("batch.json", "nope", "approve", self.root, self.decisions)
        with self.assertRaises(IntakeWorkflowError):
            record_review_decision("batch.json", "nope", "delete", self.root, self.decisions)

    def test_manifest_path_cannot_escape_configured_root(self):
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_text('{"assets":[]}', encoding="utf-8")
        with self.assertRaises(IntakeWorkflowError):
            get_review_queue(outside, self.root, self.decisions)

    def test_changed_manifest_does_not_inherit_old_decisions(self):
        queue = get_review_queue("batch.json", self.root, self.decisions)
        record_review_decision("batch.json", queue["assets"][0]["asset_key"], "approve",
                               self.root, self.decisions)
        data = json.loads(self.manifest.read_text(encoding="utf-8"))
        data["assets"][0]["size_bytes"] = 999
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        refreshed = get_review_queue("batch.json", self.root, self.decisions)
        self.assertEqual(refreshed["assets"][0]["decision"], "pending")

    def test_fileorganizer_plan_is_dry_run_and_only_approved_ready_files(self):
        queue = get_review_queue("batch.json", self.root, self.decisions)
        for row in queue["assets"]:
            record_review_decision("batch.json", row["asset_key"], "approve",
                                   self.root, self.decisions)
        plan = build_fileorganizer_dry_run("batch.json", self.root, self.decisions)
        self.assertEqual(plan["planned"], 1)
        self.assertFalse(plan["executed"])
        self.assertFalse(plan["source_files_modified"])
        self.assertFalse(plan["knowledge_db_modified"])


if __name__ == "__main__":
    unittest.main()

