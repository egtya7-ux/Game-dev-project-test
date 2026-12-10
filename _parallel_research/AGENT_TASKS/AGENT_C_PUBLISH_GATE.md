# Agent C — Publish Gate / Asset Review Integration
Assigned worktree: G:\Games-dev\.kilo\worktrees\warm-fontina
Task ID: PUBLISH-C-001 | Priority: P0

## Objective
Turn G:\Games-dev\_parallel_research\publish_gate_prototype into an integration-ready publish gate for existing Asset Intake/review. Do not modify main or prototype source directory.

## Scope
- Inspect prototype, license/dependencies, and current Asset Intake/review.
- Map validators to existing asset contracts, provenance, review decisions and quarantine.
- Implement thin adapter in THIS assigned worktree; reuse existing DB/contracts; no new DB.
- Require explicit human approval before promotion/publish; validators may block/flag but never auto-approve.
- Reports need stable asset identity, validator IDs, evidence, timestamps and actionable failures.
- Test pass/fail/warn, missing metadata, unsafe paths, human approval and idempotent reruns.

## Exclusions
No main/prototype source edits, no knowledge.db/assets changes, no commit/push/reset/clean/stash.

## Deliverables
- STATUS.md and PUBLISH_GATE_INTEGRATION_REVIEW.md.
- Adapter/code/tests in assigned worktree.
- License/dependency analysis and sample report with reproducible test output.

## Acceptance
Gate validates an intake candidate and produces auditable review evidence; no asset is published without human approval.
