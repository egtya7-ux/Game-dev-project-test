"""Deterministic Blender 5.3 Studio Factory Worker (Cleanup/UV + Per-Slot PBR + GLB + HDRI LookDev).

Invoked headlessly by run_3d_team.py:
    blender.exe -b --factory-startup -P blender_factory_worker.py -- <job.json>

Guarantees:
- Zero LLM tool-schema timeouts or trial-and-error loops.
- Clean mesh import (.blend/.fbx/.glb/.gltf/.obj), normal repair, Smart UV unwrap if missing.
- Strict PBR Color Space: sRGB for Base Color & Emission; Non-Color for Normal/Roughness/Gloss/Metallic/AO.
- Gloss-to-Roughness auto-inversion, AO multiply shading, Emission glow wiring.
- Dual game-ready export: packed <stem>_textured.blend + Unity-ready <stem>_game_ready.glb.
- Pro Studio LookDev: 1024x768, AgX - Medium High Contrast, 48 EEVEE samples, 4K HDRI reflections
  separated from clean dark studio camera background via Light Path (Is Camera Ray), 65mm Hero Framing.
"""

import json
import math
import os
import re
import sys
import bpy
from mathutils import Vector

_STOP_WORDS = {
    "mat", "material", "tex", "tx", "t", "m", "mi", "inst", "diff", "diffuse",
    "albedo", "color", "basecolor", "d", "n", "r", "norm", "normal", "rough",
    "gloss", "metal", "metallic", "spec", "ao", "emit", "default", "mesh",
    "object", "01", "02", "001", "002", "2k", "4k", "png", "jpg",
}


def _tokenize(name: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", name.lower()) if len(w) >= 2 and w not in _STOP_WORDS}


def _best_tex_for_slot(slot_name: str, candidates: list[str]) -> str:
    """Match a material slot/mesh name to the closest texture file in a multi-texture folder."""
    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0]
    stoks = _tokenize(slot_name)
    if not stoks:
        return candidates[0]
    best, bscore = candidates[0], -1
    for c in candidates:
        base = os.path.splitext(os.path.basename(c))[0]
        ctoks = _tokenize(base)
        overlap = len(stoks & ctoks)
        sub_hits = sum(1 for tok in stoks if len(tok) >= 3 and tok in base.lower())
        sc = overlap * 10 + sub_hits * 3
        if sc > bscore:
            bscore = sc
            best = c
    return best


def _is_directx_normal(path: str) -> bool:
    low = os.path.basename(path).lower()
    return any(tok in low for tok in ("_dx", "directx", "nor_dx", "normaldx", "normal_dx"))


def _parse_job() -> dict:
    argv = sys.argv
    job_path = argv[argv.index("--") + 1]
    with open(job_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _import_model(filepath: str) -> list:
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(filepath, link=False) as (df, dt):
            dt.objects = [n for n in df.objects][:150]
        for obj in dt.objects:
            if obj is not None and obj.type in ("MESH", "ARMATURE"):
                bpy.context.scene.collection.objects.link(obj)
                obj.hide_render = False
                obj.hide_viewport = False
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=filepath)
    else:
        raise RuntimeError(f"Unsupported 3D format: {ext}")
    return [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.vertices) > 0]


def _has_armature(obj) -> bool:
    if obj.parent and obj.parent.type == "ARMATURE":
        return True
    return any(m.type == "ARMATURE" for m in getattr(obj, "modifiers", []))


def _is_flat_helper(obj) -> bool:
    low = obj.name.lower()
    d = obj.dimensions
    max_d = max(d.x, d.y, d.z, 1e-5)
    min_d = min(d.x, d.y, d.z)
    return (
        len(obj.data.vertices) <= 32
        and (min_d < 0.015 * max_d)
        and any(k in low for k in ("plane", "floor", "ground", "backdrop", "studio", "base", "grid", "shadow"))
    )


def _cleanup_and_uv(meshes: list, settings: dict) -> dict:
    uv_created = 0
    rigged_protected = 0
    smooth_angle = math.radians(float(settings.get("smooth_angle_deg", 35.0)))

    for obj in meshes:
        obj.hide_render = False
        obj.hide_viewport = False
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj

        is_rigged = _has_armature(obj)
        if is_rigged:
            rigged_protected += 1
        else:
            try:
                bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
            except Exception:
                pass

        # Apply Auto Smooth (35 deg) so curved cylinders/spheres render smooth without losing sharp edges
        if not _is_flat_helper(obj):
            try:
                bpy.ops.object.shade_smooth_by_angle(angle=smooth_angle)
            except Exception:
                try:
                    bpy.ops.object.shade_smooth()
                except Exception:
                    pass

        if len(obj.data.uv_layers) == 0:
            try:
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.mesh.select_all(action="SELECT")
                bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
                bpy.ops.object.mode_set(mode="OBJECT")
                uv_created += 1
            except Exception:
                try:
                    bpy.ops.object.mode_set(mode="OBJECT")
                except Exception:
                    pass

    # Ground static non-rigged assets cleanly onto (0, 0, 0) bottom-center for Unity drop-in
    grounded = False
    if settings.get("ground_static_pivot", True) and rigged_protected == 0:
        hero = [m for m in meshes if not _is_flat_helper(m)]
        if hero:
            deps = bpy.context.evaluated_depsgraph_get()
            min_v = Vector((1e9, 1e9, 1e9))
            max_v = Vector((-1e9, -1e9, -1e9))
            for obj in hero:
                ev = obj.evaluated_get(deps)
                for c in ev.bound_box:
                    wc = ev.matrix_world @ Vector(c)
                    min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
                    max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)
            cx = (min_v.x + max_v.x) * 0.5
            cy = (min_v.y + max_v.y) * 0.5
            cz = min_v.z
            if abs(cx) > 0.05 or abs(cy) > 0.05 or abs(cz) > 0.05:
                offset = Vector((-cx, -cy, -cz))
                for obj in hero:
                    if obj.parent is None:
                        obj.location += offset
                grounded = True

    return {
        "mesh_count": len(meshes),
        "uv_created": uv_created,
        "rigged_protected": rigged_protected,
        "grounded_pivot": grounded,
    }


def _load_image(path: str, colorspace: str):
    if not path or not os.path.isfile(path):
        return None
    img = bpy.data.images.load(path, check_existing=True)
    try:
        img.colorspace_settings.name = colorspace
    except Exception:
        pass
    return img


def _build_procedural_finish_material(preset: str):
    """Build clean physically-based Principled BSDF materials (100% glTF/Unity compatible, zero noisy artifacts)."""
    mat = bpy.data.materials.new(name=f"Phys_{preset}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    if preset == "gold_brass":
        bsdf.inputs["Base Color"].default_value = (0.86, 0.65, 0.23, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.96
        bsdf.inputs["Roughness"].default_value = 0.22
    elif preset == "tinted_visor":
        # Ballistic smoked polycarbonate visor (dark glossy semi-transparent)
        bsdf.inputs["Base Color"].default_value = (0.09, 0.12, 0.16, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.10
        bsdf.inputs["Roughness"].default_value = 0.06
        bsdf.inputs["IOR"].default_value = 1.54
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 0.72
        if "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = 0.72
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.85
            bsdf.inputs["Coat Roughness"].default_value = 0.04
    elif preset == "glass_crystal":
        bsdf.inputs["Base Color"].default_value = (0.88, 0.95, 1.0, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.05
        if "Transmission Weight" in bsdf.inputs:
            bsdf.inputs["Transmission Weight"].default_value = 0.92
        bsdf.inputs["IOR"].default_value = 1.48
    elif preset == "tactical_polymer":
        # Matte dark charcoal Kevlar / polymer (helmets, grips, stocks, mic booms)
        bsdf.inputs["Base Color"].default_value = (0.065, 0.072, 0.080, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.06
        bsdf.inputs["Roughness"].default_value = 0.56
    elif preset == "satin_gunmetal":
        # Real machined dark gunmetal steel (revolvers, rifles, bolts, receivers)
        bsdf.inputs["Base Color"].default_value = (0.16, 0.175, 0.195, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.92
        bsdf.inputs["Roughness"].default_value = 0.30
    elif preset == "dark_wood_grip":
        # Warm walnut wood grip for classic firearms / tool handles
        bsdf.inputs["Base Color"].default_value = (0.19, 0.10, 0.05, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.48
    else:  # polished_metal
        bsdf.inputs["Base Color"].default_value = (0.68, 0.71, 0.75, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.94
        bsdf.inputs["Roughness"].default_value = 0.24
    return mat


def _infer_slot_physical_preset(asset_name: str, mesh_name: str, slot_name: str) -> str:
    """Infer physically accurate PBR preset from actual mesh/slot/asset semantics."""
    ms = f"{mesh_name} {slot_name}".lower()
    full = f"{asset_name} {ms}".lower()

    # 1. Exact part-level semantics (highest priority: visor/glass, bolts, grips, plastic)
    if any(k in ms for k in ("visor", "foil", "glass", "lens", "screen", "window", "goggle", "optic")):
        return "tinted_visor" if any(k in full for k in ("tac", "helmet", "riot", "swat", "sci", "military", "combat")) else "glass_crystal"
    if any(k in ms for k in ("bolt", "screw", "rivet", "pin", "clip", "buckle", "barrel", "trigger", "hammer", "cylinder", "slide")):
        return "satin_gunmetal"
    if any(k in ms for k in ("plastic", "polymer", "dull_bl", "rubber", "mike", "mic", "strap", "pad", "foam", "rim", "kevlar")):
        return "tactical_polymer"
    if any(k in ms for k in ("grip", "handle", "stock", "wood")):
        return "dark_wood_grip"

    # 2. Asset-level semantics when mesh/slot names are generic (e.g. Cube, Material.001)
    if any(k in full for k in ("gold", "brass", "bullet", "coin", "crown", "trophy")):
        return "gold_brass"
    if any(k in full for k in ("magnum", "pistol", "revolver", "rifle", "shotgun", "gauge", "gun", "smg", "ak47", "m4", "glock")):
        return "satin_gunmetal"
    if any(k in full for k in ("tac-helmet", "tactical helmet", "riot helmet", "ballistic")):
        return "tactical_polymer"
    return ""


def _build_pbr_material(
    name: str,
    diffuse: str = "",
    normal: str = "",
    roughness: str = "",
    gloss: str = "",
    metallic: str = "",
    ao: str = "",
    emission: str = "",
    alpha: str = "",
    use_box: bool = False,
    metallic_default: float = 0.0,
    roughness_default: float = 0.45,
    enable_diffuse_alpha: bool = False,
    normal_strength: float = 0.85,
):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    if use_box:
        mp.inputs["Scale"].default_value = (2.0, 2.0, 2.0)
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    else:
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    def _add_tex(path: str, cs: str):
        img = _load_image(path, cs)
        if not img:
            return None
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        if use_box:
            tn.projection = "BOX"
            tn.projection_blend = 0.2
        nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
        return tn

    diff_n = _add_tex(diffuse, "sRGB")
    ao_n = _add_tex(ao, "Non-Color")
    if diff_n and ao_n:
        mix_n = nt.nodes.new("ShaderNodeMix")
        mix_n.data_type = "RGBA"
        mix_n.blend_type = "MULTIPLY"
        mix_n.inputs["Factor"].default_value = 0.65
        nt.links.new(diff_n.outputs["Color"], mix_n.inputs[6])
        nt.links.new(ao_n.outputs["Color"], mix_n.inputs[7])
        nt.links.new(mix_n.outputs[2], bsdf.inputs["Base Color"])
    elif diff_n:
        nt.links.new(diff_n.outputs["Color"], bsdf.inputs["Base Color"])

    rough_n = _add_tex(roughness, "Non-Color")
    gloss_n = _add_tex(gloss, "Non-Color") if not rough_n else None
    if rough_n:
        nt.links.new(rough_n.outputs["Color"], bsdf.inputs["Roughness"])
    elif gloss_n:
        inv_n = nt.nodes.new("ShaderNodeInvert")
        inv_n.inputs["Fac"].default_value = 1.0
        nt.links.new(gloss_n.outputs["Color"], inv_n.inputs["Color"])
        nt.links.new(inv_n.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = roughness_default

    met_n = _add_tex(metallic, "Non-Color")
    if met_n:
        nt.links.new(met_n.outputs["Color"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Metallic"].default_value = metallic_default

    norm_n = _add_tex(normal, "Non-Color")
    if norm_n:
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        if _is_directx_normal(normal):
            # Convert DirectX normal map (-Y) to OpenGL (+Y) by inverting Green channel
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            inv_g = nt.nodes.new("ShaderNodeMath")
            inv_g.operation = "SUBTRACT"
            inv_g.inputs[0].default_value = 1.0
            comb = nt.nodes.new("ShaderNodeCombineColor")
            nt.links.new(norm_n.outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Red"], comb.inputs["Red"])
            nt.links.new(sep.outputs["Green"], inv_g.inputs[1])
            nt.links.new(inv_g.outputs["Value"], comb.inputs["Green"])
            nt.links.new(sep.outputs["Blue"], comb.inputs["Blue"])
            nt.links.new(comb.outputs["Color"], nm.inputs["Color"])
        else:
            nt.links.new(norm_n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    emit_n = _add_tex(emission, "sRGB")
    if emit_n and "Emission Color" in bsdf.inputs:
        nt.links.new(emit_n.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 2.5

    alpha_n = _add_tex(alpha, "Non-Color")
    if alpha_n and "Alpha" in bsdf.inputs:
        nt.links.new(alpha_n.outputs["Color"], bsdf.inputs["Alpha"])
    elif enable_diffuse_alpha and diff_n and "Alpha" in bsdf.inputs:
        nt.links.new(diff_n.outputs["Alpha"], bsdf.inputs["Alpha"])

    return mat


def _is_metallic_pack(pk: dict) -> bool:
    txt = f"{pk.get('role_hint', '')} {pk.get('pack_name', '')}".lower()
    return any(k in txt for k in ("metal", "gunmetal", "steel", "iron", "gold", "chainmail", "hex_plating"))


def _pick_pack_for_slot(slot_name: str, packs: list) -> dict:
    if not packs:
        return {}
    if len(packs) == 1:
        return packs[0]
    low = slot_name.lower()
    for p in packs:
        hint = str(p.get("role_hint", "")).lower()
        if hint and hint not in ("primary", "secondary") and hint in low:
            return p
    if any(k in low for k in ("handle", "grip", "wood", "haft", "stock", "shaft", "strap", "visor", "glass", "cloth", "accent", "trim")):
        return packs[1]
    return packs[0]


def _material_has_valid_texture_or_color(mat) -> bool:
    """Return True if an existing material already has a valid loaded/packed image texture
    or an intentional non-default artist Base Color (so we NEVER destroy good artist materials)."""
    if not mat or not getattr(mat, "use_nodes", False) or not mat.node_tree:
        return False
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image is not None:
            img = node.image
            if img.packed_file is not None:
                return True
            try:
                if img.size[0] > 0 and img.size[1] > 0:
                    return True
            except Exception:
                pass
            fp = bpy.path.abspath(img.filepath) if img.filepath else ""
            if fp and os.path.isfile(fp):
                return True
        if node.type == "BSDF_PRINCIPLED":
            bc = node.inputs.get("Base Color")
            if bc is not None and not bc.is_linked:
                r, g, b = bc.default_value[0], bc.default_value[1], bc.default_value[2]
                is_default_gray = abs(r - g) < 0.02 and abs(g - b) < 0.02 and (r > 0.72 or r < 0.05)
                if not is_default_gray:
                    return True
    return False


def _is_animation_mannequin(asset_low: str, has_armature: bool) -> bool:
    """Detect Mixamo / mocap / animation dummy packs that should get a clean studio mannequin finish."""
    if not has_armature:
        return False
    return any(
        k in asset_low
        for k in (
            "locomotion", "pack", "mocap", "injured", "drunk", "shooter pack",
            "zombie pack", "spell pack", "melee axe pack", "sword and shield pack",
            "rifle pack", "longbow", "mixamo", "anim",
        )
    )


def _build_mannequin_material():
    mat = bpy.data.materials.new(name="Studio_Mannequin")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.52, 0.57, 0.64, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.08
    bsdf.inputs["Roughness"].default_value = 0.42
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.15
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat


def _auto_rig_humanoid_if_needed(meshes: list, plan: dict) -> bool:
    """Create a proportional 17-bone humanoid Armature and bind via Automatic Weights if unrigged."""
    if not plan.get("auto_rig_character"):
        return False
    if any(o.type == "ARMATURE" for o in bpy.data.objects):
        return False
    valid_meshes = [m for m in meshes if not _is_flat_helper(m)]
    if not valid_meshes:
        return False
    min_v, max_v = _world_bbox(valid_meshes)
    h = max_v.z - min_v.z
    w = max_v.x - min_v.x
    if h < 0.2:
        return False
    cx = (min_v.x + max_v.x) * 0.5
    cy = (min_v.y + max_v.y) * 0.5
    z0 = min_v.z

    arm_data = bpy.data.armatures.new("StudioHumanoidRig")
    arm_obj = bpy.data.objects.new("StudioHumanoidRig", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")

    eb = arm_data.edit_bones
    def _add(name, head, tail, parent=None):
        b = eb.new(name)
        b.head = Vector(head)
        b.tail = Vector(tail)
        if parent is not None:
            b.parent = parent
        return b

    hips = _add("Hips", (cx, cy, z0 + h * 0.50), (cx, cy, z0 + h * 0.58))
    spine = _add("Spine", (cx, cy, z0 + h * 0.58), (cx, cy, z0 + h * 0.70), hips)
    chest = _add("Chest", (cx, cy, z0 + h * 0.70), (cx, cy, z0 + h * 0.82), spine)
    neck = _add("Neck", (cx, cy, z0 + h * 0.82), (cx, cy, z0 + h * 0.88), chest)
    _add("Head", (cx, cy, z0 + h * 0.88), (cx, cy, z0 + h * 0.99), neck)

    arm_span = max(w * 0.45, h * 0.35)
    hip_off = max(w * 0.08, h * 0.06)
    for side, sgn in (("L", 1.0), ("R", -1.0)):
        u_arm = _add(f"UpperArm.{side}", (cx + sgn * h * 0.10, cy, z0 + h * 0.80), (cx + sgn * arm_span * 0.55, cy, z0 + h * 0.76), chest)
        l_arm = _add(f"LowerArm.{side}", u_arm.tail, (cx + sgn * arm_span * 0.85, cy, z0 + h * 0.72), u_arm)
        _add(f"Hand.{side}", l_arm.tail, (cx + sgn * arm_span, cy, z0 + h * 0.70), l_arm)

        u_leg = _add(f"UpperLeg.{side}", (cx + sgn * hip_off, cy, z0 + h * 0.50), (cx + sgn * hip_off, cy, z0 + h * 0.27), hips)
        l_leg = _add(f"LowerLeg.{side}", u_leg.tail, (cx + sgn * hip_off, cy, z0 + h * 0.06), u_leg)
        _add(f"Foot.{side}", l_leg.tail, (cx + sgn * hip_off, cy - h * 0.08, z0 + h * 0.02), l_leg)

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for m in valid_meshes:
        m.select_set(True)
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    try:
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        return True
    except Exception:
        try:
            bpy.ops.object.parent_set(type="ARMATURE_ENVELOPE")
            return True
        except Exception:
            return False


def _apply_materials(meshes: list, plan: dict) -> tuple[int, int, bool]:
    strategy = plan.get("strategy", "LOCAL_PBR_LIBRARY_OR_PROCEDURAL")
    own = plan.get("own_textures", {})
    proc_preset = str(plan.get("procedural_preset", "")).strip()
    asset_low = str(plan.get("asset_name", "")).lower()
    has_armature = any(o.type == "ARMATURE" for o in bpy.data.objects)
    is_mannequin = _is_animation_mannequin(asset_low, has_armature)
    wired = 0
    preserved = 0
    needs_ai_paint = False
    cache = {}

    for m in meshes:
        if _is_flat_helper(m):
            continue
        use_box = len(m.data.uv_layers) == 0

        # RULE 1: NEVER destroy valid embedded artist textures or intentional colored materials!
        if len(m.data.materials) > 0:
            all_valid = all(_material_has_valid_texture_or_color(sm) for sm in m.data.materials if sm is not None)
            if all_valid and any(sm is not None for sm in m.data.materials):
                preserved += len(m.data.materials)
                continue

        if strategy == "ORIGINAL_TEXTURES" and own.get("diffuse"):
            if len(m.data.materials) == 0:
                sname = m.name
                d = _best_tex_for_slot(sname, own.get("diffuse", []))
                n = _best_tex_for_slot(sname, own.get("normal", []))
                r = _best_tex_for_slot(sname, own.get("roughness", []))
                g = _best_tex_for_slot(sname, own.get("gloss", []))
                met = _best_tex_for_slot(sname, own.get("metallic", []))
                ao = _best_tex_for_slot(sname, own.get("ao", []))
                em = _best_tex_for_slot(sname, own.get("emission", []))
                al = _best_tex_for_slot(sname, own.get("alpha", []))
                key = ("ORIG", d, n, r, g, met, ao, em, al, use_box)
                if key not in cache:
                    cache[key] = _build_pbr_material(
                        f"Orig_{os.path.basename(d)[:20]}",
                        diffuse=d, normal=n, roughness=r, gloss=g, metallic=met, ao=ao, emission=em, alpha=al,
                        use_box=use_box, enable_diffuse_alpha=False,
                    )
                m.data.materials.append(cache[key])
                wired += 1
            else:
                for i, slot_mat in enumerate(m.data.materials):
                    if _material_has_valid_texture_or_color(slot_mat):
                        preserved += 1
                        continue
                    sname = f"{slot_mat.name if slot_mat else ''}_{m.name}"
                    d = _best_tex_for_slot(sname, own.get("diffuse", []))
                    n = _best_tex_for_slot(sname, own.get("normal", []))
                    r = _best_tex_for_slot(sname, own.get("roughness", []))
                    g = _best_tex_for_slot(sname, own.get("gloss", []))
                    met = _best_tex_for_slot(sname, own.get("metallic", []))
                    ao = _best_tex_for_slot(sname, own.get("ao", []))
                    em = _best_tex_for_slot(sname, own.get("emission", []))
                    al = _best_tex_for_slot(sname, own.get("alpha", []))
                    key = ("ORIG", d, n, r, g, met, ao, em, al, use_box)
                    if key not in cache:
                        cache[key] = _build_pbr_material(
                            f"Orig_{i}_{os.path.basename(d)[:18]}",
                            diffuse=d, normal=n, roughness=r, gloss=g, metallic=met, ao=ao, emission=em, alpha=al,
                            use_box=use_box, enable_diffuse_alpha=False,
                        )
                    m.data.materials[i] = cache[key]
                    wired += 1
        elif is_mannequin:
            # RULE 2: Clean neutral studio mannequin finish for Mixamo/mocap animation dummies (NO rusty brown PBR!)
            if "MANNEQUIN" not in cache:
                cache["MANNEQUIN"] = _build_mannequin_material()
            if len(m.data.materials) == 0:
                m.data.materials.append(cache["MANNEQUIN"])
                wired += 1
            else:
                for i, slot_mat in enumerate(m.data.materials):
                    if _material_has_valid_texture_or_color(slot_mat):
                        preserved += 1
                        continue
                    m.data.materials[i] = cache["MANNEQUIN"]
                    wired += 1
        else:
            # RULE 3: Untextured 3D asset — clean physical finish + flag for Hunyuan3D-2.1 AI Paint (NO random rusty PBR smearing!)
            needs_ai_paint = True
            slot_count = len(m.data.materials)
            if slot_count == 0:
                slot_preset = _infer_slot_physical_preset(asset_low, m.name, "") or proc_preset or "polished_metal"
                key = ("PHYS", slot_preset)
                if key not in cache:
                    cache[key] = _build_procedural_finish_material(slot_preset)
                m.data.materials.append(cache[key])
                wired += 1
            else:
                for i, slot_mat in enumerate(m.data.materials):
                    if _material_has_valid_texture_or_color(slot_mat):
                        preserved += 1
                        continue
                    sl_name = slot_mat.name if slot_mat else ""
                    slot_preset = _infer_slot_physical_preset(asset_low, m.name, sl_name) or proc_preset or "polished_metal"
                    key = ("PHYS", slot_preset)
                    if key not in cache:
                        cache[key] = _build_procedural_finish_material(slot_preset)
                    m.data.materials[i] = cache[key]
                    wired += 1

    return wired, preserved, needs_ai_paint


def _setup_studio_and_render(meshes: list, out_png: str, hdri_path: str, settings: dict, camera_angle: str = "hero") -> bool:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = int(settings.get("resolution_x", 1024))
    scene.render.resolution_y = int(settings.get("resolution_y", 768))
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.view_settings.view_transform = settings.get("view_transform", "AgX")
        scene.view_settings.look = settings.get("look", "AgX - Medium High Contrast")
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = 0.0
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = int(settings.get("samples", 48))

    # World: 4K HDRI for realistic reflections + clean dark studio slate for Camera Ray
    world = bpy.data.worlds.new("ProStudioWorld")
    scene.world = world
    world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    bg_cam = wnt.nodes.new("ShaderNodeBackground")
    bg_cam.inputs[0].default_value = (0.032, 0.045, 0.072, 1.0)
    bg_cam.inputs[1].default_value = 0.75

    if hdri_path and os.path.isfile(hdri_path):
        lp = wnt.nodes.new("ShaderNodeLightPath")
        mix_sh = wnt.nodes.new("ShaderNodeMixShader")
        bg_env = wnt.nodes.new("ShaderNodeBackground")
        bg_env.inputs[1].default_value = 0.65
        env_tex = wnt.nodes.new("ShaderNodeTexEnvironment")
        env_tex.image = bpy.data.images.load(hdri_path, check_existing=True)
        wnt.links.new(env_tex.outputs["Color"], bg_env.inputs["Color"])
        wnt.links.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
        wnt.links.new(bg_env.outputs["Background"], mix_sh.inputs[1])
        wnt.links.new(bg_cam.outputs["Background"], mix_sh.inputs[2])
        wnt.links.new(mix_sh.outputs["Shader"], w_out.inputs["Surface"])
    else:
        wnt.links.new(bg_cam.outputs["Background"], w_out.inputs["Surface"])

    # Balanced 3-Point Studio Lighting
    for lname, loc, energy, col in [
        ("StudioKey", (3.5, -5.0, 4.5), 2.6, (1.0, 0.96, 0.90)),
        ("StudioFill", (-4.5, -3.5, 2.2), 1.0, (0.82, 0.90, 1.0)),
        ("StudioRim", (0.5, 5.0, 4.2), 1.8, (0.95, 0.98, 1.0)),
    ]:
        ld = bpy.data.lights.new(lname, type="SUN")
        ld.energy = energy
        ld.color = col
        ld.angle = math.radians(14.0)
        lo = bpy.data.objects.new(lname, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

    # Hide flat helper planes so they never clutter the clean studio render
    for m in meshes:
        if _is_flat_helper(m):
            m.hide_render = True
            m.hide_viewport = True

    # Hero framing excluding flat helpers
    hero = [m for m in meshes if not _is_flat_helper(m)] or meshes
    deps = bpy.context.evaluated_depsgraph_get()
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for obj in hero:
        ev = obj.evaluated_get(deps)
        for c in ev.bound_box:
            wc = ev.matrix_world @ Vector(c)
            min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)

    center = (min_v + max_v) * 0.5
    ext = max_v - min_v

    # Auto Maximum-Silhouette Camera: face the plane spanned by the two largest axes
    # (i.e. look primarily along the thinnest axis with a subtle 3/4 studio angle for depth).
    # - Flat lying props/weapons (ext.z is clearly thinnest): high top-down 3/4 view showing full blade + handle.
    # - Upright characters/props (ext.z is tallest): classic front 3/4 hero portrait.
    # - Broad standing objects (buildings/vehicles/chests): 3/4 view facing the broadest vertical side.
    max_xy = max(ext.x, ext.y, 1e-5)
    min_xy = min(ext.x, ext.y)
    is_flat_lying = (ext.z < 0.35 * max_xy) and (ext.z < 0.55 * max(min_xy, 1e-5))

    if is_flat_lying:
        # Look down onto X-Y silhouette with gentle 3/4 tilt so reflections & thickness still read
        if ext.y >= ext.x:
            # Long axis along Y -> align camera Up with +X so long axis runs horizontally across the 4:3 frame
            dir_vec = Vector((0.28, -0.18, 0.94)) if camera_angle != "closeup" else Vector((0.18, -0.10, 0.98))
            track_up = "X"
        else:
            # Long axis along X -> standard +Y up keeps long axis horizontal
            dir_vec = Vector((0.18, -0.28, 0.94)) if camera_angle != "closeup" else Vector((0.10, -0.18, 0.98))
            track_up = "Y"
    else:
        track_up = "Y"
        if ext.x >= ext.y:
            dir_vec = Vector((0.30, -0.90, 0.32)) if camera_angle != "closeup" else Vector((0.20, -0.94, 0.25))
        else:
            dir_vec = Vector((0.90, -0.30, 0.32)) if camera_angle != "closeup" else Vector((0.94, -0.20, 0.25))

    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.lens = float(settings.get("camera_lens_mm", 65.0))
    cam_o = bpy.data.objects.new("StudioCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    # Exact projected bounding-box fit into 4:3 FOV (fills ~78% of frame without clipping)
    view_dir = dir_vec.normalized()
    rot_q = (-view_dir).to_track_quat("-Z", track_up)
    cam_right = rot_q @ Vector((1.0, 0.0, 0.0))
    cam_up = rot_q @ Vector((0.0, 1.0, 0.0))

    corners = [
        Vector((x, y, z)) - center
        for x in (min_v.x, max_v.x)
        for y in (min_v.y, max_v.y)
        for z in (min_v.z, max_v.z)
    ]
    half_w = max(abs(c.dot(cam_right)) for c in corners)
    half_h = max(abs(c.dot(cam_up)) for c in corners)
    half_d = max(abs(c.dot(view_dir)) for c in corners)

    aspect = scene.render.resolution_x / max(1.0, float(scene.render.resolution_y))
    hfov = 2.0 * math.atan(cam_d.sensor_width / (2.0 * cam_d.lens))
    vfov = 2.0 * math.atan(math.tan(hfov * 0.5) / aspect)
    margin = 1.15 if camera_angle == "closeup" else 1.24
    dist_w = (half_w * margin) / max(1e-4, math.tan(hfov * 0.5))
    dist_h = (half_h * margin) / max(1e-4, math.tan(vfov * 0.5))
    dist = max(dist_w, dist_h, 0.15) + half_d * 0.65

    cam_o.location = center + view_dir * dist
    cam_o.rotation_euler = rot_q.to_euler()
    cam_d.clip_start = max(0.005, dist * 0.005)
    cam_d.clip_end = max(1000.0, dist * 25.0)

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    scene.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    return os.path.isfile(out_png) and os.path.getsize(out_png) > 8000


def main() -> None:
    job = _parse_job()
    plan = job["plan"]
    targets = job["targets"]
    settings = job.get("settings", {})
    camera_angle = job.get("camera_angle", "hero")
    out_json = job["result_json"]

    res = {"ok": False, "error": "", "slots_wired": 0, "blend_saved": False, "glb_exported": False, "rendered": False}
    try:
        _reset_scene()
        meshes = _import_model(plan["model_file"])
        if not meshes:
            raise RuntimeError("No mesh objects found in model")
        # First let Blender natively relink any moved/relative textures in the asset folder
        asset_dir = os.path.dirname(os.path.abspath(plan["model_file"]))
        if os.path.isdir(asset_dir):
            try:
                bpy.ops.file.find_missing_files(directory=asset_dir)
            except Exception:
                pass
        clean_info = _cleanup_and_uv(meshes, settings)
        res.update(clean_info)
        res["auto_rigged"] = _auto_rig_humanoid_if_needed(meshes, plan)
        wired, preserved, needs_ai_paint = _apply_materials(meshes, plan)
        res["slots_wired"] = wired
        res["slots_preserved"] = preserved
        res["needs_ai_paint"] = needs_ai_paint

        # Remove flat helper planes before saving/exporting clean game-ready assets
        for m in list(meshes):
            if _is_flat_helper(m):
                bpy.data.objects.remove(m, do_unlink=True)
                meshes.remove(m)

        # Save .blend (pack images only when configured; GLB carries compressed WebP textures)
        try:
            if settings.get("pack_textures_in_blend", False):
                bpy.ops.file.pack_all()
            bpy.ops.wm.save_as_mainfile(filepath=targets["out_blend"])
            res["blend_saved"] = os.path.isfile(targets["out_blend"]) and os.path.getsize(targets["out_blend"]) > 5000
        except Exception as exc:
            res["blend_error"] = str(exc)

        # Export Unity-ready .glb (reload clean packed .blend, downscale >2K textures in-memory for game size, WebP)
        try:
            if res["blend_saved"]:
                bpy.ops.wm.open_mainfile(filepath=targets["out_blend"])
            max_tex = int(settings.get("glb_max_tex_size", 2048))
            if max_tex >= 512:
                for img in bpy.data.images:
                    if img.size[0] > max_tex or img.size[1] > max_tex:
                        scale = max_tex / float(max(img.size[0], img.size[1]))
                        nw = max(64, int(round(img.size[0] * scale)))
                        nh = max(64, int(round(img.size[1] * scale)))
                        try:
                            img.scale(nw, nh)
                        except Exception:
                            pass
            bpy.context.view_layer.update()
            img_fmt = str(settings.get("glb_image_format", "WEBP")).upper()
            try:
                bpy.ops.export_scene.gltf(
                    filepath=targets["out_glb"],
                    export_format="GLB",
                    export_image_format=img_fmt,
                )
            except Exception:
                bpy.ops.export_scene.gltf(
                    filepath=targets["out_glb"],
                    export_format="GLB",
                )
            res["glb_exported"] = os.path.isfile(targets["out_glb"]) and os.path.getsize(targets["out_glb"]) > 5000
        except Exception as exc:
            res["glb_error"] = str(exc)

        meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.vertices) > 0]
        res["rendered"] = _setup_studio_and_render(
            meshes,
            targets["preview_png"],
            plan.get("studio_hdri", ""),
            settings,
            camera_angle=camera_angle,
        )
        res["has_armature"] = any(o.type == "ARMATURE" for o in bpy.data.objects)
        res["ok"] = bool(res["rendered"] and (res["slots_wired"] > 0 or res["slots_preserved"] > 0))
    except Exception as exc:
        res["error"] = str(exc)

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print(f"FACTORY_WORKER_DONE ok={res['ok']} slots={res['slots_wired']} glb={res['glb_exported']} rendered={res['rendered']}", flush=True)


if __name__ == "__main__":
    main()
