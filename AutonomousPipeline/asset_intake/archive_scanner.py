"""ZIP archive inspection (read-only) with path traversal detection for asset intake."""

import zipfile
import tarfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import os

try:
    from ..fileorganizer.safe_archive import safe_extract_path, UnsafeArchiveEntryError
except ImportError:
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent / "Assets" / "FileOrganizer"))
    from fileorganizer.safe_archive import safe_extract_path, UnsafeArchiveEntryError


@dataclass
class ArchiveEntry:
    """Represents an entry inside an archive."""
    name: str
    size: int
    compressed_size: int
    is_dir: bool
    is_suspicious: bool = False
    suspicion_reason: str = ""
    extension: str = ""
    is_symlink: bool = False
    is_hardlink: bool = False

    def __post_init__(self):
        self.extension = Path(self.name).suffix.lower()


@dataclass
class ArchiveInspectionResult:
    """Result of inspecting an archive file."""
    archive_path: Path
    format: str  # "zip", "tar", "tar.gz", etc.
    entries: list[ArchiveEntry] = field(default_factory=list)
    total_entries: int = 0
    total_size: int = 0
    total_compressed_size: int = 0
    suspicious_count: int = 0
    error: Optional[str] = None
    truncated: bool = False

    @property
    def is_suspicious(self) -> bool:
        return self.suspicious_count > 0 or self.error is not None


class ArchiveInspector:
    """Read-only archive inspector with path traversal detection."""

    SUPPORTED_FORMATS = {'.zip', '.tar', '.gz', '.tar.gz', '.tgz'}

    def __init__(self, max_entries: int = 10000, max_total_size: int = 1024 * 1024 * 1024,
                 max_compression_ratio: float = 200.0, max_aggregate_compression_ratio: float = 100.0):
        if max_entries < 1 or max_total_size < 0:
            raise ValueError("max_entries must be >= 1 and max_total_size must be >= 0")
        if max_compression_ratio <= 0 or max_aggregate_compression_ratio <= 0:
            raise ValueError("compression ratio limits must be > 0")
        self.max_entries = max_entries
        self.max_total_size = max_total_size
        self.max_compression_ratio = max_compression_ratio
        self.max_aggregate_compression_ratio = max_aggregate_compression_ratio

    def inspect(self, archive_path: Path) -> ArchiveInspectionResult:
        """Inspect an archive file without extracting it."""
        result = ArchiveInspectionResult(
            archive_path=archive_path,
            format=self._detect_format(archive_path),
        )

        try:
            if result.format == "zip":
                self._inspect_zip(archive_path, result)
            elif result.format in ("tar", "tar.gz", "tgz"):
                self._inspect_tar(archive_path, result)
            else:
                result.error = f"Unsupported archive format: {result.format}"
        except Exception as e:
            result.error = f"Inspection failed: {e}"

        return result

    def _detect_format(self, path: Path) -> str:
        """Detect archive format from file extension."""
        suffixes = path.suffixes
        if '.tar.gz' in ''.join(suffixes) or '.tgz' in ''.join(suffixes):
            return 'tar.gz'
        if suffixes:
            ext = suffixes[-1].lower()
            if ext in self.SUPPORTED_FORMATS:
                return ext.lstrip('.')
        return 'unknown'

    def _limit_error(self, result: ArchiveInspectionResult, message: str) -> None:
        result.error = message
        result.truncated = True

    def _record_entry(self, entry: ArchiveEntry, result: ArchiveInspectionResult) -> bool:
        if result.total_entries >= self.max_entries:
            self._limit_error(result, f"Archive exceeds max entries ({self.max_entries})")
            return False
        if entry.size < 0 or entry.compressed_size < 0:
            self._limit_error(result, f"Archive has invalid size metadata: {entry.name}")
            return False
        if result.total_size + entry.size > self.max_total_size:
            self._limit_error(result, f"Archive exceeds max total uncompressed size ({self.max_total_size} bytes)")
            return False
        if entry.size and entry.compressed_size == 0:
            self._limit_error(result, f"Archive entry has zero compressed size: {entry.name}")
            return False
        ratio = entry.size / max(entry.compressed_size, 1)
        if entry.size and ratio > self.max_compression_ratio:
            self._limit_error(result, f"Archive entry exceeds max compression ratio ({self.max_compression_ratio:g}): {entry.name}")
            return False
        projected_size = result.total_size + entry.size
        projected_compressed = result.total_compressed_size + entry.compressed_size
        aggregate_ratio = projected_size / max(projected_compressed, 1)
        if projected_size and aggregate_ratio > self.max_aggregate_compression_ratio:
            self._limit_error(result, f"Archive exceeds max aggregate compression ratio ({self.max_aggregate_compression_ratio:g})")
            return False
        self._check_entry_safety(entry, result)
        result.entries.append(entry)
        result.total_entries += 1
        result.total_size = projected_size
        result.total_compressed_size = projected_compressed
        return True

    def _inspect_zip(self, archive_path: Path, result: ArchiveInspectionResult):
        """Inspect ZIP central-directory metadata without extracting payloads."""
        with zipfile.ZipFile(archive_path, 'r') as zf:
            # infolist() is the ZIP central-directory API; enforce limits while iterating.
            for info in zf.infolist():
                entry = ArchiveEntry(name=info.filename, size=info.file_size,
                                     compressed_size=info.compress_size, is_dir=info.is_dir())
                if not self._record_entry(entry, result):
                    break

    def _inspect_tar(self, archive_path: Path, result: ArchiveInspectionResult):
        """Stream TAR headers; do not call getmembers() or extract any payload."""
        mode = 'r:gz' if result.format in ('tar.gz', 'tgz') else 'r:'
        with tarfile.open(archive_path, mode) as tf:
            for member in tf:
                is_symlink = member.issym()
                is_hardlink = member.islnk()
                entry = ArchiveEntry(name=member.name, size=member.size,
                                     compressed_size=member.size, is_dir=member.isdir(),
                                     is_symlink=is_symlink, is_hardlink=is_hardlink)
                if is_symlink or is_hardlink:
                    entry.is_suspicious = True
                    entry.suspicion_reason = "TAR symbolic link entry" if is_symlink else "TAR hard link entry"
                if not self._record_entry(entry, result):
                    break

    def _check_entry_safety(self, entry: ArchiveEntry, result: ArchiveInspectionResult):
        """Check an archive entry for path traversal and other suspicious patterns."""
        name = entry.name

        if entry.is_symlink or entry.is_hardlink:
            result.suspicious_count += 1
            return

        if not name or not name.strip():
            entry.is_suspicious = True
            entry.suspicion_reason = "Empty entry name"
            result.suspicious_count += 1
            return

        # Check for Windows drive letters (must be before absolute path check)
        drive, _ = os.path.splitdrive(name)
        if drive:
            entry.is_suspicious = True
            entry.suspicion_reason = f"Drive letter path: {name}"
            result.suspicious_count += 1
            return

        # Check for absolute paths (Unix-style / or Windows UNC \\)
        if os.path.isabs(name) or name.startswith(('\\\\', '//')):
            entry.is_suspicious = True
            entry.suspicion_reason = f"Absolute path: {name}"
            result.suspicious_count += 1
            return

        # Check for path traversal using safe_extract_path
        try:
            safe_extract_path(".", name)
        except UnsafeArchiveEntryError as e:
            entry.is_suspicious = True
            entry.suspicion_reason = str(e)
            result.suspicious_count += 1
            return

        # Check for duplicate entry names (case-insensitive)
        existing_names = {e.name.lower() for e in result.entries}
        if name.lower() in existing_names:
            entry.is_suspicious = True
            entry.suspicion_reason = f"Duplicate entry name (case-insensitive): {name}"
            result.suspicious_count += 1
            return

        # Check for suspicious file extensions
        suspicious_exts = {'.exe', '.dll', '.bat', '.cmd', '.ps1', '.sh', '.scr', '.com', '.pif', '.jar', '.msi'}
        if entry.extension.lower() in suspicious_exts:
            entry.is_suspicious = True
            entry.suspicion_reason = f"Suspicious executable extension: {entry.extension}"
            result.suspicious_count += 1
            return

    def get_file_extensions_in_archive(self, archive_path: Path) -> set[str]:
        """Get all file extensions present in an archive (quick check)."""
        extensions = set()
        result = self.inspect(archive_path)
        if result.error:
            return extensions
        for entry in result.entries:
            if not entry.is_dir and entry.extension:
                extensions.add(entry.extension.lower())
        return extensions


def inspect_archive(archive_path: Path, max_entries: int = 10000, max_total_size: int = 1024 * 1024 * 1024, max_compression_ratio: float = 200.0, max_aggregate_compression_ratio: float = 100.0) -> ArchiveInspectionResult:
    """Convenience function to inspect an archive."""
    inspector = ArchiveInspector(max_entries=max_entries, max_total_size=max_total_size, max_compression_ratio=max_compression_ratio, max_aggregate_compression_ratio=max_aggregate_compression_ratio)
    return inspector.inspect(archive_path)