"""ComfyUI Hunyuan3D-2.1 Paint API Bridge for Games-dev Studio.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Connects AutonomousPipeline to local ComfyUI (http://127.0.0.1:8188) running
ComfyUI-Hunyuan3d-2-1 (--lowvram on RTX 5060 8GB).

Usage:
    python comfyui_hunyuan_paint.py --check
    python comfyui_hunyuan_paint.py --install-workflow
    python comfyui_hunyuan_paint.py --paint <mesh_path> --ref <ref_image_path> --out-name <name>
    python comfyui_hunyuan_paint.py --free-vram
"""

from __future__ import annotations

import argparse
import json
import shutil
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
EXAMPLE_WF = COMFY_ROOT / "custom_nodes" / "ComfyUI-Hunyuan3d-2-1" / "example_workflows" / "Mesh_Texturing.json"
USER_WF_DIR = COMFY_ROOT / "user" / "default" / "workflows"
STUDIO_WF = USER_WF_DIR / "Hunyuan3D_Paint_Studio.json"


def check_comfyui_hunyuan() -> dict[str, Any]:
    """Verify ComfyUI 8188 is reachable and Hunyuan3D-2.1 Paint nodes + workflow are ready."""
    try:
        info = json.loads(urllib.request.urlopen(f"{COMFY_URL}/object_info", timeout=5).read().decode("utf-8"))
        hy_paint_nodes = [k for k in info if k.startswith("Hy3D21") or k in ("Hy3DMultiViewsGenerator", "Hy3DBakeMultiViews", "Hy3DInPaint")]
        return {
            "ok": len(hy_paint_nodes) >= 10,
            "comfy_url": COMFY_URL,
            "hy3d21_node_count": len(hy_paint_nodes),
            "studio_workflow_installed": STUDIO_WF.is_file(),
            "studio_workflow_path": str(STUDIO_WF),
            "input_dir": str(COMFY_ROOT / "input"),
            "output_dir": str(COMFY_ROOT / "output"),
        }
    except Exception as exc:
        return {"ok": False, "comfy_url": COMFY_URL, "error": str(exc)}


def install_studio_workflow() -> dict[str, Any]:
    """Copy the official Hunyuan3D-2.1 Mesh_Texturing workflow into ComfyUI user workflows."""
    if not EXAMPLE_WF.is_file():
        return {"ok": False, "error": f"EXAMPLE_WORKFLOW_NOT_FOUND:{EXAMPLE_WF}"}
    USER_WF_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(EXAMPLE_WF, STUDIO_WF)
    return {"ok": True, "installed_to": str(STUDIO_WF)}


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
) -> dict[str, Any]:
    """Stage mesh + ref image, submit Hunyuan3D-2.1 Paint workflow to ComfyUI API under shared GPU guard, and poll until done."""
    with gpu_job(owner=f"comfyui_hunyuan_paint:{output_mesh_name}", uses_comfyui=True):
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
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.check or not any([args.install_workflow, args.stage, args.free_vram, args.paint]):
        print(json.dumps(check_comfyui_hunyuan(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
