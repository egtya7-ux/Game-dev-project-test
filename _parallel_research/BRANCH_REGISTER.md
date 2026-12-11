# Branch & Worktree Register
Snapshot: 2026-12-11 after WIP commit

## Local working state
- `main` ? sole local branch. HEAD `74aa5b2` (`Integrate agent routing and ComfyUI work; clean research artifacts`).
- Sole worktree: `G:\Games-dev`.
- No agent worktrees or agent-local branches remain.

## Removed local branches/worktrees
- `aquamarine-creek`, `graceful-principle`, `warm-fontina`
- `work/routing-hardening-20261208`, `work/comfyui-audio-20261208`
- `wip/current-uncommitted` (its 285-file snapshot was fast-forwarded into main before ref removal)

## Remote branches
- 27 non-main remote branches remain on `origin`. `git remote prune origin --dry-run` reports no stale remote refs.
- All 27 remote branches currently exist on GitHub and each has 6?212 commits not contained in `origin/main`. They are unmerged remote work, not stale tracking refs; no remote branch was deleted.
- Do not delete remote branches without reviewing PR status/ownership and explicit confirmation.

No push performed.

## 2026-12-11 GitHub reconciliation
- Deleted 20 redundant remote branches: 18 heads whose PRs were merged (#6-19 and #21-24), plus `feat/batch-studio-factory-orchestration` and `feat/orchestrated-six-worker-visual-qa` after verifying every file changed by each branch against its merge base is present and byte-identical in local `main`.
- Preserved the 6 remote branches tied to open PRs: `fix/gateway-gpu-lock-routing` (#1), `fix/inbox-automation-manual-approval` (#2), `fix/3d-station-configured-models` (#3), `feat/runtime-model-catalog-selection` (#4), `feat/mcp-role-access-policy` (#5), and `docs/resource-orchestrator-bypass-audit` (#20).
- For all 6 open PR branches, every file in the branch's merge-base diff was verified byte-identical to local `main`; these PRs are duplicate proposals relative to local `main`, but remain open because local `main` has not been pushed. Do not delete/close until remote `main` is updated or the PRs are deliberately closed.
- Remote branch count: 6 non-main. Local branches/worktrees: main only. No stale tracking refs after fetch/prune.
- GitHub PRs #6-19 and #21-24 are merged; #1-5 and #20 remain open. No PR was merged/closed by this reconciliation.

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
