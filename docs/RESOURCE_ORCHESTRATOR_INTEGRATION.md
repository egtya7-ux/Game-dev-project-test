# Resource Orchestrator Integration

## Headless Blender jobs

The `blender_headless_geometry` workload profile is used for the two headless Blender operations routed through `studio_job_runner._run_guarded_blender`:
- Mesh cleanup and smoothing
- Rigify auto-rigging

The profile requires at least 2 GiB available system RAM, blocks when the shared GPU lock is already held, and reports a waiting state while Unity is open. It intentionally does not assert a model-specific VRAM minimum because these Blender operations do not select an external AI model.

The job runner continues to own the existing `gpu_guard.gpu_job` scope. It registers the Blender child PID, retains timeout termination behavior, and lets the guard perform its existing child lifecycle handling. The Resource Orchestrator is placed around that operation with `manage_gpu_guard=False` so the same workload does not acquire a nested orchestrator lock.

The orchestrator still performs preflight and writes completion or failure telemetry. If preflight blocks the operation, Blender is not spawned. If a competing GPU job acquires the lock after preflight, the existing GPU guard remains the final race-safe gate and its exception is recorded as a failed orchestrated workload.

## Guard reuse contract

`run_orchestrated_job(..., manage_gpu_guard=False)` is an explicit opt-in for a callable that already acquires the shared `gpu_guard`. It skips only the orchestrator-owned guard context; it does not skip resource preflight, outcome telemetry, or exception propagation.

Callers must not set this option for unguarded work. The default remains `manage_gpu_guard=True` and preserves the previous behavior for existing callers.

## Workloads not generalized yet

The remaining ComfyUI workflows are not mapped to one catch-all profile:
- Generic image generation can select different local checkpoints and node graphs.
- Hunyuan3D PBR paint has a dedicated workload profile whose commercial clearance is explicitly pending; this integration does not bypass that gate.
- Other model-backed or remote-provider paths have different resource, model, and licensing requirements.

They should be connected only after each operation has an accurate profile for its model/provider, resource limits, ComfyUI usage, Unity dependency, and license state. The same caution applies to Control Center dispatch tracks: a shared GPU guard alone does not supply a correct workload profile.

## Validation status

Regression tests were added for profile gates, guard reuse without nesting, child registration, timeout behavior, and preflight blocking. They have not been executed in this environment. No Windows process, Blender, ComfyUI, GPU, or live service test was performed.
