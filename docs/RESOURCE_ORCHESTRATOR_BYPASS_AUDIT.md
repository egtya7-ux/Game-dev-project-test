# Resource Orchestrator Bypass Audit

This audit maps the currently visible GPU-backed dispatch paths against
`tools.resource_orchestrator.run_orchestrated_job`. It distinguishes:
- a shared GPU guard (mutual exclusion / child lifecycle),
- Resource Orchestrator preflight (RAM/VRAM/Unity/license decision),
- Resource Orchestrator outcome telemetry.

Having the first does not imply the other two are present.

## Newly integrated path

| Entry point | Current protection | Orchestrator state |
|---|---|---|
| `studio_job_runner._run_guarded_blender` — headless mesh cleanup and Rigify | The helper retains `gpu_guard.gpu_job`, registers the Blender PID, and retains timeout handling | Integrated through `blender_headless_geometry`; RAM, lock and Unity preflight plus completion/failure telemetry |
| `Assets/_Pipeline/batch_certify_5of5_qa.py` — parallel 5/5 certification | Up to six Blender child processes; child PIDs are registered in the orchestrator-owned guard | Integrated through `blender_qa_certification`; 4-GiB RAM admission gate, RAM-aware concurrency, Unity and lock gate, child tracking and outcome telemetry. Both selection and promotion exclude `manual_user_locked=1`. |

The orchestrator is called with `manage_gpu_guard=False` only because the callable itself enters the existing shared GPU guard. This avoids acquiring a second guard while retaining preflight and telemetry.

## Remaining Control Center dispatch tracks

The Control Center's `_GPU_TRACKS` and `cmd_map` currently expose the following paths. They have varying degrees of guarding, but are not yet run through Resource Orchestrator.

| Dispatch track | Target / operation | Existing guard evidence | Why it needs a dedicated profile or follow-up |
|---|---|---|---|
| `team_3d` | `run_3d_team.py` — provider-routed station agents plus deterministic Blender factory and Vision QA | Integrated through `three_d_team_factory`; active Blender child PIDs are registered in the orchestrator guard; explicit provider selections and independent Vision QA are checked against provider catalogues/capabilities | 4-GiB RAM admission, shared GPU lock/inherited-lock awareness, Unity gate, execution-context telemetry, no invented model VRAM threshold, and fail-closed commercial clearance. Direct CLI requires `--allow-non-commercial`; Control Center does not silently opt in. Station MCP server is separately managed, not claimed as a child PID. Default factory preview uses a unique per-run path; DB commit rechecks the manual lock under an immediate transaction and deletes superseded images only after the DB pointer is committed. |
| `visual_qa` | `Assets/_Pipeline/batch_certify_5of5_qa.py` — six parallel Blender QA workers | The worker now uses Resource Orchestrator for direct and Control Center invocation | Integrated through `blender_qa_certification`; worker concurrency is capped from live RAM and each Blender PID is registered in the active guard. |
| `relink` | `Assets/_Pipeline/strict_original_relink.py` — original diffuse relink, EEVEE render and local vision QA | The worker now uses Resource Orchestrator for the direct and Control Center entry paths; Blender child PID is registered | Integrated through `strict_original_relink`; 4-GiB RAM gate, shared lock, Unity gate, and fail-closed exact-model license review. Manual-lock conditions guard both success and failure updates. |

| `siglip2_batch` | `semantic_classifier.py --batch-3d` | Batch function has its own `gpu_job` | Uses the configurable SigLIP 2 model ID and may be used through local inference or a Gateway fallback in other entry points. Profile and fallback telemetry need to reflect the actual execution path. |
| `clap_batch` | `semantic_classifier.py --batch-audio` | Batch function has its own `gpu_job` | Uses the configurable CLAP model ID; resource and model policy should be explicit rather than inherited from an unrelated profile. |
| `studio_factory_defects`, `studio_factory_unify5` | `batch_studio_factory.py` — Blender factory plus visual QA | GPU modes enter `gpu_job` | Visual QA model/provider is resolved from `team_3d_settings` and checked against live provider capabilities. A correct profile must reflect that configured route as well as Blender. |
| `reprocess_worker` | `reprocess_queue_worker.py` — heterogeneous per-asset pipeline stages | Per-action GPU protection is now delegated to Resource Orchestrator, which owns the guard by default | Partially integrated per action: Blender factory actions use `blender_studio_factory`; `hunyuan_paint` uses `hunyuan3d_paint`. Both have fail-closed license requirements. CPU-only actions and any future queue action need an explicit profile before being added to the GPU set. |

For GPU dispatch tracks that are not yet integrated, the Control Center
still supplies only the shared GPU guard and inherited-lock environment; that
outer wrapper is not a substitute for a workload-specific Resource Orchestrator
profile. The `visual_qa` worker is now an exception: it performs its own
preflight and telemetry while reusing the inherited lock and registering its
Blender children in the active guard.

## Other relevant worker paths

- `semantic_classifier.py` single-image and single-audio helpers use a local
  guard for local inference and can fall back to Gateway text classification
  when local inference fails. If orchestrated later, telemetry should distinguish
  local execution from Gateway fallback rather than reporting both as the same
  model workload.
- `vision_qa_client.py` uses a guarded Ollama vision request and unloads the
  model after the request. Its model argument is configurable; a future profile
  should bind to the selected model, not assume every vision model has the same
  resource requirements.
- `pbr_tools.inspect_render_with_vision_model` resolves a provider-pinned
  vision model from configuration, verifies image capability, then sends the
  request through the Hybrid Gateway. It does not use a local model profile
  inside that function; the provider route and GPU-lock routing policy must be
  represented accurately before adding Resource Orchestrator preflight.
- `reprocess_queue_worker.py` is now integrated at the per-action boundary.
  Blender factory actions and Hunyuan3D paint use distinct profiles. The
  optional Ollama PBR Art Director model and Hunyuan3D paint remain
  `LICENSE_REVIEW_REQUIRED` by default until their relevant license clearance
  is explicit. Non-commercial execution requires the worker's explicit
  `--allow-non-commercial` flag.

## Recommended order for future integrations

1. Integrate `batch_studio_factory.py` through Resource Orchestrator with its
   exact optional PBR planner and Visual QA routes, and retain explicit
   non-commercial opt-in until the configured Ollama supervisor model is cleared.
2. Add explicit SigLIP 2 and CLAP profiles and record local-versus-Gateway
   fallback outcomes.
3. Review and pin the exact local vision-model manifests used by strict relinking
   before changing its fail-closed commercial license status.

## Validation status

This is a source-level path inventory. It does not assert that these workers
were executed or that their external services are currently available. The
integration tests added in the related pull requests have not been run in a
live Windows/Blender/ComfyUI/GPU environment.

## Reprocess guard implementation detail

The default Blender factory executor receives the orchestrator's active guard
info and passes its child registrar into the Blender factory worker using `pass_gpu_info=True`. This keeps
Blender PID tracking in the same GPU lock scope that protects the optional
Ollama PBR planning step. The default Hunyuan executor keeps its own
ComfyUI-aware GPU guard, so the orchestrator does not issue a duplicate
`/free` cleanup. Custom executors remain protected by the orchestrator guard.
