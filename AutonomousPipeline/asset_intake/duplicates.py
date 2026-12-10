"""Intra-batch duplicate detection by SHA-256 for asset intake."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from collections import defaultdict

from .hashing import HashResult, hash_file_sha256


@dataclass
class DuplicateGroup:
    """A group of duplicate files sharing the same SHA-256 hash."""
    hash_value: str
    files: list[Path] = field(default_factory=list)
    size: int = 0

    @property
    def count(self) -> int:
        return len(self.files)

    @property
    def is_duplicate(self) -> bool:
        return self.count > 1


@dataclass
class DuplicateDetectionResult:
    """Result of duplicate detection across a batch of files."""
    groups: list[DuplicateGroup] = field(default_factory=list)
    unique_files: list[Path] = field(default_factory=list)
    error_files: list[Path] = field(default_factory=list)
    total_files_processed: int = 0
    total_duplicates_found: int = 0

    def get_status_for_file(self, file_path: Path) -> str:
        """Get the duplicate status for a specific file."""
        for group in self.groups:
            if file_path in group.files:
                if group.is_duplicate:
                    if file_path == group.files[0]:
                        return "ORIGINAL"
                    return "DUPLICATE"
                return "UNIQUE"
        if file_path in self.unique_files:
            return "UNIQUE"
        if file_path in self.error_files:
            return "HASH_ERROR"
        return "UNKNOWN"


class BatchDuplicateDetector:
    """Detect duplicate files within a batch using SHA-256 hashing."""

    def __init__(
        self,
        progress_callback: Optional[callable] = None,
    ):
        self.progress_callback = progress_callback

    def detect(
        self,
        files: list[Path],
        precomputed_hashes: Optional[dict[Path, str]] = None,
    ) -> DuplicateDetectionResult:
        """Detect duplicates in a batch of files, reusing optional precomputed SHA-256 values.

        Args:
            files: List of file paths to check for duplicates

        Returns:
            DuplicateDetectionResult with groups and statuses
        """
        result = DuplicateDetectionResult()
        result.total_files_processed = len(files)

        if not files:
            return result

        hash_map: dict[str, list[Path]] = defaultdict(list)

        for i, file_path in enumerate(files):
            if self.progress_callback:
                self.progress_callback(i + 1, len(files), "hashing")

            if precomputed_hashes is not None and file_path in precomputed_hashes:
                hash_value = precomputed_hashes[file_path]
                if hash_value:
                    hash_map[hash_value].append(file_path)
                else:
                    result.error_files.append(file_path)
                continue

            hash_result = hash_file_sha256(file_path)
            if hash_result.success:
                hash_map[hash_result.sha256].append(file_path)
            else:
                result.error_files.append(file_path)

        if self.progress_callback:
            self.progress_callback(len(files), len(files), "grouping")

        for hash_value, file_list in hash_map.items():
            if len(file_list) > 1:
                # Sort files by modification time (oldest first) for deterministic ordering
                # This ensures the "original" is consistently the oldest file
                file_list = sorted(file_list, key=lambda p: p.stat().st_mtime if p.exists() else 0)
                group = DuplicateGroup(
                    hash_value=hash_value,
                    files=file_list,
                    size=file_list[0].stat().st_size if file_list[0].exists() else 0,
                )
                result.groups.append(group)
                result.total_duplicates_found += len(file_list) - 1
            else:
                result.unique_files.append(file_list[0])

        return result


def find_duplicates_in_batch(
    files: list[Path],
    progress_callback: Optional[callable] = None,
) -> DuplicateDetectionResult:
    """Convenience function to find duplicates in a batch."""
    detector = BatchDuplicateDetector(progress_callback=progress_callback)
    return detector.detect(files)


def mark_duplicates_in_scan_result(
    scan_result: "ScanResult",
    duplicate_result: DuplicateDetectionResult,
) -> None:
    """Mark files in scan result with duplicate status (mutates scan_result)."""
    for scanned_file in scan_result.files:
        scanned_file.duplicate_status = duplicate_result.get_status_for_file(scanned_file.path)