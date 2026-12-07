"""Phase 4 Legacy Asset Requalification Architecture & Controlled Pilot Planner.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Read-only by default:
  - Evaluates legacy assets without modifying production `knowledge.db` rows or original source files.
  - Preserves historical approvals (`prev_score`, `prev_qa_verified`, `prev_vision_qa_status`, `prev_relink_status`).
  - Maps defects strictly to verified tools (never advertises unverified/missing tools as ready).
  - Generates an auditable 10-20 asset pilot proposal without executing it.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
ASSETS_ROOT = PIPE_DIR.parent
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core  # noqa: E402
from tools.legacy_audit import expected_glb_path, open_ro, resolve_asset_path  # noqa: E402
from tools.quality_framework import FRAMEWORK_VERSION, _safe_sha256, detect_asset_category, evaluate_asset_quality  # noqa: E402

PILOT_STAGING_ROOT = PIPE_DIR / "pilot_staging"
_UNSUPPORTED_3D_EXTS = {".max", ".c4d", ".mb", ".ma", ".zpr", ".ztl", ".gma"}
_CONVERTIBLE_3D_EXTS = {".fbx", ".blend", ".obj", ".dae", ".stl", ".ply", ".3ds", ".xps", ".pmx"}


def classify_source_state(src_path: Path, *, has_deliverable_glb: bool, track: str) -> dict[str, Any]:
    """Distinguish missing source from unsupported format, missing deliverable, or naming mismatch."""
    if not src_path.exists():
        return {"state": "no_source_asset", "formats": [], "requires_conversion": False}
    exts: dict[str, int] = {}
    if src_path.is_dir():
        for p in src_path.rglob("*"):
            if p.is_file():
                e = ".xps" if p.name.lower().endswith(".mesh.ascii") else p.suffix.lower()
                exts[e] = exts.get(e, 0) + 1
    else:
        exts[src_path.suffix.lower()] = 1
    ext_set = set(exts.keys())

    if track not in ("3D_ASSET", "3D_CHARACTER"):
        return {"state": "source_exists_native_container", "formats": sorted(ext_set), "requires_conversion": False}
    if has_deliverable_glb:
        return {"state": "source_exists_with_deliverable", "formats": sorted(ext_set), "requires_conversion": False}
    if ".glb" in ext_set or ".gltf" in ext_set:
        return {"state": "source_exists_deliverable_naming_mismatch", "formats": sorted(ext_set), "requires_conversion": False}
    if ext_set & _CONVERTIBLE_3D_EXTS:
        return {"state": "source_exists_requires_conversion", "formats": sorted(ext_set), "requires_conversion": True}
    if ext_set & _UNSUPPORTED_3D_EXTS:
        return {"state": "source_exists_unsupported_format", "formats": sorted(ext_set), "requires_conversion": False}
    return {"state": "source_exists_needs_manual_review", "formats": sorted(ext_set), "requires_conversion": False}


def _directory_or_file_checksum(path: Path) -> str | None:
    if not path.exists():
        return None
    if path.is_file():
        return _safe_sha256(path)
    import hashlib
    h = hashlib.sha256()
    files = sorted([p for p in path.rglob("*") if p.is_file()])[:50]
    for f in files:
        try:
            st = f.stat()
            h.update(f"{f.relative_to(path)}|{st.st_size}|{int(st.st_mtime)}\n".encode("utf-8", errors="replace"))
        except OSError:
            continue
    return h.hexdigest()

REPAIR_ROUTES: dict[str, dict[str, Any]] = {
    "missing_textures": {
        "route_id": "texture_recovery_or_hy3d_paint",
        "primary_tools": ["pbr_material_planner", "blender_53_factory", "hunyuan3d_paint"],
        "tool_readiness": "verified",
        "gpu_required": True,
        "vram_gb_est": 7.5,
        "preserves_source": True,
        "action": "Relink original folder textures via find_missing_files first; if genuinely untextured, stage Hunyuan3D-2.1 Paint to separate *_hy3d_painted.glb",
    },
    "invalid_uvs": {
        "route_id": "xatlas_uv_reparametrization",
        "primary_tools": ["mesh_optimizer_xatlas", "blender_53_factory"],
        "tool_readiness": "verified",
        "gpu_required": False,
        "vram_gb_est": 0.0,
        "preserves_source": True,
        "action": "Reparametrize UVs via CPU xatlas into separate *_xatlas_opt.glb and re-validate",
    },
    "excessive_geometry": {
        "route_id": "validated_lod_optimization",
        "primary_tools": ["mesh_optimizer_xatlas", "blender_53_factory"],
        "tool_readiness": "verified",
        "gpu_required": False,
        "vram_gb_est": 0.0,
        "preserves_source": True,
        "action": "Generate separate validated LOD deliverable preserving silhouette, UVs, and material slots",
    },
    "invalid_humanoid_rig": {
        "route_id": "humanoid_rig_recovery_or_manual",
        "primary_tools": ["unirig_and_blender_rig_addons"],
        "tool_readiness": "installed_unverified",
        "gpu_required": True,
        "vram_gb_est": 6.0,
        "preserves_source": True,
        "action": "Verify original source rig in Blender 5.3 first; if missing or legacy 17-bone, hold for verified UniRig/Blender humanoid rigging or manual rig",
    },
    "broken_pbr_channels": {
        "route_id": "pbr_channel_relink_and_repair",
        "primary_tools": ["pbr_material_planner", "blender_53_factory"],
        "tool_readiness": "verified",
        "gpu_required": True,
        "vram_gb_est": 4.0,
        "preserves_source": True,
        "action": "Re-verify texture headers/resolutions and re-export GLB with intact sRGB Albedo + Non-Color Normal/Roughness/Metallic",
    },
    "visual_defects": {
        "route_id": "visual_review_package_and_human_qa",
        "primary_tools": ["blender_53_factory"],
        "tool_readiness": "verified",
        "gpu_required": True,
        "vram_gb_est": 4.0,
        "preserves_source": True,
        "action": "Generate separate multi-view AgX review package (front/side/back/3-quarter/wireframe) for human sign-off or runtime-verified Vision QA",
    },
    "unknown_or_unsupported_format": {
        "route_id": "classification_and_format_review",
        "primary_tools": ["blender_53_factory"],
        "tool_readiness": "verified",
        "gpu_required": False,
        "vram_gb_est": 0.0,
        "preserves_source": True,
        "action": "Inspect source container (.blend/.fbx/XPS/PMX) in isolated staging and confirm category before processing",
    },
}

_CATEGORY_USEFULNESS_WEIGHT: dict[str, int] = {
    "character_humanoid": 30,
    "weapon_equipment": 28,
    "static_3d_prop": 26,
    "modular_environment": 26,
    "pbr_material_set": 24,
    "vehicle": 22,
    "architecture_cad": 20,
    "creature": 18,
    "ui_sprite": 16,
    "texture_2d_image": 14,
    "animation_rigged": 14,
    "audio_asset": 10,
    "package_tool": 8,
}


def _classify_failure_route(qres: dict[str, Any]) -> dict[str, Any]:
    crits = " ".join(qres.get("critical_failures") or []).lower()
    revs = " ".join(qres.get("review_reasons") or []).lower()
    if "humanoid_rig" in crits or "creature_rig" in crits or "animation_skeleton" in crits:
        return REPAIR_ROUTES["invalid_humanoid_rig"]
    if "uv_coverage" in crits:
        return REPAIR_ROUTES["invalid_uvs"]
    if "material_texture_integrity" in crits or "no texture maps" in revs:
        return REPAIR_ROUTES["missing_textures"]
    if "pbr_channel" in crits or "image_decode" in crits or "sprite_dimensions" in crits:
        return REPAIR_ROUTES["broken_pbr_channels"]
    if "topology_density" in crits or "topology_density" in revs:
        return REPAIR_ROUTES["excessive_geometry"]
    if "unsupported_format" in revs or "mesh_validity" in crits:
        return REPAIR_ROUTES["unknown_or_unsupported_format"]
    return REPAIR_ROUTES["visual_defects"]


def compute_requalification_priority(asset_record: dict[str, Any], qres: dict[str, Any], route: dict[str, Any]) -> tuple[int, str]:
    """Explainable prioritization combining usefulness, defect severity, legacy discrepancy, and tool readiness."""
    score = _CATEGORY_USEFULNESS_WEIGHT.get(qres["category"], 15)
    prev_qa = bool(asset_record.get("qa_verified"))
    state = qres["decision_state"]

    if state == "rejected" and prev_qa:
        score += 35  # high-risk false legacy approval!
    elif state == "rejected":
        score += 20
    elif state == "needs_manual_review" and prev_qa:
        score += 15
    elif state == "ready":
        score += 0

    if route["tool_readiness"] == "verified":
        score += 15  # immediately actionable with verified tools
    else:
        score += 5  # blocked on tool verification

    if score >= 75:
        return score, "P1_CRITICAL"
    if score >= 55:
        return score, "P2_HIGH"
    if score >= 35:
        return score, "P3_MEDIUM"
    return score, "P4_LOW"


def build_requalification_record(
    asset_record: dict[str, Any],
    *,
    output_path: Path | None = None,
    vision_fn: Any = None,
) -> dict[str, Any]:
    """Evaluate a legacy asset read-only and produce a provenance-preserving requalification record."""
    qres = evaluate_asset_quality(asset_record, output_path=output_path, processing_succeeded=True, vision_fn=vision_fn)
    prev_qa = bool(asset_record.get("qa_verified"))
    prev_score = int(asset_record.get("score") or 0)
    state = qres["decision_state"]

    if state == "manual_user_locked":
        delta = "LOCKED_PRESERVED"
    elif prev_qa and state == "ready":
        delta = "CONFIRMED_READY"
    elif prev_qa and state == "needs_manual_review":
        delta = "DOWNGRADED_TO_REVIEW"
    elif prev_qa and state == "rejected":
        delta = "DOWNGRADED_TO_REJECTED"
    elif not prev_qa and state == "ready":
        delta = "NEWLY_VERIFIED_READY"
    else:
        delta = f"UNCHANGED_{state.upper()}"

    route = _classify_failure_route(qres)
    p_score, p_band = compute_requalification_priority(asset_record, qres, route)

    return {
        "asset_id": asset_record.get("asset_id"),
        "name": asset_record.get("name"),
        "track": asset_record.get("track"),
        "category": qres["category"],
        "previous_classification": {
            "score": prev_score,
            "qa_verified": prev_qa,
            "vision_qa_status": asset_record.get("vision_qa_status"),
            "relink_status": asset_record.get("relink_status"),
        },
        "new_profile_version": qres["profile_version"],
        "new_decision_state": state,
        "weighted_score": qres["weighted_score"],
        "decision_delta": delta,
        "critical_failures": qres["critical_failures"],
        "review_reasons": qres["review_reasons"],
        "priority_score": p_score,
        "priority_band": p_band,
        "repair_route": route,
        "source_checksum": qres["source_checksum"],
        "output_checksum": qres["output_checksum"],
        "requires_human_review": qres["requires_human_review"] or state == "rejected",
        "evaluated_at": qres["validated_at"],
    }


def _resolve_read_only_target(row: dict[str, Any], assets_root: Path = ASSETS_ROOT) -> tuple[Path, Path]:
    src = resolve_asset_path(str(row.get("path") or ""), assets_root)
    out = src
    if row.get("track") in ("3D_ASSET", "3D_CHARACTER"):
        cand = expected_glb_path(src)
        if cand.is_file():
            out = cand
        elif src.is_dir():
            glbs = sorted(src.glob("*_game_ready.glb"))
            if glbs:
                out = glbs[0]
    return src, out


def generate_pilot_proposal(
    db_path: Path = studio_core.DB_PATH,
    *,
    assets_root: Path = ASSETS_ROOT,
) -> dict[str, Any]:
    """Generate a read-only 16-asset diverse pilot proposal (never modifies DB or executes GPU work)."""
    ro = open_ro(db_path)
    try:
        rows = [dict(r) for r in ro.execute("SELECT * FROM assets WHERE COALESCE(manual_user_locked, 0) = 0").fetchall()]
    finally:
        ro.close()

    by_cat: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_cat.setdefault(detect_asset_category(r), []).append(r)

    quotas = [
        ("static_3d_prop", 2),
        ("modular_environment", 1),
        ("character_humanoid", 2),
        ("creature", 1),
        ("vehicle", 1),
        ("weapon_equipment", 2),
        ("architecture_cad", 1),
        ("texture_2d_image", 1),
        ("pbr_material_set", 1),
        ("ui_sprite", 1),
        ("animation_rigged", 1),
        ("audio_asset", 1),
        ("package_tool", 1),
    ]

    selected: list[dict[str, Any]] = []
    for cat, n in quotas:
        pool = by_cat.get(cat, [])
        if not pool:
            continue
        hi = sorted(pool, key=lambda x: (int(x.get("qa_verified") or 0), int(x.get("score") or 0), x["asset_id"]), reverse=True)
        lo = sorted(pool, key=lambda x: (int(x.get("qa_verified") or 0), int(x.get("score") or 0), x["asset_id"]))
        selected.append(hi[0])
        if n >= 2 and len(lo) > 1 and lo[0]["asset_id"] != hi[0]["asset_id"]:
            selected.append(lo[0])

    candidates: list[dict[str, Any]] = []
    for r in selected:
        src, out = _resolve_read_only_target(r, assets_root)
        rec_copy = dict(r)
        rec_copy["path"] = str(src)
        req = build_requalification_record(rec_copy, output_path=out, vision_fn=None)
        route = req["repair_route"]
        candidates.append({
            "asset_id": req["asset_id"],
            "name": req["name"],
            "category": req["category"],
            "current_status": f"score={req['previous_classification']['score']}/5, qa_verified={int(req['previous_classification']['qa_verified'])}",
            "quality_outcome": req["new_decision_state"],
            "weighted_score": req["weighted_score"],
            "decision_delta": req["decision_delta"],
            "priority": f"{req['priority_band']} ({req['priority_score']})",
            "findings": req["critical_failures"] or req["review_reasons"][:2],
            "proposed_operation": route["action"],
            "required_tools": route["primary_tools"],
            "tool_readiness": route["tool_readiness"],
            "resource_requirements": f"GPU ~{route['vram_gb_est']}GB + gpu.lock" if route["gpu_required"] else "CPU-only",
            "expected_output": f"Isolated staging artifact under Assets/_Pipeline/pilot_staging/{req['asset_id']}/ (original untouched)",
            "validation_procedure": f"quality_framework.evaluate_asset_quality(profile={req['category']}, v={FRAMEWORK_VERSION})",
            "rollback_strategy": "Delete isolated staging directory; production DB and original source files are never overwritten",
            "human_review_required": req["requires_human_review"],
        })

    return {
        "proposal_version": FRAMEWORK_VERSION,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "executed": False,
        "category_distribution": {k: len(v) for k, v in sorted(by_cat.items())},
        "pilot_count": len(candidates),
        "candidates": candidates,
    }


def prepare_pilot_staging_manifest(
    db_path: Path = studio_core.DB_PATH,
    *,
    assets_root: Path = ASSETS_ROOT,
    staging_root: Path = PILOT_STAGING_ROOT,
    write_manifest: bool = True,
) -> dict[str, Any]:
    """Prepare the Phase 5 Stage C corrected 16-asset pilot manifest in isolated staging (NO execution, NO DB mutation)."""
    base = generate_pilot_proposal(db_path=db_path, assets_root=assets_root)
    ro = open_ro(db_path)
    try:
        all_rows = {
            r["asset_id"]: dict(r)
            for r in ro.execute("SELECT * FROM assets WHERE COALESCE(manual_user_locked, 0) = 0").fetchall()
        }
    finally:
        ro.close()

    # Stage A explicit corrections & replacements (applied ONLY to isolated pilot manifest, never to knowledge.db)
    replacements: list[dict[str, str]] = []
    category_overrides: dict[str, tuple[str, str]] = {
        "xps_af7e5d0163cb": ("vehicle", "Cardassian Battleship is a spaceship (role='vehicle, car, aircraft, or mech') erroneously stored in 3D_CHARACTER during legacy XPS ingest."),
    }

    # Replace misclassified 3D XPS pack in 2D_ASSET (xps_0e1fae58e3f6) with a genuine 2D sprite/texture pack
    genuine_2d = "252bbb20-7ff1-5e1d-b465-4cb9f74baa9a"
    # Find a genuine 3D creature (excluding ships/vehicles) so creature category is authentically represented
    genuine_creature_id = None
    for aid, r in sorted(all_rows.items()):
        nm = (r.get("name") or "").lower()
        if r.get("track") in ("3D_CHARACTER", "3D_ASSET") and any(k in nm for k in ("dragon", "spider", "wolf", "beast", "monster", "dino")) and not any(k in nm for k in ("ship", "car", "gun", "sword")):
            genuine_creature_id = aid
            break

    final_items: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for c in base["candidates"]:
        aid = c["asset_id"]
        override_note = ""
        if aid == "xps_0e1fae58e3f6" and genuine_2d in all_rows:
            replacements.append({"replaced_id": aid, "replacement_id": genuine_2d, "reason": "xps_0e1fae58e3f6 contains 6 .xps 3D meshes despite track=2D_ASSET; replaced with genuine 2D asset."})
            aid = genuine_2d
        if aid in seen_ids:
            continue
        seen_ids.add(aid)
        row = all_rows[aid]
        src, out = _resolve_read_only_target(row, assets_root)
        has_glb = out.is_file() and out.suffix.lower() == ".glb" and out.name.lower().endswith("_game_ready.glb")
        src_state = classify_source_state(src, has_deliverable_glb=has_glb, track=str(row.get("track") or ""))

        rec_eval = dict(row)
        rec_eval["path"] = str(src)
        if aid in category_overrides:
            new_cat, override_note = category_overrides[aid]
            rec_eval["quality_category"] = new_cat

        req = build_requalification_record(rec_eval, output_path=out, vision_fn=None)
        route = req["repair_route"]
        out_dir = Path(staging_root) / aid
        planned_cmd = (
            f'python -c "from pathlib import Path; from tools.production_pipeline import execute_production_workflow; '
            f'# staged only for {aid} -> {out_dir}"'
        )
        final_items.append({
            "asset_id": aid,
            "name": row["name"],
            "db_track": row["track"],
            "staging_category": req["category"],
            "category_correction": override_note or None,
            "source_path": str(src),
            "source_checksum": _directory_or_file_checksum(src),
            "source_format_state": src_state,
            "previous_classification": req["previous_classification"],
            "calibrated_decision": req["new_decision_state"],
            "weighted_score": req["weighted_score"],
            "findings": req["critical_failures"] or req["review_reasons"][:2],
            "intended_workflow": route["route_id"],
            "required_tools": route["primary_tools"],
            "tool_readiness": route["tool_readiness"],
            "gpu_requirements": f"RTX 5060 ~{route['vram_gb_est']}GB + gpu.lock" if route["gpu_required"] else "CPU-only",
            "staging_output_dir": str(out_dir),
            "planned_command": planned_cmd,
            "human_review_required": req["requires_human_review"],
            "rollback_strategy": f"Remove-Item -Recurse -Force '{out_dir}' (original source and knowledge.db untouched)",
        })

    if genuine_creature_id and genuine_creature_id not in seen_ids:
        row = all_rows[genuine_creature_id]
        src, out = _resolve_read_only_target(row, assets_root)
        has_glb = out.is_file() and out.suffix.lower() == ".glb" and out.name.lower().endswith("_game_ready.glb")
        src_state = classify_source_state(src, has_deliverable_glb=has_glb, track=str(row.get("track") or ""))
        rec_eval = dict(row)
        rec_eval["path"] = str(src)
        rec_eval["quality_category"] = "creature"
        req = build_requalification_record(rec_eval, output_path=out, vision_fn=None)
        route = req["repair_route"]
        out_dir = Path(staging_root) / genuine_creature_id
        replacements.append({"replaced_id": "xps_af7e5d0163cb (re-typed to vehicle)", "replacement_id": genuine_creature_id, "reason": "Added authentic 3D creature candidate after correcting Cardassian Battleship to vehicle."})
        final_items.append({
            "asset_id": genuine_creature_id,
            "name": row["name"],
            "db_track": row["track"],
            "staging_category": "creature",
            "category_correction": None,
            "source_path": str(src),
            "source_checksum": _directory_or_file_checksum(src),
            "source_format_state": src_state,
            "previous_classification": req["previous_classification"],
            "calibrated_decision": req["new_decision_state"],
            "weighted_score": req["weighted_score"],
            "findings": req["critical_failures"] or req["review_reasons"][:2],
            "intended_workflow": route["route_id"],
            "required_tools": route["primary_tools"],
            "tool_readiness": route["tool_readiness"],
            "gpu_requirements": f"RTX 5060 ~{route['vram_gb_est']}GB + gpu.lock" if route["gpu_required"] else "CPU-only",
            "staging_output_dir": str(out_dir),
            "planned_command": f'python -c "# staged only for {genuine_creature_id} -> {out_dir}"',
            "human_review_required": req["requires_human_review"],
            "rollback_strategy": f"Remove-Item -Recurse -Force '{out_dir}' (original source and knowledge.db untouched)",
        })

    manifest = {
        "manifest_version": FRAMEWORK_VERSION,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "authorization_status": "AWAITING_EXPLICIT_USER_APPROVAL",
        "executed": False,
        "staging_root": str(staging_root),
        "replacements_and_corrections": replacements,
        "candidate_count": len(final_items),
        "candidates": final_items,
    }
    if write_manifest:
        Path(staging_root).mkdir(parents=True, exist_ok=True)
        (Path(staging_root) / "pilot_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest
