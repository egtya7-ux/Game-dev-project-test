# Launcher Process Ownership and Safe Shutdown

The master launcher and Control Center use one shared registry at
`AutonomousPipeline/logs/process_ownership.json`. Records are namespaced by
owner (`launcher` or `control_center`) and service key, so two launchers may
record the same service name without overwriting or authorizing each other's
processes.

Each verified record contains:
- PID
- Windows process creation timestamp
- executable path
- command line

A PID alone is never sufficient proof of ownership. Before shutdown, the caller
must verify every identity field against the current Windows process. Missing,
incomplete, unqueryable, corrupt, or mismatched identity data fails closed.

## Legacy migration

On first access, the shared registry imports the old identity records from:
- `logs/studio_owned_processes.json` into the `launcher` namespace
- `logs/control_center_owned_processes.json` into the `control_center` namespace

The old files are preserved and are not used as the ongoing source of truth.
The shared registry is created through a process-wide file lock and an atomic
temporary-file replacement. This prevents concurrent launcher and Control
Center writes from silently replacing one another.

The legacy PID-only map `logs/studio_owned_pids.json` remains for the
master launcher's existing status and compatibility paths. It does not grant
shutdown authority; the matching verified identity entry in the shared
registry is still required.

If the process identity cannot be captured at startup, the PID may remain
visible for diagnostics but is stored as unverified and cannot be stopped
automatically. A corrupt shared registry is not silently reset or rebuilt from
PID data; automatic shutdown is denied until the registry is reviewed.

## Shutdown scope

Stop commands target only the verified root PID. They do not use Windows
`taskkill /T` tree termination, which could terminate descendants that were
not independently verified as launcher-owned. Child processes that outlive the
root must be handled by an explicit, separately verified cleanup path.
