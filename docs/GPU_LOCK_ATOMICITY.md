# Shared GPU lock: atomic acquisition and recovery

The canonical GPU lock remains \`Assets/_Pipeline/gpu.lock\`. This change does
not introduce a second GPU lock or change the path consumed by
\`AutonomousPipeline/tools/gpu_guard.py\`.

## Acquisition contract

- Fresh acquisition uses the operating system's exclusive-create primitive
  (\`O_CREAT | O_EXCL\`). Only one competing process can create the lock path.
- The lock payload is flushed and fsynced before acquisition is reported as
  successful.
- A lock owned by a live foreign PID is never modified.
- A lock owned by the current PID is not overwritten. Re-entrant nesting is
  handled by \`gpu_guard.gpu_job()\`, not by replacing the shared lock record.
- A stale lock is eligible for recovery only when its PID is parseable and
  verified dead.
- Stale recovery is serialized by an exclusive \`gpu.lock.recovery\` sidecar.
  The target lock is re-read while the sidecar is held, then the replacement
  lock is created with exclusive-create semantics as a second arbitration
  point.
- On Windows, stale-lock removal retries transient sharing violations while
  concurrent readers close, and fails closed if the sharing violation persists.
- Empty, malformed, or otherwise unverifiable lock records fail closed and
  are left untouched.

## Recovery sidecar

The recovery sidecar is a short-lived coordination marker, not a second GPU
workload lock. It prevents two processes from concurrently performing stale
lock cleanup.

If a process crashes while holding the recovery sidecar, later acquisitions
fail closed with \`LOCK_RECOVERY_IN_PROGRESS_OR_STALE\`. Do not delete that
sidecar blindly. First confirm that no recovery process with the recorded PID
is alive and that no GPU workload is active; then an operator may remove the
stale sidecar and retry acquisition.

This intentionally favors a visible manual recovery over risking deletion of
a newly acquired live GPU lock.

## Regression coverage

\`AutonomousPipeline/tests/test_atomic_gpu_lock.py\` covers fresh acquisition,
same-process duplicate acquisition, active foreign locks, verified stale-lock
recovery, malformed lock records, abandoned recovery markers, and concurrent
fresh/stale acquisition races, including a Windows reader-sharing violation.
The suite was run locally on Windows: 8/8 tests passed; the concurrent stale
recovery case also passed in five repeated runs.

## Studio job-runner coverage

The studio job runner now uses the same shared GPU guard for its headless Blender mesh-cleanup and Rigify subprocesses. Child PIDs are registered with the guard, timeout handling terminates the child before the lock is released, and non-zero Blender exits are surfaced as job failures.

Direct ComfyUI image-generation and Hunyuan3D PBR prompts are also serialized through the shared GPU guard from queue submission through output polling. The guard performs ComfyUI model cleanup before releasing the lock. This replaces the former unguarded direct prompt/poll sequence and removes an out-of-lock manual ComfyUI /free call between PBR stages.

CPU-only gltf-transform operations and user-requested interactive Blender launches remain outside this headless GPU workload guard.
