# NEXT SESSION — READ FIRST
Updated: 2026-12-10 (runtime control discovery)

Resume active integration. Read MASTER_CONTROL.md, BRANCH_REGISTER.md, COORDINATOR_STATUS.md, CHANGELOG_COORDINATION.md, AGENT_RUNTIME_CONTROL.md, then agent STATUS files. Do not repeat discovery.

## Main safety baseline
- Main HEAD: 361f72a7ff34edff9d84a415f6ac13c87b0546da
- origin/main: 1372466d959bf7980eb7c11bc3db26ee471c2ec8
- Main has 122 dirty entries in current git status. Preserve every edit. No blanket add.
- No commit/push/reset/clean/stash/rebase performed.
- Do not touch A/B worktrees while their agents run.

## Agent runtime control findings
- VS Code, Kilo server, Hermes desktop/gateway, and AlphaCode desktop/CLI are running on the workstation.
- Desktop Commander can run shell/process/file operations, but no screenshot/mouse/keyboard/active-window control is exposed. It cannot click into existing agent UIs.
- AlphaCode supports a separate CLI run job; existing GUI-owned debug socket is disabled. A new CLI job would not be the same as sending a prompt into the current UI task.
- Hermes gateway is degraded (active_agents=1; Discord transport fatal due invalid token); local model agent logs show context overflow 98627 > 65536. Do not use that overloaded session for coordination.
- Kilo host is running, but its process is shared and cannot identify individual tasks. No supported Kilo session API has been verified.
- Full details: _parallel_research/AGENT_RUNTIME_CONTROL.md.

## Monitoring
- Read-only monitor: _parallel_research/agent_supervisor.py
- Snapshot: _parallel_research/agent_supervisor_snapshot.json
- Background watcher PID 4556 polls every 60 seconds. It observes per-worktree STATUS.md and git status; it does not send agent prompts or mutate worktrees.
- A: aquamarine-creek dirty 15 entries; preliminary patch/reconciliation files exist; checklist still incomplete.
- B: graceful-principle clean and no STATUS.md observed; this is not proof agent is stopped.
- C: adapter 5 tests + prototype 7 tests pass, but not integrated; coordinator review in COORDINATOR_REVIEW_AGENT_C.md.

## Agent C blocking gaps
- no bridge to current intake assets[] / decisions JSONL;
- incompatible manifest schema;
- hard-coded machine path;
- approval boolean not durable human-review evidence;
- candidate identity not bound to intake asset_key + manifest fingerprint;
- error reporting not normalized.
Do not copy adapter into main as-is.

## Next exact actions
1. Continue polling A/B STATUS.md and deliverables. If A/B complete, verify reports and tests before integration.
2. Build and test intake-to-Pyblish bridge with approval evidence; keep promotion disabled.
3. Reconcile routing with main function-by-function, never whole-file overwrite.
4. Integrate ComfyUI orchestration into existing lifecycle/GPU guard, not a parallel stack.
5. Preserve production ComfyUI environment until explicit cutover approval.
6. Update this handoff after substantial progress. No commit/push without explicit approval.
