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
- main HEAD: 361f72a7ff34edff9d84a415f6ac13c87b0546da
- origin/main: 1372466d959bf7980eb7c11bc3db26ee471c2ec8
- main ahead: 2 commits; do not push without authorization.
- Last full suite: 500 passed, 3 skipped, 9 warnings, 12 subtests passed (31.50s), exit 0.
- Last compliance gate: exit 0.
- Last git diff --check: exit 0 (LF/CRLF warnings only).
- Local change inventory at last check: 21 modified tracked files + 249 untracked files. Includes valuable work, backups, generated data, vendor/research, and worktree outputs. Do not blanket-add.
- GPU lock recovery: Windows sharing-violation cleanup retry fix applied in Assets/_Pipeline/studio_core.py; focused contention test passed 100/100 and full suite passed afterward.
- No commit/push/reset/clean/stash performed.

## Architecture direction
Unify asset identity, provenance, job lifecycle, review/publish gate, worker execution, and UI across Studio Gallery, Control Center, Asset Intake, ComfyUI, 3D tools, and QA. Use the existing knowledge.db and contracts where suitable; do not introduce parallel databases or duplicate registries without a demonstrated need.

## Delegation model
Use available parallel agent sessions/worktrees. If direct agent invocation is unavailable, leave precise task briefs in _parallel_research/AGENT_TASKS and ask user to run/assign them only when needed. Each task brief must state objective, scope, exclusions, acceptance criteria, required output paths, and update cadence.

## Completion definition
A task is complete only when: implementation exists in its assigned branch; relevant tests or reproducible manual evidence pass; status file lists changed files and exact commands/results; integration conflicts are resolved by coordinator; main reflects integrated capability; continuity files are updated.
