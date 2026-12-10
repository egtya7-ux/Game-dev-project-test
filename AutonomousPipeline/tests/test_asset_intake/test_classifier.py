"""Tests for the classifier module."""

import pytest
from pathlib import Path
from asset_intake.classifier import (
    FileClassifier,
    ClassificationResult,
    classify_file,
)


class TestClassifier:
    """Tests for file classification."""

    def test_classify_supported_extensions(self, sample_files):
        """Test classification of supported file types."""
        classifier = FileClassifier()

        # 3D Models
        assert classifier.classify(sample_files["fbx"]).category == "3D Model"
        assert classifier.classify(sample_files["nested_obj"]).category == "3D Model"

        # Images
        assert classifier.classify(sample_files["png"]).category == "Image"

        # Audio
        assert classifier.classify(sample_files["wav"]).category == "Audio"

        # Video
        assert classifier.classify(sample_files["mp4"]).category == "Video"

        # Documents
        assert classifier.classify(sample_files["pdf"]).category == "Document"

    def test_classify_subcategories(self, sample_files):
        """Test that subcategories are correctly assigned."""
        classifier = FileClassifier()

        fbx_result = classifier.classify(sample_files["fbx"])
        assert fbx_result.subcategory == "FBX"

        png_result = classifier.classify(sample_files["png"])
        assert png_result.subcategory == "PNG"

        wav_result = classifier.classify(sample_files["wav"])
        assert wav_result.subcategory == "WAV"

    def test_classify_unsupported_extension(self, temp_dir):
        """Test classification of unsupported extension."""
        classifier = FileClassifier()
        unknown_file = temp_dir / "file.xyz"
        unknown_file.write_bytes(b"data")

        result = classifier.classify(unknown_file)

        assert result.category == "Unknown"
        assert result.is_supported is False
        assert result.confidence == 0.0
        assert "Unsupported extension" in result.notes

    def test_classify_archive_extensions(self, temp_dir, zip_archive):
        """Test classification of archive files."""
        classifier = FileClassifier()

        result = classifier.classify(zip_archive)
        assert result.category == "Archive"
        assert result.subcategory == "ZIP"
        assert result.is_supported is True

    def test_is_supported_extension(self, sample_files, temp_dir):
        """Test is_supported_extension method."""
        classifier = FileClassifier()

        assert classifier.is_supported_extension(sample_files["fbx"]) is True
        assert classifier.is_supported_extension(sample_files["png"]) is True

        unknown_file = temp_dir / "file.xyz"
        unknown_file.write_bytes(b"data")
        assert classifier.is_supported_extension(unknown_file) is False

    def test_get_category_for_extension(self):
        """Test get_category_for_extension method."""
        classifier = FileClassifier()

        assert classifier.get_category_for_extension(".fbx") == "3D Model"
        assert classifier.get_category_for_extension(".png") == "Image"
        assert classifier.get_category_for_extension(".wav") == "Audio"
        assert classifier.get_category_for_extension(".xyz") is None

    def test_case_insensitive_extension(self, sample_files):
        """Test that extension matching is case-insensitive."""
        classifier = FileClassifier()

        # Create file with uppercase extension
        upper_file = sample_files["fbx"].parent / "MODEL.FBX"
        upper_file.write_bytes(b"FBX data")

        result = classifier.classify(upper_file)
        assert result.category == "3D Model"
        assert result.is_supported is True

    def test_compound_extension_tar_gz(self, temp_dir):
        """Test classification of compound extensions like .tar.gz."""
        classifier = FileClassifier()
        tar_gz = temp_dir / "archive.tar.gz"
        tar_gz.write_bytes(b"data")

        result = classifier.classify(tar_gz)
        assert result.category == "Archive"
        assert result.subcategory == "TAR.GZ"

    def test_standalone_gzip_extension_does_not_raise(self, temp_dir):
        """A plain .gz file must not be mistaken for a .tar.gz compound suffix."""
        classifier = FileClassifier()
        gzip_file = temp_dir / "compressed.gz"
        gzip_file.write_bytes(b"data")

        result = classifier.classify(gzip_file)

        assert result.category == "Archive"
        assert result.subcategory == "GZIP"
        assert result.is_supported is True

    def test_convenience_function(self, sample_files):
        """Test the classify_file convenience function."""
        result = classify_file(sample_files["fbx"])

        assert isinstance(result, ClassificationResult)
        assert result.category == "3D Model"

    def test_classification_result_properties(self):
        """Test ClassificationResult dataclass properties."""
        result = ClassificationResult(
            category="Test",
            subcategory="Sub",
            confidence=0.9,
            is_supported=True,
            notes="Test note",
        )

        assert result.category == "Test"
        assert result.subcategory == "Sub"
        assert result.confidence == 0.9
        assert result.is_supported is True
        assert result.notes == "Test note"