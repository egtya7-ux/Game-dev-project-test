# NEXT SESSION — READ FIRST
Updated: 2026-12-12 — continued integration checkpoint

## Current verified checkpoint — 2026-12-12

### Completed
- Hugging Face cache moved to `G:\AI\Models\HuggingFace\hub`; the old C: path is a verified junction. Ollama uses `G:\AI\Models\Ollama\models`; the old `C:\Users\mrfad\.ollama\models` path is absent.
- Ollama reports 23 existing models covering coding, reasoning, vision and reranking. No extra weights were downloaded because the existing inventory already covers configured roles.
- ComfyUI is online on 8188; queue is empty. Native Hunyuan3D and Hunyuan Paint readiness checks pass. The user explicitly accepted the installed Hunyuan3D-2.1 Community License on 2026-12-12; a hash-bound receipt is present and the runtime check reports accepted. The first low-VRAM PBR inference still requires separate explicit approval.
- Pixelorama 1.2.4 and Pencil2D 0.7.2 installed from official Windows release archives with SHA-256 verification; launchers in `Tools\Launchers`.
- AssetFurnace v0.7.0 installed in an isolated Python 3.11 environment, pinned to commit `019edc4`. CUDA/Torch and Blender 5.3 are detected; model storage is on G:; optional telemetry disabled. No weights downloaded or inference run.
- Added the read-only `assetfurnace_observer` subagent with exactly four GET-only tools; separate MCP adapter allows only `status,engines,assets,versions`. It cannot start the studio or mutate/download/delete.
- Fixed escaped CC0 index paths in `AutonomousPipeline/config.json`; both script and data file now resolve.
- Baseline full project suite after Supervisor least-privilege hardening: 420 tests, OK, exit 0 (131.741s). Latest focused suites after the new integrations: asset-intake/control-center/orchestrator/studio plus Unity bundle helper 155 passed, 2 skipped; Batch Studio Factory safety + launcher identity 21 passed; Phase 8 + Phase 9 33 passed; Hunyuan bridge + studio E2E 12 passed; Unity bundle helper 6 passed. Blender 5.3 test_06 also passed independently. AssetFurnace focused Windows/runtime tests: 284 passed, 2 skipped.
- Unity LOD importer and Gallery handoff now form a tested code path: approved mesh_optimize bundle → safe multi-file copy into StudioImport → importer-generated LODGroup + convex UCX. Sandbox Play Mode report is fresh on 2026-12-12 and confirms automatic selection at three levels. The fixture is synthetic; production-asset acceptance is still pending. See docs/research/UNITY_LOD_IMPORTER_INTEGRATION.md.
- Root repository `git diff --check` and `git diff --cached --check` pass. The nested UnityAssetLab check reports pre-existing trailing spaces on empty Unity-generated YAML fields across ProjectSettings; no mass cleanup was attempted. GitHub repo has no open PRs/issues; no additional branches remain to merge.

### Current safety state
- C: 124.1 GB free; G: 142.8 GB free.
- A runaway external AssetFurnace test run was stopped after creating 24.25 GB of temp fixtures on C:. Only its exact pytest session was removed after all processes exited. Future test temp must be redirected to G:.
- Hermes model-store SHA-256 audit completed: 123/123 files matched, with zero missing, extra, size or hash mismatches. The former C: Hermes model path is a Junction to G:\AI\Models\Ollama\models; Ollama `OLLAMA_MODELS` points to G:, and the old C:\Users\mrfad\.ollama\models path is absent. Audit CSV: _parallel_research/HERMES_MODEL_HASH_AUDIT_20261212.csv. No source files were deleted after migration; the C: junction preserves legacy path compatibility.
- Supervisor SDK permissions were corrected: parent built-ins are limited to invoke_subagent/finish; subagents have finish only plus explicitly registered custom tools. Regression tests verify both allowlists. The old daemon was stopped because it had loaded the previous permissive defaults; the hardened daemon remains stopped.
- Controlled Supervisor validation on 2026-12-12 exposed and fixed two independent integration defects: (1) search_external_asset_catalog used a Path object as a callable default, which the installed SDK could not JSON-serialize; its default is now a string, with a regression test. (2) the SDK ChatResponse.text is an async method, not a text property; Supervisor now awaits it through _chat_response_summary, with a regression test. The model did generate a response during the controlled attempt, but the old post-processing raised 'method' object is not subscriptable; a clean end-to-end confirmation after the second fix is still pending. Focused tests: 14 passed; py_compile passed; git diff --check passed (line-ending warnings only).
- The 8 GB RTX 5060 reached 7,770 MiB used / 126 MiB free while ComfyUI remained active; Ollama ran the configured 8B model at approximately 20% GPU / 80% CPU. The model was explicitly unloaded afterward; GPU returned to about 1,932 MiB used / 5,964 MiB free. Do not launch another inference or daemon until the user approves a final controlled revalidation and memory is monitored. No PBR/asset generation occurred.
- Hunyuan3D-2.1 license accepted: receipt at AutonomousPipeline/logs/license_acceptance/hunyuan3d21.json binds the active custom-node LICENSE and Notice.txt SHA-256 values and includes acceptance date/party. comfyui_hunyuan_paint.py --check reports license_accepted=true and license_review_required=false. Conditions still apply: EU/UK/South Korea Territory exclusion, >1 million MAU threshold, no-training-other-models restriction, AUP, third-party distribution notices/licenses, and actual-provider disclosure before third-party deployment. No PBR inference has been run; only the separate first low-VRAM test approval remains.
- One controlled local Supervisor inference was performed; the model generated a response, but response extraction failed before the cycle could record the summary. The extraction bug is now fixed and covered by a passing test; no second inference has been run. No model-weight downloads, production source-asset processing, publish/promotion, PBR inference, commit or push was performed. knowledge.db remains unchanged; Unity validation used only synthetic Sandbox fixtures.
- A persistent txtai service was started by the successful full test run on port 8789 (PID 4242 at startup); verify ownership/health before stopping it.

### Next priorities
1. Obtain approval for one final controlled Supervisor LLM turn to verify both fixes end-to-end. Keep ComfyUI state and explicit tool allowlists unchanged; monitor VRAM continuously and abort if free VRAM falls below a safe margin. Do not start the daemon until this passes.
2. Obtain separate explicit approval before the first low-VRAM Hunyuan3D-2.1 Paint inference. The license is accepted for local project scope, but external distribution still requires the actual provider legal entity disclosure and preservation of Notice.txt/third-party terms. Do not run PBR until the low-VRAM approval is explicit.
3. Continue integrating useful SHA-256 approval/evidence patterns from Reference Asset Compiler into the existing publish gate; do not copy its separate ledger wholesale.
4. Validate the AssetFurnace observer against a manually started studio; keep model downloads and generation disabled until a backend is selected that fits Windows and 8 GB VRAM.
5. Exercise the new approved LOD bundle handoff on one real production mesh-prep job in a staging Unity import folder; verify real mesh names, materials, scale, silhouette and UCX collider bounds before accepting a production prefab. Then complete real asset inventory and cross-engine round-trips without changing source assets.
6. Epic Games Launcher still requires elevated installer approval; Unreal Engine is not installed.



## Canonical Git state
- Repository: `G:\Games-dev`; sole local branch `main`; sole worktree `G:\Games-dev`.
- HEAD and `origin/main`: both `7f6bc00c712d14f8f58188543277882b18cfe6c9` (`Path G: Intake integration contract tests`).
- Only `main` and `origin/main` remain. No open PRs or issues were found in the GitHub repository.
- The root working tree is intentionally modified/untracked with current integration and test work. UnityAssetLab is a nested repository with no valid HEAD/initial commit; its existing staged project files are preserved and the new StudioAutoPrefabImporter.cs/.meta remain untracked. No commit or push was made. Preserve all current modifications; do not reset, checkout, clean, or delete untracked files.

## Historical checkpoints (superseded by the 2026-12-12 state above)

### Branch cleanup history
- Removed local agent branches and worktrees: `aquamarine-creek`, `graceful-principle`, `warm-fontina`, `work/routing-hardening-20261208`, `work/comfyui-audio-20261208`, `wip/current-uncommitted`.
- `git worktree list` shows only main. `git branch` shows only main.
- `git remote prune origin --dry-run` found zero stale remote refs. 27 non-main remote branches are live and each contains 6?212 commits not in origin/main. Preserved; do not delete remote unmerged work without PR/ownership review and explicit confirmation.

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

## 2026-12-11 GitHub reconciliation checkpoint
- Current local main HEAD: `37a2b8b`; `main` ahead of `origin/main` by 6 commits; working tree clean; no push.
- Deleted 20 redundant remote refs: 18 merged-PR heads (#6-19 and #21-24) plus two no-PR branches (`feat/batch-studio-factory-orchestration`, `feat/orchestrated-six-worker-visual-qa`) whose branch-diff files were verified byte-identical to local main.
- Exactly 6 remote feature branches remain because their PRs are still open: PRs #1-5 and #20. Their changed files are all byte-identical to local main. Preserve until main is pushed or PRs are intentionally closed; do not delete open PR heads.
- Latest correctly scoped test run from `G:\Games-dev`: `python -m unittest discover -s .\AutonomousPipeline\tests -p 'test_*.py'` => 391 tests, OK, 1 skipped (Blender 5.3 executable unavailable), exit 0.
- Official launcher started services for integration tests, then `--stop-owned` safely stopped Control Center, Gateway, Gallery, Inbox Watchdog, and Supervisor. txtai 8789 may remain separately owned; do not kill without identity verification.
- No merge, PR close, push, GPU workload, model download, or publish action performed.

## 2026-12-11 13:15 GitHub publication and PR disposition
- Authorized push completed: local `main` and `origin/main` both resolve to `37a2b8ba0bee8b46cc9ae6546da93c3307de352a`.
- Six previously open PRs #1-5 and #20 were intentionally closed (not merged). All six report `state=closed`, `merged=false`. Closing them also removed their remote head refs; after `git fetch --prune origin`, only `origin/main` remains.
- 20 earlier redundant remote branches remain deleted. No open PRs remain from this set.
- Local branch/worktree state: sole branch `main`, sole worktree. Handoff files are modified locally and are not committed/pushed in this checkpoint.
- Full unittest discovery was re-run without services: 391 tests, 3 errors, 1 skipped; all three errors are live HTTP connection refusals for Gallery/Control Center endpoints, not assertion failures. Earlier known successful run was 391 OK, 1 skipped when required services were ready.
- Official launcher start attempt: Gateway, Gallery, txtai, Watchdog and Supervisor became ready, but Control Center failed readiness; launcher returned failure. Official `--stop-owned` then successfully stopped its five owned processes. Independent listeners remain on 8765 (PID 16848) and 8789 (PID 28128); neither was stopped because launcher did not own them.
- Do not claim current full-suite pass until rerun with the actual live services healthy. Diagnose Control Center readiness separately; inspect its startup log and health route before another full suite.

## 2026-12-11 GitHub ecosystem integration pass
- Added a full integration matrix at `docs/research/GITHUB_PROJECT_INTEGRATION_MATRIX.md`.
- AssetHub (MIT) vendored under `AutonomousPipeline/vendor/assethub`; built successfully; 34 upstream tests pass. Added role-scoped MCP tool registration and configured `asset_catalog_researcher` with only search/details/sources/history. Live MCP stdio verification returned exactly four allowed tools; download/gallery/spend tools are absent. Download staging is pointed at `Assets/00_Inbox_Downloads/External_AssetHub`; daily credit limit set to zero.
- CC0 Asset Index (MIT) selected code/schema/license vendored under `AutonomousPipeline/vendor/cc0-asset-index`; indexers generated 2,618 records (Poly Haven 2,400, Kenney 208, Quaternius 10). Added `tools/external_asset_catalog.py`, a read-only search function wired to Supervisor and asset_catalog_researcher. No downloads, imports or knowledge.db writes.
- OpenAIGamesDesigner (MIT): copied 9 selected skills and license to `AutonomousPipeline/skills/external/openaigamesdesigner`; extended subagent builder to load skill overrides; registered game design, audio, animation/technical-art, gameplay QA and catalog research roles.
- Gua (MIT): embedded Unity package added to `UnityAssetLab/Packages/com.link1345.gua`, manifest and lock. Local port default adjusted to 8791 to avoid Gallery 8765. Unity version 6000.6.10f1 meets package minimum; Editor compilation/Play Mode not yet run. Remote player automation remains opt-in.
- Godot QA (MIT): addon, action and license vendored at `AutonomousPipeline/vendor/godot-qa`; Godot executable unavailable, so no runtime claim.
- AssetForge MIT rejected for integration after upstream test discovery: 12 tests found, 7 import errors due missing `assetforge.core.secrets`. Dagu GPL-3.0 and OpenWOP spec retained as separate-service/protocol candidates. OpenAssetIO Manager template is BSD-3-Clause and needs `openassetio-mediacreation`; no package distribution found. Modelibr BSL-1.1 and blender-asset-pipeline without license file were not copied.
- Focused integration verification: 23 tests passed (CC0 adapter, external subagent skills, MCP policy). AssetHub TypeScript build passed and 34 upstream tests passed. MCP tool allowlist handshake passed.
- Local product files, UnityAssetLab package files, and handoff docs are modified/untracked as applicable. No commit or push performed in this pass. No GPU job, model download, asset download, paid API action, or publish/promotion performed.

## 2026-12-11 second-wave GitHub scan
- Integrated 10 additional Apache-2.0 gamedev skills from `gamedev-skills/awesome-gamedev-agent-skills`: procedural-gen, Unity build/C#/animation/input, Godot headless QA/audio/export, Unreal C++/packaging. Added four specialist subagents (procedural world, Unity, Godot, Unreal). Total configured core subagents now 12.
- Pixelorama (MIT) reviewed as a standalone 2D pixel editor; kept as a desktop-app candidate, not copied as a library. GameArchitect is GPL-3.0; kept as separate Blender tool candidate, not vendored. Reference Asset Compiler (MIT) reviewed: valuable hash-bound approval/evidence patterns, but full test collection lacks optional OpenCV (`cv2`) and the compiler is specialized to UE5.8/Blender 5.2 with its own ledger; no wholesale integration.
- Focused integration tests expanded and passed: 24 tests. See `G:\Games-dev\docs\research\GITHUB_PROJECT_INTEGRATION_MATRIX.md`.


## 2026-12-12 — Asset Intake / Publish Gate bridge hardening (continued session)
- Fixed the review-evidence tests to select a READY_FOR_REVIEW row explicitly; the earlier test accidentally selected a DUPLICATE row and was correctly rejected by production logic.
- Updated the legacy Publish Gate test: a candidate registered without the new intake/review evidence chain must remain non-publishable even if a legacy approval event says APPROVED. Fail-closed behavior was retained.
- Added tests/test_publish_gate/test_intake_bridge.py with end-to-end coverage for: intake APPROVE -> candidate evidence creation -> separate publish approval -> can_publish; a later intake REJECT invalidating an earlier publish approval; rejection of DUPLICATE intake rows; source-byte changes; manifest changes; and missing/unknown license, provenance or QA evidence.
- Focused verification: py_compile passed; pytest tests/test_asset_intake_workflow.py tests/test_publish_gate -q --import-mode=importlib => 21 passed, exit 0.
- Wider project pytest -q --import-mode=importlib reached 600 passed, 2 skipped, 9 warnings, 24 subtests passed, but the process then ended with KeyboardInterrupt (exit 1) while the run was still progressing. This is not recorded as a full-suite pass; rerun in smaller bounded groups to identify the interrupted test/session.
- Production LOD inventory: only two mesh_optimize job records found. opt_10977237 is done but has no LOD prep bundle/asset_id; opt_ffbfbfc2 has an LOD0/1/2 + UCX prep output but is awaiting_approval. logs/approved_asset_steps.json records mesh_cleanup for char_c6fe5ded3b29, not mesh_optimize. Therefore no currently approved production LOD bundle is eligible for Unity export; do not bypass its approval state.
- No source asset was modified, no Unity production import was performed, no knowledge.db change, no PBR inference, no promotion/publish, no commit/push. Continue by selecting a suitable real asset through the safe staging job path and honoring Unity-stopped/resource guards; obtain/retain the required asset-step approval before export.


## 2026-12-12 — Real-library LOD test and Blender fixes
- Real mesh-prep test on `char_6f67a69ef3d6` / `loba_lgnd_v21_spacepirate_w_LOD0out.obj` first exposed duplicate BMesh vertex references in convex-hull discard and then a 10.5 mm convex-hull bounds overshoot. Fixed by identity-deduplicating BMesh discard vertices and clamping generated hull vertices to original source bounds. `tests/test_phase8_game_asset_prep_worker.py`: **23 passed** (includes headless Blender fixture); py_compile passed.
- Successful current job: `opt_00a6ad84` (still `awaiting_approval`). LOD0 46,869 tris; LOD1 23,433; LOD2 11,714; UCX 186. `validate_prep_bundle`: structural_ok=true, no failures/unverified checks, collider bounds delta 0.0.
- Sandbox-only Unity 6000.6.10f1 import using the same SHA-256 importer source as UnityAssetLab created `RealLoba_LODGroup.prefab`. Graphics-enabled Play Mode verification: one LODGroup, 3 levels, renderer counts 1/1/1, one convex collider 186 tris, six material slots per LOD; automatic LOD selection matched forced references at all three screen heights with 0 pixel diff. LOD0-vs-LOD1 same-pose difference 2,005 pixels; LOD0-vs-LOD2 2,925. Probe was hardened to reject flat images; an earlier -nographics flat-gray result is invalid and not used.
- Initial untextured output opt_00a6ad84 was superseded after locating sibling albedo textures and adding job-local MTL recovery. The current textured candidate is opt_ca67ea1d (six embedded textures per LOD); only scale calibration remains unresolved. LODGroup size is 72.5105 Unity units. Do not guess a scale factor or promote until calibrated.
- Sandbox bundle/prefab/evidence are under `Sandbox/LODGroup_UnityAssetLab_Validation`; production `UnityAssetLab`, original OBJ, source assets and knowledge.db remain unchanged. `opt_00a6ad84` remains awaiting_approval. No commit/push.


## 2026-12-12 — Automatic OBJ MTL recovery and textured real LOD job
- Located the six Loba albedo PNGs under the source asset's sibling `textures/` folder. The OBJ references `_images/*.png` and a missing `unused.mtl`; source files remain untouched.
- Added `_stage_obj_with_recovered_materials()` to `tools/studio_job_runner.py`: creates a job-local copy of the OBJ, reconstructs the missing MTL only when all referenced textures are available, copies textures into job-local staging, and passes that staged input through the normal resource-orchestrated Blender path. It never writes next to the original; existing MTL is not overridden; partial texture sets fail closed.
- Added 4 unit tests for successful recovery, existing MTL preservation, partial-texture rejection and OBJ without mtllib. Combined focused suite: **48 passed**.
- Proper runner job `opt_ca67ea1d` is `awaiting_approval`; `material_recovery.applied=true`, `source_modified=false`. Prep/metadata/LOD0/LOD1/LOD2 output SHA-256s match the independent staged recovery output. All LOD GLBs have 6 materials, 6 embedded textures and 6 images. Bundle validation passes; UCX=186 tris, bounds delta 0.
- Unity Sandbox prefab `RealLoba_Textured_LODGroup.prefab` imported from the exact matching bundle. Graphics-enabled runtime verification passes auto LOD0/1/2, visual distinctness, one convex UCX collider; 18 imported material instances across 3 levels, all 18 texture-bound (six unique textures). Scale flag remains true: 72.5105 Unity units; no scale factor guessed.
- `opt_00a6ad84` is the earlier untextured attempt and should not be approved; `opt_ca67ea1d` is the textured candidate. Neither is promoted/exported to production. No source changes, no DB writes, no commit/push.


## Cleanup after material-recovery verification
- Removed the temporary independent material_recovery_tests copy after confirming SHA-256 identity for prep GLB, metadata and all three LOD GLBs against the normal runner job opt_ca67ea1d.
- Removed the superseded untextured Sandbox import folder and prefab (RealLoba); retained only the textured RealLoba_Textured import/prefab, the original FixtureCar fixture, the actual runner job evidence and the original source asset.


## Full-suite status at checkpoint
- The complete pytest suite was retried in a detached process to avoid the earlier terminal interruption. It reached 82% progress, then the runner process disappeared before writing an exit-code file or pytest summary. This run is incomplete and is not a full-suite pass. The focused 48-test suite remains the confirmed passing result. Partial log: logs/full_pytest_20261212.log.


## 2026-12-12 — Session continuation: Asset Intake → Publish Gate bridge verified
- Re-opened the actual working tree and resumed from the existing handoff; no reset, clean, branch switch, or destructive cleanup was performed.
- Verified the corrected review-evidence tests now explicitly select READY_FOR_REVIEW instead of relying on queue order. The legacy publish-gate test now explicitly asserts that an approval without the intake/review evidence chain remains non-publishable.
- Re-ran focused tests: .venv\\Scripts\\python.exe -m pytest tests\\test_asset_intake_workflow.py tests\\test_publish_gate -q --import-mode=importlib => **21 passed in 0.42s**, exit 0. This includes the end-to-end two-stage approval path and invalidation checks.
- Re-ran the broad project pytest suite. It reached **600 passed, 2 skipped, 9 warnings, 24 subtests passed** at about 82%, then terminated with **KeyboardInterrupt** before completion. This is a partial result only; do not describe it as a full-suite pass. No test assertion failure was reported in the captured output. Search of test sources found no explicit KeyboardInterrupt/SIGINT injection. A prior detached full-suite attempt also ended around 82% without a summary. Next verification should split the remaining suite into bounded groups and identify the interruption source.
- The previous logs/full_pytest_20261212.log path referenced in an earlier checkpoint does not currently exist; do not rely on it.
- The Asset Intake → Publish Gate bridge is now implemented and focused-tested. Remove it from the outstanding-work list; remaining gate work is broader regression coverage, not the bridge itself.
- Safety unchanged: no PBR inference, no source-asset mutation, no production Unity promotion/export, no knowledge.db writes, no commit/push. Existing production LOD candidate opt_ca67ea1d remains awaiting approval and scale calibration remains unresolved.


## 2026-12-12 — Publish evidence cross-binding hardening
- Strengthened candidate_evidence_valid() so the hash-verified publish manifest must also match the candidate's intake status/path, source root/path/relative path, license, provenance, QA evidence, and review-evidence sidecar path/hash. The review-evidence sidecar must match candidate ID, manifest path, asset key/status/hash/path and the exact latest APPROVE event.
- Added parameterized tamper tests that alter the persisted candidate's license, provenance, QA evidence or relative path after approval; all must invalidate can_publish().
- Python compilation passed. Focused Asset Intake + Publish Gate tests: **25 passed in 0.53s**, exit 0.
- Root git diff --check and git diff --cached --check both exit 0. Git emitted only line-ending normalization warnings (LF→CRLF) for tracked working files; no whitespace errors. Working tree remains intentionally modified/untracked; preserve all work.
- Full suite remains incomplete as recorded above; 600 pass/2 skipped/24 subtests before KeyboardInterrupt at 82%. No commit/push or production side effects.


## 2026-12-12 — Combined regression gate after evidence hardening
- Combined Asset Intake, Publish Gate, Phase 8 Blender prep worker, Phase 9 resource orchestrator and job-runner material-recovery suite: **62 passed in 7.27s**, exit 0.
- This supersedes the earlier 48-test focused checkpoint for this combined group.
