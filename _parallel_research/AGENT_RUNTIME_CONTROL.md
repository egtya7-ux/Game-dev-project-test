# Agent Runtime Control — Capability Check
Date: 2026-12-10

## Confirmed workstation state
- VS Code is running; Kilo extension host/server is running (kilo.exe, local listener 127.0.0.1:4096).
- Hermes desktop is running; Hermes gateway is running as Python PID 12384, listener 127.0.0.1:8644. gateway_state.json reports degraded, active_agents=1, session_store=ok; Discord transport is fatal due to rejected bot token. Recent Hermes agent log contains local model context overflow (98627 prompt tokens > 65536 context). Avoid this session for project coordination.
- AlphaCode desktop and CLI are running. CLI supports run, serve, acp, debug, and session management. Existing GUI-owned debug control is disabled; no running standalone server found by debug list. Do not inject into its current UI session.

## Current control limits
Desktop Commander provides authorized shell/process/file operations and can launch independent CLI tasks. It does NOT currently expose screenshot, mouse, keyboard, or active-window controls in this connection.
- I can inspect files, run tests, launch a new CLI job, and monitor worktrees.
- I cannot truthfully claim to see app screens or click/type into their existing chat panels.
- Do not send messages to undocumented localhost endpoints or edit app databases/session stores to impersonate UI interaction.
- Direct control of current Kilo tasks requires a supported Kilo task/session API or VS Code UI automation; neither is currently exposed by connected tools.
- AlphaCode can run a separate task with alphacode run -C <worktree> "<prompt>", but this is a new task, not control of an existing Kilo task. Existing GUI debug socket is disabled.
- Hermes gateway is degraded and the local model session hit a context-size failure. Repair/verify it before assigning production coordination tasks.

## Agent task status
- A: aquamarine-creek has 15 dirty entries and preliminary status/reconciliation notes; required diff/review/patch/test checklist remains incomplete.
- B: graceful-principle is still clean with no STATUS.md. Despite the user's report that the agent is working, there is no worktree evidence yet; do not conclude it is stopped because Kilo is a shared host process.
- C: warm-fontina has four untracked delivery files; isolated tests pass but coordinator review blocks integration.

## Coordinator tooling added
- Read-only monitor: _parallel_research/agent_supervisor.py
- Snapshot: _parallel_research/agent_supervisor_snapshot.json
- Background monitor started at 60-second intervals. It reads only status files and Git status; it never sends prompts or mutates Git.
