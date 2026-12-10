"""SHA-256 file hashing with error handling for asset intake."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple


@dataclass
class HashResult:
    """Result of a file hash operation."""
    sha256: str
    algorithm: str = "sha256"
    error: Optional[str] = None

    @property
    def success(self) -> bool:
        return self.error is None


_CHUNK_SIZE = 65536


def hash_file_sha256(filepath: Path, chunk_size: int = _CHUNK_SIZE) -> HashResult:
    """Compute SHA-256 hash of a file.

    Args:
        filepath: Path to the file to hash
        chunk_size: Read chunk size in bytes

    Returns:
        HashResult with sha256 hex digest or error
    """
    try:
        h = hashlib.sha256()
        with open(filepath, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                h.update(chunk)
        return HashResult(sha256=h.hexdigest())
    except PermissionError as e:
        return HashResult(sha256="", error=f"Permission denied: {e}")
    except OSError as e:
        return HashResult(sha256="", error=f"OS error: {e}")
    except Exception as e:
        return HashResult(sha256="", error=f"Unexpected error: {e}")


def hash_file_partial_sha256(filepath: Path, size: int = _CHUNK_SIZE) -> HashResult:
    """Compute SHA-256 hash of the first `size` bytes of a file (fast pre-filter)."""
    try:
        h = hashlib.sha256()
        with open(filepath, "rb") as f:
            data = f.read(size)
            h.update(data)
        return HashResult(sha256=h.hexdigest())
    except PermissionError as e:
        return HashResult(sha256="", error=f"Permission denied: {e}")
    except OSError as e:
        return HashResult(sha256="", error=f"OS error: {e}")
    except Exception as e:
        return HashResult(sha256="", error=f"Unexpected error: {e}")


def tiered_hash_sha256(filepath: Path) -> Optional[Tuple[str, str, str]]:
    """Three-tier hash: size -> partial (64KB head) -> full SHA-256.

    Returns (size_key, partial_digest, full_digest) or None on error.
    """
    try:
        file_size = os.path.getsize(filepath)
    except OSError:
        return None

    size_key = str(file_size)

    partial = hash_file_partial_sha256(filepath)
    if not partial.success:
        return None

    full = hash_file_sha256(filepath)
    if not full.success:
        return None

    return size_key, partial.sha256, full.sha256


def verify_file_hash(filepath: Path, expected_hash: str) -> bool:
    """Verify a file's SHA-256 matches the expected hash."""
    result = hash_file_sha256(filepath)
    if not result.success:
        return False
    return result.sha256.lower() == expected_hash.lower()


def compute_hashes_for_files(
    files: list[Path],
    progress_callback: Optional[callable] = None,
) -> dict[Path, HashResult]:
    """Compute SHA-256 hashes for multiple files."""
    results = {}
    for i, file_path in enumerate(files):
        results[file_path] = hash_file_sha256(file_path)
        if progress_callback:
            progress_callback(i + 1, len(files))
    return results