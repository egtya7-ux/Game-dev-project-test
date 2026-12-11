# Games-dev — Master Control & Continuity
Last updated: 2026-12-10
Owner: ChatGPT — project coordinator / integration lead
Repository root: G:\Games-dev
Primary project: G:\Games-dev\AutonomousPipeline
Canonical database: G:\Games-dev\Assets\_Pipeline\knowledge.db

## Mission
Deliver one coherent AI Game Development Studio, not a collection of disconnected tools. The coordinator owns architecture, task assignment, cross-agent review, integration decisions, regression validation, and continuity between chats. Delegate bounded research/review/implementation to available agents; collect their artifacts; reconcile; integrate into main. Do not ask the user to restate context already recorded here.

## Operating rules
1. At the start of every session, read this file, NEXT_SESSION.md, BRANCH_REGISTER.md, and each agent's current task/status file before exploring code.
2. Do not re-run broad discovery unless the recorded state is stale or contradicted by evidence.
3. Before adding a capability, search existing repository code, worktrees, vendor projects, and prior research. Reuse/adapt first.
4. Agents work only in their assigned worktree and assigned file scope. They must not commit, push, reset, clean, stash, or overwrite another agent's work.
5. Every agent must update its own STATUS file and deliver code/artifacts plus test evidence, not just prose.
6. The coordinator is responsible for integration into main. A branch is not considered complete until merged/reconciled, validated, and its task status is closed.
7. Preserve all user work. No destructive Git operations. No commit/push without explicit user authorization.
8. Prefer end-to-end working slices over adding isolated APIs, reports, or test-only changes.
9. Update NEXT_SESSION.md and this master file at the end of every substantial work session.

## Current verified state
- main HEAD: e483eaaa1985df0d9d02c2ba71de8a32d0d94461 (2026-12-11 fast-forward restoration of the preserved WIP snapshot)
- origin/main: 1372466d959bf7980eb7c11bc3db26ee471c2ec8
- main ahead: 3 commits; do not push without authorization.
- Last full suite: 500 passed, 3 skipped, 9 warnings, 12 subtests passed (31.50s), exit 0.
- Last compliance gate: exit 0.
- Last git diff --check: exit 0 (LF/CRLF warnings only).
- Agent A routing hardening has been reconciled into main as a function-level integration; Agent B ComfyUI adapter and M3 prototype/docs have been copied into canonical paths. Agent C adapter remains archived as reviewed-not-integrated pending an intake bridge.
- GPU lock recovery: Windows sharing-violation cleanup retry fix applied in Assets/_Pipeline/studio_core.py; focused contention test passed 100/100 and full suite passed afterward.
- No commit/push/reset/clean/stash performed.

## Architecture direction
Unify asset identity, provenance, job lifecycle, review/publish gate, worker execution, and UI across Studio Gallery, Control Center, Asset Intake, ComfyUI, 3D tools, and QA. Use the existing knowledge.db and contracts where suitable; do not introduce parallel databases or duplicate registries without a demonstrated need.

## Delegation model
Use available parallel agent sessions/worktrees. If direct agent invocation is unavailable, leave precise task briefs in _parallel_research/AGENT_TASKS and ask user to run/assign them only when needed. Each task brief must state objective, scope, exclusions, acceptance criteria, required output paths, and update cadence.

## Completion definition
A task is complete only when: implementation exists in its assigned branch; relevant tests or reproducible manual evidence pass; status file lists changed files and exact commands/results; integration conflicts are resolved by coordinator; main reflects integrated capability; continuity files are updated.

## 2026-12-11 integration checkpoint
- Main HEAD: e483eaaa1985df0d9d02c2ba71de8a32d0d94461; origin/main: 1372466d959bf7980eb7c11bc3db26ee471c2ec8; ahead 3. No push.
- Restored the preserved 285-file WIP snapshot by fast-forward from its child commit; no reset/rebase/stash.
- Agent A: integrated cloud routing policy, hybrid gateway/router hardening, cloud catalog updater and Phase 11 tests; D1/D3 adaptations applied. 51 targeted routing/gateway tests passed. Cloud catalog updater paths made project-relative/configurable.
- Agent B: integrated ComfyUI adapter (3 mocked tests pass), M3 workflow runner/configs into Sandbox, and live-verification evidence doc. No new GPU run, model download, or production environment cutover.
- Agent C: adapter remains rejected for production; archived with review due intake-schema/approval/path issues. Prototype remains dry-run only.
- Full discovery run: 391 tests, 1 failure and 3 errors. Three errors require unavailable live Gallery/Control Center services; one singleflight assertion observed 504 vs expected 502 under this run. One skipped. Do not claim full-suite pass.
- Current local changes are the newly integrated A/B files plus preserved user .gitignore edit; inspect before any future commit.
