# Project status and next steps

Updated: 2026-12-10

## Done

### Gallery preview review
- The review queue is now part of the source template in Assets/_Pipeline/layer3_build_studio_gallery.py, not only a generated edit to Assets/GALLERY.html. A forced rebuild retained the new menu item and modal.
- The Arabic review menu and review modal are generated from the builder source.
- The modal compares current and suggested previews side-by-side and exposes approve/reject/defer decision controls.
- Decisions are recorded in a separate JSONL ledger. They do not update canonical preview links, asset files, or knowledge.db.
- GET /api/preview-review-queue and POST /api/preview-review-decision respond on the live Gallery server.
- Live queue smoke check: 11 items returned; 3 recommendations and 8 records with rejected candidates in the tested page.
- The generated HTTP page has zero U+FFFD replacement characters after output sanitization. This sanitizes generated display data only; it does not modify database records.
- On 2026-12-10, visually inspected all six recommended candidate pairs in the live review queue: 2 candidates approved for future use, 3 rejected as unsuitable, and 1 deferred because its role as a preview versus texture is ambiguous.
- Decisions are append-only in `preview_review_decisions.jsonl`; they do not apply previews or modify `preview_rel`, source assets, or `knowledge.db`. One DEFER event with a malformed relative path was superseded by a corrected append-only DEFER event; the latest entry has the correct path.
- Fixed a live approval-endpoint defect: the decision lookup now selects `track`, which the validator requires. Added a regression assertion; review-queue tests: 8/8 passed.
- Preview review, preview contract, scan priority, and local description safety tests: 20/20 passed.
- Gallery JavaScript syntax check: passed.
- knowledge.db PRAGMA integrity_check: ok.

### Asset Intake safety remediation (isolated; awaiting final acceptance)
- Added configurable `max_files` scanner/CLI bound and explicit `scan_truncated` / `scan_max_files` plus scan-error diagnostics in the manifest.
- Filesystem walk errors are no longer silently discarded.
- Enforced cumulative archive uncompressed-size cap and per-entry/aggregate ZIP compression-ratio caps.
- TAR members are processed incrementally; symbolic and hard links are marked suspicious.
- Unsupported/failed archive inspection propagates an explicit error and is never reported as `READY_FOR_REVIEW`.
- Added regression tests for scanner truncation/errors, archive size and compression limits, TAR links, unsupported formats, manifest propagation, and CLI configuration.
- Asset Intake suite: 115 passed, 2 skipped; package compileall passed.
- Full repository suite with Gallery (8765), Control Center (8787), and CPU-only txtai (8789) services live: **487 passed, 3 skipped**, 9 warnings, 12 subtests passed.
- The live hybrid search check now reports `fts5`, `txtai`, and `scene_bm25`. The txtai service is CPU-only (`CUDA_VISIBLE_DEVICES` empty); no GPU service was started.
- Control Center status initially took about 10.2 seconds because it launched a separate PowerShell/CIM process query for each monitored service. Replaced this with one process snapshot query; `/api/status` now returns in about 4.5?4.8 seconds, and its regression test passes.
- Fixed a service-manager false positive where its own PowerShell process matched the requested service command line. The CPU txtai startup readiness window is now 35 seconds to accommodate the observed ~25-second model cold start; the service manager confirms `ready=True` once loaded.
- Read-only `knowledge.db` integrity check: `ok`; its SHA-256 remained unchanged during review decisions. `git diff --check` passed with only line-ending conversion warnings.
- No Asset Intake-to-Gallery integration, source-asset modification, or `knowledge.db` writes.

## Partial / not yet accepted

### Gallery visual integrity
- Persistent UI source integration is corrected and the live HTTP page contains the Arabic review link and modal.
- The queue is functional at the API and syntax level.
- A human visual pass on all recommended image pairs has not yet been completed. Do not automatically apply recommendations.
- The main gallery's semantic promotional-image detection is not considered closed; filename and file-level validation alone cannot prove that an image depicts the correct asset.

### Asset Intake
- Safety remediation and isolated acceptance checks are complete: 115 passed, 2 skipped; full repository suite is green. A bounded CLI smoke test confirmed truncation metadata, unchanged source-file hashes, and unchanged `knowledge.db` hash.
- Python zipfile parses the central directory before entry iteration; TAR metadata is iterated incrementally.
- Keep the module isolated; do not connect its output to Gallery or canonical DB writes without a separately reviewed integration contract.

## Blocked
- Do not bulk-update preview_rel or other canonical asset metadata.
- Do not connect Asset Intake to the Gallery write path yet.
- Do not infer that score 5/5 means QA-certified.
- No production Blender batch is claimed by this status.
- No commit or push performed.

## Next
1. Expand visual review to the remaining flagged records and continue paged current-preview auditing.
2. Improve semantic matching and candidate-role detection so texture maps are not proposed as beauty previews.
3. Design a dry-run-only Asset Intake integration contract with FileOrganizer; keep canonical DB writes out of scope until separately approved.
4. Re-run the Gallery build and live HTTP checks after any builder-template changes.
