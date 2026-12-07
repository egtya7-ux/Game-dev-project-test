"""Regression tests for the Ollama-only PBR Art Director model route."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import pbr_tools  # noqa: E402


class _FakeResponse:
    def __init__(self, body: dict):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.body).encode("utf-8")


class TestPBRPlannerProviderRoute(unittest.TestCase):
    def setUp(self):
        self.catalog = [
            {"name": "Metal Pack", "sub_cat": "Metal"},
            {"name": "Leather Pack", "sub_cat": "Leather"},
        ]
        self.response = {
            "response": json.dumps({
                "primary_index": 0,
                "secondary_index": 1,
                "procedural_preset": "",
                "reason": "matched",
            })
        }

    def test_localai_qualified_supervisor_is_not_sent_to_ollama(self):
        with (
            mock.patch.object(
                pbr_tools,
                "_load_cfg",
                return_value={"models": {"supervisor_model": "localai::vision-or-text-model"}},
            ),
            mock.patch.object(pbr_tools.urllib.request, "urlopen") as urlopen,
        ):
            result = pbr_tools._select_smart_pbr_with_llm({"asset": "test"}, self.catalog)

        self.assertIsNone(result)
        urlopen.assert_not_called()

    def test_ollama_qualified_supervisor_prefix_is_stripped_for_native_endpoint(self):
        with (
            mock.patch.object(
                pbr_tools,
                "_load_cfg",
                return_value={"models": {"supervisor_model": "ollama::ministral-8b-16k:latest"}},
            ),
            mock.patch.object(
                pbr_tools.urllib.request,
                "urlopen",
                return_value=_FakeResponse(self.response),
            ) as urlopen,
        ):
            result = pbr_tools._select_smart_pbr_with_llm({"asset": "test"}, self.catalog)

        self.assertEqual(result["primary"], self.catalog[0])
        request = urlopen.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["model"], "ministral-8b-16k:latest")

    def test_unqualified_legacy_supervisor_name_is_preserved(self):
        with (
            mock.patch.object(
                pbr_tools,
                "_load_cfg",
                return_value={"models": {"supervisor_model": "ministral-8b-16k:latest"}},
            ),
            mock.patch.object(
                pbr_tools.urllib.request,
                "urlopen",
                return_value=_FakeResponse(self.response),
            ) as urlopen,
        ):
            result = pbr_tools._select_smart_pbr_with_llm({"asset": "test"}, self.catalog)

        self.assertEqual(result["primary"], self.catalog[0])
        body = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(body["model"], "ministral-8b-16k:latest")

    def test_localai_supervisor_provider_does_not_send_unqualified_model_to_ollama(self):
        with (
            mock.patch.object(
                pbr_tools,
                "_load_cfg",
                return_value={
                    "models": {
                        "supervisor_model": "ministral-8b-16k:latest",
                        "supervisor_provider": "localai",
                    }
                },
            ),
            mock.patch.object(pbr_tools.urllib.request, "urlopen") as urlopen,
        ):
            result = pbr_tools._select_smart_pbr_with_llm({"asset": "test"}, self.catalog)

        self.assertIsNone(result)
        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
