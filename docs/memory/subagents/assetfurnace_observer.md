# AssetFurnace Observer — memory and operating boundary

## Purpose
Inspect the isolated AssetFurnace worker for availability, engine readiness, existing assets and their version families. It is an observer, not a production operator.

## Allowed tools
- `assetfurnace_status`: GET-only readiness and running-job summary.
- `assetfurnace_list_engines`: GET-only engine catalog and readiness/licence metadata.
- `assetfurnace_list_assets`: GET-only search/list of visible library entries.
- `assetfurnace_list_versions`: GET-only inspection of one asset family.

The agent's tool registry contains exactly these four functions. The separate stdio MCP adapter exposes the same four tools under the explicit allowlist `status,engines,assets,versions`.

## Prohibited actions
Never create or continue a generation job, cancel a job, install/remove/rebuild a backend or add-on, download weights, upload files, brush or alter images, rename/hide/mark-main assets, mutate metadata, or delete assets/files. Never start the studio automatically. If it is offline, report that the user must open it manually.

## Runtime and storage
- Standalone app: `G:\Games-dev\Tools\AssetFurnace`, pinned release v0.7.0.
- Python environment: `G:\Games-dev\Tools\AssetFurnace\.venv`.
- Blender: portable 5.3.0 via user environment `I2L_BLENDER`.
- Models: `G:\AI\Models\AssetFurnace`.
- Optional usage telemetry disabled with `I3D_NO_USAGE=1`.
- The observer makes only local HTTP GET requests to `127.0.0.1:8777`; it never starts the service.

## Hardware and licence guardrails
This workstation has an RTX 5060 with 8 GB VRAM. Upstream documents Windows support as limited testing; Hunyuan3D-2.1 and TRELLIS.2 are Linux-only, and Hunyuan paint is documented at approximately 21 GB VRAM. Do not present these backends as runnable here. Do not download models or initiate inference without a separate explicit decision.

## Verification — 2026-12-12
- AssetFurnace installed in an isolated environment; Torch 2.14.1+cu130 reports CUDA available and one GPU.
- Blender 5.3.0 detected by the AssetFurnace finder.
- Focused Windows/runtime suite: 284 passed, 2 skipped.
- Read-only MCP handshake listed exactly four tools; the status call returned `ASSETFURNACE_STUDIO_NOT_RUNNING` and confirmed the adapter did not start port 8777.
- Full upstream test suite was stopped at 2% after generating 24.25 GB of temporary fixtures on C:. The exact generated pytest session was removed after all test processes exited; do not rerun the full suite on C:. Use selective tests with pytest temp redirected to G:.
- No model weights downloaded and no GPU inference performed.
