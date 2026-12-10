# Games-dev Portal & Application Integration Map

**Purpose:** define one clear responsibility for every UI surface and prevent duplicate workflows.
**Audited:** 2026-12-08 against current source files and local service layout.

## 1. Canonical user-facing surfaces

| Surface | Entry point | Owns | Must not duplicate |
|---|---|---|---|
| **Games-dev Command Center** | `http://127.0.0.1:8787/` ? served by `AutonomousPipeline/control_center.py`, UI source `AutonomousPipeline/studio_dashboard_ui.py` | Operational home: repair queue, generation/AI tasks, ComfyUI templates, service/MCP status, service actions and job progress | Detailed asset browsing, per-asset manual image editing, duplicate catalogues |
| **Asset Library / Gallery** | `http://127.0.0.1:8765/GALLERY.html` ? `Assets/GALLERY.html` + `Assets/_Pipeline/studio_gallery_server.py` | Canonical asset-facing UI: browse/search, filters, QA/prep queues, image agent, per-asset editor, image editing, selected 3D model preview, asset history, Unity export selection | Service lifecycle management, global resource orchestration, generation template management |
| **ComfyUI** | `http://127.0.0.1:8188/` | Specialized graph editor and image/texture generation runtime | Library metadata, canonical asset records, general service dashboard |
| **Architecture visualizer** | `Assets/ARCHITECTURE_VISUAL.html` and `docs/PROJECT_ARCHITECTURE_EXPLAINER.html` | Read-only explanation and diagrams | Operational controls or live data authority |

The active `/` page on port 8787 is the four-tab UI in `studio_dashboard_ui.py`: `repair`, `generate`, `templates`, `services`. `control_center.py` also contains an older seven-section HTML template (`overview/assets/generation/pipeline/resources/services/settings`), but its current `/` handler imports and serves `UNIFIED_HTML_PAGE` from `studio_dashboard_ui.py`. Treat the embedded seven-section markup as legacy/unserved until routing proves otherwise; do not add new functionality to it or remove it during this stage.

## 2. Supporting applications inside Assets

### FileOrganizer ? specialized sidecar, not a second primary library UI

`Assets/FileOrganizer` is a substantial independent project (Python core and WinUI/PyQt front ends). The Games-dev Gallery already calls it through `Assets/_Pipeline/integrations/fileorganizer_tools.py` for:
- SHA-256 / perceptual duplicate scans;
- cleanup scans (read-only by default);
- preview/apply extension routing;
- CLIP visual index and nearest-image search;
- provenance inspection, quality gate and audio metadata scans;
- Watch/USN and FTS5 integration.

**Integration rule:** retain FileOrganizer's specialist engines behind the wrapper. Do not surface a second full file-organizer navigation inside the Gallery. Expose its capabilities contextually (duplicates, cleanup, provenance, visual similarity) and preserve preview-first/apply-explicit safety.

### SenseTree ? optional semantic file explorer

`Assets/SenseTree` is a separate Tauri 2 + React/Rust desktop application with its own crawler, queue, SQLite catalogue, LanceDB chunks, hybrid retrieval and reviewed file-operation plans. It is not the same index or database as `knowledge.db`, and it is not currently the canonical Gallery UI.

**Integration rule:** do not point it at the whole asset library or run a second full embedding/indexing job by default. First evaluate a bounded read-only connector or shared search protocol; preserve its own data store and its explicit reviewed-operation model. It may later be offered as an advanced search/explorer surface, not silently merged into the Gallery.

## 3. Existing navigation and corrected route

- Command Center already links to Gallery at `http://127.0.0.1:8765/GALLERY.html`.
- Gallery already links back to Command Center at `http://127.0.0.1:8787/`.
- Gallery's generation shortcuts previously used `/#generation`, which belongs to the old embedded template. The live dashboard tab ID is `generate`; both Gallery links were corrected to `/#generate`.
- ComfyUI remains a separate specialist surface linked from both main pages.

## 4. Shared-service ownership

| Concern | Authority | Consumers |
|---|---|---|
| Asset identity, path, classification, preview, QA, manual lock | `Assets/_Pipeline/knowledge.db` via `studio_core.py` | Gallery, image agent, pipeline tools, Control Center summaries |
| Asset browsing/editor and 3D model file resolution | Gallery API on 8765 | `GALLERY.html`, future editor modules |
| Jobs, operational status, service control, resource preflight | Control Center API on 8787 + `AutonomousPipeline/tools/resource_orchestrator.py` | Command Center and future contextual actions |
| Shared GPU mutual exclusion | `AutonomousPipeline/tools/gpu_guard.py` | Heavy local workers, including semantic classification |
| LLM/model routing | Hybrid Gateway on 8788 | AI agents and provider-aware tools |
| Search facade | `Assets/_Pipeline/unified_search.py` | Gallery search; composes FTS5, txtai service and scene BM25 with provenance |
| FileOrganizer specialist tools | `integrations/fileorganizer_tools.py` | Gallery/API workflows; preview-first |

Do not let pages write directly to one another's private state. Cross-page actions should call the owning service API and carry `asset_id`, `job_id`, source page, operation, dry-run/approval state and correlation ID. Use a shared job/asset contract rather than duplicating SQLite writes in UI code.

## 5. Recommended implementation sequence

1. **Navigation and identity (started):** fix stale route anchors, use stable asset IDs, and ensure every page can return to the canonical Command Center/Gallery.
2. **Capability map:** expose each tool once, under the page that owns the task; contextual links may deep-link to the relevant asset or queue.
3. **Shared job contract:** unify `job_id`, `asset_id`, stage, progress, status, error codes, evidence, resource profile, timestamps and cancellation/undo metadata.
4. **Asset workbench:** Gallery owns the per-asset editor, 2D/3D preview, metadata and issue timeline; Control Center launches work and shows aggregate progress.
5. **Search and specialist connectors:** retain `unified_search` as the Gallery search facade; FileOrganizer and SenseTree contribute through bounded adapters, not competing catalogues.
6. **Regression gate:** verify links and deep-links, API contracts, manual locks, preview-first operations, GPU ownership and service-unavailable behavior after every stage.

## 6. Inventory scope and caveats

`ASSET_LIBRARY_FILE_INVENTORY.json` is a targeted, dated file/extension inventory of the main asset categories and code roots. It excludes common generated caches/build directories. It is not a semantic inspection of every individual asset, and its extension totals should be used for workload planning, not as a claim that every file has been validated.

The inbox currently contains `.crdownload` partial downloads. They must remain unprocessed until the browser finishes the downloads and the files have stable final names/sizes. Do not move or extract them as part of normal intake.

The inventory found large heterogeneous populations across 2D, 3D, animation, audio, texture/material and engine/package folders. The next audit should process them by track and file format, beginning with manifests, sidecar metadata, archive contents and dependency relationships; it should not recursively feed every file to a single image classifier.

## 7. Non-goals for this stage

- Do not merge SenseTree or FileOrganizer repositories into the Games-dev root.
- Do not delete old embedded dashboard markup until its callers, tests and history are checked.
- Do not launch full-library reindexing, thumbnail regeneration, Hunyuan paint or archive extraction as a side effect of inventory.
- Do not change asset license fields; the license audit remains deferred by user direction.
- Keep `work/routing-hardening-20261208` isolated and untouched.


## Implemented cross-portal asset/job context (studio-job-v1)

- Shared contract adapter: `AutonomousPipeline/tools/studio_contracts.py`. It creates an `asset_context` with `asset_id`, `asset_name`, `source_page`, `operation`, `correlation_id`, `dry_run`, and `approval_state`.
- Gallery `GET /api/browse` now returns this context alongside image validation and near-duplicate groups. The asset editor exposes a contextual link to Command Center using the same `asset_id` and `correlation_id`.
- Command Center `/?asset_id=...&asset_name=...&correlation_id=...#repair` opens the Repair tab and starts a read-only smart inspection. Its `/api/repair/inspect` response returns the same context envelope. The active Generate hash accepts both `#generate` and the legacy `#generation`.
- Existing persistent `studio_job_runner` JSON records are normalized on write and read; no new SQLite table or migration was introduced. The additive fields include `job_id`, `operation`, `source_page`, `correlation_id`, `dry_run`, `approval_state`, `stage`, `progress`, `error_detail`, `evidence`, `resource_profile`, timestamps, and `contract_version`.
- `cancel_supported` and `undo_supported` remain false unless a concrete handler is implemented; the contract does not claim those actions exist. `asset_id` is now captured by mesh cleanup, Rigify, PBR, mesh optimization, material prep, QA repair, and LocalAI asset jobs; batch jobs preserve `asset_ids` (and set `asset_id` only for a single-item batch). Prompt-only generation jobs correctly have no asset identity.


## 8. Contextual 3D preview and stale gallery-reference cleanup (2026-12-08)

- The Gallery asset editor retains its interactive 3D preview for GLB/GLTF and Online3DViewer-compatible formats.
- When Gallery opens Command Center with an asset_id, the Repair page now shows a contextual 3D viewer for that same asset. It resolves the model through Gallery's /api/model-file endpoint and serves the selected model from the canonical Assets root; no model copy or conversion is performed by preview.
- Missing/invalid gallery image-list entries were removed from assets.gallery_imgs_json only after verifying that each referenced path did not resolve to an existing file inside Assets. No asset files or preview_rel values were deleted or rewritten.
- Cleanup evidence: docs/IMAGE_PREVIEW_REFERENCE_CLEANUP_20261208.json; pre-change database backup: Assets/_Pipeline/knowledge.db.pre_broken_gallery_cleanup_20261208.bak.
- ai_router.route_and_call(force_route=local) now fails closed instead of silently sending a local-only request to a cloud provider. Cloud fallback remains available for automatic routing and explicit cloud routing.

- Repair jobs dispatched by Command Center now persist the incoming source page, operation, correlation ID, dry-run/approval state, and single/multi-asset identity through the existing job runner record. Gallery-originated deep links carry their original correlation ID into subsequent repair actions; jobs without an asset retain page/operation correlation without inventing an asset ID.

- Folder image discovery now traverses files in a stable priority order: model-stem siblings and named preview/render/hero candidates first, then ordinary images, sprite/contact sheets, and finally texture/data maps and promotional material. Preview and image-check limits remain explicit in the API response; truncation remains visible and no files are changed by scanning.

- Cross-portal navigation is now bidirectional for the selected asset: Gallery opens Command Center with asset ID/correlation ID, and the Command Center 3D workbench links back to Gallery using the same asset and correlation ID. Gallery's browse endpoint accepts that inbound correlation ID so the context survives the round trip.

## 9. Local vision suggestions and collection-aware previews (2026-12-09)

- Ollama is live at 127.0.0.1:11434. The AI router was corrected so force_route=local still respects the shared GPU lock, minimum free-RAM gate, and Ollama health; it fails closed and never falls back to cloud for a pinned-local request.
- A real local-only text inference smoke test passed with Qwen3.5-4B; a real image inference passed with Qwen3-VL-8B.
- Gallery now exposes POST /api/describe-suggest. It validates that the selected image is a regular file inside the selected asset folder and the library root, then requests a local Ollama vision description. The result is returned as suggested_not_verified with actual_image_pixels evidence. It is not written to knowledge.db.
- The Gallery editor has a local-vision suggestion action. Suggestions remain visible for review and are not treated as verified metadata.
- Preview selection now groups images by immediate child folder. A multi-folder collection has no global recommended_preview; each child folder has its own recommendation. The Gallery editor does not auto-load the first arbitrary image when the collection has multiple groups.
- 2D preview ranking prefers idle/default/stand frames over attack/hurt/death/protect frames and excludes very small icon-like images from hero selection. Sprite-sheet group recommendations were verified live on Skeleton Pixel Art Sprite Sheets: three child groups, each selecting Idle.png, with no collection-wide hero.
- A live API test verified that local description suggestions are returned with persisted=false and that the corresponding asset DB row hash remains unchanged.
- The existing 3D viewer path was rechecked: Gallery's model-file API returned Stellwerk_A_game_ready.glb and the served bytes had the GLB glTF magic header; Command Center includes its contextual 3D viewer and return-to-Gallery link.

- Mesh optimizer environment was repaired after the expanded E2E run exposed a stale Blender AppX patch-version pin and a missing trimesh dependency in the AutonomousPipeline venv. Blender resolution now discovers installed 5.3.x AppX builds (the machine has 5.3.1.0), and AutonomousPipeline requirements now include trimesh>=5.2.2. The active venv installed trimesh 5.2.2.
- A temporary cube GLB passed a real xatlas/trimesh optimize/export smoke test; output was created only in a temporary directory. The full four-test studio E2E integration suite then passed.
## Semantic inference calibration and asset dependency inspection (2026-12-09)

- The active ComfyUI Python environment supplies PyTorch 2.7.1+cu128, Transformers, librosa and soundfile; the RTX 5060 is available. The lighter AutonomousPipeline environment remains free of PyTorch.
- A bounded real-content sample ran through SigLIP 2 and CLAP on CUDA. CLAP identified a monster growl (99.6%) and metallic clanging (99.1%) after replacing broad labels with natural audio descriptions.
- SigLIP 2 showed material disagreement on a military character image and remains review-only. Image results expose actual-pixel evidence, relative-candidate score semantics, raw sigmoid score and suggested_not_verified state.
- Semantic single-record and batch persistence now require explicit approval (--apply); the default path is review-only. The database SHA-256 remained unchanged during the sample.
- Added AutonomousPipeline/tools/asset_dependency_mapper.py and a Gallery editor tab backed by GET /api/asset-dependencies. It groups models by physical folder, detects LOD filename families and texture-map channels, and labels companion-folder evidence. Symlinks/out-of-library paths are rejected, scans are bounded, and no DB/filesystem mutation occurs.
- Live Gallery API validation on soldier DM detected six model files, three texture maps and two folder groups. The API returned persisted=false; the database hash remained unchanged.
- The editor dependency tab is a read-only suggestion surface; it does not yet create canonical DB relationships. Human review is required before persistent relationships are introduced.

## Description provenance and review workflow (2026-12-09)

- Successful local Ollama vision suggestions are recorded in `Assets/_Pipeline/description_suggestions.json` with a unique suggestion ID, asset/image reference, actual-pixel evidence modality, provider/model, latency, image dimensions, confidence-bearing suggestion payload, UTC creation time, and review history.
- Gallery exposes approve-for-manual-use and reject actions. Review decisions are one-way to avoid silent overwrites.
- Approval does not update canonical `assets` metadata; it only records a human review decision. A separate explicit metadata-apply flow remains future work.
- The ledger uses bounded records and atomic file replacement; it is separate from `knowledge.db`.
- API: `GET /api/description-suggestions` and `POST /api/description-suggestion-review`.
- Tests cover provenance persistence, review decisions, duplicate review rejection, and invalid decision rejection.

## Expanded inventory scan and shared HTTP routing policy (2026-12-09)

- Gallery folder scans now accept bounded scan_limit (40?1200) and image_check_limit (16?256) parameters. When a scan is truncated, the editor offers a Continue deeper scan action that increases both limits while retaining model/presentation-first directory ordering.
- Live API checks confirmed the requested limits are clamped to the safe maxima; a representative asset scan completed without truncation (16 entries, 6 image checks).
- The main Assets/_Pipeline/ai_router.py now consumes the shared AutonomousPipeline/tools/routing_policy.py HTTP classifier and secret redaction helpers. HTTP 429 honors Retry-After and suppresses provider rotation; 401/402/403 trigger a 10-minute provider cooldown and stop fallback; 5xx/network errors can fall back. Error strings are redacted before returning.
- Main router tests cover 429, 403, 503 fallback and secret redaction. The isolated routing-hardening regression suite remains green; the full main regression selection passed.

## Dependency graph: explicit glTF references and conservative companion detection (2026-12-09)

- Dependency discovery now reads external URI references from textual `.gltf` JSON (images and buffers), resolves paths relative to the glTF file, and accepts only existing regular files contained inside the asset root. Data URIs, remote URIs, traversal/out-of-root references, missing files and symlinks are excluded. These edges are marked `explicit_gltf_uri_reference` with confidence 1.0.
- Model-family texture matching now strips known channel suffixes and requires complete token-family equality/prefixes with at least two tokens; the ambiguous same-folder fallback was removed after a regression test exposed false positives (`A.fbx` vs `AB_Normal.png`).
- Filename-derived rig/animation candidates and LOD family members are surfaced separately and remain review-only. No relationship is persisted or applied.
- Gallery dependency panel shows explicit glTF file references, texture candidates, LOD families, rig/animation candidates, and bounded Continue scan for large folders.
- Live validation on `Stellwerk A.gltf`: 27 scanned files, 3 models, 19 texture files, 25 explicit glTF references (24 images + 1 buffer), 2 folder groups, no truncation. All 25 referenced paths resolved inside the asset root.
- Validation: dependency/provenance/preview/routing/job-context focused regression selection passed 34/34; Python compilation, Gallery JavaScript syntax and `git diff --check` passed. SQLite remained `ok` with 3131 assets and unchanged hash.



## Dependency relationship review (2026-12-09)

- `GET /api/asset-dependencies` now returns stable `relation_candidates` containing source/target paths, type, confidence, evidence and deterministic IDs, alongside the dependency audit.
- `GET /api/asset-dependency-reviews` reads the human-decision sidecar; `POST /api/asset-dependency-review` records one-time approve/reject decisions.
- Sidecar: `Assets/_Pipeline/asset_relation_reviews.json`. It is atomically written and bounded; it is not a canonical relationship store. No DB schema migration or canonical metadata write occurs.
- glTF unresolved/embedded/remote references are exposed as findings. FBX external dependency parsing remains explicitly unsupported until a reliable parser is integrated.
- Gallery's Asset dependencies panel renders review controls and restores prior decisions after rescanning.

- Follow-up parser expansion: GLB v2 JSON chunks are now parsed alongside textual glTF, with external URI resolution and missing-resource findings; binary/embedded buffer chunks remain recognized as embedded rather than falsely reported missing. Regression coverage includes a synthetic GLB v2 container.


## Unity dependency audit

- Gallery endpoint `GET /api/unity-guid-audit?max_files=10000` runs a bounded, read-only project scan of Unity GUID definitions and references.
- Implementation: `AutonomousPipeline/tools/asset_unity_dependency_audit.py`; report snapshot: `docs/UNITY_GUID_REFERENCE_AUDIT.json`.
- Reports unique and unresolved GUID references, duplicate/ambiguous GUIDs and byte-identical `.meta` duplicates. The scan is diagnostic only and never edits Unity assets.

- Duplicate GUID payload comparison snapshot: `docs/UNITY_DUPLICATE_GUID_PAYLOAD_AUDIT.json` (498 identical payload pairs, 2 second-copy payloads missing, no divergent payload pairs among the 500 audited collision groups).

- The Gallery Asset dependencies panel now exposes a Unity GUID audit action for the selected asset. It renders resolved serialized GUID edges and unresolved/duplicate findings; the scan remains read-only.

- Gallery selected-asset panel now exposes 3D structural health inspection through `/api/asset-format-health`; read-only checks cover GLB, glTF, OBJ, DAE and FBX header recognition with bounded scans.
