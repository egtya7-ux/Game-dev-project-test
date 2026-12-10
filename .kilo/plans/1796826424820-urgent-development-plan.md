# Urgent Development Plan — Games-dev Studio

Date: 2026-12-09. Scope: read-only planning; implementation by implementation-capable agent.

## Goal
Close the 4 currently failing verification tests, then complete the smallest verifiable Unity LOD/UCX acceptance path, then harden model routing. Do not touch UnityAssetLab (invalid HEAD, heavily dirty) or original assets.

## Current Verified State (evidence)
- Full unittest: 360 run, 1 skipped, 4 failures (2026-12-09 16:25 episodic entry).
  - 2x GPU lock process-identity tests (env/process identity behavior).
  - 1x live gallery search expected `txtai` but got `fts5`/`scene_bm25`.
  - 1x Blender 5.3 capability check false.
- `compliance_gate` + `supervisor.py --once --no-llm` historically exit 0; re-run required before any claim.
- `game_asset_prep_worker` CPU-only: 17/17 Phase 8 tests pass; Blender fixture (test_06) not run.
- Sandbox `fixture_car_prep.glb` still stale (UCX_Chassis=639 > 255); replacement needs approval+backup.
- Unity batchmode previously exited 198 (license/entitlement); Unity integration and visual LOD switching UNVERIFIED.
- Cloud catalog (`hermes_cloud_catalog.json`) is 2026-11-30 snapshot; routing has fixed 15s cooldown, no error classification/Retry-After.

## Priority Order (from handoff 2026-12-08)
1. Fix verification regressions (tests).
2. Unity LOD/UCX acceptance (smallest fixture).
3. Model routing hardening.
4. Agent/skills/memory team (only after 1-3 stable).

## Task List

### A. Restore green test baseline
1. Reproduce the 4 failures with the exact command; capture full output and exit code.
   - `AutonomousPipeline\.venv\Scripts\python.exe -m unittest discover -s AutonomousPipeline\tests -v`
2. GPU lock process-identity tests: inspect `gpu_guard.py` child-PID tracking vs current process identity; determine if test environment mismatch (MSIX/WindowsApps) vs code regression. Fix the smaller cause; do not weaken assertions.
3. Gallery search test: determine why txtai service (8789) not reachable in test; either start CPU-only service in test setup or adjust expectation to documented fallback order. Keep honest fallback semantics.
4. Blender capability check: verify `tool_capability_registry` detection against actual Blender 5.3 install path; fix detection, not the gate.
5. Re-run full suite; require exit 0 with evidence before proceeding.

### B. Unity LOD/UCX acceptance (smallest fixture)
1. Run Phase 8 test_06 (Blender headless) once Blender process is free; verify UCX <= 255 and bounds delta; refresh Sandbox fixture with backup+approval.
2. Run licensed Unity batchmode `LODFixtureVerifier.VerifyLODGroupPrototype` on isolated `Sandbox/LODGroup_UnityAssetLab_Validation`; capture report JSON.
3. Verify prefab grouping, LOD thresholds (0.5/0.25/0), UCX MeshCollider transforms, scale/material preservation, visual switching.
4. Only after above: define multi-file mesh-prep handoff to Unity (bundle + metadata consumer); do not copy prototype into UnityAssetLab until baseline recoverable.

### C. Model routing hardening
1. Live-verify cloud catalog from provider endpoints; mark stale/unknown entries disabled.
2. Per-task primary+secondary provider/model with explicit fallback; remove silent random fallback.
3. Classify 429/5xx/auth/billing/quota; honor Retry-After; circuit breaker per provider/model; spend/privacy/audit limits.
4. Tests: mock 429/5xx/timeouts/auth/budget exhaustion.

### D. Documentation discipline
- Update only the 7 authoritative files; record results in `docs/memory/MAIN_AGENT_LOG.md` (Semantic/Episodic/Procedural). No ad-hoc md files.

## Constraints / Safety
- No writes to UnityAssetLab (invalid HEAD, heavily dirty) until baseline recovered and user approval.
- No overwriting original `.fbx/.blend/.obj/.glb`; derived outputs only.
- GPU single-job lock; no concurrent Blender/ComfyUI/Ollama GPU.
- Read `knowledge.db` with `?mode=ro`; write via `studio_core.get_db_connection()`.
- No live cloud inference or model deletion without explicit approval.

## Validation Plan
- `unittest discover` exit 0 (full).
- `supervisor.py --once --no-llm` exit 0.
- `compliance_gate.py` passed=True.
- `PRAGMA integrity_check=ok`; `gpu.lock` free.
- Unity fixture report JSON + visual inspection evidence.

## Open Questions
1. Should the 2 GPU lock process-identity tests be fixed in code or marked environment-dependent? (Recommend: fix if code regression; otherwise document env limitation, do not skip.)
2. Is a licensed Unity Editor available now for batchmode (exit 198 previously)? (Recommend: verify before B.2.)
3. Approve refreshing stale Sandbox `fixture_car_prep.glb` with backup? (Recommend: yes, required for test_06 evidence.)
