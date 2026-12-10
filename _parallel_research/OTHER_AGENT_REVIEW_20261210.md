# Review of Completed Parallel Agent Work
**Review date:** 2026-12-10  
**Project:** `G:\Games-dev\AutonomousPipeline`  
**Reviewed scope:** current Git working tree, delivered architecture/research/roadmap/status documents, new Asset Intake module, shared job-context contract, targeted tests, full test suite, compliance gate and supervisor smoke test.

## 1. Executive result

The completed agent delivered substantial work and the current codebase passes the full test suite from the correct repository parent directory.

- Full pytest suite: **487 passed, 3 skipped, 9 warnings, 12 subtests passed** (37.34 s).
- Asset Intake tests: **115 passed, 2 skipped** (2.14 s).
- New contract/job/review/asset-audit/routing tests: **51 passed** (0.70 s).
- `git diff --check`: exit 0; only Git line-ending conversion warnings.
- Compliance gate: passed when invoked as a module (`python -m tools.compliance_gate`).
- Supervisor: `status=OK`, `gallery=True`, `inbox=1`, exit 0. Ollama was not running/available during this check (`ollama=False`), but LLM was intentionally disabled.
- The initial full-suite invocation from inside the repository failed collection for one test because `AutonomousPipeline` was not importable from that working directory. Re-running from `G:\Games-dev` with the repository's venv passed. Use the parent-directory invocation documented below.

**Overall assessment:** strong, useful implementation batch; not yet ready for blind integration/publishing. The Asset Intake work is currently a manifest-generation utility, not a complete intake-to-approval-to-publish integration. Several audit/research statements need factual correction, and a handful of code-level edge cases should be fixed before connecting it to real libraries.

## 2. What was actually delivered

### New source modules
- `asset_intake/`: scanner, archive inspector, classifier, SHA-256 hashing, duplicate detection, manifest builder and CLI.
- `tools/asset_dependency_mapper.py`
- `tools/asset_format_health.py`
- `tools/asset_relation_review.py`
- `tools/asset_unity_dependency_audit.py`
- `tools/description_provenance.py`
- `tools/routing_policy.py`
- `tools/studio_contracts.py`

### Existing areas changed
- Asset Gallery generation, server and image-agent logic.
- Control Center, dashboard, Hybrid Gateway and AI router.
- Batch factory, mesh optimizer, resource orchestrator, semantic classifier and job runner.
- Startup readiness, tests, requirements and project indexes.

### New tests
Asset Intake has broad unit and integration coverage. Additional tests cover route policy/HTTP error handling, asset relations/dependencies/format health, provenance, preview contracts/review queue and job-context normalization.

## 3. Findings requiring correction or follow-up

### High — Asset Intake cross-library duplicate detection is a silent no-op on the current central DB

The new `check_cross_library_duplicates()` searches the `assets` table for a file-hash column among `sha256`, `hash`, `content_hash`, `file_hash`, and `blake3`. A read-only inspection of the actual `knowledge.db` `assets` schema found no such column. The helper then returns an empty match set without surfacing why. Therefore the current implementation cannot detect cross-library duplicates against the live central database and can silently report false negatives.

**Required:** expose a clear `unsupported_schema/no_hash_index` diagnostic in the manifest/CLI; do not imply the check ran successfully. A later implementation can build a safe read-only hash index from canonical file paths or add a separately approved schema migration. Do not alter `knowledge.db` as part of this fix.

### High — Symlink-following mode needs a boundary and cycle policy

The CLI exposes `--follow-symlinks`; when enabled, `os.walk(..., followlinks=True)` follows directory links, but the scanner does not maintain a visited-directory identity set or verify every resolved target remains under the selected root. A link can lead outside the requested source tree, and cyclic directory links can cause repeated/infinite traversal.

**Required:** either remove/disable following links for the first production version, or implement resolved-root containment plus cycle detection and tests for external links and loops.

### Medium — Duplicate hashing performs redundant full-file I/O

`run_intake()` computes SHA-256 values in Step 3, then `BatchDuplicateDetector.detect(files_to_hash)` reads and hashes the same files again in Step 4. This doubles hashing I/O for large asset collections.

**Required:** let duplicate detection consume the already computed hash results, while preserving the public helper API for callers that do not have hashes.

### Medium — Scanner traverses the directory tree twice

`AssetScanner.scan()` performs a first walk to count files/progress, then a second walk to process them. When `max_files=None`, it enumerates the entire tree twice. For large external libraries this adds unnecessary latency and metadata I/O.

**Required:** use one-pass progress reporting where total is unknown, or make the pre-count optional; do not trade a progress-bar total for a full extra traversal by default.

### Medium — Standalone `.gz` classification can raise IndexError

In `FileClassifier.classify()`, the `.gz` compound-extension branch reads `file_path.suffixes[-2]` without checking that at least two suffixes exist. A standalone `something.gz` can raise `IndexError` and abort the intake run. The companion `is_supported_extension()` already guards the length.

**Required:** add the same length guard and a regression test for plain `.gz`, alongside `.tar.gz`.

### Medium — TAR compression-ratio accounting is not real

The TAR inspector sets `compressed_size=member.size`, so per-entry and aggregate compression-ratio checks do not measure the compressed bytes consumed by a `.tar.gz` stream. This is metadata-only inspection (no extraction), so it is not equivalent to an extraction vulnerability, but the current safety claim overstates the protection.

**Required:** either compute meaningful stream-level accounting, or label TAR.GZ compression ratio as unavailable and rely on entry-count/uncompressed-size bounds. Never claim the current ratio check protects TAR.GZ against compression bombs.

### Medium — Archive extension support and archive parser support differ

The scanner/classifier recognizes `.rar` and `.7z` as archive types, while `ArchiveInspector.SUPPORTED_FORMATS` only implements ZIP/TAR/TAR.GZ/TGZ. These formats are consequently classified as archive inputs but inspection returns unsupported and the manifest marks them suspicious. This is safe but should be explicit in CLI/docs and not described as RAR/7z inspection support.

### Low — Error reporting for optional central DB lookup is too broad

`check_cross_library_duplicates()` catches every exception and returns an empty result. This hides path/permission/schema/corruption errors as if no duplicates existed. Return a diagnostic state or warning instead.

## 4. Documentation accuracy corrections

The delivered `MASTER_ARCHITECTURE_AUDIT.md` currently contains claims that do not match the inspected code:

- It describes Asset Intake files named `archives.py`, `hasher.py`, `categories.py`, and `pipeline.py`; the actual files are `archive_scanner.py`, `hashing.py`, `classifier.py`, and `cli.py`.
- It claims Asset Intake has a `--commit` option and DB upsert path; the inspected CLI has no `--commit` option and does not write to `knowledge.db`.
- It describes 105 tests (103 pass, 2 skipped); the current folder has 115 passing and 2 skipped.
- It says the full suite has 487 passing with one pre-existing failure; the fresh full pytest run from the correct parent directory is 487 passed, 3 skipped, 9 warnings, 12 subtests passed.
- It calls the platform globally “production-ready” despite explicitly listing unimplemented cross-engine publishing, OpenAssetIO and agent-DAG gaps. Prefer “mature local pipeline with capability-specific production gates”.

The delivered `INTEGRATION_STATUS.md` says “No Code Changes Yet” while the same delivery adds modules and modifies multiple production files. Its status header and table should distinguish: already present before this batch, implemented in this batch, reference-only, planned, and not verified.

## 5. Open-source research corrections (verified against current public sources)

- **Modelibr is not Apache-2.0 and is not a Godot/GDScript desktop application.** Its current GitHub README declares **Business Source License 1.1** and describes a self-hosted web application with WebApi, PostgreSQL, browser UI, asset processor and native installers. Do not copy or redistribute code under an assumed permissive license. Re-evaluate the exact BSL terms and the intended commercial use before any code reuse. Current source: https://github.com/Papyszoo/Modelibr
- **FFloriani/assethub** is an MIT-licensed TypeScript MCP server with Node >=22.13, currently described as experimental (0.1.0); site connectors can break as providers change. Treat as an isolated, credential-scoped connector PoC, not a production dependency. Its tool names/parameters are Portuguese and Sketchfab downloads require a token. Sources: https://github.com/FFloriani/assethub and its current README.
- **joshbarros/open-game-forge** is MIT-licensed but its GitHub listing shows one star and two commits. Its own README says model weights, third-party nodes and generated assets may have separate terms, and several quality/consistency gaps remain. Treat as a workflow experiment; inspect and adapt individual workflows, do not import it as a trusted production pipeline.
- **OpenAssetIO** is an interoperability API, not a ready-made asset manager or automatic adapter for every DCC/engine. A Manager must implement the ManagerInterface/Manager plugin contract; official documentation emphasizes batch-first and thread-safe behavior and provides a Manager test harness. A host must itself integrate OpenAssetIO (or have a suitable plugin). Do not claim Blender/Unity/Houdini/Unreal will automatically browse this library without verifying each host integration. Sources: https://docs.openassetio.org/OpenAssetIO/notes_for_managers.html and https://docs.openassetio.org/OpenAssetIO/classopenassetio_1_1v1_1_1manager_api_1_1_manager_interface.html
- **OpenAIGamesDesigner** is a broad game-preproduction toolkit with sixteen skill directories and many tools/workflows, not just a small YAML skill format. Evaluate a narrow, license-reviewed capability slice before adopting its runtime or file conventions.

## 6. Architecture interpretation

The new Asset Intake should remain a front door that creates an evidence-rich manifest. It should not become a second source of truth. The intended future flow is:

`external folder/archive → bounded scan → hashes/classification/duplicate evidence → manifest → human review → existing FileOrganizer/Asset Intake adapter → existing canonical DB service (approved transaction only) → audit trail`

Before any canonical write, map manifest fields to the actual central asset identity and existing DB service. The current prototype does not implement that last-mile integration.

The new `tools/studio_contracts.py` is a useful compatibility envelope for carrying asset identity/correlation and job state across Gallery and Control Center. It is a plain-dictionary normalizer, not the Pydantic contract layer claimed in parts of the architecture audit. Preserve compatibility with existing job records and avoid creating a second authoritative asset model.

OpenAssetIO should be a later interoperability adapter over the platform's existing asset identity and service APIs, not a new database or a direct file-writing path.

## 7. Verified commands

Run from `G:\Games-dev` (the parent of `AutonomousPipeline`):

    .\AutonomousPipeline\.venv\Scripts\python.exe -m pytest .\AutonomousPipeline\tests -q

Run targeted Asset Intake tests:

    Set-Location 'G:\Games-dev\AutonomousPipeline'
    .\.venv\Scripts\python.exe -m pytest tests\test_asset_intake -q

Run compliance gate and supervisor:

    Set-Location 'G:\Games-dev\AutonomousPipeline'
    .\.venv\Scripts\python.exe -m tools.compliance_gate
    .\.venv\Scripts\python.exe .\supervisor.py --once --no-llm

## 8. Git and data safety

- Current branch: `main`, ahead of `origin/main` by 2 commits before any new commit.
- Working tree contains 19 modified tracked files and many untracked files, including new modules, tests, docs, backups, logs and the separate `_parallel_research` workbench.
- No commit, reset, checkout, stash, clean, push, or rebase was performed during this review.
- `knowledge.db` was inspected read-only for its schema; no database content was changed.
- No canonical asset files or previews were modified by this review.
- Existing service readiness was checked via supervisor; no services were stopped or restarted.
- The separate `G:\Games-dev\_parallel_research` prototype remains outside the main project and has not been merged.

## 9. Recommended next batch (ordered)

1. Fix Asset Intake correctness and efficiency: `.gz` classification, hash reuse, one-pass scan, symlink containment/cycle handling.
2. Make cross-library duplicate detection honest: explicit unsupported schema diagnostic until a safe read-only hash index is designed.
3. Correct TAR.GZ safety claims and clarify RAR/7z unsupported parser status.
4. Correct the four master deliverables to reflect actual code, tests, licenses and integration status.
5. Add an Asset Intake review UI/Control Center entry only after the manifest contract and approval states are stable.
6. Prototype OpenAssetIO resolution-only manager against a fixture and official harness; no publish capability in v0.
7. Evaluate AssetHub MCP in a sandbox with no auto-download and explicit license/cost confirmation.
8. Defer Modelibr code reuse pending BSL review; compare features, not assumed Apache code compatibility.

**Conclusion:** keep the completed work. Do not merge the Pyblish prototype or any external app wholesale. The strongest immediate value is hardening the new read-only Asset Intake, making its claims honest, and then connecting it to the existing platform through a human-approved adapter.

## 10. Post-review hardening applied in this session

The following narrow fixes were applied after the initial review, with no DB or canonical asset writes:

- `FileClassifier.classify()` now safely handles a standalone `.gz` file; a regression test covers it.
- The default AssetScanner path now performs a single filesystem traversal instead of pre-counting and then walking again. A progress total of `0` explicitly means unknown; capped scans still pre-count only as far as needed.
- Symlink-following mode now rejects file targets outside the selected root, prunes external directory links, and tracks resolved directories to prevent cycles. Added tests for an external file symlink and a directory loop (platform skips remain possible).
- Duplicate detection can consume precomputed SHA-256 values. `run_intake()` now reuses Step 3 hashes rather than hashing every file again.
- Cross-library duplicate lookup now returns explicit diagnostics (`complete`, `unsupported_schema`, `database_missing`, `no_input_hashes`, or `error`) and stores the status in the manifest. It no longer silently treats an unsupported DB schema as a successful zero-match scan. A live read-only probe against the actual `knowledge.db` returned `unsupported_schema`, as expected because the current `assets` table has no content-hash column.
- Added regression tests for schema-mismatch reporting and manifest round-trip persistence.

Fresh Asset Intake suite after these fixes: **120 passed, 2 skipped**. The full repository suite is being rerun after these post-review changes; the earlier completed full-suite baseline remains **487 passed, 3 skipped** before the added regression tests.

### Final post-hardening verification

- Asset Intake: **120 passed, 2 skipped**.
- Full repository pytest suite from `G:\Games-dev`: **492 passed, 3 skipped, 9 warnings, 12 subtests passed** (32.17 s).
- `git diff --check`: exit 0 (line-ending conversion warnings only).
- `python -m tools.compliance_gate`: exit 0.
- `supervisor.py --once --no-llm`: `status=OK`, `gallery=True`, `inbox=1`, clean exit 0. Ollama remained unavailable during this run, and LLM use was intentionally disabled.
- Current Git state remains `main`, ahead of `origin/main` by 2; 19 tracked files modified and 49 untracked paths reported. No commit/push/reset/stash/clean was performed.
