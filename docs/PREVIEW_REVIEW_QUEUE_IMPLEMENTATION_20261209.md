# Preview Review Queue ? implementation report

Date: 2026-12-09

## Delivered

- Added list_preview_review_queue() and build_preview_review_item() to Assets/_Pipeline/studio_image_agent.py.
- Added GET /api/preview-review-queue with bounded current-preview audit pagination.
- Added POST /api/preview-review-decision, which appends approve/reject/defer decisions to a separate JSONL ledger after validation; it does not change canonical asset metadata.
- Added Arabic Gallery sidebar entry: ?????? ????????? ????????, and a side-by-side review modal in Assets/GALLERY.html.
- The review view presents current preview, file-validation result, suggested replacement, recommendation reason, rejected candidates, approve/reject/defer review-decision controls, and an action to open the existing manual asset editor.
- The queue uses bounded scan limits and paginates the current-preview audit (160 saved preview links per page by default). The visual assets are prioritized ahead of PBR texture records.
- A file-valid preview is not represented as visual QA PASS.

## Safety boundary

This phase is review-only. It does not modify knowledge.db, preview links, source assets, or thumbnail files. Human decisions are appended to Assets/_Pipeline/preview_review_decisions.jsonl as a separate audit ledger. Saving a user-selected edit remains a separate explicit action in the existing editor.

## Live pilot

Request: /api/preview-review-queue?limit=15&scan_limit=80&image_check_limit=24

Observed:
- 11 flagged assets scanned and returned in the initial focused pilot.
- 0 browse errors.
- 3 assets with a recommended alternative.
- 8 assets with rejected image candidates.
- 10 assets had a current preview that passed file-level validation.
- Pilot duration approximately 2.6 seconds when called directly.

The 11 returned assets comprised four rejected preview records and seven NEEDS_REAL_PREVIEW records. A separate exploratory scan checked 813 saved preview links and found 29 current links rejected by the file-level preview validator. The 40-record pilot returned 22 suggested alternatives and 30 records with rejected candidates. The 29 rejected links are not a count of confirmed promotional images; the reasons include non-preview roles and invalid image conditions. PBR texture maps are explicitly labeled as non-presentation previews, not silently treated as beauty renders. The production endpoint now audits 160 saved preview links per page and exposes next/previous paging.

## Verification

- test_studio_preview_review_queue: 8/8 passed.
- Combined preview review queue, preview contract, scan priority, and local description safety tests: 20/20 passed.
- node --check passed for both inline script blocks served by Gallery.
- Live HTTP confirmed the sidebar action and review modal are served.
- SQLite PRAGMA integrity_check: ok.
- git diff --check: no whitespace errors; Git emitted only line-ending conversion warnings.

## Next

1. Review the queued cases visually in Gallery, including the flagged records and paged current-preview audit.
2. Expand the queue in bounded batches and add pagination/continuation for truncated folder scans.
3. Add an explicit, separately audited review-decision ledger (approve/reject/defer) before considering any bulk application.
4. Keep file replacement and DB updates behind explicit user action and fresh validation.


## Visual review checkpoint ? 2026-12-10

The live queue was re-opened and six recommended current/candidate image pairs were visually inspected at reduced resolution. Decisions were recorded in the append-only `Assets/_Pipeline/preview_review_decisions.jsonl` ledger:

- **APPROVE_CANDIDATE (2):** Survival Pack Sept 2020 (`Preview.jpg`) and Bamboo V1 (`preview.jpg`). Both candidates visibly represent the named assets and are more useful than their current renders. These are review decisions only; no canonical preview was applied.
- **REJECT_CANDIDATE (3):** Lee Enfield (candidate is a UV texture atlas, not a presentation render), myShotgun (candidate is a blurred grey image with no recognizable model), and Antman (candidate is heavily blurred).
- **DEFER (1):** arcadeslowpoly. The candidate depicts an arcade cabinet, but is stored under `ArcadesTexture`; its role as a presentation preview versus a texture is ambiguous and needs source-role confirmation. A corrected follow-up DEFER event supersedes an earlier event with a malformed relative path; the ledger remains append-only.

A live approval attempt exposed a defect in the decision handler: its SQL lookup selected only `asset_id` while the validator accessed `track`. The query now selects both fields. The review-queue regression suite passed 8/8 after adding an assertion that the query includes `track`. Two candidate approvals then returned `ok: true`.

Safety verification: all decisions are stored in the separate ledger only. `preview_rel`, source image files, and `knowledge.db` were not changed. The SHA-256 of `knowledge.db` remained `5f401e77630d1bdeccd64dc78bf49900b8249ec16cc4ffdd10f434be59f979e9` before and after these review decisions. Live queue remained available with 0 browse errors; the first page returned 15 records and the current-preview audit checked 160 saved preview links, finding 4 blank current previews.


## Control Center status latency checkpoint ? 2026-12-10

The first live end-to-end run showed `/api/status` could exceed the 5-second acceptance timeout because `get_full_status()` launched a separate PowerShell/CIM process query for each monitored service. Added `_find_service_pids_snapshot()` to retrieve the process list once and match service patterns in memory. The new regression test verifies one CIM call; `test_control_center_job_context.py` passed 3/3. Live `/api/status` returned in 4.8 seconds, and the final full repository test suite passed with the Gallery, Control Center, and CPU-only txtai service running.


## CPU txtai startup reliability ? 2026-12-10

A startup probe showed `_proc_running()` could match its own PowerShell query because the target substring was embedded in that PowerShell command line. It now excludes `powershell.exe` and `pwsh.exe` from process matches. The CPU txtai model took approximately 25 seconds to load, so its readiness wait was increased from 20 to 35 seconds. Regression coverage was added to `test_startup_readiness.py`; startup-readiness and Control Center context tests passed 8/8. The service manager subsequently reported `already_running=True, ready=True` for port 8789.
