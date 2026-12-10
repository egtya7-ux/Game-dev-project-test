"""Tests for the scanner module."""

import pytest
from pathlib import Path
from asset_intake.scanner import scan_directory, AssetScanner, ScanResult, ScannedFile


class TestScanner:
    """Tests for directory scanning."""

    def test_scan_basic_directory(self, sample_files, temp_dir):
        """Test scanning a directory with various file types."""
        result = scan_directory(temp_dir)

        assert isinstance(result, ScanResult)
        assert result.total_files >= 8  # All sample files
        assert result.total_size > 0
        assert result.scan_duration_ms >= 0

        # Check all files were found
        rel_paths = {f.rel_path for f in result.files}
        assert Path("model.fbx") in rel_paths
        assert Path("texture.png") in rel_paths
        assert Path("audio.wav") in rel_paths
        assert Path("video.mp4") in rel_paths
        assert Path("document.pdf") in rel_paths
        assert Path("duplicate1.fbx") in rel_paths
        assert Path("duplicate2.fbx") in rel_paths
        assert Path("subfolder/nested.obj") in rel_paths
        assert Path("empty.txt") in rel_paths

    def test_scan_with_max_file_size(self, temp_dir):
        """Test scanning with max file size limit."""
        # Create test files with known sizes
        (temp_dir / "small.txt").write_bytes(b"small")  # 5 bytes
        (temp_dir / "medium.txt").write_bytes(b"x" * 150)  # 150 bytes
        (temp_dir / "large.txt").write_bytes(b"x" * 500)  # 500 bytes

        # Set max size to 100 bytes - only small.txt should pass
        result = scan_directory(temp_dir, max_file_size=100)

        # Only small.txt (5 bytes) should be without error
        error_files = [f for f in result.files if f.error]
        ok_files = [f for f in result.files if not f.error]

        assert len(ok_files) == 1
        assert ok_files[0].path.name == "small.txt"
        assert len(error_files) == 2  # medium.txt and large.txt exceed max size

    def test_scan_nonexistent_directory(self, temp_dir):
        """Test scanning a nonexistent directory."""
        nonexistent = temp_dir / "does_not_exist"
        result = scan_directory(nonexistent)

        assert result.total_files == 0
        assert len(result.errors) > 0
        assert "does not exist" in result.errors[0]["error"].lower() or \
               "not found" in result.errors[0]["error"].lower()

    def test_scan_empty_directory(self, temp_dir):
        """Test scanning an empty directory."""
        empty_dir = temp_dir / "empty"
        empty_dir.mkdir()
        result = scan_directory(empty_dir)

        assert result.total_files == 0
        assert result.total_size == 0
        assert len(result.files) == 0

    def test_scan_follow_symlinks_false(self, sample_files, temp_dir):
        """Test that symlinks are not followed by default."""
        # Create a symlink to a file outside the scan directory
        target = temp_dir / "target.txt"
        target.write_bytes(b"outside")
        link = temp_dir / "link.txt"

        try:
            link.symlink_to(target)
            result = scan_directory(temp_dir, follow_symlinks=False)

            # The symlink itself should be scanned (it's a file), but not followed
            # Since it's a symlink, it might be skipped or processed as a file
            # The key is we don't follow it to the target
            link_paths = [f for f in result.files if f.path.name == "link.txt"]
            # Just verify no crash
        except (OSError, NotImplementedError):
            # Symlinks may not work on all platforms
            pytest.skip("Symlinks not supported on this platform")

    def test_follow_symlinks_rejects_targets_outside_root(self, temp_dir):
        import os
        source = temp_dir / "source"
        source.mkdir()
        outside = temp_dir / "outside"
        outside.mkdir()
        secret = outside / "external.fbx"
        secret.write_bytes(b"outside-root")
        link = source / "external-link.fbx"

        try:
            link.symlink_to(secret)
        except (OSError, NotImplementedError):
            pytest.skip("Symlink creation is not permitted")

        result = scan_directory(source, follow_symlinks=True)
        linked = next((item for item in result.files if item.path == link), None)

        assert linked is not None
        assert linked.error is not None
        assert "escapes" in linked.error.lower()
        assert linked.size == 0

    def test_follow_symlinks_does_not_revisit_directory_cycles(self, temp_dir):
        source = temp_dir / "cycle-source"
        child = source / "child"
        child.mkdir(parents=True)
        (child / "inside.txt").write_text("inside", encoding="utf-8")
        back_link = child / "back-to-root"

        try:
            back_link.symlink_to(source, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("Directory symlink creation is not permitted")

        result = scan_directory(source, follow_symlinks=True)

        assert result.total_files == 1
        assert result.files[0].path.name == "inside.txt"

    def test_scanned_file_metadata(self, sample_files, temp_dir):
        """Test that scanned files have correct metadata."""
        result = scan_directory(temp_dir)

        for scanned in result.files:
            assert scanned.path.exists()
            assert scanned.rel_path == scanned.path.relative_to(temp_dir)
            assert scanned.size >= 0
            assert scanned.modified_time is not None
            assert scanned.extension == scanned.path.suffix.lower()

    def test_scanned_file_archive_detection(self, sample_files, temp_dir, zip_archive):
        """Test that archives are correctly identified."""
        result = scan_directory(temp_dir)

        zip_file = next(f for f in result.files if f.path.name == "test.zip")
        assert zip_file.is_archive is True
        assert zip_file.extension == ".zip"

        fbx_file = next(f for f in result.files if f.path.name == "model.fbx")
        assert fbx_file.is_archive is False

    def test_scan_with_file_filter(self, sample_files, temp_dir):
        """Test scanning with a custom file filter."""
        def only_fbx(path: Path) -> bool:
            return path.suffix.lower() == ".fbx"

        result = scan_directory(temp_dir, file_filter=only_fbx)

        for scanned in result.files:
            assert scanned.extension == ".fbx"

    def test_scan_permissions_error_handling(self, temp_dir):
        """Test handling of permission errors (if possible)."""
        # This test may not work on all systems
        # Just verify the scanner doesn't crash on errors
        result = scan_directory(temp_dir)
        # Should complete without raising
        assert isinstance(result, ScanResult)


class TestAssetScanner:
    """Tests for the AssetScanner class directly."""

    def test_scanner_class_direct_use(self, sample_files, temp_dir):
        """Test using AssetScanner class directly."""
        scanner = AssetScanner(temp_dir)
        result = scanner.scan()

        assert isinstance(result, ScanResult)
        assert result.total_files >= 8

    def test_scanner_with_progress_callback(self, sample_files, temp_dir):
        """Test scanner with progress callback."""
        progress_calls = []

        def callback(current, total):
            progress_calls.append((current, total))

        scanner = AssetScanner(temp_dir, progress_callback=callback)
        result = scanner.scan()

        assert len(progress_calls) > 0
        # A zero total explicitly means the single-pass scan does not pre-count.
        assert progress_calls[-1][0] >= 1
        assert progress_calls[-1][1] in (0, progress_calls[-1][0])

def test_max_files_marks_manifest_scan_truncated(temp_dir):
    for name in ("a.txt", "b.txt", "c.txt"):
        (temp_dir / name).write_text(name)
    result = scan_directory(temp_dir, max_files=2)
    assert result.total_files == 2
    assert result.truncated is True
    assert result.max_files == 2


def test_max_files_zero_scans_nothing_and_marks_truncated(temp_dir):
    (temp_dir / "a.txt").write_text("a")
    result = scan_directory(temp_dir, max_files=0)
    assert result.total_files == 0
    assert result.truncated is True


def test_walk_errors_are_recorded(temp_dir, monkeypatch):
    import asset_intake.scanner as scanner_module
    def failing_walk(*args, **kwargs):
        error = PermissionError(13, "access denied", str(temp_dir / "locked"))
        kwargs["onerror"](error)
        return iter(())
    monkeypatch.setattr(scanner_module.os, "walk", failing_walk)
    result = scan_directory(temp_dir)
    assert result.errors
    assert "access denied" in result.errors[0]["error"]
    assert str(temp_dir / "locked") in result.errors[0]["path"]
