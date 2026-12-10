# Batch Studio Factory ? Operational Review (2026-12-09)

## Scope
Review and hardening of the existing Batch Studio Factory workflow. No Blender batch was launched and no library assets were processed in this review.

## Confirmed issues addressed
- `repair-all` ordered by `preview_rel` but did not select that column into each row; the query now returns it so the priority expression and downstream row contract agree.
- Existing `needs_hunyuan_paint_queue.json` entries were overwritten on every run. Pending entries are now merged by `asset_id`, retained until a downstream worker acknowledges them, and written via a temporary file plus replace. An unreadable existing queue is left byte-for-byte untouched and surfaced as a queue write error.
- Batch outcomes previously defaulted to success even when the structured summary contained failed items. The factory now supplies a `result_is_success` classifier to Resource Orchestrator, so failed assets or queue persistence errors produce a partial/failed orchestration outcome and telemetry.
- One per-asset exception previously aborted the rest of a batch. `_run_batch_loop` now records the failing asset and continues with remaining items; commit failures are separately counted.
- CLI `--limit` now rejects values outside 1..5000, preventing zero/negative SQLite limits from accidentally becoming unbounded.

## PBR / Vision / license policy
- Existing execution-context construction is preserved: PBR Art Director remains explicitly optional and routed to Ollama `/api/generate`; Vision QA is recorded as a required model only for modes that actually run it. `repair-all` explicitly records Vision QA inactive and `PREPARE_ONLY_NEEDS_REAL_PREVIEW`.
- The Resource Orchestrator profile remains fail-closed for commercial execution because the configured optional PBR model / selected local model terms are not registered as commercially cleared. `--allow-non-commercial` remains an explicit non-commercial R&D opt-in; this review did not relax licensing.

## Verification
- Batch Studio Factory safety suite: 10 tests passed.
- Visual QA orchestration, Resource Orchestrator phase-9 and telemetry, and provider-aware model runtime suites: combined selection 58 tests passed.
- Python compilation and `git diff --check` passed.
- No Blender jobs launched; no assets or SQLite records modified.
