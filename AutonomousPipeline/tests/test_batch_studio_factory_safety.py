from __future__ import annotations

import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from AutonomousPipeline.tools import batch_studio_factory as factory


class TestBatchStudioFactorySafety(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "Assets"
        self.thumbs = self.root / "_Thumbnails"
        self.thumbs.mkdir(parents=True)
        self.db = Path(self.tmp.name) / "assets.sqlite"
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute(
                """
                CREATE TABLE assets (
                    asset_id TEXT PRIMARY KEY,
                    preview_rel TEXT,
                    has_preview INTEGER DEFAULT 0,
                    manual_user_locked INTEGER DEFAULT 0,
                    rigged INTEGER DEFAULT 0,
                    relink_status TEXT,
                    vision_qa_status TEXT,
                    qa_verified INTEGER DEFAULT 0,
                    score INTEGER DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                INSERT INTO assets
                    (asset_id, preview_rel, has_preview, manual_user_locked,
                     rigged, relink_status, vision_qa_status, qa_verified, score)
                VALUES (?, ?, 1, ?, 0, 'READY', 'PASS', 1, 5)
                """,
                ("asset-123", "_Thumbnails/old.png", 0),
            )
            conn.commit()
        self.old_preview = self.thumbs / "old.png"
        self.old_preview.write_bytes(b"old")
        self.new_preview = self.thumbs / "bw_asset-123_fresh.png"
        self.new_preview.write_bytes(b"fresh")
        self.get_db = mock.patch.object(
            factory.studio_core,
            "get_db_connection",
            side_effect=lambda *_args, **_kwargs: sqlite3.connect(self.db),
        )
        self.get_db.start()

    def tearDown(self) -> None:
        self.get_db.stop()
        self.tmp.cleanup()

    def _read_row(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute(
                """
                SELECT preview_rel, has_preview, manual_user_locked, rigged,
                       relink_status, vision_qa_status, qa_verified, score
                FROM assets WHERE asset_id='asset-123'
                """
            ).fetchone()

    def test_fresh_preview_commits_without_falsely_passing_vision_qa(self) -> None:
        result = factory._commit_prepared_preview_without_vision(
            {"asset_id": "asset-123"},
            {"preview_png": str(self.new_preview)},
            {"paths": {"assets_root": str(self.root)}},
            has_rig=True,
            needs_ai_paint=False,
        )
        self.assertTrue(result["ok"], msg=result)
        row = self._read_row()
        self.assertEqual(row[0], "_Thumbnails/bw_asset-123_fresh.png")
        self.assertEqual(row[1], 1)
        self.assertEqual(row[3], 1)
        self.assertEqual(row[4], "RELINK_PENDING")
        self.assertEqual(row[5], "NEEDS_REAL_PREVIEW")
        self.assertEqual(row[6], 0)
        self.assertEqual(row[7], 4)
        self.assertTrue(self.new_preview.is_file())
        self.assertFalse(self.old_preview.exists())

    def test_manual_lock_preserves_db_pointer_and_both_previews(self) -> None:
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE assets SET manual_user_locked=1 WHERE asset_id='asset-123'")
            conn.commit()
        result = factory._commit_prepared_preview_without_vision(
            {"asset_id": "asset-123"},
            {"preview_png": str(self.new_preview)},
            {"paths": {"assets_root": str(self.root)}},
            has_rig=False,
            needs_ai_paint=False,
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "ASSET_MANUALLY_LOCKED")
        self.assertEqual(self._read_row()[0], "_Thumbnails/old.png")
        self.assertTrue(self.old_preview.is_file())
        self.assertTrue(self.new_preview.is_file())

    def test_preview_outside_thumbnail_root_is_rejected_before_db_write(self) -> None:
        outside = self.root / "outside.png"
        outside.write_bytes(b"not a thumbnail")
        result = factory._commit_prepared_preview_without_vision(
            {"asset_id": "asset-123"},
            {"preview_png": str(outside)},
            {"paths": {"assets_root": str(self.root)}},
            has_rig=False,
            needs_ai_paint=False,
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "INVALID_OR_MISSING_FRESH_PREVIEW")
        self.assertEqual(self._read_row()[0], "_Thumbnails/old.png")
        self.assertTrue(self.old_preview.is_file())

    def test_repair_all_preserves_pending_paint_queue_and_selects_preview_pointer(self) -> None:
        queue_path = Path(self.tmp.name) / "logs" / "needs_hunyuan_paint_queue.json"
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text(__import__("json").dumps({"items": [{"asset_id": "old-pending", "queue_state": "pending"}]}), encoding="utf-8")
        captured = {}
        def query(sql, params=()):
            captured["sql"] = sql
            return []
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_load_corrupt_audit", return_value={"items": {}}),
            mock.patch.object(factory, "PROJECT_ROOT", Path(self.tmp.name)),
            mock.patch.object(factory, "_query_assets", side_effect=query),
        ):
            # The function's queue path is a local constant derived from PROJECT_ROOT.
            summary = factory.run_mode_repair_all(1)
        payload = __import__("json").loads(queue_path.read_text(encoding="utf-8"))
        self.assertIn("preview_rel", captured["sql"])
        self.assertEqual(summary["needs_hunyuan_paint"], 1)
        self.assertEqual(payload["items"][0]["asset_id"], "old-pending")

    def test_batch_loop_continues_after_per_asset_exception_and_reports_partial(self) -> None:
        rows = [{"asset_id": "bad", "name": "Bad"}, {"asset_id": "good", "name": "Good"}]
        with (
            mock.patch.object(factory, "_process_3d_asset", side_effect=[RuntimeError("worker crash"), {"status": "PASS", "glb_exported": True}]),
            mock.patch("builtins.print"),
        ):
            summary = factory._run_batch_loop("unit", rows, {}, {}, {"items": {}})
        self.assertEqual(summary["processed"], 2)
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["errors"][0]["asset_id"], "bad")
        self.assertFalse(factory._batch_result_is_success({"summary": summary}))

    def test_batch_result_is_partial_when_any_asset_failed(self) -> None:
        self.assertTrue(factory._batch_result_is_success({"summary": {"processed": 2, "failed": 0}}))
        self.assertFalse(factory._batch_result_is_success({"summary": {"processed": 2, "failed": 1}}))
        self.assertFalse(factory._batch_result_is_success({"summary": {"failed": 0, "paint_queue_write_error": "disk full"}}))

    def test_cli_rejects_non_positive_batch_limit(self) -> None:
        with mock.patch.object(sys, "argv", ["batch_studio_factory.py", "--mode", "repair-all", "--limit", "0"]):
            with self.assertRaises(SystemExit) as raised:
                factory.main()
        self.assertEqual(raised.exception.code, 2)

    def test_unreadable_existing_paint_queue_is_preserved(self) -> None:
        queue_path = Path(self.tmp.name) / "logs" / "needs_hunyuan_paint_queue.json"
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text("{broken json", encoding="utf-8")
        before = queue_path.read_bytes()
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_load_corrupt_audit", return_value={"items": {}}),
            mock.patch.object(factory, "PROJECT_ROOT", Path(self.tmp.name)),
            mock.patch.object(factory, "_query_assets", return_value=[]),
        ):
            summary = factory.run_mode_repair_all(1)
        self.assertTrue(summary["paint_queue_write_error"])
        self.assertEqual(queue_path.read_bytes(), before)

    def test_factory_main_records_pbr_and_vision_execution_context(self) -> None:
        route = {"provider": "ollama", "model_id": "vision-test", "qualified_model": "ollama::vision-test"}
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_resolve_vision_model_route", return_value=route),
            mock.patch.object(factory, "build_3d_execution_context", return_value={"models": [{"role": "pbr_art_director_optional", "route": "ollama_api_generate"}]}),
            mock.patch.object(factory, "run_orchestrated_job", return_value={"ok": True, "result": {"summary": {"failed": 0}}}) as orchestrated,
            mock.patch.object(sys, "argv", ["batch_studio_factory.py", "--mode", "near4", "--limit", "2", "--allow-non-commercial"]),
        ):
            self.assertEqual(factory.main(), 0)
        kwargs = orchestrated.call_args.kwargs
        self.assertEqual(kwargs["execution_context"]["mode"], "near4")
        self.assertTrue(kwargs["execution_context"]["vision_qa_active"])
        self.assertTrue(kwargs["execution_context"]["non_commercial_opt_in"])
        self.assertTrue(callable(kwargs["result_is_success"]))
        self.assertTrue(kwargs["result_is_success"]({"summary": {"failed": 0}}))
        self.assertFalse(kwargs["result_is_success"]({"summary": {"failed": 2}}))

    def test_repair_all_mode_is_admitted_by_resource_orchestrator(self) -> None:
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "build_3d_execution_context", return_value={}),
            mock.patch.object(factory, "run_orchestrated_job", return_value={"ok": False, "state": "BLOCKED_RESOURCE"}) as orchestrated,
            mock.patch.object(sys, "argv", ["batch_studio_factory.py", "--mode", "repair-all", "--limit", "1"]),
        ):
            exit_code = factory.main()
        self.assertEqual(exit_code, 2)
        orchestrated.assert_called_once()
        args, kwargs = orchestrated.call_args
        self.assertEqual(args[0], "blender_studio_factory")
        self.assertFalse(kwargs["manage_gpu_guard"])
        self.assertFalse(kwargs["allow_non_commercial"])
        self.assertFalse(kwargs["execution_context"]["vision_qa_active"])
        self.assertEqual(
            kwargs["execution_context"]["repair_all_policy"],
            "PREPARE_ONLY_NEEDS_REAL_PREVIEW",
        )


    def test_preview_symlink_to_outside_thumbnail_root_is_rejected(self) -> None:
        outside = self.root / "outside.png"
        outside.write_bytes(b"outside")
        link = self.thumbs / "bw_asset-123_link.png"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Symlink creation unavailable on this Windows host: {exc}")
        result = factory._commit_prepared_preview_without_vision(
            {"asset_id": "asset-123"},
            {"preview_png": str(link)},
            {"paths": {"assets_root": str(self.root)}},
            has_rig=False,
            needs_ai_paint=False,
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "INVALID_OR_MISSING_FRESH_PREVIEW")
        self.assertEqual(self._read_row()[0], "_Thumbnails/old.png")
        self.assertTrue(outside.is_file())

    def test_malformed_existing_paint_queue_is_preserved(self) -> None:
        queue_path = Path(self.tmp.name) / "logs" / "needs_hunyuan_paint_queue.json"
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text('{"items": {"not": "a list"}}', encoding="utf-8")
        before = queue_path.read_bytes()
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_load_corrupt_audit", return_value={"items": {}}),
            mock.patch.object(factory, "PROJECT_ROOT", Path(self.tmp.name)),
            mock.patch.object(factory, "_query_assets", return_value=[]),
        ):
            summary = factory.run_mode_repair_all(1)
        self.assertTrue(summary["paint_queue_write_error"])
        self.assertEqual(queue_path.read_bytes(), before)

    def test_atomic_queue_replace_failure_preserves_original_and_removes_temp(self) -> None:
        queue_path = Path(self.tmp.name) / "logs" / "needs_hunyuan_paint_queue.json"
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text('{"items": [{"asset_id": "pending-1"}]}', encoding="utf-8")
        before = queue_path.read_bytes()
        tmp_path = queue_path.with_suffix(queue_path.suffix + ".tmp")
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_load_corrupt_audit", return_value={"items": {}}),
            mock.patch.object(factory, "PROJECT_ROOT", Path(self.tmp.name)),
            mock.patch.object(factory, "_query_assets", return_value=[]),
            mock.patch.object(Path, "replace", autospec=True, side_effect=OSError("simulated atomic replace failure")),
        ):
            summary = factory.run_mode_repair_all(1)
        self.assertTrue(summary["paint_queue_write_error"])
        self.assertEqual(queue_path.read_bytes(), before)
        self.assertFalse(tmp_path.exists())

    def test_triage_low_propagates_worker_failures_to_batch_success_gate(self) -> None:
        low_rows = [{"asset_id": "low-1", "name": "Low", "track": "3D_ASSET", "locked": 0, "relink_status": "READY"}]
        with (
            mock.patch.object(factory, "_load_config", return_value={"team_3d_settings": {}, "paths": {"assets_root": str(self.root)}}),
            mock.patch.object(factory, "_load_corrupt_audit", return_value={"items": {}}),
            mock.patch.object(factory, "_query_assets", side_effect=[low_rows, []]),
            mock.patch.object(factory, "_run_batch_loop", return_value={
                "processed": 1, "passed": 0, "rejected": 0, "corrupt": 0, "failed": 1
            }),
            mock.patch.object(factory, "TRIAGE_REPORT_PATH", Path(self.tmp.name) / "triage.json"),
        ):
            result = factory.run_mode_triage_low(5, upgrade_3d=True)
        self.assertEqual(result["upgrade_pass"]["failed"], 1)
        self.assertFalse(factory._batch_result_is_success(result))

    def test_batch_result_rejects_nested_triage_failure(self) -> None:
        self.assertFalse(factory._batch_result_is_success({
            "mode": "triage-low",
            "upgrade_pass": {"attempted": 3, "passed": 2, "failed": 1},
        }))

if __name__ == "__main__":
    unittest.main()
