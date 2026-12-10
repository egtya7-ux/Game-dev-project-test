"""Tests for the hashing module."""

import pytest
from pathlib import Path
from asset_intake.hashing import (
    hash_file_sha256,
    hash_file_partial_sha256,
    tiered_hash_sha256,
    verify_file_hash,
    compute_hashes_for_files,
    HashResult,
)


class TestHashing:
    """Tests for file hashing functions."""

    def test_hash_file_sha256_basic(self, sample_files):
        """Test basic SHA-256 hashing."""
        result = hash_file_sha256(sample_files["fbx"])

        assert isinstance(result, HashResult)
        assert result.success is True
        assert len(result.sha256) == 64  # SHA-256 hex length
        assert result.algorithm == "sha256"
        assert result.error is None

    def test_hash_file_sha256_consistent(self, sample_files):
        """Test that hashing the same file produces the same result."""
        result1 = hash_file_sha256(sample_files["fbx"])
        result2 = hash_file_sha256(sample_files["fbx"])

        assert result1.sha256 == result2.sha256

    def test_hash_file_sha256_different_files(self, sample_files):
        """Test that different files produce different hashes."""
        result1 = hash_file_sha256(sample_files["fbx"])
        result2 = hash_file_sha256(sample_files["png"])

        assert result1.sha256 != result2.sha256

    def test_hash_file_sha256_duplicate_content(self, sample_files):
        """Test that files with identical content have the same hash."""
        result1 = hash_file_sha256(sample_files["fbx"])
        result2 = hash_file_sha256(sample_files["dup1"])

        assert result1.sha256 == result2.sha256

    def test_hash_empty_file(self, sample_files):
        """Test hashing an empty file."""
        result = hash_file_sha256(sample_files["empty"])

        assert result.success is True
        # SHA-256 of empty string
        assert result.sha256 == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    def test_hash_nonexistent_file(self, temp_dir):
        """Test hashing a nonexistent file."""
        result = hash_file_sha256(temp_dir / "nonexistent.fbx")

        assert result.success is False
        assert result.error is not None
        assert result.sha256 == ""

    def test_partial_hash(self, sample_files):
        """Test partial hash (first 64KB)."""
        result = hash_file_partial_sha256(sample_files["fbx"])

        assert result.success is True
        assert len(result.sha256) == 64

    def test_partial_hash_vs_full_hash(self, sample_files):
        """Test that partial hash differs from full hash for large files."""
        # For small files, partial and full hash should be the same
        result_full = hash_file_sha256(sample_files["fbx"])
        result_partial = hash_file_partial_sha256(sample_files["fbx"])

        # Since the file is small (< 64KB), they should match
        assert result_full.sha256 == result_partial.sha256

    def test_tiered_hash(self, sample_files):
        """Test tiered hash (size -> partial -> full)."""
        result = tiered_hash_sha256(sample_files["fbx"])

        assert result is not None
        size_key, partial, full = result
        assert size_key == str(sample_files["fbx"].stat().st_size)
        assert len(partial) == 64
        assert len(full) == 64

    def test_tiered_hash_nonexistent(self, temp_dir):
        """Test tiered hash on nonexistent file."""
        result = tiered_hash_sha256(temp_dir / "nonexistent.fbx")
        assert result is None

    def test_verify_file_hash(self, sample_files):
        """Test verifying a file hash."""
        hash_result = hash_file_sha256(sample_files["fbx"])
        assert verify_file_hash(sample_files["fbx"], hash_result.sha256) is True
        assert verify_file_hash(sample_files["fbx"], "wrong_hash") is False

    def test_compute_hashes_for_files(self, sample_files):
        """Test computing hashes for multiple files."""
        files = [sample_files["fbx"], sample_files["png"], sample_files["wav"]]
        results = compute_hashes_for_files(files)

        assert len(results) == 3
        for path, result in results.items():
            assert result.success is True
            assert len(result.sha256) == 64

    def test_compute_hashes_with_progress(self, sample_files):
        """Test compute_hashes_for_files with progress callback."""
        progress_calls = []

        def callback(current, total):
            progress_calls.append((current, total))

        files = [sample_files["fbx"], sample_files["png"]]
        compute_hashes_for_files(files, progress_callback=callback)

        assert len(progress_calls) == 2
        assert progress_calls[0] == (1, 2)
        assert progress_calls[1] == (2, 2)


class TestHashResult:
    """Tests for the HashResult dataclass."""

    def test_hash_result_success_property(self):
        """Test the success property."""
        success_result = HashResult(sha256="abc123")
        assert success_result.success is True

        error_result = HashResult(sha256="", error="Permission denied")
        assert error_result.success is False