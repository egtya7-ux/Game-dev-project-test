"""File scanner for asset intake - recursive directory traversal with metadata extraction."""

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from datetime import datetime


@dataclass
class ScannedFile:
    """Represents a file discovered during scanning."""
    path: Path
    rel_path: Path
    size: int
    modified_time: datetime
    is_archive: bool = False
    extension: str = ""
    error: Optional[str] = None
    duplicate_status: str = "UNKNOWN"
    sha256: str = ""
    archive_contents: list = None

    def __post_init__(self):
        self.extension = self.path.suffix.lower()
        self.is_archive = self.extension in {'.zip', '.tar', '.gz', '.tar.gz', '.tgz', '.rar', '.7z'}
        if self.archive_contents is None:
            self.archive_contents = []


@dataclass
class ScanResult:
    """Result of a directory scan operation."""
    files: list[ScannedFile] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    total_files: int = 0
    total_size: int = 0
    scan_duration_ms: int = 0
    truncated: bool = False
    max_files: Optional[int] = None

    def add_file(self, scanned_file: ScannedFile):
        self.files.append(scanned_file)
        self.total_files += 1
        if scanned_file.error is None:
            self.total_size += scanned_file.size

    def add_error(self, path: Path, error: str):
        self.errors.append({
            "path": str(path),
            "error": error
        })


class AssetScanner:
    """Recursive file scanner with error handling and filtering."""

    SUPPORTED_ARCHIVE_EXTENSIONS = {'.zip', '.tar', '.gz', '.tar.gz', '.tgz', '.rar', '.7z'}

    def __init__(
        self,
        root_path: Path,
        follow_symlinks: bool = False,
        max_file_size: Optional[int] = None,
        file_filter: Optional[Callable[[Path], bool]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        max_files: Optional[int] = None,
    ):
        if max_files is not None and max_files < 0:
            raise ValueError("max_files must be >= 0")
        self.max_files = max_files
        self._walk_errors: dict[str, str] = {}
        self.root_path = Path(root_path).resolve()
        self.follow_symlinks = follow_symlinks
        self.max_file_size = max_file_size
        self.file_filter = file_filter
        self.progress_callback = progress_callback

    def scan(self) -> ScanResult:
        """Scan the root directory recursively with an optional hard file-count bound."""
        import time
        start_time = time.perf_counter()
        result = ScanResult(max_files=self.max_files)
        self._walk_errors = {}

        if not self.root_path.exists():
            result.add_error(self.root_path, f"Directory does not exist: {self.root_path}")
            result.scan_duration_ms = int((time.perf_counter() - start_time) * 1000)
            return result
        if not self.root_path.is_dir():
            result.add_error(self.root_path, f"Path is not a directory: {self.root_path}")
            result.scan_duration_ms = int((time.perf_counter() - start_time) * 1000)
            return result

        try:
            # Only pre-count when a hard cap is configured. The default scan
            # remains a single traversal; progress_total=0 means "unknown".
            if self.max_files is None:
                progress_total = 0
            else:
                total_files = 0
                for _ in self._walk_files():
                    total_files += 1
                    if total_files > self.max_files:
                        break
                result.truncated = total_files > self.max_files
                progress_total = min(total_files, self.max_files)

            file_count = 0
            for file_path in self._walk_files():
                if self.max_files is not None and file_count >= self.max_files:
                    result.truncated = True
                    break
                file_count += 1
                if self.progress_callback:
                    self.progress_callback(file_count, progress_total)
                scanned = self._process_file(file_path)
                if scanned:
                    result.add_file(scanned)
        except Exception as e:
            result.add_error(self.root_path, f"Scan failed: {e}")

        for path, error in self._walk_errors.items():
            result.add_error(Path(path), error)
        result.scan_duration_ms = int((time.perf_counter() - start_time) * 1000)
        return result

    def _walk_files(self):
        """Walk the tree without following links outside root or revisiting directories."""
        visited_directories: set[str] = set()
        for root, dirs, files in os.walk(
            self.root_path,
            followlinks=self.follow_symlinks,
            onerror=self._walk_error,
        ):
            root_path = Path(root)

            if self.follow_symlinks:
                try:
                    resolved_root = root_path.resolve()
                    if not resolved_root.is_relative_to(self.root_path):
                        dirs[:] = []
                        continue
                except OSError as exc:
                    self._walk_error(exc)
                    dirs[:] = []
                    continue

                root_key = os.path.normcase(str(resolved_root))
                if root_key in visited_directories:
                    dirs[:] = []
                    continue
                visited_directories.add(root_key)

                safe_dirs = []
                for directory in dirs:
                    candidate = root_path / directory
                    try:
                        resolved_candidate = candidate.resolve()
                    except OSError as exc:
                        self._walk_error(exc)
                        continue
                    candidate_key = os.path.normcase(str(resolved_candidate))
                    if (
                        resolved_candidate.is_relative_to(self.root_path)
                        and candidate_key not in visited_directories
                    ):
                        safe_dirs.append(directory)
                dirs[:] = safe_dirs
            else:
                dirs[:] = [d for d in dirs if not self._is_symlink(root_path / d)]

            for file in files:
                file_path = root_path / file
                if self.file_filter and not self.file_filter(file_path):
                    continue
                yield file_path

    def _walk_error(self, error: OSError):
        """Record filesystem traversal errors instead of silently skipping them."""
        path = str(getattr(error, "filename", None) or self.root_path)
        self._walk_errors[path] = f"Traversal error: {error}"

    def _is_symlink(self, path: Path) -> bool:
        """Check if path is a symlink."""
        try:
            return path.is_symlink()
        except OSError:
            return False

    def _process_file(self, file_path: Path) -> Optional[ScannedFile]:
        """Process a single file and extract metadata."""
        try:
            if self.follow_symlinks:
                resolved_file = file_path.resolve()
                if not resolved_file.is_relative_to(self.root_path):
                    return ScannedFile(
                        path=file_path,
                        rel_path=file_path.relative_to(self.root_path),
                        size=0,
                        modified_time=datetime.now(),
                        error="Symlink target escapes the selected source root",
                    )

            stat_result = file_path.stat(follow_symlinks=self.follow_symlinks)

            if not stat.S_ISREG(stat_result.st_mode):
                return None

            if self.max_file_size is not None and stat_result.st_size > self.max_file_size:
                return ScannedFile(
                    path=file_path,
                    rel_path=file_path.relative_to(self.root_path),
                    size=stat_result.st_size,
                    modified_time=datetime.fromtimestamp(stat_result.st_mtime),
                    error=f"File exceeds max size ({self.max_file_size} bytes)",
                )

            return ScannedFile(
                path=file_path,
                rel_path=file_path.relative_to(self.root_path),
                size=stat_result.st_size,
                modified_time=datetime.fromtimestamp(stat_result.st_mtime),
            )

        except OSError as e:
            return ScannedFile(
                path=file_path,
                rel_path=file_path.relative_to(self.root_path) if file_path.is_relative_to(self.root_path) else file_path,
                size=0,
                modified_time=datetime.now(),
                error=f"Read error: {e}",
            )
        except Exception as e:
            return ScannedFile(
                path=file_path,
                rel_path=file_path.relative_to(self.root_path) if file_path.is_relative_to(self.root_path) else file_path,
                size=0,
                modified_time=datetime.now(),
                error=f"Unexpected error: {e}",
            )


def scan_directory(
    root_path: Path,
    follow_symlinks: bool = False,
    max_file_size: Optional[int] = None,
    file_filter: Optional[Callable[[Path], bool]] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    max_files: Optional[int] = None,
) -> ScanResult:
    """Convenience function to scan a directory."""
    scanner = AssetScanner(
        root_path=root_path,
        follow_symlinks=follow_symlinks,
        max_file_size=max_file_size,
        file_filter=file_filter,
        progress_callback=progress_callback,
        max_files=max_files,
    )
    return scanner.scan()