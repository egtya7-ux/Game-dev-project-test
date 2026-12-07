"""Headless Blender 5.3 Game-Asset Prep Worker (Phase 8 Additive Component).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Prepares 3D assets for Unity 6 URP production without mutating original files
or production database records:
  - LOD0 / LOD1 (50%) / LOD2 (25%) generation (skips rigged meshes safely)
  - Convex collider generation using Unity/Unreal naming (`UCX_<name>`)
  - Vehicle wheel-pivot & scale/transform validation
  - Material & texture consistency checks
  - CPU-only URP MaskMap (R=Metallic, G=AO, B=Detail, A=Smoothness=1-Roughness)
  - Staged GLB/FBX export validation into an isolated output directory

Respects `gpu_guard.gpu_job(uses_comfyui=False)` for all Blender subprocesses.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools.gpu_guard import gpu_job  # noqa: E402

DEFAULT_BLENDER_EXE = (
    r"C:\Program Files\WindowsApps"
    r"\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
)

SUPPORTED_OPERATIONS = [
    "lod0_lod1_lod2_generation_static_meshes",
    "convex_collider_ucx_generation",
    "vehicle_wheel_pivot_validation",
    "scale_and_transform_validation",
    "material_and_texture_consistency_check",
    "urp_mask_map_channel_packing_cpu",
    "glb_fbx_staged_export_validation",
]

UNSUPPORTED_OPERATIONS = [
    "destructive_lod_decimation_on_rigged_skinned_meshes",
    "direct_production_db_mutation",
    "in_place_original_asset_overwrite",
    "heavy_cycles_rendering",
]


def _write_rgba_png_stdlib(path: Path, width: int, height: int, rgba_bytes: bytes) -> None:
    """Write an uncompressed/zlib-compressed 8-bit RGBA PNG using Python stdlib only."""
    import struct
    import zlib

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # Filter type 0 (None)
        raw.extend(rgba_bytes[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _chunk(b"IEND", b"")
    path.write_bytes(png)


def pack_urp_mask_map(
    output_path: str,
    *,
    metallic_path: str | None = None,
    ao_path: str | None = None,
    roughness_path: str | None = None,
    detail_path: str | None = None,
    metallic_val: int = 0,
    ao_val: int = 255,
    roughness_val: int = 128,
    detail_val: int = 0,
    default_size: tuple[int, int] = (256, 256),
) -> dict[str, Any]:
    """Pack metallic/AO/detail/roughness maps or scalar values into a Unity URP MaskMap RGBA PNG on CPU.

    Channel layout:
      R = Metallic (default 0)
      G = Ambient Occlusion (default 255)
      B = Detail Mask (default 0)
      A = Smoothness = 255 - Roughness (default 127 when roughness=128)
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    has_files = any(p and os.path.isfile(p) for p in (metallic_path, ao_path, roughness_path, detail_path))

    try:
        from PIL import Image

        def _load_gray(p: str | None, size: tuple[int, int], fill: int) -> Image.Image:
            if p and os.path.isfile(p):
                img = Image.open(p).convert("L")
                if img.size != size:
                    img = img.resize(size, Image.Resampling.BILINEAR)
                return img
            return Image.new("L", size, fill)

        target_size = default_size
        for cand in (metallic_path, ao_path, roughness_path, detail_path):
            if cand and os.path.isfile(cand):
                with Image.open(cand) as probe:
                    target_size = probe.size
                break

        r_ch = _load_gray(metallic_path, target_size, metallic_val)
        g_ch = _load_gray(ao_path, target_size, ao_val)
        b_ch = _load_gray(detail_path, target_size, detail_val)
        if roughness_path and os.path.isfile(roughness_path):
            rough = _load_gray(roughness_path, target_size, roughness_val)
            a_ch = rough.point(lambda v: 255 - v)
        else:
            a_ch = Image.new("L", target_size, max(0, min(255, 255 - roughness_val)))

        merged = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
        merged.save(out, format="PNG")
        backend = "pillow"
    except ImportError:
        if has_files:
            return {"ok": False, "error": "PILLOW_REQUIRED_FOR_IMAGE_FILE_INPUTS"}
        w, h = default_size
        smoothness = max(0, min(255, 255 - roughness_val))
        pixel = bytes([metallic_val & 0xFF, ao_val & 0xFF, detail_val & 0xFF, smoothness & 0xFF])
        _write_rgba_png_stdlib(out, w, h, pixel * (w * h))
        target_size = (w, h)
        backend = "stdlib_png"

    return {
        "ok": out.is_file() and out.stat().st_size > 0,
        "output_path": str(out),
        "backend": backend,
        "size": list(target_size),
        "channels": {"R": "metallic", "G": "ao", "B": "detail", "A": "smoothness_1_minus_roughness"},
        "bytes": out.stat().st_size,
    }


_BLENDER_PREP_SCRIPT = r'''
import bpy, bmesh, json, math, os, re, sys
from mathutils import Vector

cfg_path = sys.argv[sys.argv.index("--") + 1]
cfg = json.load(open(cfg_path, encoding="utf-8"))
src = cfg["source_path"]
out_dir = cfg["output_dir"]
os.makedirs(out_dir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=src)
elif ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath=src)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=src)
else:
    raise RuntimeError(f"UNSUPPORTED_INPUT_FORMAT:{ext}")

meshes = [o for o in bpy.data.objects if o.type == "MESH"]
armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
is_rigged = bool(armatures) or any(bool(m.vertex_groups) for m in meshes)

validation = {
    "mesh_count": len(meshes),
    "armature_count": len(armatures),
    "is_rigged": is_rigged,
    "non_uniform_scale_objects": [],
    "unapplied_rotation_objects": [],
    "zero_material_meshes": [],
    "missing_image_files": [],
    "wheel_pivot_checks": [],
    "lod_generated": [],
    "lod_skipped_reason": None,
    "colliders_generated": [],
}

wheel_re = re.compile(r"(wheel|tire|tyre|rim)", re.I)
for obj in meshes:
    sx, sy, sz = obj.scale
    if max(abs(sx - sy), abs(sy - sz), abs(sx - sz)) > 1e-3:
        validation["non_uniform_scale_objects"].append(obj.name)
    rx, ry, rz = obj.rotation_euler
    if max(abs(rx), abs(ry), abs(rz)) > 1e-3:
        validation["unapplied_rotation_objects"].append(obj.name)
    if len(obj.data.materials) == 0:
        validation["zero_material_meshes"].append(obj.name)
    if wheel_re.search(obj.name) and obj.data.vertices:
        verts = [v.co for v in obj.data.vertices]
        bbox_min = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
        bbox_max = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
        center = (bbox_min + bbox_max) * 0.5
        extent = max((bbox_max - bbox_min).length, 1e-5)
        offset_ratio = center.length / extent
        validation["wheel_pivot_checks"].append({
            "object": obj.name,
            "local_center_offset_ratio": round(offset_ratio, 4),
            "pivot_centered_ok": offset_ratio <= 0.10,
        })

for img in bpy.data.images:
    if img.packed_file is None and img.filepath:
        abspath = bpy.path.abspath(img.filepath)
        if not os.path.isfile(abspath):
            validation["missing_image_files"].append(abspath)

# Generate UCX_ convex colliders for each mesh
if cfg.get("generate_colliders", True):
    for obj in list(meshes):
        if obj.name.startswith("UCX_"):
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        if len(bm.verts) >= 4:
            bmesh.ops.convex_hull(bm, input=bm.verts)
            col_mesh = bpy.data.meshes.new(f"UCX_{obj.name}_Mesh")
            bm.to_mesh(col_mesh)
            col_obj = bpy.data.objects.new(f"UCX_{obj.name}", col_mesh)
            col_obj.matrix_world = obj.matrix_world.copy()
            bpy.context.scene.collection.objects.link(col_obj)
            validation["colliders_generated"].append(col_obj.name)
        bm.free()

# Generate LOD0 / LOD1 / LOD2 for static meshes only
if cfg.get("generate_lods", True):
    if is_rigged:
        validation["lod_skipped_reason"] = "RIGGED_MESH_SKIPPED_TO_PRESERVE_SKIN_WEIGHTS"
    else:
        for obj in list(meshes):
            if obj.name.startswith("UCX_"):
                continue
            validation["lod_generated"].append(f"{obj.name}_LOD0")
            for suffix, ratio in (("LOD1", 0.5), ("LOD2", 0.25)):
                dup_mesh = obj.data.copy()
                dup = bpy.data.objects.new(f"{obj.name}_{suffix}", dup_mesh)
                dup.matrix_world = obj.matrix_world.copy()
                bpy.context.scene.collection.objects.link(dup)
                mod = dup.modifiers.new(name=f"Decimate_{suffix}", type="DECIMATE")
                mod.ratio = ratio
                bpy.context.view_layer.objects.active = dup
                bpy.ops.object.modifier_apply(modifier=mod.name)
                validation["lod_generated"].append(dup.name)

stem = Path = os.path.splitext(os.path.basename(src))[0]
glb_out = os.path.join(out_dir, f"{stem}_prep.glb")
bpy.ops.export_scene.gltf(filepath=glb_out, export_format="GLB")
exports = {"glb": glb_out, "glb_bytes": os.path.getsize(glb_out) if os.path.isfile(glb_out) else 0}

if cfg.get("export_fbx", False):
    fbx_out = os.path.join(out_dir, f"{stem}_prep.fbx")
    bpy.ops.export_scene.fbx(filepath=fbx_out)
    exports["fbx"] = fbx_out
    exports["fbx_bytes"] = os.path.getsize(fbx_out) if os.path.isfile(fbx_out) else 0

report = {"ok": exports["glb_bytes"] > 0, "validation": validation, "exports": exports}
with open(cfg["report_path"], "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
'''


def run_game_asset_prep(
    source_path: str,
    output_dir: str,
    *,
    blender_exe: str = DEFAULT_BLENDER_EXE,
    generate_lods: bool = True,
    generate_colliders: bool = True,
    export_fbx: bool = False,
    require_unity_stopped: bool = False,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """Run headless Blender 5.3 game-asset preparation into an isolated staging directory."""
    src = Path(source_path).resolve()
    out = Path(output_dir).resolve()
    if not src.is_file():
        return {"ok": False, "error": f"SOURCE_NOT_FOUND:{src}"}
    if src.parent == out:
        return {"ok": False, "error": "REFUSED_IN_PLACE_OUTPUT:output_dir must differ from source directory"}
    if not Path(blender_exe).is_file():
        return {"ok": False, "error": f"BLENDER_EXE_NOT_FOUND:{blender_exe}"}

    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="game_prep_") as tmp:
        script_file = Path(tmp) / "prep_worker.py"
        cfg_file = Path(tmp) / "prep_cfg.json"
        report_file = Path(tmp) / "prep_report.json"
        script_file.write_text(_BLENDER_PREP_SCRIPT, encoding="utf-8")
        cfg_file.write_text(
            json.dumps(
                {
                    "source_path": str(src),
                    "output_dir": str(out),
                    "report_path": str(report_file),
                    "generate_lods": generate_lods,
                    "generate_colliders": generate_colliders,
                    "export_fbx": export_fbx,
                }
            ),
            encoding="utf-8",
        )

        with gpu_job(
            owner=f"game_asset_prep:{src.name}",
            uses_comfyui=False,
            require_unity_stopped=require_unity_stopped,
        ) as job:
            proc = subprocess.Popen(
                [blender_exe, "--background", "--factory-startup", "--python", str(script_file), "--", str(cfg_file)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if hasattr(job, "register_child"):
                job.register_child(proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=timeout_sec)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
                return {"ok": False, "error": f"TIMEOUT_AFTER_{timeout_sec}s"}

        if proc.returncode != 0 or not report_file.is_file():
            return {
                "ok": False,
                "returncode": proc.returncode,
                "error": (stderr or stdout)[-600:],
            }
        data = json.loads(report_file.read_text(encoding="utf-8"))
        data["supported_operations"] = SUPPORTED_OPERATIONS
        data["unsupported_operations"] = UNSUPPORTED_OPERATIONS
        return data
