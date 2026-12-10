"""JSON Manifest generation for asset intake."""

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from datetime import datetime
from typing import Optional
from enum import Enum


class AssetStatus(str, Enum):
    """Asset status in the manifest."""
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    DUPLICATE = "DUPLICATE"
    UNSUPPORTED = "UNSUPPORTED"
    SUSPICIOUS = "SUSPICIOUS"
    SCAN_ERROR = "SCAN_ERROR"
    CROSS_LIBRARY_DUPLICATE = "CROSS_LIBRARY_DUPLICATE"


@dataclass
class ManifestAsset:
    """An asset entry in the manifest."""
    source_path: str
    rel_path: str
    file_name: str
    extension: str
    size_bytes: int
    modified_time: str
    sha256: str = ""
    category: str = ""
    subcategory: str = ""
    status: str = AssetStatus.READY_FOR_REVIEW
    is_archive: bool = False
    archive_contents: list = field(default_factory=list)
    duplicate_of: Optional[str] = None
    cross_library_match: Optional[str] = None
    error_message: Optional[str] = None
    scan_timestamp: str = ""

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        return {k: v for k, v in data.items() if v not in ("", None, [])}


@dataclass
class ManifestSummary:
    """Summary statistics for the manifest."""
    total_files: int = 0
    total_size_bytes: int = 0
    ready_for_review: int = 0
    duplicates: int = 0
    unsupported: int = 0
    suspicious: int = 0
    scan_errors: int = 0
    cross_library_duplicates: int = 0
    archives: int = 0
    unique_categories: int = 0
    categories: dict = field(default_factory=dict)


@dataclass
class Manifest:
    """Complete asset intake manifest."""
    version: str = "1.0"
    generated_at: str = ""
    source_root: str = ""
    scan_duration_ms: int = 0
    scan_truncated: bool = False
    scan_max_files: Optional[int] = None
    scan_errors: list = field(default_factory=list)
    cross_library_check: dict = field(default_factory=lambda: {"status": "not_requested"})
    summary: ManifestSummary = field(default_factory=ManifestSummary)
    assets: list[ManifestAsset] = field(default_factory=list)

    def __post_init__(self):
        if not self.generated_at:
            self.generated_at = datetime.utcnow().isoformat() + "Z"

    def to_json(self, indent: int = 2) -> str:
        """Serialize manifest to JSON string."""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "version": self.version,
            "generated_at": self.generated_at,
            "source_root": self.source_root,
            "scan_duration_ms": self.scan_duration_ms,
            "scan_truncated": self.scan_truncated,
            "scan_max_files": self.scan_max_files,
            "scan_errors": self.scan_errors,
            "cross_library_check": self.cross_library_check,
            "summary": asdict(self.summary),
            "assets": [asset.to_dict() for asset in self.assets],
        }

    def save(self, output_path: Path) -> None:
        """Save manifest to a JSON file."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(self.to_json())

    @classmethod
    def load(cls, input_path: Path) -> 'Manifest':
        """Load manifest from a JSON file."""
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict) -> 'Manifest':
        """Create manifest from dictionary."""
        manifest = cls(
            version=data.get("version", "1.0"),
            generated_at=data.get("generated_at", ""),
            source_root=data.get("source_root", ""),
            scan_duration_ms=data.get("scan_duration_ms", 0),
            scan_truncated=data.get("scan_truncated", False),
            scan_max_files=data.get("scan_max_files"),
            scan_errors=data.get("scan_errors", []),
            cross_library_check=data.get(
                "cross_library_check", {"status": "not_requested"}
            ),
        )
        manifest.summary = ManifestSummary(**data.get("summary", {}))
        manifest.assets = [ManifestAsset(**asset) for asset in data.get("assets", [])]
        return manifest


class ManifestBuilder:
    """Builds a manifest from scan results."""

    def __init__(self, source_root: Path):
        self.source_root = Path(source_root).resolve()
        self.manifest = Manifest(source_root=str(self.source_root))

    def add_scanned_file(
        self,
        scanned_file: "ScannedFile",
        sha256: str = "",
        category: str = "",
        subcategory: str = "",
        status: str = AssetStatus.READY_FOR_REVIEW,
        duplicate_of: Optional[str] = None,
        cross_library_match: Optional[str] = None,
        archive_contents: Optional[list] = None,
        error_message: Optional[str] = None,
    ) -> ManifestAsset:
        """Add a scanned file to the manifest."""
        asset = ManifestAsset(
            source_path=str(scanned_file.path),
            rel_path=str(scanned_file.rel_path),
            file_name=scanned_file.path.name,
            extension=scanned_file.extension,
            size_bytes=scanned_file.size,
            modified_time=scanned_file.modified_time.isoformat(),
            sha256=sha256,
            category=category,
            subcategory=subcategory,
            status=status,
            is_archive=scanned_file.is_archive,
            archive_contents=archive_contents or [],
            duplicate_of=duplicate_of,
            cross_library_match=cross_library_match,
            error_message=error_message or scanned_file.error,
            scan_timestamp=datetime.utcnow().isoformat() + "Z",
        )
        self.manifest.assets.append(asset)
        self._update_summary(asset)
        return asset

    def _update_summary(self, asset: ManifestAsset):
        """Update summary statistics."""
        self.manifest.summary.total_files += 1
        # Only count non-error, non-duplicate files in total size
        # (duplicates don't need to be imported again)
        if asset.error_message is None and asset.status not in (
            AssetStatus.DUPLICATE,
            AssetStatus.CROSS_LIBRARY_DUPLICATE,
        ):
            self.manifest.summary.total_size_bytes += asset.size_bytes

        if asset.status == AssetStatus.READY_FOR_REVIEW:
            self.manifest.summary.ready_for_review += 1
        elif asset.status == AssetStatus.DUPLICATE:
            self.manifest.summary.duplicates += 1
        elif asset.status == AssetStatus.UNSUPPORTED:
            self.manifest.summary.unsupported += 1
        elif asset.status == AssetStatus.SUSPICIOUS:
            self.manifest.summary.suspicious += 1
        elif asset.status == AssetStatus.SCAN_ERROR:
            self.manifest.summary.scan_errors += 1
        elif asset.status == AssetStatus.CROSS_LIBRARY_DUPLICATE:
            self.manifest.summary.cross_library_duplicates += 1

        if asset.is_archive:
            self.manifest.summary.archives += 1

        if asset.category and asset.category not in self.manifest.summary.categories:
            self.manifest.summary.categories[asset.category] = 0
        if asset.category:
            self.manifest.summary.categories[asset.category] += 1

        self.manifest.summary.unique_categories = len(self.manifest.summary.categories)

    def set_scan_duration(self, duration_ms: int):
        """Set scan duration."""
        self.manifest.scan_duration_ms = duration_ms

    def set_scan_diagnostics(self, truncated: bool, errors: list, max_files: Optional[int] = None):
        """Persist truncation, the configured cap, and traversal errors."""
        self.manifest.scan_truncated = bool(truncated)
        self.manifest.scan_max_files = max_files
        self.manifest.scan_errors = list(errors)

    def build(self) -> Manifest:
        """Return the built manifest."""
        return self.manifest


def create_manifest_from_scan(
    scan_result: "ScanResult",
    source_root: Path,
    hashes: dict[Path, str],
    classifications: dict[Path, "ClassificationResult"],
    duplicate_statuses: dict[Path, str],
    cross_library_matches: dict[Path, str],
    archive_contents: dict[Path, list],
) -> Manifest:
    """Create a manifest from all scan results."""
    builder = ManifestBuilder(source_root)

    for scanned_file in scan_result.files:
        file_path = scanned_file.path
        sha256 = hashes.get(file_path, "")
        classification = classifications.get(file_path)
        duplicate_status = duplicate_statuses.get(file_path, "UNKNOWN")
        cross_lib_match = cross_library_matches.get(file_path)
        archive_data = archive_contents.get(file_path, {})
        archive_entries = archive_data.get("entries", []) if isinstance(archive_data, dict) else archive_data
        archive_error = archive_data.get("error") if isinstance(archive_data, dict) else None

        category = classification.category if classification else ""
        subcategory = classification.subcategory if classification else ""
        is_supported = classification.is_supported if classification else True

        # Determine final status and error message
        error_message = scanned_file.error
        if scanned_file.error:
            status = AssetStatus.SCAN_ERROR
        elif not is_supported:
            status = AssetStatus.UNSUPPORTED
        elif cross_lib_match:
            # Cross-library duplicate takes precedence for original files
            status = AssetStatus.CROSS_LIBRARY_DUPLICATE
        elif duplicate_status == "DUPLICATE":
            status = AssetStatus.DUPLICATE
        elif scanned_file.is_archive and archive_error:
            # Never represent an unsupported or incompletely inspected archive as ready.
            status = AssetStatus.SUSPICIOUS
            error_message = archive_error
        elif scanned_file.is_archive and any(e.get("is_suspicious") for e in archive_entries):
            status = AssetStatus.SUSPICIOUS
        else:
            status = AssetStatus.READY_FOR_REVIEW

        builder.add_scanned_file(
            scanned_file=scanned_file,
            sha256=sha256,
            category=category,
            subcategory=subcategory,
            status=status,
            duplicate_of=None,  # Could be enhanced to track which file it duplicates
            cross_library_match=cross_lib_match,
            archive_contents=archive_entries,
            error_message=error_message,
        )

    builder.set_scan_duration(scan_result.scan_duration_ms)
    builder.set_scan_diagnostics(scan_result.truncated, scan_result.errors, scan_result.max_files)
    return builder.build()
