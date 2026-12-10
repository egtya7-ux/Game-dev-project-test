"""Tests for the duplicates module."""

import pytest
from pathlib import Path
from asset_intake.duplicates import (
    BatchDuplicateDetector,
    DuplicateDetectionResult,
    DuplicateGroup,
    find_duplicates_in_batch,
)


class TestDuplicates:
    """Tests for duplicate detection."""

    def test_detect_no_duplicates(self, sample_files):
        """Test detection with no duplicates."""
        files = [sample_files["fbx"], sample_files["png"], sample_files["wav"]]
        detector = BatchDuplicateDetector()
        result = detector.detect(files)

        assert isinstance(result, DuplicateDetectionResult)
        assert result.total_files_processed == 3
        assert result.total_duplicates_found == 0
        assert len(result.groups) == 0
        assert len(result.unique_files) == 3
        assert len(result.error_files) == 0

    def test_detect_duplicates(self, sample_files):
        """Test detection with duplicates."""
        files = [sample_files["fbx"], sample_files["dup1"], sample_files["dup2"], sample_files["png"]]
        detector = BatchDuplicateDetector()
        result = detector.detect(files)

        assert result.total_files_processed == 4
        assert result.total_duplicates_found == 2  # dup1 and dup2 are duplicates of fbx
        assert len(result.groups) == 1
        assert result.groups[0].count == 3
        assert result.groups[0].is_duplicate is True
        assert len(result.unique_files) == 1  # png

    def test_detect_duplicate_group_properties(self, sample_files):
        """Test duplicate group properties."""
        files = [sample_files["fbx"], sample_files["dup1"], sample_files["dup2"]]
        detector = BatchDuplicateDetector()
        result = detector.detect(files)

        group = result.groups[0]
        assert group.hash_value is not None
        assert len(group.hash_value) == 64
        assert group.count == 3
        assert group.size > 0

    def test_get_status_for_file(self, sample_files):
        """Test getting status for specific files."""
        files = [sample_files["fbx"], sample_files["dup1"], sample_files["png"]]
        detector = BatchDuplicateDetector()
        result = detector.detect(files)

        assert result.get_status_for_file(sample_files["fbx"]) == "ORIGINAL"
        assert result.get_status_for_file(sample_files["dup1"]) == "DUPLICATE"
        assert result.get_status_for_file(sample_files["png"]) == "UNIQUE"

    def test_detect_reuses_precomputed_hashes(self, sample_files):
        """Precomputed hashes avoid a second read of every source file."""
        from unittest.mock import patch
        files = [sample_files["fbx"], sample_files["dup1"], sample_files["png"]]
        from asset_intake.hashing import hash_file_sha256
        hashes = {
            path: hash_file_sha256(path).sha256
            for path in files
        }

        detector = BatchDuplicateDetector()
        with patch("asset_intake.duplicates.hash_file_sha256") as hash_mock:
            result = detector.detect(files, precomputed_hashes=hashes)

        hash_mock.assert_not_called()
        assert result.total_duplicates_found == 1

    def test_detect_with_hash_errors(self, sample_files, temp_dir):
        """Test detection with files that can't be hashed."""
        nonexistent = temp_dir / "nonexistent.fbx"
        files = [sample_files["fbx"], sample_files["png"], nonexistent]
        detector = BatchDuplicateDetector()
        result = detector.detect(files)

        assert result.total_files_processed == 3
        assert len(result.error_files) == 1
        assert nonexistent in result.error_files

    def test_detect_empty_list(self):
        """Test detection with empty file list."""
        detector = BatchDuplicateDetector()
        result = detector.detect([])

        assert result.total_files_processed == 0
        assert result.total_duplicates_found == 0
        assert len(result.groups) == 0

    def test_convenience_function(self, sample_files):
        """Test the find_duplicates_in_batch convenience function."""
        files = [sample_files["fbx"], sample_files["dup1"], sample_files["png"]]
        result = find_duplicates_in_batch(files)

        assert isinstance(result, DuplicateDetectionResult)
        assert result.total_duplicates_found == 1

    def test_detect_with_progress_callback(self, sample_files):
        """Test detection with progress callback."""
        progress_calls = []

        def callback(current, total, stage):
            progress_calls.append((current, total, stage))

        files = [sample_files["fbx"], sample_files["dup1"], sample_files["png"]]
        detector = BatchDuplicateDetector(progress_callback=callback)
        result = detector.detect(files)

        assert len(progress_calls) > 0
        # Should have calls for hashing stage
        hashing_calls = [c for c in progress_calls if c[2] == "hashing"]
        assert len(hashing_calls) == 3


class TestDuplicateGroup:
    """Tests for the DuplicateGroup dataclass."""

    def test_duplicate_group_properties(self, sample_files):
        """Test DuplicateGroup properties."""
        group = DuplicateGroup(
            hash_value="abc123",
            files=[sample_files["fbx"], sample_files["dup1"]],
            size=1000,
        )

        assert group.count == 2
        assert group.is_duplicate is True

    def test_duplicate_group_single_file(self, sample_files):
        """Test DuplicateGroup with single file (not a duplicate)."""
        group = DuplicateGroup(
            hash_value="abc123",
            files=[sample_files["fbx"]],
            size=1000,
        )

        assert group.count == 1
        assert group.is_duplicate is False