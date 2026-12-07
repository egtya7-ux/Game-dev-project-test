
import os, sys, re, json, math, bpy
from mathutils import Vector

argv = sys.argv
plan_path = argv[argv.index("--") + 1]
plans = json.loads(open(plan_path, encoding="utf-8").read())

STOP_WORDS = {"mat", "material", "tex", "tx", "t", "m", "mi", "inst", "diff", "diffuse", "albedo", "color", "basecolor", "d", "n", "r", "norm", "normal", "rough", "default", "mesh", "object", "01", "02", "001", "002"}

def tokenize(s):
    return {w for w in re.split(r"[^a-z0-9]+", s.lower()) if len(w) >= 2 and w not in STOP_WORDS}

def best_tex_for_slot(slot_name, candidates):
    if not candidates:
        return ""
    stoks = tokenize(slot_name)
    if not stoks:
        return candidates[0]
    best, bscore = candidates[0], -1
    for c in candidates:
        ctoks = tokenize(os.path.splitext(os.path.basename(c))[0])
        overlap = len(stoks & ctoks)
        # Substring bonus (e.g. "face" inside "char_face_d")
        sub_hits = sum(1 for t in stoks if len(t) >= 3 and t in os.path.basename(c).lower())
        sc = overlap * 10 + sub_hits * 3
        if sc > bscore:
            bscore = sc
            best = c
    return best

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def setup_studio():
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x = 1024
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    try:
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except Exception:
        scene.view_settings.view_transform = 'Filmic'
    scene.view_settings.exposure = 0.0
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 48

    world = bpy.data.worlds.new("StudioW")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.035, 0.048, 0.075, 1.0)
        bg.inputs[1].default_value = 0.65

    for lname, loc, energy, color in [
        ("Key", (3.5, -5.0, 4.5), 2.8, (1.0, 0.96, 0.90)),
        ("Fill", (-4.5, -3.5, 2.2), 1.1, (0.82, 0.90, 1.0)),
        ("Rim", (0.5, 5.0, 4.2), 1.9, (0.95, 0.97, 1.0)),
    ]:
        ld = bpy.data.lights.new(lname, type='SUN')
        ld.energy = energy
        ld.color = color
        ld.angle = math.radians(12.0)
        lo = bpy.data.objects.new(lname, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def import_model(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(filepath, link=False) as (df, dt):
            dt.objects = df.objects[:120]
        for obj in dt.objects:
            if obj is not None:
                bpy.context.scene.collection.objects.link(obj)
                obj.hide_render = False
                obj.hide_viewport = False
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=filepath)

def build_pbr_mat(mat_name, diff_p, norm_p, rough_p, use_box):
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    if use_box:
        mp.inputs["Scale"].default_value = (2.2, 2.2, 2.2)
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    else:
        nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])

    if diff_p and os.path.exists(diff_p):
        img = bpy.data.images.load(diff_p, check_existing=True)
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        if use_box:
            tn.projection = 'BOX'
            tn.projection_blend = 0.2
        nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
        nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])

    if rough_p and os.path.exists(rough_p):
        rimg = bpy.data.images.load(rough_p, check_existing=True)
        rimg.colorspace_settings.name = 'Non-Color'
        rtn = nt.nodes.new("ShaderNodeTexImage")
        rtn.image = rimg
        if use_box:
            rtn.projection = 'BOX'
            rtn.projection_blend = 0.2
        nt.links.new(mp.outputs["Vector"], rtn.inputs["Vector"])
        nt.links.new(rtn.outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = 0.45

    if norm_p and os.path.exists(norm_p):
        nimg = bpy.data.images.load(norm_p, check_existing=True)
        nimg.colorspace_settings.name = 'Non-Color'
        ntn = nt.nodes.new("ShaderNodeTexImage")
        ntn.image = nimg
        if use_box:
            ntn.projection = 'BOX'
            ntn.projection_blend = 0.2
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.7
        nt.links.new(mp.outputs["Vector"], ntn.inputs["Vector"])
        nt.links.new(ntn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

def apply_per_slot_materials(plan):
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    if not meshes:
        return 0
    mode = plan.get("mode", "APPLY_PBR_LIBRARY")
    proj = plan.get("projection", "BOX_TRIPLANAR")
    cat = plan.get("texture_catalog", {})
    diffs = cat.get("diffuse", [])
    norms = cat.get("normal", [])
    roughs = cat.get("roughness", [])
    mats_cfg = plan["materials"]

    slots_wired = 0
    mat_cache = {}
    for m in meshes:
        m.hide_render = False
        m.hide_viewport = False
        has_uv = len(m.data.uv_layers) > 0
        use_box = (proj == "BOX_TRIPLANAR") or (not has_uv)

        if mode == "RELINK_ORIGINAL" and len(m.data.materials) > 0 and diffs:
            for idx, existing_mat in enumerate(m.data.materials):
                sname = (existing_mat.name if existing_mat else "") + "_" + m.name
                d = best_tex_for_slot(sname, diffs)
                n = best_tex_for_slot(sname, norms) if norms else ""
                r = best_tex_for_slot(sname, roughs) if roughs else ""
                ckey = (d, n, r, use_box)
                if ckey not in mat_cache:
                    mat_cache[ckey] = build_pbr_mat(f"Slot_{idx}_{os.path.basename(d)[:20]}", d, n, r, use_box)
                m.data.materials[idx] = mat_cache[ckey]
                slots_wired += 1
        else:
            d = mats_cfg.get("primary_diffuse", "")
            n = mats_cfg.get("primary_normal", "")
            r = mats_cfg.get("primary_roughness", "")
            ckey = (d, n, r, use_box)
            if ckey not in mat_cache:
                mat_cache[ckey] = build_pbr_mat("Hermes_PBR", d, n, r, use_box)
            m.data.materials.clear()
            m.data.materials.append(mat_cache[ckey])
            slots_wired += 1
    return slots_wired

def frame_and_render(out_path):
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    if not meshes:
        return False
    deps = bpy.context.evaluated_depsgraph_get()

    # Exclude flat helper floor/backdrop planes from hero framing when other 3D meshes exist
    hero_meshes = []
    for obj in meshes:
        low = obj.name.lower()
        d = obj.dimensions
        is_flat_helper = (
            len(obj.data.vertices) <= 16
            and min(d.x, d.y, d.z) < 0.02 * max(d.x, d.y, d.z, 1e-4)
            and any(k in low for k in ("plane", "floor", "ground", "backdrop", "studio", "base", "grid"))
        )
        if not is_flat_helper:
            hero_meshes.append(obj)
    if not hero_meshes:
        hero_meshes = meshes

    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for obj in hero_meshes:
        ev = obj.evaluated_get(deps)
        for c in ev.bound_box:
            wc = ev.matrix_world @ Vector(c)
            min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)
    center = (min_v + max_v) * 0.5
    ext = max_v - min_v
    radius = max(0.05, max(ext.x, ext.y, ext.z) * 0.55)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 65.0
    cam_o = bpy.data.objects.new("Cam", cam_d)
    bpy.context.scene.collection.objects.link(cam_o)
    bpy.context.scene.camera = cam_o

    vfov = 2.0 * math.atan(cam_d.sensor_height / (2.0 * cam_d.lens))
    dist = (radius / math.sin(vfov / 2.0)) * 1.05
    cam_o.location = center + Vector((0.32, -0.92, 0.24)).normalized() * dist
    cam_o.rotation_euler = (center - cam_o.location).to_track_quat('-Z', 'Y').to_euler()
    cam_d.clip_start = max(0.005, dist * 0.005)
    cam_d.clip_end = max(1000.0, dist * 25.0)

    bpy.context.scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    return os.path.exists(out_path) and os.path.getsize(out_path) > 2500

results = []
for pl in plans:
    aid = pl["asset_id"]
    mpath = pl["model_file"]
    out_png = pl["out_png"]
    out_blend = pl["out_blend"]
    try:
        reset_scene()
        setup_studio()
        import_model(mpath)
        wired = apply_per_slot_materials(pl)
        if wired == 0:
            raise RuntimeError("No meshes found after import")
        try:
            bpy.ops.file.pack_all()
            bpy.ops.wm.save_as_mainfile(filepath=out_blend)
        except Exception:
            pass
        ok = frame_and_render(out_png)
        results.append({"asset_id": aid, "status": "RENDERED" if ok else "ERROR", "slots_wired": wired, "render_path": out_png, "textured_blend": out_blend})
    except Exception as e:
        results.append({"asset_id": aid, "status": "ERROR", "error_msg": str(e), "render_path": "", "textured_blend": ""})

open(plan_path + ".out.json", "w", encoding="utf-8").write(json.dumps(results, ensure_ascii=False, indent=2))
print(f"LOOKDEV_V2_DONE ok={sum(1 for r in results if r['status']=='RENDERED')}/{len(results)}", flush=True)
