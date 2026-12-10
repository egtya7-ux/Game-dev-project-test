# External Repository Source-Code Audit
**Prepared:** 2026-12-10  
**Repositories:** AssetFurnace, AssetForge  
**Working copy:** `G:\Games-dev\_parallel_research\vendor`  
**Boundary:** Isolated research only; no changes to `AutonomousPipeline`.

## 1. Snapshot and inspection method

| Repository | Checked-out commit | Commit date shown by Git | Tracked files | Test modules found |
|---|---|---:|---:|---:|
| AssetFurnace | `66fd0d9d14ce004770322949a77493b33b136d08` | 2026-11-01 | 628 | 186 |
| AssetForge | `6f9daed3cdd44f37020cec798f4ffc4d053e6fdd` | 2026-10-06 | 100 | 8 |

Checks performed:
- Shallow clones into the isolated research directory.
- Inspected top-level structure, source modules, README/specification/development plan, license files and selected tests.
- `python -m compileall` completed successfully for both repositories.
- A small AssetForge smoke test confirmed that `AssetState` JSON serialization round-trips and initializes all 13 declared stages.
- The machine's Python is 3.11.0, but `pytest` is not installed. Therefore the upstream pytest suites were **not run**. No packages were installed to make them run.
- Both cloned working trees were clean after inspection/compile checks.

## 2. AssetFurnace — code-level findings

### 2.1 Provenance and license policy: strongest candidate

Source: `image_to_3dlab/provenance.py`.

This is materially more sophisticated than a generic "save parameters to JSON" feature. The inspected implementation includes:
- SHA-256 hashes for input, output and optional source manifest.
- Run IDs and UTC timestamps.
- Explicit license profiles per backend/model family.
- Classifications such as commercial-clear, commercial-conditional, territory-restricted and unverified.
- Policy gates based on the declared use case, distribution intent and whether conditional models are permitted.
- Exact model-identity checks; an unknown model identity is labelled unverified rather than inheriting a known backend's license.
- Component records for relevant dependencies such as image encoders and background-removal models.
- Package versions, backend repository commit and the parent pipeline commit.
- A dirty-working-tree indicator, because an upstream commit SHA alone does not reproduce modified code.
- A JSON sidecar adjacent to the generated output.

**Recommendation:** adopt this provenance *data model and policy approach* as a reference. Extend the platform's own existing metadata contract rather than creating a parallel database. Keep code attribution if any implementation is copied under Apache-2.0 terms; preserve the upstream NOTICE file and document modified files.

**Important nuance:** these profiles are AssetFurnace's implementation of its own license review. They must not be copied blindly as our legal policy. Model weights and individual components need their own current license verification.

### 2.2 Windows process lifecycle: highly reusable engineering pattern

Source: `image_to_3dlab/processes.py`.

This module addresses real Windows process-control problems:
- Starts jobs in dedicated process groups.
- Uses Windows Job Objects and kill-on-job-close semantics so child processes do not survive a stopped server.
- Uses `taskkill /T` for process-tree termination.
- Tracks PID records with an owner PID to distinguish an orphaned worker from a process still owned by another live server.
- Checks executable identity before treating a PID as one of its workers, reducing the risk of killing an unrelated process after PID reuse.
- Has platform-specific handling instead of assuming POSIX `killpg` works on Windows.

**Recommendation:** this is one of the best candidates for a focused technical adaptation if the current platform's worker shutdown/reconciliation logic is incomplete. Before adopting it, review its tests and upstream attribution; do not transplant the entire application.

### 2.3 MCP integration: useful boundary, not a whole-system dependency

Source: `image_to_3dlab/mcp_server.py`.

The MCP server is deliberately a thin control layer over the studio's own HTTP API. It does not reimplement every generation or finishing action. It also distinguishes agent-safe operations from actions reserved for a person, such as deleting assets, renaming items or installing software without approval.

Observed tool surface includes:
- status, list engines, list moves, create and continue;
- run status and cancellation;
- asset and version listing;
- previews and model information;
- rigging/skin operations;
- Blender helper discovery;
- explicitly gated backend installation.

**Recommendation:** reuse the architectural pattern: one API/business-logic path, with UI and agents as separate clients. If the central platform later exposes MCP tools, those should call the same service-layer functions as the Control Center, not duplicate business logic.

### 2.4 ComfyUI adapter: useful example, too small for the platform scheduler

Source: `image_to_3dlab/comfyui_backend.py`.

The inspected client does the following:
1. Checks server availability through `system_stats`.
2. Uploads an image through `upload/image`.
3. Patches a selected `LoadImage` node in an API-format workflow JSON.
4. Submits the workflow through `prompt`.
5. Polls `history/{prompt_id}` until a history entry appears or the timeout expires.
6. Selects the first returned file with a supported 3D extension and downloads it through `view`.

This is a good compact example for single-run interoperability, but it is not a full production control-plane adapter:
- no WebSocket event stream in this implementation;
- no explicit cancel flow;
- no idempotency key or duplicate-submission guard;
- no durable local job ledger;
- no robust restart/reconnect reconciliation;
- no multi-output classification beyond selecting the first compatible file;
- no central resource reservation or retry policy.

**Recommendation:** implement the central ComfyUI integration against ComfyUI's native HTTP + WebSocket APIs. Borrow only useful validation and file-selection patterns from this module. Do not treat this adapter as proof that a production job scheduler is solved.

### 2.5 Dependency and platform constraints

The inspected root `requirements.txt` includes broad requirements such as PyTorch, torchvision, requests, rembg, NumPy, ONNX Runtime, trimesh, SciPy, OpenCV and MCP. There is not a root `pyproject.toml` in the checked-out tree. Individual backends maintain additional environments and substantial model downloads.

The README explicitly describes Windows as limited testing. Some upstream model paths are Linux/NVIDIA-oriented or Mac/Apple-Silicon-specific; the existence of a Windows installer does not mean every backend is available on Windows.

**Recommendation:** only test via a separate virtual environment and scratch model cache. A process/HTTP/MCP boundary is much safer than importing its ML dependency tree into the platform's Python environment.

## 3. AssetForge — code-level findings

### 3.1 A useful 3D pipeline core architecture

The repository separates:
- `assetforge/core`: Blender-independent pipeline contracts and orchestration;
- `assetforge/blender_addon`: Blender UI, operators and Blender-specific backends;
- `assetforge/core/backends`: model/API backends and stub implementations;
- `mcp_server`: agent-facing tools;
- `tests`: core and backend tests.

The project specification explicitly states that core should not import `bpy`. That is a valuable separation: the pipeline contracts can be tested with regular Python and a headless Blender process becomes a worker rather than the entire application runtime.

### 3.2 AssetState and declarative stages

Source: `assetforge/core/asset_state.py`, `stages.py`.

The serializable `AssetState` includes:
- asset ID, source kind and source reference;
- asset category (static, humanoid, quadruped, mechanical, unknown);
- artifact references;
- per-stage status;
- provenance and metadata.

Thirteen stages are declared as metadata rather than hardcoded UI branches. Stages can be marked not-applicable or skippable according to asset type.

**What is worth borrowing:** a clear, serializable stage-state contract and declarative stage catalog. This can improve consistency between workflows, UI progress, validation and backend resolution.

**What should not be copied unchanged:** the object still uses path-like strings for artifact references and has its own identity/metadata structure. The central platform's existing asset IDs and canonical database must remain authoritative. Build an adapter/mapping if this pattern is adopted.

### 3.3 Backend interface and resolver

Source: `assetforge/core/adapter.py`, `resolver.py`, `backends/registry.py`.

The code defines several execution modes:
- LOCAL;
- API;
- AUTOMATION (browser-driven tools without a public API);
- ALGO;
- STUB.

Backends declare stage, supported modes, capabilities, VRAM requirements and rough cost estimates. The resolver considers explicit user choice, availability/hardware and then cost/rank, and returns a human-readable explanation for its selection.

**Recommendation:** this is a useful design reference for a stage capability registry. In our platform, the resolver should additionally account for current GPU reservations, worker health, queue pressure, disk/RAM requirements and user policy before selecting a backend.

### 3.4 Pipeline runner limitations

Source: `assetforge/core/pipeline.py`.

The inspected runner:
- executes the canonical stage sequence synchronously;
- resolves and calls a backend;
- updates in-memory stage status;
- records provenance;
- calls a validator;
- supports guided (stop on a failed gate) and expert (warn/continue) modes.

However, it is not a durable job orchestration engine:
- no persistent queue or run store in this core;
- no automatic retries/backoff;
- no resume checkpoints;
- no cross-process cancellation;
- no multi-worker scheduling;
- no resource locking;
- no restart reconciliation.

**Recommendation:** borrow the stage-level state model and validation pattern, but put actual execution into the platform's durable worker/job system.

### 3.5 Confirmed secret-redaction defect

Source: `assetforge/core/provenance.py`.

The function `strip_secrets` recursively handles nested dictionaries. It does not recurse into lists. I ran this read-only check against the checked-out source:

```python
strip_secrets({"items": [{"api_token": "SECRET"}]})
# observed:
{"items": [{"api_token": "SECRET"}]}
```

Therefore secret-looking fields nested inside list values can survive into provenance records. **Do not reuse this sanitizer unchanged.** A safe implementation should recurse through dictionaries, lists and tuples (and have tests for nested structures), using allow-list serialization for secret-bearing configuration wherever practical.

The smoke test also confirmed:
- `AssetState` serializes/deserializes successfully;
- the stage catalog contains 13 stages.

## 4. Reuse decision matrix after source inspection

| Component | Value | Main gap/risk | Decision |
|---|---|---|---|
| AssetFurnace provenance schema and license policy | Very high | Must independently verify all licenses; schema must map to our asset identity | **Adopt as reference; implement in native metadata layer** |
| AssetFurnace Windows process manager | Very high | Needs careful adaptation and test review | **Shortlist for isolated code-level reuse** |
| AssetFurnace MCP-over-HTTP approach | High | Must integrate with our service layer and existing auth model | **Adopt design pattern** |
| AssetFurnace ComfyUI client | Medium | Single-run polling client; not durable orchestration | **Reference only; use official ComfyUI API for central adapter** |
| AssetFurnace whole 3D application | High capability coverage | Heavy model environment; Windows caveats; many model-specific terms | **Optional sidecar worker pilot, not a core code merge** |
| AssetForge stage catalog / AssetState | High | Separate identity and artifact model | **Borrow concepts through a compatibility mapping** |
| AssetForge backend resolver | High | Small resolver; no centralized resource reservations | **Borrow concept; extend substantially** |
| AssetForge synchronous pipeline runner | Medium | No durable jobs, retry, resume, cancellation or concurrency | **Do not adopt as scheduler** |
| AssetForge provenance sanitizer | Negative until fixed | Secret in nested lists is not redacted | **Reject unchanged; patch/reimplement safely** |
| AssetForge full Blender add-on | Medium | Needs Blender environment and API/ML backend audit | **Selective later-stage evaluation only** |

## 5. Recommended next implementation slice

Subject to avoiding file overlap with the coding agent currently working in `AutonomousPipeline`, the most valuable independent implementation slice after its work is integrated/reviewed would be:

1. **Provenance schema adapter:** normalize input/output hashes, workflow/model identity, backend versions, license classification and source revision into existing platform metadata.
2. **Worker process lifecycle audit:** compare existing process management against AssetFurnace's Windows job-object and orphan-reconciliation approach.
3. **ComfyUI adapter contract:** durable job ID, native WebSocket events, history reconciliation, cancellation, duplicate-submit protection and staged multi-output collection.
4. **3D worker spike:** only after the platform worker boundary is clear, evaluate AssetFurnace from a disposable copy using one non-sensitive test asset and one license-reviewed backend.

Acceptance for any reused third-party code:
- exact source commit and license recorded;
- copied/modified files retain required notices;
- dependency and security review completed;
- tests pass in an isolated environment;
- rollback path exists;
- no automatic publication or overwrite of canonical assets.

## 6. Scope and integrity note

This audit touched only:
`G:\Games-dev\_parallel_research\vendor\assetfurnace` and  
`G:\Games-dev\_parallel_research\vendor\AssetForge`.

It did **not** inspect the in-progress work of the other coding agent, and it did not read or change `G:\Games-dev\AutonomousPipeline`. No dependencies were installed. No project database, project asset, service configuration or existing project document was modified. No Git commit or push was made.
