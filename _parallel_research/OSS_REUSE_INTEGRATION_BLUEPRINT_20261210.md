# Open-Source Reuse & Integration Blueprint
**Prepared:** 2026-12-10  
**Scope:** Independent research track; intentionally outside `AutonomousPipeline`  
**Output location:** `G:\Games-dev\_parallel_research\OSS_REUSE_INTEGRATION_BLUEPRINT_20261210.md`

## 1. Executive decision

The platform should evolve as a **unified production control plane with replaceable specialist engines**, not as a monolith that reimplements every capability. Keep the existing central asset/knowledge layer authoritative. Treat ComfyUI, Blender-based processors, and other specialist tools as execution backends behind stable adapters.

The strongest reuse opportunities found in this research pass are:

1. **ComfyUI native HTTP + WebSocket API** — use it as the generation execution engine; add a thin adapter for submit/status/cancel/results/events.
2. **ComfyUI Manager** — reuse its package/node/model management capabilities; do not build a second custom-node manager.
3. **AssetFurnace** — evaluate as a separately installed 3D generation/finishing worker, not as code to merge wholesale.
4. **OpenAssetIO** — use as an interoperability design reference for stable asset identity and future host integrations; it is not an asset database or complete asset manager.
5. **AssetForge** — mine its 13-stage game-art workflow and independently pluggable stages; assess code-level reuse selectively only after testing.
6. **OpenGameForge** — borrow the concepts of reproducible runs, manifests, hashes and QA gates; do not adopt the repository as a production dependency in its current maturity state.

Two tempting candidates require caution:
- **Modelibr** has useful product features, but its repository declares Business Source License 1.1. Do not copy or embed its code until the exact additional-use grant and change-license date have been reviewed.
- **Assets2Godot** is GPL-2.0 and described as experimental/alpha. Treat it as a separate Godot-facing integration candidate, not code to fold into a differently licensed core without a compatibility review.

No repositories were cloned, no packages installed, no project services touched and no changes made to `AutonomousPipeline` during this research pass.

## 2. Candidate evaluation

| Candidate | What it contributes | License / maturity signal | Recommended treatment |
|---|---|---|---|
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | Workflow execution, queue, execution history, output retrieval, WebSocket progress | Existing engine; native HTTP/OpenAPI and WebSocket interfaces | **Integrate through an adapter.** Avoid replacing its executor. |
| [ComfyUI-Manager](https://github.com/Comfy-Org/ComfyUI-Manager) | Custom-node and model installation, enable/disable, snapshots, registry catalog | GPL-3.0; current README documents V3.38 protected-path migration | **Reuse as the manager.** Prefer supported CLI/API or its own UI; avoid copying code into core. |
| [AssetFurnace](https://github.com/AahishAbbani/assetfurnace) | Image/text-to-3D, mesh finishing, LODs, rigging, animation, Blender helpers, MCP, run manifests, provenance | Project code Apache-2.0; individual model weights/backends carry distinct licenses. Windows is listed as limited testing. | **High-priority isolated pilot.** Keep its Python environment and model cache separate; connect through a worker adapter. |
| [OpenAssetIO](https://github.com/OpenAssetIO/OpenAssetIO) | Host/manager interoperability; entity references, traits, resolution, publishing and relationships | Apache-2.0; active standard and ecosystem | **Adopt concepts first.** Consider a compatibility layer after the existing asset identity is understood. |
| [AssetForge](https://github.com/InFaNsO/AssetForge) | Thirteen-stage pipeline outline: concept, blockout, generation, retopo, UV, bake, texture, rig, animation, LOD, collision, export, validation | MIT; repository presents itself as an evolving Blender add-on / later MCP layer | **Selective research.** Reuse stage contracts and proven isolated utilities, not the whole project. |
| [OpenGameForge](https://github.com/joshbarros/open-game-forge) | Reproducible ComfyUI game-asset pipeline; manifests, quality gates and RunPod-oriented work | MIT; GitHub snapshot showed only 2 commits and 1 star during this pass | **Patterns only for now.** Too little maturity evidence for a core dependency. |
| [Modelibr](https://github.com/Papyszoo/Modelibr) | Self-hosted library for models, texture sets, HDRIs, sprites, sounds, projects and packs; browser previews | BSL-1.1; useful product reference but not an OSI-approved permissive license | **Feature reference / optional external evaluation only.** Legal review before source reuse. |
| [Assets2Godot](https://github.com/ikonnow/Assets2Godot) | Godot editor asset browser, local-drive index, Poly Haven / ambientCG / BlendKit providers, drag-and-drop import | GPL-2.0; explicitly experimental/alpha | **Optional Godot connector.** Do not merge into the platform core without license review. |
| [Prefect](https://github.com/PrefectHQ/prefect) | Python task orchestration, retries, caching, concurrency and run observability | Apache-2.0; current package requires Python 3.11+ | **Benchmark as an optional orchestration backend** only if existing job handling cannot meet requirements. |
| [Dagster](https://github.com/dagster-io/dagster) | Data-asset-oriented orchestration, lineage, sensors and a unified control plane | Apache-2.0; substantial ecosystem | **Do not add by default.** It is powerful but may be heavier and more data-platform-centric than this desktop-first production pipeline needs. |

### Important licensing distinction

A repository's software license does **not** automatically apply to:
- model weights and checkpoints;
- bundled image encoders or segmentation models;
- downloaded custom nodes and their dependencies;
- sample assets, textures and HDRIs;
- generated outputs, which may have separate terms from the upstream model.

AssetFurnace explicitly tracks backend/model licensing and emits provenance sidecars. This is a product capability worth preserving in our own pipeline, not a guarantee that every backend is unrestricted.

## 3. Practical architecture to target

### A. One control plane, multiple specialist workers

The central platform should own:
- asset identity and canonical metadata;
- projects, collections, approval state and provenance;
- workflow definitions and versions;
- job scheduling policy and resource reservations;
- the user-facing unified status and review experience.

Specialist workers should own only their domain execution:
- ComfyUI: image generation and node-based workflows;
- Blender: mesh operations, baking, export and validation;
- AssetFurnace pilot: optional 3D generation/finishing route;
- future workers: audio, video, engine-specific import/export.

A worker must not become a second source of truth for platform assets.

### B. Define one adapter contract before adding more engines

Recommended conceptual interface:

```python
class PipelineBackend:
    backend_id: str

    def health(self) -> BackendHealth: ...
    def capabilities(self) -> list[Capability]: ...
    def validate(self, spec: JobSpec) -> ValidationResult: ...
    def submit(self, spec: JobSpec, idempotency_key: str) -> JobHandle: ...
    def status(self, handle: JobHandle) -> JobStatus: ...
    def cancel(self, handle: JobHandle) -> CancelResult: ...
    def collect(self, handle: JobHandle) -> list[ArtifactManifestEntry]: ...
```

The exact code shape is intentionally left for implementation after the other agent's current architecture audit. The contract matters more than the class syntax.

Every adapter should expose:
- health and version detection;
- declared capabilities, not assumptions;
- validation before submission;
- idempotent submission;
- normalized states: queued, starting, running, succeeded, failed, cancelled, interrupted;
- progress and stage information when available;
- cancellation and timeout behavior;
- artifact collection without automatically publishing into the canonical library;
- structured errors and logs.

### C. Use reproducible job and artifact records

Each run should preserve:
- job ID, backend ID and backend version;
- workflow ID and immutable workflow version/hash;
- input asset IDs and cryptographic hashes;
- parameters, seed and relevant environment fingerprint;
- model/checkpoint identifiers and their license metadata;
- per-stage start/end/duration and attempt count;
- output file hashes, roles, formats and parent-child relationships;
- QA results and explicit human approval status.

A retry should resume only where the backend supports safe checkpointing. Otherwise create a clearly linked new attempt. Never pretend a partially executed external job is resumable when the engine cannot guarantee that.

### D. Keep scratch and canonical assets separate

Use a staging boundary:
1. Worker writes into a job-specific scratch/output directory.
2. Adapter inventories outputs and computes hashes.
3. Validation checks paths, file type, size, readability and expected outputs.
4. QA and human review happen in staging.
5. Only an explicit publish/accept action promotes output into the canonical asset library.

Do not overwrite an existing asset merely because a worker reused its filename. Prefer content-addressed identity plus a stable logical asset ID and version lineage.

### E. Resource coordination

Generation and 3D tasks can compete for GPU memory. A unified scheduler should reserve resources by declared requirements:
- GPU device and VRAM class;
- CPU thread budget;
- RAM estimate;
- disk-space estimate;
- exclusive-resource locks for operations that cannot safely overlap;
- priority and user override.

The scheduler should prevent two heavy GPU jobs from starting simultaneously when available memory cannot support them. CPU-only semantic search should remain independently available where possible.

## 4. Integration priorities

### Priority 0 — high value, low architectural disruption

**P0.1 — ComfyUI execution adapter**
- Connect to the native prompt submission endpoint.
- Track prompt IDs and queue/history state.
- Subscribe to WebSocket execution events.
- Retrieve generated files through the supported view/output API.
- Normalize outputs into the platform's staging area.
- Add timeouts, disconnect recovery and duplicate-submit protection.

**P0.2 — ComfyUI environment inventory**
- Detect the installed ComfyUI version and Manager version.
- Read snapshots and registry metadata where supported.
- Surface node/model missing dependencies before job submission.
- Do not auto-install arbitrary Git URLs or run arbitrary pip actions without explicit trusted policy and user approval.

**P0.3 — Provenance manifest**
- Create a versioned JSON manifest for every generated or transformed asset.
- Record all available model/backend/software versions and license references.
- Include input/output hashes and stage timings.
- Make missing provenance explicit rather than silently inventing it.

**P0.4 — Blender worker boundary**
- Run Blender operations in a separate process with explicit input/output paths.
- Make each transformation stage independently callable and testable.
- Use deterministic validation/export stages where possible.
- Keep crash recovery and process timeouts outside Blender itself.

### Priority 1 — meaningful expansion

**P1.1 — AssetFurnace isolated pilot**
- First validate its Windows path on a disposable test asset and separate Python environment.
- Do not use the one-line remote installer blindly; inspect installer actions and pin a reviewed commit/tag.
- Keep model weights outside the project repository and outside canonical asset folders.
- Select one backend whose license and hardware requirements fit the target machine.
- Test image-to-3D, finish/LOD, GLB export, Blender helper invocation and provenance manifest.
- Compare output quality, runtime, disk use and memory against the current pipeline.
- Only then expose it behind a backend adapter.

**P1.2 — Asset identity compatibility**
- Keep the existing platform asset IDs as authoritative.
- Introduce an optional OpenAssetIO-compatible reference/trait layer as an adapter, not a database migration.
- Map only stable, proven fields first: identifier, display name, media type, location/URI, version, relationship, provenance.
- Do not let an external tool's path become the platform's permanent identity.

**P1.3 — Job orchestration decision**
- First determine whether the existing Control Center/service can support retries, concurrency limits, history and durable state.
- If it cannot, run a small Prefect proof-of-concept on non-destructive test jobs.
- Choose Dagster only if asset dependency/lineage orchestration is a dominant requirement.
- Do not deploy both.

### Priority 2 — optional product surfaces

- Evaluate Modelibr by deploying it separately with synthetic test assets; assess its UX and data model, but do not import its code until BSL-1.1 terms are reviewed.
- Evaluate Assets2Godot only as a Godot-specific user-facing provider/import plugin.
- Mine OpenGameForge's run manifests and quality gates, but independently implement only the patterns that pass review.
- Review AssetForge stage code one stage at a time; require tests and license attribution for every copied or adapted portion.

## 5. Security and operational safeguards

1. Pin reviewed versions/commits for every external component. Do not track `main` as a production dependency.
2. Record source URL, commit hash, license, downloaded model license, review date and update owner.
3. Do not execute remote install scripts via `curl | bash` or PowerShell pipe-to-exec without inspection.
4. Keep custom-node installation disabled or approval-gated by default. An install operation can execute arbitrary code and pull transitive dependencies.
5. Keep ComfyUI network exposure loopback-only unless authentication, access control and the current security posture have been verified.
6. Treat workflow JSON, node metadata, prompts and downloaded assets as untrusted inputs.
7. Preserve current user data, database contents and uncommitted Git work. All pilots should use isolated environments, scratch directories and test assets.
8. Do not auto-promote, delete or replace canonical assets during a pilot.
9. Produce a rollback procedure before changing any installed worker or dependency.

ComfyUI Manager V3.38 moved its own configuration into a protected user path and requires a compatible ComfyUI System User API for that protection. Existing snapshots should be inspected before migration/restoration; do not assume every old snapshot is trustworthy.

## 6. Proposed pilot acceptance criteria

A pilot is accepted only when all criteria below are met:

- [ ] It can be installed and removed without modifying the core project environment.
- [ ] It reports exact backend version and hardware requirements.
- [ ] It can validate prerequisites before starting a long job.
- [ ] It can submit a job with an idempotency key.
- [ ] Progress survives a UI refresh or Control Center restart.
- [ ] Interrupted network observation does not cause duplicate generation.
- [ ] Outputs land in a job-scoped staging directory.
- [ ] Every output has a hash and provenance entry.
- [ ] License metadata is attached to the relevant backend/model, not guessed from the repository license.
- [ ] Failure, cancellation and retry paths are tested.
- [ ] Existing assets and the central database remain unchanged until explicit promotion.
- [ ] A reviewer can reproduce the run from its manifest, subject to model determinism and hardware constraints.

## 7. Open-source links and evidence

- OpenAssetIO repository: https://github.com/OpenAssetIO/OpenAssetIO  
  Docs: https://docs.openassetio.org/  
  Key point: interoperability API for host/manager communication; not an asset manager or database. Apache-2.0.

- ComfyUI repository: https://github.com/Comfy-Org/ComfyUI  
  API example: https://github.com/Comfy-Org/ComfyUI/blob/master/script_examples/websockets_api_example.py  
  OpenAPI: https://github.com/Comfy-Org/ComfyUI/blob/master/openapi.yaml  
  Key point: native HTTP + WebSocket execution lifecycle can be wrapped by a thin adapter.

- ComfyUI Manager: https://github.com/Comfy-Org/ComfyUI-Manager  
  Migration guide: https://github.com/Comfy-Org/ComfyUI-Manager/blob/main/docs/en/v3.38-userdata-security-migration.md  
  License file: https://github.com/Comfy-Org/ComfyUI-Manager/blob/main/LICENSE.txt  
  Key point: useful manager, GPL-3.0; treat as external software/service boundary and verify its security/version requirements.

- AssetFurnace: https://github.com/AahishAbbani/assetfurnace  
  Key point: Apache-2.0 project code, multiple backends and helper pipelines, but distinct model/weight licenses and limited Windows testing.

- AssetForge: https://github.com/InFaNsO/AssetForge  
  Key point: MIT; useful 13-stage game-art production map, but assess its actual implementation and tests before selecting code.

- OpenGameForge: https://github.com/joshbarros/open-game-forge  
  Key point: MIT; reproducibility/QA design patterns are interesting, but repository maturity signals are currently weak.

- Modelibr: https://github.com/Papyszoo/Modelibr  
  Key point: compelling self-hosted library feature set; Business Source License 1.1 needs legal review.

- Assets2Godot: https://github.com/ikonnow/Assets2Godot  
  Key point: GPL-2.0 Godot plugin; experimental/alpha, better treated as an optional engine integration.

- Prefect: https://github.com/PrefectHQ/prefect  
  Key point: Apache-2.0 task orchestration; current Python package baseline is 3.11+.

- Dagster: https://github.com/dagster-io/dagster  
  Key point: Apache-2.0 asset-centric orchestration and lineage; evaluate complexity before adoption.

## 8. What this research pass delivered — and did not do

**Delivered**
- Candidate ranking and reuse strategy.
- Preliminary license/maturity risk screen.
- Proposed adapter contract and provenance/job model.
- Staged integration plan and pilot acceptance checklist.

**Not done**
- No cloning, installation, dependency changes or code integration.
- No inspection or review of the other coding agent's in-progress changes.
- No edits to `G:\Games-dev\AutonomousPipeline`, `knowledge.db`, project assets or existing docs.
- No Git commit or push.

**Next independent action after the coding agent finishes:** compare its architecture findings with this blueprint, then choose one isolated P0/P1 pilot that does not overlap its modified files.
