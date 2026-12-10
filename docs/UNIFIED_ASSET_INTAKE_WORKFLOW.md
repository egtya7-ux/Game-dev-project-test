# Unified Asset Intake & Review Workflow

**Status:** Implemented as a local API/service layer; no production asset import is enabled.

## Purpose

Connect the existing asset_intake scanner to the existing Studio Control Center without creating a competing asset database. The manifest remains the scan snapshot; review decisions are stored as append-only sidecar events.

## Data flow

External source directory
â†’ asset_intake scanner / classifier / hashing / archive inspection
â†’ JSON manifest (review workspace)
â†’ Control Center review API
â†’ append-only review_decisions.jsonl
â†’ FileOrganizer dry-run plan
â†’ [separate future approval gate]
â†’ existing central asset identity / knowledge.db

## Control Center API

All routes are served locally by Control Center (port 8787).

| Method | Route | Purpose |
|---|---|---|
| POST | /api/intake/scan | Scan an explicitly supplied source directory and create a manifest (max 50,000 files) |
| GET | /api/intake/manifests | List manifests and pending/approved/rejected/deferred counts |
| GET | /api/intake/review?manifest=batch.json | Return the review queue; optional status and limit filters |
| POST | /api/intake/review/decision | Append approve, reject, or defer for an asset key |
| POST | /api/intake/review/fileorganizer-dry-run | Build a non-executing plan for approved READY_FOR_REVIEW assets |

### Review decision body

    {
      "manifest": "batch.json",
      "asset_key": "<asset_key returned by GET /api/intake/review>",
      "decision": "approve",
      "reason": "Reviewed and accepted for staging"
    }

The scan endpoint requires an explicit existing source_dir, does not follow symlinks, and writes only the manifest into the review workspace. A review key is derived from the relative path and SHA-256. Each event is bound to the exact manifest SHA-256. If the manifest changes, old decisions do not silently carry forward.

## Storage

- Manifests: Assets/_Pipeline/asset_intake_workflow/manifests/
- Decision audit: Assets/_Pipeline/asset_intake_workflow/review_decisions.jsonl
- No review data is written into knowledge.db.
- No source file, preview, or canonical library asset is moved, copied, deleted, or overwritten.

## Safety and behavior

- Only manifest JSON files inside the configured manifest directory can be reviewed through the API.
- Invalid decisions, foreign asset keys, malformed manifests, and corrupt decision logs are rejected.
- Approval means approved for a later staging/import step, not imported into the library.
- The FileOrganizer endpoint is a dry run only. It does not execute moves/copies or DB writes.
- DUPLICATE, CROSS_LIBRARY_DUPLICATE, UNSUPPORTED, SUSPICIOUS, and SCAN_ERROR records remain visible for review, but only approved READY_FOR_REVIEW records enter the current dry-run plan.
- Cross-library hash checks remain diagnostic: the current canonical assets table has no content-hash column, so the workflow must not claim cross-library hash matching is complete.

## Verification

- New workflow and HTTP API tests cover explicit-source scanning, manifest scoping, stable asset keys, append-only decisions, changed-manifest invalidation, and dry-run-only planning.
- Asset Intake + workflow + Control Center API tests: 128 passed, 2 skipped.
- Full project suite: 500 passed, 3 skipped, 9 warnings, 12 subtests passed.
- Python compilation and git diff --check passed (line-ending conversion warnings only).

## Not yet implemented

1. A visible review panel in the Control Center HTML dashboard.
2. Actual FileOrganizer staging execution behind a second, explicit approval gate.
3. Canonical DB registration, identity reconciliation, and import transaction/rollback design.
4. A verified OpenAssetIO manager/host integration.

These are deliberate gates, not silently assumed capabilities.
