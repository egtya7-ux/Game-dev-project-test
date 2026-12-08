# Unified Studio startup readiness contract

The launcher no longer treats a listening Control Center port as proof that
the studio is ready.

## Required readiness checks

A normal startup succeeds only after all of these conditions pass:

- Control Center: \`http://127.0.0.1:8787/api/status\`
- Hybrid Gateway: \`http://127.0.0.1:8788/health\`
- Gallery: \`http://127.0.0.1:8765/GALLERY.html\`
- Persistent txtai search: \`http://127.0.0.1:8789/health\`
- Supervisor process is visible.
- Inbox Watchdog process is visible only when the monitor/manual-approval guard
  is installed.

If \`--with-comfyui\` is explicitly supplied, ComfyUI
\`http://127.0.0.1:8188/system_stats\` also becomes a required check for that
launch. A requested ComfyUI startup that is blocked or fails readiness returns
a non-zero launcher result.

The launcher records each check and the failed service names in
\`logs/boot_launcher.log\`. It returns exit code 1 if any required check fails;
it no longer reports success merely because Control Center answered.

## Inbox Watchdog safety gate

The launcher starts the Inbox Watchdog only when both conditions are true:

1. \`AutonomousPipeline/tools/inbox_policy.py\` exists.
2. \`Assets/_Pipeline/watchdog_inbox.py\` imports
   \`inbox_auto_processing_enabled\` from that policy module.

If either condition is absent, the Watchdog is intentionally not started and
the launcher logs a safety notice. This prevents an older watchdog that
automatically launches file-moving inbox processing from being started by the
unified launcher before the manual-approval protection is installed.

The policy module and guarded watchdog are supplied by the Inbox manual
approval change (PR #2).

## Verification status

Regression tests in
`AutonomousPipeline/tests/test_startup_readiness.py` passed in the unified Windows test run on 2026-12-08. Live HTTP readiness, service startup, and actual process visibility still require a separate run with Gallery, Control Center, Gateway, and txtai services started.
