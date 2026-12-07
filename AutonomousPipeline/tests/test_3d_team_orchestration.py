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


if __name__ == "__main__":
    unittest.main()
