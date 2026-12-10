"""Tests for the CLI module."""

import pytest
import json
from pathlib import Path
from unittest.mock import patch, MagicMock
from asset_intake.cli import main, run_intake, check_cross_library_duplicates


class TestCLI:
    """Tests for the command-line interface."""

    def test_main_scan_command(self, sample_files, temp_dir):
        """Test the scan command."""
        output_path = temp_dir / "manifest.json"

        # Run with mocked arguments
        with patch("sys.argv", ["asset_intake", "scan", str(temp_dir), "--output", str(output_path)]):
            result = main()

        assert result == 0
        assert output_path.exists()

        # Verify manifest content
        with open(output_path) as f:
            manifest = json.load(f)

        assert manifest["version"] == "1.0"
        assert manifest["source_root"] == str(temp_dir)
        assert len(manifest["assets"]) >= 8

    def test_main_scan_nonexistent_source(self, temp_dir):
        """Test scan command with nonexistent source."""
        nonexistent = temp_dir / "does_not_exist"
        output_path = temp_dir / "manifest.json"

        with patch("sys.argv", ["asset_intake", "scan", str(nonexistent), "--output", str(output_path)]):
            result = main()

        assert result == 1
        assert not output_path.exists()

    def test_main_scan_not_a_directory(self, temp_dir):
        """Test scan command with a file as source."""
        file_path = temp_dir / "test.txt"
        file_path.write_text("test")
        output_path = temp_dir / "manifest.json"

        with patch("sys.argv", ["asset_intake", "scan", str(file_path), "--output", str(output_path)]):
            result = main()

        assert result == 1

    def test_main_scan_with_knowledge_db(self, sample_files, temp_dir, knowledge_db):
        """Test scan command with knowledge database."""
        output_path = temp_dir / "manifest.json"

        with patch("sys.argv", [
            "asset_intake", "scan", str(temp_dir),
            "--output", str(output_path),
            "--knowledge-db", str(knowledge_db),
        ]):
            result = main()

        assert result == 0
        assert output_path.exists()

    def test_main_scan_with_options(self, sample_files, temp_dir):
        """Test scan command with various options."""
        output_path = temp_dir / "manifest.json"

        with patch("sys.argv", [
            "asset_intake", "scan", str(temp_dir),
            "--output", str(output_path),
            "--max-file-size", "1000",
            "--follow-symlinks",
            "--max-archive-entries", "5000",
        ]):
            result = main()

        assert result == 0

    def test_run_intake_function(self, sample_files, temp_dir):
        """Test the run_intake function directly."""
        output_path = temp_dir / "manifest.json"

        manifest = run_intake(
            source_dir=temp_dir,
            output_path=output_path,
            verbose=False,
        )

        assert isinstance(manifest, Manifest)
        assert output_path.exists()

    def test_check_cross_library_duplicates(self, sample_files, temp_dir, knowledge_db):
        """Test cross-library duplicate checking."""
        from asset_intake.hashing import hash_file_sha256

        # Hash the test file
        hash_result = hash_file_sha256(sample_files["fbx"])
        hash_dict = {sample_files["fbx"]: hash_result.sha256}

        matches = check_cross_library_duplicates(hash_dict, knowledge_db)

        # Should find the match we inserted in the fixture
        assert sample_files["fbx"] in matches
        assert matches[sample_files["fbx"]] == "asset_001"

    def test_check_cross_library_duplicates_no_match(self, sample_files, temp_dir, knowledge_db):
        """Test cross-library duplicate checking with no matches."""
        hash_dict = {sample_files["png"]: "different_hash_that_wont_match"}

        matches = check_cross_library_duplicates(hash_dict, knowledge_db)

        assert len(matches) == 0

    def test_check_cross_library_duplicates_nonexistent_db(self, sample_files, temp_dir):
        """Test cross-library duplicate checking with nonexistent DB."""
        from asset_intake.hashing import hash_file_sha256

        hash_result = hash_file_sha256(sample_files["fbx"])
        hash_dict = {sample_files["fbx"]: hash_result.sha256}

        matches = check_cross_library_duplicates(hash_dict, temp_dir / "nonexistent.db")

        assert len(matches) == 0

    def test_check_cross_library_duplicates_invalid_schema(self, sample_files, temp_dir):
        """Test cross-library duplicate checking with invalid schema."""
        import sqlite3
        db_path = temp_dir / "invalid.db"
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE other_table (id INTEGER)")
        conn.commit()
        conn.close()

        from asset_intake.hashing import hash_file_sha256
        hash_result = hash_file_sha256(sample_files["fbx"])
        hash_dict = {sample_files["fbx"]: hash_result.sha256}

        matches = check_cross_library_duplicates(hash_dict, db_path)

        assert len(matches) == 0


# Need to import Manifest for type hint
from asset_intake.manifest import Manifest

def test_main_scan_max_files_option_marks_manifest_truncated(sample_files, temp_dir):
    output_path = temp_dir / "bounded-manifest.json"
    with patch("sys.argv", ["asset_intake", "scan", str(temp_dir), "--output", str(output_path), "--max-files", "2"]):
        result = main()
    assert result == 0
    data = json.loads(output_path.read_text(encoding="utf-8"))
    assert data["summary"]["total_files"] == 2
    assert data["scan_truncated"] is True
