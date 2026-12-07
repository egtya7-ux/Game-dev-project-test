"""Regression tests for 3D team orchestration and fresh-render-only QA."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import run_3d_team  # noqa: E402


class Test3DTeamRuntimeValidation(unittest.TestCase):
    def test_provider_affinity_checks_selected_station_and_independent_vision_model(self):
        routing = {"requires_gateway": True}
        context = {
            "models": [
                {
                    "role": "station:mesh_uv_inspector",
                    "model_id": "mesh-checker-8b",
                    "provider": "localai",
                    "required_for_selected_path": True,
                },
                {
                    "role": "vision_qa",
                    "model_id": "vision-checker",
                    "provider": "ollama",
                    "required_for_selected_path": True,
                },
            ]
        }
        vision = {
            "provider": "ollama",
            "model_id": "vision-checker",
            "qualified_model": "ollama::vision-checker",
        }
        with (
            mock.patch.object(run_3d_team, "resolve_3d_team_routing", return_value=routing),
            mock.patch.object(run_3d_team, "require_provider_runtime") as provider_runtime,
            mock.patch.object(run_3d_team, "_resolve_vision_model_route", return_value=vision),
            mock.patch.object(run_3d_team, "is_gateway_reachable", return_value=True),
            mock.patch.object(run_3d_team, "is_model_available", return_value=True),
            mock.patch.object(run_3d_team, "_assert_vision_model_capable") as capability,
        ):
            result = run_3d_team._validate_3d_model_runtime(
                {"team_3d_settings": {}},
                station="mesh_uv_inspector",
                execution_context=context,
            )

        provider_runtime.assert_called_once_with(
            routing,
            selections=[{
                "provider": "localai",
                "model_id": "mesh-checker-8b",
                "qualified_model": "localai::mesh-checker-8b",
            }],
        )
        capability.assert_called_once_with("ollama", "vision-checker")
        self.assertEqual(
            result["required_models_available"],
            ["localai::mesh-checker-8b", "ollama::vision-checker"],
        )
        self.assertEqual(
            result["vision_capability"],
            "verified_by_provider_metadata",
        )

    def test_legacy_direct_station_route_checks_exact_model_catalogue(self):
        context = {
            "models": [
                {
                    "role": "station:mesh_uv_inspector",
                    "model_id": "qwen3-8b-16k",
                    "provider": "ollama",
                    "required_for_selected_path": True,
                },
                {
                    "role": "pbr_art_director_optional",
                    "model_id": "localai::unsupported-planner",
                    "provider": None,
                    "route": "ollama_generate_alias_incompatible",
                    "required_for_selected_path": False,
                },
            ]
        }
        with (
            mock.patch.object(run_3d_team, "resolve_3d_team_routing", return_value={"requires_gateway": False}),
            mock.patch.object(run_3d_team, "unavailable_model_labels", return_value=[]) as unavailable,
        ):
            result = run_3d_team._validate_3d_model_runtime(
                {"team_3d_settings": {}},
                station="mesh_uv_inspector",
                execution_context=context,
            )

        unavailable.assert_called_once_with(
            [{
                "provider": "ollama",
                "model_id": "qwen3-8b-16k",
                "qualified_model": "ollama::qwen3-8b-16k",
            }]
        )
        self.assertIn("ollama::qwen3-8b-16k", result["required_models_available"])
        self.assertIn(
            "pbr_art_director:optional_route_not_compatible",
            result["catalogue_validation"],
        )


class Test3DTeamBatchOrchestration(unittest.TestCase):
    def setUp(self):
        self.item = {
            "asset_id": "asset-001",
            "name": "Test Asset",
            "track": "3D_ASSET",
            "path": "G:/Assets/TestAsset/model.glb",
        }
        self.config = {
            "team_3d_settings": {
                "max_retries": 1,
                "auto_rebuild_gallery": False,
            },
            "models": {"timeout_seconds": 5},
        }
        self.gpu_info = {"owner": "test-parent", "register_child": lambda _pid: None}

    def _common_patches(self):
        return (
            mock.patch.object(run_3d_team, "_load_config", return_value=self.config),
            mock.patch.object(
                run_3d_team,
                "get_next_relink_or_qa_batch",
                return_value={"count": 1, "items": [self.item]},
            ),
            mock.patch.object(
                run_3d_team,
                "_artifact_targets_for_item",
                return_value={
                    "preview_png": "G:/Assets/_Thumbnails/bw_asset001.png",
                    "out_blend": "G:/Assets/model_textured.blend",
                    "out_glb": "G:/Assets/model_game_ready.glb",
                },
            ),
            mock.patch.object(
                run_3d_team,
                "inspect_asset_and_plan_materials",
                return_value={"strategy": "ORIGINAL_TEXTURES", "model_file": self.item["path"]},
            ),
            mock.patch.object(run_3d_team, "_clear_fresh_preview_before_worker"),
            mock.patch.object(run_3d_team, "_cleanup_fresh_preview"),
        )

    def test_fresh_preview_targets_are_unique_and_separated_from_stable_library_preview(self):
        cfg = {"paths": {"assets_root": "G:/Assets"}}
        item = {"asset_id": "asset-001", "path": "G:/Assets/TestAsset/model.glb"}
        first = run_3d_team._artifact_targets_for_item(item, cfg, fresh_preview=True)
        second = run_3d_team._artifact_targets_for_item(item, cfg, fresh_preview=True)
        stable = run_3d_team._artifact_targets_for_item(item, cfg, fresh_preview=False)

        self.assertNotEqual(first["preview_png"], second["preview_png"])
        self.assertNotEqual(first["preview_png"], stable["preview_png"])
        self.assertTrue(Path(first["preview_png"]).name.startswith("bw_asset-001_"))
        self.assertTrue(Path(first["preview_png"]).name.endswith(".png"))
        self.assertEqual(Path(stable["preview_png"]).name, "bw_asset-001.png")

    def test_lookdev_station_uses_unique_preview_instead_of_overwriting_library_thumbnail(self):
        common = self._common_patches()
        targets_patch = common[2]
        with (
            common[0],
            common[1],
            targets_patch as targets,
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_station_once",
                new=mock.AsyncMock(return_value={"status": "OK", "station": "lookdev_photographer"}),
            ),
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, station="lookdev_photographer", gpu_info=self.gpu_info)
            )

        self.assertEqual(result["status"], "OK")
        self.assertTrue(targets.call_args.kwargs["fresh_preview"])

    def test_failed_blender_worker_never_inspects_or_commits_stale_preview(self):
        common = self._common_patches()
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                return_value={"ok": False, "rendered": False, "error": "worker failed"},
            ) as worker,
            mock.patch.object(run_3d_team, "inspect_render_with_vision_model") as vision,
            mock.patch.object(run_3d_team, "commit_3d_asset_result") as commit,
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, gpu_info=self.gpu_info)
            )

        worker.assert_called_once()
        self.assertIs(worker.call_args.kwargs["gpu_info"], self.gpu_info)
        self.assertFalse(worker.call_args.kwargs["use_gpu_guard"])
        vision.assert_not_called()
        commit.assert_not_called()
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["failed_asset_ids"], ["asset-001"])
        self.assertEqual(result["assets"][0]["status"], "BLENDER_WORKER_FAILED")

    def test_nonzero_blender_exit_never_inspects_or_commits_preview(self):
        common = self._common_patches()
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                return_value={
                    "ok": True,
                    "rendered": True,
                    "glb_exported": True,
                    "returncode": 1,
                },
            ) as worker,
            mock.patch.object(run_3d_team, "inspect_render_with_vision_model") as vision,
            mock.patch.object(run_3d_team, "commit_3d_asset_result") as commit,
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, gpu_info=self.gpu_info)
            )

        worker.assert_called_once()
        vision.assert_not_called()
        commit.assert_not_called()
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["failed_asset_ids"], ["asset-001"])
        self.assertEqual(result["assets"][0]["status"], "BLENDER_WORKER_FAILED")

    def test_nonzero_blender_retry_exit_never_commits_preview(self):
        common = self._common_patches()
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                side_effect=[
                    {"ok": True, "rendered": True, "glb_exported": True, "returncode": 0},
                    {"ok": True, "rendered": True, "glb_exported": True, "returncode": 1},
                ],
            ) as worker,
            mock.patch.object(
                run_3d_team,
                "inspect_render_with_vision_model",
                return_value={"ok": True, "verdict": "REJECT", "reason": "retry required"},
            ) as vision,
            mock.patch.object(run_3d_team, "commit_3d_asset_result") as commit,
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, gpu_info=self.gpu_info)
            )

        self.assertEqual(worker.call_count, 2)
        self.assertEqual(vision.call_count, 1)
        commit.assert_not_called()
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["failed_asset_ids"], ["asset-001"])
        self.assertEqual(result["assets"][0]["status"], "BLENDER_RETRY_FAILED")

    def test_missing_game_ready_glb_blocks_vision_qa_and_commit(self):
        common = self._common_patches()
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                return_value={"ok": True, "rendered": True, "glb_exported": False},
            ),
            mock.patch.object(run_3d_team, "inspect_render_with_vision_model") as vision,
            mock.patch.object(run_3d_team, "commit_3d_asset_result") as commit,
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, gpu_info=self.gpu_info)
            )

        vision.assert_not_called()
        commit.assert_not_called()
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["failed_asset_ids"], ["asset-001"])
        self.assertEqual(result["assets"][0]["status"], "BLENDER_WORKER_FAILED")

    def test_successful_worker_reuses_parent_guard_for_child_registration(self):
        common = self._common_patches()
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                return_value={"ok": True, "rendered": True, "glb_exported": True},
            ) as worker,
            mock.patch.object(
                run_3d_team,
                "inspect_render_with_vision_model",
                return_value={"ok": True, "verdict": "PASS", "reason": "verified"},
            ) as vision,
            mock.patch.object(
                run_3d_team,
                "commit_3d_asset_result",
                return_value={"ok": True},
            ) as commit,
            mock.patch.object(run_3d_team, "record_subagent_memory"),
        ):
            result = asyncio.run(
                run_3d_team.run_batch(1, gpu_info=self.gpu_info)
            )

        worker.assert_called_once()
        self.assertIs(worker.call_args.kwargs["gpu_info"], self.gpu_info)
        self.assertFalse(worker.call_args.kwargs["use_gpu_guard"])
        vision.assert_called_once()
        commit.assert_called_once()
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["failed_asset_ids"], [])

    def test_rejected_vision_qa_is_failed_even_when_rejection_is_committed(self):
        common = self._common_patches()
        self.config["team_3d_settings"]["max_retries"] = 0
        with (
            common[0],
            common[1],
            common[2],
            common[3],
            common[4],
            common[5],
            mock.patch.object(
                run_3d_team,
                "run_blender_factory_worker",
                return_value={"ok": True, "rendered": True, "glb_exported": True},
            ),
            mock.patch.object(
                run_3d_team,
                "inspect_render_with_vision_model",
                return_value={"ok": True, "verdict": "REJECT", "reason": "poor framing"},
            ),
            mock.patch.object(
                run_3d_team,
                "commit_3d_asset_result",
                return_value={"ok": True, "vision_qa_status": "REJECT"},
            ),
            mock.patch.object(run_3d_team, "record_subagent_memory"),
        ):
            result = asyncio.run(run_3d_team.run_batch(1, gpu_info=self.gpu_info))

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["failed_asset_ids"], ["asset-001"])
        self.assertEqual(result["assets"][0]["status"], "VISION_QA_REJECTED")
        self.assertTrue(result["assets"][0]["commit"]["ok"])


if __name__ == "__main__":
    unittest.main()
