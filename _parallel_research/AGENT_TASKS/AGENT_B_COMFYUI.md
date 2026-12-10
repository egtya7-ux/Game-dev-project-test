# Agent B — ComfyUI Audio Production Integration
Assigned worktree: G:\Games-dev\.kilo\worktrees\graceful-principle
Task ID: COMFYUI-B-001 | Priority: P0

## Objective
Inspect G:\Games-dev-work-comfyui-audio and convert its sandbox runner/workflows into an integration-ready capability connected to existing orchestration. Do not modify main or the original audio worktree.

## Scope
- Trace existing ComfyUI orchestration, worker registration, job contracts, GPU/resource guards, artifact storage, provenance and UI status.
- Review comfyui_m3_runner.py and workflow JSON; separate executable workflows from placeholders.
- Implement the smallest adapter in THIS assigned worktree that submits/monitors jobs through existing contracts; no second job DB or hard-coded machine paths.
- Validate workflow inputs, model availability, output artifacts and failures.
- Test with mocked ComfyUI endpoints if live ComfyUI unavailable; state limitations.

## Exclusions
No main/original audio worktree edits, real model downloads, GPU-heavy execution without approval, DB migration, commit/push/reset/clean/stash.

## Deliverables
- STATUS.md and COMFYUI_INTEGRATION_REVIEW.md.
- Adapter/code/tests in assigned worktree.
- Workflow dependencies/model requirements and reproducible end-to-end invocation.

## Acceptance
Audio jobs use existing job lifecycle and resource controls without parallel orchestration.
