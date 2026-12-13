# Workstation setup and ComfyUI integration — 2026-12-12

## Ollama model storage

- User model-store setting: `OLLAMA_MODELS=G:\AI\Models\Ollama\models`.
- Ollama API is reachable on `127.0.0.1:11434` and currently reports 23 models, including Qwen coder, Ministral, Phi, DeepSeek reasoning, Qwen vision and reranker models. No extra language models were pulled because the existing inventory already covers the configured coding/reasoning/vision roles and duplicate weights would consume more space.
- The old `C:\Users\mrfad\.ollama\models` path and the temporary migration backup path are absent.
- The 46.63 GB Ollama model inventory was copied to `G:` with matching relative file names and file sizes before the old Ollama model directory was retired.
- The C: free-space counter did not rise by the full 46.63 GB when the Ollama store was moved. After removing the test-generated 24.25 GB AssetFurnace pytest session, C: was verified at 124.4 GB free and G: at 142.8 GB free. Do not claim a 46.63 GB free-space gain; the independent Hermes model migration and remaining caches still need separate audit.
- An independent Hermes model-store migration is active from `C:\Users\mrfad\AppData\Local\hermes\models` to the same `G:\AI\Models\Ollama\models` destination. Do not interrupt it, overwrite its source, or clean either store until the copy completes and a collision/inventory audit is performed.
- `start_all_services.py` now supplies the G: `OLLAMA_MODELS` path explicitly when it starts Ollama.

## ComfyUI runtime

- Install root: `G:\Games-dev\Tools\ComfyUI`.
- Managed runtime: `.venv_cu130`, Python 3.11, PyTorch 2.14.1 + CUDA 13.0.
- ComfyUI is bound to `127.0.0.1:8188`; the service manager owns startup, readiness checks, PID tracking, and queue-aware stop.
- Latest live inventory: 1,136 node types; queue must remain empty outside approved jobs.
- `ComfyUI-GGUF` installed from `city96/ComfyUI-GGUF`, revision `6ea2651`, `gguf` Python package 0.19.0. Six GGUF loader nodes are visible through `/object_info`.
- Hunyuan3D native nodes are visible. The native shape model `hunyuan_3d_v2.1.safetensors` is installed and the official Tencent license text is stored beside it.
- Workflows are installed in ComfyUI's user workflow directory and maintained in the project under `workflows/comfyui/`:
  - `Hunyuan3D_2_1_Studio.json`
  - `Flux_Schnell_GGUF_Studio.json`
  - `Flux_Schnell_GGUF_API.json`
- The Flux API graph and UI workflow node types/model choices were validated against the live ComfyUI `/object_info` API. No prompt was submitted.
- Hunyuan3D native shape generation is ready: all five native nodes, checkpoint and Studio workflow are present.
- Hunyuan3D-2.1 Paint is now dependency/model-ready: all five PBR weight files, DINOv2 snapshot, six extension nodes and required Python dependencies are detected inside ComfyUI's actual `.venv_cu130` interpreter. The readiness probe was corrected to inspect that interpreter rather than the pipeline venv.
- MeshLib remains optional and was not installed because its commercial-use licensing is not cleared. The Tencent Hunyuan license is present for review; PBR execution remains approval-gated until the license/territory terms are accepted and the first RTX 5060 8GB low-VRAM test is explicitly approved.
- No GPU inference has been run; no prompt was submitted and the ComfyUI queue was empty during verification.

## Additional tools

- Godot 4.7.2 portable installed at `G:\Games-dev\Tools\Godot\4.7.2`; a clean temporary project passed the vendored Godot QA runner's assertions and JSON/JUnit reporting. The temporary project was removed.
- Pixelorama 1.2.4 and Pencil2D 0.7.2 portable releases installed under `G:\Games-dev\Tools\Pixelorama` and `G:\Games-dev\Tools\Pencil2D`. Both official Windows ZIP archives passed SHA-256 verification against GitHub release digests. Launch shortcuts are in `G:\Games-dev\Tools\Launchers`. These remain standalone 2D authoring tools, not embedded libraries.
- Blender 5.3.0 portable installed at `G:\Games-dev\Tools\Blender\5.3.0`; archive SHA-256 verified and `--background` Python runtime check passed. `BLENDER_EXE` and user PATH point to the portable CLI.
- Blender MSIX 5.3.1 is also installed, but its packaged executable was not usable for direct CLI invocation; the portable build is the automation target.
- Unity Hub is installed; the previously verified Unity Editor version is 6000.6.10f1.
- Node.js 24.21.0 is installed and meets the >=22.13 prerequisite.
- Epic Games Launcher installation is pending elevated installer approval; Unreal Engine itself is not installed or verified.

## Verification completed in this session

- `tests/test_comfyui_hunyuan_bridge.py` + `tests/test_comfyui_service.py`: 13 passed.
- `Assets/_Pipeline/comfyui_audio_adapter_test.py`: 13 passed.
- Changed Python modules passed `py_compile`.
- `opencv-python-headless` 5.1.0.95 installed into the project `.venv` to unblock image-processing and Reference Asset Compiler tests.
- Reference Asset Compiler full pytest collection completed after OpenCV installation; five failures are confined to its exact `xatlas==0.0.9` requirement versus the installed `0.0.11`. The core project environment was not downgraded to satisfy this isolated candidate.
- Latest full project unittest discovery: 416 tests, OK, exit 0 (includes AssetFurnace observer tools, subagent wiring, MCP allowlist and compliance-gate coverage).
- ComfyUI service + Hunyuan bridge pytest suite: 13 passed. Changed Python modules passed `py_compile`; `git diff --check` passed.

## Safety / handoff

- No commit or push was made in this session.
- `knowledge.db` was not modified.
- No source asset files were modified or processed; asset-file work remains the next major phase.
- No production publish, external paid API, or GPU inference was run.
- Preserve the active Hermes migration and verify both model inventories before any further model-store cleanup.

## AssetFurnace isolated pilot — 2026-12-12

- Installed official Windows release v0.7.0 from `Bingeljell/image-to-3dlab` at pinned commit `019edc47351e8d0a5734517f1c286213456cfc9c` into `G:\Games-dev\Tools\AssetFurnace`. Repository license is Apache-2.0; upstream `NOTICE` retained.
- Installed in its own Python 3.11 virtual environment with Torch 2.14.1+cu130, torchvision 0.29.1+cu130, and MCP 2.3.0. A runtime check reported CUDA available and one GPU; no model weights were downloaded and no inference was run.
- Configured `I2L_BLENDER` to the portable Blender 5.3.0 executable, which the AssetFurnace finder now detects. Added `Tools\Launchers\AssetFurnace.lnk`.
- Set user environment `ASSETFURNACE_MODELS=G:\AI\Models\AssetFurnace` and `I3D_NO_USAGE=1` so any later model downloads stay on G: and optional install/app usage telemetry remains disabled.
- Upstream explicitly labels Windows support as limited testing. Hunyuan3D-2.1 and TRELLIS.2 are documented as Linux-only; Hunyuan paint requires about 21 GB VRAM, exceeding this workstation's 8 GB. Keep those backends unavailable here.
- The unrestricted upstream MCP server is not connected. A separate stdio adapter now exposes only `status`, `engines`, `assets`, and `versions` through the dedicated `assetfurnace_observer` role. It refuses to start the studio and exposes no generation, cancellation, install, download, upload, mutation or delete tools. The main Supervisor remains MCP-disabled; no upstream code was copied into the core.
- AssetFurnace runtime smoke checks passed for `find_blender()` (Blender 5.3.0), Torch 2.14.1+cu130, CUDA available, and one detected GPU. Its full upstream pytest suite was deliberately stopped at 2% after its test fixtures grew to 24.25 GB under C:\Users\mrfad\AppData\Local\Temp; the exact generated `pytest-68` session and its internal symlinks were removed only after confirming the test processes had exited. C: returned to 124.4 GB free. A focused Windows/runtime suite then passed: 284 passed, 2 skipped in 14.25s, with pytest temp redirected to G. Do not rerun the entire suite on C; use a dedicated temp directory on G and selective tests if needed.
