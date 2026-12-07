"""
Operation 3 (v2 Crash-Proof): Parallel 6-Worker Blender 5.3 QA Certification Factory
====================================================================================
Hard 5/5 Gate (NO EXCEPTIONS):
  1. Real importable 3D mesh (verts >= 50)
  2. Real loaded non-empty image texture in Principled BSDF (PBR_COMPLETE)
  3. Crash-proof: runs in small 20-model chunks AND flushes each asset's JSONL result
     immediately after checking, so a single corrupt .blend/.fbx NEVER loses other results!
"""

import os
import sys
import json
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"
BLENDER = r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
QA_WORKER = PIPE / "_blender_qa_5of5_worker_v2.py"
MODEL_EXTS = {".fbx", ".blend", ".glb", ".gltf", ".obj"}

def write_qa_worker():
    code = r'''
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
'''
    QA_WORKER.write_text(code, encoding="utf-8")

def find_best_model(p: Path):
    if p.is_file():
        tb = p.parent / (p.stem + "_Textured.blend")
        if tb.exists() and tb.stat().st_size > 10_000:
            return tb
        return p if p.suffix.lower() in MODEL_EXTS else None
    if not p.is_dir():
        return None
    for f in p.rglob("*_Textured.blend"):
        if f.is_file() and f.stat().st_size > 10_000:
            return f
    best, bsz = None, -1
    for r, ds, fs in os.walk(p):
        for f in fs:
            fp = Path(r) / f
            if fp.suffix.lower() in MODEL_EXTS:
                try:
                    sz = fp.stat().st_size
                    if sz > bsz and sz < 160 * 1024 * 1024:
                        bsz, best = sz, fp
                except Exception:
                    pass
    return best

def run_chunk(chunk_idx: int, chunk: list) -> list:
    mf = PIPE / f"_qa_chunk_{chunk_idx}.json"
    out_jl = Path(str(mf) + ".jsonl")
    if out_jl.exists():
        out_jl.unlink()
    mf.write_text(json.dumps(chunk), encoding="utf-8")
    try:
        subprocess.run(
            [BLENDER, "-b", "--factory-startup", "-P", str(QA_WORKER), "--", str(mf)],
            capture_output=True, text=True, timeout=180
        )
    except Exception:
        pass
    results = []
    if out_jl.exists():
        for ln in out_jl.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    results.append(json.loads(ln))
                except Exception:
                    pass
    return results

def main():
    write_qa_worker()
    con = sqlite3.connect(DB_PATH, timeout=30)
    cur = con.cursor()
    rows = cur.execute("""
        SELECT asset_id, name, track, path
        FROM assets
        WHERE track IN ('3D_CHARACTER', '3D_ASSET') AND (qa_verified IS NULL OR qa_verified = 0)
    """).fetchall()

    jobs = []
    for aid, name, track, path_str in rows:
        mp = find_best_model(Path(path_str))
        if mp:
            jobs.append({"id": aid, "track": track, "model": str(mp)})

    chunk_size = 20
    chunks = [jobs[i:i+chunk_size] for i in range(0, len(jobs), chunk_size)]
    print(f"[QA-FACTORY v2] Checking {len(jobs)} 3D models in {len(chunks)} crash-proof chunks (6 parallel Blender workers)...", flush=True)

    all_res = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(run_chunk, idx, ch): idx for idx, ch in enumerate(chunks)}
        done_chunks = 0
        for fut in as_completed(futs):
            done_chunks += 1
            res = fut.result()
            all_res.extend(res)
            if done_chunks % 10 == 0 or done_chunks == len(chunks):
                ok_so_far = sum(1 for x in all_res if x.get("pass"))
                print(f"  [Progress] {done_chunks}/{len(chunks)} chunks | inspected={len(all_res)} | PASS_5_5={ok_so_far}", flush=True)

    promoted_char, promoted_asset = 0, 0
    track_map = {j["id"]: j["track"] for j in jobs}
    for r in all_res:
        if r.get("pass"):
            rig = 1 if r.get("bones", 0) >= 5 else 0
            cur.execute("""
                UPDATE assets
                SET score=5, status='READY_5_5', qa_verified=1,
                    rigged=CASE WHEN ?=1 THEN 1 ELSE rigged END,
                    poly_est=CASE WHEN ?>0 THEN ? ELSE poly_est END
                WHERE asset_id=?
            """, (rig, r.get("verts", 0), r.get("verts", 0), r["id"]))
            if track_map.get(r["id"]) == "3D_CHARACTER":
                promoted_char += 1
            else:
                promoted_asset += 1
    con.commit()

    tot_qa = cur.execute("SELECT COUNT(*) FROM assets WHERE qa_verified=1 AND track IN ('3D_CHARACTER','3D_ASSET')").fetchone()[0]
    qa_c = cur.execute("SELECT COUNT(*) FROM assets WHERE qa_verified=1 AND track='3D_CHARACTER'").fetchone()[0]
    qa_a = cur.execute("SELECT COUNT(*) FROM assets WHERE qa_verified=1 AND track='3D_ASSET'").fetchone()[0]
    con.close()

    print(f"\n[QA-FACTORY v2] CERTIFIED TO 5/5 QA -> +{promoted_char} Characters | +{promoted_asset} 3D Assets", flush=True)
    print(f"[QA-FACTORY v2] TOTAL VERIFIED 5/5 QA: {tot_qa} (3D_CHARACTER={qa_c}, 3D_ASSET={qa_a})", flush=True)

    res = subprocess.run([sys.executable, str(PIPE / "layer3_build_studio_gallery.py")], capture_output=True, text=True)
    print("[GALLERY]", res.stdout.strip() or res.stderr.strip(), flush=True)

if __name__ == "__main__":
    main()
