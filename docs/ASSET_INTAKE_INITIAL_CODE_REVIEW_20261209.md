# Asset Intake ? code review and acceptance decision

Date: 2026-12-09
Scope: independent review of the completed first implementation under AutonomousPipeline/asset_intake. No Asset Intake source files were changed during this review.

## Decision

**Not accepted for integration yet.** The implementation is well separated and the supplied tests pass, but several archive/resource-safety and error-reporting gaps remain. Keep it isolated and read-only until the required corrections and regression tests are complete.

## Positive findings

- The module is separated into scanner, hashing, duplicate detection, archive inspection, classification, manifest, and CLI modules.
- Cross-library SQLite access uses URI mode=ro.
- The archive inspector does not extract archive contents.
- Project virtual environment has pytest 9.2.0.
- Full supplied suite: python -m pytest tests/test_asset_intake -q ? **103 passed, 2 skipped**.
- CLI smoke test on a temporary source folder produced a manifest, detected one intra-batch SHA-256 duplicate, marked a ZIP containing ../ traversal as suspicious, and confirmed source files were unchanged.
- Python compileall succeeded for the package.

## Required corrections before acceptance

1. ArchiveInspector.max_total_size is stored but never enforced. Apply a hard cumulative uncompressed-size limit while reading ZIP/TAR metadata; stop inspection deterministically and retain an explicit limit error.
2. Add ZIP compression-ratio limits (per-entry and aggregate) and tests for highly compressed entries. Avoid opening/extracting entry payloads merely to inspect them.
3. Add a configurable max_files bound to the scanner and CLI. Report truncation explicitly in ScanResult/Manifest; never silently imply the scan was complete.
4. AssetScanner._walk_error currently uses pass, silently discarding traversal errors. Record path and error in ScanResult.errors.
5. TAR symbolic-link and hard-link entries are not represented or marked suspicious. Explicitly classify link entries and add tests.
6. manifest.py maps archive inspection failures other than the max-entry message to READY_FOR_REVIEW. Unsupported or failed archive inspection must not appear as a successfully inspected/ready archive. Preserve the inspection error in the manifest and use an explicit safe status.
7. ZIP/TAR entry limits should be enforced before materializing an unbounded entry list. TAR currently calls getmembers() before checking max_entries; change to bounded streaming iteration.
8. Add regression tests for every correction above, including ZIP bomb metadata, cumulative-size limit, TAR links, walk errors, file-count truncation, unsupported RAR/7z, and manifest error propagation.

## Verification performed

- Full supplied pytest suite: 103 passed, 2 skipped.
- compileall: passed.
- Temporary CLI smoke test: manifest created; 3 files represented; one duplicate and one suspicious archive detected.
- Source file hashes before and after the smoke test: identical.
- ZIP traversal entry surfaced as suspicious.
- No production assets were scanned or changed.
- The suite is pytest-based; use the project's .venv Scripts python.exe -m pytest command from G:\Games-dev\AutonomousPipeline. A prior unittest discovery attempt was not applicable because these tests use pytest fixtures.

## Acceptance gate

Do not connect Asset Intake to Gallery or the canonical DB write path until all required corrections are implemented, the complete suite passes, and the source-preservation/DB-read-only smoke tests are repeated.


## Follow-up remediation checkpoint ? 2026-12-10

The first review's implementation gaps were addressed in the isolated Asset Intake module:
- Added `max_files` to scanner and CLI, with explicit `scan_truncated` / `scan_max_files` manifest metadata.
- Filesystem traversal errors are recorded with their path and message.
- Enforced cumulative uncompressed archive size and per-entry/aggregate ZIP compression-ratio limits.
- TAR iteration no longer calls `getmembers()`; symbolic and hard links are explicitly suspicious.
- Unsupported/failed archive inspection propagates its error and cannot be marked `READY_FOR_REVIEW`.
- Regression tests added for file-count caps, traversal errors, ZIP size/ratio limits, TAR links, unsupported formats, and manifest propagation.

Verification at the checkpoint before the final CLI regression test: `pytest tests\test_asset_intake -q` ? 115 passed, 2 skipped. Re-run the suite after the final CLI test before treating this as accepted. ZIP central-directory parsing is performed by Python's `zipfile` implementation before entry iteration; the entry loop itself is bounded, while TAR member processing is streamed.

The module remains isolated; no Asset Intake-to-Gallery integration, production asset writes, or knowledge.db writes were performed.
