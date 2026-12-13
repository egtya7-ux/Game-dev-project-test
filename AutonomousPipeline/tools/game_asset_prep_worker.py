"""Headless Blender 5.3 Game-Asset Prep Worker (Phase 8 Additive Component).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Prepares 3D assets for Unity 6 URP production without mutating original files
or production database records:
  - LOD0 / LOD1 (50%) / LOD2 (25%) generation as SEPARATE GLB exports (skips rigged meshes safely)
  - Convex collider generation using Unity/Unreal naming (`UCX_<name>`)
  - Vehicle wheel-pivot & scale/transform validation
  - Material & texture consistency checks
  - CPU-only URP MaskMap (R=Metallic, G=AO, B=Detail, A=Smoothness=1-Roughness)
  - Staged GLB/FBX export validation into an isolated output directory
  - LODGroup metadata export for Unity LODGroup setup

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

def _resolve_blender_exe() -> str:
    portable = Path(r"G:\Games-dev\Tools\Blender\5.3.0\blender-5.3.0-windows-x64\blender.exe")
    if portable.is_file():
        return str(portable)
    app_root = Path(r"C:\Program Files\WindowsApps")
    candidates = sorted(app_root.glob("BlenderFoundation.Blender_5.3.*_x64__*\\Blender\\blender.exe"), reverse=True)
    for c in candidates:
        if c.is_file():
            return str(c)
    return str(portable)

DEFAULT_BLENDER_EXE = _resolve_blender_exe()

SUPPORTED_OPERATIONS = [
    "lod0_lod1_lod2_generation_static_meshes",
    "convex_collider_ucx_generation",
    "vehicle_wheel_pivot_validation",
    "scale_and_transform_validation",
    "material_and_texture_consistency_check",
    "urp_mask_map_channel_packing_cpu",
    "glb_fbx_staged_export_validation",
    "lodgroup_metadata_export",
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

UNITY_CONVEX_TRIANGLE_LIMIT = 255
UNITY_CONVEX_TRIANGLE_TARGET = 220
if UNITY_CONVEX_TRIANGLE_TARGET >= UNITY_CONVEX_TRIANGLE_LIMIT:
    raise RuntimeError("UNITY_CONVEX_TRIANGLE_TARGET_MUST_BE_BELOW_LIMIT")

def _mesh_triangle_count(mesh):
    return sum(max(0, len(poly.vertices) - 2) for poly in mesh.polygons)

def _mesh_topology_stats(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.normal_update()
        return {
            "vertices": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "boundary_edges": sum(1 for edge in bm.edges if edge.is_boundary),
            "nonmanifold_edges": sum(1 for edge in bm.edges if not edge.is_manifold and not edge.is_boundary),
            "degenerate_faces": sum(1 for face in bm.faces if face.calc_area() <= 1e-12),
        }
    finally:
        bm.free()


def _weld_mesh_for_lod_decimation(mesh, weld_distance=1e-6):
    """Weld GLTF-split face vertices before decimation; preserve loop UV/material data."""
    vertices_before = len(mesh.vertices)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        if bm.verts:
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=weld_distance)
        if bm.edges:
            bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=1e-9)
        if bm.faces:
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.normal_update()
        stats = {
            "vertices_before_weld": vertices_before,
            "vertices_after_weld": len(bm.verts),
            "edges": len(bm.edges),
            "faces": len(bm.faces),
            "boundary_edges": sum(1 for edge in bm.edges if edge.is_boundary),
            "nonmanifold_edges": sum(1 for edge in bm.edges if not edge.is_manifold and not edge.is_boundary),
            "degenerate_faces": sum(1 for face in bm.faces if face.calc_area() <= 1e-12),
        }
        bm.to_mesh(mesh)
        mesh.update()
        return stats
    finally:
        bm.free()


def _lod_topology_is_safe(base_stats, lod_stats):
    if lod_stats["faces"] < 4 or lod_stats["degenerate_faces"] > 0:
        return False
    if base_stats["boundary_edges"] == 0 and base_stats["nonmanifold_edges"] == 0:
        return lod_stats["boundary_edges"] == 0 and lod_stats["nonmanifold_edges"] == 0
    boundary_budget = max(base_stats["boundary_edges"] + 2, int(math.ceil(base_stats["boundary_edges"] * 1.05)))
    nonmanifold_budget = max(base_stats["nonmanifold_edges"] + 2, int(math.ceil(base_stats["nonmanifold_edges"] * 1.05)))
    return (
        lod_stats["boundary_edges"] <= boundary_budget
        and lod_stats["nonmanifold_edges"] <= nonmanifold_budget
    )


def _mesh_bounds(mesh):
    if not mesh or not mesh.vertices:
        return None
    xs = [v.co.x for v in mesh.vertices]
    ys = [v.co.y for v in mesh.vertices]
    zs = [v.co.z for v in mesh.vertices]
    return ([min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)])

def _bounds_max_delta(bounds_a, bounds_b):
    if not bounds_a or not bounds_b:
        return None
    return max(
        max(abs(bounds_a[0][i] - bounds_b[0][i]) for i in range(3)),
        max(abs(bounds_a[1][i] - bounds_b[1][i]) for i in range(3)),
    )

def _convex_hull_from_points(points, mesh_name):
    bm = bmesh.new()
    for point in points:
        bm.verts.new(point)
    if len(bm.verts) < 4:
        bm.free()
        return None
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-6)
    if len(bm.verts) < 4:
        bm.free()
        return None
    hull = bmesh.ops.convex_hull(bm, input=list(bm.verts))
    # Blender may report the same BMVert in both geom_interior and geom_unused.
    # bmesh.ops.delete rejects duplicate element references, so deduplicate by
    # Python object identity before passing the geometry collection to BMesh.
    discard_by_identity = {}
    for geom in (hull.get("geom_interior", []) + hull.get("geom_unused", [])):
        if isinstance(geom, bmesh.types.BMVert):
            discard_by_identity[id(geom)] = geom
    discard = list(discard_by_identity.values())
    if discard:
        bmesh.ops.delete(bm, geom=discard, context="VERTS")
    if len(bm.faces) < 4:
        bm.free()
        return None
    mesh = bpy.data.meshes.new(mesh_name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh

def _clamp_mesh_to_reference_bounds(mesh, reference_points):
    """Remove small convex-hull numeric overshoot without shrinking source extrema."""
    if mesh is None or not mesh.vertices or not reference_points:
        return
    bounds_min = [min(point[axis] for point in reference_points) for axis in range(3)]
    bounds_max = [max(point[axis] for point in reference_points) for axis in range(3)]
    for vertex in mesh.vertices:
        for axis in range(3):
            vertex.co[axis] = max(bounds_min[axis], min(bounds_max[axis], vertex.co[axis]))
    mesh.update()


def _make_unity_convex_mesh(source_mesh, mesh_name):
    """Create a convex hull simplified below Unity's convex MeshCollider cap."""
    source_points = [vertex.co.copy() for vertex in source_mesh.vertices]
    if len(source_points) < 4:
        return None
    anchor_points = []
    for axis in range(3):
        anchor_points.append(min(source_points, key=lambda point: point[axis]).copy())
        anchor_points.append(max(source_points, key=lambda point: point[axis]).copy())
    hull_mesh = _convex_hull_from_points(source_points, mesh_name)
    if hull_mesh is None:
        return None
    _clamp_mesh_to_reference_bounds(hull_mesh, source_points)

    hull_triangles = _mesh_triangle_count(hull_mesh)
    if 0 < hull_triangles <= UNITY_CONVEX_TRIANGLE_TARGET:
        return hull_mesh

    simplifier = bpy.data.objects.new(mesh_name + "_Simplifier", hull_mesh)
    bpy.context.scene.collection.objects.link(simplifier)
    decimate = simplifier.modifiers.new(name="UnityConvexLimit", type="DECIMATE")
    decimate.decimate_type = "COLLAPSE"
    ratio = max(0.001, min(0.95, UNITY_CONVEX_TRIANGLE_TARGET / max(hull_triangles, 1) * 0.8))
    accepted_mesh = None

    try:
        for _ in range(12):
            decimate.ratio = ratio
            depsgraph = bpy.context.evaluated_depsgraph_get()
            evaluated = simplifier.evaluated_get(depsgraph)
            reduced_mesh = bpy.data.meshes.new_from_object(evaluated, depsgraph=depsgraph)
            reduced_points = [vertex.co.copy() for vertex in reduced_mesh.vertices]
            reduced_points.extend(anchor_points)
            candidate = _convex_hull_from_points(reduced_points, mesh_name + "_Candidate")
            bpy.data.meshes.remove(reduced_mesh)
            _clamp_mesh_to_reference_bounds(candidate, source_points)

            candidate_triangles = _mesh_triangle_count(candidate) if candidate is not None else 0
            if candidate is not None and 0 < candidate_triangles <= min(
                UNITY_CONVEX_TRIANGLE_TARGET, UNITY_CONVEX_TRIANGLE_LIMIT
            ):
                accepted_mesh = candidate
                break
            if candidate is not None:
                bpy.data.meshes.remove(candidate)
            ratio = max(0.001, ratio * min(0.7, UNITY_CONVEX_TRIANGLE_TARGET / max(candidate_triangles, 1) * 0.9))
    finally:
        bpy.data.objects.remove(simplifier, do_unlink=True)

    if hull_mesh.users == 0:
        bpy.data.meshes.remove(hull_mesh)
    if accepted_mesh is None:
        raise RuntimeError("UNITY_CONVEX_COLLIDER_SIMPLIFICATION_FAILED:" + mesh_name)
    return accepted_mesh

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
    "lod_topology": [],
    "lod_skipped_reason": None,
    "colliders_generated": [],
    "collider_triangle_counts": [],
    "collider_skipped_reason": "RIGGED_SKINNED_ASSET" if is_rigged and cfg.get("generate_colliders", True) else None,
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

# Generate UCX_ convex colliders for each mesh (exported with LOD0)
if cfg.get("generate_colliders", True) and not is_rigged:
    for obj in list(meshes):
        if obj.name.startswith("UCX_"):
            continue
        col_mesh = _make_unity_convex_mesh(obj.data, f"UCX_{obj.name}_Mesh")
        if col_mesh is not None:
            col_obj = bpy.data.objects.new(f"UCX_{obj.name}", col_mesh)
            col_obj.matrix_world = obj.matrix_world.copy()
            bpy.context.scene.collection.objects.link(col_obj)
            validation["colliders_generated"].append(col_obj.name)
            b_delta = _bounds_max_delta(_mesh_bounds(obj.data), _mesh_bounds(col_mesh))
            validation["collider_triangle_counts"].append({
                "name": col_obj.name,
                "triangles": _mesh_triangle_count(col_mesh),
                "bounds_max_delta": round(b_delta, 6) if b_delta is not None else None,
            })

stem = os.path.splitext(os.path.basename(src))[0]
exports = {}
lod_metadata = {"lods": [], "colliders": validation["colliders_generated"]}

# LOD0 is the source mesh and remains available even when reduced LODs are disabled.
if not cfg.get("generate_lods", True) and not is_rigged:
    for obj in meshes:
        if obj.name.startswith("UCX_"):
            continue
        lod0_out = os.path.join(out_dir, f"{stem}_{obj.name}_LOD0.glb")
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.export_scene.gltf(
            filepath=lod0_out,
            export_format="GLB",
            use_selection=True,
            export_apply=True,
        )
        exports[f"glb_lod0_{obj.name}"] = lod0_out
        lod_metadata["lods"].append({
            "level": 0,
            "name": obj.name,
            "file": os.path.basename(lod0_out),
            "screen_relative_size": 1.0,
            "mesh_name": obj.name,
        })

# Generate LOD0 / LOD1 / LOD2 for static meshes only — EXPORT EACH AS SEPARATE GLB
if cfg.get("generate_lods", True):
    if is_rigged:
        validation["lod_skipped_reason"] = "RIGGED_MESH_SKIPPED_TO_PRESERVE_SKIN_WEIGHTS"
    else:
        # Process each mesh independently
        for obj in list(meshes):
            if obj.name.startswith("UCX_"):
                continue

            # ---- LOD0 (original, full detail) ----
            validation["lod_generated"].append(f"{obj.name}_LOD0")
            lod0_out = os.path.join(out_dir, f"{stem}_{obj.name}_LOD0.glb")
            # Select ONLY this mesh for LOD0 export
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.export_scene.gltf(
                filepath=lod0_out,
                export_format="GLB",
                use_selection=True,
                export_apply=True,
            )
            exports[f"glb_lod0_{obj.name}"] = lod0_out
            lod_metadata["lods"].append({
                "level": 0,
                "name": f"{obj.name}_LOD0",
                "file": os.path.basename(lod0_out),
                "screen_relative_size": 1.0,
                "mesh_name": obj.name,
            })

            # ---- LOD1 (50%) ----
            dup_mesh = obj.data.copy()
            lod1_base_topology = _weld_mesh_for_lod_decimation(dup_mesh)
            dup = bpy.data.objects.new(f"{obj.name}_LOD1", dup_mesh)
            dup.matrix_world = obj.matrix_world.copy()
            bpy.context.scene.collection.objects.link(dup)
            mod = dup.modifiers.new(name="Decimate_LOD1", type="DECIMATE")
            mod.ratio = 0.5
            bpy.context.view_layer.objects.active = dup
            bpy.ops.object.modifier_apply(modifier=mod.name)
            lod1_final_topology = _weld_mesh_for_lod_decimation(dup.data)
            lod1_topology_ok = _lod_topology_is_safe(lod1_base_topology, lod1_final_topology)
            validation["lod_topology"].append({
                "object": dup.name,
                "base": lod1_base_topology,
                "after_decimation": lod1_final_topology,
                "topology_ok": lod1_topology_ok,
            })
            if not lod1_topology_ok:
                raise RuntimeError("LOD_TOPOLOGY_INVALID:" + dup.name + ":" + json.dumps(lod1_final_topology))
            validation["lod_generated"].append(dup.name)
            lod1_out = os.path.join(out_dir, f"{stem}_{obj.name}_LOD1.glb")
            bpy.ops.object.select_all(action='DESELECT')
            dup.select_set(True)
            bpy.context.view_layer.objects.active = dup
            bpy.ops.export_scene.gltf(
                filepath=lod1_out,
                export_format="GLB",
                use_selection=True,
                export_apply=True,
            )
            exports[f"glb_lod1_{obj.name}"] = lod1_out
            lod_metadata["lods"].append({
                "level": 1,
                "name": f"{obj.name}_LOD1",
                "file": os.path.basename(lod1_out),
                "screen_relative_size": 0.5,
                "mesh_name": obj.name,
            })

            # ---- LOD2 (25%) ----
            dup_mesh2 = obj.data.copy()
            lod2_base_topology = _weld_mesh_for_lod_decimation(dup_mesh2)
            dup2 = bpy.data.objects.new(f"{obj.name}_LOD2", dup_mesh2)
            dup2.matrix_world = obj.matrix_world.copy()
            bpy.context.scene.collection.objects.link(dup2)
            mod2 = dup2.modifiers.new(name="Decimate_LOD2", type="DECIMATE")
            mod2.ratio = 0.25
            bpy.context.view_layer.objects.active = dup2
            bpy.ops.object.modifier_apply(modifier=mod2.name)
            lod2_final_topology = _weld_mesh_for_lod_decimation(dup2.data)
            lod2_topology_ok = _lod_topology_is_safe(lod2_base_topology, lod2_final_topology)
            validation["lod_topology"].append({
                "object": dup2.name,
                "base": lod2_base_topology,
                "after_decimation": lod2_final_topology,
                "topology_ok": lod2_topology_ok,
            })
            if not lod2_topology_ok:
                raise RuntimeError("LOD_TOPOLOGY_INVALID:" + dup2.name + ":" + json.dumps(lod2_final_topology))
            validation["lod_generated"].append(dup2.name)
            lod2_out = os.path.join(out_dir, f"{stem}_{obj.name}_LOD2.glb")
            bpy.ops.object.select_all(action='DESELECT')
            dup2.select_set(True)
            bpy.context.view_layer.objects.active = dup2
            bpy.ops.export_scene.gltf(
                filepath=lod2_out,
                export_format="GLB",
                use_selection=True,
                export_apply=True,
            )
            exports[f"glb_lod2_{obj.name}"] = lod2_out
            lod_metadata["lods"].append({
                "level": 2,
                "name": f"{obj.name}_LOD2",
                "file": os.path.basename(lod2_out),
                "screen_relative_size": 0.25,
                "mesh_name": obj.name,
            })

# Rigged assets skip decimation, but still export their original meshes and armatures.
if is_rigged:
    bpy.ops.object.select_all(action='DESELECT')
    exportable = [o for o in bpy.data.objects if not (o.type == "MESH" and o.name.startswith("UCX_"))]
    for obj in exportable:
        obj.select_set(True)
    if exportable:
        bpy.context.view_layer.objects.active = next((o for o in exportable if o.type == "ARMATURE"), exportable[0])
        rigged_out = os.path.join(out_dir, f"{stem}_prep.glb")
        bpy.ops.export_scene.gltf(
            filepath=rigged_out,
            export_format="GLB",
            use_selection=True,
            export_apply=False,
        )
        exports["glb"] = rigged_out
        exports["glb_bytes"] = os.path.getsize(rigged_out) if os.path.isfile(rigged_out) else 0

# Export combined file with LOD0 + UCX colliders for convenience (backward compat)
# This is the "prep" file that includes colliders with LOD0
if cfg.get("generate_colliders", True) and not is_rigged:
    # Re-import LOD0 meshes and colliders into a clean scene for combined export
    bpy.ops.wm.read_factory_settings(use_empty=True)
    missing_lod0_files = []
    for lod_info in lod_metadata["lods"]:
        if lod_info["level"] == 0:
            glb_path = os.path.join(out_dir, lod_info["file"])
            if os.path.isfile(glb_path):
                bpy.ops.import_scene.gltf(filepath=glb_path)
            else:
                missing_lod0_files.append(lod_info["file"])
    if missing_lod0_files:
        exports["missing_lod0_files"] = missing_lod0_files
    # Also import UCX colliders from original processing (they were in the scene)
    # Re-create them since we're in a fresh scene
    for col_name in validation["colliders_generated"]:
        # Extract original mesh name from UCX_<name>
        orig_name = col_name.removeprefix("UCX_")
        # Find the imported LOD0 mesh
        for obj in bpy.data.objects:
            if obj.type == "MESH" and obj.name == orig_name:
                col_mesh = _make_unity_convex_mesh(obj.data, f"UCX_{orig_name}_Mesh")
                if col_mesh is not None:
                    col_obj = bpy.data.objects.new(f"UCX_{orig_name}", col_mesh)
                    col_obj.matrix_world = obj.matrix_world.copy()
                    bpy.context.scene.collection.objects.link(col_obj)
                    validation["collider_triangle_counts"] = [
                        item for item in validation["collider_triangle_counts"]
                        if item["name"] != col_obj.name
                    ]
                    b_delta = _bounds_max_delta(_mesh_bounds(obj.data), _mesh_bounds(col_mesh))
                    validation["collider_triangle_counts"].append({
                        "name": col_obj.name,
                        "triangles": _mesh_triangle_count(col_mesh),
                        "bounds_max_delta": round(b_delta, 6) if b_delta is not None else None,
                    })
                break
    combined_out = os.path.join(out_dir, f"{stem}_prep.glb")
    if not missing_lod0_files:
        bpy.ops.export_scene.gltf(filepath=combined_out, export_format="GLB")
        exports["glb"] = combined_out
        exports["glb_bytes"] = os.path.getsize(combined_out) if os.path.isfile(combined_out) else 0
elif not is_rigged:
    # Fallback: export combined LOD0 meshes as the main glb even when colliders are disabled
    bpy.ops.wm.read_factory_settings(use_empty=True)
    lod0_entries = [lod_info for lod_info in lod_metadata["lods"] if lod_info["level"] == 0]
    missing_lod0_files = []
    for lod_info in lod0_entries:
        glb_path = os.path.join(out_dir, lod_info["file"])
        if os.path.isfile(glb_path):
            bpy.ops.import_scene.gltf(filepath=glb_path)
        else:
            missing_lod0_files.append(lod_info["file"])
    if missing_lod0_files:
        exports["missing_lod0_files"] = missing_lod0_files
    elif lod0_entries:
        combined_out = os.path.join(out_dir, f"{stem}_prep.glb")
        bpy.ops.export_scene.gltf(filepath=combined_out, export_format="GLB")
        exports["glb"] = combined_out
        exports["glb_bytes"] = os.path.getsize(combined_out) if os.path.isfile(combined_out) else 0

if cfg.get("export_fbx", False):
    # Export main combined LOD0/prep GLB as FBX
    fbx_src = exports.get("glb")
    if fbx_src and os.path.isfile(fbx_src):
        fbx_out = os.path.join(out_dir, f"{stem}_prep.fbx")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=fbx_src)
        bpy.ops.export_scene.fbx(filepath=fbx_out)
        exports["fbx"] = fbx_out
        exports["fbx_bytes"] = os.path.getsize(fbx_out) if os.path.isfile(fbx_out) else 0

# Write LOD metadata for Unity import pipeline
lod_meta_path = os.path.join(out_dir, f"{stem}_lod_metadata.json")
with open(lod_meta_path, "w", encoding="utf-8") as fh:
    json.dump(lod_metadata, fh, indent=2)
exports["lod_metadata"] = lod_meta_path

report_ok = exports.get("glb_bytes", 0) > 0 and not exports.get("missing_lod0_files")
report = {"ok": report_ok, "validation": validation, "exports": exports}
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
        if not data.get("ok"):
            return data
        exports = data.get("exports") or {}
        prep_glb, metadata = exports.get("glb"), exports.get("lod_metadata")
        if not prep_glb or not metadata:
            data["ok"] = False
            data["error"] = "PREP_BUNDLE_VALIDATION_INPUT_MISSING:glb_or_metadata"
            return data
        is_rigged = bool((data.get("validation") or {}).get("is_rigged"))
        bundle = validate_prep_bundle(str(prep_glb), str(metadata), allow_empty_lods=is_rigged)
        data["bundle_validation"] = bundle
        if not bundle.get("structural_ok"):
            data["ok"] = False
            data["error"] = "PREP_BUNDLE_VALIDATION_FAILED"
        return data


def validate_prep_bundle(
    prep_glb_path: str,
    metadata_path: str,
    *,
    max_convex_triangles: int = 255,
    max_bounds_delta: float | None = 0.01,
    verify_lod_files: bool = True,
    allow_empty_lods: bool = False,
) -> dict[str, Any]:
    """Pure-CPU structural validator for a staged LOD/UCX prep bundle (zero Blender/Unity).

    Checks per-UCX triangle caps (<= 255, never summed), non-empty meshes, multi-UCX union AABB
    alignment against LOD0, finite numeric bounds, LOD level contiguity/ordering/duplication,
    metadata-vs-GLB mesh consistency, and referenced LOD file existence. Never claims Unity
    runtime or visual LOD switching acceptance.

    Bounds policy:
      glTF 2.0 positions are in meters. `max_bounds_delta=0.01` (1 cm) is a conservative
      engineering heuristic (not a hard Unity engine limit). Passing `max_bounds_delta=None`
      reports measured deltas and emits warnings above 0.01m without enforcing a hard cap.
    """
    import math
    import re
    import struct

    glb_p = Path(prep_glb_path)
    meta_p = Path(metadata_path)
    failures: list[str] = []
    unverified_checks: list[str] = []
    warnings: list[str] = []

    bounds_policy = {
        "unit": "meters (glTF 2.0)",
        "max_bounds_delta": max_bounds_delta,
        "origin": "heuristic_1cm_gltf_meters" if max_bounds_delta is not None else "advisory_only_no_hard_cap",
    }

    def _fail_early(reason: str) -> dict[str, Any]:
        return {
            "ok": False,
            "structural_ok": False,
            "visual_lod_switching_verified": False,
            "bounds_tolerance_policy": bounds_policy,
            "failures": [reason],
            "unverified_checks": [],
            "warnings": [],
        }

    if not glb_p.is_file():
        return _fail_early(f"PREP_GLB_MISSING:{glb_p}")
    if not meta_p.is_file():
        return _fail_early(f"METADATA_MISSING:{meta_p}")

    def _read_glb_document(path: Path) -> dict[str, Any]:
        raw = path.read_bytes()
        if len(raw) < 20 or raw[:4] != b"glTF":
            raise ValueError("INVALID_GLB_HEADER")
        magic, version, declared = struct.unpack_from("<III", raw, 0)
        if magic != 0x46546C67 or version != 2 or declared != len(raw):
            raise ValueError("INVALID_GLB_VERSION_OR_LENGTH")
        chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
        if chunk_type != 0x4E4F534A or 20 + chunk_len > len(raw):
            raise ValueError("INVALID_GLB_JSON_CHUNK")
        doc = json.loads(raw[20:20+chunk_len].decode("utf-8").rstrip(" \t\r\n\0"))
        if not isinstance(doc, dict) or doc.get("asset", {}).get("version") != "2.0":
            raise ValueError("INVALID_GLTF_ASSET_VERSION")
        return doc

    try:
        doc = _read_glb_document(glb_p)
    except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError, struct.error) as exc:
        return _fail_early(f"INVALID_PREP_GLB:{exc}")
    accessors, meshes, nodes = doc.get("accessors", []), doc.get("meshes", []), doc.get("nodes", [])
    if not all(isinstance(v, list) for v in (accessors, meshes, nodes)):
        return _fail_early("INVALID_GLTF_DOCUMENT_COLLECTIONS")

    def _valid_vec3(vals: Any) -> bool:
        return (
            isinstance(vals, list)
            and len(vals) == 3
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in vals)
        )

    def _matmul(a, b):
        return [[sum(a[r][k]*b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]

    def _local_matrix(node):
        if "matrix" in node:
            v = node["matrix"]
            if not isinstance(v, list) or len(v) != 16 or not all(
                isinstance(x, (int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in v
            ):
                raise ValueError("INVALID_NODE_MATRIX")
            return [[float(v[c*4+r]) for c in range(4)] for r in range(4)]
        t=node.get("translation",[0,0,0]); q=node.get("rotation",[0,0,0,1]); sc=node.get("scale",[1,1,1])
        if (len(t)!=3 or len(q)!=4 or len(sc)!=3 or not all(
            isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in t+q+sc
        )):
            raise ValueError("INVALID_NODE_TRS")
        x,y,z,w=map(float,q); norm=math.sqrt(x*x+y*y+z*z+w*w)
        if norm <= 1e-12: raise ValueError("INVALID_NODE_ROTATION")
        x,y,z,w=x/norm,y/norm,z/norm,w/norm
        sx,sy,sz=map(float,sc); tx,ty,tz=map(float,t)
        return [
          [(1-2*(y*y+z*z))*sx,2*(x*y-z*w)*sy,2*(x*z+y*w)*sz,tx],
          [2*(x*y+z*w)*sx,(1-2*(x*x+z*z))*sy,2*(y*z-x*w)*sz,ty],
          [2*(x*z-y*w)*sx,2*(y*z+x*w)*sy,(1-2*(x*x+y*y))*sz,tz],
          [0,0,0,1]]

    parents={}
    for pi,node in enumerate(nodes):
        for ci in node.get("children",[]):
            if not isinstance(ci,int) or not 0<=ci<len(nodes):
                failures.append(f"INVALID_NODE_CHILD_INDEX:{pi}:{ci}")
            elif ci in parents and parents[ci]!=pi:
                failures.append(f"MULTIPLE_NODE_PARENTS:{ci}")
            else: parents[ci]=pi
    world_cache={}; visiting=set()
    def _world(i):
        if i in world_cache:return world_cache[i]
        if i in visiting: raise ValueError(f"NODE_HIERARCHY_CYCLE:{i}")
        visiting.add(i); local=_local_matrix(nodes[i])
        result=_matmul(_world(parents[i]),local) if i in parents else local
        visiting.remove(i); world_cache[i]=result; return result
    def _world_bounds(lo,hi,m):
        pts=[[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])]
        pts=[[m[0][0]*x+m[0][1]*y+m[0][2]*z+m[0][3],
              m[1][0]*x+m[1][1]*y+m[1][2]*z+m[1][3],
              m[2][0]*x+m[2][1]*y+m[2][2]*z+m[2][3]] for x,y,z in pts]
        return ([min(p[i] for p in pts) for i in range(3)],
                [max(p[i] for p in pts) for i in range(3)])

    nodes_info={}
    for ni,node in enumerate(nodes):
        mi=node.get("mesh")
        if mi is None: continue
        if not isinstance(mi,int) or not 0<=mi<len(meshes):
            failures.append(f"INVALID_NODE_MESH_INDEX:{ni}:{mi}"); continue
        mesh=meshes[mi]; name=node.get("name",mesh.get("name",str(mi)))
        if name in nodes_info:
            failures.append(f"DUPLICATE_NODE_MESH_NAME:{name}"); continue
        tris=0; lo=[float("inf")]*3; hi=[float("-inf")]*3; has=False; invalid=False
        for pi,prim in enumerate(mesh.get("primitives",[])):
            pos=prim.get("attributes",{}).get("POSITION")
            if not isinstance(pos,int) or not 0<=pos<len(accessors):
                failures.append(f"INVALID_POSITION_ACCESSOR:{name}:{pi}"); continue
            pa=accessors[pos]
            if not isinstance(pa,dict) or not isinstance(pa.get("count"),int) or pa["count"]<0:
                failures.append(f"INVALID_POSITION_COUNT:{name}:{pi}"); continue
            count=pa["count"]
            if "indices" in prim:
                ix=prim["indices"]
                if not isinstance(ix,int) or not 0<=ix<len(accessors):
                    failures.append(f"INVALID_INDEX_ACCESSOR:{name}:{pi}"); continue
                count=accessors[ix].get("count",0)
            mode=prim.get("mode",4)
            if mode==4: tris+=count//3
            elif mode in (5,6): tris+=max(0,count-2)
            else: failures.append(f"NON_TRIANGLE_PRIMITIVE:{name}:{pi}:mode={mode}")
            if "min" in pa or "max" in pa:
                if _valid_vec3(pa.get("min")) and _valid_vec3(pa.get("max")):
                    pmin=[float(v) for v in pa["min"]]; pmax=[float(v) for v in pa["max"]]
                    if any(pmin[i] > pmax[i] for i in range(3)):
                        invalid=True; failures.append(f"INVALID_BOUNDS_ORDER:{name}:{pi}")
                    else:
                        has=True; lo=[min(lo[i],pmin[i]) for i in range(3)]
                        hi=[max(hi[i],pmax[i]) for i in range(3)]
                else: invalid=True; failures.append(f"INVALID_BOUNDS_NON_FINITE:{name}")
        wlo=whi=None
        if has and not invalid:
            try:wlo,whi=_world_bounds(lo,hi,_world(ni))
            except (ValueError,TypeError,IndexError) as exc:failures.append(f"INVALID_NODE_TRANSFORM:{name}:{exc}")
        nodes_info[name]={"triangles":tris,"min":wlo,"max":whi,"local_min":lo if has and not invalid else None,"local_max":hi if has and not invalid else None}

    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _fail_early(f"INVALID_LOD_METADATA:{exc}")
    if not isinstance(meta, dict):
        return _fail_early("INVALID_LOD_METADATA_ROOT")
    lods = meta.get("lods", [])
    colliders = meta.get("colliders", [])
    if not isinstance(lods,list) or not isinstance(colliders,list):
        failures.append("INVALID_LOD_OR_COLLIDER_METADATA")
        lods=[]; colliders=[]
    if not lods and not allow_empty_lods:
        failures.append("EMPTY_LOD_METADATA")
    lod_validation_status = "verified" if lods else ("not_applicable_rigged" if allow_empty_lods else "missing")

    seen_level_mesh: set[tuple[int, str]] = set()
    seen_files: set[str] = set()
    level_sizes: dict[int, set[float]] = {}
    level_meshes: dict[int, set[str]] = {}
    for entry_index, entry in enumerate(lods):
        if not isinstance(entry, dict):
            failures.append(f"INVALID_LOD_ENTRY:{entry_index}")
            continue
        try:
            lvl = int(entry.get("level", -1))
            mname = str(entry.get("mesh_name", ""))
            fname = str(entry.get("file", ""))
            srs = float(entry.get("screen_relative_size", -1.0))
        except (TypeError, ValueError, OverflowError) as exc:
            failures.append(f"INVALID_LOD_ENTRY_FIELDS:{entry_index}:{exc}")
            continue
        if lvl < 0:
            failures.append(f"INVALID_LOD_LEVEL:{lvl}")
        if not (0.0 < srs <= 1.0):
            failures.append(f"INVALID_SCREEN_RELATIVE_SIZE:level={lvl},srs={srs}")
        if (lvl, mname) in seen_level_mesh:
            failures.append(f"DUPLICATE_LOD_ENTRY:level={lvl},mesh={mname}")
        seen_level_mesh.add((lvl, mname))
        if fname in seen_files:
            failures.append(f"DUPLICATE_LOD_FILE:{fname}")
        seen_files.add(fname)
        if verify_lod_files:
            lod_path = (meta_p.parent / fname).resolve() if fname else None
            try:
                if lod_path is None: raise ValueError("EMPTY_LOD_FILE")
                lod_path.relative_to(meta_p.parent.resolve())
            except ValueError:
                failures.append(f"LOD_FILE_PATH_ESCAPES_BUNDLE:{fname}")
                lod_path = None
            if lod_path is None or not lod_path.is_file():
                failures.append(f"MISSING_LOD_FILE:{fname}")
            else:
                try:
                    lod_doc = _read_glb_document(lod_path)
                    lod_names=[]
                    for ln in lod_doc.get("nodes",[]):
                        lmi=ln.get("mesh")
                        if isinstance(lmi,int) and 0<=lmi<len(lod_doc.get("meshes",[])):
                            lm=lod_doc["meshes"][lmi]
                            lod_names.extend([ln.get("name",""),lm.get("name","")])
                    expected={str(entry.get("name","")),mname,f"{mname}_LOD{lvl}"}-{""}
                    if not lod_names: failures.append(f"LOD_FILE_HAS_NO_MESH:{fname}")
                    elif not expected.intersection(lod_names):
                        failures.append(f"LOD_FILE_MESH_NAME_MISMATCH:{fname}:expected={sorted(expected)}:actual={lod_names}")
                except (OSError,ValueError,UnicodeDecodeError,json.JSONDecodeError,struct.error) as exc:
                    failures.append(f"INVALID_LOD_GLB:{fname}:{exc}")
        level_sizes.setdefault(lvl, set()).add(round(srs, 6))
        level_meshes.setdefault(lvl, set()).add(mname)

    ordered_levels = sorted(level_sizes.keys())
    if ordered_levels and ordered_levels != list(range(len(ordered_levels))):
        failures.append(f"MISSING_LOD_LEVEL_GAP:{ordered_levels}")

    prev_srs = None
    lod0_meshes = level_meshes.get(0, set())
    for mname in sorted(lod0_meshes):
        if mname and mname not in nodes_info:
            failures.append(f"METADATA_MESH_MISSING_IN_GLB:{mname}")

    for lvl in ordered_levels:
        if len(level_sizes[lvl]) > 1:
            failures.append(f"INCONSISTENT_LEVEL_THRESHOLDS:level={lvl}")
        cur_srs = next(iter(level_sizes[lvl]))
        if prev_srs is not None and not (cur_srs < prev_srs):
            failures.append(f"NON_DECREASING_LOD_THRESHOLD:level={lvl},srs={cur_srs},prev={prev_srs}")
        prev_srs = cur_srs
        if lod0_meshes and level_meshes.get(lvl) != lod0_meshes:
            missing_m = sorted(lod0_meshes - level_meshes.get(lvl, set()))
            extra_m = sorted(level_meshes.get(lvl, set()) - lod0_meshes)
            if missing_m:
                failures.append(f"MISSING_MESH_IN_LOD_LEVEL:level={lvl},meshes={missing_m}")
            if extra_m:
                failures.append(f"UNEXPECTED_MESH_IN_LOD_LEVEL:level={lvl},meshes={extra_m}")

    # Group colliders by resolved base mesh (supports multi-UCX like UCX_Chassis_01, UCX_Chassis_02)
    colliders_by_base: dict[str, list[str]] = {}
    collider_reports: list[dict[str, Any]] = []
    for cname in colliders:
        if cname not in nodes_info:
            failures.append(f"COLLIDER_MESH_MISSING:{cname}")
            continue
        cinfo = nodes_info[cname]
        ctris = cinfo["triangles"]
        if ctris <= 0:
            failures.append(f"COLLIDER_EMPTY_MESH:{cname}")
        if ctris > max_convex_triangles:
            failures.append(f"COLLIDER_EXCEEDS_UNITY_CAP:{cname}={ctris}>{max_convex_triangles}")

        raw_base = cname.removeprefix("UCX_")
        base_name = raw_base
        if base_name not in nodes_info:
            stripped_base = re.sub(r"_\d+$", "", raw_base)
            if stripped_base in nodes_info:
                base_name = stripped_base
        if base_name not in nodes_info:
            failures.append(f"COLLIDER_SOURCE_MESH_MISSING:{raw_base}")
        else:
            colliders_by_base.setdefault(base_name, []).append(cname)
        collider_reports.append({"name": cname, "base_mesh": base_name, "triangles": ctris, "bounds_max_delta": None})

    report_by_name = {item["name"]: item for item in collider_reports}
    for base_name, cnames in colliders_by_base.items():
        binfo = nodes_info[base_name]
        if binfo["min"] is None or binfo["max"] is None:
            unverified_checks.append(f"INSUFFICIENT_BOUNDS_DATA:source={base_name}")
            continue
        union_min = [float("inf")] * 3
        union_max = [float("-inf")] * 3
        missing_cbounds = False
        for cname in cnames:
            cinfo = nodes_info[cname]
            if cinfo["min"] is None or cinfo["max"] is None:
                unverified_checks.append(f"INSUFFICIENT_BOUNDS_DATA:collider={cname}")
                missing_cbounds = True
            else:
                union_min = [min(union_min[i], cinfo["min"][i]) for i in range(3)]
                union_max = [max(union_max[i], cinfo["max"][i]) for i in range(3)]
        if missing_cbounds:
            continue
        delta = max(
            max(abs(union_min[i] - binfo["min"][i]) for i in range(3)),
            max(abs(union_max[i] - binfo["max"][i]) for i in range(3)),
        )
        rounded_delta = round(delta, 6)
        for cname in cnames:
            report_by_name[cname]["bounds_max_delta"] = rounded_delta
        if max_bounds_delta is not None:
            if delta > max_bounds_delta:
                failures.append(f"COLLIDER_BOUNDS_DRIFT:{base_name}({','.join(cnames)})={delta:.6f}>{max_bounds_delta}")
        elif delta > 0.01:
            warnings.append(f"ADVISORY_BOUNDS_DELTA:{base_name}={delta:.6f}m")

    structural_ok = len(failures) == 0 and len(unverified_checks) == 0
    return {
        "ok": structural_ok,
        "structural_ok": structural_ok,
        "visual_lod_switching_verified": False,
        "lod_validation_status": lod_validation_status,
        "bounds_tolerance_policy": bounds_policy,
        "nodes": nodes_info,
        "colliders": collider_reports,
        "failures": failures,
        "unverified_checks": unverified_checks,
        "warnings": warnings,
    }
