"""ComfyUI Hunyuan3D-2.1 Paint API Bridge for Games-dev Studio.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Connects AutonomousPipeline to local ComfyUI core Hunyuan3D 2.1 image-to-mesh
(--lowvram on RTX 5060 8GB). The separate PBR paint extension is optional and
is reported unavailable unless its actual custom nodes are loaded.

Usage:
    python comfyui_hunyuan_paint.py --check
    python comfyui_hunyuan_paint.py --install-workflow
    python comfyui_hunyuan_paint.py --paint <mesh_path> --ref <ref_image_path> --out-name <name>
    python comfyui_hunyuan_paint.py --free-vram
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from tools.gpu_guard import gpu_job  # noqa: E402

COMFY_ROOT = Path(r"G:\Games-dev\Tools\ComfyUI")
COMFY_URL = "http://127.0.0.1:8188"
COMFY_PY = COMFY_ROOT / ".venv_cu130" / "Scripts" / "python.exe"
AI_MODELS_ROOT = Path(r"G:\AI\Models")
HF_HUB_CACHE = AI_MODELS_ROOT / "HuggingFace" / "hub"
EXAMPLE_WF = Path(__file__).resolve().parent.parent / "workflows" / "comfyui" / "Hunyuan3D_2_1_Studio.json"
USER_WF_DIR = COMFY_ROOT / "user" / "default" / "workflows"
STUDIO_WF = USER_WF_DIR / "Hunyuan3D_2_1_Studio.json"
MODEL_CHECKPOINT = COMFY_ROOT / "models" / "checkpoints" / "hunyuan_3d_v2.1.safetensors"
LICENSE_FILE = COMFY_ROOT / "custom_nodes" / "ComfyUI-Hunyuan3d-2-1" / "LICENSE"
NOTICE_FILE = LICENSE_FILE.parent / "Notice.txt"
LICENSE_ACCEPTANCE_FILE = _PROJECT_ROOT / "logs" / "license_acceptance" / "hunyuan3d21.json"
NATIVE_HUNYUAN_NODES = {"ImageOnlyCheckpointLoader", "Hunyuan3Dv2Conditioning", "EmptyLatentHunyuan3Dv2", "VAEDecodeHunyuan3D", "VoxelToMesh"}
PAINT_HUNYUAN_NODES = {"Hy3D21LoadMesh", "Hy3D21MeshUVWrap", "Hy3D21CameraConfig", "Hy3DMultiViewsGenerator", "Hy3DBakeMultiViews", "Hy3DInPaint"}
PAINT_DEPENDENCIES = {
    "custom_rasterizer": "custom_rasterizer",
    "mesh_inpaint_processor": "mesh_inpaint_processor",
    "trimesh": "trimesh",
    "pymeshlab": "pymeshlab",
    "pygltflib": "pygltflib",
    "xatlas": "xatlas",
    "open3d": "open3d",
    "omegaconf": "omegaconf",
    "pyyaml": "yaml",
    "configargparse": "configargparse",
    "transformers": "transformers",
    "diffusers": "diffusers",
    "accelerate": "accelerate",
    "pytorch-lightning": "pytorch_lightning",
    "opencv-python": "cv2",
    "huggingface-hub": "huggingface_hub",
    "safetensors": "safetensors",
    "scikit-image": "skimage",
    "pybind11": "pybind11",
    "timm": "timm",
}
PAINT_REPO = "tencent/Hunyuan3D-2.1"
DINO_REPO = "facebook/dinov2-giant"
PAINT_REQUIRED_FILES = (
    "hunyuan3d-paintpbr-v2-1/model_index.json",
    "hunyuan3d-paintpbr-v2-1/unet/diffusion_pytorch_model.bin",
    "hunyuan3d-paintpbr-v2-1/vae/diffusion_pytorch_model.bin",
    "hunyuan3d-paintpbr-v2-1/image_encoder/model.safetensors",
    "hunyuan3d-paintpbr-v2-1/text_encoder/pytorch_model.bin",
)



def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def license_acceptance_status() -> dict[str, Any]:
    """Verify owner approval against the exact installed Tencent license and Notice."""
    result: dict[str, Any] = {
        "accepted": False,
        "license_file_present": LICENSE_FILE.is_file(),
        "notice_file_present": NOTICE_FILE.is_file(),
        "acceptance_record_present": LICENSE_ACCEPTANCE_FILE.is_file(),
        "reason": None,
    }
    if not result["license_file_present"]:
        result["reason"] = "HUNYUAN_LICENSE_FILE_MISSING"
        return result
    if not result["notice_file_present"]:
        result["reason"] = "HUNYUAN_NOTICE_FILE_MISSING"
        return result
    if not result["acceptance_record_present"]:
        result["reason"] = "HUNYUAN_ACCEPTANCE_RECORD_MISSING"
        return result
    try:
        license_hash = _sha256_path(LICENSE_FILE)
        notice_hash = _sha256_path(NOTICE_FILE)
        receipt = json.loads(LICENSE_ACCEPTANCE_FILE.read_text(encoding="utf-8"))
        receipt_complete = (
            receipt.get("license") == "Tencent Hunyuan 3D 2.1 Community License Agreement"
            and bool(receipt.get("accepted_at"))
            and bool(receipt.get("accepted_by"))
        )
        hashes_match = (
            receipt.get("accepted") is True
            and receipt_complete
            and receipt.get("license_sha256") == license_hash
            and receipt.get("notice_sha256") == notice_hash
        )
        result.update({
            "accepted": bool(hashes_match),
            "license_sha256": license_hash,
            "notice_sha256": notice_hash,
            "accepted_at": receipt.get("accepted_at"),
            "accepted_by": receipt.get("accepted_by"),
            "acceptance_record": str(LICENSE_ACCEPTANCE_FILE),
            "reason": None if hashes_match else (
                "HUNYUAN_ACCEPTANCE_HASH_MISMATCH" if receipt_complete
                else "HUNYUAN_ACCEPTANCE_RECORD_INCOMPLETE"
            ),
        })
        return result
    except Exception as exc:
        result["reason"] = f"HUNYUAN_ACCEPTANCE_RECORD_INVALID:{type(exc).__name__}:{exc}"
        return result


def _hf_snapshot_file_present(repo_id: str, relative_path: str) -> bool:
    snapshots = HF_HUB_CACHE / f"models--{repo_id.replace('/', '--')}" / "snapshots"
    if not snapshots.is_dir():
        return False
    return any((snapshot / relative_path).is_file() for snapshot in snapshots.iterdir() if snapshot.is_dir())


def _probe_comfy_dependencies() -> tuple[list[str], bool, str | None]:
    """Probe requirements inside ComfyUI's actual cu130 interpreter, not the pipeline venv."""
    if not COMFY_PY.is_file():
        return list(PAINT_DEPENDENCIES), False, f"COMFYUI_PYTHON_NOT_FOUND:{COMFY_PY}"
    probe = (
        "import importlib.util,json; "
        f"checks={PAINT_DEPENDENCIES!r}; "
        "result={name: importlib.util.find_spec(module) is not None for name,module in checks.items()}; "
        "result['meshlib_optional']=importlib.util.find_spec('meshlib') is not None; "
        "print(json.dumps(result))"
    )
    try:
        from tools.comfyui_service import _build_service_env

        completed = subprocess.run(
            [str(COMFY_PY), "-c", probe],
            capture_output=True,
            text=True,
            timeout=25,
            env=_build_service_env(),
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or f"EXIT_{completed.returncode}")[-1200:]
            return list(PAINT_DEPENDENCIES), False, detail
        lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        result = json.loads(lines[-1])
        missing = [name for name in PAINT_DEPENDENCIES if not result.get(name, False)]
        return missing, bool(result.get("meshlib_optional", False)), None
    except Exception as exc:
        return list(PAINT_DEPENDENCIES), False, f"{type(exc).__name__}:{exc}"


def check_comfyui_hunyuan() -> dict[str, Any]:
    """Check ComfyUI API, native Hunyuan3D nodes/model and optional paint extension."""
    try:
        system = json.loads(urllib.request.urlopen(f"{COMFY_URL}/system_stats", timeout=8).read().decode("utf-8"))
        info = json.loads(urllib.request.urlopen(f"{COMFY_URL}/object_info", timeout=15).read().decode("utf-8"))
        available = set(info)
        native_missing = sorted(NATIVE_HUNYUAN_NODES - available)
        paint_missing = sorted(PAINT_HUNYUAN_NODES - available)
        native_model_present = MODEL_CHECKPOINT.is_file()
        workflow_installed = STUDIO_WF.is_file()
        native_ready = not native_missing and native_model_present and workflow_installed
        paint_model_files = {name: _hf_snapshot_file_present(PAINT_REPO, name) for name in PAINT_REQUIRED_FILES}
        paint_model_present = all(paint_model_files.values())
        dino_model_present = _hf_snapshot_file_present(DINO_REPO, "model.safetensors")
        missing_dependencies, meshlib_optional_available, dependency_probe_error = _probe_comfy_dependencies()
        paint_nodes_ready = not paint_missing
        paint_ready = (
            paint_nodes_ready
            and paint_model_present
            and dino_model_present
            and not missing_dependencies
            and dependency_probe_error is None
        )
        license_status = license_acceptance_status()
        if not paint_nodes_ready:
            paint_warning = "PAINT_NODES_NOT_LOADED"
        elif not paint_model_present:
            paint_warning = "PAINT_MODEL_WEIGHTS_MISSING"
        elif not dino_model_present:
            paint_warning = "DINOV2_WEIGHTS_MISSING"
        elif dependency_probe_error:
            paint_warning = "PAINT_DEPENDENCY_PROBE_FAILED"
        elif missing_dependencies:
            paint_warning = "PAINT_DEPENDENCIES_MISSING"
        else:
            paint_warning = None
        return {
            # The bridge's primary capability is native image-to-mesh. Paint is
            # separately exposed and must never make native readiness look red.
            "ok": native_ready,
            "error": None if native_ready else "NATIVE_HUNYUAN_PIPELINE_NOT_READY",
            "paint_warning": paint_warning,
            "comfy_url": COMFY_URL,
            "comfyui_version": system.get("system", {}).get("comfyui_version"),
            "pytorch_version": system.get("system", {}).get("pytorch_version"),
            "node_count": len(info),
            "native_ready": native_ready,
            "native_hunyuan3d_nodes": sorted(NATIVE_HUNYUAN_NODES & available),
            "native_hunyuan3d_missing": native_missing,
            "native_model_present": native_model_present,
            "native_model_path": str(MODEL_CHECKPOINT),
            "native_workflow_installed": workflow_installed,
            "studio_workflow_installed": workflow_installed,
            "native_workflow_path": str(STUDIO_WF),
            "paint_extension_ready": paint_nodes_ready,
            "paint_ready": paint_ready,
            "paint_model_present": paint_model_present,
            "paint_model_files": paint_model_files,
            "dinov2_model_present": dino_model_present,
            "paint_dependencies_missing": missing_dependencies,
            "paint_dependency_probe_error": dependency_probe_error,
            "meshlib_optional_available": meshlib_optional_available,
            "license_review_required": not license_status.get("accepted", False),
            "license_accepted": bool(license_status.get("accepted", False)),
            "license_status": license_status,
            "license_file_present": LICENSE_FILE.is_file(),
            "license_file_path": str(LICENSE_FILE),
            "notice_file_present": NOTICE_FILE.is_file(),
            "notice_file_path": str(NOTICE_FILE),
            "low_vram_test_approval_required": True,
            "hy3d21_node_count": len(PAINT_HUNYUAN_NODES & available),
            "paint_extension_missing": paint_missing,
            "input_dir": str(COMFY_ROOT / "input"),
            "output_dir": str(COMFY_ROOT / "output"),
        }
    except Exception as exc:
        return {"ok": False, "comfy_url": COMFY_URL, "error": str(exc)}


def install_studio_workflow() -> dict[str, Any]:
    """Install the core ComfyUI Hunyuan3D 2.1 image-to-mesh blueprint."""
    if not EXAMPLE_WF.is_file():
        return {"ok": False, "error": f"EXAMPLE_WORKFLOW_NOT_FOUND:{EXAMPLE_WF}"}
    try:
        workflow = json.loads(EXAMPLE_WF.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"INVALID_SOURCE_WORKFLOW:{exc}"}
    if not isinstance(workflow, dict) or not workflow.get("nodes") or not workflow.get("definitions"):
        return {"ok": False, "error": "SOURCE_WORKFLOW_SCHEMA_INVALID"}
    USER_WF_DIR.mkdir(parents=True, exist_ok=True)
    if STUDIO_WF.exists():
        return {"ok": True, "installed_to": str(STUDIO_WF), "already_exists": True}
    STUDIO_WF.write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "installed_to": str(STUDIO_WF), "source": str(EXAMPLE_WF)}


def stage_file_for_comfyui(src_path: str) -> dict[str, Any]:
    """Copy a 3D mesh or reference image into ComfyUI/input."""
    src = Path(src_path)
    if not src.is_file():
        return {"ok": False, "error": f"FILE_NOT_FOUND:{src_path}"}
    dst_dir = COMFY_ROOT / "input"
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    return {"ok": True, "staged_file": str(dst), "comfy_input_name": dst.name}


def stage_mesh_for_comfyui(mesh_path: str) -> dict[str, Any]:
    """Copy a 3D mesh (.glb/.obj) into ComfyUI/input so Hy3D21LoadMesh can load it."""
    return stage_file_for_comfyui(mesh_path)


def free_comfyui_vram() -> dict[str, Any]:
    """Ask ComfyUI 8188 to unload models and free CUDA VRAM before Blender/Ollama runs."""
    try:
        payload = json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8")
        req = urllib.request.Request(
            f"{COMFY_URL}/free",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return {"ok": resp.status == 200, "status": resp.status}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def build_paint_prompt(
    mesh_path: str,
    ref_image_name: str,
    output_mesh_name: str,
    *,
    view_size: int = 512,
    steps: int = 10,
    guidance_scale: float = 3.0,
    texture_size: int = 1024,
    seed: int = 42,
) -> dict[str, Any]:
    """Construct the ComfyUI API prompt graph for Hunyuan3D-2.1 360-degree PBR texturing."""
    return {
        "1": {
            "class_type": "Hy3D21LoadMesh",
            "inputs": {"glb_path": str(mesh_path)},
        },
        "2": {
            "class_type": "Hy3D21MeshUVWrap",
            "inputs": {"trimesh": ["1", 0]},
        },
        "3": {
            "class_type": "Hy3D21CameraConfig",
            "inputs": {
                "camera_azimuths": "0, 90, 180, 270, 0, 180",
                "camera_elevations": "0, 0, 0, 0, 90, -90",
                "view_weights": "1, 0.5, 1, 0.5, 1, 1",
                "ortho_scale": 1.1,
            },
        },
        "4": {
            "class_type": "Hy3D21LoadImageWithTransparency",
            "inputs": {"image": ref_image_name},
        },
        "5": {
            "class_type": "Hy3DMultiViewsGenerator",
            "inputs": {
                "trimesh": ["2", 0],
                "camera_config": ["3", 0],
                "view_size": int(view_size),
                "image": ["4", 2],
                "steps": int(steps),
                "guidance_scale": float(guidance_scale),
                "texture_size": int(texture_size),
                "unwrap_mesh": False,
                "seed": int(seed),
            },
        },
        "6": {
            "class_type": "Hy3DBakeMultiViews",
            "inputs": {
                "pipeline": ["5", 0],
                "camera_config": ["3", 0],
                "albedo": ["5", 1],
                "mr": ["5", 2],
            },
        },
        "7": {
            "class_type": "Hy3DInPaint",
            "inputs": {
                "pipeline": ["6", 0],
                "albedo": ["6", 1],
                "albedo_mask": ["6", 2],
                "mr": ["6", 3],
                "mr_mask": ["6", 4],
                "output_mesh_name": output_mesh_name,
            },
        },
    }


def submit_paint_job(
    mesh_path: str,
    ref_image_path: str,
    output_mesh_name: str,
    *,
    view_size: int = 512,
    steps: int = 10,
    texture_size: int = 1024,
    seed: int = 42,
    timeout_sec: int = 900,
    accept_license: bool = False,
    confirm_low_vram: bool = False,
) -> dict[str, Any]:
    """Stage and submit PBR paint only after a hash-bound license receipt and low-VRAM approval."""
    # accept_license is retained for CLI/API compatibility but cannot override the
    # durable receipt bound to the installed LICENSE and Notice hashes.
    license_status = license_acceptance_status()
    if not license_status.get("accepted", False):
        return {
            "ok": False,
            "error": "HUNYUAN_LICENSE_ACCEPTANCE_REQUIRED",
            "license_file": str(LICENSE_FILE),
            "license_status": license_status,
        }
    if not confirm_low_vram:
        return {
            "ok": False,
            "error": "LOW_VRAM_TEST_APPROVAL_REQUIRED",
            "gpu": "RTX 5060 8GB",
            "recommended_vram_gb": 21,
        }
    with gpu_job(owner=f"comfyui_hunyuan_paint:{output_mesh_name}", uses_comfyui=True):
        readiness = check_comfyui_hunyuan()
        if not readiness.get("paint_ready"):
            return {"ok": False, "error": "HUNYUAN3D_PAINT_NOT_READY", "readiness": readiness}
        try:
            live_info = json.loads(urllib.request.urlopen(f"{COMFY_URL}/object_info", timeout=15).read().decode("utf-8"))
        except Exception as exc:
            return {"ok": False, "error": f"COMFY_OBJECT_INFO_FAILED:{exc}"}
        missing = sorted(PAINT_HUNYUAN_NODES - set(live_info))
        if missing:
            return {"ok": False, "error": "HUNYUAN3D_PAINT_EXTENSION_NOT_INSTALLED", "missing_nodes": missing, "native_image_to_3d_available": not (NATIVE_HUNYUAN_NODES - set(live_info))}
        staged_mesh = stage_file_for_comfyui(mesh_path)
        if not staged_mesh.get("ok"):
            return staged_mesh
        staged_ref = stage_file_for_comfyui(ref_image_path)
        if not staged_ref.get("ok"):
            return staged_ref

        prompt_graph = build_paint_prompt(
            mesh_path=staged_mesh["staged_file"],
            ref_image_name=staged_ref["comfy_input_name"],
            output_mesh_name=output_mesh_name,
            view_size=view_size,
            steps=steps,
            texture_size=texture_size,
            seed=seed,
        )
        payload = json.dumps({"prompt": prompt_graph}).encode("utf-8")
        req = urllib.request.Request(
            f"{COMFY_URL}/prompt",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                queued = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return {"ok": False, "error": f"PROMPT_SUBMIT_FAILED:{exc}"}

        prompt_id = queued.get("prompt_id")
        if not prompt_id:
            return {"ok": False, "error": f"NO_PROMPT_ID:{queued}"}

        t0 = time.time()
        while time.time() - t0 < timeout_sec:
            time.sleep(3.0)
            try:
                hist = json.loads(urllib.request.urlopen(f"{COMFY_URL}/history/{prompt_id}", timeout=10).read().decode("utf-8"))
            except Exception:
                continue
            if prompt_id in hist:
                entry = hist[prompt_id]
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    return {"ok": False, "prompt_id": prompt_id, "status": status, "elapsed_sec": round(time.time() - t0, 1)}
                out_dir = COMFY_ROOT / "output"
                glbs = sorted(out_dir.glob(f"{output_mesh_name}*.glb"), key=lambda p: p.stat().st_mtime, reverse=True)
                return {
                    "ok": True,
                    "prompt_id": prompt_id,
                    "elapsed_sec": round(time.time() - t0, 1),
                    "output_glbs": [str(p) for p in glbs],
                    "status": status,
                }
        return {"ok": False, "prompt_id": prompt_id, "error": f"TIMEOUT_AFTER_{timeout_sec}s"}


def main() -> int:
    parser = argparse.ArgumentParser(description="ComfyUI Hunyuan3D-2.1 Paint Bridge")
    parser.add_argument("--check", action="store_true", help="Verify ComfyUI 8188 & Hy3D21 nodes")
    parser.add_argument("--install-workflow", action="store_true", help="Install Mesh_Texturing workflow into ComfyUI")
    parser.add_argument("--stage", help="Copy a 3D mesh into ComfyUI/input")
    parser.add_argument("--free-vram", action="store_true", help="Unload models and free GPU VRAM on ComfyUI 8188")
    parser.add_argument("--paint", help="Path to 3D mesh (.glb/.obj) to paint with Hunyuan3D-2.1")
    parser.add_argument("--ref", help="Path to reference image (.png/.jpg) for --paint")
    parser.add_argument("--out-name", default="hy3d_painted_asset", help="Output mesh name prefix in ComfyUI/output")
    parser.add_argument("--view-size", type=int, default=512, help="Multiview resolution (512 recommended for 8GB VRAM)")
    parser.add_argument("--steps", type=int, default=10, help="Diffusion steps")
    parser.add_argument("--texture-size", type=int, default=1024, help="Output PBR texture size")
    parser.add_argument("--accept-license", action="store_true", help="Deprecated; cannot bypass the hash-bound license acceptance receipt")
    parser.add_argument("--confirm-low-vram", action="store_true", help="Explicitly approve a first test on the RTX 5060 8GB GPU")
    args = parser.parse_args()

    if args.install_workflow:
        print(json.dumps(install_studio_workflow(), indent=2, ensure_ascii=False))
    if args.stage:
        print(json.dumps(stage_mesh_for_comfyui(args.stage), indent=2, ensure_ascii=False))
    if args.free_vram:
        print(json.dumps(free_comfyui_vram(), indent=2, ensure_ascii=False))
    if args.paint:
        if not args.ref:
            print(json.dumps({"ok": False, "error": "--ref is required with --paint"}))
            return 1
        res = submit_paint_job(
            args.paint,
            args.ref,
            args.out_name,
            view_size=args.view_size,
            steps=args.steps,
            texture_size=args.texture_size,
            accept_license=args.accept_license,
            confirm_low_vram=args.confirm_low_vram,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.check or not any([args.install_workflow, args.stage, args.free_vram, args.paint]):
        print(json.dumps(check_comfyui_hunyuan(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
