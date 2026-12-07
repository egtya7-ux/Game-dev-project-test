"""Safety regressions for Inbox quarantine and archive extraction."""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

PIPE_DIR = Path(__file__).resolve().parents[1]
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

import process_inbox_downloads as inbox


class TestInboxQuarantineAndZipSafety(unittest.TestCase):
    def test_duplicate_quarantine_preserves_original_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "duplicate.gma"
            source.write_bytes(b"keep-this-file")
            quarantine = root / "quarantine"
            with mock.patch.object(inbox, "QUARANTINE_DIR", quarantine):
                moved = inbox.quarantine_path(source, "duplicate_gma")
            self.assertFalse(source.exists())
            self.assertEqual(moved.read_bytes(), b"keep-this-file")
            self.assertTrue(moved.is_relative_to(quarantine))

    def test_zip_parent_traversal_is_rejected_without_writing_outside(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "malicious.zip"
            destination = root / "extract"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../escaped.txt", "not allowed")
            with self.assertRaisesRegex(ValueError, "Unsafe ZIP path"):
                inbox.safe_extract_zip(archive, destination)
            self.assertFalse((root / "escaped.txt").exists())

    def test_valid_zip_extracts_within_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "valid.zip"
            destination = root / "extract"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("models/character.txt", "valid content")
            count = inbox.safe_extract_zip(archive, destination)
            self.assertEqual(count, 1)
            self.assertEqual((destination / "models" / "character.txt").read_text(), "valid content")

    def test_zip_backslash_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "backslash.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("..\\escaped.txt", "blocked")
            with self.assertRaisesRegex(ValueError, "Unsafe ZIP path"):
                inbox.safe_extract_zip(archive, root / "extract")
            self.assertFalse((root / "escaped.txt").exists())

    def test_zip_case_colliding_members_are_rejected_before_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "case-collision.zip"
            destination = root / "extract"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Models/hero.txt", "one")
                zf.writestr("models/HERO.txt", "two")
            with self.assertRaisesRegex(ValueError, "duplicate or case-colliding"):
                inbox.safe_extract_zip(archive, destination)
            self.assertFalse(destination.exists())

    def test_zip_file_directory_conflict_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "file-dir-conflict.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("models", "file")
                zf.writestr("models/hero.txt", "child")
            with self.assertRaisesRegex(ValueError, "file/directory path conflict"):
                inbox.safe_extract_zip(archive, root / "extract")

    def test_zip_symlink_member_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "symlink.zip"
            destination = root / "extract"
            info = zipfile.ZipInfo("link")
            info.create_system = 3
            info.external_attr = (0o120777 << 16)
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr(info, "../outside")
            with self.assertRaisesRegex(ValueError, "symlink rejected"):
                inbox.safe_extract_zip(archive, destination)


if __name__ == "__main__":
    unittest.main()
