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
- 26 non-main remote branches remain on `origin`. `git remote prune origin --dry-run` reports no stale remote refs.
- All 26 remote branches currently exist on GitHub and each has 6?212 commits not contained in `origin/main`. They are unmerged remote work, not stale tracking refs; no remote branch was deleted.
- Do not delete remote branches without reviewing PR status/ownership and explicit confirmation.

No push performed.
