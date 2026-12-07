# Resource Orchestrator Integration

## Headless Blender jobs

The `blender_headless_geometry` workload profile is used for the two headless Blender operations routed through `studio_job_runner._run_guarded_blender`:
- Mesh cleanup and smoothing
- Rigify auto-rigging

The profile requires at least 2 GiB available system RAM, blocks when the shared GPU lock is already held, and reports a waiting state while Unity is open. It intentionally does not assert a model-specific VRAM minimum because these Blender operations do not select an external AI model.

The job runner continues to own the existing `gpu_guard.gpu_job` scope. It registers the Blender child PID, retains timeout termination behavior, and lets the guard perform its existing child lifecycle handling. The Resource Orchestrator is placed around that operation with `manage_gpu_guard=False` so the same workload does not acquire a nested orchestrator lock.

The orchestrator still performs preflight and writes completion or failure telemetry. If preflight blocks the operation, Blender is not spawned. If a competing GPU job acquires the lock after preflight, the existing GPU guard remains the final race-safe gate and its exception is recorded as a failed orchestrated workload.

## Guard reuse contract

`run_orchestrated_job(..., manage_gpu_guard=False)` is an explicit opt-in for a callable that already acquires the shared `gpu_guard`. It skips only the orchestrator-owned guard context; it does not skip resource preflight, outcome telemetry, or exception propagation. For a caller-owned guard with child processes, `pass_gpu_info=True` instead keeps the orchestrator guard active and passes its `register_child` callback to the workload so the same guard tracks the child PID.

Callers must not set this option for unguarded work. The default remains `manage_gpu_guard=True` and preserves the previous behavior for existing callers. `pass_gpu_info=True` is valid only with that managed guard.

## Workloads not generalized yet

The remaining generic ComfyUI workflows are not mapped to one catch-all profile:
- Generic image generation can select different local checkpoints and node graphs.
- Hunyuan3D PBR paint has its own dedicated profile and is integrated per action in the reprocess queue; its commercial clearance remains explicitly pending.
- Other model-backed or remote-provider paths have different resource, model, and licensing requirements.

They should be connected only after each operation has an accurate profile for its model/provider, resource limits, ComfyUI usage, Unity dependency, and license state. The same caution applies to Control Center dispatch tracks: a shared GPU guard alone does not supply a correct workload profile.

## Validation status

Regression tests were added for profile gates, guard reuse without nesting, child registration, timeout behavior, and preflight blocking. They have not been executed in this environment. No Windows process, Blender, ComfyUI, GPU, or live service test was performed.

## Per-action reprocess queue

The reprocess queue now selects an orchestrator profile per GPU-backed action,
rather than applying one batch-wide profile:

| Queue action group | Profile | Gate behavior |
|---|---|---|
| Blender factory actions (`professional_rerig`, `factory_rerun_cleanup`, `factory_rerun_uv_unwrap`, texture relink/factory reruns, preview regeneration) | `blender_studio_factory` | Requires at least 2 GiB free RAM, an available shared GPU lock, and Unity stopped |
| `hunyuan_paint` | `hunyuan3d_paint` | Uses the existing ComfyUI-specific profile and license clearance gate |

The queue worker retains its per-asset lock, atomic `in_progress` claim,
bounded retry count, stage ordering, and `manual_user_locked=1` protection.
The orchestrator wraps the actual action callback and records completion or
failure telemetry for that action.

### Explicit license policy

The Blender factory profile is also conservatively marked as requiring license
review because `pbr_tools.inspect_asset_and_plan_materials` can invoke the
configured Ollama `models.supervisor_model` for optional PBR Art Director
selection when an asset has no original diffuse texture. That model's license
has not been verified in this source review. Until it is reviewed, the default
is fail-closed and the task becomes `needs_manual_review`.

Hunyuan3D paint remains blocked by its existing license profile by default.
The CLI flag `--allow-non-commercial` is an explicit opt-in for non-commercial
or research execution. It is not set automatically and must not be interpreted
as commercial clearance.

Resource blocks such as insufficient RAM, Unity still open, or a busy/unhealthy
GPU are treated as temporary deferrals: the queue row returns to `queued`
without adding a retry record. The worker stops the current batch on a resource
deferral. License-review states remain visible for human review rather than
being retried automatically.

## Telemetry failure behavior

A telemetry write failure must not cause a successfully completed workload to
be treated as failed and retried. Completion remains successful, while the
response carries a `telemetry_warning`. A preflight block likewise remains a
block even if its audit event cannot be written; the response exposes the
telemetry write error. Failure-event telemetry remains best-effort and never
masks the original workload exception.

## Reprocess guard ownership and child tracking

For the default reprocess executor, the orchestrator owns the GPU guard during
Blender factory planning, including the optional Ollama PBR Art Director call.
It passes the same guard info object to `run_blender_factory_worker` with
`use_gpu_guard=False`. The factory worker registers the Blender child PID with
that parent guard, so the process that owns the lock also owns the child
lifecycle record. It does not create a nested guard for this path.

For the default Hunyuan paint action, `submit_paint_job` already owns a
ComfyUI-aware `gpu_guard(uses_comfyui=True)` and its `/free` cleanup. The
orchestrator still performs preflight and outcome telemetry, but uses
`manage_gpu_guard=False` for that callback to avoid a second ComfyUI cleanup.
Injected/custom executors retain the orchestrator-managed guard unless they
explicitly implement their own guard contract.


## Six-worker Blender QA certification

`Assets/_Pipeline/batch_certify_5of5_qa.py` is now a first-class
`blender_qa_certification` workload. Direct invocation and Control Center
invocation call the same `run_orchestrated_job` entry point; the orchestrator
owns the shared GPU guard and passes its `register_child` callback into the
workload using `pass_gpu_info=True`.

The profile:
- Requires at least 4 GiB available system RAM.
- Requires the shared GPU lock to be available and Unity to be stopped.
- Does not claim a model-specific VRAM requirement because this is a
  deterministic Blender geometry/loaded-texture check, not an AI model call.
- Has no ComfyUI dependency and no external model license requirement.

The worker count is selected from a fresh RAM snapshot after the guard is
entered. It is capped at six and budgets 2 GiB per Blender process while
retaining a 2 GiB system reserve. This is an initial conservative scheduling
heuristic, not a measured per-process memory benchmark; the profile and
constants are explicit so a later measured calibration can replace it.

Each Blender process is started with `Popen`, immediately registered with the
orchestrator's active GPU guard, and awaited with a bounded timeout. The guard
therefore owns the child lifecycle for direct and inherited-lock invocations.
Per-chunk JSONL results are still read after a process failure, so successful
per-asset results remain usable; incomplete chunks are reported as workload
failures rather than silently treated as full completion.

The certification query and promotion update both require
`COALESCE(manual_user_locked, 0) = 0`. This protects against an asset becoming
manually locked after the initial selection but before its QA result is
committed.

The profile and tests validate the admission contract and source behavior.
They do not establish actual RAM usage of Blender on the user's Windows
machine, nor do they claim a live six-worker Blender run.



## Strict original-only texture relinking

`Assets/_Pipeline/strict_original_relink.py` now routes non-dry-run work
through the `strict_original_relink` Resource Orchestrator profile.

The profile requires at least 4 GiB of free system RAM, an available shared
GPU lock, and Unity to be stopped. It has no asserted model-specific VRAM
minimum because the path uses a deterministic Blender EEVEE render followed
by local vision verification, rather than a single fixed AI model workload.

The Blender worker is started with `Popen`, its PID is registered with the
orchestrator-owned GPU guard, and it has a bounded timeout. The old direct
`studio_core.acquire_lock/release_lock` pair is removed from this path; there
is one shared guard lifecycle and completion/failure telemetry.

## Explicit local-model license gate

The vision verifier currently references these local Ollama aliases:
- `qwen35-08b-vision:latest`
- `qwen3vl-8b-vision:latest`
- `gemma4-e4b-vision:latest`

The aliases are not pinned to exact local manifests or weight digests. The
profile therefore remains `LICENSE_REVIEW_REQUIRED` by default. To run
non-commercial research and development explicitly, the CLI accepts
`--allow-non-commercial`. That opt-in is not commercial clearance and is
not enabled by the Control Center path automatically.

For background on why exact model identifiers matter, Ollama's current
`qwen3-vl:8b` catalogue entry identifies its own build as Apache-2.0, while
Google's Gemma documentation identifies Gemma 4 E4B under Gemma Terms of Use;
the Ollama registry can expose build-specific manifests too. These entries do
not establish the license of the project's differently named local aliases.
See [Ollama Qwen3-VL 8B](https://registry.ollama.com/library/qwen3-vl%3A8b),
[Google Gemma 4 Ollama deployment notes](https://gemma.ai/deployment/ollama/),
and [Google Cloud's Gemma 4 license table](https://docs.cloud.google.com/distributed-cloud/hosted/docs/latest/gdcag/solutions/open-weight-models/ollama/gemma).

## Manual-lock race protection

Candidate selection excludes `manual_user_locked=1`. The database commit
repeats that condition on both successful and failed result updates. A result
that loses the race to a manual lock is treated as skipped: it does not update
the asset, does not create a reinforcement-memory episode, and cannot delete
the previous thumbnail.

Each generated render and relinked blend uses a cache-busted unique path.
Superseded thumbnails are removed only after the database has committed the
new preview pointer. Failed or uncommitted generated files are cleaned up only
when their path matches the exact per-run output path under the thumbnails
folder or the generated relinked-blend naming convention.

Dry-run remains read-only. It scans candidates and returns without acquiring
the GPU guard, launching Blender, calling the vision model, or writing asset
results.

## Validation status

Tests were added for the workload profile, explicit license opt-in, resource
gates, Blender child registration, output-path-scoped cleanup, and manual-lock
database races. They have not been executed in this environment. No local
Ollama, Blender, GPU, or database run was performed.


## Provider-aware 3D Team and Blender Factory

\`AutonomousPipeline/run_3d_team.py\` now routes non-dry-run work through the
\`three_d_team_factory\` Resource Orchestrator profile. Direct CLI invocation
and Control Center dispatch use the same workload admission and telemetry
entry point.

The profile:
- Requires at least 4 GiB free system RAM.
- Requires Unity to be stopped and the shared GPU lock to be available (or
  correctly inherited by the Control Center child process).
- Does not assert a model-specific VRAM minimum. The selected LLM/Vision model
  identifiers are validated separately; the code does not infer VRAM needs
  from a model name.
- Is not commercially cleared by default. Direct CLI invocation requires
  \`--allow-non-commercial\` for non-commercial R&D until exact model builds
  and applicable terms are registered as cleared. Control Center does not
  silently opt into non-commercial use and therefore remains fail-closed.

### Model and provider traceability

The orchestrator telemetry includes a JSON-serializable execution-context
snapshot describing the route and model roles active for the selected path:
- 3D station model, when \`--station\` is selected.
- Independent Vision QA model/provider, when the selected path performs
  Vision QA.
- Optional PBR Art Director model. This implementation calls Ollama's native
  \`/api/generate\` directly; a \`localai::...\` alias is marked incompatible
  and triggers the deterministic semantic PBR fallback rather than being
  sent to Ollama as a literal model name.

Explicit provider affinity is validated against the exact provider model
catalogue through Hybrid Gateway routing. Legacy unqualified names remain
identified as unpinned legacy routes rather than being reported as
provider-pinned. Vision QA additionally checks that the configured provider
declares image/vision capability. Unavailable optional PBR planning falls
back to deterministic catalogue matching; unavailable required station or
vision models block the workload.

### GPU child lifecycle and result integrity

The deterministic Blender factory worker reuses the orchestrator's active
GPU guard. Every spawned Blender PID is registered with that guard, including
the close-up retry; it does not acquire a second nested GPU lock.

A failed Blender worker or retry is never followed by Vision QA against a
possibly stale preview file. The asset is reported as failed/partial and its
old result is not committed from the stale image.
Each deterministic factory attempt also receives a unique temporary
\`_Thumbnails/bw_<asset>_<run-token>.png\` path. The exact per-run path is
removed before the first render and before a retry, so a leftover file from a
previous run cannot satisfy the worker's \`rendered\` check. A successful DB
commit copies the temporary render to a new immutable library preview name;
the temporary source is then removed. The commit transaction rechecks
\`manual_user_locked\` under \`BEGIN IMMEDIATE\`, and a locked/missing asset
does not replace its prior thumbnail. The previous thumbnail is deleted only
after the DB pointer to the new unique file is committed.


The default deterministic factory path now writes each run to a unique temporary
preview name under \`_Thumbnails\`, rather than rendering directly over the
stable library preview. Before each Blender attempt (including close-up retry),
only that validated per-run temporary file is cleared. This makes
\`rendered=True\` evidence of a file produced by the current attempt, not merely
an older file at a reused path. After a successful database commit, the worker
copy in the stable library location remains and the temporary source file is
removed. Failed/incomplete attempts remove their own temporary render; a
commit rejected by the database leaves the temporary render available for
manual review and does not overwrite the previous library preview.

Station-only SDK/MCP execution is held within the orchestrator's GPU guard
scope. The Blenderwright MCP server itself is a separately managed service;
this path does not claim that its already-running server PID is a child
spawned and owned by the 3D runner.

Tests cover execution-context snapshots, provider route classification,
license/resource admission, parent guard reuse, and the failed-worker
stale-preview case. These tests have not been executed in this environment;
no live model inference, Blender render, or Control Center run is claimed.

