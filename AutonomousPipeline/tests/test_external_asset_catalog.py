"""Offline tests for the read-only CC0 external catalog adapter."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.external_asset_catalog import load_catalog, search_external_asset_catalog
from google.antigravity.connections.local.local_connection import callable_to_tool_proto


class TestExternalAssetCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "catalog.jsonl"
        rows = [
            {"id":"polyhaven:oak","name":"Oak Tree","license":"CC0","attribution_required":False,"kind":"model","tags":["tree","forest"],"description":"low poly forest tree","engine_targets":["blender","godot","unreal"],"formats":["glb"],"source":{"provider":"Poly Haven","url":"https://polyhaven.com/a/oak"}},
            {"id":"kenney:house","name":"House Kit","license":"CC0","attribution_required":False,"kind":"kit","tags":["house","medieval"],"description":"modular village","engine_targets":["godot","unreal"],"formats":["glb"],"source":{"provider":"Kenney","url":"https://kenney.nl/assets/house"}},
            {"id":"bad:nc","name":"Noncommercial","license":"CC-BY-NC","attribution_required":True,"kind":"model","tags":["tree"],"description":"tree","engine_targets":["godot"],"source":{"provider":"x","url":"https://example.com"}},
        ]
        self.path.write_text("".join(json.dumps(x)+"\n" for x in rows), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_rejects_non_cc0(self):
        records, errors = load_catalog(self.path)
        self.assertEqual({r["id"] for r in records}, {"polyhaven:oak", "kenney:house"})
        self.assertTrue(any(x.startswith("rejected_non_cc0") for x in errors))

    def test_search_by_name_and_tags(self):
        result = search_external_asset_catalog("oak forest", catalog_path=self.path)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["id"], "polyhaven:oak")

    def test_engine_filter(self):
        result = search_external_asset_catalog("house", engine="unreal", catalog_path=self.path)
        self.assertEqual(result["count"], 1)
        self.assertIn("unreal", result["results"][0]["engine_targets"])

    def test_kind_filter(self):
        self.assertEqual(search_external_asset_catalog("tree", kind="kit", catalog_path=self.path)["count"], 0)

    def test_empty_query_rejected(self):
        self.assertFalse(search_external_asset_catalog("  ", catalog_path=self.path)["ok"])

    def test_limit_is_bounded(self):
        self.assertLessEqual(search_external_asset_catalog("tree", limit=10000, catalog_path=self.path)["count"], 100)

    def test_result_is_metadata_only(self):
        result = search_external_asset_catalog("oak", catalog_path=self.path)
        self.assertFalse(result["side_effects"]["downloaded"])
        self.assertFalse(result["side_effects"]["knowledge_db_modified"])
        self.assertEqual(result["results"][0]["download_policy"], "not_downloaded_requires_asset_intake_review")

    def test_missing_catalog_is_reported(self):
        result = search_external_asset_catalog("oak", catalog_path=self.path.parent / "missing.jsonl")
        self.assertEqual(result["count"], 0)
        self.assertTrue(result["catalog_errors"])

    def test_tool_schema_defaults_are_json_serializable(self):
        proto = callable_to_tool_proto(search_external_asset_catalog)
        self.assertEqual(proto.name, "search_external_asset_catalog")


if __name__ == "__main__":
    unittest.main()
