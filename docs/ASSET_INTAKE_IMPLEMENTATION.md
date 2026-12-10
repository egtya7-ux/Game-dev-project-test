# Asset Intake Module Implementation

## Overview

The Asset Intake module (`AutonomousPipeline/asset_intake/`) is an independent, read-only pipeline for scanning external folders, analyzing files and archives, detecting duplicates, classifying by extension, and producing a JSON Manifest report — without modifying the original library or database.

## Key Principles

- **Read-only**: Never moves, copies, deletes, or modifies source files
- **No extraction**: Archives are inspected in-place without extraction
- **No DB writes**: `knowledge.db` is opened in read-only mode (`?mode=ro`)
- **Reuses existing tools**: Leverages `FileOrganizer` utilities for hashing, archive safety, duplicate detection, classification, and path validation

## Module Structure

```
AutonomousPipeline/asset_intake/
├── __init__.py          # Package exports
├── scanner.py           # Recursive directory scanner
├── hashing.py           # SHA-256 / Blake3 / tiered hashing
├── duplicates.py        # Intra-batch duplicate detection
├── archive_scanner.py   # ZIP/TAR inspection with path traversal detection
├── classifier.py        # Extension-based classification
├── manifest.py          # JSON manifest generation
└── cli.py               # CLI entry point & orchestration
```

## Core Components

### 1. Scanner (`scanner.py`)

**`AssetScanner`** - Recursive directory traversal with metadata extraction.

```python
from asset_intake.scanner import AssetScanner, scan_directory, ScanResult, ScannedFile

# Convenience function
result = scan_directory(
    root_path=Path("/external/assets"),
    follow_symlinks=False,
    max_file_size=100_000_000,  # 100 MB
    file_filter=lambda p: p.suffix.lower() in {'.fbx', '.obj', '.png'},
    progress_callback=lambda current, total: print(f"{current}/{total}"),
    max_files=50000,  # Optional hard cap; truncation is recorded in the manifest
)

# Class usage
scanner = AssetScanner(root_path=Path("/external/assets"))
result = scanner.scan()
```

**`ScanResult`** contains:
- `files`: List of `ScannedFile` objects
- `errors`: List of scan errors
- `total_files`, `total_size`, `scan_duration_ms`
- `truncated`, configured `max_files`, and structured traversal `errors`

**`ScannedFile`** contains:
- `path`, `rel_path`, `size`, `modified_time`
- `extension`, `is_archive`
- `error` (if read failed)
- `duplicate_status`, `sha256`, `archive_contents` (populated later)

### 2. Hashing (`hashing.py`)

Reuses `FileOrganizer/fileorganizer/fast_hash.py` for tiered hashing.

```python
from asset_intake.hashing import (
    hash_file_sha256,
    hash_file_partial_sha256,
    tiered_hash_sha256,
    verify_file_hash,
    compute_hashes_for_files,
    HashResult
)

# Single file
result = hash_file_sha256(Path("model.fbx"))
if result.success:
    print(result.sha256)

# Tiered: size -> partial (64KB head) -> full
tiered = tiered_hash_sha256(Path("large.fbx"))
# Returns (size_key, partial_digest, full_digest) or None

# Batch with progress
hashes = compute_hashes_for_files(file_list, progress_callback=cb)
```

### 3. Duplicates (`duplicates.py`)

Intra-batch duplicate detection by SHA-256 (size → partial → full hash).

```python
from asset_intake.duplicates import (
    BatchDuplicateDetector,
    find_duplicates_in_batch,
    DuplicateDetectionResult,
    DuplicateGroup
)

detector = BatchDuplicateDetector(progress_callback=cb)
result = detector.detect(file_list)

# Result contains:
# - groups: List of DuplicateGroup (hash_value, files[], size)
# - unique_files: Files with no duplicates
# - error_files: Files that failed hashing
# - get_status_for_file(path) -> "ORIGINAL" | "DUPLICATE" | "UNIQUE" | "HASH_ERROR" | "UNKNOWN"
```

**Deterministic ordering**: Within each hash group, files are sorted by modification time (oldest first) so the "original" is consistent across runs.

### 4. Archive Scanner (`archive_scanner.py`)

Read-only ZIP/TAR inspection with path traversal detection using `FileOrganizer/fileorganizer/safe_archive.py`.

```python
from asset_intake.archive_scanner import (
    ArchiveInspector,
    inspect_archive,
    ArchiveInspectionResult,
    ArchiveEntry
)

inspector = ArchiveInspector(max_entries=10000, max_total_size=1_000_000_000,
                             max_compression_ratio=200, max_aggregate_compression_ratio=100)
result = inspector.inspect(Path("archive.zip"))

# ArchiveInspectionResult contains:
# - format: "zip" | "tar" | "tar.gz" | "tgz"
# - entries: List of ArchiveEntry
# - total_entries, total_size, suspicious_count, truncated
# - error (if inspection failed)
# - is_suspicious property

# ArchiveEntry contains:
# - name, size, compressed_size, is_dir
# - is_suspicious, suspicion_reason, is_symlink, is_hardlink
# - extension

# Suspicious patterns detected:
# - Path traversal (../)
# - Absolute paths (/path, \\UNC\)
# - Windows drive letters (C:\)
# - Duplicate entry names (case-insensitive)
# - Executable extensions (.exe, .dll, .bat, .ps1, .sh, .jar, .msi, etc.)
# - Empty entry names
# - TAR symbolic/hard links
# - Per-entry and aggregate ZIP compression-ratio limits
# - Cumulative uncompressed archive-size limit
```

### 5. Classifier (`classifier.py`)

Extension-based classification using `FileOrganizer/fileorganizer/categories.py`.

```python
from asset_intake.classifier import (
    FileClassifier,
    ClassificationResult,
    classify_file
)

classifier = FileClassifier()
result = classifier.classify(Path("model.fbx"))

# ClassificationResult:
# - category: "3D Model" | "Image" | "Audio" | "Video" | "Document" | "Archive" | "Script" | "Other"
# - subcategory: e.g., "FBX", "PNG", "WAV", "MP4", "PDF", "ZIP"
# - is_supported: bool (True for known asset types)
# - extension: normalized extension

# Supported categories map to FileOrganizer categories
```

### 6. Manifest (`manifest.py`)

JSON manifest generation with summary statistics.

```python
from asset_intake.manifest import (
    Manifest,
    ManifestBuilder,
    AssetStatus,
    ManifestAsset,
    ManifestSummary,
    create_manifest_from_scan
)

# AssetStatus enum:
# READY_FOR_REVIEW, DUPLICATE, UNSUPPORTED, SUSPICIOUS, SCAN_ERROR, CROSS_LIBRARY_DUPLICATE

# Build manually
builder = ManifestBuilder(source_root=Path("/external/assets"))
builder.add_scanned_file(
    scanned_file=scanned_file,
    sha256="abc123...",
    category="3D Model",
    subcategory="FBX",
    status=AssetStatus.READY_FOR_REVIEW,
    duplicate_of=None,
    cross_library_match=None,
    archive_contents=[],
    error_message=None
)
manifest = builder.build()

# Save/load
manifest.save(Path("manifest.json"))
reloaded = Manifest.load(Path("manifest.json"))

# JSON output
json_str = manifest.to_json(indent=2)
```

**Manifest structure**:
```json
{
  "version": "1.0",
  "generated_at": "2026-12-09T18:00:00Z",
  "source_root": "/external/assets",
  "scan_duration_ms": 1234,
  "summary": {
    "scan_truncated": false,
  "scan_errors": [],
  "summary": {
    "total_files": 100,
    "total_size_bytes": 1024000,
    "ready_for_review": 80,
    "duplicates": 10,
    "unsupported": 5,
    "suspicious": 3,
    "scan_errors": 2,
    "cross_library_duplicates": 0,
    "archives": 4,
    "unique_categories": 5,
    "categories": { "3D Model": 50, "Image": 30, "Archive": 4 }
  },
  "assets": [
    {
      "source_path": "/external/assets/model.fbx",
      "rel_path": "model.fbx",
      "file_name": "model.fbx",
      "extension": ".fbx",
      "size_bytes": 10240,
      "modified_time": "2026-01-01T00:00:00",
      "sha256": "abc123...",
      "category": "3D Model",
      "subcategory": "FBX",
      "status": "READY_FOR_REVIEW",
      "is_archive": false,
      "archive_contents": [],
      "duplicate_of": null,
      "cross_library_match": null,
      "error_message": null,
      "scan_timestamp": "2026-12-09T18:00:00Z"
    }
  ]
}
```

### 7. CLI (`cli.py`)

Main orchestration pipeline and command-line interface.

```python
from asset_intake.cli import run_intake, check_cross_library_duplicates, main

# Programmatic usage
manifest = run_intake(
    source_dir=Path("/external/assets"),
    output_path=Path("manifest.json"),
    knowledge_db=Path("Assets/_Pipeline/knowledge.db"),  # Optional
    max_file_size=100_000_000,
    follow_symlinks=False,
    max_archive_entries=10000,
    max_total_archive_size=1_000_000_000,
    max_files=50000,
    verbose=True
)

# Cross-library duplicate check (read-only DB)
matches = check_cross_library_duplicates(hash_dict, Path("knowledge.db"))
# Returns {file_path: asset_id}

# CLI usage
# python -m asset_intake scan /external/assets --output manifest.json
# python -m asset_intake scan /external/assets --output manifest.json --knowledge-db Assets/_Pipeline/knowledge.db
# python -m asset_intake scan /external/assets --output manifest.json --max-file-size 104857600 --max-files 50000 --max-total-archive-size 1000000000 --follow-symlinks
```

## Pipeline Flow

```
run_intake()
├── 1. scan_directory() → ScanResult
├── 2. FileClassifier.classify() → classifications dict
├── 3. compute_hashes_for_files() → hash_dict
├── 4. BatchDuplicateDetector.detect() → duplicate_statuses dict
├── 5. inspect_archive() for each archive → archive_contents dict
├── 6. check_cross_library_duplicates() (if knowledge_db) → cross_library_matches dict
└── 7. create_manifest_from_scan() → Manifest → save to JSON
```

## Read-Only Compliance

| Operation | Implementation |
|-----------|----------------|
| Source files | Never moved, copied, deleted, or modified |
| Archives | Inspected in-memory via `zipfile`/`tarfile` — no extraction |
| knowledge.db | Opened with `sqlite3.connect("file:...?mode=ro", uri=True)` |
| File hashing | Read-only file access |
| Manifest output | Written to user-specified output path only |

## Testing

Run the full test suite:

```bash
cd G:\Games-dev\AutonomousPipeline
.\.venv\Scripts\python.exe -m pytest tests\test_asset_intake -v
```

**Test coverage** (114 tests at the 2026-12-10 checkpoint; 115 passed, 2 skipped):
- Scanner: basic, max size, nonexistent, empty, symlinks, metadata, archive detection, filters, permissions, max-files truncation, walk-error reporting
- Hashing: SHA-256 basic, consistency, different files, duplicates, empty, nonexistent, partial, tiered, verification, batch
- Duplicates: no duplicates, duplicates, group properties, status, hash errors, empty, convenience, progress
- Archive scanner: ZIP/TAR basic, entry details, path traversal (../, absolute, drive letters), duplicate names, executable extensions, corrupt, nonexistent, max entries, cumulative uncompressed-size cap, per-entry compression-ratio cap, TAR symlink/hardlink detection, unsupported formats
- Classifier: supported extensions, subcategories, unsupported, archives, case insensitive, compound extensions
- CLI: scan command, nonexistent source, not a directory, knowledge DB, options, run_intake function, cross-library check
- Edge cases: corrupt archives, permission errors (skipped on Windows), long filenames (skipped), special chars, hidden files, zero-byte, nested archives, unknown extensions, nonexistent root
- Integration: full pipeline with ZIP, suspicious ZIP, Unicode filenames, cross-library duplicates, intra-batch duplicates, unsupported extensions, read-only compliance (source, DB), manifest reload, cancelled scan, empty directory, large archive limit
- Manifest: asset creation, to_dict, summary, creation, JSON, save/load, from_dict, builder summary, categories, status assignment

## Dependencies

- Python 3.11+
- Standard library only (hashlib, zipfile, tarfile, sqlite3, pathlib, dataclasses, etc.)
- Reuses `FileOrganizer` modules from `Assets/FileOrganizer/fileorganizer/`:
  - `fast_hash.py` — tiered hashing
  - `safe_archive.py` — path traversal guards
  - `duplicates.py` — dedup patterns
  - `categories.py` — extension classification
  - `path_safety.py` — path validation

## Configuration

No separate config file. Uses `AutonomousPipeline/config.json` for:
- `knowledge_db` path (for cross-library checks)
- `assets_root` (reference only)

CLI options override defaults:
- `--max-file-size` (bytes)
- `--follow-symlinks`
- `--max-archive-entries`
- `--max-total-archive-size`
- `--max-files`
- `--knowledge-db`
- `--verbose`

## Safety checkpoint ? 2026-12-10

- Scanner enforces `max_files` and explicitly records truncation and filesystem traversal errors.
- Archive inspection enforces cumulative uncompressed size and per-entry/aggregate ZIP compression-ratio limits. TAR headers are iterated incrementally; TAR symbolic/hard links are marked suspicious.
- Unsupported or failed archive inspection is retained as `SUSPICIOUS` with the inspection error, never silently promoted to `READY_FOR_REVIEW`.
- The full Asset Intake suite at this checkpoint: 115 passed, 2 skipped (including the CLI max-files regression test).
- Still isolated: no Gallery integration and no canonical DB writes.

## Limitations

- No nested archive extraction (archives within archives not inspected)
- Windows: Unix-style permission tests skipped
- Filesystem-dependent: very long filenames may be skipped
- Cross-library duplicate check requires `knowledge.db` with `assets` table containing hash column (`sha256`, `hash`, `content_hash`, `file_hash`, or `blake3`)

## Future Enhancements

- Blake3 support via `fast_hash.py`
- Parallel hashing for large batches
- Incremental scanning (resume from manifest)
- More archive formats (RAR, 7z via external tools)
- Custom classification rules
- Manifest diff/compare between runs