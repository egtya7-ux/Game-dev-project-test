"""Regression coverage for provider-aware Supervisor and Gateway routing."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import hybrid_gateway
from hybrid_gateway import HybridRouteController
import supervisor
from agents.subagents import build_subagents
from tools.agent_model_runtime import (
    GATEWAY_BASE_URL,
    infer_provider_from_base_url,
    is_model_available,
    parse_model_reference,
    resolve_configured_agent_routing,
)


class TestAgentModelRuntime(unittest.TestCase):
    def test_provider_qualified_model_is_parsed_without_changing_model_id(self):
        result = parse_model_reference("localai::remote/claude-compatible")
        self.assertEqual(
            result,
            {
                "provider": "localai",
                "model_id": "remote/claude-compatible",
                "qualified_model": "localai::remote/claude-compatible",
            },
        )

    def test_unknown_provider_and_provider_conflicts_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "غير مدعوم"):
            parse_model_reference("openrouter::model-a")
        with self.assertRaisesRegex(ValueError, "تعارض"):
            parse_model_reference("localai::model-a", "ollama")

    def test_base_url_inference_is_limited_to_known_local_provider_ports(self):
        self.assertEqual(infer_provider_from_base_url("http://127.0.0.1:8080/v1"), "localai")
        self.assertEqual(infer_provider_from_base_url("http://127.0.0.1:11434/v1"), "ollama")
        self.assertIsNone(infer_provider_from_base_url("https://example.invalid/v1"))

    def test_child_provider_enables_gateway_and_pins_legacy_models_to_parent_provider(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "ministral-main",
            },
            "subagents": [
                {"name": "local_worker", "model": "qwen-local", "provider": "localai"},
                {"name": "legacy_worker", "model": "studio-validator"},
                {"name": "inherited_worker"},
            ],
        }

        routing = resolve_configured_agent_routing(config)

        self.assertTrue(routing["requires_gateway"])
        self.assertEqual(routing["base_url"], GATEWAY_BASE_URL)
        self.assertEqual(routing["supervisor_model"], "ollama::ministral-main")
        self.assertEqual(routing["subagent_models"]["local_worker"], "localai::qwen-local")
        self.assertEqual(routing["subagent_models"]["legacy_worker"], "ollama::studio-validator")
        self.assertIsNone(routing["subagent_models"]["inherited_worker"])
        self.assertEqual(
            {(item["provider"], item["model_id"]) for item in routing["selections"]},
            {
                ("ollama", "ministral-main"),
                ("localai", "qwen-local"),
                ("ollama", "studio-validator"),
            },
        )

    def test_provider_mode_without_inferable_supervisor_provider_fails_closed(self):
        config = {
            "models": {"base_url": "https://gateway.example/v1", "supervisor_model": "main-model"},
            "subagents": [{"name": "worker", "model": "worker-model", "provider": "localai"}],
        }
        with self.assertRaisesRegex(ValueError, "supervisor_provider"):
            resolve_configured_agent_routing(config)

    def test_legacy_configuration_keeps_direct_base_url_and_unqualified_models(self):
        config = {
            "models": {"base_url": "http://127.0.0.1:11434/v1", "supervisor_model": "ministral"},
            "subagents": [{"name": "worker", "model": "studio-router"}],
        }
        routing = resolve_configured_agent_routing(config)
        self.assertFalse(routing["requires_gateway"])
        self.assertEqual(routing["base_url"], config["models"]["base_url"])
        self.assertEqual(routing["supervisor_model"], "ministral")
        self.assertEqual(routing["subagent_models"]["worker"], "studio-router")

    def test_live_model_check_uses_exact_provider_endpoint_and_model_id(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "data": [{"id": "other-model"}, {"id": "remote/model-a"}]
        }).encode("utf-8")
        opener = mock.Mock(return_value=response)

        self.assertTrue(
            is_model_available(
                {"provider": "localai", "model_id": "remote/model-a"},
                opener=opener,
            )
        )
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8080/v1/models")


class TestPinnedGatewayRouting(unittest.TestCase):
    def setUp(self):
        self.controller = HybridRouteController()
        self.localai = {
            "name": "localai_ram",
            "kind": "localai_ram",
            "base_url": "http://127.0.0.1:8080/v1",
            "api_key": "localai",
            "supports_tools": True,
            "resource_class": "cpu",
            "cooldown": 0.0,
        }
        self.ollama = {
            "name": "ollama_local",
            "kind": "ollama_local",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key": "ollama",
            "supports_tools": True,
            "resource_class": "cpu",
            "cooldown": 0.0,
        }

    def test_localai_model_is_sent_only_to_localai_and_prefix_is_removed(self):
        self.controller.pick_candidates = mock.Mock(return_value=[self.localai, self.ollama])
        seen = []

        def request_fn(upstream, payload, timeout):
            seen.append((upstream["name"], payload["model"]))
            return 200, b"ok"

        with mock.patch.object(hybrid_gateway, "_log_route"):
            code, body, source = self.controller._run_upstream_loop(
                {"model": "localai::remote/model-a", "messages": [{"role": "user", "content": "hi"}]},
                timeout_sec=1,
                max_attempts=3,
                dedup_key="",
                request_fn=request_fn,
            )

        self.assertEqual(code, 200)
        self.assertEqual(source, "localai_ram")
        self.assertEqual(seen, [("localai_ram", "remote/model-a")])

    def test_ollama_model_is_sent_only_to_ollama_and_prefix_is_removed(self):
        self.controller.pick_candidates = mock.Mock(return_value=[self.localai, self.ollama])
        seen = []

        def request_fn(upstream, payload, timeout):
            seen.append((upstream["name"], payload["model"]))
            return 200, b"ok"

        with mock.patch.object(hybrid_gateway, "_log_route"):
            code, _, source = self.controller._run_upstream_loop(
                {"model": "ollama::llama3.2:latest", "messages": []},
                timeout_sec=1,
                max_attempts=3,
                dedup_key="",
                request_fn=request_fn,
            )

        self.assertEqual(code, 200)
        self.assertEqual(source, "ollama_local")
        self.assertEqual(seen, [("ollama_local", "llama3.2:latest")])

    def test_remote_localai_passthrough_can_run_during_gpu_lock(self):
        remote_localai = {**self.localai, "resource_class": "remote"}
        gpu_ollama = {**self.ollama, "resource_class": "gpu"}
        self.controller.upstreams = [remote_localai, gpu_ollama]
        seen = []

        def request_fn(upstream, payload, timeout):
            seen.append((upstream["name"], payload["model"]))
            return 200, b"ok"

        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "gpu.lock"
            lock_path.write_text("locked", encoding="utf-8")
            with mock.patch.object(hybrid_gateway, "GPU_LOCK", lock_path):
                with mock.patch.object(hybrid_gateway, "_log_route"):
                    code, _, source = self.controller._run_upstream_loop(
                        {"model": "localai::remote/cloud-model", "messages": []},
                        timeout_sec=1,
                        max_attempts=3,
                        dedup_key="",
                        request_fn=request_fn,
                    )

        self.assertEqual(code, 200)
        self.assertEqual(source, "localai_ram")
        self.assertEqual(seen, [("localai_ram", "remote/cloud-model")])

    def test_pinned_provider_failure_never_falls_through_to_another_provider(self):
        self.controller.pick_candidates = mock.Mock(return_value=[self.localai, self.ollama])
        seen = []

        def request_fn(upstream, payload, timeout):
            seen.append(upstream["name"])
            return 500, b"provider error"

        with mock.patch.object(hybrid_gateway, "_log_route"):
            code, _, source = self.controller._run_upstream_loop(
                {"model": "localai::model-a", "messages": []},
                timeout_sec=1,
                max_attempts=3,
                dedup_key="",
                request_fn=request_fn,
            )

        self.assertEqual(code, 500)
        self.assertEqual(source, "localai_ram")
        self.assertEqual(seen, ["localai_ram"])

    def test_gpu_lock_blocks_pinned_gpu_provider_without_fallback(self):
        gpu_localai = {**self.localai, "resource_class": "gpu"}
        gpu_ollama = {**self.ollama, "resource_class": "gpu"}
        self.controller.upstreams = [gpu_localai, gpu_ollama]
        with tempfile.TemporaryDirectory() as temp_dir:
            lock_path = Path(temp_dir) / "gpu.lock"
            lock_path.write_text("locked", encoding="utf-8")
            with mock.patch.object(hybrid_gateway, "GPU_LOCK", lock_path):
                code, body, source = self.controller._run_upstream_loop(
                    {"model": "localai::model-a", "messages": []},
                    timeout_sec=1,
                    max_attempts=3,
                    dedup_key="",
                    request_fn=mock.Mock(),
                )

        self.assertEqual(code, 503)
        self.assertEqual(source, "none")
        self.assertEqual(json.loads(body.decode("utf-8"))["error"], "PINNED_PROVIDER_UNAVAILABLE")

    def test_unknown_provider_prefix_is_rejected_before_any_upstream_call(self):
        request_fn = mock.Mock()
        code, body, source = self.controller._run_upstream_loop(
            {"model": "openrouter::model-a", "messages": []},
            timeout_sec=1,
            max_attempts=3,
            dedup_key="",
            request_fn=request_fn,
        )
        self.assertEqual(code, 400)
        self.assertEqual(source, "none")
        self.assertEqual(json.loads(body.decode("utf-8"))["error"], "INVALID_MODEL_ROUTE")
        request_fn.assert_not_called()


class TestSupervisorAndSubagentIntegration(unittest.TestCase):
    def test_supervisor_can_use_localai_when_ollama_health_is_false(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "qwen-supervisor",
                "supervisor_provider": "localai",
            },
            "subagents": [
                {"name": "docs_maintainer", "model": "qwen-docs", "provider": "localai"}
            ],
        }
        with (
            mock.patch.object(supervisor, "is_gateway_reachable", return_value=True),
            mock.patch.object(supervisor, "unavailable_model_labels", return_value=[]),
        ):
            allowed, reason = supervisor._supervisor_llm_eligibility(
                config,
                {"ollama_alive": False},
                use_llm=True,
            )

        self.assertTrue(allowed)
        self.assertIsNone(reason)

    def test_subagent_models_are_provider_qualified_before_sdk_build(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "qwen-supervisor",
                "supervisor_provider": "localai",
            },
            "subagents": [
                {"name": "docs_maintainer", "model": "qwen-docs"},
                {"name": "asset_qa_auditor", "model": "ollama::llama-qa"},
            ],
        }
        built = {item.name: item for item in build_subagents(config)}
        self.assertEqual(built["docs_maintainer"].model, "localai::qwen-docs")
        self.assertEqual(built["asset_qa_auditor"].model, "ollama::llama-qa")

    def test_pinned_child_can_use_a_different_provider_than_supervisor(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "ministral-main",
            },
            "subagents": [
                {"name": "docs_maintainer", "model": "localai::qwen-docs"}
            ],
        }
        routing = resolve_configured_agent_routing(config)
        self.assertEqual(routing["supervisor_model"], "ollama::ministral-main")
        self.assertEqual(routing["subagent_models"]["docs_maintainer"], "localai::qwen-docs")


if __name__ == "__main__":
    unittest.main()
