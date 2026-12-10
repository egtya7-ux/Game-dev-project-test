"""Command-line interface for asset intake."""

import argparse
import sys
from pathlib import Path
from typing import Optional

from .scanner import scan_directory, ScanResult, ScannedFile
from .hashing import hash_file_sha256, compute_hashes_for_files, HashResult
from .duplicates import BatchDuplicateDetector, DuplicateDetectionResult
from .archive_scanner import inspect_archive, ArchiveInspectionResult
from .classifier import FileClassifier, ClassificationResult
from .manifest import Manifest, ManifestBuilder, AssetStatus, create_manifest_from_scan


def run_intake(
    source_dir: Path,
    output_path: Path,
    knowledge_db: Optional[Path] = None,
    max_file_size: Optional[int] = None,
    follow_symlinks: bool = False,
    max_archive_entries: int = 10000,
    max_total_archive_size: int = 1024 * 1024 * 1024,
    max_files: Optional[int] = None,
    verbose: bool = False,
) -> Manifest:
    """Run the complete asset intake pipeline."""
    if verbose:
        print(f"Scanning: {source_dir}")

    # Step 1: Scan directory
    scan_result = scan_directory(
        root_path=source_dir,
        follow_symlinks=follow_symlinks,
        max_file_size=max_file_size,
        max_files=max_files,
    )

    if verbose:
        print(f"Found {scan_result.total_files} files ({scan_result.total_size} bytes) in {scan_result.scan_duration_ms}ms")

    # Step 2: Classify files
    classifier = FileClassifier()
    classifications = {}
    for scanned_file in scan_result.files:
        classifications[scanned_file.path] = classifier.classify(scanned_file.path)

    # Step 3: Hash files (only those without errors)
    files_to_hash = [f.path for f in scan_result.files if f.error is None]
    hashes = compute_hashes_for_files(files_to_hash)
    hash_dict = {path: result.sha256 for path, result in hashes.items() if result.success}

    # Step 4: Detect intra-batch duplicates
    detector = BatchDuplicateDetector()
    reusable_hashes = {
        path: result.sha256 if result.success else ""
        for path, result in hashes.items()
    }
    duplicate_result = detector.detect(
        files_to_hash,
        precomputed_hashes=reusable_hashes,
    )
    duplicate_statuses = {}
    for scanned_file in scan_result.files:
        duplicate_statuses[scanned_file.path] = duplicate_result.get_status_for_file(scanned_file.path)

    # Step 5: Inspect archives
    archive_contents = {}
    for scanned_file in scan_result.files:
        if scanned_file.is_archive and scanned_file.error is None:
            result = inspect_archive(scanned_file.path, max_entries=max_archive_entries, max_total_size=max_total_archive_size)
            archive_contents[scanned_file.path] = {
                "entries": [
                    {
                        "name": e.name,
                        "size": e.size,
                        "compressed_size": e.compressed_size,
                        "is_dir": e.is_dir,
                        "is_suspicious": e.is_suspicious,
                        "suspicion_reason": e.suspicion_reason,
                        "extension": e.extension,
                        "is_symlink": e.is_symlink,
                        "is_hardlink": e.is_hardlink,
                    }
                    for e in result.entries
                ],
                "error": result.error,
            }

    # Step 6: Cross-library duplicate check (if knowledge_db provided)
    cross_library_matches = {}
    cross_library_check = {"status": "not_requested"}
    if knowledge_db:
        if knowledge_db.exists():
            cross_library_diagnostics = {}
            cross_library_matches = check_cross_library_duplicates(
                hash_dict,
                knowledge_db,
                diagnostics=cross_library_diagnostics,
            )
            cross_library_check = cross_library_diagnostics
        else:
            cross_library_check = {
                "status": "database_missing",
                "warning": f"Knowledge database not found: {knowledge_db}",
            }

    # Step 7: Build manifest
    manifest = create_manifest_from_scan(
        scan_result=scan_result,
        source_root=source_dir,
        hashes=hash_dict,
        classifications=classifications,
        duplicate_statuses=duplicate_statuses,
        cross_library_matches=cross_library_matches,
        archive_contents=archive_contents,
    )

    manifest.cross_library_check = cross_library_check

    # Save manifest
    manifest.save(output_path)
    if verbose:
        print(f"Manifest saved to: {output_path}")
        print(f"Summary: {manifest.summary.ready_for_review} ready, {manifest.summary.duplicates} duplicates, "
              f"{manifest.summary.unsupported} unsupported, {manifest.summary.suspicious} suspicious, "
              f"{manifest.summary.scan_errors} errors, {manifest.summary.cross_library_duplicates} cross-library duplicates")
        if manifest.cross_library_check.get("status") not in ("complete", "not_requested"):
            print(
                "Cross-library duplicate check: "
                + str(manifest.cross_library_check.get("status"))
                + " — "
                + str(manifest.cross_library_check.get("warning", "No further details")),
                file=sys.stderr,
            )

    return manifest


def check_cross_library_duplicates(
    hash_dict: dict[Path, str],
    knowledge_db: Path,
    *,
    diagnostics: Optional[dict] = None,
) -> dict[Path, str]:
    """Check hashes using a compatible read-only schema and expose lookup diagnostics."""
    import sqlite3

    matches: dict[Path, str] = {}
    if diagnostics is not None:
        diagnostics.update({"status": "not_checked", "matches": 0})

    hash_values = {value for value in hash_dict.values() if value}
    if not hash_values:
        if diagnostics is not None:
            diagnostics.update({"status": "no_input_hashes"})
        return matches

    conn = None
    cursor = None
    try:
        db_uri = knowledge_db.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(db_uri, uri=True)
        cursor = conn.cursor()

        # Check if the database has the expected schema
        cursor.execute("""
            SELECT name FROM sqlite_master 
            WHERE type='table' AND name='assets'
        """)
        if not cursor.fetchone():
            if diagnostics is not None:
                diagnostics.update({
                    "status": "unsupported_schema",
                    "warning": "Database has no assets table.",
                })
            return matches

        # Query for matching hashes (assuming the assets table has a hash column)
        # The schema might have 'hash', 'sha256', 'content_hash', or similar
        cursor.execute("PRAGMA table_info(assets)")
        columns = [row[1] for row in cursor.fetchall()]

        hash_column = None
        for col in ['sha256', 'hash', 'content_hash', 'file_hash', 'blake3']:
            if col in columns:
                hash_column = col
                break

        if not hash_column or "asset_id" not in columns:
            if diagnostics is not None:
                diagnostics.update({
                    "status": "unsupported_schema",
                    "warning": (
                        "The assets table has no supported content-hash column "
                        "and/or asset_id field; cross-library matching was not performed."
                    ),
                })
            return matches

        # Build query with placeholders
        placeholders = ','.join(['?'] * len(hash_values))
        query = f"SELECT asset_id, {hash_column} FROM assets WHERE {hash_column} IN ({placeholders})"
        cursor.execute(query, list(hash_values))

        # Build reverse lookup: hash -> asset_id
        hash_to_asset = {row[1]: row[0] for row in cursor.fetchall()}

        # Map back to file paths
        for file_path, file_hash in hash_dict.items():
            if file_hash in hash_to_asset:
                matches[file_path] = hash_to_asset[file_hash]

        if diagnostics is not None:
            diagnostics.update({"status": "complete", "matches": len(matches)})
    except (sqlite3.Error, OSError, ValueError) as exc:
        if diagnostics is not None:
            diagnostics.update({
                "status": "error",
                "warning": f"{type(exc).__name__}: {exc}",
            })
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()

    return matches


def main(argv: Optional[list] = None) -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Asset Intake - Scan external folders and generate asset manifest",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic scan with manifest output
  python -m asset_intake scan /path/to/source --output manifest.json

  # Scan with cross-library duplicate detection
  python -m asset_intake scan /path/to/source --output manifest.json --knowledge-db /path/to/knowledge.db

  # Scan with custom options
  python -m asset_intake scan /path/to/source --output manifest.json --max-file-size 104857600 --follow-symlinks
        """,
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Scan command
    scan_parser = subparsers.add_parser("scan", help="Scan a directory and generate manifest")
    scan_parser.add_argument("source", type=Path, help="Source directory to scan")
    scan_parser.add_argument("--output", "-o", type=Path, required=True, help="Output manifest JSON path")
    scan_parser.add_argument("--knowledge-db", "-k", type=Path, help="Path to knowledge.db for cross-library duplicate detection")
    scan_parser.add_argument("--max-file-size", type=int, help="Maximum file size in bytes to process")
    scan_parser.add_argument("--follow-symlinks", action="store_true", help="Follow symbolic links")
    scan_parser.add_argument("--max-archive-entries", type=int, default=10000, help="Maximum entries to process per archive")
    scan_parser.add_argument("--max-total-archive-size", type=int, default=1024 * 1024 * 1024, help="Maximum cumulative uncompressed archive size in bytes")
    scan_parser.add_argument("--max-files", type=int, help="Maximum number of files to scan; manifest marks truncated scans")
    scan_parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")

    args = parser.parse_args(argv)

    if args.command == "scan":
        if not args.source.exists():
            print(f"Error: Source directory does not exist: {args.source}", file=sys.stderr)
            return 1
        if not args.source.is_dir():
            print(f"Error: Source is not a directory: {args.source}", file=sys.stderr)
            return 1

        try:
            run_intake(
                source_dir=args.source,
                output_path=args.output,
                knowledge_db=args.knowledge_db,
                max_file_size=args.max_file_size,
                follow_symlinks=args.follow_symlinks,
                max_archive_entries=args.max_archive_entries,
                max_total_archive_size=args.max_total_archive_size,
                max_files=args.max_files,
                verbose=args.verbose,
            )
            return 0
        except Exception as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())