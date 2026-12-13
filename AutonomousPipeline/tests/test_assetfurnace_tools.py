from __future__ import annotations

import json
import unittest
from unittest.mock import patch
from urllib.request import Request

from tools import assetfurnace_tools as tools


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class TestAssetFurnaceReadOnlyTools(unittest.TestCase):
    def test_http_transport_uses_get_only(self):
        with patch.object(tools, "urlopen", return_value=FakeResponse({"ok": True})) as open_url:
            self.assertEqual(tools._get_json("api/catalog"), {"ok": True})
        request = open_url.call_args.args[0]
        self.assertIsInstance(request, Request)
        self.assertEqual(request.get_method(), "GET")

    def test_status_reports_readiness_without_starting_service(self):
        catalog = {
            "host": {"label": "Windows workstation"},
            "backends": [{"id": "pixal3d", "kind": "3d", "state": "ready"}],
            "picture_engines": [{"id": "flux", "installed": True}],
            "front_back": {"ready": True},
        }
        with patch.object(tools, "_get_json", side_effect=[catalog, {"running": None}]) as get:
            result = tools.assetfurnace_status()
        self.assertTrue(result["available"])
        self.assertTrue(result["read_only"])
        self.assertEqual(result["ready_engines"], ["pixal3d"])
        self.assertEqual(result["picture_engines"], ["flux"])
        self.assertEqual(get.call_args_list[0].args[0], "api/catalog")
        self.assertEqual(get.call_args_list[1].args[0], "api/chains")

    def test_engine_catalog_is_read_only_and_keeps_license_context(self):
        catalog = {
            "backends": [
                {"id": "pixal3d", "kind": "3d", "state": "ready", "rank": 1, "license": {"name": "MIT"}},
                {"id": "flux", "kind": "image", "state": "missing", "rank": 1, "license": {"name": "Apache-2.0"}},
            ]
        }
        with patch.object(tools, "_get_json", return_value=catalog):
            result = tools.assetfurnace_list_engines()
        self.assertTrue(result["read_only"])
        self.assertEqual([item["id"] for item in result["engines"]], ["pixal3d", "flux"])
        self.assertEqual(result["engines"][0]["license"], "MIT")

    def test_asset_listing_filters_hidden_kind_and_search(self):
        payload = {
            "assets": [
                {"id": "a1", "name": "Fox Scout", "kind": "character", "stage": "rigged", "updated": 20},
                {"id": "a2", "name": "Fox Prop", "kind": "prop", "stage": "model", "updated": 30},
                {"id": "a3", "name": "Fox Hidden", "kind": "character", "hidden": True, "updated": 40},
            ]
        }
        with patch.object(tools, "_get_json", return_value=payload):
            result = tools.assetfurnace_list_assets(search="fox", kind="character", limit=10)
        self.assertEqual(result["total"], 1)
        self.assertEqual([item["id"] for item in result["assets"]], ["a1"])
        self.assertEqual(result["assets"][0]["stage"], "rigged")

    def test_version_listing_returns_only_the_selected_family(self):
        payload = {
            "assets": [
                {"id": "v1", "family": "family-a", "version": 1, "name": "Fox", "kind": "character"},
                {"id": "v2", "family": "family-a", "version": 2, "name": "Fox", "kind": "character"},
                {"id": "other", "family": "family-b", "version": 1, "name": "Tree", "kind": "prop"},
            ]
        }
        with patch.object(tools, "_get_json", return_value=payload):
            result = tools.assetfurnace_list_versions("v2")
        self.assertEqual(result["family"], "family-a")
        self.assertEqual([item["id"] for item in result["versions"]], ["v1", "v2"])

    def test_unavailable_studio_is_reported_without_attempting_startup(self):
        with patch.object(tools, "_get_json", return_value={"error": "ASSETFURNACE_STUDIO_NOT_RUNNING"}):
            result = tools.assetfurnace_list_engines()
        self.assertFalse(result["available"])
        self.assertTrue(result["read_only"])
        self.assertEqual(result["error"], "ASSETFURNACE_STUDIO_NOT_RUNNING")


if __name__ == "__main__":
    unittest.main()
