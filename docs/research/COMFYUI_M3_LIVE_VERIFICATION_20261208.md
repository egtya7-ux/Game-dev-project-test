# ComfyUI M3 ? Priority 1/2 Live Verification (2026-12-08)

Source: completed work in `work/comfyui-audio-20261208`, reconciled into the canonical `Sandbox/[ComfyUIAudio][Studio][Prototype]` directory. The prototype is separate from production ComfyUI and does not change the frozen production virtual environment.

## Verified workflow evidence recorded by Agent B

- ComfyUI `0.47.0`, launched with `--lowvram` and guarded by the existing `gpu.lock` contract.
- Flux.1-schnell GGUF (`Q4_K_S`) + T5-XXL GGUF (`Q4_K_M`) + CLIP-L + AE/VAE + `VAEDecodeTiled`: `84.53s`, output `1024x1024`.
- 4x-UltraSharp upscale: `4.02s`, output `2048x2048`.
- BiRefNet background removal: `40.31s`, `512x512` mask and RGBA output with nontrivial alpha.
- Explicit ComfyUI `POST /free` returned `200 OK`; GPU lock was released; PNG outputs were checked with Pillow and visually inspected.
- `MV-Adapter` was deferred: documented VRAM requirement exceeded the 8 GB RTX 5060 budget and its dependency pins conflicted with the frozen environment.

## Canonical files

- `Assets/_Pipeline/comfyui_audio/scripts/comfyui_m3_runner.py`
- `Assets/_Pipeline/comfyui_audio/config/*.json`
- `Assets/_Pipeline/comfyui_audio_adapter.py` and its mocked unit tests

The runner resolves `Tools/ComfyUI` and `Tools/_hf_cache` relative to the active repository root by default; `COMFYUI_ROOT` and `HF_HOME` may override them. This integration step did not execute GPU work, download models, or start ComfyUI.
