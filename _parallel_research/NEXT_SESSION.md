# NEXT SESSION ? READ FIRST
Updated: 2026-12-11 ? agent integration and branch consolidation

## Canonical state
- Repository: `G:\Games-dev`; primary project `AutonomousPipeline`; canonical DB `Assets/_Pipeline/knowledge.db`.
- Branch: `main` only should remain as the local working branch. Current HEAD `e483eaaa1985df0d9d02c2ba71de8a32d0d94461`; origin/main `1372466d959bf7980eb7c11bc3db26ee471c2ec8`; ahead 3; do not push without authorization.
- A preserved `.gitignore` edit is user-owned; do not overwrite it.
- The 2026-12-10 WIP snapshot was fast-forwarded into main (285 files). It is now part of main history, not a separate work branch.

## Agent integration results
- A routing: integrated `ai_router.py`, `hybrid_gateway.py`, cloud catalog updater, Phase 11 tests and ADAPT-1/ADAPT-2 test adaptations. Focused suites: 51 passed. Cloud catalog updater path constants now resolve from active repo root/environment and output is constrained to that root. No live provider probe executed.
- B ComfyUI: adapter + 3 mocked tests integrated in `Assets/_Pipeline`; M3 runner and 3 workflow JSONs integrated under `Sandbox/[ComfyUIAudio][Studio][Prototype]`; runner paths configurable via `COMFYUI_ROOT` and `HF_HOME`. Live M3 evidence recorded in `docs/research/COMFYUI_M3_LIVE_VERIFICATION_20261208.md`. No new GPU execution or production venv changes.
- C Publish Gate: not production-integrated. Adapter and tests archived under `_parallel_research/publish_gate_prototype/adapter_reviewed_not_integrated`; fix intake `assets[]`/decision-log bridge, durable approval evidence, fingerprint binding and path config before any integration.

## Verification
- A focused routing/gateway: 51 tests passed after D1 adaptation.
- B ComfyUI adapter: 3 tests passed.
- Full `unittest discover -s AutonomousPipeline/tests`: 391 tests, 1 failure, 3 errors, 1 skipped. Three errors are live service checks against Gallery 8765 / Control Center 8787 while those services were unavailable. One failure is singleflight timeout expectation (actual 504 vs expected 502) under this run. Reproduce/fix separately; do not report suite green.
- No live cloud provider probing, GPU jobs, model downloads, or publishing performed during this integration.

## Cleanup target
Remove only the now-reconciled local agent/source worktrees and local branches (`aquamarine-creek`, `graceful-principle`, `warm-fontina`, `work/routing-hardening-20261208`, `work/comfyui-audio-20261208`, `wip/current-uncommitted`) after confirming their deliverables are archived/in main. Keep `main`; do not delete remote-tracking branches.

## Git cleanup and commit
- Local working branches: only `main`; worktrees: only `G:\Games-dev`.
- `git remote prune origin --dry-run` found no stale remote refs. There are 26 non-main remote branches, all currently present on origin and each has 6?212 commits not contained in origin/main. They are NOT stale and have not been deleted; deleting them would remove remote references to unmerged work. Ask before remote deletion.
- Commit WIP on main is explicitly authorized by the user; create one coherent commit after staging/review. Do not push.

## Safety rules
- Never delete or rewrite user assets, knowledge.db, previews, or the `.gitignore` edit.
- No `reset`, `clean`, `stash`, `rebase`, `commit`, or `push` without explicit authorization.
- No ComfyUI environment cutover or GPU execution without explicit approval.
- Do not integrate Agent C adapter as-is.
