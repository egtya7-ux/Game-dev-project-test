# NEXT SESSION ? READ FIRST
Updated: 2026-12-11 ? final cleanup and WIP commit complete

## Canonical Git state
- Repository: `G:\Games-dev`; sole local branch `main`; sole worktree `G:\Games-dev`.
- HEAD: `74aa5b2` ? `Integrate agent routing and ComfyUI work; clean research artifacts`.
- `main` is ahead of `origin/main` by 4 commits. No push. Working tree clean at final check.
- User-owned `.gitignore` changes were preserved and included in the authorized WIP commit. `Sandbox/` is ignored; canonical M3 runner/configs were placed under tracked `Assets/_Pipeline/comfyui_audio/`.

## Branch cleanup
- Removed local agent branches and worktrees: `aquamarine-creek`, `graceful-principle`, `warm-fontina`, `work/routing-hardening-20261208`, `work/comfyui-audio-20261208`, `wip/current-uncommitted`.
- `git worktree list` shows only main. `git branch` shows only main.
- `git remote prune origin --dry-run` found zero stale remote refs. 26 non-main remote branches are live and each contains 6?212 commits not in origin/main. Preserved; do not delete remote unmerged work without PR/ownership review and explicit confirmation.

## Agent integration
- A routing hardening integrated; focused tests pass.
- B ComfyUI adapter + mocked tests, M3 runner/configs integrated under `Assets/_Pipeline/comfyui_audio/`; no production ComfyUI cutover.
- C publish gate adapter archived as reviewed-not-integrated due intake bridge, durable approval and fingerprint binding gaps.

## Verification
- Full suite: `python -m unittest discover -s AutonomousPipeline/tests -p 'test_*.py'` ? 391 tests, OK, 1 skipped, 36.278s. Skip: Blender 5.3 executable unavailable.
- Three formerly failing live integration tests passed 3/3 after official launcher started Gallery 8765, Control Center 8787, and txtai 8789.
- `py_compile` for M3 runner, adapter and catalog updater passed. M3 `--check-only` was correctly blocked because Ollama 11434 was already open; it was not stopped. No GPU workflow was run.
- `git diff --cached --check` passed before commit.

## Services after tests
- Official `start_all_services.py --stop-owned` safely stopped Control Center, Gateway, Gallery, Inbox Watchdog and Supervisor (all launcher-owned PIDs verified). txtai service on 8789 remained running as a child process; do not kill without verifying ownership.

## Safety
- No push, no GPU jobs, no model downloads, no publish/promotion. Preserve `knowledge.db`, assets and user data.
