"""Tests for the manifest module."""

import pytest
import json
from pathlib import Path
from datetime import datetime
from asset_intake.manifest import (
    Manifest,
    ManifestAsset,
    ManifestSummary,
    ManifestBuilder,
    AssetStatus,
    create_manifest_from_scan,
)
from asset_intake.scanner import ScanResult, ScannedFile
from asset_intake.classifier import ClassificationResult


class TestManifest:
    """Tests for manifest generation."""

    def test_manifest_asset_creation(self):
        """Test creating a ManifestAsset."""
        asset = ManifestAsset(
            source_path="/path/to/file.fbx",
            rel_path="file.fbx",
            file_name="file.fbx",
            extension=".fbx",
            size_bytes=1024,
            modified_time="2024-01-01T00:00:00",
            sha256="abc123",
            category="3D Model",
            subcategory="FBX",
            status=AssetStatus.READY_FOR_REVIEW,
        )

        assert asset.source_path == "/path/to/file.fbx"
        assert asset.status == AssetStatus.READY_FOR_REVIEW

    def test_manifest_asset_to_dict(self):
        """Test ManifestAsset to_dict serialization."""
        asset = ManifestAsset(
            source_path="/path/to/file.fbx",
            rel_path="file.fbx",
            file_name="file.fbx",
            extension=".fbx",
            size_bytes=1024,
            modified_time="2024-01-01T00:00:00",
            sha256="abc123",
            category="3D Model",
            subcategory="FBX",
            status=AssetStatus.READY_FOR_REVIEW,
        )

        data = asset.to_dict()
        assert data["source_path"] == "/path/to/file.fbx"
        assert data["sha256"] == "abc123"
        assert data["category"] == "3D Model"
        assert "duplicate_of" not in data  # None values excluded

    def test_manifest_summary(self):
        """Test ManifestSummary."""
        summary = ManifestSummary(
            total_files=10,
            total_size_bytes=1024000,
            ready_for_review=8,
            duplicates=1,
            unsupported=1,
        )

        assert summary.total_files == 10
        assert summary.unique_categories == 0

    def test_manifest_creation(self):
        """Test creating a Manifest."""
        manifest = Manifest(
            version="1.0",
            source_root="/source",
            scan_duration_ms=5000,
        )

        assert manifest.version == "1.0"
        assert manifest.source_root == "/source"
        assert manifest.scan_duration_ms == 5000
        assert manifest.generated_at is not None

    def test_manifest_to_json(self):
        """Test manifest JSON serialization."""
        manifest = Manifest(source_root="/source")
        manifest.assets.append(ManifestAsset(
            source_path="/source/file.fbx",
            rel_path="file.fbx",
            file_name="file.fbx",
            extension=".fbx",
            size_bytes=1024,
            modified_time="2024-01-01T00:00:00",
            category="3D Model",
            status=AssetStatus.READY_FOR_REVIEW,
        ))

        json_str = manifest.to_json()
        assert isinstance(json_str, str)

        # Verify it's valid JSON
        data = json.loads(json_str)
        assert data["version"] == "1.0"
        assert data["source_root"] == "/source"
        assert len(data["assets"]) == 1

    def test_manifest_save_and_load(self, temp_dir):
        """Test saving and loading manifest."""
        manifest = Manifest(source_root="/source")
        manifest.assets.append(ManifestAsset(
            source_path="/source/file.fbx",
            rel_path="file.fbx",
            file_name="file.fbx",
            extension=".fbx",
            size_bytes=1024,
            modified_time="2024-01-01T00:00:00",
            category="3D Model",
            status=AssetStatus.READY_FOR_REVIEW,
        ))

        output_path = temp_dir / "manifest.json"
        manifest.save(output_path)

        assert output_path.exists()

        loaded = Manifest.load(output_path)
        assert loaded.version == manifest.version
        assert loaded.source_root == manifest.source_root
        assert len(loaded.assets) == 1
        assert loaded.assets[0].file_name == "file.fbx"

    def test_manifest_from_dict(self):
        """Test creating manifest from dictionary."""
        data = {
            "version": "1.0",
            "generated_at": "2024-01-01T00:00:00Z",
            "source_root": "/source",
            "scan_duration_ms": 1000,
            "summary": {
                "total_files": 5,
                "total_size_bytes": 5000,
                "ready_for_review": 5,
                "duplicates": 0,
                "unsupported": 0,
                "suspicious": 0,
                "scan_errors": 0,
                "cross_library_duplicates": 0,
                "archives": 0,
                "unique_categories": 1,
                "categories": {"3D Model": 5},
            },
            "assets": [{
                "source_path": "/source/file.fbx",
                "rel_path": "file.fbx",
                "file_name": "file.fbx",
                "extension": ".fbx",
                "size_bytes": 1000,
                "modified_time": "2024-01-01T00:00:00",
                "sha256": "abc123",
                "category": "3D Model",
                "subcategory": "FBX",
                "status": "READY_FOR_REVIEW",
                "is_archive": False,
                "archive_contents": [],
            }],
        }

        manifest = Manifest.from_dict(data)
        assert manifest.version == "1.0"
        assert manifest.summary.total_files == 5
        assert len(manifest.assets) == 1


class TestManifestBuilder:
    """Tests for ManifestBuilder."""

    def test_builder_add_scanned_file(self, sample_files, temp_dir):
        """Test adding scanned files to builder."""
        builder = ManifestBuilder(temp_dir)

        scanned = ScannedFile(
            path=sample_files["fbx"],
            rel_path=Path("model.fbx"),
            size=1024,
            modified_time=datetime.now(),
        )

        asset = builder.add_scanned_file(
            scanned_file=scanned,
            sha256="abc123",
            category="3D Model",
            subcategory="FBX",
        )

        assert asset.file_name == "model.fbx"
        assert asset.sha256 == "abc123"
        assert asset.category == "3D Model"
        assert builder.manifest.summary.total_files == 1
        assert builder.manifest.summary.ready_for_review == 1

    def test_builder_summary_updates(self, sample_files, temp_dir):
        """Test that summary is updated correctly."""
        builder = ManifestBuilder(temp_dir)

        # Add ready file
        scanned1 = ScannedFile(
            path=sample_files["fbx"],
            rel_path=Path("model.fbx"),
            size=1024,
            modified_time=datetime.now(),
        )
        builder.add_scanned_file(scanned1, status=AssetStatus.READY_FOR_REVIEW)

        # Add duplicate
        scanned2 = ScannedFile(
            path=sample_files["dup1"],
            rel_path=Path("dup1.fbx"),
            size=1024,
            modified_time=datetime.now(),
        )
        builder.add_scanned_file(scanned2, status=AssetStatus.DUPLICATE)

        # Add unsupported
        scanned3 = ScannedFile(
            path=sample_files["png"],
            rel_path=Path("texture.png"),
            size=512,
            modified_time=datetime.now(),
        )
        builder.add_scanned_file(scanned3, status=AssetStatus.UNSUPPORTED)

        assert builder.manifest.summary.total_files == 3
        assert builder.manifest.summary.ready_for_review == 1
        assert builder.manifest.summary.duplicates == 1
        assert builder.manifest.summary.unsupported == 1
        assert builder.manifest.summary.total_size_bytes == 1024 + 512  # Only non-error files

    def test_builder_categories_tracking(self, sample_files, temp_dir):
        """Test that categories are tracked in summary."""
        builder = ManifestBuilder(temp_dir)

        scanned1 = ScannedFile(
            path=sample_files["fbx"],
            rel_path=Path("model.fbx"),
            size=1024,
            modified_time=datetime.now(),
        )
        builder.add_scanned_file(scanned1, category="3D Model")

        scanned2 = ScannedFile(
            path=sample_files["png"],
            rel_path=Path("texture.png"),
            size=512,
            modified_time=datetime.now(),
        )
        builder.add_scanned_file(scanned2, category="Image")

        assert builder.manifest.summary.unique_categories == 2
        assert builder.manifest.summary.categories["3D Model"] == 1
        assert builder.manifest.summary.categories["Image"] == 1


class TestCreateManifestFromScan:
    """Tests for create_manifest_from_scan function."""

    def test_create_manifest_from_scan(self, sample_files, temp_dir):
        """Test creating manifest from all scan results."""
        # Create scan result
        scan_result = ScanResult()
        for name, path in sample_files.items():
            scanned = ScannedFile(
                path=path,
                rel_path=path.relative_to(temp_dir),
                size=path.stat().st_size,
                modified_time=datetime.fromtimestamp(path.stat().st_mtime),
            )
            scan_result.add_file(scanned)

        # Create hashes
        from asset_intake.hashing import hash_file_sha256
        hashes = {}
        for scanned in scan_result.files:
            if not scanned.error:
                result = hash_file_sha256(scanned.path)
                if result.success:
                    hashes[scanned.path] = result.sha256

        # Create classifications
        from asset_intake.classifier import FileClassifier
        classifier = FileClassifier()
        classifications = {}
        for scanned in scan_result.files:
            classifications[scanned.path] = classifier.classify(scanned.path)

        # Duplicate statuses
        from asset_intake.duplicates import find_duplicates_in_batch
        files_no_error = [f.path for f in scan_result.files if not f.error]
        dup_result = find_duplicates_in_batch(files_no_error)
        duplicate_statuses = {}
        for scanned in scan_result.files:
            duplicate_statuses[scanned.path] = dup_result.get_status_for_file(scanned.path)

        # Create manifest
        manifest = create_manifest_from_scan(
            scan_result=scan_result,
            source_root=temp_dir,
            hashes=hashes,
            classifications=classifications,
            duplicate_statuses=duplicate_statuses,
            cross_library_matches={},
            archive_contents={},
        )

        assert isinstance(manifest, Manifest)
        assert manifest.summary.total_files == scan_result.total_files
        assert len(manifest.assets) == scan_result.total_files

    def test_manifest_status_assignment(self, sample_files, temp_dir):
        """Test that correct statuses are assigned in manifest."""
        scan_result = ScanResult()
        scanned = ScannedFile(
            path=sample_files["fbx"],
            rel_path=Path("model.fbx"),
            size=1024,
            modified_time=datetime.now(),
        )
        scan_result.add_file(scanned)

        hashes = {sample_files["fbx"]: "abc123"}
        classifications = {sample_files["fbx"]: ClassificationResult(category="3D Model", is_supported=True)}
        duplicate_statuses = {sample_files["fbx"]: "ORIGINAL"}

        manifest = create_manifest_from_scan(
            scan_result=scan_result,
            source_root=temp_dir,
            hashes=hashes,
            classifications=classifications,
            duplicate_statuses=duplicate_statuses,
            cross_library_matches={},
            archive_contents={},
        )

        assert manifest.assets[0].status == AssetStatus.READY_FOR_REVIEW

def test_manifest_preserves_scan_truncation_and_errors(temp_dir):
    scan = ScanResult(truncated=True, max_files=3)
    scan.add_error(temp_dir / "locked", "Permission denied")
    manifest = create_manifest_from_scan(scan, temp_dir, {}, {}, {}, {}, {})
    data = manifest.to_dict()
    assert data["scan_truncated"] is True
    assert data["scan_max_files"] == 3
    assert data["scan_errors"][0]["error"] == "Permission denied"
    restored = Manifest.from_dict(data)
    assert restored.scan_truncated is True
    assert restored.scan_max_files == 3
    assert restored.scan_errors == data["scan_errors"]


def test_archive_inspection_error_is_not_ready_for_review(temp_dir):
    from asset_intake.archive_scanner import ArchiveInspectionResult
    scan = ScanResult()
    path = temp_dir / "unsupported.7z"
    path.write_bytes(b"unsupported")
    scanned = ScannedFile(path, Path("unsupported.7z"), path.stat().st_size, datetime.now())
    scan.add_file(scanned)
    manifest = create_manifest_from_scan(scan, temp_dir, {}, {path: ClassificationResult(category="Archive", is_supported=True)}, {path: "UNIQUE"}, {}, {path: {"entries": [], "error": "Unsupported archive format: 7z"}})
    assert manifest.assets[0].status == AssetStatus.SUSPICIOUS
    assert manifest.assets[0].error_message == "Unsupported archive format: 7z"


def test_empty_archive_is_not_misclassified_as_inspection_failure(temp_dir):
    import zipfile
    path = temp_dir / "empty.zip"
    with zipfile.ZipFile(path, "w"):
        pass
    scan = ScanResult()
    scanned = ScannedFile(path, Path("empty.zip"), path.stat().st_size, datetime.now())
    scan.add_file(scanned)
    manifest = create_manifest_from_scan(scan, temp_dir, {}, {path: ClassificationResult(category="Archive", is_supported=True)}, {path: "UNIQUE"}, {}, {path: {"entries": [], "error": None}})
    assert manifest.assets[0].status == AssetStatus.READY_FOR_REVIEW
    assert manifest.assets[0].error_message is None
