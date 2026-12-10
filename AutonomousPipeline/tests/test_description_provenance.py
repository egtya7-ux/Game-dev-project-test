import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import description_provenance as ledger


class TestDescriptionProvenance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "suggestions.json"
        self.patch = patch.object(ledger, "_LEDGER_PATH", self.path)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def sample(self):
        return {"ok": True, "asset_id": "asset-1", "asset_name": "Knight", "image_rel": "Knight/idle.png",
                "suggestion": {"description": "A pixel-art knight holding a shield."},
                "evidence_modality": "actual_image_pixels", "provider": "ollama", "model": "qwen3-vl",
                "latency_sec": 2.1, "image_dimensions": {"width": 128, "height": 128}}

    def test_records_provenance_without_canonical_metadata_write(self):
        record = ledger.record_suggestion(self.sample())
        self.assertEqual(record["suggestion_state"], "suggested_not_verified")
        self.assertEqual(ledger.list_suggestions("asset-1")["count"], 1)
        self.assertFalse(ledger.list_suggestions()["records"][0].get("canonical_metadata_updated", False))

    def test_review_is_one_way_and_does_not_apply_metadata(self):
        record = ledger.record_suggestion(self.sample())
        result = ledger.review_suggestion(record["suggestion_id"], "approved_for_manual_use", "Human checked pixels")
        self.assertTrue(result["ok"])
        self.assertFalse(result["canonical_metadata_updated"])
        again = ledger.review_suggestion(record["suggestion_id"], "rejected")
        self.assertEqual(again["error"], "SUGGESTION_ALREADY_REVIEWED")

    def test_rejects_invalid_decision(self):
        self.assertEqual(ledger.review_suggestion("x", "auto_apply")["error"], "INVALID_REVIEW_DECISION")


if __name__ == "__main__":
    unittest.main()
