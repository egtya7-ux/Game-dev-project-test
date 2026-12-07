
import os, sys, json, bpy

argv = sys.argv
manifest_path = argv[argv.index("--") + 1]
out_jsonl = manifest_path + ".jsonl"
jobs = json.loads(open(manifest_path, encoding="utf-8").read())

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def import_model(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(filepath, link=False) as (df, dt):
            dt.objects = df.objects[:100]
        for obj in dt.objects:
            if obj is not None:
                bpy.context.scene.collection.objects.link(obj)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=filepath)

def check_qa(filepath):
    reset_scene()
    import_model(filepath)
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    total_verts = sum(len(o.data.vertices) for o in meshes)
    if total_verts < 50:
        return {"pass": False, "reason": "NO_GEOMETRY", "verts": total_verts, "bones": 0}

    armatures = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    max_bones = max((len(a.data.bones) for a in armatures), default=0)

    loaded_tex = 0
    for m in meshes:
        for slot in m.material_slots:
            mat = slot.material
            if mat and mat.use_nodes and mat.node_tree:
                for n in mat.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image:
                        try:
                            if n.image.size[0] > 0:
                                loaded_tex += 1
                        except Exception:
                            pass
    if loaded_tex == 0:
        return {"pass": False, "reason": "NO_LOADED_TEXTURE", "verts": total_verts, "bones": max_bones}

    return {"pass": True, "reason": "PBR_COMPLETE", "verts": total_verts, "bones": max_bones, "textures": loaded_tex}

with open(out_jsonl, "w", encoding="utf-8") as fout:
    for j in jobs:
        try:
            r = check_qa(j["model"])
            r["id"] = j["id"]
        except Exception as e:
            r = {"id": j["id"], "pass": False, "reason": f"ERR:{str(e)[:60]}", "verts": 0, "bones": 0}
        fout.write(json.dumps(r) + "\n")
        fout.flush()
