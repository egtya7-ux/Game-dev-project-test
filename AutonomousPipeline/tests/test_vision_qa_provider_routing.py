"""Regression tests for provider-pinned, GPU-lock-aware Vision QA routing."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import pbr_tools


class _Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class TestVisionModelRoute(unittest.TestCase):
    def test_legacy_configuration_preserves_ollama_provider(self):
        route = pbr_tools._resolve_vision_model_route(
            {"vision_qa_model": "qwen35-08b-vision:latest"}
        )
        self.assertEqual(route["provider"], "ollama")
        self.assertEqual(route["model_id"], "qwen35-08b-vision:latest")
        self.assertEqual(route["qualified_model"], "ollama::qwen35-08b-vision:latest")

    def test_explicit_localai_provider_and_qualified_model_are_supported(self):
        route = pbr_tools._resolve_vision_model_route(
            {"vision_qa_provider": "localai", "vision_qa_model": "qwen-vl"}
        )
        self.assertEqual(route["qualified_model"], "localai::qwen-vl")

        prefixed = pbr_tools._resolve_vision_model_route(
            {"vision_qa_model": "ollama::qwen35-vision"}
        )
        self.assertEqual(prefixed["provider"], "ollama")
        self.assertEqual(prefixed["model_id"], "qwen35-vision")

    def test_provider_conflicts_and_unsupported_providers_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "VISION_PROVIDER_CONFLICT"):
            pbr_tools._resolve_vision_model_route(
                {"vision_qa_provider": "localai", "vision_qa_model": "ollama::vision-model"}
            )
        with self.assertRaisesRegex(ValueError, "VISION_PROVIDER_UNSUPPORTED"):
            pbr_tools._resolve_vision_model_route(
                {"vision_qa_provider": "openrouter", "vision_qa_model": "vision-model"}
            )

    def test_ollama_capability_must_explicitly_include_vision(self):
        opener = mock.Mock(return_value=_Response({"capabilities": ["completion", "vision"]}))
        pbr_tools._assert_vision_model_capable("ollama", "vision-model", opener=opener)
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/show")

        no_vision = mock.Mock(return_value=_Response({"capabilities": ["completion", "tools"]}))
        with self.assertRaisesRegex(ValueError, "VISION_CAPABILITY_MISSING"):
            pbr_tools._assert_vision_model_capable("ollama", "text-model", opener=no_vision)

    def test_localai_capability_catalogue_must_declare_image_input(self):
        opener = mock.Mock(return_value=_Response({
            "data": [
                {"id": "vision-model", "capabilities": ["chat", "vision"], "input_modalities": ["text", "image"]},
                {"id": "text-model", "capabilities": ["chat"], "input_modalities": ["text"]},
            ]
        }))
        pbr_tools._assert_vision_model_capable("localai", "vision-model", opener=opener)
        self.assertEqual(
            opener.call_args.args[0].full_url,
            "http://127.0.0.1:8080/v1/models/capabilities",
        )
        with self.assertRaisesRegex(ValueError, "VISION_CAPABILITY_MISSING"):
            pbr_tools._assert_vision_model_capable("localai", "text-model", opener=opener)
        with self.assertRaisesRegex(ValueError, "VISION_MODEL_NOT_FOUND"):
            pbr_tools._assert_vision_model_capable(
                "localai", "missing-model",
                opener=mock.Mock(return_value=_Response({"data": []})),
            )

    def test_multimodal_payload_pins_provider_and_embeds_png_as_data_url(self):
        payload = pbr_tools._build_vision_chat_payload(
            "localai::vision-model",
            "Inspect this render.",
            "aGVsbG8=",
        )
        self.assertEqual(payload["model"], "localai::vision-model")
        self.assertEqual(payload["stream"], False)
        content = payload["messages"][0]["content"]
        self.assertEqual(content[0]["text"], "Inspect this render.")
        self.assertEqual(
            content[1]["image_url"]["url"],
            "data:image/png;base64,aGVsbG8=",
        )

    def test_response_parser_requires_explicit_verdict(self):
        self.assertEqual(
            pbr_tools._parse_vision_verdict('{"verdict":"PASS","reason":"Looks good"}'),
            ("PASS", "Looks good"),
        )
        verdict, reason = pbr_tools._parse_vision_verdict("The asset looks fine.")
        self.assertEqual(verdict, "REJECT")
        self.assertTrue(reason.startswith("INVALID_VISION_QA_RESPONSE:"))


class TestVisionGatewayIntegration(unittest.TestCase):
    def _png_fixture(self, path: Path):
        # The production preflight reads only the PNG signature and IHDR dimensions.
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + b"\x00\x00\x00\rIHDR"
            + struct.pack(">II", 768, 768)
            + b"\x08\x06\x00\x00\x00"
            + b"x" * 12000
        )

    def test_inspection_posts_provider_qualified_image_to_gateway(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "preview.png"
            self._png_fixture(image_path)
            response = _Response({
                "choices": [{
                    "message": {
                        "content": '{"verdict":"PASS","reason":"Framing and materials are clear."}'
                    }
                }]
            })
            with (
                mock.patch.object(pbr_tools, "_load_cfg", return_value={
                    "team_3d_settings": {
                        "vision_qa_provider": "localai",
                        "vision_qa_model": "vision-model",
                    }
                }),
                mock.patch.object(pbr_tools, "_assert_vision_model_capable") as capability,
                mock.patch.object(pbr_tools.urllib.request, "urlopen", return_value=response) as opener,
            ):
                result = pbr_tools.inspect_render_with_vision_model(str(image_path), "Test Asset")

        self.assertTrue(result["ok"])
        self.assertEqual(result["verdict"], "PASS")
        self.assertEqual(result["provider"], "localai")
        self.assertEqual(result["model"], "localai::vision-model")
        capability.assert_called_once_with("localai", "vision-model")
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8788/v1/chat/completions")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "localai::vision-model")

    def test_gateway_failure_is_reported_as_reject_without_local_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "preview.png"
            self._png_fixture(image_path)
            with (
                mock.patch.object(pbr_tools, "_load_cfg", return_value={
                    "team_3d_settings": {
                        "vision_qa_provider": "ollama",
                        "vision_qa_model": "vision-model",
                    }
                }),
                mock.patch.object(pbr_tools, "_assert_vision_model_capable"),
                mock.patch.object(
                    pbr_tools.urllib.request,
                    "urlopen",
                    side_effect=OSError("Gateway unavailable or provider blocked by GPU lock"),
                ) as opener,
            ):
                result = pbr_tools.inspect_render_with_vision_model(str(image_path), "Test Asset")

        self.assertFalse(result["ok"])
        self.assertEqual(result["verdict"], "REJECT")
        self.assertIn("Gateway unavailable", result["reason"])
        self.assertEqual(opener.call_count, 1)
        self.assertEqual(
            opener.call_args.args[0].full_url,
            "http://127.0.0.1:8788/v1/chat/completions",
        )


if __name__ == "__main__":
    unittest.main()
