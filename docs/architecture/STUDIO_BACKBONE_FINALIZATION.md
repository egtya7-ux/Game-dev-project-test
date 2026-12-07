# Studio Backbone Finalization — Asset Production & Resource Orchestration (`G:\Games-dev`)
**Date:** 2026-12-06 | **Hardware:** RTX 5060 `8 GB` (`8,151 MiB`) + `32 GB DDR5` (`31.70 GB` total / `18.18 GB` free live) | **Scope:** Asset Production & Resource Orchestration Only (Zero Gameplay Implementation)

---

## 1. Final Asset-Production Backbone Capability Registry

> Strictly classified using: `INSTALLED_AND_VERIFIED`, `INTEGRATION_PRESENT_BUT_INCOMPLETE`, `READY_FOR_CONTROLLED_TEST`, `RESOURCE_LIMITED`, `LICENSE_REVIEW_REQUIRED`, `EXTERNAL_SERVER_ONLY`, `RESEARCH_ONLY`, `NOT_APPROVED`.

| # | Backbone Component | Classification | Code License | Model / Asset License | Local Hardware Reality (RTX 5060 `8 GB` + `32 GB DDR5`) |
| :-: | :--- | :---: | :--- | :--- | :--- |
| **1a** | **Hunyuan3D 2.1 — PBR Paint** (`comfyui_hunyuan_paint.py` + `19` cached files, `6.888 GB`) | **`LICENSE_REVIEW_REQUIRED`** *(runtime verified)* | Tencent Hunyuan 3D 2.1 Community | Tencent Community (commercial/regional restrictions) | Official spec ~21 GB; **live verified on RTX 5060 `8 GB` with `--lowvram`** (`292.1s`, Unity/Blender stopped). |
| **1b** | **Hunyuan3D 2.1 — Shape Gen (`DiT`)** | **`RESOURCE_LIMITED`** + **`LICENSE_REVIEW_REQUIRED`** | Tencent Hunyuan 3D 2.1 Community | Weights (~6–8 GB) NOT downloaded | Official spec ~10 GB VRAM (~29 GB combined with paint). Existing paint verification does NOT prove full shape-gen readiness. |
| **2a** | **UniRig** (`Tools\UniRig`) | **`RESOURCE_LIMITED`** + **`INTEGRATION_PRESENT_BUT_INCOMPLETE`** | **MIT** | **MIT** (weights ~3–5 GB NOT downloaded) | Repo requires **≥8 GB VRAM minimum with zero safety margin**; needs isolated Py3.11 venv (`bpy==4.2`). |
| **2b** | **SkinTokens / TokenRig** (UniRig 2026 Successor) | **`EXTERNAL_SERVER_ONLY`** | **MIT** | **MIT** (`Qwen3-0.6B` backbone) | Unifies skeleton + skinning (+98–133% accuracy), **but officially requires ≥14 GB VRAM** — exceeds RTX 5060 `8 GB`. |
| **3** | **AutoRemesher** (`Tools\AutoRemesher`) | **`INTEGRATION_PRESENT_BUT_INCOMPLETE`** | **MIT** | N/A (Algorithmic C++) | Quad-remeshing only (not universal mesh repair). Source cloned, unbuilt (`0` binaries). |
| **4** | **FLUX.1-schnell (`Q4_K_S` GGUF)** + **`ComfyUI-GGUF`** | **`READY_FOR_CONTROLLED_TEST`** | **Apache 2.0** (`ComfyUI-GGUF` cloned) | **Apache 2.0** (weights ~8–10 GB NOT downloaded yet) | Fits 8 GB VRAM with GGUF `Q4_K_S` + quantized T5 + `--lowvram` + 4 steps. Preferred over FLUX.1-dev (non-commercial). |
| **5** | **Material Maker** (`Tools\material-maker`) | **`INTEGRATION_PRESENT_BUT_INCOMPLETE`** | **MIT** | N/A (Procedural) | Very light (~512 MB VRAM). MIT source cloned; needs prebuilt Windows release binary. |
| **6** | **UniTask** (`Cysharp/UniTask`) | **`READY_FOR_CONTROLLED_TEST`** | **MIT** | N/A (Unity C# UPM) | Prepared UPM URL: `https://github.com/Cysharp/UniTask.git?path=src/UniTask/Assets/Plugins/UniTask` (complements async workflows; do not blindly replace Coroutines). |
| **7** | **GVHMR** (`zju3dv/GVHMR`) | **`RESEARCH_ONLY`** + **`LICENSE_REVIEW_REQUIRED`** | Non-Commercial Research | Non-Commercial + Proprietary MPI SMPL registration | Video-based 3D human motion recovery; recommends **12–16 GB VRAM**, Linux-targeted, requires SMPL-to-Blender-to-FBX conversion. |
| **8** | **Microsoft TRELLIS** | **`EXTERNAL_SERVER_ONLY`** | **MIT** | **MIT** | Officially requires **16 GB+ VRAM** & Linux-tested stack. **NOT installed locally** by policy. |
| **9** | **Blender 5.3 Prep Stack** (`blender_factory_worker.py`, `game_asset_prep_worker.py`, `Rigify`, `Node Wrangler`, `Cell Fracture`, `Mio3 UV`, `Bool Tool`, `Sapling Tree Gen`, `MPFB2` CC0) | **`INSTALLED_AND_VERIFIED`** | GPLv3 / Studio-Owned | Exported assets 100% commercially yours (`MPFB2` CC0) | CPU-first geometry prep + guarded GPU rendering; all 7 Blender extensions verified `(True, True)` + `3/3` prep tests OK. |
| **10** | **glTF/GLB Pipeline** (`@gltf-transform/cli 4.5.1` + `meshoptimizer` + Unity `glTFast 6.10.1`) | **`INSTALLED_AND_VERIFIED`** | **MIT** / **Apache 2.0** | Outputs 100% commercially yours | CPU-only (`7ms`, `68.9%` `EXT_meshopt_compression` verified live). |
| **11** | **Hybrid Resource Orchestrator** (`resource_orchestrator.py` on `gpu_guard.py`) | **`INSTALLED_AND_VERIFIED`** | Studio-Owned | N/A | Dynamic live VRAM + RAM preflight, single `Assets\_Pipeline\gpu.lock`, JSONL telemetry, `4/4` unit tests OK. |

---

## 2. Asset Library Management Decision: Modified `Game-Asset-Manager` vs `Connecter 8`

| Criterion | Modified `Game-Asset-Manager` + Studio Gallery (`8765`) (**PRIMARY**) | `Connecter 8` (Design Connected) (**COMPLEMENTARY EVALUATION ONLY**) |
| :--- | :--- | :--- |
| **Install & License** | Installed (`Tools\Game-Asset-Manager`, GPLv3) + Studio Gallery (Studio-owned). 100% open-source & local. | **Not installed** (`CONNECTER_INSTALLED: []`). Proprietary: Free Personal (~70% features) / Paid Suite for team/versioning. |
| **Custom Studio Buttons & Workflows** | **Winner:** Direct `knowledge.db` integration, `SigLIP 2` re-tag, `Hunyuan3D-Paint`, `xatlas` UV, one-click `Unity glTFast` export, `unified_search.py` (`169–245ms`). | No native integration with `knowledge.db`, `AutonomousPipeline`, or custom studio dispatch buttons. |
| **3D Previews, PLY, USD & Gaussian Splats** | Embedded `<model-viewer>` (GLB/WebP) + `Online3DViewer` (OBJ/FBX/PLY); Blender 5.3 natively imports/renders PLY, SPZ, OpenUSD, and Gaussian Splats. | Strong desktop viewport for ArchViz/USD/PLY + Blender bridge plugin (worth benchmarking ONLY on a **representative isolated copy** of ~200 assets). |
| **Database & Filesystem Safety** | Single SQLite WAL (`knowledge.db`), `manual_user_locked=1` respected, zero concurrent mutation risk. | **Hard Rule:** NEVER point Connecter 8 at the live `G:\Games-dev\Assets\` folder concurrently with Studio Gallery / `knowledge.db`. |
| **Decision** | **RETAIN AS PRIMARY.** Do not replace unless a controlled representative-copy benchmark proves measurable superiority without losing studio automation. | **`READY_FOR_CONTROLLED_TEST`** *(optional isolated-copy evaluation only)*. |

---

## 3. Hybrid Resource Orchestration & Environment Registry

- **Canonical Orchestrator:** [resource_orchestrator.py](file:///G:/Games-dev/AutonomousPipeline/tools/resource_orchestrator.py) (tests: [test_phase9_resource_orchestrator.py](file:///G:/Games-dev/AutonomousPipeline/tests/test_phase9_resource_orchestrator.py)) — built strictly on `tools/gpu_guard.py` (`Assets\_Pipeline\gpu.lock`, zero competing lock).
- **Dynamic Preflight:** Samples live `nvidia-smi` free VRAM and Windows `GlobalMemoryStatusEx` free RAM before every heavy job; emits `WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS` when Unity (`7800`) is open rather than force-closing user apps; never assumes RAM offloading guarantees execution; logs every run to `AutonomousPipeline\logs\resource_orchestrator_telemetry.jsonl`.
- **Isolated Environments Preserved:**
  - `AutonomousPipeline\.venv` (`Python 3.11`, SDK/orchestrator/tests)
  - `Tools\ComfyUI\.venv` (`Python 3.11`, `torch 2.7.1+cu128` — **UNTOUCHED**)
  - `Tools\ComfyUI\.venv_cu130` (`Python 3.11`, `torch 2.14.1+cu130`, `nvcc 13.5.37` — **PRESERVED**)
  - `Tools\gltf-pipeline` (`Node 24.21.0`, `@gltf-transform/cli 4.5.1` + `meshoptimizer`)
  - Blender `5.3.0` MSIX (`Python 3.13.13`, `7` verified extensions/add-ons)

---

## 4. Explicit List of Remaining Blockers
1. **Commercial License Sign-Off:** `3,131/3,131` `knowledge.db` rows marked `license='UNKNOWN'` (contains third-party IP rips); Tencent `Hunyuan3D-2.1` Community commercial restrictions; `GVHMR` non-commercial/SMPL restrictions.
2. **Deferred Multi-GB Weight Approvals:** `FLUX.1-schnell` GGUF (`~8–10 GB`, Apache 2.0), `UniRig` (`~3–5 GB`, MIT), and `Hunyuan3D-2.1` shape `DiT` (`~6–8 GB`) await explicit user approval before downloading.
3. **External-Server GPU Requirement:** `TRELLIS` (`16 GB+` VRAM), `SkinTokens` (`14 GB+` VRAM), and `GVHMR` (`12–16 GB` VRAM) cannot run reliably on RTX 5060 `8 GB` locally.
4. **Unbuilt / Prebuilt Binaries:** `Material Maker` (MIT Windows binary), `AutoRemesher` (MIT C++ build), and `UniTask` (UPM Git URL install when user approves modifying `UnityAssetLab/Packages/manifest.json`).

---

## 5. LocalAI (`mudler/LocalAI`) Deep Evaluation & Option C Integration Plan

### 5.1 Architectural Decision: **Option C — Limited Backend for Selected Capabilities Only**
- **Why NOT Option A (Primary Unified Gateway):** Duplicates verified Ollama (`11434`, `17` models), `hybrid_gateway.py` (`8788`), CPU `txtai` (`8789`), and cannot replace ComfyUI's node-graph PBR/ControlNet pipelines.
- **Why NOT Option B (Full Secondary Engine):** Running full Docker/WSL2 LocalAI incurs a `~500 MB–1 GB` VRAM virtualization tax (unacceptable on RTX 5060 `8 GB`) and duplicates ComfyUI/Ollama.
- **Why NOT Option D (Reject Completely):** LocalAI's pure C++/GGML backends (**`kimodo.cpp`** text-to-motion, **`Kokoro-82M`/`magpie-tts.cpp`** offline TTS, and **`depth-anything.cpp`** depth maps) fill genuine studio gaps with **zero Python/PyTorch/CUDA venv conflicts**!
- **Selected Option C:** Deploy LocalAI (or standalone native Windows C++ backend binary, **not** WSL2 Docker) on an isolated port (`127.0.0.1:8790`), started **on-demand only** under `resource_orchestrator.py` + `gpu_guard.py`, strictly for: (1) `kimodo.cpp` (SOMA skeleton), (2) lightweight offline TTS (`Kokoro-82M`), and (3) `depth-anything.cpp` (plus optional guarded `trellis2.cpp` `512³` geometry-only pilot after DINOv3 license verification).

### 5.2 Resource-Safe Integration Architecture (No Competing GPU Scheduler)
- **Single Lock Ownership:** LocalAI MUST NOT run as an always-on GPU daemon competing with ComfyUI/Blender/Ollama. `resource_orchestrator.py` owns `Assets\_Pipeline\gpu.lock` (`gpu_guard.gpu_job()`), enforces `LOCALAI_SINGLE_ACTIVE_BACKEND=true`, `LOCALAI_WATCHDOG_IDLE=true`, `LOCALAI_WATCHDOG_IDLE_TIMEOUT=60s`, and explicitly unloads/stops the backend after task completion.
- **Exact Proposed API Routes & Worker Interface (`AutonomousPipeline/tools/localai_selective_client.py` — Not Yet Built):**
  - `POST http://127.0.0.1:8790/v1/audio/speech` → `generate_npc_scratch_voice(text, voice, out_wav)` (CPU/light GPU)
  - `POST http://127.0.0.1:8790/3d/generations` (or `kimodo.cpp` CLI/HTTP) → `generate_motion_soma_glb(prompt, out_glb)` (CPU/Vulkan chunked via `KIMODO_TEXT_LAYER_CHUNK=4..8` → Blender 5.3 retarget → Unity FBX)
  - `POST http://127.0.0.1:8790/v1/depth` → `estimate_depth_map(image_path, out_png)`
- **Exact Prerequisites & Blockers Before Pilot:**
  1. Explicit user approval for pilot binary download (native Windows CUDA/Vulkan build, zero `.venv` mutation).
  2. HuggingFace agreement for Meta Llama 3 text encoder (required by `kimodo.cpp` SOMA).
  3. Separate license verification of DINOv3 encoder weights before any `trellis2.cpp` `512³` commercial test.

### 5.3 Minimal Reversible Pilot Plan (Zero Risk to Production)
1. **Isolated Directory:** Stage native Windows LocalAI / `kimodo.cpp` binary inside `G:\Games-dev\Tools\LocalAI_Pilot\` (zero changes to `ComfyUI\.venv`, `.venv_cu130`, Ollama, or `knowledge.db`).
2. **Pilot Test 1 (CPU/Low-VRAM):** Generate 1 short SOMA motion clip (`kimodo.cpp`, `KIMODO_TEXT_LAYER_CHUNK=4`, `"character walks forward and crouches"`) → measure peak VRAM/RAM via `resource_orchestrator.py` → retarget in Blender 5.3 → verify `.fbx` import in Unity.
3. **Pilot Test 2 (CPU TTS):** Generate 1 NPC voice WAV via `Kokoro-82M` → verify `<1 GB` footprint and clean unload.
4. **Instant Rollback:** Delete `G:\Games-dev\Tools\LocalAI_Pilot\` — zero host or environment side effects.
