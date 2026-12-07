"""Regression tests for transactional 3D preview commits and manual-lock safety."""
from __future__ import annotations

import sqlite3
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import pbr_tools  # noqa: E402


def _fake_png_bytes(width: int = 800, height: int = 600, payload_size: int = 9000) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + bytes([8, 2, 0, 0, 0])
        + (b"\x00" * payload_size)
    )


class Test3DAssetPreviewCommitSafety(unittest.TestCase):
    def _prepare(self, root: Path, asset_id: str, locked: int):
        assets_root = root / "Assets"
        thumbs = assets_root / "_Thumbnails"
        thumbs.mkdir(parents=True)
        pipeline = root / "Pipeline"
        pipeline.mkdir()
        db = root / "knowledge.db"
        source = root / "fresh-preview.png"
        source.write_bytes(_fake_png_bytes())

        old_name = f"bw_{asset_id[:12]}_old.png"
        old_path = thumbs / old_name
        old_bytes = b"previous committed preview - must survive"
        old_path.write_bytes(old_bytes)

        conn = sqlite3.connect(db)
        conn.execute("""
            CREATE TABLE assets (
                asset_id TEXT PRIMARY KEY,
                preview_rel TEXT,
                has_preview INTEGER,
                relink_status TEXT,
                vision_qa_status TEXT,
                qa_verified INTEGER,
                score INTEGER,
                user_flagged INTEGER,
                manual_user_locked INTEGER
            )
        """)
        conn.execute(
            """
            INSERT INTO assets (
                asset_id, preview_rel, has_preview, relink_status,
                vision_qa_status, qa_verified, score, user_flagged, manual_user_locked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (asset_id, f"_Thumbnails/{old_name}", 1, "PENDING", "NEEDS_REAL_PREVIEW", 0, 3, 1, locked),
        )
        conn.commit()
        conn.close()

        cfg = {
            "paths": {
                "assets_root": str(assets_root),
                "pipeline_dir": str(pipeline),
                "knowledge_db": str(db),
            }
        }
        fake_core = types.ModuleType("studio_core")
        fake_core.get_db_connection = lambda _db: sqlite3.connect(db)
        return assets_root, thumbs, db, source, old_path, old_bytes, cfg, fake_core

    def test_locked_asset_does_not_overwrite_or_delete_previous_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            values = self._prepare(Path(tmp), "asset-locked-001", locked=1)
            assets_root, thumbs, db, source, old_path, old_bytes, cfg, fake_core = values
            with (
                mock.patch.object(pbr_tools, "_load_cfg", return_value=cfg),
                mock.patch.dict(sys.modules, {"studio_core": fake_core}),
            ):
                result = pbr_tools.commit_3d_asset_result(
                    "asset-locked-001",
                    str(source),
                    "PASS",
                    rebuild_gallery=False,
                )

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "ASSET_MANUALLY_LOCKED")
            self.assertEqual(old_path.read_bytes(), old_bytes)
            self.assertEqual(
                sorted(path.name for path in thumbs.iterdir()),
                [old_path.name],
            )
            conn = sqlite3.connect(db)
            row = conn.execute(
                "SELECT preview_rel, qa_verified, score, manual_user_locked FROM assets WHERE asset_id=?",
                ("asset-locked-001",),
            ).fetchone()
            conn.close()
            self.assertEqual(row, (f"_Thumbnails/{old_path.name}", 0, 3, 1))

    def test_successful_commit_points_to_new_preview_then_removes_old_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            values = self._prepare(Path(tmp), "asset-open-001", locked=0)
            assets_root, thumbs, db, source, old_path, old_bytes, cfg, fake_core = values
            with (
                mock.patch.object(pbr_tools, "_load_cfg", return_value=cfg),
                mock.patch.dict(sys.modules, {"studio_core": fake_core}),
            ):
                result = pbr_tools.commit_3d_asset_result(
                    "asset-open-001",
                    str(source),
                    "PASS",
                    rebuild_gallery=False,
                )

            self.assertTrue(result["ok"])
            new_rel = result["preview_rel"]
            new_path = assets_root / new_rel
            self.assertTrue(new_path.is_file())
            self.assertEqual(new_path.read_bytes(), source.read_bytes())
            self.assertFalse(old_path.exists())
            self.assertTrue(result["superseded_preview_deleted"])
            conn = sqlite3.connect(db)
            row = conn.execute(
                "SELECT preview_rel, has_preview, relink_status, vision_qa_status, qa_verified, score "
                "FROM assets WHERE asset_id=?",
                ("asset-open-001",),
            ).fetchone()
            conn.close()
            self.assertEqual(
                row,
                (new_rel, 1, "RELINKED_PASS", "PASS", 1, 5),
            )


if __name__ == "__main__":
    unittest.main()
