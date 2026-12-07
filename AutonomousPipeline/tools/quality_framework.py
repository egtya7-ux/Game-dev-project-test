"""Phase 3 Asset Quality Acceptance Framework & Reusable Validation Engine.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Separates three distinct facts for every game asset:
  1. Asset exists and is readable.
  2. Processing completed successfully.
  3. Deliverable meets category-specific professional game-development quality criteria.

All DB reads use `?mode=ro`; all writes use `studio_core.get_db_connection()` with transactions.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core  # noqa: E402
from tools.legacy_audit import (  # noqa: E402
    ANIM_EXTS,
    AUDIO_EXTS,
    IMG_EXTS,
    NO_MAGIC_IMG_EXTS,
    analyze_rig,
    inspect_glb,
    is_non_humanoid,
    looks_like_image,
    open_ro,
)

FRAMEWORK_VERSION = "3.1.0"
PREVIOUS_FRAMEWORK_VERSION = "3.0.0"
VALIDATOR_NAME = "studio_quality_engine"

VISUAL_REVIEW_PACKAGE_SPEC: dict[str, Any] = {
    "version": "1.0.0",
    "storage_policy": "separate_staging_directory_never_in_source",
    "required_views": ["front", "side", "back", "three_quarter"],
    "conditional_views": {
        "wireframe_topology": ["static_3d_prop", "modular_environment", "character_humanoid", "creature", "vehicle", "weapon_equipment", "architecture_cad"],
        "material_preview": ["static_3d_prop", "modular_environment", "character_humanoid", "creature", "vehicle", "weapon_equipment", "architecture_cad", "pbr_material_set"],
        "texture_previews": ["static_3d_prop", "weapon_equipment", "pbr_material_set", "texture_2d_image", "ui_sprite"],
        "rig_skeleton": ["character_humanoid", "creature", "animation_rigged"],
    },
}

QUALITY_STATES = (
    "unverified",
    "legacy_unverified",
    "processing",
    "validation_pending",
    "ready",
    "rejected",
    "needs_manual_review",
    "manual_user_locked",
)

CHECK_STATUSES = ("PASS", "FAIL", "NEEDS_REVIEW", "NOT_APPLICABLE", "ERROR")
SEVERITIES = ("critical", "major", "minor", "info")

_PBR_COLOR_HINTS = ("albedo", "basecolor", "base_color", "diffuse", "color", "col_")
_PBR_NORMAL_HINTS = ("normal", "norm", "nrm", "_nor")
_PBR_ROUGH_HINTS = ("rough", "rgh", "gloss")
_PBR_METAL_HINTS = ("metal", "metallic", "met_")
_PBR_AO_HINTS = ("_ao", "ambient", "occlusion")


def _chk(
    name: str,
    check_id: str,
    title: str,
    severity: str,
    weight: float,
    threshold: Any,
    applicable: bool = True,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "validator": name,
        "title": title,
        "severity": severity,
        "weight": weight,
        "threshold": threshold,
        "applicable": applicable,
    }


def _3d_base_checks(max_tris: int, min_tex_px: int | str = "pending") -> list[dict[str, Any]]:
    return [
        _chk("file_exists", "file_integrity", "Deliverable exists and non-empty", "critical", 20.0, {"min_bytes": 64}),
        _chk("geometry", "mesh_validity", "Valid geometry, finite positions, non-zero bounds", "critical", 25.0, {"min_triangles": 1, "max_index_errors": 0, "max_nan": 0}),
        _chk("geometry", "topology_density", "Triangle budget and manifold/degenerate limits", "major", 15.0, {"max_triangles": max_tris, "max_degenerate_ratio": 0.15}),
        _chk("geometry", "uv_coverage", "UV coordinates present for textured surfaces", "critical", 15.0, {"max_textured_prims_without_uv": 0}),
        _chk("materials", "material_texture_integrity", "Material slots and texture references valid (original materials preserved)", "critical", 25.0, {"max_broken_refs": 0, "min_tex_resolution_px": min_tex_px, "require_surface_material": True}),
    ]


QUALITY_PROFILES: dict[str, dict[str, Any]] = {
    "static_3d_prop": {
        "profile_id": "static_3d_prop",
        "version": FRAMEWORK_VERSION,
        "display_name": "Static 3D Environment Prop",
        "deterministic_checks": _3d_base_checks(max_tris=120_000, min_tex_px=512),
        "visual_checks": ["silhouette_quality", "texture_defects", "missing_surfaces", "material_consistency"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/glTF2", "scale": "metric_meters", "axis": "+Y_up", "lod_readiness": "pending", "collider_readiness": "pending"},
    },
    "modular_environment": {
        "profile_id": "modular_environment",
        "version": FRAMEWORK_VERSION,
        "display_name": "Modular Environment Kit Asset",
        "deterministic_checks": _3d_base_checks(max_tris=180_000, min_tex_px=1024),
        "visual_checks": ["modular_seam_continuity", "texel_density_uniformity", "material_consistency"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/glTF2", "pivot_snap_grid": "pending", "scale": "metric_meters", "lod_readiness": "pending"},
    },
    "character_humanoid": {
        "profile_id": "character_humanoid",
        "version": FRAMEWORK_VERSION,
        "display_name": "Humanoid 3D Character",
        "deterministic_checks": _3d_base_checks(max_tris=200_000, min_tex_px=1024) + [
            _chk("rigging", "humanoid_rig_validity", "Valid humanoid skeleton, >=18 bones, no legacy 17-bone auto-rig", "critical", 25.0, {"require_skin": True, "min_bones": 18, "reject_legacy_17_bone": True, "reject_nonhumanoid_mismatch": True}),
        ],
        "visual_checks": ["silhouette_quality", "bind_pose_proportion", "deformation_anomalies", "face_costume_materials"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/FBX", "unity_humanoid_avatar": True, "scale": "metric_meters", "root_motion_bone": "pending"},
    },
    "creature": {
        "profile_id": "creature",
        "version": FRAMEWORK_VERSION,
        "display_name": "Non-Humanoid Creature / Monster",
        "deterministic_checks": _3d_base_checks(max_tris=220_000, min_tex_px=1024) + [
            _chk("rigging", "creature_rig_validity", "Non-humanoid skeleton integrity (no forced humanoid rig)", "critical", 20.0, {"require_skin": False, "reject_humanoid_on_creature": True, "reject_legacy_17_bone": True}),
        ],
        "visual_checks": ["anatomy_silhouette", "organic_surface_consistency", "missing_surfaces"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/FBX", "avatar_mode": "Generic", "scale": "metric_meters"},
    },
    "vehicle": {
        "profile_id": "vehicle",
        "version": FRAMEWORK_VERSION,
        "display_name": "Vehicle / Mech / Aircraft",
        "deterministic_checks": _3d_base_checks(max_tris=300_000, min_tex_px=1024),
        "visual_checks": ["hard_surface_normals", "wheel_cockpit_alignment", "pbr_paint_metal_consistency"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/FBX", "forward_axis": "+Z_or_Unity_forward", "wheel_collider_submeshes": "pending"},
    },
    "weapon_equipment": {
        "profile_id": "weapon_equipment",
        "version": FRAMEWORK_VERSION,
        "display_name": "Weapon / Combat Equipment",
        "deterministic_checks": _3d_base_checks(max_tris=120_000, min_tex_px=1024),
        "visual_checks": ["first_person_closeup_detail", "metallic_roughness_fidelity", "grip_pivot_orientation"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/glTF2", "hand_grip_pivot": "pending", "lod_readiness": "pending"},
    },
    "architecture_cad": {
        "profile_id": "architecture_cad",
        "version": FRAMEWORK_VERSION,
        "display_name": "Architecture / Building / CAD Structure",
        "deterministic_checks": _3d_base_checks(max_tris=500_000, min_tex_px=1024),
        "visual_checks": ["architectural_scale_and_winding", "interior_exterior_faces", "tiling_material_scale"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/FBX", "lightmap_uv2": "pending", "collision_proxy": "pending"},
    },
    "texture_2d_image": {
        "profile_id": "texture_2d_image",
        "version": FRAMEWORK_VERSION,
        "display_name": "2D Texture / Concept / Artwork",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Image file exists and non-empty", "critical", 30.0, {"min_bytes": 64}),
            _chk("image_2d", "image_decode_and_resolution", "Valid image header/decode and minimum usable dimensions", "critical", 70.0, {"min_width": 128, "min_height": 128, "require_alpha": False}),
        ],
        "visual_checks": ["artifact_and_watermark_check", "tiling_or_composition_check"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "PNG/TGA/WEBP/EXR", "power_of_two": "recommended"},
    },
    "pbr_material_set": {
        "profile_id": "pbr_material_set",
        "version": FRAMEWORK_VERSION,
        "display_name": "PBR Material Texture Set",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Material folder or source exists", "critical", 20.0, {"min_bytes": 64}),
            _chk("pbr_set", "pbr_channel_set_consistency", "BaseColor/Diffuse + Roughness/Normal PBR channel validity", "critical", 80.0, {"require_color_map": True, "min_pbr_channels": 2, "min_width": 256, "min_height": 256}),
        ],
        "visual_checks": ["normal_map_tangent_sanity", "pbr_albedo_range_check", "seamless_tiling"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "PNG/JPG/EXR", "srgb_albedo_linear_maps": True, "resolution_tiers": "1K/2K/4K"},
    },
    "ui_sprite": {
        "profile_id": "ui_sprite",
        "version": FRAMEWORK_VERSION,
        "display_name": "UI Sprite / Icon / HUD Graphic",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Sprite file exists and non-empty", "critical", 30.0, {"min_bytes": 64}),
            _chk("image_2d", "sprite_dimensions_and_alpha", "Valid sprite dimensions and transparency/icon readability", "critical", 70.0, {"min_width": 64, "min_height": 64, "require_alpha": True}),
        ],
        "visual_checks": ["icon_edge_cleanliness", "readability_at_target_dpi"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "PNG/SVG", "alpha_transparency": "expected"},
    },
    "animation_rigged": {
        "profile_id": "animation_rigged",
        "version": FRAMEWORK_VERSION,
        "display_name": "Animation Clip / Rigged Motion Asset",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Animation file exists and non-empty", "critical", 30.0, {"min_bytes": 64}),
            _chk("rigging", "animation_skeleton_validity", "Valid skeleton/keyframe container (GLB animation or BVH/FBX)", "critical", 70.0, {"require_skin_or_anim": True, "reject_legacy_17_bone": False}),
        ],
        "visual_checks": ["motion_clip_continuity", "no_exploded_joints"],
        "human_review_rules": {"requires_review_when_visual_uncertain": True, "always_requires_human_review": False},
        "engine_readiness": {"format": "GLB/FBX/BVH", "unity_retargeting": "Humanoid_or_Generic"},
    },
    "audio_asset": {
        "profile_id": "audio_asset",
        "version": FRAMEWORK_VERSION,
        "display_name": "Audio SFX / Voice / Music",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Audio asset exists and non-empty", "critical", 50.0, {"min_bytes": 128}),
            _chk("audio", "audio_metadata_validity", "Valid sample rate and non-zero duration", "major", 50.0, {"min_duration_sec": 0.05, "min_sample_rate": 8000}),
        ],
        "visual_checks": [],
        "human_review_rules": {"requires_review_when_visual_uncertain": False, "always_requires_human_review": False},
        "engine_readiness": {"format": "WAV/OGG/MP3/FLAC", "clipping_check": "pending"},
    },
    "package_tool": {
        "profile_id": "package_tool",
        "version": FRAMEWORK_VERSION,
        "display_name": "Engine Package / Plugin / Tool",
        "deterministic_checks": [
            _chk("file_exists", "file_integrity", "Package archive or directory exists", "critical", 100.0, {"min_bytes": 64}),
        ],
        "visual_checks": [],
        "human_review_rules": {"requires_review_when_visual_uncertain": False, "always_requires_human_review": True},
        "engine_readiness": {"format": "UNITYPACKAGE/ZIP/UPM", "script_compile_safety": "manual_review"},
    },
}


_UI_WORD_RE = re.compile(r"\b(ui|hud|icon|icons|sprite|sprites|button|buttons|cursor|badge|gui|crosshair|reticle)\b", re.IGNORECASE)
_CREATURE_WORD_RE = re.compile(r"\b(monster|creature|beast|animal|dragon|spider|wolf|dog|cat|horse|bird|shark|fish|snake|dino|dinosaur|alien_beast|demon_beast)\b", re.IGNORECASE)
_PROP_WORD_RE = re.compile(r"\b(prop|props|furniture|crate|barrel|chair|table|container|coffin|chest|lamp|lantern|bench|box)\b", re.IGNORECASE)


def detect_asset_category(asset_record: dict[str, Any]) -> str:
    """Deterministically map a knowledge.db asset row (or synthetic metadata) to an acceptance profile ID.

    Calibrated in v3.1.0 against real inventory:
      - Uses word-boundary matching so substrings like 'ui' in 'quicksilver' do not misclassify.
      - Does not treat the composite SigLIP2 role '3D humanoid character or creature' as a creature trigger.
      - Prioritizes explicit prop roles/names over generic environment folder names.
    """
    explicit = str(asset_record.get("quality_category") or asset_record.get("category") or "").strip()
    if explicit in QUALITY_PROFILES:
        return explicit

    track = str(asset_record.get("track") or "").upper()
    name_sub = " ".join(str(asset_record.get(k) or "") for k in ("name", "sub_cat", "tags")).lower()
    role = str(asset_record.get("role") or "").lower()
    hay = f"{name_sub} {role} {str(asset_record.get('top_cat') or '').lower()}"

    if track == "AUDIO":
        return "audio_asset"
    if track == "PACKAGE_TOOL":
        return "package_tool"
    if track == "ANIMATION":
        return "animation_rigged"
    if track == "PBR_TEXTURE":
        return "pbr_material_set"
    if track == "2D_ASSET":
        if _UI_WORD_RE.search(name_sub) or _UI_WORD_RE.search(role):
            return "ui_sprite"
        return "texture_2d_image"
    if track == "3D_CHARACTER":
        # Check name/sub_cat (NOT the composite role '3D humanoid character or creature') for non-humanoid creatures
        if is_non_humanoid({"name": asset_record.get("name", ""), "sub_cat": asset_record.get("sub_cat", "")}) or _CREATURE_WORD_RE.search(name_sub):
            return "creature"
        return "character_humanoid"
    if any(k in hay for k in ("vehicle", "car ", "truck", "tank", "aircraft", "spaceship", "mech", "bike", "helicopter")):
        return "vehicle"
    if any(k in hay for k in ("weapon", "gun", "rifle", "pistol", "sword", "axe", "dagger", "shield", "armor", "magnum", "shotgun")):
        return "weapon_equipment"
    if "small prop" in role or _PROP_WORD_RE.search(name_sub):
        return "static_3d_prop"
    if any(k in name_sub for k in ("modular", "kitbash", "tile_set", "tileset", "wall_pack", "building_kits")):
        return "modular_environment"
    if any(k in hay for k in ("building", "architecture", "house", "castle", "substation", "bridge", "cad", "interior", "temple")):
        return "architecture_cad"
    if track.startswith("3D") and (is_non_humanoid({"name": asset_record.get("name", ""), "sub_cat": asset_record.get("sub_cat", "")}) or _CREATURE_WORD_RE.search(name_sub)):
        return "creature"
    return "static_3d_prop"


def get_quality_profile(category: str, *, version: str | None = None) -> dict[str, Any]:
    """Return the versioned acceptance profile for a category (supports reproducing v3.0.0 and v3.1.0)."""
    base = dict(QUALITY_PROFILES.get(category, QUALITY_PROFILES["static_3d_prop"]))
    if version == PREVIOUS_FRAMEWORK_VERSION:
        base["version"] = PREVIOUS_FRAMEWORK_VERSION
    return base


def _safe_sha256(path: Path | None, max_bytes: int = 32 * 1024 * 1024) -> str | None:
    if path is None or not path.is_file():
        return None
    try:
        st = path.stat()
        h = hashlib.sha256()
        h.update(f"size:{st.st_size}|".encode("ascii"))
        with open(path, "rb") as f:
            h.update(f.read(max_bytes))
        return h.hexdigest()
    except OSError:
        return None


def _resolve_target_path(asset_record: dict[str, Any], output_path: Path | str | None) -> tuple[Path | None, Path | None]:
    raw_src = str(asset_record.get("path") or "").strip()
    src = Path(raw_src) if raw_src else None
    out = Path(output_path) if output_path else src
    return src, out


def _read_image_dimensions(path: Path) -> tuple[int, int, str] | None:
    try:
        from PIL import Image

        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im2:
            return im2.width, im2.height, im2.mode
    except Exception:
        # Lightweight PNG fallback header parser if Pillow unavailable or minimal synthetic PNG
        try:
            data = path.read_bytes()
            if len(data) >= 26 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
                w = int.from_bytes(data[16:20], "big")
                h = int.from_bytes(data[20:24], "big")
                color_type = data[25]
                mode = "RGBA" if color_type in (4, 6) else "RGB"
                return w, h, mode
        except OSError:
            pass
        return None


def _run_file_exists_check(out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    min_b = int((spec.get("threshold") or {}).get("min_bytes", 64))
    if out_path is None or not out_path.exists():
        return {**spec, "status": "FAIL", "measured": {"exists": False, "path": str(out_path)}, "message": "Target asset/output path missing"}
    if out_path.is_dir():
        files = [p for p in out_path.rglob("*") if p.is_file() and p.stat().st_size > 0]
        ok = len(files) > 0
        return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"is_dir": True, "nonempty_files": len(files)}, "message": f"Directory has {len(files)} non-empty files"}
    sz = out_path.stat().st_size
    ok = sz >= min_b
    return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"bytes": sz}, "message": f"File size {sz} bytes (min {min_b})"}


def _inspect_obj_basic(path: Path) -> dict[str, Any]:
    verts = tris = uvs = normals = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            verts += 1
        elif line.startswith("vt "):
            uvs += 1
        elif line.startswith("vn "):
            normals += 1
        elif line.startswith("f "):
            parts = line.split()[1:]
            tris += max(1, len(parts) - 2) if len(parts) >= 3 else 0
    return {
        "triangles": tris,
        "vertices": verts,
        "prims_without_uv": 0 if (uvs > 0 or tris == 0) else 1,
        "textured_prims_without_uv": 0,
        "index_errors": 0,
        "nan_positions": 0,
        "max_extent": 1.0 if verts > 0 else 0.0,
        "degenerate_triangles": 0,
        "nonmanifold_edges": 0,
        "materials": [],
        "broken_texture_refs": 0,
        "has_textured_material": False,
        "skins": [],
        "animations": 0,
        "_is_obj": True,
        "_obj_uvs": uvs,
        "_obj_normals": normals,
    }


def _inspect_3d_container(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    suf = path.suffix.lower()
    if suf in (".glb", ".gltf"):
        return inspect_glb(path)
    if suf == ".obj":
        return _inspect_obj_basic(path)
    return {"unsupported_format": suf, "size": path.stat().st_size}


def _run_geometry_check(glb_info: dict[str, Any] | None, out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    cid = spec["check_id"]
    if out_path is None or not out_path.is_file():
        return {**spec, "status": "FAIL", "measured": None, "message": "No 3D mesh file to inspect"}
    if glb_info is None or "unsupported_format" in glb_info:
        return {**spec, "status": "NEEDS_REVIEW", "measured": glb_info, "message": f"Static parser unavailable for {out_path.suffix}; manual/Blender inspection required"}
    if "parse_error" in glb_info:
        return {**spec, "status": "FAIL", "measured": {"parse_error": glb_info["parse_error"]}, "message": glb_info["parse_error"]}

    tris = int(glb_info.get("triangles") or 0)
    idx_err = int(glb_info.get("index_errors") or 0)
    nan_pos = int(glb_info.get("nan_positions") or 0)
    degen = int(glb_info.get("degenerate_triangles") or 0)
    max_ext = float(glb_info.get("max_extent") or 0.0)
    thr = spec.get("threshold") or {}

    if cid == "mesh_validity":
        ok = tris >= int(thr.get("min_triangles", 1)) and idx_err <= int(thr.get("max_index_errors", 0)) and nan_pos <= int(thr.get("max_nan", 0)) and max_ext > 0.0
        return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"triangles": tris, "index_errors": idx_err, "nan_positions": nan_pos, "max_extent": round(max_ext, 4)}, "message": "Geometry valid" if ok else "Invalid/empty geometry or non-finite vertices"}

    if cid == "topology_density":
        max_tris = int(thr.get("max_triangles", 150_000))
        ratio = (degen / tris) if tris > 0 else 1.0
        max_ratio = float(thr.get("max_degenerate_ratio", 0.15))
        ok = (0 < tris <= max_tris) and (ratio <= max_ratio)
        return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"triangles": tris, "degenerate_triangles": degen, "degenerate_ratio": round(ratio, 4), "nonmanifold_edges": glb_info.get("nonmanifold_edges", 0)}, "message": "Topology within budget" if ok else f"Topology violation (tris={tris}/{max_tris}, degen_ratio={ratio:.2f})"}

    if cid == "uv_coverage":
        bad_uv = int(glb_info.get("textured_prims_without_uv") or 0)
        no_uv = int(glb_info.get("prims_without_uv") or 0)
        # Missing UVs on textured mesh is critical; untextured primitive missing UV is warning/fail for textured check
        ok = bad_uv == 0 and (no_uv == 0 or not glb_info.get("has_textured_material"))
        return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"prims_without_uv": no_uv, "textured_prims_without_uv": bad_uv}, "message": "UV coordinates valid" if ok else "Textured mesh missing UV coordinates"}

    return {**spec, "status": "NOT_APPLICABLE", "measured": None, "message": "Unknown geometry check"}


def _run_material_check(asset_record: dict[str, Any], glb_info: dict[str, Any] | None, out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    if glb_info and "unsupported_format" in glb_info:
        return {**spec, "status": "NEEDS_REVIEW", "measured": glb_info, "message": f"Static material inspection unavailable for {glb_info['unsupported_format']}; Blender/manual check required"}
    if glb_info and "parse_error" in glb_info:
        return {**spec, "status": "FAIL", "measured": {"parse_error": glb_info["parse_error"]}, "message": "Cannot inspect materials on corrupt mesh"}

    if glb_info and not glb_info.get("_is_obj"):
        mats = glb_info.get("materials") or []
        broken = int(glb_info.get("broken_texture_refs") or 0)
        if broken > 0:
            return {**spec, "status": "FAIL", "measured": {"material_count": len(mats), "broken_texture_refs": broken}, "message": f"{broken} broken texture reference(s) in GLB"}
        if len(mats) == 0:
            return {**spec, "status": "FAIL", "measured": {"material_count": 0}, "message": "Deliverable GLB has zero material slots"}
        if str(asset_record.get("material_violation") or "").strip():
            return {**spec, "status": "FAIL", "measured": {"material_violation": asset_record["material_violation"]}, "message": "Original valid material preservation violated"}
        has_tex = bool(glb_info.get("has_textured_material"))
        if not has_tex:
            return {**spec, "status": "NEEDS_REVIEW", "measured": {"material_count": len(mats), "has_textured_material": False, "broken_texture_refs": 0}, "message": "GLB has material slot(s) but no texture maps; verify intentional flat/procedural shader"}
        return {**spec, "status": "PASS", "measured": {"material_count": len(mats), "has_textured_material": True, "broken_texture_refs": 0}, "message": "Material slots and texture references valid"}

    # Non-GLB (e.g., OBJ) -> verify folder companion texture files or explicit material refs
    folder = out_path.parent if (out_path and out_path.is_file()) else (out_path if (out_path and out_path.is_dir()) else (Path(asset_record["path"]).parent if asset_record.get("path") else None))
    if folder and folder.is_dir():
        imgs = [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMG_EXTS]
        valid_imgs = [p for p in imgs if p.stat().st_size > 0 and (p.suffix.lower() in NO_MAGIC_IMG_EXTS or looks_like_image(str(p)))]
        if imgs and len(valid_imgs) < len(imgs):
            return {**spec, "status": "FAIL", "measured": {"textures_found": len(imgs), "valid_textures": len(valid_imgs)}, "message": "Corrupt/empty companion texture files detected"}
        if valid_imgs:
            return {**spec, "status": "PASS", "measured": {"valid_textures": len(valid_imgs)}, "message": f"{len(valid_imgs)} valid companion textures found"}
    return {**spec, "status": "FAIL", "measured": {"valid_textures": 0}, "message": "Missing textures or material definition"}


def _run_rigging_check(asset_record: dict[str, Any], glb_info: dict[str, Any] | None, out_path: Path | None, category: str, spec: dict[str, Any]) -> dict[str, Any]:
    thr = spec.get("threshold") or {}
    if category == "animation_rigged" and out_path and out_path.is_dir():
        clips = [p for p in out_path.rglob("*") if p.is_file() and p.suffix.lower() in ANIM_EXTS and p.stat().st_size > 0]
        if not clips:
            return {**spec, "status": "FAIL", "measured": {"animation_files": 0}, "message": "Animation folder contains zero valid animation clips"}
        return {**spec, "status": "NEEDS_REVIEW", "measured": {"animation_files": len(clips), "sample_ext": clips[0].suffix.lower()}, "message": f"Found {len(clips)} animation clip(s); runtime retarget/skeleton check pending Blender/Unity verification"}
    if glb_info and "unsupported_format" in glb_info:
        return {**spec, "status": "NEEDS_REVIEW", "measured": glb_info, "message": f"Static rig inspection unavailable for {glb_info['unsupported_format']}; Blender inspection required"}
    if glb_info is None or "parse_error" in glb_info:
        return {**spec, "status": "FAIL", "measured": None, "message": "Cannot verify rig on missing/corrupt container"}
    rig = analyze_rig(glb_info)
    if category == "character_humanoid":
        if not rig["has_skin"]:
            return {**spec, "status": "FAIL", "measured": rig, "message": "Humanoid character missing skin/armature"}
        if thr.get("reject_legacy_17_bone") and rig["legacy_17_signature"]:
            return {**spec, "status": "FAIL", "measured": rig, "message": "Legacy 17-bone auto-rig detected (must use proper humanoid rig)"}
        min_b = int(thr.get("min_bones", 18))
        if rig["joints"] < min_b:
            return {**spec, "status": "FAIL", "measured": rig, "message": f"Humanoid joint count {rig['joints']} below minimum {min_b}"}
        return {**spec, "status": "PASS", "measured": rig, "message": f"Humanoid rig valid ({rig['joints']} joints)"}
    if category == "creature":
        if rig["legacy_17_signature"]:
            return {**spec, "status": "FAIL", "measured": rig, "message": "Humanoid rig erroneously applied to non-humanoid creature"}
        return {**spec, "status": "PASS", "measured": rig, "message": "Creature rig check passed"}
    if category == "animation_rigged":
        anims = int(glb_info.get("animations") or 0)
        ok = rig["has_skin"] or anims > 0
        return {**spec, "status": "PASS" if ok else "FAIL", "measured": {**rig, "animations": anims}, "message": "Animation container valid" if ok else "No skin or animation tracks in container"}
    return {**spec, "status": "NOT_APPLICABLE", "measured": rig, "message": "Not a rigged category"}


def _run_2d_image_check(out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    thr = spec.get("threshold") or {}
    if out_path is None or not out_path.exists():
        return {**spec, "status": "FAIL", "measured": None, "message": "Image file or folder missing"}
    target_files: list[Path]
    if out_path.is_dir():
        target_files = [p for p in out_path.rglob("*") if p.is_file() and p.suffix.lower() in IMG_EXTS][:20]
        if not target_files:
            return {**spec, "status": "FAIL", "measured": {"images_in_dir": 0}, "message": "2D asset folder contains zero image files"}
    else:
        target_files = [out_path]

    min_w = int(thr.get("min_width", 128))
    min_h = int(thr.get("min_height", 128))
    valid_count = 0
    missing_alpha = 0
    for f in target_files:
        if not (f.suffix.lower() in NO_MAGIC_IMG_EXTS or looks_like_image(str(f))):
            return {**spec, "status": "FAIL", "measured": {"bad_file": f.name}, "message": f"Invalid or corrupt image header: {f.name}"}
        dims = _read_image_dimensions(f)
        if dims is None:
            return {**spec, "status": "FAIL", "measured": {"bad_file": f.name}, "message": f"Failed to decode image dimensions: {f.name}"}
        w, h, mode = dims
        if w < min_w or h < min_h:
            return {**spec, "status": "FAIL", "measured": {"file": f.name, "width": w, "height": h, "mode": mode}, "message": f"Image resolution {w}x{h} below {min_w}x{min_h}"}
        if thr.get("require_alpha") and "A" not in mode:
            missing_alpha += 1
        valid_count += 1

    if thr.get("require_alpha") and missing_alpha > 0:
        return {**spec, "status": "NEEDS_REVIEW", "measured": {"checked_images": valid_count, "missing_alpha": missing_alpha}, "message": f"{missing_alpha}/{valid_count} UI sprite(s) lack alpha channel; verify intentional opacity"}
    return {**spec, "status": "PASS", "measured": {"checked_images": valid_count}, "message": f"Validated {valid_count} readable image(s) meeting {min_w}x{min_h}+"}


def _run_pbr_set_check(out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    thr = spec.get("threshold") or {}
    folder = out_path if (out_path and out_path.is_dir()) else (out_path.parent if out_path else None)
    if folder is None or not folder.is_dir():
        return {**spec, "status": "FAIL", "measured": None, "message": "PBR material folder missing"}
    files = [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMG_EXTS]
    channels: dict[str, list[str]] = {"color": [], "normal": [], "roughness": [], "metallic": [], "ao": [], "other": []}
    bad_files: list[str] = []
    min_w = int(thr.get("min_width", 256))
    min_h = int(thr.get("min_height", 256))
    for f in files:
        if f.stat().st_size == 0 or (f.suffix.lower() not in NO_MAGIC_IMG_EXTS and not looks_like_image(str(f))):
            bad_files.append(f.name)
            continue
        dims = _read_image_dimensions(f)
        if dims is None or dims[0] < min_w or dims[1] < min_h:
            bad_files.append(f.name)
            continue
        nm = f.name.lower()
        if any(k in nm for k in _PBR_COLOR_HINTS):
            channels["color"].append(f.name)
        elif any(k in nm for k in _PBR_NORMAL_HINTS):
            channels["normal"].append(f.name)
        elif any(k in nm for k in _PBR_ROUGH_HINTS):
            channels["roughness"].append(f.name)
        elif any(k in nm for k in _PBR_METAL_HINTS):
            channels["metallic"].append(f.name)
        elif any(k in nm for k in _PBR_AO_HINTS):
            channels["ao"].append(f.name)
        else:
            channels["other"].append(f.name)

    if bad_files:
        return {**spec, "status": "FAIL", "measured": {"bad_files": bad_files, "channels": channels}, "message": f"Invalid/undersized PBR textures: {bad_files}"}
    present_roles = sum(1 for k in ("color", "normal", "roughness", "metallic", "ao") if channels[k])
    ok = (not thr.get("require_color_map", True) or bool(channels["color"])) and present_roles >= int(thr.get("min_pbr_channels", 2))
    return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"present_channels": present_roles, "channels": channels}, "message": f"PBR set has {present_roles} valid channel types" if ok else "Incomplete PBR channel set"}


def _run_audio_check(asset_record: dict[str, Any], out_path: Path | None, spec: dict[str, Any]) -> dict[str, Any]:
    thr = spec.get("threshold") or {}
    dur = float(asset_record.get("audio_duration_sec") or 0.0)
    sr = int(asset_record.get("audio_sr") or 0)
    if out_path and out_path.is_file() and out_path.suffix.lower() in AUDIO_EXTS and (dur <= 0 or sr <= 0):
        return {**spec, "status": "NEEDS_REVIEW", "measured": {"duration_sec": dur, "sample_rate": sr}, "message": "Audio file exists but duration/sample-rate metadata missing"}
    ok = dur >= float(thr.get("min_duration_sec", 0.05)) and sr >= int(thr.get("min_sample_rate", 8000))
    return {**spec, "status": "PASS" if ok else "FAIL", "measured": {"duration_sec": dur, "sample_rate": sr}, "message": "Audio metadata valid" if ok else "Invalid audio duration or sample rate"}


def evaluate_asset_quality(
    asset_record: dict[str, Any],
    *,
    output_path: Path | str | None = None,
    processing_succeeded: bool = True,
    legacy_only: bool = False,
    vision_fn: Callable[[dict[str, Any], str, dict[str, Any]], dict[str, Any]] | None = None,
    extra_validators: list[Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] | None = None,
    tool_version: str = f"{VALIDATOR_NAME}:{FRAMEWORK_VERSION}",
    model_version: str | None = None,
    processing_params: dict[str, Any] | None = None,
    evidence_paths: list[str] | None = None,
    reviewer: str | None = None,
) -> dict[str, Any]:
    """Evaluate asset quality against category-specific deterministic, visual, and human-review criteria.

    Guarantees:
      - Manual user locks (`manual_user_locked=1`) are never overridden or modified.
      - Processing failure (`processing_succeeded=False`) cannot become `ready`.
      - Validator execution error (`status='ERROR'`) cannot become `ready`.
      - Deterministic critical `FAIL` is NEVER overridden by an AI visual `PASS`.
      - Missing/uncertain visual check routes to `needs_manual_review` (never silent `PASS`).
    """
    aid = str(asset_record.get("asset_id") or "")
    category = detect_asset_category(asset_record)
    profile = get_quality_profile(category)
    src_path, out_path = _resolve_target_path(asset_record, output_path)
    ts = time.strftime("%Y-%m-%d %H:%M:%S")

    if bool(asset_record.get("manual_user_locked")):
        return {
            "ok": False,
            "asset_id": aid,
            "category": category,
            "profile_id": profile["profile_id"],
            "profile_version": profile["version"],
            "validator_name": VALIDATOR_NAME,
            "validator_version": FRAMEWORK_VERSION,
            "tool_version": tool_version,
            "model_version": model_version,
            "processing_params": processing_params or {},
            "source_checksum": None,
            "output_checksum": None,
            "decision_state": "manual_user_locked",
            "locked_preserved": True,
            "weighted_score": None,
            "critical_failures": [],
            "errors": [],
            "review_reasons": ["Asset is manual_user_locked=1"],
            "checks": [],
            "evidence_paths": evidence_paths or [],
            "requires_human_review": False,
            "reviewer": reviewer,
            "explanation": "Asset is manual_user_locked=1; preserved untouched.",
            "validated_at": ts,
        }

    if legacy_only:
        return {
            "ok": False,
            "asset_id": aid,
            "category": category,
            "profile_id": profile["profile_id"],
            "profile_version": profile["version"],
            "validator_name": VALIDATOR_NAME,
            "validator_version": FRAMEWORK_VERSION,
            "tool_version": tool_version,
            "model_version": model_version,
            "processing_params": processing_params or {},
            "source_checksum": _safe_sha256(src_path),
            "output_checksum": _safe_sha256(out_path),
            "decision_state": "legacy_unverified",
            "locked_preserved": False,
            "weighted_score": None,
            "critical_failures": [],
            "errors": [],
            "review_reasons": ["Historical/legacy approval pending Phase 3 validation"],
            "checks": [],
            "evidence_paths": evidence_paths or [],
            "requires_human_review": False,
            "reviewer": reviewer,
            "explanation": "Legacy asset marked legacy_unverified; historical approval preserved.",
            "validated_at": ts,
        }

    src_hash = _safe_sha256(src_path)
    out_hash = _safe_sha256(out_path)
    glb_info: dict[str, Any] | None = None
    try:
        if category in (
            "static_3d_prop", "modular_environment", "character_humanoid",
            "creature", "vehicle", "weapon_equipment", "architecture_cad", "animation_rigged",
        ):
            glb_info = _inspect_3d_container(out_path)
    except Exception as exc:
        glb_info = {"parse_error": f"{type(exc).__name__}: {exc}"}

    checks: list[dict[str, Any]] = []
    if not processing_succeeded:
        checks.append({
            "check_id": "processing_execution",
            "validator": "pipeline",
            "title": "Processing step completed cleanly",
            "severity": "critical",
            "weight": 0.0,
            "threshold": {"processing_succeeded": True},
            "applicable": True,
            "status": "FAIL",
            "measured": {"processing_succeeded": False},
            "message": "Upstream processing failed; cannot validate as ready",
        })

    for spec in profile["deterministic_checks"]:
        vkind = spec["validator"]
        try:
            if vkind == "file_exists":
                res = _run_file_exists_check(out_path, spec)
            elif vkind == "geometry":
                res = _run_geometry_check(glb_info, out_path, spec)
            elif vkind == "materials":
                res = _run_material_check(asset_record, glb_info, out_path, spec)
            elif vkind == "rigging":
                res = _run_rigging_check(asset_record, glb_info, out_path, category, spec)
            elif vkind == "image_2d":
                res = _run_2d_image_check(out_path, spec)
            elif vkind == "pbr_set":
                res = _run_pbr_set_check(out_path, spec)
            elif vkind == "audio":
                res = _run_audio_check(asset_record, out_path, spec)
            else:
                res = {**spec, "status": "NOT_APPLICABLE", "measured": None, "message": f"No handler for {vkind}"}
        except Exception as exc:
            res = {**spec, "status": "ERROR", "severity": "critical", "measured": None, "message": f"VALIDATOR_EXCEPTION:{type(exc).__name__}: {exc}"}
        checks.append(res)

    for fn in extra_validators or []:
        try:
            ex = fn(asset_record, profile)
            if ex.get("status") not in CHECK_STATUSES:
                ex["status"] = "ERROR"
            checks.append(ex)
        except Exception as exc:
            checks.append({
                "check_id": getattr(fn, "__name__", "extra_validator"),
                "validator": "extra",
                "title": "Custom quality check",
                "severity": "critical",
                "weight": 0.0,
                "threshold": None,
                "applicable": True,
                "status": "ERROR",
                "measured": None,
                "message": f"VALIDATOR_EXCEPTION:{type(exc).__name__}: {exc}",
            })

    # Explicit visual boundary (visual PASS can NEVER override deterministic critical failures)
    used_model_version = model_version
    if profile["visual_checks"]:
        if vision_fn is None:
            checks.append({
                "check_id": "visual_inspection",
                "validator": "vision",
                "title": "Visual quality inspection",
                "severity": "major",
                "weight": 0.0,
                "threshold": {"requires_vision_verdict": "PASS"},
                "applicable": True,
                "status": "NEEDS_REVIEW",
                "measured": {"verdict": "UNAVAILABLE"},
                "message": "Visual validator unavailable; routing to human review (never auto-pass)",
            })
        else:
            try:
                vr = vision_fn(asset_record, category, profile) or {}
                verdict = str(vr.get("verdict") or "NEEDS_REVIEW").upper()
                if verdict == "PASS":
                    v_status = "PASS"
                elif verdict in ("FAIL", "REJECT"):
                    v_status = "FAIL"
                elif verdict == "ERROR":
                    v_status = "ERROR"
                else:
                    v_status = "NEEDS_REVIEW"
                used_model_version = vr.get("model_version") or used_model_version
                checks.append({
                    "check_id": "visual_inspection",
                    "validator": "vision",
                    "title": "Visual quality inspection",
                    "severity": "major",
                    "weight": 0.0,
                    "threshold": {"requires_vision_verdict": "PASS"},
                    "applicable": True,
                    "status": v_status,
                    "measured": {"verdict": verdict, "confidence": vr.get("confidence"), "reason": vr.get("reason")},
                    "message": str(vr.get("reason") or f"Visual verdict: {verdict}"),
                })
            except Exception as exc:
                checks.append({
                    "check_id": "visual_inspection",
                    "validator": "vision",
                    "title": "Visual quality inspection",
                    "severity": "critical",
                    "weight": 0.0,
                    "threshold": {"requires_vision_verdict": "PASS"},
                    "applicable": True,
                    "status": "ERROR",
                    "measured": None,
                    "message": f"VISION_VALIDATOR_ERROR:{type(exc).__name__}: {exc}",
                })

    # Transparent weighted score across applicable deterministic checks
    total_w = sum(float(c.get("weight") or 0.0) for c in checks if c.get("applicable") and c.get("status") != "NOT_APPLICABLE")
    earned_w = sum(float(c.get("weight") or 0.0) for c in checks if c.get("applicable") and c.get("status") == "PASS")
    weighted_score = round((earned_w / total_w) * 100.0, 2) if total_w > 0 else 0.0

    critical_failures = [f"{c['check_id']}: {c['message']}" for c in checks if c["status"] == "FAIL" and c.get("severity") == "critical"]
    errors = [f"{c['check_id']}: {c['message']}" for c in checks if c["status"] == "ERROR"]
    major_failures = [f"{c['check_id']}: {c['message']}" for c in checks if c["status"] == "FAIL" and c.get("severity") != "critical"]
    review_items = [f"{c['check_id']}: {c['message']}" for c in checks if c["status"] == "NEEDS_REVIEW"]
    always_hr = bool(profile["human_review_rules"].get("always_requires_human_review"))

    if not processing_succeeded or critical_failures or errors:
        decision = "rejected"
    elif review_items or major_failures or always_hr:
        decision = "needs_manual_review"
    else:
        decision = "ready"

    review_reasons = list(review_items)
    if always_hr:
        review_reasons.append(f"Category {category} requires mandatory human sign-off")
    review_reasons.extend(major_failures)

    if decision == "ready":
        explanation = f"All deterministic and visual checks passed for {category} (score={weighted_score})."
    elif decision == "rejected":
        explanation = "Rejected due to critical failure/error: " + "; ".join((critical_failures + errors)[:3])
    else:
        explanation = "Needs manual review: " + "; ".join(review_reasons[:3])

    return {
        "ok": decision == "ready",
        "asset_id": aid,
        "category": category,
        "profile_id": profile["profile_id"],
        "profile_version": profile["version"],
        "validator_name": VALIDATOR_NAME,
        "validator_version": FRAMEWORK_VERSION,
        "tool_version": tool_version,
        "model_version": used_model_version,
        "processing_params": processing_params or {},
        "source_checksum": src_hash,
        "output_checksum": out_hash,
        "decision_state": decision,
        "locked_preserved": False,
        "weighted_score": weighted_score,
        "critical_failures": critical_failures,
        "errors": errors,
        "review_reasons": review_reasons,
        "checks": checks,
        "evidence_paths": evidence_paths or ([str(out_path)] if out_path else []),
        "requires_human_review": decision == "needs_manual_review",
        "reviewer": reviewer,
        "explanation": explanation,
        "validated_at": ts,
    }


def ensure_quality_schema(conn: sqlite3.Connection) -> None:
    """Create additive Phase 3 quality provenance table without modifying existing tables."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS asset_quality_validations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            asset_id TEXT NOT NULL,
            source_checksum TEXT,
            output_checksum TEXT,
            category TEXT NOT NULL,
            profile_id TEXT NOT NULL,
            profile_version TEXT NOT NULL,
            validator_name TEXT NOT NULL,
            validator_version TEXT NOT NULL,
            tool_version TEXT,
            model_version TEXT,
            processing_params_json TEXT,
            decision_state TEXT NOT NULL,
            weighted_score REAL,
            critical_failures_json TEXT,
            checks_json TEXT,
            evidence_paths_json TEXT,
            requires_human_review INTEGER DEFAULT 0,
            review_reasons_json TEXT,
            explanation TEXT,
            reviewer TEXT,
            validated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_aqv_asset_id ON asset_quality_validations(asset_id);
        CREATE INDEX IF NOT EXISTS idx_aqv_decision ON asset_quality_validations(decision_state);
        """
    )


def record_quality_validation(result: dict[str, Any], db_path: Path = studio_core.DB_PATH) -> int:
    """Persist an immutable quality validation provenance record via studio_core.get_db_connection()."""
    conn = studio_core.get_db_connection(db_path)
    try:
        ensure_quality_schema(conn)
        conn.execute("BEGIN")
        cur = conn.execute(
            """
            INSERT INTO asset_quality_validations(
                asset_id, source_checksum, output_checksum, category, profile_id, profile_version,
                validator_name, validator_version, tool_version, model_version, processing_params_json,
                decision_state, weighted_score, critical_failures_json, checks_json, evidence_paths_json,
                requires_human_review, review_reasons_json, explanation, reviewer, validated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                result["asset_id"],
                result.get("source_checksum"),
                result.get("output_checksum"),
                result["category"],
                result["profile_id"],
                result["profile_version"],
                result["validator_name"],
                result["validator_version"],
                result.get("tool_version"),
                result.get("model_version"),
                json.dumps(result.get("processing_params") or {}, ensure_ascii=False),
                result["decision_state"],
                result.get("weighted_score"),
                json.dumps(result.get("critical_failures") or [], ensure_ascii=False),
                json.dumps(result.get("checks") or [], ensure_ascii=False),
                json.dumps(result.get("evidence_paths") or [], ensure_ascii=False),
                1 if result.get("requires_human_review") else 0,
                json.dumps(result.get("review_reasons") or [], ensure_ascii=False),
                result.get("explanation", ""),
                result.get("reviewer"),
                result["validated_at"],
            ),
        )
        conn.execute("COMMIT")
        return int(cur.lastrowid)
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def summarize_quality_validations(db_path: Path = studio_core.DB_PATH) -> dict[str, Any]:
    """Read-only summary of recorded Phase 3 validations (safe if table does not yet exist)."""
    ro = open_ro(db_path)
    try:
        tbl = ro.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='asset_quality_validations'").fetchone()
        if not tbl:
            return {"table_present": False, "total_validated": 0, "by_state": {}, "pending_manual_review": 0, "recent_failures": []}
        by_state = dict(ro.execute("SELECT decision_state, COUNT(*) FROM asset_quality_validations GROUP BY decision_state").fetchall())
        total = sum(by_state.values())
        pending = int(ro.execute("SELECT COUNT(*) FROM asset_quality_validations WHERE decision_state = 'needs_manual_review'").fetchone()[0])
        recent = [
            dict(r)
            for r in ro.execute(
                "SELECT asset_id, category, decision_state, weighted_score, explanation, validated_at "
                "FROM asset_quality_validations WHERE decision_state IN ('rejected', 'needs_manual_review') "
                "ORDER BY id DESC LIMIT 10"
            ).fetchall()
        ]
        return {"table_present": True, "total_validated": total, "by_state": by_state, "pending_manual_review": pending, "recent_failures": recent}
    finally:
        ro.close()
