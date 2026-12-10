"""Tests for the archive scanner module."""

import pytest
from pathlib import Path
from asset_intake.archive_scanner import (
    inspect_archive,
    ArchiveInspector,
    ArchiveInspectionResult,
    ArchiveEntry,
)


class TestArchiveScanner:
    """Tests for archive inspection."""

    def test_inspect_zip_basic(self, zip_archive):
        """Test inspecting a basic ZIP archive."""
        result = inspect_archive(zip_archive)

        assert isinstance(result, ArchiveInspectionResult)
        assert result.format == "zip"
        assert result.total_entries == 3
        assert result.total_size > 0
        assert result.error is None
        assert not result.is_suspicious

        entry_names = {e.name for e in result.entries}
        assert "model.fbx" in entry_names
        assert "texture.png" in entry_names
        assert "subfolder/nested.obj" in entry_names

    def test_inspect_zip_entry_details(self, zip_archive):
        """Test that ZIP entries have correct details."""
        result = inspect_archive(zip_archive)

        for entry in result.entries:
            assert isinstance(entry, ArchiveEntry)
            assert entry.name
            assert entry.size >= 0
            assert entry.compressed_size >= 0
            assert entry.is_dir in (True, False)
            assert entry.extension == Path(entry.name).suffix.lower()

    def test_inspect_tar_basic(self, tar_archive):
        """Test inspecting a TAR archive."""
        result = inspect_archive(tar_archive)

        assert result.format in ("tar", "tar.gz")
        assert result.total_entries >= 1
        assert result.error is None

    def test_suspicious_path_traversal(self, suspicious_zip):
        """Test detection of path traversal attempts."""
        result = inspect_archive(suspicious_zip)

        assert result.suspicious_count > 0
        assert result.is_suspicious is True

        suspicious_entries = [e for e in result.entries if e.is_suspicious]
        assert len(suspicious_entries) >= 3  # ../, /absolute/, C:\

        # Check specific reasons
        reasons = {e.suspicion_reason for e in suspicious_entries}
        assert any("escapes target root" in r for r in reasons)
        assert any("absolute" in r.lower() for r in reasons)
        assert any("drive letter" in r.lower() for r in reasons)

    def test_suspicious_duplicate_names(self, suspicious_zip):
        """Test detection of duplicate entry names (case-insensitive)."""
        result = inspect_archive(suspicious_zip)

        suspicious_entries = [e for e in result.entries if e.is_suspicious]
        duplicate_entries = [e for e in suspicious_entries if "duplicate" in e.suspicion_reason.lower()]
        assert len(duplicate_entries) >= 1

    def test_suspicious_executable_extension(self, suspicious_zip):
        """Test detection of suspicious executable extensions."""
        result = inspect_archive(suspicious_zip)

        suspicious_entries = [e for e in result.entries if e.is_suspicious]
        exe_entries = [e for e in suspicious_entries if "executable" in e.suspicion_reason.lower()]
        assert len(exe_entries) >= 1

    def test_corrupt_archive(self, corrupt_zip):
        """Test handling of corrupt archive."""
        result = inspect_archive(corrupt_zip)

        assert result.error is not None
        assert result.total_entries == 0

    def test_nonexistent_archive(self, temp_dir):
        """Test handling of nonexistent archive."""
        result = inspect_archive(temp_dir / "nonexistent.zip")

        assert result.error is not None
        assert result.total_entries == 0

    def test_max_entries_limit(self, large_zip):
        """Test that max_entries limit is enforced."""
        inspector = ArchiveInspector(max_entries=100)
        result = inspector.inspect(large_zip)

        assert result.total_entries == 100
        assert result.error is not None
        assert "exceeds max entries" in result.error

    def test_empty_archive(self, temp_dir):
        """Test inspecting an empty archive."""
        empty_zip = temp_dir / "empty.zip"
        import zipfile
        with zipfile.ZipFile(empty_zip, 'w') as zf:
            pass  # Create empty zip

        result = inspect_archive(empty_zip)

        assert result.total_entries == 0
        assert result.total_size == 0
        assert result.error is None

    def test_archive_with_directories(self, temp_dir):
        """Test archive with directory entries."""
        zip_path = temp_dir / "with_dirs.zip"
        import zipfile
        with zipfile.ZipFile(zip_path, 'w') as zf:
            zf.writestr("folder/", "")  # Directory entry
            zf.writestr("folder/file.txt", b"content")

        result = inspect_archive(zip_path)

        dir_entries = [e for e in result.entries if e.is_dir]
        file_entries = [e for e in result.entries if not e.is_dir]

        assert len(dir_entries) >= 1
        assert len(file_entries) >= 1

    def test_get_file_extensions_in_archive(self, zip_archive):
        """Test getting extensions from archive."""
        inspector = ArchiveInspector()
        extensions = inspector.get_file_extensions_in_archive(zip_archive)

        assert ".fbx" in extensions
        assert ".png" in extensions
        assert ".obj" in extensions

    def test_inspector_class_direct_use(self, zip_archive):
        """Test using ArchiveInspector class directly."""
        inspector = ArchiveInspector(max_entries=5000)
        result = inspector.inspect(zip_archive)

        assert isinstance(result, ArchiveInspectionResult)
        assert result.total_entries == 3

def test_max_total_uncompressed_size_is_enforced(temp_dir):
    import zipfile
    path = temp_dir / "large_payload.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("payload.bin", b"A" * 4096)
    result = ArchiveInspector(max_total_size=1024).inspect(path)
    assert result.error and "max total uncompressed size" in result.error
    assert result.truncated is True
    assert result.total_entries == 0


def test_zip_compression_ratio_limit_is_enforced(temp_dir):
    import zipfile
    path = temp_dir / "ratio.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("payload.bin", b"A" * 10000)
    result = ArchiveInspector(max_compression_ratio=5).inspect(path)
    assert result.error and "compression ratio" in result.error
    assert result.total_entries == 0


def test_tar_symbolic_and_hard_links_are_suspicious(temp_dir):
    import tarfile
    path = temp_dir / "links.tar"
    with tarfile.open(path, "w") as tf:
        sym = tarfile.TarInfo("symbolic-link")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "../outside"
        tf.addfile(sym)
        hard = tarfile.TarInfo("hard-link")
        hard.type = tarfile.LNKTYPE
        hard.linkname = "target"
        tf.addfile(hard)
    result = ArchiveInspector().inspect(path)
    assert result.error is None
    assert result.suspicious_count == 2
    assert result.entries[0].is_symlink is True
    assert result.entries[1].is_hardlink is True
    assert all(e.is_suspicious for e in result.entries)


def test_unsupported_archive_format_is_explicit(temp_dir):
    path = temp_dir / "bundle.7z"
    path.write_bytes(b"not a supported archive")
    result = ArchiveInspector().inspect(path)
    assert result.error and "Unsupported archive format" in result.error


def test_aggregate_zip_compression_ratio_limit_is_enforced(temp_dir):
    import zipfile
    path = temp_dir / "aggregate-ratio.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("first.bin", b"A" * 5000)
        zf.writestr("second.bin", b"B" * 5000)
    result = ArchiveInspector(max_compression_ratio=1000, max_aggregate_compression_ratio=5).inspect(path)
    assert result.error and "aggregate compression ratio" in result.error
    assert result.truncated is True
