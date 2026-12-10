# Asset Library Modernization ? Technical Plan

**Status:** discovery completed; semantic-classifier hardening started; no bulk asset mutation performed.
**Scope:** library classification, ingestion, verified previews/descriptions, image-agent workflows, resource profiles, editing workspace, diagnostics and recommendations.

## 1. Existing building blocks found

| Capability | Existing implementation | Initial finding |
|---|---|---|
| Semantic classification | `AutonomousPipeline/tools/semantic_classifier.py` | SigLIP 2 for image previews and LAION CLAP for audio; fallback previously risked presenting filename-only guesses as visual/audio classification. Batch loops previously hid per-file failures. |
| Resource control | `AutonomousPipeline/tools/resource_orchestrator.py`, `gpu_guard.py` | Shared GPU lock and telemetry already exist. New workload profiles now describe SigLIP 2 and CLAP; CLI batch entry points are routed through Resource Orchestrator while the classifier retains ownership of the shared GPU guard. |
| Ingestion classification | `Assets/_Pipeline/ingestion_classifier.py` | Existing pack classifier, validation, deterministic fallback and track-specific helpers. |
| Image agent | `Assets/_Pipeline/studio_image_agent.py` | Existing memory, preview scoring, candidate selection, manual image editing, F3D rendering, vision query and batch audit/reprocess paths. |
| Vision curation | `Assets/_Pipeline/studio_vision_curator.py` | Promo/collage detection, Florence-2 box detection, collage splitting and trim utilities. |
| Thumbnail factory | `Assets/_Pipeline/master_studio_thumbnail_factory.py` | Blender worker and thumbnail-defect checks already exist. |
| Gallery/editor | `Assets/_Pipeline/studio_gallery_server.py`, `Assets/GALLERY.html` | Existing manual image editor, API endpoints and interactive 3D viewport. GLB/GLTF uses model-viewer CDN; OBJ/FBX use Online3DViewer CDN. This is a viewer today, not a full 3D editing/manipulation tool. |
| Extraction/organization | `process_inbox_downloads.py`, `studio_auto_organizer.py`, `fileorganizer_tools` integration | ZIP already has substantial safe-extraction controls (path/collision/type/symlink/size checks and actual-byte limits). Automatic RAR extraction is explicitly disabled; 7Z is recognized in metadata but not automatically extracted by this path. Extend this implementation rather than replacing it. |

## 2. Design principle

Do not replace these systems wholesale. Establish one shared **Asset Processing Contract** and connect existing tools through it. Every stage should consume and produce a versioned job record with:

- `asset_id`, original path, source package, source-relative path and content hash;
- detected file types, archive manifest and dependency relationships;
- classification candidates, confidence, evidence modality and model/version;
- preview candidates, selected preview, generation settings and validation results;
- verified description with source/evidence references and an explicit `verified | suggested | needs_review` state;
- resource profile, preflight state, GPU-lock ownership and execution telemetry;
- defects/issues with severity, reproducibility, affected file and recommended next action;
- manual locks, user decisions, provenance and undo/recovery references.

Keep original files immutable by default. All generated or normalized files go to a derived/staging area first. Promote to canonical library locations only after validation and explicit policy checks. A user's manual lock always wins over automated recommendations.

## 3. Proposed staged workflow

1. **Intake and archive inspection** ? identify archive type, enumerate entries, detect nested archives, path traversal, absolute paths, symlinks, duplicate names, suspicious expansion ratios, unsupported files and incomplete downloads. Produce a manifest before extraction.
2. **Safe extraction and placement** ? extract to a temporary staging directory, normalize names deterministically, preserve original relative paths in metadata, calculate hashes, resolve collisions without overwriting, then validate expected files before promotion.
3. **Resource-aware classification** ? classify pack-level context and per-file modality separately. Use file structure/name as hints only; image/audio models must receive the actual image/audio data. Record model/version and modality. Route SigLIP 2 and CLAP via Resource Orchestrator and the shared GPU guard.
4. **Preview and thumbnail production** ? prefer validated source renders where available; otherwise render 3D through Blender/F3D. Generate standard profiles (grid, card, editor, high-resolution) with consistent camera, background, framing and dimensions. Check blank/black/purple-normal-map, sharpness, crop, alpha and aspect ratio; retain alternatives instead of deleting source images.
5. **Description and metadata enrichment** ? produce concise factual description, category, role, visual attributes, formats, scale/units when known, dependencies and warnings. Every field carries evidence and confidence; inferred details remain suggestions until verified.
6. **Editing workspace** ? a single asset workbench with 2D preview/edit, 3D interactive viewport, file tree, metadata inspector, classification alternatives, processing actions and activity/issue timeline. The 3D viewport should load the exact model currently selected for the asset, not an arbitrary sibling model.
7. **QA and issue extraction** ? validate file integrity, missing dependencies/textures, malformed archives, render failures, classification mismatch, bad thumbnails, metadata gaps and processing exceptions. Group issues by root cause and severity; propose safe fixes with preview/dry-run and undo.
8. **Feedback and continuous improvement** ? record accepted/rejected suggestions and manual edits as labeled feedback. Version prompts, model versions, profiles and rules; benchmark against a fixed reviewed sample before promoting changes.

## 4. Quality/implementation choices

| Option | Method | Expected result | Engineering estimate |
|---|---|---|---|
| A ? Stabilize existing tools | Minimal changes to current scripts, common result schema, improved counters and UI wiring | Fast reduction in false-success and inconsistent metadata; limited workflow unification | 3?5 working days |
| B ? Unified library workflow (recommended) | Versioned processing contract, staged ingestion, resource profiles, evidence-aware metadata, validated thumbnail pipeline, integrated editor and issue queue | Consistent lifecycle from archive to searchable/editable asset, traceable provenance and safer automation | 8?14 working days |
| C ? Vision-assisted premium workflow | Option B plus multi-model agreement, 3D-aware semantic features, human review queues, active learning, advanced diagnostics and richer 3D editing tools | Higher quality and more automation, but higher GPU/runtime cost and more calibration/maintenance | 15?25+ working days |

Estimates are engineering effort for the first usable implementation, not the runtime needed to process the whole library. Runtime depends on archive size, model availability, image count, mesh complexity and hardware. The license review for the asset corpus remains a separate deferred gate; no commercial export or bulk asset processing should be inferred as approved by this plan.

## 5. Editor presentation alternatives

- **Compact inspector:** preview on the left, tabs for metadata/files/QA on the right. Lowest implementation cost; best for quick edits.
- **Split workbench (recommended):** large 3D/2D viewport, right inspector, bottom processing/issue timeline, with collapsible panels. Best balance of visibility and control.
- **Multi-view studio:** synchronized 3D viewport, image/reference viewer, file/dependency tree and QA panel. Best for advanced asset work, but needs more screen space and UI engineering.

The existing page already contains an interactive 3D viewer, so the first step is to harden and integrate it (exact model selection, local/offline library support, loading/error states and editor state retention), not to recreate it.

## 6. Acceptance gates

- No file is overwritten during extraction or renaming; every operation is reversible and logged.
- No filename-only guess is recorded as image/audio evidence.
- Every generated preview is linked to its source model and generation profile; bad previews are rejected with a reason.
- Descriptions distinguish observed facts from suggestions and expose confidence/evidence.
- Resource preflight and GPU ownership are visible for every heavy task.
- Batch reports reconcile `attempted = processed + failed + skipped` (with explicit skip reasons).
- 3D editor displays the selected asset's actual model and reports unsupported/missing formats clearly.
- Regression and live-service tests pass before each stage is promoted.

## 7. Current execution notes

- Semantic fallback provenance was hardened: filename-only fallback now reports `classification_basis=filename_text_only` and `visual_evidence=false`.
- Individual DB retagging refuses to persist filename-only fallback output.
- Semantic 3D/audio batch functions now return missing-file, failed-item, and short-audio skip counts with bounded failure samples.
- Resource Orchestrator profiles were added for SigLIP 2 and LAION CLAP; the CLI batch paths use orchestrator preflight/telemetry while retaining the existing shared `gpu_guard` inside the batch worker.
- Model cards declare Apache-2.0 for `google/siglip2-base-patch16-224` and `laion/clap-htsat-unfused`; this does not resolve the deferred licensing status of the library assets.
- Gallery, Control Center and Hybrid Gateway were started for path-4 validation; the four `test_studio_e2e_integration` tests passed. Five focused semantic-classifier tests also pass, including profile preflight and orchestration wiring. ComfyUI was intentionally left stopped; its bridge test is designed to accept a clean stopped state.
- No asset batch was launched and no knowledge.db records were changed by this work.


## 8. Follow-up implementation (2026-12-09)

- Corrected forced-local routing so explicit Ollama requests cannot bypass the GPU lock, minimum free-RAM threshold, or Ollama availability. Local-pinned failures remain local failures and do not use cloud fallback.
- Verified local inference through the router using Qwen3.5-4B (structured text) and Qwen3-VL-8B (actual image input).
- Added a read-only local vision description suggestion workflow in Gallery. It returns factual visual observations with model/provenance/confidence fields and an explicit suggested_not_verified state; it does not mutate knowledge.db.
- Hardened image preview grouping for collection assets: child folders receive independent candidate recommendations, and a multi-folder collection receives no arbitrary global hero image.
- Added 2D sprite semantic ranking for idle/default/stand frames and reduced the chance that a hurt/attack/death/protect frame becomes the collection preview. Small icons are retained as images but excluded from hero selection.
- Live verification on a real 2D collection returned three child groups and selected Idle.png separately for each. No global preview was assigned.
- Live description API verification confirmed the suggestion was generated by local Ollama and the asset DB row remained unchanged.
- The 3D model-serving endpoint and Command Center contextual viewer were rechecked with a real GLB file.
- No bulk classification, metadata writes, archive extraction, asset relocation, or batch generation was launched.

- The broader integration run exposed a stale Blender 5.3.0 AppX path and a missing trimesh dependency in the AutonomousPipeline virtual environment. The Blender resolver now discovers the installed 5.3.1.0 build, trimesh 5.2.2 was installed into the project venv and added to requirements, a temporary GLB optimizer smoke test passed, and the four-test Studio E2E suite passed.
## 9. Semantic calibration and dependency mapping (2026-12-09)

- Real CUDA sample verified SigLIP 2 and CLAP availability. CLAP natural-language candidate descriptions corrected the initial false positive on a metallic-clang sample and produced high-confidence matches for both sampled audio clips.
- SigLIP 2 theme descriptions improved the archer result, but a military character remained misclassified and the role classifier remained unreliable on that image. Image classification is therefore explicitly suggestion-only; do not treat relative softmax as calibrated truth.
- Single and batch retag commands now default to review-only; explicit --apply is required for writes. No sample or dependency scan modified knowledge.db.
- Added a bounded, read-only dependency mapper for models, texture channels, LOD naming families and companion folders. The Gallery editor exposes it in a dedicated Asset dependencies tab with evidence and confidence.
- Live endpoint test on soldier DM: six model files, three texture maps, two separate folder groups; SHA-256 before/after confirmed the database was unchanged.
- Validation: dependency mapper 3/3, semantic hardening 6/6, preview contract 4/4 (run in the environment containing ImageHash), E2E 4/4, and the isolated routing-hardening HTTP suite 10/10. A first broad test attempt used the ComfyUI environment, which lacks ImageHash; rerunning the preview-contract suite in the correct project environment passed.
- Gallery health and dependency endpoints return HTTP 200; inline JavaScript syntax checks pass. No commit or push was performed.

## 10. Description provenance and human review (2026-12-09)

- Added a bounded JSON sidecar ledger for local vision description suggestions; canonical asset metadata remains untouched.
- Captures suggestion ID, asset ID/name, image path, evidence modality, provider/model, latency, image dimensions, suggestion payload, UTC timestamp and review history.
- Gallery now supports approve-for-manual-use or reject. Approval is explicitly not metadata application; no auto-save is introduced.
- Validation: description provenance 3/3 and dependency mapper 3/3; Gallery health, suggestion-list endpoint and HTML all returned HTTP 200; both inline scripts passed Node syntax checks.

## 11. Expanded folder scan and routing resilience (2026-12-09)

- Added user-triggered deeper folder scans from Gallery. Limits are bounded to 1200 filesystem entries and 256 image validations, and the server rejects malformed limit values.
- The scan remains ordered to inspect model siblings and presentation/preview directories before texture/source/sample folders. Truncation is surfaced and no files are changed.
- Integrated shared HTTP error policy into the main Hybrid AI Router: respect Retry-After on 429, stop retries on authentication/billing and client errors, temporarily quarantine auth-failing providers, allow 5xx fallback, and redact secrets.
- Validation: 43 main regression tests passed; routing-hardening branch tests passed 10/10; Gallery inline JavaScript syntax and Python compilation passed.

## 12. Evidence-based asset dependency graph (2026-12-09)

- Strengthened dependency discovery with explicit textual glTF URI parsing for image and buffer resources. Only existing regular files under the same asset root are linked; remote/data/missing/traversal/symlink targets are ignored.
- Removed ambiguous same-folder texture linking. Filename matches require normalized channel-stripped family agreement, avoiding short-prefix false positives.
- Added conservative LOD, rig and animation companion candidates with evidence, while preserving read-only/review-required semantics.
- Added explicit dependency visibility and bounded deeper scans to Gallery's dependency panel.
- Real asset check (`Stellwerk A.gltf`) found 25 explicit dependencies from 27 scanned files; 3 model files and 19 textures across 2 folders. No database writes.
- Focused regression suite: 34/34 passed; Python and JavaScript syntax checks and diff whitespace validation passed.


## 13. Dependency integrity reporting and human relationship review (2026-12-09)

- glTF dependency audit now reports missing relative URIs, embedded data URIs, remote/external URIs, invalid entries/targets, out-of-root references, and unreadable/oversized JSON instead of silently dropping these cases.
- FBX dependency parsing is explicitly marked not implemented; the UI does not claim to have inspected FBX external media references.
- Added a deterministic relationship-candidate identity and a bounded atomic JSON review ledger at `Assets/_Pipeline/asset_relation_reviews.json`. Gallery now exposes per-edge source, target, relationship type, confidence and evidence, with approve/reject plus optional notes.
- Approval records a human decision only: it does not write `knowledge.db`, canonical asset metadata, or alter files. Duplicate/second decisions are rejected.
- Live Gallery server restarted to load the API additions. `GET /api/asset-dependencies` returned 25 candidates for `Stellwerk A.gltf` (25 explicit glTF references); review ledger initially empty.
- Validation: 39 focused regression tests passed; Python compilation, both inline Gallery scripts under Node syntax check, API health/HTML/dependency endpoints and invalid-review HTTP 400 passed.

- Follow-up parser expansion: GLB v2 JSON chunks are now parsed alongside textual glTF, with external URI resolution and missing-resource findings; binary/embedded buffer chunks remain recognized as embedded rather than falsely reported missing. Regression coverage includes a synthetic GLB v2 container.


## 14. Unity GUID dependency integrity audit (2026-12-09)

- Added `AutonomousPipeline/tools/asset_unity_dependency_audit.py`, a bounded, read-only scanner for Unity `.meta` GUID definitions and GUID references in `.prefab`, `.unity`, `.mat`, `.asset`, and controller files. It detects unique resolutions, missing GUIDs, ambiguous references and duplicate GUID definitions; Unity's built-in zero/fileID GUID is excluded from missing-reference noise.
- Exposed the scanner through `GET /api/unity-guid-audit?max_files=...` in Gallery. No `.meta`, prefab, scene, material or DB file is rewritten.
- Initial project scan: 2,536 Unity text/meta files; 1,304 GUID definitions; 9 distinct GUID references; 4 uniquely resolved; 4 unresolved external references (one built-in GUID excluded); 1,228 duplicate GUID groups. All 1,228 groups had byte-identical `.meta` copies in two mirrored library locations; no differing meta-content collision was found.
- This indicates duplicated package copies inside the Unity-visible Assets tree, not permission to delete either copy. Next step is to compare the corresponding payload files and determine which library location is canonical before preparing any consolidation plan.
- Regression suite: 42 tests passed, including synthetic resolved/missing/duplicate/built-in GUID cases.

- Follow-up payload comparison of the 500 collision groups surfaced in the audit: 498 pairs have identical payload bytes/tree content, 2 pairs have the payload present only in the first library location, and 0 pairs with differing payload content were found. Full detail is in `docs/UNITY_DUPLICATE_GUID_PAYLOAD_AUDIT.json`. This is evidence for a future deduplication/consolidation plan, not authorization to delete or move either copy.


## 15. Unity GUID graph and Gallery integration (2026-12-09)

- Unity GUID scanner now emits explicit source-to-target reference edges for uniquely resolved GUIDs, with confidence 1.0 and serialized-GUID evidence. Built-in/external GUIDs are separated from genuinely unresolved local references to avoid false-positive missing reports.
- Gallery dependency panel now includes an asset-scoped Unity GUID audit action and displays resolved edges, unresolved references and duplicate definitions. The API accepts an asset_id filter for the result view while retaining a bounded full-tree scan for GUID definitions.
- Live global scan returned HTTP 200: 2,536 files scanned, 22 resolved serialized reference edges, 4 unresolved GUIDs, 0 ambiguous reference GUIDs, 1,228 duplicate definition groups. The four unresolved GUIDs remain findings, not automatically classified as broken assets.
- DB hash unchanged; SQLite integrity check passed; asset count 3,131. Gallery health and both global/asset-scoped audit endpoints returned HTTP 200. Both Gallery inline scripts passed Node syntax checks. Focused cross-system regression suite: 42/42.
- No assets, `.meta`, prefabs, scenes, DB rows, or duplicate payloads were modified or removed.


## 16. 3D format structural health checks (2026-12-09)

- Added `tools/asset_format_health.py` with read-only structural checks for GLB v2 chunk boundaries/JSON, glTF JSON and external/embedded/missing/path-escape URIs, OBJ geometry and MTL presence, Collada XML structure, and FBX binary/ASCII format recognition. FBX is explicitly header-only because no full FBX parser is installed; no semantic claims are made for FBX.
- Added Gallery API `GET /api/asset-format-health` with bounded file count/size and optional `asset_id` scope. Added an action in the asset dependency panel to inspect the selected asset and display per-file status and findings.
- Actual sample scan: 300 files (bounded/truncated): 171 `valid_structure`, 110 `recognized_binary` FBX headers (not full parse), 19 `needs_review`; no files modified. Representative GLB, glTF, OBJ and DAE files passed structural checks; a representative FBX was correctly recognized as binary version 7200 with header-only support.
- Live API: global sample HTTP 200 (80 files); selected Stellwerk asset HTTP 200 (2 files, both valid structure). Gallery health HTTP 200.
- Added 5 format-health tests for GLB valid/corrupt lengths, glTF missing/embedded resources, OBJ missing MTL, FBX header-only honesty, and bounded read-only scans. Cross-system focused suite: 47/47 passed; Python compilation, Gallery inline JavaScript syntax, and `git diff --check` passed.
- Sample report: `docs/3D_ASSET_FORMAT_HEALTH_SAMPLE.json`.


## 17. glTF semantic cross-reference validation (2026-12-09)

- Expanded `asset_format_health.py` beyond JSON/GLB container checks: validates glTF cross-table indices across bufferViews/buffers, accessors, textures/images, material texture slots, mesh primitive accessors/materials, node mesh/skin/children, skin joints/inverse-bind accessors, animation sampler input/output and channel targets, and scene/default-scene node references.
- Findings are conservative `needs_review` diagnostics; no repair or source mutation is performed. FBX remains explicitly header-only.
- Added valid reference-graph and invalid-index regression cases. Full focused cross-system selection: 49/49 passed.
- Live Gallery API after restart: health, 250-file global format scan, selected-asset scan, and asset-dependency endpoint all HTTP 200. Current 250-file sample: 144 valid structure, 95 recognized FBX binary headers (not semantic parses), 11 needs review; bounded scan. Selected Stellwerk asset: 2 files, both valid structure.
- SQLite integrity check `ok`, 3,131 assets; database hash unchanged. Gallery inline JavaScript syntax and `git diff --check` passed. Updated sample report `docs/3D_ASSET_FORMAT_HEALTH_SAMPLE.json`.


## 18. OBJ/MTL and COLLADA validation expansion (2026-12-09)

- OBJ now checks positive and negative vertex/UV/normal indices, malformed faces, face corner counts, object/group/material declarations and mtllib paths. MTL checks common diffuse/normal/specular/opacity/displacement/decal maps, conservatively parses common options, and resolves local texture paths with traversal/symlink protection.
- COLLADA now checks float-array/accessor count/stride/offset bounds, image `init_from` references, primitive input sources, tuple widths, and polylist `vcount` consistency. This remains a structural validator, not a complete DAE semantic/runtime validator.
- Added regression fixtures for invalid OBJ indices, MTL missing normal texture, and DAE missing image/accessor overflow. Focused cross-system selection: 52/52 passed; Python compile and `git diff --check` passed.
- Gallery service restarted to load the updated read-only inspector. Live API checks and SQLite integrity/hash verification are recorded in the execution log; refreshed bounded sample `docs/3D_ASSET_FORMAT_HEALTH_SAMPLE.json`.
