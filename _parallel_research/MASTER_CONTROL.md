# Games-dev — Master Control & Continuity
Last updated: 2026-12-12 (Hunyuan license acceptance, Unity LOD bundle handoff, importer Play Mode verification, regression tests)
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

## Current verified state — 2026-12-12
- Local main and origin/main both resolve to `7f6bc00c712d14f8f58188543277882b18cfe6c9`. Only local `main` and `origin/main` remain; GitHub search found no open PRs or issues.
- Working tree intentionally contains modified and untracked integration work. No commit or push was made in this pass; preserve all changes and do not reset/clean.
- Full project unittest discovery after the latest Supervisor hardening: 420 tests, OK, exit 0 (131.741s). `git diff --check`: exit 0.
- ComfyUI is online on 8188 with an empty queue. Native Hunyuan3D and Hunyuan Paint readiness checks pass. The active Hunyuan3D-2.1 LICENSE/Notice hashes are bound to the user's explicit 2026-12-12 acceptance receipt; PBR inference remains blocked only by the separate low-VRAM test approval.
- Hugging Face cache is on `G:\AI\Models\HuggingFace\hub` via a verified C: junction. Ollama uses `G:\AI\Models\Ollama\models`, reports 23 existing models, and its old C: model path is absent. No duplicate model weights were downloaded.
- C: free space approximately 124 GB; G: free space 142.8 GB. Hermes model-store SHA-256 audit completed: 123/123 files match byte-for-byte by SHA-256, with zero missing/extra/size/hash mismatches. `C:\Users\mrfad\AppData\Local\hermes\models` is a Junction to `G:\AI\Models\Ollama\models`; no duplicate model payload remains on C:. Ollama `OLLAMA_MODELS` also points to G:, and `C:\Users\mrfad\.ollama\models` is absent. Report: `_parallel_research/HERMES_MODEL_HASH_AUDIT_20261212.csv`.
- Pixelorama 1.2.4, Pencil2D 0.7.2 and AssetFurnace 0.7.0 are installed as separate tools. AssetFurnace uses its own Python 3.11/Torch CUDA environment, Blender 5.3, G: model directory and disabled optional usage telemetry.
- Added 13th subagent, `assetfurnace_observer`, with exactly four read-only GET tools; a separate stdio MCP adapter exposes only status/engines/assets/versions and refuses to start the studio. Main Supervisor remains MCP-disabled.
- Hardened SDK tool permissions: Supervisor explicitly enables only `invoke_subagent` and `finish`; each subagent enables only `finish` plus its explicitly registered custom tools. This replaces legacy capability keyword arguments that the installed SDK did not recognize. Added regression tests for the exact allowlists. Prompt/status JSON serialization also handles pathlib values. The older Supervisor daemon was stopped after confirming its legacy SDK arguments had left default built-ins active; the hardened daemon remains stopped.
- Controlled local Supervisor validation found and fixed two SDK integration defects: a Path callable default in search_external_asset_catalog (now a string; schema regression test added), and incorrect access to async ChatResponse.text (now awaited via _chat_response_summary; regression test added). The model generated a response, but the previous post-processing failed with 'method' object is not subscriptable; clean end-to-end confirmation after the second fix remains pending. Fourteen focused tests passed; py_compile and git diff --check passed (line-ending warnings only).
- During that controlled run, the 8 GB RTX 5060 peaked at 7,770 MiB used / 126 MiB free while ComfyUI remained online; Ollama used roughly 20% GPU / 80% CPU for the 8B model. The model was unloaded afterward; VRAM returned to roughly 1,932 MiB used / 5,964 MiB free. No generation or publishing occurred. Do not run another inference or start the daemon until approved final validation with VRAM monitoring.
- Tencent Hunyuan3D-2.1: user explicitly accepted the installed Community License on 2026-12-12. The durable receipt is AutonomousPipeline/logs/license_acceptance/hunyuan3d21.json and is bound to the active custom-node LICENSE and Notice.txt SHA-256 values; comfyui_hunyuan_paint.py --check reports license_accepted=true and license_review_required=false. The receipt requires a complete accepting-party/date record and matching hashes; --accept-license cannot bypass it. Conditions include the EU/UK/South Korea Territory exclusion, >1 million MAU additional-license threshold, no-training-other-models restriction, AUP, distribution notices, third-party license obligations, and actual-provider disclosure before third-party deployment. No PBR inference was run; the first RTX 5060 8 GB low-VRAM test still requires separate explicit approval.
- CC0 index path escapes in `AutonomousPipeline/config.json` were corrected and both target paths verified.
- Latest focused verification: asset-intake/control-center/orchestrator/studio integration plus approved Unity bundle helper: 155 passed, 2 skipped; Batch Studio Factory safety + launcher identity: 21 passed; Phase 8 mesh-prep + Phase 9 resource orchestration: 33 passed; Hunyuan bridge + studio E2E: 12 passed; Unity bundle helper alone: 6 passed. Earlier baseline full unittest discovery: 420 tests, OK. AssetFurnace focused Windows/runtime suite: 284 passed, 2 skipped. AssetFurnace full upstream tests were stopped after producing 24.25 GB of C: temp files; the exact generated session was safely removed. Future test temp must be on G:.
- One controlled local inference was performed to validate Supervisor; the model generated a response, but the response-text accessor failed afterward. That extraction bug is now fixed and covered by a passing unit test; no second inference has been run yet. No model-weight downloads, source-asset processing, publish/promotion, or knowledge.db changes were performed. ComfyUI 8188, Ollama 11434, Control Center 8787 and Hybrid Gateway 8788 respond; ComfyUI queue is empty. AssetFurnace observer endpoint 8777 is offline because the studio was not manually started; observer correctly remains read-only and does not start it. Persistent txtai service on 8789 was started by tests; verify ownership before stopping.
- Unity LOD import is now integrated end-to-end at the code/fixture level: Gallery export selects only the newest approved mesh_optimize bundle, the handoff validates paths/metadata and refuses conflicting overwrites, and StudioAutoPrefabImporter builds a real LODGroup plus convex UCX colliders. Sandbox fixture evidence: 3 LOD levels, 2 renderers per level, 2 convex colliders (184/92 triangles), approximately 0.000244 m collider/LOD0 bounds delta; fresh Play Mode evidence confirms automatic selection and distinct visuals. The fixture is synthetic; no production asset bundle has yet been exported or imported.
- Root repo remains on main with modified/untracked work; UnityAssetLab is a nested project with an initial staged/uncommitted tree and new untracked importer files. No commit/push/reset/clean/stash performed.

## Architecture direction
Unify asset identity, provenance, job lifecycle, review/publish gate, worker execution, and UI across Studio Gallery, Control Center, Asset Intake, ComfyUI, 3D tools, and QA. Use the existing knowledge.db and contracts where suitable; do not introduce parallel databases or duplicate registries without a demonstrated need.

## Delegation model
Use available parallel agent sessions/worktrees. If direct agent invocation is unavailable, leave precise task briefs in _parallel_research/AGENT_TASKS and ask user to run/assign them only when needed. Each task brief must state objective, scope, exclusions, acceptance criteria, required output paths, and update cadence.

## Completion definition
A task is complete only when: implementation exists in its assigned branch; relevant tests or reproducible manual evidence pass; status file lists changed files and exact commands/results; integration conflicts are resolved by coordinator; main reflects integrated capability; continuity files are updated.

## Historical checkpoints (superseded by the 2026-12-12 state above)

### 2026-12-11 integration checkpoint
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
