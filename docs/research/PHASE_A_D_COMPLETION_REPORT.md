# Phase A–D Completion Report

Updated: 2026-12-12

## Executive status

| Workstream | Status | Verified progress |
|---|---|---|
| Worker A — Orchestration & Intake/Gallery | PARTIAL | Service ownership hardening, Control Center job context, persistent txtai readiness, and approved multi-file LOD bundle export to Unity are implemented and tested. Full real-asset intake/review/publish cycle remains to be exercised. |
| Worker B — Quality & Engine Tests | PARTIAL | Baseline 416 project tests pass; latest focused groups pass (155 integration, 21 batch safety/launcher, 33 Phase 8/9, 12 Hunyuan bridge/E2E). Blender 5.3 and Godot 4.7.2 are installed; AssetFurnace focused Windows/runtime suite passes. Unity LODGroup importer passed a synthetic-fixture Play Mode test; production-asset import/export acceptance remains. |
| Worker C — OpenAssetIO / MCP / Node / Docs | PARTIAL | Role-scoped MCP policy, AssetHub, CC0 catalog, selected skills, and AssetFurnace read-only observer are configured. OpenAssetIO Manager remains a reference-only candidate pending a real backend mapping. |
| Worker D — Cross-engine Import/Export & DB Safety | PARTIAL | Hash-bound publish-gate checks and the Unity LOD bundle/importer contract are implemented with tests. The intake-manifest-to-human-review bridge, full source-asset processing, cross-engine round-trip, and production durable approval receipts remain. |

No claim of full A–D completion is made.

## Verification evidence

### Core project
- Command: `python -m unittest discover -s .\AutonomousPipeline\tests -p 'test_*.py'` from `G:\Games-dev`.
- Result: **416 tests, OK, exit 0**.
- `git diff --check`: exit 0.
- ComfyUI service + Hunyuan bridge pytest suite: **13 passed**.
- AssetFurnace focused Windows/runtime suite: **284 passed, 2 skipped**.
- Changed Python modules passed `py_compile`.

### ComfyUI / Hunyuan
- ComfyUI responds on `127.0.0.1:8188`; queue was empty at final verification.
- Native Hunyuan3D checkpoint, five native nodes and Studio workflow are present.
- Hunyuan3D-2.1 Paint extension nodes, five PBR model files, DINOv2 snapshot and dependencies are ready in ComfyUI's actual CUDA 13.0 environment.
- The user explicitly accepted the installed Tencent Hunyuan3D-2.1 Community License on 2026-12-12. The durable receipt at `AutonomousPipeline/logs/license_acceptance/hunyuan3d21.json` is bound to the active LICENSE and Notice.txt hashes; `comfyui_hunyuan_paint.py --check` reports `license_accepted=true` and `license_review_required=false`. Conditions and distribution boundaries are documented in `docs/research/HUNYUAN3D21_COMPLIANCE.md`. The workstation has an RTX 5060 with 8 GB VRAM; no PBR inference was run because the first low-VRAM test still requires separate explicit approval.

### Models and storage
- Hugging Face cache is on `G:\AI\Models\HuggingFace\hub`; the legacy C: cache path is a verified junction.
- Ollama uses `G:\AI\Models\Ollama\models`; the old C: `.ollama\models` path is absent. Ollama reports 23 existing coding/reasoning/vision/reranker models. No duplicate language weights were downloaded.
- C: free space: approximately 124.1 GB. G: free space: approximately 142.8 GB.
- Hermes model-store SHA-256 audit completed: 123/123 files match, with zero missing, extra, size or hash mismatches. The C: Hermes model path is a junction to G:; no duplicate model payload remains. Audit CSV: `_parallel_research/HERMES_MODEL_HASH_AUDIT_20261212.csv`. No source files were deleted.

### Additional applications and GitHub projects
- Pixelorama 1.2.4 and Pencil2D 0.7.2 installed from official Windows release archives; SHA-256 digests verified; launch shortcuts created.
- AssetFurnace v0.7.0 installed in an isolated Python 3.11 environment, pinned to commit `019edc4`; Torch 2.14.1+cu130 reports CUDA available; Blender 5.3 is detected. Its model directory is on G: and optional usage telemetry is disabled.
- AssetFurnace has a dedicated read-only observer subagent with four GET-only tools. The separate MCP adapter exposes only `status`, `engines`, `assets`, and `versions`; it does not start the studio or expose generation, download, install, mutation or deletion actions.
- The full upstream AssetFurnace pytest suite was stopped at 2% after generating 24.25 GB of temporary fixtures on C:. Its exact pytest session was removed after all test processes exited. Focused tests were rerun with temporary storage redirected to G: and passed 284/2. Do not rerun its full suite with temp on C:.
- Reference Asset Compiler remains unvendored. After OpenCV installation, its pytest collection had five failures due to its hard pin `xatlas==0.0.9` versus the workstation's `0.0.11`; the main environment was not downgraded.
- Epic Games Launcher still needs elevated installer approval; Unreal Engine is not installed.

### Latest focused verification
- Asset-intake/control-center/orchestrator/studio integration plus approved Unity bundle helper: **155 passed, 2 skipped**.
- Batch Studio Factory safety + launcher process identity: **21 passed**.
- Phase 8 mesh-prep + Phase 9 resource orchestrator: **33 passed**; Blender 5.3 test_06 also passed independently.
- Hunyuan bridge + studio end-to-end: **12 passed**; Unity LOD bundle helper alone: **6 passed**.

### Unity LOD importer and Gallery handoff
- `/api/export-unity` now prefers the newest explicitly approved `mesh_optimize` bundle for the matching asset and copies the prep GLB, metadata sidecar, and referenced per-LOD GLBs. The helper confines source paths to the approved job directory, checks metadata references, is idempotent for identical files, and refuses to overwrite conflicting imports.
- `StudioAutoPrefabImporter.cs` builds a real LODGroup and convex UCX MeshColliders, validates LOD structure and Unity's 255-triangle convex limit, and preserves unmarked/differently sourced prefabs.
- Sandbox Unity 6000.6.10f1 evidence: one LODGroup, three levels, two renderers per level, two convex colliders (184/92 triangles), approximately 0.000244 m collider/LOD0 bounds delta. Fresh Play Mode report confirms automatic selection at all three levels and visually distinct LOD images.
- The fixture is synthetic (icosphere Chassis, cylinder Wheel_FL). No production approved bundle has yet been exported/imported; production silhouette/material/scale/collider acceptance remains open. See `docs/research/UNITY_LOD_IMPORTER_INTEGRATION.md`.

## Git state
- Root repository: `G:\Games-dev`.
- Local `main` and `origin/main` both resolve to `7f6bc00c712d14f8f58188543277882b18cfe6c9`.
- `UnityAssetLab` is a nested Unity project/repository with no valid HEAD/initial commit; its pre-existing staged project files are preserved and the new StudioAutoPrefabImporter.cs/.meta remain untracked. No commit or push was made.
- Only `main` and `origin/main` remain; no open PRs or issues were found.
- Working tree intentionally contains modified and untracked integration work. No commit or push was made in this pass. Preserve all current modifications; do not reset or clean the tree.

## Database and asset integrity
- `knowledge.db` was not modified.
- No source asset files were processed or changed; actual asset inventory and production processing remain a next phase.
- `studio_audit.jsonl` was appended by integration/test activity.
- No production publish/promotion, paid external API action, model-weight download, or GPU inference was run.

## Remaining priorities

1. Export one explicitly approved production mesh-prep LOD bundle through Gallery into a staging Unity import folder; validate real mesh names, materials, scale, silhouette and UCX bounds before accepting the prefab.
2. Obtain separate explicit approval before the first low-VRAM Hunyuan PBR inference; license acceptance does not authorize that GPU test. Preserve Notice.txt and third-party license obligations for any distribution.
3. Validate AssetFurnace against a manually started studio while keeping model downloads and generation disabled until a backend is selected that fits Windows and 8 GB VRAM.
4. Complete the intake-manifest-to-human-review bridge for the existing hash-bound publish gate; do not import Reference Asset Compiler's separate ledger.
5. Complete real-asset inventory and cross-engine round-trips without modifying source assets until each operation is verified.
6. Resolve elevated installer approval for Epic Games Launcher if Unreal workflows are still required.

## Handoff
See `_parallel_research/NEXT_SESSION.md`, `_parallel_research/MASTER_CONTROL.md`, and `docs/research/GITHUB_PROJECT_INTEGRATION_MATRIX.md`.


## 2026-12-12 — Intake-to-Publish Gate evidence chain hardening

- Added `get_review_evidence()` to expose only current APPROVE decisions for READY_FOR_REVIEW assets, with manifest/source binding, reviewer/timestamp requirements, and canonical event SHA-256.
- Added `asset_intake/publish_gate/intake_bridge.py` to construct immutable review-evidence and publish-manifest sidecars and register candidates from approved intake rows. A separate human publish/import approval is required; this bridge does not promote, publish, move source files, or write knowledge.db.
- Strengthened `candidate_evidence_valid()` and `can_publish()` to revalidate source bytes, intake manifest, latest review event, publish manifest, review-evidence sidecar and all linked hashes. Legacy candidates without the complete evidence chain fail closed.
- Added bridge integration tests for successful two-stage approval, later rejection, duplicate-row rejection, stale source bytes, stale manifest, and mandatory license/provenance/QA evidence. Focused suite: **21 passed**; Python compilation passed.
- Wider pytest run reached **600 passed, 2 skipped, 9 warnings, 24 subtests**, then ended in KeyboardInterrupt (exit 1) while still progressing; not a full-suite pass.
- Real Unity LOD handoff remains blocked on an approved production mesh_optimize job: the available LOD bundle job `opt_ffbfbfc2` is awaiting_approval, and the other mesh_optimize job has no LOD bundle. No approval state was bypassed and no source asset was changed.


## 2026-12-12 — Real production-mesh preparation and Sandbox LOD verification

- Real asset run on `loba_lgnd_v21_spacepirate_w_LOD0out.obj` exposed and fixed BMesh duplicate-vertex deletion and convex-hull bounds overshoot defects. Added regression assertions; Phase 8 worker tests: **23 passed**, including headless Blender fixture.
- Current staged job `opt_00a6ad84`: LOD0 46,869 tris, LOD1 23,433, LOD2 11,714, UCX 186. Bundle validation passes with zero failures/unverified checks and exact collider bounds match.
- Copied the generated bundle only into the isolated Sandbox Unity project. Unity 6000.6.10f1 generated `RealLoba_LODGroup.prefab`; graphics-enabled runtime verification passed automatic LOD selection at all three levels, exact automatic-vs-forced image matches, and visual distinction between LOD0/1/2. One LODGroup, 3 levels, renderer sets 1/1/1, one convex 186-triangle collider.
- The visual test harness was hardened to reject flat images and test distinctness across levels. The earlier `-nographics` gray-frame run is invalid and not counted.
- Initial untextured job opt_00a6ad84 was superseded by the material-recovery runner job opt_ca67ea1d, which embeds all six sibling albedo textures in each LOD. Production acceptance is still NOT APPROVED because the LODGroup bounds size is 72.5105 Unity units and requires source-unit calibration; no scale factor was guessed.


## 2026-12-12 — OBJ material recovery added to the normal mesh job runner

- The source OBJ's referenced albedo images were found in its sibling `textures/` folder; only the MTL file and expected `_images/` location were absent. Implemented job-local, non-destructive OBJ/MTL staging in `tools/studio_job_runner.py`, with fail-closed checks for missing textures and existing MTL preservation. Original source files are never modified.
- Added four unit tests. Combined Asset Intake, Publish Gate, Phase 8 Blender worker and material-recovery suite: **48 passed**.
- New normal runner job `opt_ca67ea1d` produced a textured LOD bundle and remains `awaiting_approval`. The job record explicitly reports `source_modified=false`. All three LOD GLBs contain six materials, six textures and six embedded images; bundle validation has zero failures/unverified checks; UCX has 186 triangles and exact bounds match. The job's five core bundle files hash-match the independent staged material-recovery run.
- The textured bundle was imported in the isolated Sandbox with the active Unity importer; graphics-enabled runtime LOD test passed at all three levels, cross-LOD visual distinction passed, and all 18 imported material instances are texture-bound (six unique albedo textures).
- Production acceptance remains blocked solely on scale calibration: the LODGroup size is 72.5105 Unity units. No scale factor was guessed. `opt_00a6ad84` is an older untextured attempt and is superseded; `opt_ca67ea1d` is the textured candidate for eventual review. No production export/promotion, source mutation, DB write, commit or push.


## Cleanup after material-recovery verification
- Removed the temporary independent material_recovery_tests copy after confirming SHA-256 identity for prep GLB, metadata and all three LOD GLBs against the normal runner job opt_ca67ea1d.
- Removed the superseded untextured Sandbox import folder and prefab (RealLoba); retained only the textured RealLoba_Textured import/prefab, the original FixtureCar fixture, the actual runner job evidence and the original source asset.


## Full-suite status at checkpoint
- The complete pytest suite was retried in a detached process to avoid the earlier terminal interruption. It reached 82% progress, then the runner process disappeared before writing an exit-code file or pytest summary. This run is incomplete and is not a full-suite pass. The focused 48-test suite remains the confirmed passing result. Partial log: logs/full_pytest_20261212.log.


## 2026-12-12 — Intake bridge completion and continued regression status

- The Asset Intake-to-Publish Gate bridge is complete at the code-and-focused-test level: current READY_FOR_REVIEW + APPROVE evidence is hash-bound; a separate human publish/import approval is required; stale source, manifest, review, publish manifest or evidence hashes fail closed. No promotion/publish side effect is performed by the bridge.
- Focused command: pytest tests/test_asset_intake_workflow.py tests/test_publish_gate -q --import-mode=importlib => **21 passed**, exit 0.
- Broad project pytest run: **600 passed, 2 skipped, 9 warnings, 24 subtests** before KeyboardInterrupt at about 82%. Incomplete; not a full-suite pass. The remaining test set must be run in bounded groups and the interruption source identified.
- Outstanding priority #4 in the earlier report (complete intake-to-human-review bridge) is superseded by this completion note. Remaining work is broad regression validation, not implementing the bridge.
- No PBR inference, production publish/promotion, source asset mutation, knowledge.db write, commit or push was performed. The textured real LOD job opt_ca67ea1d remains awaiting approval and requires scale calibration before production acceptance.


## 2026-12-12 — Publish Gate evidence cross-binding hardening

- candidate_evidence_valid() now verifies that the hash-verified publish manifest matches all relevant candidate metadata: intake status and manifest path, source root/path/relative path, license, provenance, QA evidence, review-event hash and review-evidence sidecar path/hash. The review-evidence sidecar is cross-checked against candidate ID, manifest path, asset key/status, source hash/path and the exact latest APPROVE event.
- Added parameterized regression tests for persisted candidate tampering of license, source provenance, QA evidence and relative path. Each altered record is rejected by can_publish().
- Python compilation passed; focused Asset Intake + Publish Gate suite: **25 passed in 0.53s**, exit 0.
- Root git diff --check and git diff --cached --check passed (exit 0); Git emitted only LF→CRLF normalization warnings. Working tree intentionally remains modified/untracked; no commit or push.
- Full project pytest remains incomplete: 600 passed, 2 skipped, 9 warnings and 24 subtests before KeyboardInterrupt at about 82%. Not a full-suite pass.


## 2026-12-12 — Combined regression gate

- Re-ran the combined Asset Intake, Publish Gate, Phase 8 Blender mesh-prep worker, Phase 9 resource orchestrator and job-runner material-recovery tests after evidence cross-binding hardening: **62 passed in 7.27s**, exit 0. This is the current confirmed focused regression result for those modules.
