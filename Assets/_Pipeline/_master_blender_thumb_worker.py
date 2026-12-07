
import os, sys, re, json, math, bpy
from mathutils import Vector

argv = sys.argv
manifest_path = argv[argv.index("--") + 1]
jobs = json.loads(open(manifest_path, encoding="utf-8").read())

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def setup_studio():
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE'
    scene.render.resolution_x = 512
    scene.render.resolution_y = 384
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'Standard'
    scene.view_settings.exposure = 0.25
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 12

    world = bpy.data.worlds.new("StudioW")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.09, 0.13, 0.20, 1.0)
        bg.inputs[1].default_value = 1.6

    for lname, loc, energy in [
        ("Key", (3.5, -5.0, 4.5), 5.0),
        ("Fill", (-4.0, -4.0, 2.5), 3.0),
        ("Rim", (0.0, 5.0, 4.0), 3.5),
    ]:
        ld = bpy.data.lights.new(lname, type='SUN')
        ld.energy = energy
        lo = bpy.data.objects.new(lname, ld)
        scene.collection.objects.link(lo)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

def find_diffuse_texture(model_path, explicit_tex=""):
    if explicit_tex and os.path.exists(explicit_tex):
        return explicit_tex
    folder = os.path.dirname(model_path)
    best = None
    best_sz = -1
    for root, dirs, files in os.walk(folder):
        for f in files:
            low = f.lower()
            if not low.endswith((".png", ".jpg", ".jpeg", ".tga", ".dds")):
                continue
            if re.search(r"(_n|_nrm|normal|bump|rough|metal|spec|mask|alpha|_ao|_m|_r|n|s)\.(png|jpg|jpeg|tga|dds)$", low):
                continue
            if any(b in low for b in ("normal", "_nrm", "rough", "metal", "spec", "height", "bump")):
                continue
            fp = os.path.join(root, f)
            try:
                sz = os.path.getsize(fp)
                score = sz + (2_000_000 if any(g in low for g in ("diff", "albedo", "basecolor", "color", "_d.", "d.png", "body")) else 0)
                if score > best_sz:
                    best_sz = score
                    best = fp
            except Exception:
                pass
    return best

def ensure_materials(model_path, explicit_tex=""):
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    has_loaded_tex = False
    for m in meshes:
        for slot in m.material_slots:
            mat = slot.material
            if mat and mat.use_nodes and mat.node_tree:
                for n in mat.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image and n.image.size[0] > 0:
                        has_loaded_tex = True
                        break
    if not has_loaded_tex:
        tex_path = find_diffuse_texture(model_path, explicit_tex)
        mat = bpy.data.materials.new("AutoStudioMat")
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        if tex_path:
            try:
                img = bpy.data.images.load(tex_path, check_existing=True)
                tex_n = nt.nodes.new("ShaderNodeTexImage")
                tex_n.image = img
                if bsdf:
                    nt.links.new(tex_n.outputs["Color"], bsdf.inputs["Base Color"])
                    bsdf.inputs["Roughness"].default_value = 0.55
            except Exception:
                pass
        else:
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (0.58, 0.64, 0.72, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.45
        for m in meshes:
            if len(m.data.materials) == 0:
                m.data.materials.append(mat)
            else:
                for i in range(len(m.data.materials)):
                    m.data.materials[i] = mat

def import_model(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(filepath, link=False) as (data_from, data_to):
            data_to.objects = data_from.objects[:120]
        for obj in data_to.objects:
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

def frame_and_render(out_path):
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    if not meshes:
        return False
    for o in meshes:
        o.hide_render = False
        o.hide_viewport = False
    depsgraph = bpy.context.evaluated_depsgraph_get()
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    for obj in meshes:
        ev = obj.evaluated_get(depsgraph)
        for corner in ev.bound_box:
            wc = ev.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x); min_v.y = min(min_v.y, wc.y); min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x); max_v.y = max(max_v.y, wc.y); max_v.z = max(max_v.z, wc.z)
    if min_v.x > 1e8:
        return False
    center = (min_v + max_v) * 0.5
    radius = max(0.05, (max_v - min_v).length * 0.5)

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("Cam", cam_data)
    bpy.context.scene.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    vfov = 2.0 * math.atan(cam_data.sensor_height / (2.0 * cam_data.lens))
    dist = (radius / math.sin(vfov / 2.0)) * 1.25
    offset = Vector((0.35, -0.88, 0.28)).normalized() * dist
    cam_obj.location = center + offset
    cam_obj.rotation_euler = (center - cam_obj.location).to_track_quat('-Z', 'Y').to_euler()
    cam_data.clip_start = max(0.005, dist * 0.005)
    cam_data.clip_end = max(1000.0, dist * 25.0)

    bpy.context.scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    return os.path.exists(out_path) and os.path.getsize(out_path) > 2500

ok = 0
for job in jobs:
    aid, mpath, out_path, tex = job["id"], job["model"], job["out"], job.get("tex", "")
    try:
        reset_scene()
        setup_studio()
        import_model(mpath)
        ensure_materials(mpath, tex)
        if frame_and_render(out_path):
            ok += 1
    except Exception as e:
        print(f"ERR {aid}: {e}", flush=True)
print(f"MASTER_WORKER_DONE ok={ok}/{len(jobs)}", flush=True)
