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
from agents.subagents import build_3d_team_subagents, build_subagents
from run_3d_team import _resolve_base_url, build_station_agent
from tools.agent_model_runtime import (
    GATEWAY_BASE_URL,
    build_3d_execution_context,
    infer_provider_from_base_url,
    is_model_available,
    parse_model_reference,
    resolve_configured_agent_routing,
    resolve_3d_station_model,
    resolve_3d_team_routing,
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
        # ADAPT-2 (D1): gateway accepts cloud pins (openrouter/nvidia/mistral) per routing
        # hardening; INVALID_MODEL_ROUTE is now exercised with a truly unknown prefix.
        # Supervisor-side parse_model_reference remains local-only (localai/ollama).
        request_fn = mock.Mock()
        code, body, source = self.controller._run_upstream_loop(
            {"model": "mysteryprovider::model-a", "messages": []},
            timeout_sec=1,
            max_attempts=3,
            dedup_key="",
            request_fn=request_fn,
        )
        self.assertEqual(code, 400)
        self.assertEqual(source, "none")
        self.assertEqual(json.loads(body.decode("utf-8"))["error"], "INVALID_MODEL_ROUTE")
        request_fn.assert_not_called()


class Test3DProviderAffinity(unittest.TestCase):
    def _config(self):
        return {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "3d-coordinator",
            },
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "local-mesh", "provider": "localai", "description": "Mesh"},
                {"name": "pbr_material_artist", "model": "pbr-model", "description": "PBR"},
                {"name": "lookdev_photographer", "model": "ollama::lookdev-model", "description": "Lookdev"},
                {"name": "visual_qa_judge", "model": "vision-model", "description": "Vision"},
            ],
        }

    def test_3d_stations_resolve_independent_provider_affinity(self):
        routing = resolve_3d_team_routing(self._config())
        self.assertTrue(routing["requires_gateway"])
        self.assertEqual(routing["coordinator_model"], "ollama::3d-coordinator")
        self.assertEqual(routing["base_url"], GATEWAY_BASE_URL)
        self.assertEqual(routing["station_models"], {
            "mesh_uv_inspector": "localai::local-mesh",
            "pbr_material_artist": "ollama::pbr-model",
            "lookdev_photographer": "ollama::lookdev-model",
            "visual_qa_judge": "ollama::vision-model",
        })

    def test_omitted_station_model_inherits_coordinator_model(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "main-model",
            },
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "localai::mesh-model"}
            ],
        }
        model, routing = resolve_3d_station_model("pbr_material_artist", config)
        self.assertEqual(model, "ollama::main-model")
        self.assertTrue(routing["requires_gateway"])

    def test_3d_execution_context_records_legacy_provider_and_selected_roles(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "ministral-8b-16k:latest",
            },
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "qwen3-8b-16k:latest"},
                {"name": "pbr_material_artist", "model": "qwen3-8b-16k:latest"},
            ],
        }
        context = build_3d_execution_context(
            config,
            station="mesh_uv_inspector",
            vision_active=False,
        )
        self.assertEqual(context["routing_mode"], "legacy_unqualified")
        self.assertEqual(context["agent_route"], "legacy_base_url_provider_unpinned")
        self.assertIsNone(context["resource_policy"]["min_vram_mb"])
        self.assertFalse(context["license_policy"]["commercial_cleared"])
        roles = {item["role"]: item for item in context["models"]}
        self.assertEqual(roles["pbr_art_director_optional"]["provider"], "ollama")
        self.assertEqual(
            roles["station:mesh_uv_inspector"]["model_id"],
            "qwen3-8b-16k:latest",
        )
        self.assertEqual(
            roles["station:mesh_uv_inspector"]["provider"],
            "ollama",
        )
        self.assertFalse(roles["station:mesh_uv_inspector"]["provider_pinned"])
        self.assertNotIn("vision_qa", roles)

    def test_3d_execution_context_records_pinned_station_and_independent_vision_route(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "ollama::ministral-main",
                "supervisor_provider": "ollama",
            },
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "localai::mesh-model"},
                {"name": "visual_qa_judge", "model": "ollama::vision-agent"},
            ],
        }
        context = build_3d_execution_context(
            config,
            station="mesh_uv_inspector",
            vision_route={
                "provider": "ollama",
                "model_id": "qwen35-08b-vision:latest",
                "qualified_model": "ollama::qwen35-08b-vision:latest",
            },
            vision_active=True,
        )
        self.assertEqual(context["routing_mode"], "provider_affinity")
        roles = {item["role"]: item for item in context["models"]}
        self.assertEqual(roles["station:mesh_uv_inspector"]["provider"], "localai")
        self.assertEqual(
            roles["station:mesh_uv_inspector"]["model_id"],
            "mesh-model",
        )
        self.assertTrue(roles["station:mesh_uv_inspector"]["provider_pinned"])
        self.assertEqual(roles["vision_qa"]["provider"], "ollama")
        self.assertTrue(roles["vision_qa"]["provider_pinned"])

    def test_localai_supervisor_is_not_misreported_as_ollama_pbr_planner(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "localai::supervisor-model",
                "supervisor_provider": "localai",
            },
            "team_3d_subagents": [],
        }
        context = build_3d_execution_context(config, vision_active=False)
        planner = context["models"][0]
        self.assertEqual(planner["role"], "pbr_art_director_optional")
        self.assertEqual(planner["route"], "ollama_generate_alias_incompatible")
        self.assertIsNone(planner["provider"])
        self.assertFalse(planner["required_for_selected_path"])

    def test_3d_subagent_builder_uses_resolved_provider_qualified_models(self):
        config = self._config()
        built = {item.name: item for item in build_3d_team_subagents(config)}
        self.assertEqual(built["mesh_uv_inspector"].model, "localai::local-mesh")
        self.assertEqual(built["pbr_material_artist"].model, "ollama::pbr-model")
        self.assertEqual(built["lookdev_photographer"].model, "ollama::lookdev-model")
        self.assertEqual(built["visual_qa_judge"].model, "ollama::vision-model")

    def test_legacy_3d_config_preserves_unqualified_station_models(self):
        config = {
            "models": {
                "base_url": "http://127.0.0.1:11434/v1",
                "supervisor_model": "legacy-coordinator",
            },
            "team_3d_subagents": [
                {"name": "mesh_uv_inspector", "model": "legacy-mesh"}
            ],
        }
        routing = resolve_3d_team_routing(config)
        self.assertFalse(routing["requires_gateway"])
        self.assertEqual(routing["coordinator_model"], "legacy-coordinator")
        self.assertEqual(routing["station_models"]["mesh_uv_inspector"], "legacy-mesh")

    def test_explicit_provider_mode_requires_gateway_and_live_model_catalogue(self):
        config = self._config()
        with (
            mock.patch("run_3d_team.require_provider_runtime", side_effect=RuntimeError("not ready")),
            mock.patch("run_3d_team._load_persona_excerpt", return_value="persona"),
        ):
            with self.assertRaisesRegex(RuntimeError, "not ready"):
                build_station_agent("mesh_uv_inspector", config)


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
                {
                    "name": "docs_maintainer",
                    "model": "qwen-docs",
                    "description": "Maintain project documentation.",
                },
                {
                    "name": "asset_qa_auditor",
                    "model": "ollama::llama-qa",
                    "description": "Audit asset quality.",
                },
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
