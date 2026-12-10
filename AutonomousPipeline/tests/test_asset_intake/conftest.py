"""Test configuration and fixtures for asset intake tests."""

import pytest
import tempfile
import zipfile
import tarfile
import os
from pathlib import Path


@pytest.fixture
def temp_dir():
    """Create a temporary directory for tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def sample_files(temp_dir):
    """Create sample files for testing."""
    files = {}

    # Regular files
    (temp_dir / "model.fbx").write_bytes(b"FBX model data")
    files["fbx"] = temp_dir / "model.fbx"

    (temp_dir / "texture.png").write_bytes(b"PNG image data")
    files["png"] = temp_dir / "texture.png"

    (temp_dir / "audio.wav").write_bytes(b"WAV audio data")
    files["wav"] = temp_dir / "audio.wav"

    (temp_dir / "video.mp4").write_bytes(b"MP4 video data")
    files["mp4"] = temp_dir / "video.mp4"

    (temp_dir / "document.pdf").write_bytes(b"PDF document data")
    files["pdf"] = temp_dir / "document.pdf"

    # Duplicate files (same content)
    (temp_dir / "duplicate1.fbx").write_bytes(b"FBX model data")
    files["dup1"] = temp_dir / "duplicate1.fbx"

    (temp_dir / "duplicate2.fbx").write_bytes(b"FBX model data")
    files["dup2"] = temp_dir / "duplicate2.fbx"

    # Subdirectory
    subdir = temp_dir / "subfolder"
    subdir.mkdir()
    (subdir / "nested.obj").write_bytes(b"OBJ model data")
    files["nested_obj"] = subdir / "nested.obj"

    # Empty file
    (temp_dir / "empty.txt").write_bytes(b"")
    files["empty"] = temp_dir / "empty.txt"

    return files


@pytest.fixture
def zip_archive(temp_dir):
    """Create a test ZIP archive."""
    zip_path = temp_dir / "test.zip"
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr("model.fbx", b"FBX in zip")
        zf.writestr("texture.png", b"PNG in zip")
        zf.writestr("subfolder/nested.obj", b"OBJ in zip")
    return zip_path


@pytest.fixture
def suspicious_zip(temp_dir):
    """Create a ZIP with suspicious entries."""
    zip_path = temp_dir / "suspicious.zip"
    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr("../escape.txt", b"path traversal")
        zf.writestr("/absolute/path.txt", b"absolute path")
        zf.writestr("C:\\Windows\\evil.exe", b"drive letter")
        zf.writestr("normal.txt", b"normal file")
        zf.writestr("duplicate.txt", b"dup1")
        zf.writestr("DUPLICATE.TXT", b"dup2")  # Case-insensitive duplicate
        zf.writestr("malware.exe", b"executable")
    return zip_path


@pytest.fixture
def tar_archive(temp_dir):
    """Create a test TAR archive."""
    tar_path = temp_dir / "test.tar"
    with tarfile.open(tar_path, 'w') as tf:
        # Create a temporary file to add
        temp_file = temp_dir / "temp_model.fbx"
        temp_file.write_bytes(b"FBX in tar")
        tf.add(temp_file, arcname="model.fbx")
        temp_file.unlink()
    return tar_path


@pytest.fixture
def knowledge_db(temp_dir):
    """Create a mock knowledge.db for cross-library duplicate testing."""
    import sqlite3
    db_path = temp_dir / "knowledge.db"
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE assets (
            asset_id TEXT PRIMARY KEY,
            path TEXT,
            size INTEGER,
            sha256 TEXT,
            blake3 TEXT,
            formats_json TEXT,
            imported_at TEXT,
            source_path TEXT,
            asset_uid TEXT,
            asset_type TEXT,
            status TEXT,
            manual_user_locked INTEGER DEFAULT 0
        )
    """)

    # Insert some test assets with known hashes
    import hashlib
    test_data = b"FBX model data"
    test_hash = hashlib.sha256(test_data).hexdigest()

    cursor.execute("""
        INSERT INTO assets (asset_id, path, size, sha256, formats_json, imported_at, source_path, asset_uid, asset_type, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        "asset_001",
        "Assets/Models/model.fbx",
        len(test_data),
        test_hash,
        '["fbx"]',
        "2024-01-01T00:00:00Z",
        "external/model.fbx",
        "uid_001",
        "model",
        "active"
    ))

    conn.commit()
    conn.close()
    return db_path


@pytest.fixture
def unicode_filenames(temp_dir):
    """Create files with Unicode filenames."""
    files = {}
    unicode_names = [
        "模型.fbx",
        "текстура.png",
        "モデル.obj",
        "файл.txt",
        "文件.glb",
    ]
    for name in unicode_names:
        path = temp_dir / name
        path.write_bytes(b"test data")
        files[name] = path
    return files


@pytest.fixture
def corrupt_zip(temp_dir):
    """Create a corrupt ZIP file."""
    zip_path = temp_dir / "corrupt.zip"
    zip_path.write_bytes(b"This is not a valid ZIP file")
    return zip_path


@pytest.fixture
def large_zip(temp_dir):
    """Create a ZIP with many entries (for limit testing)."""
    zip_path = temp_dir / "large.zip"
    with zipfile.ZipFile(zip_path, 'w') as zf:
        for i in range(15000):  # Exceeds default 10000 limit
            zf.writestr(f"file_{i}.txt", f"content {i}".encode())
    return zip_path


# Pytest configuration
def pytest_configure(config):
    config.addinivalue_line("markers", "integration: mark test as integration test")