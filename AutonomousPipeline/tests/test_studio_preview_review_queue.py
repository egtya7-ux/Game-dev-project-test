from __future__ import annotations
import sys
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Assets" / "_Pipeline"))
import studio_image_agent as agent


class TestPreviewReviewQueue(unittest.TestCase):
    def test_missing_preview_is_flagged_and_recommendation_is_preserved(self):
        asset = {"asset_id": "a1", "name": "Knight", "track": "3D_ASSET",
                 "has_preview": 0, "vision_qa_status": "NEEDS_REAL_PREVIEW"}
        browse = {"ok": True, "current_preview": "", "current_preview_valid": False,
                  "current_preview_reason": "NO_CURRENT_PREVIEW",
                  "recommended_preview": "Knight/render.png",
                  "recommendation_reason": "SELECTED_BEST_SHARP",
                  "images": [{"rel": "Knight/render.png", "valid": True}],
                  "rejected_images": [{"rel": "Knight/coupon.png", "validation": "PROMO_OR_BANNER"}],
                  "near_duplicate_groups": [], "scan": {"truncated": False}}
        item = agent.build_preview_review_item(asset, browse)
        self.assertEqual(item["reason"], "NO_CURRENT_PREVIEW")
        self.assertEqual(item["recommended_preview"], "Knight/render.png")
        self.assertEqual(item["rejected_candidates"][0]["validation"], "PROMO_OR_BANNER")
        self.assertEqual(item["action"], "review_only_no_files_changed")

    def test_rejected_status_is_exposed_without_claiming_file_was_changed(self):
        asset = {"asset_id": "a2", "name": "Prop", "track": "3D_ASSET",
                 "has_preview": 1, "vision_qa_status": "REJECT:FRAMING_TOO_SMALL"}
        browse = {"current_preview": "Prop/old.png", "current_preview_valid": True,
                  "current_preview_reason": "PRECHECK_PASS", "recommended_preview": "",
                  "rejected_images": [], "images": [], "near_duplicate_groups": [], "scan": {}}
        item = agent.build_preview_review_item(asset, browse)
        self.assertEqual(item["reason"], "REJECT:FRAMING_TOO_SMALL")
        self.assertEqual(item["current_preview"], "Prop/old.png")
        self.assertEqual(item["action"], "review_only_no_files_changed")

    def test_valid_current_preview_without_other_signals_is_review_candidate(self):
        asset = {"asset_id": "a3", "name": "Tree", "track": "3D_ASSET",
                 "has_preview": 1, "vision_qa_status": "PASS"}
        browse = {"current_preview": "Tree/preview.png", "current_preview_valid": True,
                  "current_preview_reason": "PRECHECK_PASS", "recommended_preview": "",
                  "rejected_images": [], "images": [], "near_duplicate_groups": [], "scan": {}}
        item = agent.build_preview_review_item(asset, browse)
        self.assertEqual(item["reason"], "REVIEW_CANDIDATE")

    def test_current_preview_link_is_revalidated_even_if_old_status_was_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            preview = root / "current.png"
            preview.write_bytes(b"image-placeholder")
            asset = {"preview_rel": "current.png", "track": "2D_ASSET"}
            with mock.patch.object(agent, "ROOT", root):
                with mock.patch.object(agent, "_validate_preview_candidate",
                                        return_value=("REJECT", "PROMO_OR_BANNER", 512, 256)):
                    status, reason = agent.validate_current_preview_reference(asset)
            self.assertEqual((status, reason), ("REJECT", "PROMO_OR_BANNER"))

    def test_current_preview_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(agent, "ROOT", root):
                status, reason = agent.validate_current_preview_reference(
                    {"preview_rel": "../outside.png", "track": "2D_ASSET"}
                )
            self.assertEqual(status, "REJECT")
            self.assertEqual(reason, "CURRENT_PREVIEW_INVALID_OR_OUTSIDE_LIBRARY")

    def test_approve_decision_is_logged_without_asset_db_mutation(self):
        class Cursor:
            def fetchone(self):
                return {"asset_id": "a1", "track": "2D_ASSET"}

        class Connection:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def close(self): pass
            def execute(self, query, *args):
                assert "asset_id, track" in query
                return Cursor()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "candidate.png").write_bytes(b"preview")
            ledger = root / "decisions.jsonl"
            with mock.patch.object(agent, "ROOT", root):
                with mock.patch.object(agent, "PREVIEW_REVIEW_DECISIONS_PATH", ledger):
                    with mock.patch.object(agent.studio_core, "get_db_connection", return_value=Connection()):
                        with mock.patch.object(agent, "_validate_preview_candidate",
                                                return_value=("OK", "PASS", 256, 256)):
                            result = agent.record_preview_review_decision("a1", "candidate.png", "APPROVE_CANDIDATE")
            self.assertTrue(result["ok"])
            self.assertEqual(result["effect"], "decision_only_no_asset_or_database_changes")
            event = json.loads(ledger.read_text(encoding="utf-8").strip())
            self.assertEqual(event["decision"], "APPROVE_CANDIDATE")
            self.assertEqual(event["candidate_rel"], "candidate.png")

    def test_approve_decision_rejects_path_traversal(self):
        class Cursor:
            def fetchone(self): return {"asset_id": "a1", "track": "2D_ASSET"}
        class Connection:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def close(self): pass
            def execute(self, *args): return Cursor()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(agent, "ROOT", root):
                with mock.patch.object(agent.studio_core, "get_db_connection", return_value=Connection()):
                    result = agent.record_preview_review_decision("a1", "../outside.png", "APPROVE_CANDIDATE")
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "CANDIDATE_PATH_OUTSIDE_LIBRARY")

    def test_queue_limits_are_bounded(self):
        self.assertEqual(agent._normalize_browse_scan_limits(99999, 99999), (1200, 256))


if __name__ == "__main__":
    unittest.main()
