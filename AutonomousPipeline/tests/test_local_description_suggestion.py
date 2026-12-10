from __future__ import annotations
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Assets" / "_Pipeline"))
import studio_image_agent as agent


class TestLocalDescriptionSuggestionSafety(unittest.TestCase):
    def test_rejects_traversal_before_database_or_model_access(self):
        result = agent.suggest_asset_description("asset-id", "../outside.png")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "INVALID_ASSET_OR_IMAGE_PATH")

    def test_rejects_absolute_image_path_before_database_or_model_access(self):
        result = agent.suggest_asset_description("asset-id", "G:/outside.png")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "INVALID_ASSET_OR_IMAGE_PATH")


if __name__ == "__main__":
    unittest.main()
