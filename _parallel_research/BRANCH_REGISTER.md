# Branch & Worktree Register
Snapshot: 2026-12-10 after Agent C review

| Branch | Worktree | Base/HEAD | Observed state | Coordinator disposition |
|---|---|---|---|---|
| main | G:\Games-dev | 361f72a | Dirty: 20 tracked modified files plus numerous untracked files; 2 commits ahead origin/main | Canonical; preserve all changes |
| work/routing-hardening-20261208 | G:\Games-dev-work-routing-hardening | 1372466 | Uncommitted router/gateway/policy/cloud catalog work | Agent A read-only source; reconcile after final patch |
| work/comfyui-audio-20261208 | G:\Games-dev-work-comfyui-audio | 1372466 | Original source branch; preserve | Agent B source; reconcile after final package |
| aquamarine-creek | G:\Games-dev\.kilo\worktrees\aquamarine-creek | 1372466 | Agent A active; patch artifacts and preliminary STATUS.md present | Do not touch until agent completes |
| graceful-principle | G:\Games-dev\.kilo\worktrees\graceful-principle | 1372466 | Agent B active; ComfyUI bridge/GPU guard/job runner visible; no final STATUS.md | Do not touch until agent completes |
| warm-fontina | G:\Games-dev\.kilo\worktrees\warm-fontina | 1372466 | Agent C adapter + tests + review; isolated tests pass | Reviewed; not accepted as integrated; preserve for follow-up |

## Current main facts
- HEAD = 361f72a7ff34edff9d84a415f6ac13c87b0546da
- origin/main = 1372466d959bf7980eb7c11bc3db26ee471c2ec8
- No commit/push/reset/clean/stash/rebase performed.
- Main has overlapping dirty router/gateway files and extensive unrelated work. Do not merge/cherry-pick or overwrite whole files.

## Agent C verification
- Adapter: 5 passed.
- Prototype: 7 passed.
- Blocking integration gaps are documented in _parallel_research/COORDINATOR_REVIEW_AGENT_C.md.
- No production publish/staging occurred.

## Safety
- Keep all worktrees until deliverables and agent histories are reconciled.
- No destructive Git commands. No commit/push without explicit user approval.
