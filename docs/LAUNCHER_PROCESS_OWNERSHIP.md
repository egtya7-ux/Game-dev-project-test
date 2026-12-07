# Launcher Process Ownership and Safe Shutdown

The launcher keeps the legacy `logs/studio_owned_pids.json` PID map for status and compatibility. A PID alone is not sufficient proof of process ownership because Windows can reuse PIDs after a process exits.

For every process recorded by the launcher, `start_all_services.py` now also writes a separate `logs/studio_owned_processes.json` identity record containing:
- PID
- Windows process creation timestamp
- executable path
- command line

Shutdown verifies all recorded identity fields against the current Windows process before calling `taskkill`. If the identity record is absent, incomplete, cannot be queried, or no longer matches, shutdown skips that PID and reports it under `skipped`. This intentionally means legacy PID-only records are not killed automatically; they must be re-established by a new launcher start or reviewed manually.

The identity metadata file is written through a temporary file and atomic replacement. Failure to capture identity does not prevent the service from starting, but it makes automatic shutdown fail closed for that process.

This protection applies to processes recorded by `start_all_services.py`. Other launchers that write only `studio_owned_pids.json`, including the Control Center's independent start/stop path, are not covered by this change and require a separate migration.


## Individual service shutdown

The dashboard's individual stop action applies the same verified identity check as bulk shutdown. It checks the recorded PID, creation timestamp, executable path, and command line, then re-reads that identity immediately before issuing the PID-scoped termination. If verification fails or changes, the action is cancelled and ownership metadata is retained for review.

Stop commands target only the verified root PID; they do not use Windows `taskkill /T` tree termination, which could terminate descendants that were not independently verified as launcher-owned. Child processes that outlive the root must be handled by an explicit, separately verified cleanup path.
