# Global GitHub Discovery & Best-in-Class Studio Tool Selection (`G:\Games-dev`)
**Date:** 2026-12-06 | **Hardware Baseline:** RTX 5060 `8 GB` | **Portals:** Unity `6000.6.10f1`, Blender `5.3.0`, ComfyUI `0.47.0`, VS `2026 18.12`

## 1. Category-by-Category Ranking & Selection

| Capability Category | Best-in-Class Candidate(s) | License (Code / Model / Output) | Verdict | Status in Studio |
| :--- | :--- | :--- | :---: | :--- |
| **glTF/GLB Compression, Optimization & Inspection** | **`@gltf-transform/cli 4.5.1` + `zeux/meshoptimizer`** | **MIT** (Code & outputs 100% commercial-safe) | **`PRIMARY`** | **INSTALLED & LIVE VERIFIED** (`G:\Games-dev\Tools\gltf-pipeline`, `131.5 KB → 40.9 KB` `68.9%` smaller in `7ms`, native `EXT_meshopt_compression` for Unity `glTFast 6.10.1`) |
| **Character Creation (Humanoid Base + Blendshapes)** | **`MPFB2` (`bl_ext.blender_org.mpfb`)** | GPLv3 tool / **CC0 1.0 Public Domain assets** | **`PRIMARY`** | **INSTALLED & VERIFIED `(True, True)`** in Blender 5.3 (`Build 20261010`, Rigify-ready) |
| **UV Editing & Unwrapping** | **`Mio3 UV` (`bl_ext.blender_org.mio3_uv`)** + `xatlas` (`mesh_optimizer.py`) | GPLv3 tool / **MIT** (`xatlas`) | **`PRIMARY`** | **INSTALLED & VERIFIED `(True, True)`** in Blender 5.3 + `xatlas` verified (`0.05s`) |
| **Hard-Surface Modeling (Weapons & Vehicles)** | **`Bool Tool` (`bl_ext.blender_org.bool_tool`)** + `game_asset_prep_worker.py` | GPLv3 tool / Studio-owned | **`PRIMARY`** | **INSTALLED & VERIFIED `(True, True)`** in Blender 5.3 + `3/3` prep worker tests OK |
| **Vegetation & Environment Generation** | **`Sapling Tree Gen` (`bl_ext.blender_org.sapling_tree_gen`)** + Unity `Terrain Tools 5.3.4` | GPLv3 tool / Unity Companion | **`PRIMARY`** | **INSTALLED & VERIFIED `(True, True)`** in Blender 5.3 + Unity `Terrain Tools 5.3.4` live |
| **Destruction & Fracture** | **`Cell Fracture` (`bl_ext.blender_org.cell_fracture`)** | GPLv3 tool (exported shards 100% yours) | **`PRIMARY`** | **INSTALLED & VERIFIED `(True, True)`** in Blender 5.3 |
| **Rigging & Retargeting** | Blender **`Rigify`** + `MixamoHumanoidImporter.cs` + Unity `Animation Rigging 6.6.0` | GPLv3 / Unity Companion | **`ALREADY_COVERED`** | Verified operational (`543` Mixamo FBX clips + `Rigify` enabled) |
| **AI Auto-Rigging (Creatures/Non-Humanoid)** | **`VAST-AI-Research/UniRig`** (already cloned in `Tools\UniRig`) | **MIT** | **`SECONDARY`** | Deferred until isolated Py3.11 venv + `~3–5 GB` weights approved |
| **Procedural PBR Materials** | **`RodZill4/material-maker`** (cloned in `Tools\material-maker`) + Blender `Node Wrangler` | **MIT** / GPLv3 | **`PRIMARY`** | `Node Wrangler` verified `(True, True)`; `material-maker` Windows release binary deferred |
| **Commercial-Safe Image-to-3D (Replacing Tencent Hunyuan3D)** | **`microsoft/TRELLIS` (TRELLIS / TRELLIS.2)** & `VAST-AI-Research/TripoSG` | **MIT** (Code AND Weights!) | **`RESEARCH_ONLY`** *(for 8GB VRAM)* | Needs INT8 quantization + `512³` tuning on RTX 5060 `8 GB`; defer multi-GB weight download until explicitly approved |
| **Commercial-Safe 2D Concept & Texture Gen (ComfyUI)** | **`city96/ComfyUI-GGUF`** + **`FLUX.1-schnell` (`Q4_K_S`)** | **Apache 2.0** (Code & Weights) | **`PRIMARY`** *(when 2D gen needed)* | Deferred — do not download `~8–10 GB` GGUF + T5 weights without explicit approval |
| **Unity Real-Time Lip-Sync** | **`hecomi/uLipSync`** | **MIT** | **`PRIMARY`** *(for Stage 4/5)* | Native Unity 6 Burst/Jobs MFCC lip-sync; install when character dialogue milestone begins |
| **Unity Branching Narrative / Missions** | **`inkle/ink-unity-integration`** | **MIT** | **`PRIMARY`** *(for Stage 5)* | Deterministic git-friendly narrative runtime; install at Milestone 5 |
| **Gaussian Splatting (Unity 6)** | **`aras-p/UnityGaussianSplatting`** | **MIT** | **`OPTIONAL`** | Native PLY/SPZ rendering in Unity 6 URP if photogrammetry/3DGS environments are added |
| **glTF 2.0 Spec Validation** | Khronos **`glTF-Validator`** | **Apache 2.0** | **`OPTIONAL`** | Complements `gltf-transform inspect` for CI validation |
| **Legacy ASCII/v6100 FBX Rescue** | **`assimp` / `FBX2glTF`** (open-source CLI) | **BSD-3 / MIT** | **`SECONDARY`** | Directly solves the `23+` legacy ASCII/v6100 FBX failures found in `knowledge.db` |
| **Asset Search, Tagging & Visual QA** | `unified_search.py` (`FTS5` + CPU `txtai 8789`), `SigLIP 2`, `CLAP`, `vision_qa_client.py` (`qwen35-08b-vision`) | Apache 2.0 / MIT | **`ALREADY_COVERED`** | Verified operational across `3,131` assets |
| **Rejected Candidates** | `StableGen 0.5.0`, `wiggle_2.py`, `Wan2.1 14B` / `HunyuanVideo`, `Convai` (for core offline gameplay), `Hunyuan3D-2.1` (for unreviewed commercial shipping) | Mixed / Restricted / Too Heavy | **`REJECT`** | Redundant, Blender 3.0 legacy, exceeds `8 GB` VRAM, cloud-locked, or commercially restricted |

## 2. What Was Installed & Live-Verified Today
1. **`bl_ext.blender_org.mio3_uv`** — `(True, True)` in Blender 5.3.0
2. **`bl_ext.blender_org.bool_tool`** — `(True, True)` in Blender 5.3.0
3. **`bl_ext.blender_org.sapling_tree_gen`** — `(True, True)` in Blender 5.3.0
4. **`bl_ext.blender_org.mpfb`** (`Build 20261010`, CC0 humanoid generator) — `(True, True)` in Blender 5.3.0
5. **`@gltf-transform/cli 4.5.1` + `meshoptimizer`** (MIT, isolated in `G:\Games-dev\Tools\gltf-pipeline`) — live-verified compressing a Blender 5.3 `.glb` from `131,536 B → 40,856 B` (`68.9%` reduction in `7ms`).

## 3. What Remains Missing & Prevents Complete Production Readiness
1. **Asset Library Licensing Triage (`CRITICAL`):** `3,131 / 3,131` rows in `knowledge.db` currently have `license = 'UNKNOWN'`, and several packs contain third-party IP rips (`Marvel`, `Killzone`, etc.) that must be tagged `reference_only` so they never enter a commercial build.
2. **Unity C# Gameplay Codebase (`0` runtime scripts):** All Unity 6 packages are verified live, but Milestones 1–5 in [GAMEPLAY_ENGINEERING_ROADMAP.md](file:///G:/Games-dev/docs/architecture/GAMEPLAY_ENGINEERING_ROADMAP.md) have not started yet.
3. **Commercial-Safe 2D/3D AI Weights (Deferred):** Zero commercial-safe 2D diffusion (`FLUX.1-schnell` GGUF) or MIT 3D gen (`TRELLIS` / `UniRig`) weights downloaded yet (awaiting explicit approval).
4. **Background Studio Daemons:** Restart `START_STUDIO_ALL.bat` (`8765`/`8787`/`8788`/`8789`) when resuming live Gallery/Control Center operations.
