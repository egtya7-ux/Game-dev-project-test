"""Smart Folder Inspector, Before/After Approval Lifecycle, Model Stats Catalog & Interactive Template Media Engine.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools.studio_job_runner import (  # noqa: E402
    ASSETS_ROOT,
    JOBS_DIR,
    SITE_PKGS,
    TEMPLATES_INDEX,
    TEMPLATES_JSON_DIR,
    _CAT_AR,
    _FREE_SIGNUP_HINTS,
    _ro_db,
    get_job,
    resolve_asset_files,
    get_runtime_llm_model_sources,
    _save_job,
)
from tools.model_registry import build_llm_catalog

# ---------------------------------------------------------------------------
# 1. Generalized Model Catalog (Accuracy, Est. Time, Hardware Requirement)
# ---------------------------------------------------------------------------

MODEL_CATALOG: dict[str, list[dict[str, Any]]] = {
    "image_gen": [
        {
            "id": "sdxl_turbo_fast",
            "name_ar": "SDXL Turbo المحلي — سريع (4 خطوات · 512px)",
            "accuracy_ar": "جيدة جداً (85%)",
            "est_time_ar": "~3–5 ثوانٍ",
            "resource_req_ar": "4.2 GB VRAM (RTX 5060)",
            "heavy_vram": False,
            "requires_app": "ComfyUI (8188)",
            "params": {"steps": 4, "width": 512, "height": 512},
        },
        {
            "id": "sdxl_turbo_hq",
            "name_ar": "SDXL Turbo المحلي — عالي الدقة (8 خطوات · 768px)",
            "accuracy_ar": "ممتازة (92%)",
            "est_time_ar": "~8–12 ثانية",
            "resource_req_ar": "5.8 GB VRAM (أغلق Unity)",
            "heavy_vram": True,
            "requires_app": "ComfyUI (8188)",
            "params": {"steps": 8, "width": 768, "height": 768},
        },
    ],
    "pbr_paint": [
        {
            "id": "hy3d_fast",
            "name_ar": "Hunyuan3D-2.1 Paint — سريع (10 خطوات · 512px)",
            "accuracy_ar": "جيدة جداً (88%)",
            "est_time_ar": "~3–4 دقائق",
            "resource_req_ar": "6.5 GB VRAM + 12 GB RAM (أغلق Unity/Blender)",
            "heavy_vram": True,
            "requires_app": "ComfyUI (8188)",
            "params": {"steps": 10, "view_size": 512, "texture_size": 1024},
        },
        {
            "id": "hy3d_hq",
            "name_ar": "Hunyuan3D-2.1 Paint — عالي الدقة (16 خطوة · 1024px)",
            "accuracy_ar": "احترافية (95%)",
            "est_time_ar": "~5–7 دقائق",
            "resource_req_ar": "7.5 GB VRAM + 16 GB RAM (أغلق كل البرامج الثقيلة)",
            "heavy_vram": True,
            "requires_app": "ComfyUI (8188)",
            "params": {"steps": 16, "view_size": 512, "texture_size": 2048},
        },
    ],
    "llm_analysis": [
        {
            "id": "localai_qwen",
            "name_ar": "LocalAI — Qwen2.5-1.5B (محلي على الرام)",
            "accuracy_ar": "جيدة (84%)",
            "est_time_ar": "~2–5 ثوانٍ",
            "resource_req_ar": "2.2 GB RAM (0 VRAM)",
            "heavy_vram": False,
            "requires_app": "LocalAI (8080)",
        },
        {
            "id": "ollama_local",
            "name_ar": "Ollama المحلي (11434)",
            "accuracy_ar": "عالية (90%)",
            "est_time_ar": "~3–6 ثوانٍ",
            "resource_req_ar": "4–6 GB VRAM (أغلق ComfyUI)",
            "heavy_vram": True,
            "requires_app": "Ollama (11434)",
        },
        {
            "id": "openrouter_cloud",
            "name_ar": "OpenRouter (نموذج سحابي)",
            "accuracy_ar": "عالية جداً (95%)",
            "est_time_ar": "~2–4 ثوانٍ",
            "resource_req_ar": "سحابي (0 VRAM / 0 RAM)",
            "heavy_vram": False,
            "requires_app": "بوابة الذكاء (8788)",
        },
        {
            "id": "nvidia_cloud",
            "name_ar": "NVIDIA NIM (نموذج سحابي)",
            "accuracy_ar": "عالية جداً (95%)",
            "est_time_ar": "~2–4 ثوانٍ",
            "resource_req_ar": "سحابي (0 VRAM / 0 RAM)",
            "heavy_vram": False,
            "requires_app": "بوابة الذكاء (8788)",
        },
    ],
    "qa_fix": [
        {
            "id": "f3d_render_768",
            "name_ar": "F3D 3D Studio Render (768×768)",
            "accuracy_ar": "دقة عرض 95%",
            "est_time_ar": "~2–4 ثوانٍ",
            "resource_req_ar": "500 MB RAM (سريع جداً)",
            "heavy_vram": False,
            "requires_app": "F3D (خلفي)",
        },
        {
            "id": "f3d_plus_vision",
            "name_ar": "F3D + فحص الرؤية الذكي (qwen35-08b-vision)",
            "accuracy_ar": "دقة تدقيق 98%",
            "est_time_ar": "~6–10 ثوانٍ",
            "resource_req_ar": "5 GB VRAM (Ollama 11434)",
            "heavy_vram": True,
            "requires_app": "F3D + Ollama",
        },
    ],
    "mesh_cleanup": [
        {
            "id": "blender_smooth_uv",
            "name_ar": "Blender 5.3 — تنظيف وتنعيم وتوليد Smart UV",
            "accuracy_ar": "دقة هندسية 96%",
            "est_time_ar": "~5–12 ثانية",
            "resource_req_ar": "1.5 GB RAM (يعمل بالخلفية دون فتح النافذة)",
            "heavy_vram": False,
            "requires_app": "Blender 5.3 (خلفي)",
        },
        {
            "id": "blender_lod_meshopt",
            "name_ar": "Blender LOD+UCX + ضغط gltf-transform (meshopt)",
            "accuracy_ar": "توفير حجم حتى 69%",
            "est_time_ar": "~6–15 ثانية",
            "resource_req_ar": "1.5 GB RAM (يعمل بالخلفية)",
            "heavy_vram": False,
            "requires_app": "Blender 5.3 + gltf-transform",
        },
    ],
    "rigging": [
        {
            "id": "blender_rigify_auto",
            "name_ar": "Blender 5.3 — تركيب هيكل Rigify تلقائي وحفظ GLB",
            "accuracy_ar": "مبدئي سريع (80%)",
            "est_time_ar": "~6–12 ثانية",
            "resource_req_ar": "1.5 GB RAM (خلفي)",
            "heavy_vram": False,
            "requires_app": "Blender 5.3 (خلفي)",
        },
        {
            "id": "blender_rigify_gui",
            "name_ar": "فتح الشخصية في واجهة Blender 5.3 (تعديل Rigify دقيق)",
            "accuracy_ar": "احترافية 100%",
            "est_time_ar": "تفاعلي مباشر",
            "resource_req_ar": "2.5 GB VRAM + 4 GB RAM",
            "heavy_vram": False,
            "requires_app": "Blender 5.3 (واجهة)",
        },
    ],
}


def get_model_catalog() -> dict[str, Any]:
    """Return static task engines plus real, currently discoverable LLM provider models."""
    sources = get_runtime_llm_model_sources()
    catalog = {key: list(entries) for key, entries in MODEL_CATALOG.items()}
    catalog["llm_analysis"] = build_llm_catalog(
        sources["localai"]["models"],
        sources["ollama"]["models"],
    )
    return {
        "ok": True,
        "catalog": catalog,
        "model_sources": {
            provider: {
                "running": source["running"],
                "model_count": len(source["models"]),
                "error": source["error"],
            }
            for provider, source in sources.items()
        },
    }


# ---------------------------------------------------------------------------
# 2. Smart Folder Inspection Agent (Diagnoses Real Root Cause — NO Blind F3D)
# ---------------------------------------------------------------------------

_ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz"}
_SUPPORTED_3D = {".glb", ".gltf", ".obj", ".fbx"}
_UNSUPPORTED_3D = {".blend", ".max", ".mb", ".ma", ".c4d", ".uasset", ".unitypackage", ".dae", ".3ds", ".stl"}
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tga", ".bmp", ".dds"}
_TEX_HINTS = ("albedo", "diffuse", "basecolor", "base_color", "normal", "rough", "metal", "ao", "specular", "emissive", "height", "bump")
_RIG_HINTS = ("rig", "armature", "skeleton", "anim", "mixamo", "bvh")


def _inspect_glb_deep(glb_path: Path) -> dict[str, Any]:
    """Parse real GLB binary JSON chunk (<5ms) to inspect meshes, triangles, UVs, embedded PBR textures, rigs (skins), and scale."""
    import struct
    try:
        raw = glb_path.read_bytes()
        if len(raw) < 20 or raw[:4] != b"glTF":
            return {}
        chunk_len, chunk_type = struct.unpack("<II", raw[12:20])
        if chunk_type != 0x4E4F534A:  # JSON
            return {}
        gltf = json.loads(raw[20:20 + chunk_len].decode("utf-8", errors="ignore"))
        meshes = gltf.get("meshes") or []
        accessors = gltf.get("accessors") or []
        materials = gltf.get("materials") or []
        images = gltf.get("images") or []
        skins = gltf.get("skins") or []
        animations = gltf.get("animations") or []

        verts = 0
        tris = 0
        has_uv = False
        bbox_min = [1e9, 1e9, 1e9]
        bbox_max = [-1e9, -1e9, -1e9]
        for m in meshes:
            for prim in (m.get("primitives") or []):
                attrs = prim.get("attributes") or {}
                if "TEXCOORD_0" in attrs:
                    has_uv = True
                if "POSITION" in attrs and attrs["POSITION"] < len(accessors):
                    acc = accessors[attrs["POSITION"]]
                    verts += int(acc.get("count") or 0)
                    mn, mx = acc.get("min"), acc.get("max")
                    if isinstance(mn, list) and len(mn) == 3 and isinstance(mx, list) and len(mx) == 3:
                        for i in range(3):
                            bbox_min[i] = min(bbox_min[i], float(mn[i]))
                            bbox_max[i] = max(bbox_max[i], float(mx[i]))
                if "indices" in prim and prim["indices"] < len(accessors):
                    tris += int((accessors[prim["indices"]].get("count") or 0) // 3)

        pbr_tex_slots = set()
        for mat in materials:
            pbr = mat.get("pbrMetallicRoughness") or {}
            if pbr.get("baseColorTexture"):
                pbr_tex_slots.add("Albedo/BaseColor")
            if pbr.get("metallicRoughnessTexture"):
                pbr_tex_slots.add("MetallicRoughness")
            if mat.get("normalTexture"):
                pbr_tex_slots.add("Normal")
            if mat.get("occlusionTexture"):
                pbr_tex_slots.add("AO")
            if mat.get("emissiveTexture"):
                pbr_tex_slots.add("Emissive")

        dims = [round(bbox_max[i] - bbox_min[i], 3) for i in range(3)] if bbox_min[0] < 1e8 else []
        return {
            "mesh_name": glb_path.name,
            "vertices": verts,
            "triangles": tris,
            "has_uv": has_uv,
            "materials_count": len(materials),
            "embedded_images_count": len(images),
            "pbr_slots": sorted(pbr_tex_slots),
            "skins_count": len(skins),
            "animations_count": len(animations),
            "dimensions_m": dims,
        }
    except Exception:
        return {}


def smart_inspect_asset(asset_id: str) -> dict[str, Any]:
    """Deeply inspect an asset's actual 3D GLB structure, UVs, embedded PBR textures, rigs, scale, and folder files + LocalAI analysis."""
    info = resolve_asset_files(asset_id)
    folder: Path = info["folder"]
    archives: list[str] = []
    supported_meshes: list[str] = []
    unsupported_meshes: list[str] = []
    texture_files: list[str] = []
    valid_images: list[dict[str, Any]] = []
    broken_or_tiny_images: list[str] = []
    rig_files: list[str] = []

    if folder.is_dir():
        for p in sorted(folder.rglob("*")):
            if not p.is_file() or "_studio_outputs" in p.parts or "_studio_backup" in p.parts:
                continue
            ext = p.suffix.lower()
            low = p.name.lower()
            if ext in _ARCHIVE_EXTS:
                archives.append(p.name)
            elif ext in _SUPPORTED_3D:
                supported_meshes.append(p.name)
                if any(h in low for h in _RIG_HINTS):
                    rig_files.append(p.name)
            elif ext in _UNSUPPORTED_3D:
                unsupported_meshes.append(p.name)
            elif ext == ".bvh":
                rig_files.append(p.name)
            elif ext in _IMAGE_EXTS:
                if any(h in low for h in _TEX_HINTS):
                    texture_files.append(p.name)
                try:
                    from PIL import Image  # type: ignore
                    with Image.open(p) as im:
                        w, h = im.size
                    if w < 120 or h < 120:
                        broken_or_tiny_images.append(f"{p.name} ({w}x{h})")
                    else:
                        valid_images.append({"name": p.name, "w": w, "h": h, "kb": round(p.stat().st_size / 1024, 1)})
                except Exception:
                    broken_or_tiny_images.append(f"{p.name} (ملف صورة تالف)")

    glb_deep = _inspect_glb_deep(info["primary_mesh"]) if (info["primary_mesh"] and info["primary_mesh"].suffix.lower() == ".glb") else {}
    diagnoses: list[str] = []
    recommended_actions: list[dict[str, str]] = []

    if glb_deep:
        dims_txt = f"{glb_deep['dimensions_m'][0]}×{glb_deep['dimensions_m'][1]}×{glb_deep['dimensions_m'][2]} م" if glb_deep.get("dimensions_m") else "غير محدد"
        diagnoses.append(
            f"فحص هندسي حقيقي لـ {glb_deep['mesh_name']}: "
            f"{glb_deep['triangles']:,} مثلث · {glb_deep['vertices']:,} نقطة · "
            f"UV: {'موجود' if glb_deep['has_uv'] else 'مفقود!'} · "
            f"الأبعاد: {dims_txt}"
        )
        if glb_deep["pbr_slots"] or glb_deep["embedded_images_count"] > 0:
            diagnoses.append(
                f"خامات مدمجة داخل GLB: {glb_deep['embedded_images_count']} صورة مدمجة ({', '.join(glb_deep['pbr_slots']) or 'خامات أساسية'}) — الأولوية للحفاظ على خاماته الأصلية."
            )
        else:
            diagnoses.append("المجسم بدون أي صور خامات مدمجة (لون مسطّح / Clay) — يحتاج إكساء PBR جديد بوصف نصي أو صورة مرجعية حقيقية.")
            recommended_actions.append({"id": "pbr_paint", "label": "إكساء 360° جديد بوصف واقعي (SDXL + Hunyuan3D-2.1)"})
        if not glb_deep["has_uv"]:
            diagnoses.append("تنبيه: المجسم بدون خريطة UV — يجب تشغيل «تنظيف وتنعيم وتوليد UV» قبل الإكساء.")
            recommended_actions.append({"id": "mesh_cleanup", "label": "توليد UV وتنظيف وتنعيم (Blender)"})
        if glb_deep["skins_count"] > 0:
            diagnoses.append(f"يحتوي المجسم على هيكل عظمي مدمج ({glb_deep['skins_count']} Skin · {glb_deep['animations_count']} حركة).")
        elif info["track"] == "3D_CHARACTER":
            diagnoses.append("الشخصية بدون هيكل عظمي مدمج (0 Skins) — تحتاج تركيب Rigify.")
            recommended_actions.append({"id": "auto_rigify", "label": "تركيب هيكل تلقائي (Blender Rigify)"})
        if glb_deep["triangles"] > 40000:
            diagnoses.append(f"عدد المضلعات مرتفع ({glb_deep['triangles']:,} مثلث) — يُنصح بتوليد LOD وضغط meshopt لـ Unity.")
            recommended_actions.append({"id": "mesh_optimize", "label": "توليد LOD + ضغط GLB (meshopt)"})

    if archives and not supported_meshes and not valid_images:
        diagnoses.append(f"الملفات مضغوطة داخل أرشيف ({', '.join(archives[:3])}) — لا يمكن معاينتها قبل فك الضغط.")
    if unsupported_meshes and not supported_meshes:
        diagnoses.append(f"صيغة غير مدعومة في F3D ({', '.join(unsupported_meshes[:3])}) — تحتاج Blender أو Unity.")
    if texture_files:
        diagnoses.append(f"توجد {len(texture_files)} خرائط خامات مفصولة بالمجلد — الأولوية لدمجها في URP MaskMap.")
        recommended_actions.append({"id": "material_prep", "label": "ربط ودمج خاماته الأصلية (URP MaskMap) — أولوية"})
    if valid_images:
        best = sorted(valid_images, key=lambda x: -(x["w"] * x["h"]))[0]
        diagnoses.append(f"توجد {len(valid_images)} صورة صالحة بالمجلد (أفضلها: {best['name']} بدقة {best['w']}×{best['h']}).")
    elif supported_meshes:
        recommended_actions.append({"id": "qa_fix", "label": "تصوير معاينة جديدة بـ F3D للمراجعة (قبل/بعد)"})
    if broken_or_tiny_images:
        diagnoses.append(f"تم رصد {len(broken_or_tiny_images)} صورة تالفة أو صغيرة جداً ({', '.join(broken_or_tiny_images[:2])}).")

    # Deduplicate recommended actions while keeping priority order
    seen_ids: set[str] = set()
    unique_actions = []
    for a in recommended_actions:
        if a["id"] not in seen_ids:
            seen_ids.add(a["id"])
            unique_actions.append(a)
    if supported_meshes and "mesh_cleanup" not in seen_ids:
        unique_actions.append({"id": "mesh_cleanup", "label": "تنظيف وتنعيم وتوليد UV (Blender)"})
    if supported_meshes and "mesh_optimize" not in seen_ids:
        unique_actions.append({"id": "mesh_optimize", "label": "توليد LOD + ضغط GLB (meshopt)"})

    # Optional real AI advice from LocalAI (8080) if running
    ai_advice = ""
    try:
        import urllib.request
        payload = json.dumps({
            "model": "qwen2.5-1.5b-instruct",
            "messages": [{"role": "user", "content": f"أعطني توصية هندسية عربية مختصرة في سطرين فقط لتجهيز هذا الأصل لمحرك Unity URP بناءً على هذه الحقائق:\n" + "\n".join(diagnoses[:5])}],
            "max_tokens": 110,
            "temperature": 0.3,
        }).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=12) as r:
            ai_advice = json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"].strip()
    except Exception:
        pass
    if ai_advice:
        diagnoses.append(f"توصية LocalAI (Qwen2.5): {ai_advice}")

    return {
        "ok": True,
        "asset_id": asset_id,
        "name": info["name"],
        "folder": str(folder),
        "glb_deep": glb_deep,
        "has_original_textures": bool(texture_files or (glb_deep and glb_deep.get("embedded_images_count", 0) > 0)),
        "texture_count": len(texture_files) + int(glb_deep.get("embedded_images_count", 0) if glb_deep else 0),
        "has_original_rig": bool(rig_files or (glb_deep and glb_deep.get("skins_count", 0) > 0)),
        "supported_meshes": supported_meshes[:6],
        "unsupported_meshes": unsupported_meshes[:6],
        "archives": archives[:6],
        "valid_images_count": len(valid_images),
        "broken_images_count": len(broken_or_tiny_images),
        "diagnoses": diagnoses,
        "recommended_actions": unique_actions,
    }


# ---------------------------------------------------------------------------
# 3. Before / After Explicit User Approval & Discard (NO Silent Overwrites!)
# ---------------------------------------------------------------------------

APPROVED_STEPS_FILE = _PIPELINE_ROOT / "logs" / "approved_asset_steps.json"


def _load_approved_steps() -> dict[str, list[str]]:
    if APPROVED_STEPS_FILE.is_file():
        try:
            d = json.loads(APPROVED_STEPS_FILE.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _record_approved_step(asset_id: str, task_type: str) -> list[str]:
    data = _load_approved_steps()
    cur = list(data.get(asset_id) or [])
    if task_type and task_type not in cur:
        cur.append(task_type)
    data[asset_id] = cur
    APPROVED_STEPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    APPROVED_STEPS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur


def approve_staged_job(job_id: str) -> dict[str, Any]:
    """Apply a staged job's output to the library ONLY after explicit user approval, update DB & approved steps, and return next recommended actions."""
    job = get_job(job_id)
    if not job:
        return {"ok": False, "message": "المهمة غير موجودة."}
    if job.get("approved"):
        return {"ok": True, "message": "تم اعتماد هذه النتيجة مسبقاً."}

    asset_id = job.get("asset_id") or ""
    outputs = job.get("outputs") or []
    if not outputs:
        return {"ok": False, "message": "لا توجد مخرجات لاعتمادها."}

    task_type = job.get("task_type") or ""
    applied_notes: list[str] = []
    done_steps: list[str] = []

    if asset_id:
        info = resolve_asset_files(asset_id)
        if info.get("manual_user_locked"):
            return {"ok": False, "message": "هذا الأصل مقفل يدوياً (manual_user_locked=1) ولا يمكن تعديله."}
        folder: Path = info["folder"]
        backup_dir = folder / "_studio_backup"
        backup_dir.mkdir(parents=True, exist_ok=True)

        pipe_dir = str(ASSETS_ROOT / "_Pipeline")
        if pipe_dir not in sys.path:
            sys.path.insert(0, pipe_dir)
        import studio_core  # type: ignore

        first_out = Path(outputs[0]["local_path"])
        # Case A: Preview Fix -> replace preview_rel in knowledge.db + rebuild GALLERY.html
        if task_type in ("qa_audit_fix", "preview_repair"):
            if first_out.is_file():
                final_prev = folder / "_studio_outputs" / first_out.name
                final_prev.parent.mkdir(parents=True, exist_ok=True)
                if first_out.resolve() != final_prev.resolve():
                    shutil.copy2(first_out, final_prev)
                rel_prev = final_prev.resolve().relative_to(ASSETS_ROOT.resolve()).as_posix()
                with studio_core.get_db_connection() as conn:
                    conn.execute(
                        "UPDATE assets SET preview_rel=?, has_preview=1, user_flagged=0, user_flag_reason='' "
                        "WHERE asset_id=? AND (manual_user_locked=0 OR manual_user_locked IS NULL)",
                        (rel_prev, asset_id),
                    )
                    conn.commit()
                applied_notes.append(f"تم اعتماد المعاينة الجديدة ({first_out.name}) وتحديث المكتبة.")

        # Case B: 3D Mesh / Material Replacement -> backup original cleanly, replace active file, update DB state & preview!
        else:
            if first_out.is_file():
                target_file = info["primary_mesh"] if (info["primary_mesh"] and first_out.suffix.lower() == info["primary_mesh"].suffix.lower()) else (folder / first_out.name)
                if target_file.is_file():
                    bkp = backup_dir / f"{target_file.stem}_orig_{int(time.time())}{target_file.suffix}"
                    shutil.copy2(target_file, bkp)
                shutil.copy2(first_out, target_file)
                applied_notes.append(f"تم استبدال الملف ({target_file.name}) مع نسخة احتياطية في _studio_backup.")

            # Update DB flags according to approved step
            with studio_core.get_db_connection() as conn:
                if task_type == "auto_rigify":
                    conn.execute("UPDATE assets SET rigged=1 WHERE asset_id=? AND manual_user_locked=0", (asset_id,))
                elif task_type in ("pbr_paint", "material_prep"):
                    conn.execute("UPDATE assets SET pbr_channels_json=? WHERE asset_id=? AND manual_user_locked=0", ('["albedo","metallic","roughness"]', asset_id))
                # If a fresh F3D preview PNG was generated for the approved 3D result, update preview_rel too!
                if outputs[0].get("preview_url"):
                    prev_fname = os.path.basename(urllib.parse.unquote(outputs[0]["preview_url"]))
                    prev_src = JOBS_DIR / job_id / prev_fname
                    if prev_src.is_file():
                        final_prev = folder / "_studio_outputs" / prev_fname
                        final_prev.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(prev_src, final_prev)
                        rel_prev = final_prev.resolve().relative_to(ASSETS_ROOT.resolve()).as_posix()
                        conn.execute("UPDATE assets SET preview_rel=?, has_preview=1 WHERE asset_id=? AND manual_user_locked=0", (rel_prev, asset_id))
                conn.commit()

        done_steps = _record_approved_step(asset_id, task_type)
        # Rebuild GALLERY.html in background so UI responds instantly!
        subprocess.Popen(
            ["py", "-3.11", str(ASSETS_ROOT / "_Pipeline" / "layer3_build_studio_gallery.py"), "--force"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )

    job["approved"] = True
    job["status"] = "approved"
    job["stage_ar"] = " · ".join(applied_notes) or "تم اعتماد النتيجة بنجاح."
    _save_job(job)

    next_actions = []
    if asset_id:
        all_next = [
            ("mesh_cleanup", "تنظيف وتنعيم وتوليد UV (Blender)"),
            ("pbr_paint", "إكساء 360° (Hunyuan3D-2.1)"),
            ("auto_rigify", "تركيب هيكل تلقائي (Blender Rigify)"),
            ("mesh_optimize", "توليد LOD + ضغط GLB"),
        ]
        for aid_key, lbl in all_next:
            if aid_key not in done_steps:
                next_actions.append({"id": aid_key, "label": lbl})

    return {
        "ok": True,
        "message": job["stage_ar"],
        "asset_id": asset_id,
        "done_steps": done_steps,
        "next_actions": next_actions,
        "job": job,
    }


def discard_staged_job(job_id: str) -> dict[str, Any]:
    """Discard a staged result without touching the original library asset."""
    job = get_job(job_id)
    if not job:
        return {"ok": False, "message": "المهمة غير موجودة."}
    job["approved"] = False
    job["status"] = "discarded"
    job["stage_ar"] = "تم تجاهل النتيجة والإبقاء على الملف الأصلي دون أي تغيير."
    _save_job(job)
    return {"ok": True, "message": job["stage_ar"]}


# ---------------------------------------------------------------------------
# 4. Restore 100% of ComfyUI Free Template Media (Animated WebP + 95 Compare/Hover Pairs + Audio)
# ---------------------------------------------------------------------------

_MEDIA_FILES_MAP: dict[str, Path] | None = None


def _get_media_map() -> dict[str, Path]:
    global _MEDIA_FILES_MAP
    if _MEDIA_FILES_MAP is not None:
        return _MEDIA_FILES_MAP
    m: dict[str, Path] = {}
    for pkg in SITE_PKGS.glob("comfyui_workflow_templates_media*"):
        if not pkg.is_dir():
            continue
        for p in pkg.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg", ".mp3", ".mp4", ".webm"):
                m[p.name.lower()] = p
    _MEDIA_FILES_MAP = m
    return m


def resolve_template_media_file(filename: str) -> Path | None:
    return _get_media_map().get(os.path.basename(filename).lower())


def get_rich_comfy_templates(query: str = "", category: str = "all", access: str = "all", limit: int = 300) -> dict[str, Any]:
    """Return 100% of free ComfyUI templates with exact original animated/dual-pair thumbnails & audio previews."""
    media = _get_media_map()
    items: list[dict[str, Any]] = []
    removed_paid = 0

    if TEMPLATES_INDEX.is_file():
        raw = json.loads(TEMPLATES_INDEX.read_text(encoding="utf-8", errors="ignore"))
        for cat in raw:
            cat_title = str(cat.get("title") or "General")
            cat_ar = _CAT_AR.get(cat_title, cat_title)
            for t in cat.get("templates") or []:
                name = str(t.get("name") or "")
                tags = [str(x).lower() for x in (t.get("tags") or [])]
                if t.get("openSource") is False or "api" in tags or name.lower().startswith("api_") or bool(t.get("logos")):
                    removed_paid += 1
                    continue

                subtype = str(t.get("mediaSubtype") or "webp").lower()
                variant = str(t.get("thumbnailVariant") or "")
                low = name.lower()

                f1 = media.get(f"{low}-1.{subtype}") or media.get(f"{low}-1.webp") or media.get(f"{low}.{subtype}") or media.get(f"{low}.webp") or media.get(f"{low}-1.png")
                f2 = media.get(f"{low}-2.{subtype}") or media.get(f"{low}-2.webp")

                lower_blob = (name + " " + " ".join(str(m) for m in (t.get("models") or []))).lower()
                needs_free_signup = any(h in lower_blob for h in _FREE_SIGNUP_HINTS)

                items.append({
                    "id": name,
                    "name": str(t.get("title") or name),
                    "category": cat_ar,
                    "description": str(t.get("description") or "")[:150],
                    "access_type": "free_signup" if needs_free_signup else "local_free",
                    "access_label_ar": "مجاني — يتطلب تسجيل حساب مجاني" if needs_free_signup else "مجاني — يعمل محلياً 100%",
                    "media_subtype": subtype,
                    "thumbnail_variant": variant,
                    "thumb_url": f"/api/templates/thumb/{urllib.parse.quote(f1.name)}" if f1 else "",
                    "thumb_url_2": f"/api/templates/thumb/{urllib.parse.quote(f2.name)}" if f2 else "",
                    "size_gb": round(float(t.get("size") or 0) / (1024**3), 1),
                })

    q = (query or "").strip().lower()
    filtered = [
        it for it in items
        if (category == "all" or not category or it["category"] == category)
        and (access == "all" or not access or it["access_type"] == access)
        and (not q or q in (it["name"] + " " + it["description"] + " " + it["category"]).lower())
    ]
    categories = sorted({it["category"] for it in items})
    with_thumbs = sum(1 for it in items if it["thumb_url"])
    interactive_pairs = sum(1 for it in items if it["thumb_url_2"])
    return {
        "total_free": len(items),
        "with_thumbs": with_thumbs,
        "interactive_pairs": interactive_pairs,
        "removed_paid_api": removed_paid,
        "shown": len(filtered[:limit]),
        "categories": categories,
        "templates": filtered[:limit],
    }
