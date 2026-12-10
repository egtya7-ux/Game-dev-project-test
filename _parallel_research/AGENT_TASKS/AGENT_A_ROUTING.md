# Agent A — Routing Hardening Integration Package
Assigned worktree: G:\Games-dev\.kilo\worktrees\aquamarine-creek
Task ID: ROUTING-A-001 | Priority: P0

## Objective
Inspect G:\Games-dev-work-routing-hardening and prepare a safe function-level integration package for main. Do not modify main or the original routing worktree.

## Scope
- Compare routing changes against base 1372466 and current main 361f72a.
- Identify new behavior in routing_policy.py, cloud_catalog_updater.py, ai_router.py, hybrid_gateway.py, tests and config.
- Detect overlaps, duplicates, policy regressions, dependency/config incompatibilities.
- Prepare minimal patch/code in THIS assigned worktree only. If branch reconciliation is unsafe, deliver patch files and exact application guide instead.
- Run relevant routing tests using project venv if available.

## Exclusions
Do not touch knowledge.db, assets, previews, control_center.py, ComfyUI audio, or main. No commit/push/reset/clean/stash. Never overwrite whole router/gateway files.

## Deliverables
- STATUS.md updated during work.
- ROUTING_INTEGRATION_REVIEW.md with function-level map, risks and merge sequence.
- Patch/code and tests.
- Exact commands/results.

## Acceptance
Coordinator can integrate without losing main's two commits or local modifications; routing tests pass; policy behavior and conflicts are explicit.
