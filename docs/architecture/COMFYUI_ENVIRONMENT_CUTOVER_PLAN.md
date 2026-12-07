# ComfyUI Environment Cutover Plan (`.venv` → `.venv_cu130`)
**Date:** 2026-12-06 | **Status:** `PLANNED_NOT_EXECUTED` (Production remains on verified `.venv` `torch 2.7.1+cu128`)

## 1. Current State Summary
- **Production Environment (ACTIVE BASELINE — UNTOUCHED):**
  - Path: `G:\Games-dev\Tools\ComfyUI\.venv`
  - Stack: Python `3.11.0`, `torch 2.7.1+cu128`, `192` packages
  - Rollback Freeze: `G:\Games-dev\AutonomousPipeline\logs\comfyui_venv_rollback_freeze.txt`
  - Evidence: Live-verified `Hunyuan3D-2.1` PBR paint (`292.1s`, `--lowvram`, `magnum_44_hy3d_paint_test.glb`), `SigLIP 2`, `CLAP`, CPU `txtai 8789`.
- **Candidate Environment (ISOLATED — KERNELS VERIFIED):**
  - Path: `G:\Games-dev\Tools\ComfyUI\.venv_cu130`
  - Stack: Python `3.11.0`, `torch 2.14.1+cu130`, `nvcc 13.5.37` (isolated inside `nvidia\cu13`), `MSVC 14.52.37025`, `custom_rasterizer_kernel.cp311-win_amd64.pyd` (`sm_120`), `mesh_inpaint_processor.cp311-win_amd64.pyd`.
  - Evidence: Live RTX 5060 `custom_rasterizer.rasterize` execution (`HIT_PIXELS=496`, `VRAM=0.0 MB` after cleanup).

## 2. Preconditions Before Cutover (All Required)
1. Explicit user authorization to run a staged ComfyUI server cutover test.
2. Unity Editor (`7800`/`7801`), Blender GPU renders, and Ollama (`11434`) stopped; `Assets\_Pipeline\gpu.lock` free.
3. Verify `txtai_search_service.py` (`8789`, CPU-only) and `semantic_classifier.py` (`SigLIP 2`/`CLAP`) either remain pinned to `.venv` or pass full parity tests on `.venv_cu130`.

## 3. Staged Cutover Procedure (Zero-Risk Canary)
1. **Canary Boot (Alternate Port `8189`):** Launch `Tools\ComfyUI\.venv_cu130\Scripts\python.exe main.py --lowvram --port 8189` without touching `START_COMFYUI_LOWVRAM.bat` or `.venv`.
2. **Node Parity Check:** Query `GET http://127.0.0.1:8189/object_info` and confirm `>= 26` `Hy3D*` nodes load with `0` import errors.
3. **Single Fixture Paint Test:** Run one temporary mesh paint job, verify output `.glb` size > 0, inspect VRAM peak (`< 7.8 GB`), and verify `POST http://127.0.0.1:8189/free` returns VRAM to idle baseline.
4. **Cutover (Only After Steps 1–3 Pass):** Add `START_COMFYUI_LOWVRAM_CU130.bat` (keep `START_COMFYUI_LOWVRAM.bat` intact as fallback) and update `control_center.py` only after user sign-off.

## 4. Instant Rollback Procedure (< 10 Seconds)
1. Stop any ComfyUI process running from `.venv_cu130`.
2. Restart ComfyUI via the untouched `G:\Games-dev\Tools\ComfyUI\START_COMFYUI_LOWVRAM.bat` (uses `.venv` `torch 2.7.1+cu128`).
3. If `rasterizer.h` revert is ever needed: `git -C G:\Games-dev\Tools\ComfyUI\custom_nodes\ComfyUI-Hunyuan3d-2-1 checkout -- hy3dpaint/custom_rasterizer/lib/custom_rasterizer_kernel/rasterizer.h`.
