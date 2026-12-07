"""Phase 3 Controlled Studio & ComfyUI Production Pipeline.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Connects:
  - Stage A/B Quality Profiles & Validation (`quality_framework.py`)
  - Stage C Verified Tool Capability Registry (`tool_capability_registry.py`)
  - Phase 2 GPU Guard (`gpu_guard.py`) & Hunyuan Paint Bridge (`comfyui_hunyuan_paint.py`)
  - Existing Blender Factory Worker (`run_3d_team.py`)

Invariants:
  - Never overwrites original `.fbx/.blend/.obj/.glb` source assets (separate traceable artifacts only).
  - Never modifies `manual_user_locked=1` assets.
  - Enforces single GPU ownership (`Assets/_Pipeline/gpu.lock`) and calls ComfyUI `/free` for ComfyUI workflows.
  - Connects quality validation directly to workflow completion (a failed validation NEVER marks `ready`).
"""

from __future__ import annotations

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
from tools.gpu_guard import gpu_job  # noqa: E402
from tools.quality_framework import (  # noqa: E402
    detect_asset_category,
    evaluate_asset_quality,
    record_quality_validation,
)

PIPELINE_VERSION = "3.0.0"

WORKFLOW_SPECS: dict[str, dict[str, Any]] = {
    "texture_generation_refinement": {
        "workflow_id": "texture_generation_refinement",
        "family": "1_texture_generation_refinement",
        "title": "Hunyuan3D-2.1 360 PBR Texture Generation & Refinement",
        "status": "verified",
        "inputs": ["mesh (.glb/.obj)", "reference_preview (.png/.jpg)"],
        "outputs": ["<stem>_hy3d_painted.glb"],
        "required_models": ["hunyuan3d-paintpbr-v2-1", "facebook/dinov2-giant"],
        "required_nodes": ["Hy3D21LoadMesh", "Hy3D21CameraConfig", "Hy3D21MultiViewsGenerator", "Hy3D21BakeMultiViews", "Hy3D21ExportMesh"],
        "gpu_budget_gb": 7.5,
        "uses_comfyui": True,
        "parameters": {"view_size": 512, "steps": 10, "texture_size": 1024},
        "failure_behavior": "abort_without_overwriting_source; mark rejected; free ComfyUI VRAM",
        "output_naming": "{output_dir}/{asset_id}_{stem}_hy3d_painted.glb",
        "provenance_fields": ["source_checksum", "output_checksum", "model_version", "processing_params"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
    "texture_repair_inpainting": {
        "workflow_id": "texture_repair_inpainting",
        "family": "2_texture_repair_inpainting",
        "title": "Hy3D21 Texture Repair & Inpainting",
        "status": "installed_unverified",
        "inputs": ["mesh (.glb)", "mask_or_preview (.png)"],
        "outputs": ["<stem>_inpainted.glb"],
        "required_models": ["hunyuan3d-paintpbr-v2-1"],
        "required_nodes": ["Hy3D21InPaint"],
        "gpu_budget_gb": 7.5,
        "uses_comfyui": True,
        "parameters": {"texture_size": 1024, "steps": 10},
        "failure_behavior": "abort_without_overwriting_source; mark rejected; free ComfyUI VRAM",
        "output_naming": "{output_dir}/{asset_id}_{stem}_inpainted.glb",
        "provenance_fields": ["source_checksum", "output_checksum", "processing_params"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
    "pbr_map_workflow": {
        "workflow_id": "pbr_map_workflow",
        "family": "3_pbr_map_workflows",
        "title": "PBR Map Extraction & Relink Workflow",
        "status": "verified",
        "inputs": ["asset_folder_textures", "mesh (.glb/.fbx/.obj)"],
        "outputs": ["<stem>_pbr_ready.glb", "pbr_channel_manifest"],
        "required_models": ["deterministic_pbr_tools"],
        "required_nodes": ["Blender5.3:PrincipledBSDF"],
        "gpu_budget_gb": 4.0,
        "uses_comfyui": False,
        "parameters": {"glb_image_format": "WEBP", "glb_max_tex_size": 2048},
        "failure_behavior": "reject_preserve_originals; never smear generic PBR",
        "output_naming": "{output_dir}/{asset_id}_{stem}_pbr_ready.glb",
        "provenance_fields": ["source_checksum", "output_checksum", "pbr_channels"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
    "material_generation_consistency": {
        "workflow_id": "material_generation_consistency",
        "family": "4_material_generation_consistency",
        "title": "Material Preservation & Studio Consistency Pass",
        "status": "verified",
        "inputs": ["mesh (.fbx/.obj/.blend/.glb)", "material_plan"],
        "outputs": ["<stem>_game_ready.glb", "<stem>_preview.png"],
        "required_models": ["deterministic_blender_factory"],
        "required_nodes": ["Blender5.3:find_missing_files", "AgX_LookDev"],
        "gpu_budget_gb": 4.0,
        "uses_comfyui": False,
        "parameters": {"samples": 48, "resolution": "1024x768"},
        "failure_behavior": "abort_cleanly; mark rejected or needs_manual_review",
        "output_naming": "{output_dir}/{asset_id}_{stem}_game_ready.glb",
        "provenance_fields": ["source_checksum", "output_checksum", "tool_version"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
    "multiview_image_workflow": {
        "workflow_id": "multiview_image_workflow",
        "family": "5_multiview_image_workflows",
        "title": "Multi-View Conditioning Image Synthesis (Hy3D21 MultiView / MVAdapter)",
        "status": "installed_unverified",
        "inputs": ["reference_image (.png/.jpg)", "camera_elevation_azimuth"],
        "outputs": ["<stem>_multiview.png"],
        "required_models": ["hunyuan3d-paintpbr-v2-1"],
        "required_nodes": ["Hy3D21MultiViewsGenerator"],
        "gpu_budget_gb": 7.5,
        "uses_comfyui": True,
        "parameters": {"view_size": 512},
        "failure_behavior": "abort; free ComfyUI VRAM; route uncertainty to human review",
        "output_naming": "{output_dir}/{asset_id}_{stem}_multiview.png",
        "provenance_fields": ["source_checksum", "output_checksum", "processing_params"],
        "validation_gate": "evaluate_asset_quality(profile='texture_2d_image')",
    },
    "reconstruction_3d": {
        "workflow_id": "reconstruction_3d",
        "family": "6_3d_reconstruction",
        "title": "Single-Image 3D Reconstruction (Stable Fast 3D — Deferred Unverified)",
        "status": "installed_unverified",
        "inputs": ["single_image (.png/.jpg)"],
        "outputs": ["<stem>_reconstructed.glb"],
        "required_models": ["stabilityai/stable-fast-3d"],
        "required_nodes": ["CLI:Tools/stable-fast-3d"],
        "gpu_budget_gb": 7.5,
        "uses_comfyui": False,
        "parameters": {"texture_resolution": 1024},
        "failure_behavior": "blocked until runtime verified",
        "output_naming": "{output_dir}/{asset_id}_{stem}_reconstructed.glb",
        "provenance_fields": ["source_checksum", "output_checksum"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
    "preview_evidence_generation": {
        "workflow_id": "preview_evidence_generation",
        "family": "7_preview_evidence_generation",
        "title": "Studio AgX Preview & Validation Evidence Render",
        "status": "verified",
        "inputs": ["mesh (.glb/.fbx/.obj)"],
        "outputs": ["<stem>_preview.png"],
        "required_models": ["Blender5.3:AgX_Studio_Rig"],
        "required_nodes": ["Blender5.3:_setup_studio_and_render"],
        "gpu_budget_gb": 4.0,
        "uses_comfyui": False,
        "parameters": {"resolution_x": 1024, "resolution_y": 768, "samples": 48, "view_transform": "AgX"},
        "failure_behavior": "mark preview missing; block ready acceptance",
        "output_naming": "{output_dir}/{asset_id}_{stem}_preview.png",
        "provenance_fields": ["source_checksum", "output_checksum", "evidence_paths"],
        "validation_gate": "evaluate_asset_quality(profile=category)",
    },
}


def select_workflow_for_asset(asset_record: dict[str, Any], *, intent: str | None = None) -> dict[str, Any]:
    """Deterministically select the production workflow for an asset without calling external cloud LLMs."""
    if intent and intent in WORKFLOW_SPECS:
        return WORKFLOW_SPECS[intent]
    category = detect_asset_category(asset_record)
    needs_paint = bool(asset_record.get("needs_paint"))
    if category == "pbr_material_set":
        return WORKFLOW_SPECS["pbr_map_workflow"]
    if category in ("texture_2d_image", "ui_sprite"):
        return WORKFLOW_SPECS["preview_evidence_generation"]
    if needs_paint and category in ("static_3d_prop", "weapon_equipment", "vehicle", "modular_environment"):
        return WORKFLOW_SPECS["texture_generation_refinement"]
    return WORKFLOW_SPECS["material_generation_consistency"]


def _default_workflow_executor(
    spec: dict[str, Any],
    asset_record: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Delegate execution to existing verified studio tools (no duplicate factory/bridge)."""
    wid = spec["workflow_id"]
    src_path = str(asset_record.get("path") or "")
    aid = str(asset_record.get("asset_id") or "asset")

    if wid == "texture_generation_refinement":
        from tools.comfyui_hunyuan_paint import submit_paint_job

        ref_img = str(asset_record.get("preview_rel") or "")
        if not ref_img or not Path(ref_img).is_file():
            return {"ok": False, "error": "MISSING_REFERENCE_PREVIEW_FOR_HY3D"}
        p = spec["parameters"]
        res = submit_paint_job(
            src_path,
            ref_img,
            f"{aid[:16]}_{output_path.stem}",
            view_size=int(p.get("view_size", 512)),
            steps=int(p.get("steps", 10)),
            texture_size=int(p.get("texture_size", 1024)),
        )
        return res

    if wid in ("material_generation_consistency", "pbr_map_workflow", "preview_evidence_generation"):
        from run_3d_team import _artifact_targets_for_item, _load_config, run_blender_factory_worker
        from tools.pbr_tools import inspect_asset_and_plan_materials

        cfg = _load_config()
        t3d = cfg.get("team_3d_settings", {})
        item = {"asset_id": aid, "name": asset_record.get("name") or aid, "path": src_path}
        targets = _artifact_targets_for_item(item, cfg)
        targets["out_glb"] = str(output_path)
        plan = inspect_asset_and_plan_materials(src_path, item["name"])
        if not plan.get("model_file") or not Path(str(plan.get("model_file"))).is_file():
            return {"ok": False, "error": "NO_IMPORTABLE_3D_MESH"}
        wres = run_blender_factory_worker(plan, targets, t3d, camera_angle="hero")
        return {"ok": bool(wres.get("ok") and wres.get("rendered")), "output_path": str(output_path), "worker": wres, "error": wres.get("error", "")}

    return {"ok": False, "error": f"WORKFLOW_NOT_RUNTIME_ENABLED:{wid}"}


def execute_production_workflow(
    asset_record: dict[str, Any],
    workflow_id: str | None = None,
    *,
    output_dir: Path,
    db_path: Path | None = studio_core.DB_PATH,
    executor_fn: Callable[[dict[str, Any], dict[str, Any], Path], dict[str, Any]] | None = None,
    vision_fn: Callable[[dict[str, Any], str, dict[str, Any]], dict[str, Any]] | None = None,
    use_gpu_guard: bool = True,
    persist_db: bool = True,
    allow_unverified: bool = False,
) -> dict[str, Any]:
    """Execute one controlled production workflow and validate its deliverable before allowing `ready`."""
    aid = str(asset_record.get("asset_id") or "")
    if bool(asset_record.get("manual_user_locked")):
        qres = evaluate_asset_quality(asset_record, processing_succeeded=False)
        return {"ok": False, "executed": False, "workflow_id": workflow_id, "quality": qres, "error": "MANUAL_USER_LOCKED"}

    spec = WORKFLOW_SPECS[workflow_id] if workflow_id in WORKFLOW_SPECS else select_workflow_for_asset(asset_record)
    if spec["status"] != "verified" and not allow_unverified:
        qres = evaluate_asset_quality(asset_record, processing_succeeded=False, tool_version=f"pipeline:{PIPELINE_VERSION}:{spec['workflow_id']}")
        return {"ok": False, "executed": False, "workflow_id": spec["workflow_id"], "quality": qres, "error": f"WORKFLOW_UNVERIFIED:{spec['status']}"}

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    src_raw = str(asset_record.get("path") or "").strip()
    src_path = Path(src_raw) if src_raw else None
    stem = src_path.stem if src_path else (asset_record.get("name") or aid or "asset")
    ext = ".png" if spec["workflow_id"] in ("multiview_image_workflow", "preview_evidence_generation") else ".glb"
    candidate_out = out_dir / f"{aid}_{stem}_{spec['workflow_id']}{ext}"
    if src_path is not None:
        try:
            if candidate_out.resolve() == src_path.resolve():
                candidate_out = out_dir / f"{aid}_{stem}_artifact_{int(time.time())}{ext}"
        except OSError:
            pass

    exec_fn = executor_fn or _default_workflow_executor
    exec_ok = False
    exec_res: dict[str, Any] = {}
    actual_out = candidate_out

    try:
        if use_gpu_guard:
            with gpu_job(owner=f"production_pipeline:{spec['workflow_id']}:{aid}", uses_comfyui=bool(spec["uses_comfyui"])):
                exec_res = exec_fn(spec, asset_record, candidate_out)
        else:
            exec_res = exec_fn(spec, asset_record, candidate_out)
        exec_ok = bool(exec_res and exec_res.get("ok"))
        if exec_res and exec_res.get("output_path"):
            actual_out = Path(str(exec_res["output_path"]))
    except Exception as exc:
        exec_ok = False
        exec_res = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # Stage B Quality Gate — ALWAYS runs regardless of processing outcome so failures/provenance are recorded cleanly
    qres = evaluate_asset_quality(
        asset_record,
        output_path=actual_out if exec_ok else None,
        processing_succeeded=exec_ok,
        vision_fn=vision_fn,
        tool_version=f"{spec['workflow_id']}:{PIPELINE_VERSION}",
        model_version=",".join(spec.get("required_models") or []),
        processing_params=spec.get("parameters"),
        evidence_paths=[str(actual_out)] if actual_out.exists() else [],
    )
    if persist_db and db_path is not None:
        validation_id = record_quality_validation(qres, db_path=db_path)
        qres["validation_record_id"] = validation_id

    return {
        "ok": qres["decision_state"] == "ready",
        "executed": True,
        "workflow_id": spec["workflow_id"],
        "output_path": str(actual_out),
        "exec_result": exec_res,
        "quality": qres,
    }
