"""Tests for runtime model discovery and exact provider/model selection."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import studio_job_runner
from tools import studio_repair_engine
from tools.model_registry import (
    build_llm_catalog,
    extract_model_ids,
    resolve_model_selection,
)


class TestRuntimeModelRegistry(unittest.TestCase):
    def test_extract_model_ids_filters_invalid_and_duplicate_records(self):
        payload = {
            "data": [
                {"id": "qwen-local"},
                {"id": "cloud/model-a"},
                {"id": "qwen-local"},
                {"id": ""},
                {"id": "   "},
                {"name": "missing-id"},
                None,
            ]
        }

        self.assertEqual(
            extract_model_ids(payload),
            ["cloud/model-a", "qwen-local"],
        )

    def test_extract_model_ids_fails_closed_for_unexpected_payload(self):
        self.assertEqual(extract_model_ids(None), [])
        self.assertEqual(extract_model_ids({"models": [{"id": "not-openai-shape"}]}), [])
        self.assertEqual(extract_model_ids({"data": "not-a-list"}), [])

    def test_catalog_contains_real_provider_scoped_ids_and_no_invented_accuracy(self):
        catalog = build_llm_catalog(
            ["qwen-local", "remote/claude-compatible"],
            ["llama3.2:latest"],
        )
        by_id = {item["id"]: item for item in catalog}

        self.assertEqual(
            set(by_id),
            {
                "localai::qwen-local",
                "localai::remote/claude-compatible",
                "ollama::llama3.2:latest",
            },
        )
        self.assertEqual(by_id["localai::remote/claude-compatible"]["provider_model_id"], "remote/claude-compatible")
        self.assertIn("قد يكون محلياً أو سحابياً", by_id["localai::remote/claude-compatible"]["resource_req_ar"])
        self.assertEqual(by_id["ollama::llama3.2:latest"]["provider"], "ollama")
        self.assertEqual(by_id["ollama::llama3.2:latest"]["accuracy_ar"], "غير مقاسة")

    def test_selection_resolves_exact_provider_and_model_id(self):
        localai = resolve_model_selection(
            "localai::remote/gpt-compatible",
            ["localai-small", "remote/gpt-compatible"],
            ["llama3.2:latest"],
        )
        ollama = resolve_model_selection(
            "ollama::llama3.2:latest",
            ["localai-small"],
            ["llama3.2:latest"],
        )

        self.assertEqual(localai, {"provider": "localai", "model": "remote/gpt-compatible"})
        self.assertEqual(ollama, {"provider": "ollama", "model": "llama3.2:latest"})

    def test_legacy_alias_only_resolves_when_localai_has_one_model(self):
        result = resolve_model_selection("localai_qwen", ["single-model"], [])
        self.assertEqual(result, {"provider": "localai", "model": "single-model"})

        with self.assertRaisesRegex(ValueError, "ملتبس"):
            resolve_model_selection("localai_qwen", ["model-a", "model-b"], [])

    def test_unknown_or_stale_selection_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "لم يعد متاحاً"):
            resolve_model_selection("localai::removed-model", ["current-model"], [])
        with self.assertRaisesRegex(ValueError, "غير صالح"):
            resolve_model_selection("openrouter_cloud", [], [])
        with self.assertRaisesRegex(ValueError, "غير مدعوم"):
            resolve_model_selection("unknown::model", [], [])


class TestModelCatalogueIntegration(unittest.TestCase):
    def test_api_catalog_uses_live_provider_models_not_static_aliases(self):
        sources = {
            "localai": {
                "running": True,
                "models": ["qwen-local", "remote/claude-compatible"],
                "error": None,
            },
            "ollama": {
                "running": True,
                "models": ["llama3.2:latest"],
                "error": None,
            },
        }
        with mock.patch.object(
            studio_repair_engine,
            "get_runtime_llm_model_sources",
            return_value=sources,
        ):
            result = studio_repair_engine.get_model_catalog()

        ids = {item["id"] for item in result["catalog"]["llm_analysis"]}
        self.assertEqual(
            ids,
            {
                "localai::qwen-local",
                "localai::remote/claude-compatible",
                "ollama::llama3.2:latest",
            },
        )
        self.assertEqual(result["model_sources"]["localai"]["model_count"], 2)
        self.assertTrue(result["model_sources"]["ollama"]["running"])


class TestSelectedModelExecution(unittest.TestCase):
    def test_chat_request_uses_exact_provider_endpoint_and_model_id(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [
                {"message": {"content": "verified model response"}}
            ]
        }).encode("utf-8")

        for provider, base_url, model_id in (
            ("localai", "http://127.0.0.1:8080", "remote/model-a"),
            ("ollama", "http://127.0.0.1:11434", "llama3.2:latest"),
        ):
            with self.subTest(provider=provider):
                with mock.patch.object(
                    studio_job_runner.urllib.request,
                    "urlopen",
                    return_value=response,
                ) as urlopen:
                    reply = studio_job_runner._chat_completion_with_selected_model(
                        provider,
                        model_id,
                        "test prompt",
                    )

                self.assertEqual(reply, "verified model response")
                request = urlopen.call_args.args[0]
                self.assertEqual(
                    request.full_url,
                    f"{base_url}/v1/chat/completions",
                )
                self.assertEqual(json.loads(request.data.decode("utf-8"))["model"], model_id)

    def test_chat_request_rejects_unsupported_provider(self):
        with self.assertRaisesRegex(ValueError, "Unsupported model provider"):
            studio_job_runner._chat_completion_with_selected_model(
                "openrouter",
                "some-model",
                "test",
            )


if __name__ == "__main__":
    unittest.main()
