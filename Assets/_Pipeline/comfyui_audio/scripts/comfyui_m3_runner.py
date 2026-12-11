"""ComfyUI M3 Priority 1 & Priority 2 Verification Runner.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Launches ComfyUI 0.47.0 (--lowvram --listen 127.0.0.1 --port 8188) under
G:\\Games-dev\\Assets\\_Pipeline\\gpu.lock with HF_HOME=G:\\Games-dev\\Tools\\_hf_cache,
verifies ports 7800 (Unity) and 11434 (Ollama) are stopped, executes real
/prompt API workflows for:
  1. Priority 2: Flux.1-schnell GGUF (Q4_K_S) + T5-XXL GGUF (Q4_K_M) + CLIP-L +
     ae.safetensors + VAEDecodeTiled
  2. Priority 1a: 4x-UltraSharp upscale on staged 512x512 Flux output -> 2048x2048
  3. Priority 1b: BiRefNet native background removal -> Mask PNG + RGBA PNG
Validates all output PNGs with Pillow, copies artifacts + JSON report into
AutonomousPipeline/logs/m3_verification/, executes explicit POST /free (200 OK)
while ComfyUI is live, and cleanly terminates ComfyUI before releasing gpu.lock.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image, ImageStat

_SCRIPT_DIR = Path(__file__).resolve().parent
_PROTOTYPE_ROOT = _SCRIPT_DIR.parent
_CONFIG_DIR = _PROTOTYPE_ROOT / "config"
_WORKTREE_ROOT = Path(__file__).resolve().parents[4]
_AUTO_PIPELINE_DIR = _WORKTREE_ROOT / "AutonomousPipeline"
if str(_AUTO_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_AUTO_PIPELINE_DIR))

from tools import gpu_guard  # noqa: E402

COMFY_ROOT = Path(os.environ.get("COMFYUI_ROOT", _WORKTREE_ROOT / "Tools" / "ComfyUI")).expanduser()
COMFY_PYTHON = COMFY_ROOT / ".venv" / "Scripts" / "python.exe"
COMFY_URL = "http://127.0.0.1:8188"
COMFY_PORT = 8188
UNITY_PORT = 7800
OLLAMA_PORT = 11434
HF_HOME_DIR = Path(os.environ.get("HF_HOME", _WORKTREE_ROOT / "Tools" / "_hf_cache")).expanduser()
VERIFICATION_DIR = _AUTO_PIPELINE_DIR / "logs" / "m3_verification"

STARTUP_TIMEOUT_SEC = 120.0
WORKFLOW_TIMEOUT_SEC = 600.0
HTTP_TIMEOUT_SEC = 30.0
MIN_PNG_BYTES = 1800

REQUIRED_MODEL_PATHS: dict[str, Path] = {
    "ultrasharp_4x": COMFY_ROOT / "models" / "upscale_models" / "4x-UltraSharp.pth",
    "birefnet": COMFY_ROOT / "models" / "background_removal" / "birefnet.safetensors",
    "flux_schnell_gguf": COMFY_ROOT / "models" / "unet" / "flux1-schnell-Q4_K_S.gguf",
    "t5xxl_gguf": COMFY_ROOT / "models" / "clip" / "t5-v1_1-xxl-encoder-Q4_K_M.gguf",
    "clip_l": COMFY_ROOT / "models" / "clip" / "clip_l.safetensors",
    "ae_vae": COMFY_ROOT / "models" / "vae" / "ae.safetensors",
}

REQUIRED_NODES: tuple[str, ...] = (
    "UnetLoaderGGUF",
    "DualCLIPLoaderGGUF",
    "VAELoader",
    "CLIPTextEncodeFlux",
    "ConditioningZeroOut",
    "EmptySD3LatentImage",
    "KSampler",
    "VAEDecodeTiled",
    "SaveImage",
    "LoadImage",
    "UpscaleModelLoader",
    "ImageUpscaleWithModel",
    "LoadBackgroundRemovalModel",
    "RemoveBackground",
    "MaskToImage",
    "InvertMask",
    "JoinImageWithAlpha",
)


def verify_model_files() -> dict[str, dict[str, Any]]:
    """Confirm all Priority 1 and Priority 2 weights exist on disk and are non-empty."""
    results: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for name, path in REQUIRED_MODEL_PATHS.items():
        exists = path.is_file()
        size = path.stat().st_size if exists else 0
        magic = b""
        if exists and size >= 8:
            with path.open("rb") as fh:
                magic = fh.read(4)
        results[name] = {
            "path": str(path),
            "exists": exists,
            "size_bytes": size,
            "size_mib": round(size / (1024 * 1024), 2),
            "magic_hex": magic.hex(),
        }
        if not exists or size <= 0:
            missing.append(str(path))
    if missing:
        raise FileNotFoundError(f"Missing required model files: {missing}")
    return results


def assert_ports_clear() -> dict[str, bool]:
    """Ensure Unity (7800), Ollama (11434), and ComfyUI (8188) are not listening."""
    states = {
        "unity_7800_open": gpu_guard.port_open(UNITY_PORT),
        "ollama_11434_open": gpu_guard.port_open(OLLAMA_PORT),
        "comfyui_8188_open": gpu_guard.port_open(COMFY_PORT),
    }
    if states["unity_7800_open"]:
        raise RuntimeError("Unity Editor port 7800 is open; stop Unity before GPU work.")
    if states["ollama_11434_open"]:
        raise RuntimeError("Ollama port 11434 is open; stop Ollama before ComfyUI GPU work.")
    if states["comfyui_8188_open"]:
        raise RuntimeError("ComfyUI port 8188 is already listening; stop existing instance first.")
    return states


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout_sec: float = HTTP_TIMEOUT_SEC,
) -> tuple[int, dict[str, Any]]:
    """Send an HTTP JSON request with bounded timeout and return (status, parsed_json)."""
    bounded_timeout = min(float(timeout_sec), WORKFLOW_TIMEOUT_SEC)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=bounded_timeout) as resp:
        raw = resp.read().decode("utf-8")
        return int(resp.status), json.loads(raw) if raw.strip() else {}


def load_workflow_config(filename: str) -> dict[str, Any]:
    """Load a workflow API graph JSON from the prototype config directory."""
    cfg_path = _CONFIG_DIR / filename
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Workflow config not found: {cfg_path}")
    return json.loads(cfg_path.read_text(encoding="utf-8"))


def wait_for_comfyui_ready(
    proc: subprocess.Popen[bytes],
    *,
    timeout_sec: float = STARTUP_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Poll ComfyUI /system_stats until HTTP 200 or raise on timeout/early exit."""
    bounded_timeout = min(float(timeout_sec), WORKFLOW_TIMEOUT_SEC)
    deadline = time.monotonic() + bounded_timeout
    last_err = "not_started"
    while time.monotonic() < deadline:
        rc = proc.poll()
        if rc is not None:
            raise RuntimeError(f"ComfyUI exited early with return code {rc}")
        try:
            status, body = _http_json(f"{COMFY_URL}/system_stats", timeout_sec=5.0)
            if status == 200 and "system" in body:
                return body
        except Exception as exc:  # noqa: BLE001
            last_err = str(exc)
        time.sleep(1.5)
    raise TimeoutError(f"ComfyUI /system_stats not ready within {bounded_timeout}s ({last_err})")


def check_required_nodes() -> list[str]:
    """Verify all required ComfyUI nodes are registered in /object_info."""
    status, info = _http_json(f"{COMFY_URL}/object_info", timeout_sec=30.0)
    if status != 200:
        raise RuntimeError(f"Failed to query /object_info: HTTP {status}")
    missing = [node for node in REQUIRED_NODES if node not in info]
    if missing:
        raise RuntimeError(f"Missing required ComfyUI nodes: {missing}")
    return list(REQUIRED_NODES)


def submit_and_wait_workflow(
    name: str,
    graph: dict[str, Any],
    *,
    timeout_sec: float = WORKFLOW_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Submit a ComfyUI API prompt graph and poll /history/{prompt_id} until completion."""
    bounded_timeout = min(float(timeout_sec), WORKFLOW_TIMEOUT_SEC)
    t0 = time.monotonic()
    try:
        status, queued = _http_json(
            f"{COMFY_URL}/prompt",
            method="POST",
            payload={"prompt": graph},
            timeout_sec=30.0,
        )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Workflow {name} rejected by /prompt (HTTP {exc.code}): {body}") from exc

    if status != 200 or not queued.get("prompt_id"):
        raise RuntimeError(f"Workflow {name} submission failed: status={status}, body={queued}")
    prompt_id = str(queued["prompt_id"])

    deadline = time.monotonic() + bounded_timeout
    while time.monotonic() < deadline:
        time.sleep(2.0)
        try:
            _, hist = _http_json(f"{COMFY_URL}/history/{prompt_id}", timeout_sec=15.0)
        except Exception:  # noqa: BLE001
            continue
        if prompt_id in hist:
            entry = hist[prompt_id]
            run_status = entry.get("status", {})
            if run_status.get("status_str") == "error":
                raise RuntimeError(
                    f"Workflow {name} (prompt_id={prompt_id}) failed: {json.dumps(run_status)}"
                )
            return {
                "workflow": name,
                "prompt_id": prompt_id,
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "status": run_status,
                "outputs": entry.get("outputs", {}),
            }
    raise TimeoutError(f"Workflow {name} (prompt_id={prompt_id}) timed out after {bounded_timeout}s")


def resolve_saved_images(outputs: dict[str, Any], node_id: str) -> list[Path]:
    """Resolve ComfyUI SaveImage output paths under Tools/ComfyUI/output."""
    node_out = outputs.get(node_id, {})
    paths: list[Path] = []
    for item in node_out.get("images", []):
        sub = str(item.get("subfolder", "")).strip()
        filename = str(item.get("filename", "")).strip()
        base = COMFY_ROOT / "output"
        target = (base / sub / filename) if sub else (base / filename)
        if not target.is_file():
            raise FileNotFoundError(f"Expected ComfyUI output image missing: {target}")
        paths.append(target)
    if not paths:
        raise RuntimeError(f"No output images recorded for node {node_id}")
    return paths


def verify_png_artifact(
    png_path: Path,
    *,
    expected_size: tuple[int, int] | None = None,
    require_rgba: bool = False,
    require_alpha_variation: bool = False,
) -> dict[str, Any]:
    """Validate a generated PNG on disk with Pillow pixel and channel statistics."""
    if not png_path.is_file():
        raise FileNotFoundError(f"PNG not found: {png_path}")
    file_size = png_path.stat().st_size
    if file_size < MIN_PNG_BYTES:
        raise ValueError(f"PNG smaller than {MIN_PNG_BYTES} bytes ({file_size} B): {png_path}")

    with Image.open(png_path) as img:
        img.load()
        width, height = img.size
        mode = img.mode
        if expected_size is not None and (width, height) != expected_size:
            raise ValueError(
                f"Unexpected dimensions for {png_path.name}: got {(width, height)}, expected {expected_size}"
            )
        if require_rgba and mode != "RGBA":
            raise ValueError(f"Expected RGBA mode for {png_path.name}, got {mode}")

        rgb_img = img.convert("RGB")
        rgb_stat = ImageStat.Stat(rgb_img)
        rgb_stddev = [round(float(v), 3) for v in rgb_stat.stddev]
        if max(rgb_stddev) <= 0.5:
            raise ValueError(f"PNG appears blank/constant RGB ({rgb_stddev}): {png_path}")

        alpha_stats: dict[str, Any] | None = None
        if mode == "RGBA":
            alpha_band = img.getchannel("A")
            a_stat = ImageStat.Stat(alpha_band)
            a_min, a_max = alpha_band.getextrema()
            a_std = round(float(a_stat.stddev[0]), 3)
            alpha_stats = {"min": int(a_min), "max": int(a_max), "stddev": a_std}
            if require_alpha_variation and (a_std <= 1.0 or a_min == a_max):
                raise ValueError(f"RGBA alpha channel lacks foreground/background variation: {alpha_stats}")

    return {
        "file": str(png_path),
        "size_bytes": file_size,
        "width": width,
        "height": height,
        "mode": mode,
        "rgb_stddev": rgb_stddev,
        "alpha": alpha_stats,
    }


def stage_downscaled_input(src_png: Path, dst_name: str = "m3_input.png", size: tuple[int, int] = (512, 512)) -> Path:
    """Create a 512x512 RGB PNG copy of the Flux output inside ComfyUI/input."""
    input_dir = COMFY_ROOT / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    dst_path = input_dir / dst_name
    with Image.open(src_png) as img:
        resized = img.convert("RGB").resize(size, Image.Resampling.LANCZOS)
        resized.save(dst_path, format="PNG")
    return dst_path


def call_comfyui_free_live() -> dict[str, Any]:
    """Explicitly call POST /free while ComfyUI 8188 is still running and assert HTTP 200."""
    status, body = _http_json(
        f"{COMFY_URL}/free",
        method="POST",
        payload={"unload_models": True, "free_memory": True},
        timeout_sec=30.0,
    )
    if status != 200:
        raise RuntimeError(f"POST /free returned HTTP {status}: {body}")
    return {"ok": True, "status": status, "body": body}


def terminate_comfyui_process(proc: subprocess.Popen[bytes]) -> dict[str, Any]:
    """Terminate the ComfyUI subprocess cleanly and confirm exit."""
    if proc.poll() is not None:
        return {"already_exited": True, "returncode": proc.returncode}
    proc.terminate()
    try:
        rc = proc.wait(timeout=15.0)
        return {"terminated_gracefully": True, "returncode": rc}
    except subprocess.TimeoutExpired:
        killed = gpu_guard.terminate_pid(proc.pid)
        return {"terminated_gracefully": False, "taskkill_stopped": killed}


def run_m3_smoke(timeout_sec: float = WORKFLOW_TIMEOUT_SEC) -> dict[str, Any]:
    """Execute the full M3 Priority 1 & Priority 2 ComfyUI smoke verification suite."""
    bounded_timeout = min(float(timeout_sec), WORKFLOW_TIMEOUT_SEC)
    HF_HOME_DIR.mkdir(parents=True, exist_ok=True)
    VERIFICATION_DIR.mkdir(parents=True, exist_ok=True)

    models_info = verify_model_files()
    ports_before = assert_ports_clear()
    log_path = VERIFICATION_DIR / "comfyui_m3_server.log"

    report: dict[str, Any] = {
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "hf_home": str(HF_HOME_DIR),
        "ports_before": ports_before,
        "models": models_info,
        "workflows": {},
        "artifacts": {},
    }

    with gpu_guard.gpu_job(owner="m3_comfyui_smoke", uses_comfyui=True) as lock_info:
        env = dict(os.environ)
        env["HF_HOME"] = str(HF_HOME_DIR)
        env["PYTHONUNBUFFERED"] = "1"

        with log_path.open("wb") as log_fh:
            proc = subprocess.Popen(
                [
                    str(COMFY_PYTHON),
                    "main.py",
                    "--lowvram",
                    "--listen",
                    "127.0.0.1",
                    "--port",
                    str(COMFY_PORT),
                ],
                cwd=str(COMFY_ROOT),
                env=env,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
            )
            lock_info["register_child"](proc.pid)

            try:
                stats = wait_for_comfyui_ready(proc, timeout_sec=STARTUP_TIMEOUT_SEC)
                report["comfyui_version"] = stats.get("system", {}).get("comfyui_version")
                report["verified_nodes"] = check_required_nodes()

                # 1. Priority 2: Flux.1-schnell GGUF + VAEDecodeTiled (1024x1024)
                flux_graph = load_workflow_config("flux_schnell_gguf_tiled.json")
                flux_res = submit_and_wait_workflow("flux_schnell_gguf_tiled", flux_graph, timeout_sec=bounded_timeout)
                flux_png = resolve_saved_images(flux_res["outputs"], "9")[0]
                flux_check = verify_png_artifact(flux_png, expected_size=(1024, 1024))
                report["workflows"]["flux_schnell_gguf_tiled"] = flux_res
                report["artifacts"]["flux_schnell"] = flux_check

                # Stage 512x512 non-trivial input from Flux output for P1 tests
                staged_input = stage_downscaled_input(flux_png, dst_name="m3_input.png", size=(512, 512))
                input_check = verify_png_artifact(staged_input, expected_size=(512, 512))
                report["artifacts"]["staged_input"] = input_check

                # 2. Priority 1a: 4x-UltraSharp Upscale (512x512 -> 2048x2048)
                upscale_graph = load_workflow_config("ultrasharp_4x_upscale.json")
                upscale_res = submit_and_wait_workflow("ultrasharp_4x_upscale", upscale_graph, timeout_sec=bounded_timeout)
                upscale_png = resolve_saved_images(upscale_res["outputs"], "4")[0]
                upscale_check = verify_png_artifact(upscale_png, expected_size=(2048, 2048))
                report["workflows"]["ultrasharp_4x_upscale"] = upscale_res
                report["artifacts"]["ultrasharp_4x"] = upscale_check

                # 3. Priority 1b: BiRefNet Background Removal (Mask + RGBA)
                biref_graph = load_workflow_config("birefnet_bg_removal.json")
                biref_res = submit_and_wait_workflow("birefnet_bg_removal", biref_graph, timeout_sec=bounded_timeout)
                mask_png = resolve_saved_images(biref_res["outputs"], "5")[0]
                rgba_png = resolve_saved_images(biref_res["outputs"], "8")[0]
                mask_check = verify_png_artifact(mask_png, expected_size=(512, 512))
                rgba_check = verify_png_artifact(
                    rgba_png,
                    expected_size=(512, 512),
                    require_rgba=True,
                    require_alpha_variation=True,
                )
                report["workflows"]["birefnet_bg_removal"] = biref_res
                report["artifacts"]["birefnet_mask"] = mask_check
                report["artifacts"]["birefnet_rgba"] = rgba_check

                # Copy verification outputs into gitignored AutonomousPipeline/logs/m3_verification
                copied: dict[str, str] = {}
                for label, src in (
                    ("m3_input.png", staged_input),
                    ("m3_flux_schnell.png", flux_png),
                    ("m3_ultrasharp_4x.png", upscale_png),
                    ("m3_birefnet_mask.png", mask_png),
                    ("m3_birefnet_rgba.png", rgba_png),
                ):
                    dst = VERIFICATION_DIR / label
                    shutil.copy2(src, dst)
                    copied[label] = str(dst)
                report["copied_verification_files"] = copied
            finally:
                try:
                    report["comfy_free_live"] = call_comfyui_free_live()
                except Exception as free_exc:  # noqa: BLE001
                    report["comfy_free_live"] = {"ok": False, "error": str(free_exc)}
                report["comfy_shutdown"] = terminate_comfyui_process(proc)

    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    report["google_protobuf_error_count"] = log_text.lower().count("google.protobuf")
    report["gpu_lock_exists_after"] = gpu_guard.GPU_LOCK.exists()
    report["comfyui_8188_open_after"] = gpu_guard.port_open(COMFY_PORT)

    report_path = VERIFICATION_DIR / "m3_verification_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    report["report_path"] = str(report_path)
    return report


def main() -> int:
    """CLI entrypoint for M3 ComfyUI Priority 1 & Priority 2 verification."""
    parser = argparse.ArgumentParser(description="ComfyUI M3 Priority 1 & Priority 2 Runner")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Verify model files, workflow configs, and port isolation without launching ComfyUI",
    )
    parser.add_argument(
        "--timeout-sec",
        type=float,
        default=WORKFLOW_TIMEOUT_SEC,
        help="Per-workflow timeout in seconds (bounded <= 600s)",
    )
    args = parser.parse_args()

    if args.check_only:
        summary = {
            "models": verify_model_files(),
            "ports": assert_ports_clear(),
            "configs": [
                p.name
                for p in sorted(_CONFIG_DIR.glob("*.json"))
                if load_workflow_config(p.name)
            ],
            "hf_home": str(HF_HOME_DIR),
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    result = run_m3_smoke(timeout_sec=args.timeout_sec)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    free_ok = bool(result.get("comfy_free_live", {}).get("ok"))
    proto_ok = result.get("google_protobuf_error_count", 1) == 0
    lock_ok = not bool(result.get("gpu_lock_exists_after", True))
    return 0 if (free_ok and proto_ok and lock_ok) else 1


if __name__ == "__main__":
    raise SystemExit(main())
