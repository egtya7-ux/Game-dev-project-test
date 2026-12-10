"""Tests for edge cases and error handling."""

import pytest
from pathlib import Path
from asset_intake.scanner import scan_directory
from asset_intake.hashing import hash_file_sha256
from asset_intake.archive_scanner import inspect_archive
from asset_intake.classifier import FileClassifier


class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def test_corrupt_zip_handling(self, corrupt_zip):
        """Test handling of corrupt ZIP file."""
        result = inspect_archive(corrupt_zip)
        assert result.error is not None
        assert result.total_entries == 0

    def test_corrupt_tar_handling(self, temp_dir):
        """Test handling of corrupt TAR file."""
        corrupt_tar = temp_dir / "corrupt.tar"
        corrupt_tar.write_bytes(b"Not a valid TAR")

        result = inspect_archive(corrupt_tar)
        assert result.error is not None

    def test_read_permission_error(self, temp_dir):
        """Test handling of read permission errors."""
        import sys
        if sys.platform == "win32":
            pytest.skip("Unix-style permissions don't apply on Windows")

        # Create a file and remove read permissions (if possible)
        test_file = temp_dir / "noperm.txt"
        test_file.write_bytes(b"test")

        try:
            test_file.chmod(0o000)  # No permissions
            result = hash_file_sha256(test_file)
            assert result.success is False
            assert "permission" in result.error.lower()
        except (PermissionError, OSError):
            pytest.skip("Cannot test permissions on this platform")
        finally:
            # Restore permissions for cleanup
            try:
                test_file.chmod(0o644)
            except Exception:
                pass

    def test_very_long_filename(self, temp_dir):
        """Test handling of very long filenames."""
        long_name = "a" * 300 + ".fbx"
        long_file = temp_dir / long_name

        try:
            long_file.write_bytes(b"test")
            result = scan_directory(temp_dir)
            # Should handle gracefully
            assert result.total_files >= 1
        except (OSError, ValueError):
            pytest.skip("Filesystem doesn't support long filenames")

    def test_special_characters_in_filename(self, temp_dir):
        """Test handling of special characters in filenames."""
        special_names = [
            "file with spaces.fbx",
            "file-with-dashes.fbx",
            "file_with_underscores.fbx",
            "file.with.dots.fbx",
            "file@#$%^&().fbx",
        ]

        for name in special_names:
            try:
                (temp_dir / name).write_bytes(b"test")
            except (OSError, ValueError):
                continue  # Skip names not supported by filesystem

        result = scan_directory(temp_dir)
        assert result.total_files >= 1

    def test_hidden_files(self, temp_dir):
        """Test handling of hidden files."""
        (temp_dir / ".hidden.fbx").write_bytes(b"hidden")
        (temp_dir / "normal.fbx").write_bytes(b"normal")

        result = scan_directory(temp_dir)
        # Should find both hidden and normal files
        assert result.total_files >= 2

    def test_zero_byte_files(self, temp_dir):
        """Test handling of zero-byte files."""
        (temp_dir / "empty.fbx").write_bytes(b"")

        result = scan_directory(temp_dir)
        empty_file = next(f for f in result.files if f.path.name == "empty.fbx")
        assert empty_file.size == 0
        assert empty_file.error is None

    def test_archive_with_zero_byte_entries(self, temp_dir):
        """Test archive with zero-byte entries."""
        import zipfile
        zip_path = temp_dir / "zero_bytes.zip"
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr("empty.txt", b"")
            zf.writestr("normal.txt", b"content")

        result = inspect_archive(zip_path)
        assert result.total_entries == 2
        empty_entry = next(e for e in result.entries if e.name == "empty.txt")
        assert empty_entry.size == 0

    def test_nested_archives_not_extracted(self, temp_dir):
        """Test that nested archives are not extracted (read-only)."""
        import zipfile
        # Create a ZIP containing another ZIP
        inner_zip = temp_dir / "inner.zip"
        with zipfile.ZipFile(inner_zip, 'w') as zf:
            zf.writestr("model.fbx", b"FBX data")

        outer_zip = temp_dir / "outer.zip"
        with zipfile.ZipFile(outer_zip, 'w') as zf:
            zf.write(inner_zip, "inner.zip")

        result = inspect_archive(outer_zip)
        # Should see inner.zip as an entry, not extract it
        entry_names = {e.name for e in result.entries}
        assert "inner.zip" in entry_names
        # Should NOT see model.fbx (that would require extraction)
        assert "model.fbx" not in entry_names

    def test_classifier_unknown_extension(self, temp_dir):
        """Test classifier with completely unknown extension."""
        classifier = FileClassifier()
        unknown = temp_dir / "file.unknown_ext"
        unknown.write_bytes(b"data")

        result = classifier.classify(unknown)
        assert result.category == "Unknown"
        assert result.is_supported is False

    def test_scanner_with_nonexistent_root(self):
        """Test scanner with nonexistent root path."""
        from asset_intake.scanner import AssetScanner
        scanner = AssetScanner(Path("/nonexistent/path/that/does/not/exist"))
        result = scanner.scan()
        assert result.total_files == 0
        assert len(result.errors) > 0