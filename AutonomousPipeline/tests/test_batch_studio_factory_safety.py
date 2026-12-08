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


if __name__ == "__main__":
    unittest.main()
