# ComfyUI Audio / M3 workflow integration

Canonical, tracked location for the ComfyUI prototype adapter and M3 verification runner. Production ComfyUI environment remains frozen; no automatic GPU jobs are launched.

- `scripts/comfyui_m3_runner.py` ? explicit `--check-only` or live M3 workflow runner.
- `config/*.json` ? ComfyUI API workflow graphs.
- Set `COMFYUI_ROOT` and `HF_HOME` to override repository-relative defaults.
