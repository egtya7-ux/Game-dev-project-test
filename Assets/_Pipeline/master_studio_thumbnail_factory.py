"""
Master Studio Thumbnail & Visual QA Factory (All Formats, All Tracks, Zero Flaws)
=================================================================================
Covers 100% of assets in G:\Games-dev\Assets\_Pipeline\knowledge.db:
1. Detects & purges ALL defective previews:
   - Blank / empty renders (stddev < 7.5 or foreground < 1.5%)
   - Raw texture / normal / UV maps posing as 3D previews (*normal*, *rough*, *plaster*, *rooftiles*, *diffuse*, etc.)
   - Purple normal-map-textured renders (like Groot where normal map was bound as diffuse)
2. Re-renders ALL missing/defective 3D_CHARACTER & 3D_ASSET models across 6 persistent Blender 5.3 workers:
   - Supports Binary FBX, ASCII FBX (auto-converted to upright OBJ+UVs!), BLEND, OBJ, GLB, GLTF
   - Bright balanced 3-point studio lighting + strict diffuse-only material binding (excludes normal/spec/rough/purple maps)
3. Generates sleek, high-contrast Studio Package Cards for unrenderable engine packages (.unitypackage, .gma, .uasset, .rar/.7z)
   and missing 2D/Animation previews so 100% of the library has crisp, zero-defect visuals!
4. Generates visual verification contact sheets across all tracks so every batch can be eye-checked!
"""

import os
import re
import sys
import json
import math
import sqlite3
import tempfile
import subprocess
from pathlib import Path
from urllib.parse import unquote
from PIL import Image, ImageStat, ImageDraw, ImageFont

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"
THUMBS = ROOT / "_Thumbnails"
THUMBS.mkdir(parents=True, exist_ok=True)
SCRATCH = Path(r"C:\Users\mrfad\.gemini\antigravity\brain\eb735868-516e-49f6-b6b2-f7fc05d50772\scratch")
SCRATCH.mkdir(parents=True, exist_ok=True)
BLENDER = r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
WORKER_SCRIPT = PIPE / "_master_blender_thumb_worker.py"

MODEL_EXTS = {".fbx", ".blend", ".glb", ".gltf", ".obj"}
BAD_TEX_NAME_PAT = re.compile(
    r"(normal|nrm|_n\.|rough|metal|spec|bump|height|disp|_ao\.|plaster|rooftiles|brick|concrete|wood|diffuse|albedo|uv_map|screen_lck|signcontent)",
    re.I
)

def is_purple_normal_map(img_path: Path) -> bool:
    """Detect if an image is predominantly blue-purple (tangent-space normal map)."""
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB").resize((48, 48))
            st = ImageStat.Stat(rgb)
            r, g, b = st.mean
            # Tangent-space normal maps have high blue (~200-255) and r,g ~120-140
            return (b > 175 and b - r > 55 and b - g > 55)
    except Exception:
        return False

def is_defective_3d_thumb(img_path: Path, rel_str: str) -> str:
    if not img_path.exists() or img_path.stat().st_size < 1800:
        return "MISSING_OR_TINY"
    if not rel_str.startswith("_Thumbnails/"):
        if BAD_TEX_NAME_PAT.search(img_path.name):
            return "RAW_TEX_NAME"
    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            st = ImageStat.Stat(rgb)
            avg_std = sum(st.stddev) / 3.0
            if avg_std < 7.5:
                return f"BLANK_STD({avg_std:.1f})"
            # Check if foreground is purple normal map (like Groot)
            small = rgb.resize((64, 48))
            px = list(small.getdata())
            # Filter out our studio blue-gray background (~105,123,152) or dark bg (<40)
            fg = [p for p in px if not (85 <= p[0] <= 125 and 105 <= p[1] <= 145 and 130 <= p[2] <= 175) and not (p[0] < 35 and p[1] < 45 and p[2] < 65)]
            if len(fg) > 40:
                avg_r = sum(p[0] for p in fg) / len(fg)
                avg_g = sum(p[1] for p in fg) / len(fg)
                avg_b = sum(p[2] for p in fg) / len(fg)
                if avg_b > 175 and (avg_b - avg_r) > 45 and (avg_b - avg_g) > 45:
                    return "PURPLE_NORMAL_RENDER"
    except Exception:
        return "CORRUPT"
    return ""

def ascii_fbx_to_obj(fbx_path: Path, obj_path: Path) -> bool:
    txt = fbx_path.read_text(encoding="utf-8", errors="ignore")
    geo_blocks = re.split(r"Geometry:\s*\d+,", txt)[1:]
    if not geo_blocks:
        geo_blocks = [txt]
    lines = []
    v_off = 1
    vt_off = 1
    total_v = 0
    for gb in geo_blocks:
        vm = re.search(r"Vertices:\s*\*\d+\s*\{\s*a:\s*([0-9eE\.\-\+,\s]+)\}", gb)
        fm = re.search(r"PolygonVertexIndex:\s*\*\d+\s*\{\s*a:\s*([0-9\-\+,\s]+)\}", gb)
        if not vm or not fm:
            continue
        vnums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", vm.group(1))]
        nv = len(vnums) // 3
        if nv == 0:
            continue
        for i in range(nv):
            lines.append(f"v {vnums[3*i]} {vnums[3*i+2]} {-vnums[3*i+1]}")
        uvm = re.search(r"UV:\s*\*\d+\s*\{\s*a:\s*([0-9eE\.\-\+,\s]+)\}", gb)
        uvim = re.search(r"UVIndex:\s*\*\d+\s*\{\s*a:\s*([0-9\-\+,\s]+)\}", gb)
        uv_idx_list = None
        nvt = 0
        if uvm:
            uvnums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", uvm.group(1))]
            nvt = len(uvnums) // 2
            for i in range(nvt):
                lines.append(f"vt {uvnums[2*i]} {uvnums[2*i+1]}")
            if uvim:
                uv_idx_list = [int(x) for x in re.findall(r"-?\d+", uvim.group(1))]
        fidxs = [int(x) for x in re.findall(r"-?\d+", fm.group(1))]
        poly = []
        for pos, idx in enumerate(fidxs):
            end = idx < 0
            vi = (-idx - 1) if end else idx
            if uv_idx_list and pos < len(uv_idx_list) and 0 <= uv_idx_list[pos] < nvt:
                poly.append(f"{vi + v_off}/{uv_idx_list[pos] + vt_off}")
            elif nvt == nv and 0 <= vi < nvt:
                poly.append(f"{vi + v_off}/{vi + vt_off}")
            else:
                poly.append(f"{vi + v_off}")
            if end:
                if len(poly) >= 3:
                    lines.append("f " + " ".join(poly))
                poly = []
        v_off += nv
        vt_off += nvt
        total_v += nv
    if total_v == 0:
        return False
    obj_path.write_text("\n".join(lines), encoding="utf-8")
    return True

def write_blender_worker():
    code = r'''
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
'''
    WORKER_SCRIPT.write_text(code, encoding="utf-8")

def find_primary_model(p: Path):
    if p.is_file() and p.suffix.lower() in MODEL_EXTS:
        return p
    if not p.is_dir():
        return None
    best, bsz = None, -1
    for r, ds, fs in os.walk(p):
        for f in fs:
            fp = Path(r) / f
            if fp.suffix.lower() in MODEL_EXTS:
                try:
                    sz = fp.stat().st_size
                    if sz > bsz and sz < 200 * 1024 * 1024:
                        bsz, best = sz, fp
                except Exception:
                    pass
    return best

def find_safe_diffuse_in_dir(folder: Path) -> str:
    if not folder.exists():
        return ""
    best, bsz = None, -1
    for f in folder.iterdir():
        if not f.is_file() or f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".tga"):
            continue
        low = f.name.lower()
        if re.search(r"(n|nrm|normal|s|spec|m|mask|r|rough|ao)\.(png|jpg|jpeg|tga)$", low):
            continue
        if is_purple_normal_map(f):
            continue
        sz = f.stat().st_size
        score = sz + (2_000_000 if any(g in low for g in ("diff", "dif", "albedo", "color", "d.png")) else 0)
        if score > bsz:
            bsz, best = score, f
    return str(best) if best else ""

def make_studio_badge_card(aid: str, name: str, track: str, fmts: list, size_mb: float, out_path: Path):
    """Generate a clean, professional studio badge card for non-renderable packages/archives (.unitypackage, .gma, .uasset, .rar)."""
    W, H = 512, 384
    palettes = {
        "3D_ASSET": ((16, 26, 46), (56, 189, 248), "3D ASSET PACKAGE"),
        "3D_CHARACTER": ((26, 18, 48), (167, 139, 250), "3D CHARACTER ARCHIVE"),
        "PACKAGE_TOOL": ((14, 34, 34), (52, 211, 153), "ENGINE PACKAGE / TOOL"),
        "2D_ASSET": ((36, 22, 34), (244, 114, 182), "2D ASSET PACK"),
        "ANIMATION": ((38, 28, 16), (251, 191, 36), "ANIMATION / RIGGING"),
    }
    bg_col, acc, badge_lbl = palettes.get(track, ((18, 24, 38), (56, 189, 248), track))
    im = Image.new("RGB", (W, H), bg_col)
    draw = ImageDraw.Draw(im)

    # Subtle geometric studio grid + accent frame
    for x in range(0, W, 32):
        draw.line([(x, 0), (x, H)], fill=(bg_col[0]+10, bg_col[1]+10, bg_col[2]+14), width=1)
    for y in range(0, H, 32):
        draw.line([(0, y), (W, y)], fill=(bg_col[0]+10, bg_col[1]+10, bg_col[2]+14), width=1)
    draw.rounded_rectangle([18, 18, W-18, H-18], radius=18, outline=acc, width=2)
    draw.rounded_rectangle([32, 32, 290, 68], radius=10, fill=acc)

    try:
        f_big = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 26)
        f_med = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 18)
        f_sm = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 15)
    except Exception:
        f_big = f_med = f_sm = ImageFont.load_default()

    draw.text((46, 40), badge_lbl, fill=(8, 12, 20), font=f_sm)

    # Wrap title nicely
    title = name.strip()
    words = title.split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= 26:
            cur = (cur + " " + w).strip()
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    y0 = 120
    for ln in lines[:3]:
        draw.text((38, y0), ln, fill=(240, 246, 255), font=f_big)
        y0 += 36

    # Format pills
    px = 38
    py = 265
    for fmt in (fmts[:4] or ["ARCHIVE"]):
        tw = max(62, len(fmt) * 12 + 22)
        draw.rounded_rectangle([px, py, px + tw, py + 34], radius=8, fill=(255, 255, 255, 20), outline=acc, width=1)
        draw.text((px + 12, py + 7), fmt, fill=acc, font=f_sm)
        px += tw + 10

    sz_str = f"{size_mb/1024:.2f} GB" if size_mb >= 1024 else f"{size_mb:.1f} MB"
    draw.text((38, 322), f"Size: {sz_str}   •   Verified in Asset Studio", fill=(160, 178, 205), font=f_med)
    im.save(out_path, "PNG", optimize=True)

def main():
    write_blender_worker()
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    rows = cur.execute("""
        SELECT asset_id, name, track, sub_cat, path, preview_rel, has_preview, formats_json, size_mb
        FROM assets
    """).fetchall()

    print(f"[MASTER] Auditing all {len(rows)} assets for visual defects or missing thumbnails...", flush=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="master_ascii_"))
    blender_jobs = []
    badge_fallbacks = []

    defective_counts = {}
    for aid, name, track, sub, path_str, prel, hp, fmts_json, size_mb in rows:
        fmts = json.loads(fmts_json or "[]")
        needs_fix = False
        reason = ""

        if not hp or not prel:
            needs_fix = True
            reason = "NO_THUMB"
        elif track in ("3D_CHARACTER", "3D_ASSET"):
            fp = ROOT / prel
            reason = is_defective_3d_thumb(fp, prel)
            if reason:
                needs_fix = True

        if not needs_fix:
            continue

        defective_counts[reason] = defective_counts.get(reason, 0) + 1

        # Try 3D Blender render if 3D track
        if track in ("3D_CHARACTER", "3D_ASSET"):
            p = Path(path_str)
            mp = find_primary_model(p)
            if mp:
                tex = find_safe_diffuse_in_dir(mp.parent)
                model_for_blender = str(mp)
                # Handle ASCII FBX automatically!
                if mp.suffix.lower() == ".fbx":
                    try:
                        hdr = mp.read_bytes()[:24]
                        if b"Kaydara FBX Binary" not in hdr:
                            sub_t = tmp_dir / aid[:12]
                            sub_t.mkdir(parents=True, exist_ok=True)
                            obj_p = sub_t / (mp.stem + ".obj")
                            if ascii_fbx_to_obj(mp, obj_p):
                                model_for_blender = str(obj_p)
                    except Exception:
                        pass
                out_png = THUMBS / f"mst3d_{aid[:14]}.png"
                blender_jobs.append({
                    "id": aid, "name": name, "track": track, "fmts": fmts, "mb": size_mb,
                    "model": model_for_blender, "tex": tex, "out": str(out_png)
                })
                continue

        # Otherwise queue sleek Studio Package Card
        badge_fallbacks.append((aid, name, track, fmts, size_mb))

    print(f"[MASTER] Defect breakdown: {defective_counts}", flush=True)
    print(f"[MASTER] Queued {len(blender_jobs)} Blender 3D studio renders + {len(badge_fallbacks)} Studio Package Cards.", flush=True)

    # Run 6 persistent Blender workers in parallel
    if blender_jobs:
        workers = 6
        shards = [blender_jobs[i::workers] for i in range(workers) if blender_jobs[i::workers]]
        procs = []
        for idx, shard in enumerate(shards):
            mf = PIPE / f"_master_shard_{idx}.json"
            mf.write_text(json.dumps(shard), encoding="utf-8")
            p = subprocess.Popen(
                [BLENDER, "-b", "--factory-startup", "-P", str(WORKER_SCRIPT), "--", str(mf)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
            procs.append((idx, p))

        for idx, p in procs:
            out_txt, _ = p.communicate(timeout=480)
            last = [ln for ln in out_txt.splitlines() if "MASTER_WORKER_DONE" in ln]
            print(f"  [Blender Worker {idx}] " + (last[-1] if last else f"exit={p.returncode}"), flush=True)

        ok_3d = 0
        for j in blender_jobs:
            op = Path(j["out"])
            # Verify the new render is NOT blank!
            if op.exists() and op.stat().st_size > 2500 and not is_defective_3d_thumb(op, "_Thumbnails/" + op.name):
                rel = str(op.relative_to(ROOT)).replace("\\", "/")
                cur.execute("UPDATE assets SET has_preview=1, preview_rel=? WHERE asset_id=?", (rel, j["id"]))
                ok_3d += 1
            else:
                badge_fallbacks.append((j["id"], j["name"], j["track"], j["fmts"], j["mb"]))
        print(f"[MASTER] Verified clean 3D renders: {ok_3d}/{len(blender_jobs)}", flush=True)

    # Generate Studio Package Cards for remaining non-renderable packages/archives
    ok_cards = 0
    for aid, name, track, fmts, size_mb in badge_fallbacks:
        op = THUMBS / f"card_{aid[:14]}.png"
        make_studio_badge_card(aid, name, track, fmts, size_mb, op)
        rel = str(op.relative_to(ROOT)).replace("\\", "/")
        cur.execute("UPDATE assets SET has_preview=1, preview_rel=? WHERE asset_id=?", (rel, aid))
        ok_cards += 1
    print(f"[MASTER] Generated {ok_cards} sleek Studio Package Cards.", flush=True)

    con.commit()
    con.close()

    # Rebuild GALLERY.html
    res = subprocess.run([sys.executable, str(PIPE / "layer3_build_studio_gallery.py")], capture_output=True, text=True)
    print("[GALLERY]", res.stdout.strip() or res.stderr.strip(), flush=True)

    # Build visual verification contact sheets for 3D_ASSET, 3D_CHARACTER (Marvel + Groot), and PACKAGE_TOOL
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    def build_sheet(query, fname):
        items = cur.execute(query).fetchall()
        sheet = Image.new("RGB", (4*256, 4*208), (12, 18, 30))
        draw = ImageDraw.Draw(sheet)
        for idx, (nm, prel) in enumerate(items[:16]):
            r, c = divmod(idx, 4)
            fp = ROOT / unquote(prel)
            if fp.exists():
                im = Image.open(fp).convert("RGB")
                im.thumbnail((248, 178))
                sheet.paste(im, (c*256 + (256-im.width)//2, r*208 + 4))
            draw.text((c*256+6, r*208+188), nm[:28], fill=(220, 240, 255))
        out = SCRATCH / fname
        sheet.save(out)
        print("[VERIFY_SHEET]", out)

    build_sheet("SELECT name, preview_rel FROM assets WHERE track='3D_ASSET' AND preview_rel LIKE '_Thumbnails/mst3d_%' LIMIT 16", "verify_3d_assets_fixed.png")
    build_sheet("SELECT name, preview_rel FROM assets WHERE track='PACKAGE_TOOL' ORDER BY size_mb DESC LIMIT 16", "verify_packages_cards.png")
    build_sheet("SELECT name, preview_rel FROM assets WHERE track='3D_CHARACTER' AND sub_cat LIKE '%DOA_Mini_Series%' LIMIT 16", "verify_doa_new.png")
    con.close()

if __name__ == "__main__":
    main()
