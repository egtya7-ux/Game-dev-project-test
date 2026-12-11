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

## 2026-12-11 GitHub branch reconciliation update
- Local main HEAD `37a2b8b`, ahead of origin/main by 6; clean working tree; no push.
- Remote branches reduced from 26 non-main to 6. Deleted 18 merged PR heads (#6-19 and #21-24) and two redundant no-PR branches after verifying their branch-diff files were byte-identical to local main.
- Preserved six open PR heads (#1-5 and #20). Their changed files are byte-identical to local main, but PRs remain open pending a deliberate remote-main update; do not delete open heads.
- Latest correct AutonomousPipeline test run: 391 passed, 1 skipped, exit 0. Launcher-owned services stopped safely after test.

## 2026-12-11 13:15 GitHub publication and PR disposition
- Authorized push completed: local `main` and `origin/main` both resolve to `37a2b8ba0bee8b46cc9ae6546da93c3307de352a`.
- Six previously open PRs #1-5 and #20 were intentionally closed (not merged). All six report `state=closed`, `merged=false`. Closing them also removed their remote head refs; after `git fetch --prune origin`, only `origin/main` remains.
- 20 earlier redundant remote branches remain deleted. No open PRs remain from this set.
- Local branch/worktree state: sole branch `main`, sole worktree. Handoff files are modified locally and are not committed/pushed in this checkpoint.
- Full unittest discovery was re-run without services: 391 tests, 3 errors, 1 skipped; all three errors are live HTTP connection refusals for Gallery/Control Center endpoints, not assertion failures. Earlier known successful run was 391 OK, 1 skipped when required services were ready.
- Official launcher start attempt: Gateway, Gallery, txtai, Watchdog and Supervisor became ready, but Control Center failed readiness; launcher returned failure. Official `--stop-owned` then successfully stopped its five owned processes. Independent listeners remain on 8765 (PID 16848) and 8789 (PID 28128); neither was stopped because launcher did not own them.
- Do not claim current full-suite pass until rerun with the actual live services healthy. Diagnose Control Center readiness separately; inspect its startup log and health route before another full suite.

## 2026-12-11 GitHub ecosystem integration pass
- Added a full integration matrix at `docs/research/GITHUB_PROJECT_INTEGRATION_MATRIX.md`.
- AssetHub (MIT) vendored under `AutonomousPipeline/vendor/assethub`; built successfully; 34 upstream tests pass. Added role-scoped MCP tool registration and configured `asset_catalog_researcher` with only search/details/sources/history. Live MCP stdio verification returned exactly four allowed tools; download/gallery/spend tools are absent. Download staging is pointed at `Assets/00_Inbox_Downloads/External_AssetHub`; daily credit limit set to zero.
- CC0 Asset Index (MIT) selected code/schema/license vendored under `AutonomousPipeline/vendor/cc0-asset-index`; indexers generated 2,618 records (Poly Haven 2,400, Kenney 208, Quaternius 10). Added `tools/external_asset_catalog.py`, a read-only search function wired to Supervisor and asset_catalog_researcher. No downloads, imports or knowledge.db writes.
- OpenAIGamesDesigner (MIT): copied 9 selected skills and license to `AutonomousPipeline/skills/external/openaigamesdesigner`; extended subagent builder to load skill overrides; registered game design, audio, animation/technical-art, gameplay QA and catalog research roles.
- Gua (MIT): embedded Unity package added to `UnityAssetLab/Packages/com.link1345.gua`, manifest and lock. Local port default adjusted to 8791 to avoid Gallery 8765. Unity version 6000.6.10f1 meets package minimum; Editor compilation/Play Mode not yet run. Remote player automation remains opt-in.
- Godot QA (MIT): addon, action and license vendored at `AutonomousPipeline/vendor/godot-qa`; Godot executable unavailable, so no runtime claim.
- AssetForge MIT rejected for integration after upstream test discovery: 12 tests found, 7 import errors due missing `assetforge.core.secrets`. Dagu GPL-3.0 and OpenWOP spec retained as separate-service/protocol candidates. OpenAssetIO Manager template is BSD-3-Clause and needs `openassetio-mediacreation`; no package distribution found. Modelibr BSL-1.1 and blender-asset-pipeline without license file were not copied.
- Focused integration verification: 23 tests passed (CC0 adapter, external subagent skills, MCP policy). AssetHub TypeScript build passed and 34 upstream tests passed. MCP tool allowlist handshake passed.
- Local product files, UnityAssetLab package files, and handoff docs are modified/untracked as applicable. No commit or push performed in this pass. No GPU job, model download, asset download, paid API action, or publish/promotion performed.

## 2026-12-11 second-wave GitHub scan
- Integrated 10 additional Apache-2.0 gamedev skills from `gamedev-skills/awesome-gamedev-agent-skills`: procedural-gen, Unity build/C#/animation/input, Godot headless QA/audio/export, Unreal C++/packaging. Added four specialist subagents (procedural world, Unity, Godot, Unreal). Total configured core subagents now 12.
- Pixelorama (MIT) reviewed as a standalone 2D pixel editor; kept as a desktop-app candidate, not copied as a library. GameArchitect is GPL-3.0; kept as separate Blender tool candidate, not vendored. Reference Asset Compiler (MIT) reviewed: valuable hash-bound approval/evidence patterns, but full test collection lacks optional OpenCV (`cv2`) and the compiler is specialized to UE5.8/Blender 5.2 with its own ledger; no wholesale integration.
- Focused integration tests expanded and passed: 24 tests. See `G:\Games-dev\docs\research\GITHUB_PROJECT_INTEGRATION_MATRIX.md`.
