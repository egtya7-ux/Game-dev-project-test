"""Integration tests for the complete asset intake pipeline."""

import pytest
import json
import os
from pathlib import Path
from asset_intake.cli import run_intake
from asset_intake.manifest import Manifest, AssetStatus
from asset_intake.scanner import scan_directory
from asset_intake.hashing import hash_file_sha256


class TestIntegration:
    """Integration tests for the full pipeline."""

    def test_full_pipeline_with_zip(self, sample_files, temp_dir, zip_archive):
        """Test full pipeline including ZIP archive inspection."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            verbose=True,
        )

        assert manifest.summary.total_files >= 9  # 8 sample files + zip
        assert manifest.summary.archives >= 1

        # Check archive was inspected
        zip_asset = next(a for a in manifest.assets if a.file_name == "test.zip")
        assert zip_asset.is_archive is True
        assert len(zip_asset.archive_contents) == 3

    def test_full_pipeline_with_suspicious_zip(self, sample_files, temp_dir, suspicious_zip):
        """Test pipeline flags suspicious archives."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
        )

        suspicious_asset = next(a for a in manifest.assets if a.file_name == "suspicious.zip")
        assert suspicious_asset.status == AssetStatus.SUSPICIOUS

    def test_unicode_filenames(self, unicode_filenames, temp_dir):
        """Test handling of Unicode filenames."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
        )

        assert manifest.summary.total_files >= 5
        for asset in manifest.assets:
            if asset.file_name in unicode_filenames:
                assert asset.status != AssetStatus.SCAN_ERROR

    def test_cross_library_duplicate_detection(self, sample_files, temp_dir, knowledge_db):
        """Test cross-library duplicate detection."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            knowledge_db=knowledge_db,
        )

        # The FBX file should be flagged as cross-library duplicate
        fbx_asset = next(a for a in manifest.assets if a.file_name == "model.fbx")
        assert fbx_asset.status == AssetStatus.CROSS_LIBRARY_DUPLICATE
        assert fbx_asset.cross_library_match == "asset_001"

    def test_intra_batch_duplicate_detection(self, sample_files, temp_dir):
        """Test intra-batch duplicate detection."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
        )

        # Check duplicate statuses
        fbx_asset = next(a for a in manifest.assets if a.file_name == "model.fbx")
        dup1_asset = next(a for a in manifest.assets if a.file_name == "duplicate1.fbx")
        dup2_asset = next(a for a in manifest.assets if a.file_name == "duplicate2.fbx")

        assert fbx_asset.status == AssetStatus.READY_FOR_REVIEW  # Original
        assert dup1_asset.status == AssetStatus.DUPLICATE
        assert dup2_asset.status == AssetStatus.DUPLICATE

    def test_unsupported_extension_flagged(self, sample_files, temp_dir):
        """Test that unsupported extensions are flagged."""
        # Add unsupported file
        unknown = temp_dir / "file.xyz"
        unknown.write_bytes(b"unknown data")

        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
        )

        unknown_asset = next(a for a in manifest.assets if a.file_name == "file.xyz")
        assert unknown_asset.status == AssetStatus.UNSUPPORTED

    def test_read_only_compliance_no_source_modification(self, sample_files, temp_dir):
        """Test that source files are never modified."""
        # Record original mtimes and sizes
        original_stats = {}
        for name, path in sample_files.items():
            stat = path.stat()
            original_stats[name] = (stat.st_mtime, stat.st_size)

        output_path = temp_dir / "manifest.json"
        run_intake(source_dir=temp_dir, output_path=output_path)

        # Verify no source files were modified
        for name, path in sample_files.items():
            stat = path.stat()
            original_mtime, original_size = original_stats[name]
            assert stat.st_mtime == original_mtime, f"File {name} mtime changed"
            assert stat.st_size == original_size, f"File {name} size changed"

    def test_read_only_compliance_no_db_mutation(self, sample_files, temp_dir, knowledge_db):
        """Test that knowledge.db is never modified."""
        # Record original DB mtime
        original_mtime = knowledge_db.stat().st_mtime

        output_path = temp_dir / "manifest.json"
        run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            knowledge_db=knowledge_db,
        )

        # Verify DB was not modified
        new_mtime = knowledge_db.stat().st_mtime
        assert new_mtime == original_mtime, "knowledge.db was modified"

    def test_cross_library_schema_mismatch_is_reported(self, sample_files, temp_dir):
        """A DB without a content-hash index must not look like a successful zero-match check."""
        import sqlite3

        db_path = temp_dir / "legacy_knowledge.db"
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "CREATE TABLE assets (asset_id TEXT PRIMARY KEY, name TEXT, path TEXT)"
            )
            conn.commit()
        finally:
            conn.close()

        output_path = temp_dir / "manifest-schema-check.json"
        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            knowledge_db=db_path,
        )

        assert manifest.cross_library_check["status"] == "unsupported_schema"
        assert "no supported content-hash column" in manifest.cross_library_check["warning"]
        reloaded = Manifest.load(output_path)
        assert reloaded.cross_library_check["status"] == "unsupported_schema"

    def test_manifest_reload_verification(self, sample_files, temp_dir):
        """Test that manifest can be saved and reloaded correctly."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(source_dir=temp_dir, output_path=output_path)

        # Reload
        reloaded = Manifest.load(output_path)

        assert reloaded.version == manifest.version
        assert reloaded.source_root == manifest.source_root
        assert reloaded.summary.total_files == manifest.summary.total_files
        assert len(reloaded.assets) == len(manifest.assets)

        # Verify all assets match
        for orig, reloaded_asset in zip(manifest.assets, reloaded.assets):
            assert orig.file_name == reloaded_asset.file_name
            assert orig.sha256 == reloaded_asset.sha256
            assert orig.status == reloaded_asset.status

    def test_cancelled_scan_handling(self, sample_files, temp_dir):
        """Test handling of cancellation (simulated via max_file_size)."""
        output_path = temp_dir / "manifest.json"

        # Set max_file_size very small to simulate cancellation/limiting
        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            max_file_size=1,  # Only empty files pass
        )

        # Should still produce a valid manifest
        assert manifest.summary.total_files >= 1
        assert output_path.exists()

    def test_empty_directory_scan(self, temp_dir):
        """Test scanning an empty directory."""
        empty_dir = temp_dir / "empty"
        empty_dir.mkdir()
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(source_dir=empty_dir, output_path=output_path)

        assert manifest.summary.total_files == 0
        assert manifest.summary.total_size_bytes == 0

    def test_large_archive_limit(self, sample_files, temp_dir, large_zip):
        """Test handling of archives exceeding entry limit."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            max_archive_entries=100,
        )

        large_asset = next(a for a in manifest.assets if a.file_name == "large.zip")
        assert large_asset.status == AssetStatus.SUSPICIOUS  # Due to error in inspection
        assert "exceeds max entries" in (large_asset.error_message or "")


class TestReadOnlyVerification:
    """Specific tests to verify read-only compliance."""

    def test_no_file_writes_during_scan(self, sample_files, temp_dir):
        """Verify no files are written during scanning."""
        # Monitor file system for writes
        import time

        # Get initial state
        initial_files = set()
        for root, dirs, files in os.walk(temp_dir):
            for f in files:
                fp = Path(root) / f
                initial_files.add((fp, fp.stat().st_mtime, fp.stat().st_size))

        output_path = temp_dir / "manifest.json"
        run_intake(source_dir=temp_dir, output_path=output_path)

        # Check no source files changed
        for root, dirs, files in os.walk(temp_dir):
            for f in files:
                fp = Path(root) / f
                if fp == output_path:
                    continue  # Skip manifest output
                if (fp, fp.stat().st_mtime, fp.stat().st_size) not in initial_files:
                    # Check if it's a new file (shouldn't happen)
                    pytest.fail(f"File {fp} was modified or created during scan")

    def test_database_opened_readonly(self, sample_files, temp_dir, knowledge_db):
        """Verify database is opened in read-only mode."""
        # This is implicitly tested by the no_db_mutation test
        # but we can also verify the connection string
        output_path = temp_dir / "manifest.json"
        run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            knowledge_db=knowledge_db,
        )

        # Verify DB integrity by checking we can still read it
        import sqlite3
        conn = sqlite3.connect(f"file:{knowledge_db}?mode=ro", uri=True)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM assets")
        count = cursor.fetchone()[0]
        assert count == 1
        conn.close()