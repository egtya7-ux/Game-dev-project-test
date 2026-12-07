"""
Standalone 4-Station 3D Asset Factory Runner (google-antigravity SDK 0.1.24)
============================================================================
Splits heavy 3D processing into 4 lightweight, focused stations (<=5 toolsets each)
routed through Hybrid AI Gateway (http://127.0.0.1:8788/v1) with ready-made
game-studio personas (claude-code-game-studios) + blenderwright 13 native prompts:
  1. mesh_uv_inspector    (technical-artist.md) -> scene,file_ops,mesh_quality,uv
  2. pbr_material_artist  (technical-artist.md) -> scene,materials,baking
  3. lookdev_photographer (art-director.md)     -> scene,lighting,camera,rendering,render_settings
  4. visual_qa_judge      (qa-lead.md)          -> screenshot
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

BLENDER_EXE = Path(
    r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
)
FACTORY_WORKER = Path(__file__).resolve().parent / "tools" / "blender_factory_worker.py"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

from google.antigravity import Agent, LocalOpenAIAgentConfig, types
from google.antigravity.hooks import policy

PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
GAME_STUDIO_AGENTS = Path(
    r"C:\Users\mrfad\.gemini\config\skills_library\more-skills\claude-code-game-studios\agents"
)
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.subagents import build_3d_team_subagents
from tools.agent_model_runtime import (
    build_3d_execution_context,
    infer_provider_from_base_url,
    is_gateway_reachable,
    is_model_available,
    parse_model_reference,
    require_provider_runtime,
    resolve_3d_station_model,
    resolve_3d_team_routing,
    unavailable_model_labels,
)
from tools.compliance_gate import GATE_FUNCTION_TEXT, audit_all_agents_and_quarantine
from tools.pbr_tools import (
    commit_3d_asset_result,
    find_matching_pbr_materials,
    get_next_relink_or_qa_batch,
    inspect_asset_and_plan_materials,
    inspect_render_with_vision_model,
    record_subagent_memory,
    _assert_vision_model_capable,
    _resolve_vision_model_route,
)
from tools.studio_tools import get_studio_health, update_work_log
from tools.resource_orchestrator import run_orchestrated_job

STATION_SPECS: dict[str, dict[str, Any]] = {
    "mesh_uv_inspector": {
        "persona_file": GAME_STUDIO_AGENTS / "technical-artist.md",
        "toolsets": "scene,file_ops,mesh_quality,uv",
        "prompts": "imported_mesh_cleanup, scale_reference_guide, topology_best_practices, scene_cleanup",
        "tools": [get_next_relink_or_qa_batch, record_subagent_memory],
        "skills_paths": [
            r"C:\Users\mrfad\.gemini\config\skills\blenderwright",
            r"C:\Users\mrfad\.gemini\config\skills_library\more-skills\blender-agent-skills\blender-retopology-uv",
        ],
    },
    "pbr_material_artist": {
        "persona_file": GAME_STUDIO_AGENTS / "technical-artist.md",
        "toolsets": "scene,materials,baking,file_ops",
        "prompts": "material_workflow_guide, blender_best_practices",
        "tools": [inspect_asset_and_plan_materials, find_matching_pbr_materials, record_subagent_memory],
        "skills_paths": [
            r"C:\Users\mrfad\.gemini\config\skills\blenderwright",
            r"C:\Users\mrfad\.gemini\config\skills_library\more-skills\blender-agent-skills\blender-pbr-materials",
        ],
    },
    "lookdev_photographer": {
        "persona_file": GAME_STUDIO_AGENTS / "art-director.md",
        "toolsets": "scene,lighting,camera,rendering,render_settings",
        "prompts": "product_shot_setup, studio_lighting_setup, lighting_principles, animation_turntable",
        "tools": [get_studio_health, record_subagent_memory],
        "skills_paths": [
            r"C:\Users\mrfad\.gemini\config\skills\blenderwright",
            r"C:\Users\mrfad\.gemini\config\skills_library\more-skills\blender-agent-skills\blender-lighting-lookdev",
        ],
    },
    "visual_qa_judge": {
        "persona_file": GAME_STUDIO_AGENTS / "qa-lead.md",
        "toolsets": "screenshot",
        "prompts": "auto_critique_workflow",
        "tools": [
            inspect_render_with_vision_model,
            commit_3d_asset_result,
            get_studio_health,
            record_subagent_memory,
            update_work_log,
        ],
        "skills_paths": [
            r"C:\Users\mrfad\.gemini\config\skills\blenderwright",
            r"C:\Users\mrfad\.gemini\config\plugins\superpowers\skills\verification-before-completion",
        ],
    },
}


def _load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _resolve_base_url(cfg: dict[str, Any]) -> str:
    """Resolve the shared provider route; explicit affinity never falls back around Gateway."""
    routing = resolve_3d_team_routing(cfg)
    if routing["requires_gateway"]:
        require_provider_runtime(routing)
        return routing["base_url"]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", 8788)) == 0:
            return "http://127.0.0.1:8788/v1"
    return cfg["models"]["base_url"]


def _load_persona_excerpt(path: Path, max_chars: int = 700) -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return text[:max_chars]


def _validate_3d_model_runtime(
    cfg: dict[str, Any],
    *,
    station: str | None,
    execution_context: dict[str, Any],
) -> dict[str, Any]:
    """Validate only models used by the selected execution path, after license/resource preflight."""
    routing = resolve_3d_team_routing(cfg)
    validation: dict[str, Any] = {
        "gateway_reachable": None,
        "required_models_available": [],
        "optional_models_available": [],
        "vision_capability": "not_required",
        "catalogue_validation": [],
    }

    station_models = [
        item for item in execution_context["models"]
        if str(item.get("role") or "").startswith("station:")
        and item.get("required_for_selected_path")
    ]
    if station_models:
        selected = station_models[0]
        ref = None
        if selected.get("provider") and selected.get("model_id"):
            ref = parse_model_reference(selected["model_id"], selected["provider"])
        if ref:
            if routing.get("requires_gateway"):
                require_provider_runtime(routing, selections=[ref])
                validation["gateway_reachable"] = True
            else:
                missing = unavailable_model_labels([ref])
                if missing:
                    raise RuntimeError(
                        "Configured 3D station model is unavailable: " + ", ".join(missing)
                    )
            validation["required_models_available"].append(
                f"{ref['provider']}::{ref['model_id']}"
            )
            validation["catalogue_validation"].append("station_model:verified")
        else:
            validation["catalogue_validation"].append(
                "station_model:custom_base_url_unverified"
            )

    # The PBR Art Director is an optional Ollama enhancement; the implementation
    # falls back to deterministic semantic PBR search if that model is unavailable.
    for item in execution_context["models"]:
        if item.get("role") != "pbr_art_director_optional":
            continue
        if item.get("route") != "ollama_api_generate" or not item.get("model_id"):
            validation["catalogue_validation"].append(
                "pbr_art_director:optional_route_not_compatible"
            )
            continue
        ref = parse_model_reference(item["model_id"], "ollama")
        if ref and is_model_available(ref):
            validation["optional_models_available"].append(
                f"{ref['provider']}::{ref['model_id']}"
            )
            validation["catalogue_validation"].append("pbr_art_director:available")
        else:
            validation.setdefault("optional_model_warnings", []).append(
                f"optional Ollama PBR Art Director model unavailable: {item.get('model_id')}"
            )
            validation["catalogue_validation"].append("pbr_art_director:unavailable_fallback_allowed")

    vision_models = [
        item for item in execution_context["models"]
        if item.get("role") == "vision_qa" and item.get("required_for_selected_path")
    ]
    if vision_models:
        vision = _resolve_vision_model_route(cfg.get("team_3d_settings", {}))
        if not is_gateway_reachable():
            raise RuntimeError(
                "Hybrid Gateway is unavailable; the configured Vision QA route requires 8788."
            )
        vision_ref = parse_model_reference(
            vision["qualified_model"],
            vision["provider"],
        )
        if not vision_ref or not is_model_available(vision_ref):
            raise RuntimeError(
                "Configured Vision QA model is unavailable: "
                f"{vision['qualified_model']}"
            )
        _assert_vision_model_capable(
            vision["provider"],
            vision["model_id"],
        )
        validation["gateway_reachable"] = True
        validation["vision_capability"] = "verified_by_provider_metadata"
        validation["vision_model"] = vision["qualified_model"]
        validation["required_models_available"].append(vision["qualified_model"])
        validation["catalogue_validation"].append("vision_model:available_and_vision_capable")

    return validation


def build_station_agent(station_name: str, cfg: dict[str, Any] | None = None) -> Agent:
    """Build a focused, low-context standalone SDK Agent for one of the 4 3D stations."""
    if station_name not in STATION_SPECS:
        raise ValueError(f"Unknown station: {station_name}")
    cfg = cfg or _load_config()
    spec = STATION_SPECS[station_name]
    selected_model, routing = resolve_3d_station_model(station_name, cfg)
    if routing["requires_gateway"]:
        selected_ref = parse_model_reference(selected_model)
        require_provider_runtime(
            routing,
            selections=[selected_ref] if selected_ref else [],
        )
    bw = cfg["mcp_servers"]["blenderwright"]
    env = dict(bw.get("env") or {})
    env["BLENDERWRIGHT_TOOLSETS"] = spec["toolsets"]
    mcp_server = types.McpStdioServer(
        name=bw["name"],
        command=bw["command"],
        args=["--toolsets", spec["toolsets"]],
        env=env,
    )
    persona_excerpt = _load_persona_excerpt(spec["persona_file"])
    system_instructions = (
        f"You are Station '{station_name}' of the Games-dev 3D Factory.\n"
        f"Native blenderwright prompts to follow: {spec['prompts']}.\n"
        "NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE\n"
        f"{GATE_FUNCTION_TEXT}\n"
        f"Persona reference ({spec['persona_file'].name}):\n{persona_excerpt}\n"
    )
    agent_config = LocalOpenAIAgentConfig(
        model=selected_model,
        base_url=routing["base_url"] if routing["requires_gateway"] else _resolve_base_url(cfg),
        system_instructions=system_instructions,
        capabilities=types.CapabilitiesConfig(
            file_reads=True,
            file_writes=False,
            command_execution=False,
            subagents=False,
            mcp=True,
        ),
        tools=spec["tools"],
        mcp_servers=[mcp_server],
        policies=[policy.allow_all()],
        skills_paths=spec["skills_paths"],
        workspaces=[cfg["paths"]["assets_root"], str(PROJECT_ROOT)],
    )
    return Agent(agent_config)


def build_3d_factory_agent(cfg: dict[str, Any] | None = None) -> Agent:
    """Build the full 3D Factory Coordinator Agent (kept for coordinator & tests)."""
    cfg = cfg or _load_config()
    bw = cfg["mcp_servers"]["blenderwright"]
    mcp_server = types.McpStdioServer(
        name=bw["name"],
        command=bw["command"],
        args=bw.get("args", []),
        env=bw.get("env"),
    )
    routing = resolve_3d_team_routing(cfg)
    if routing["requires_gateway"]:
        require_provider_runtime(routing)
    subagents = build_3d_team_subagents(cfg)
    model_cfg = cfg["models"]
    paths = cfg["paths"]

    system_instructions = (
        "You are the Standalone 3D Asset Factory Coordinator for G:\\Games-dev.\n"
        "NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE\n"
        f"{GATE_FUNCTION_TEXT}\n"
        "Coordinate the 4 stations via Hybrid AI Gateway (8788) and blenderwright (9876).\n"
    )
    agent_config = LocalOpenAIAgentConfig(
        model=routing["coordinator_model"],
        base_url=routing["base_url"] if routing["requires_gateway"] else _resolve_base_url(cfg),
        system_instructions=system_instructions,
        capabilities=types.CapabilitiesConfig(
            file_reads=True,
            file_writes=False,
            command_execution=False,
            subagents=True,
            mcp=True,
        ),
        tools=[
            get_studio_health,
            get_next_relink_or_qa_batch,
            find_matching_pbr_materials,
            record_subagent_memory,
            update_work_log,
        ],
        mcp_servers=[mcp_server],
        subagents=subagents,
        policies=[policy.allow_all()],
        skills_paths=[r"C:\Users\mrfad\.gemini\config\skills\blenderwright"],
        workspaces=[paths["assets_root"], str(PROJECT_ROOT)],
    )
    return Agent(agent_config)


def _artifact_targets_for_item(
    item: dict[str, Any],
    cfg: dict[str, Any],
    *,
    fresh_preview: bool = False,
) -> dict[str, str]:
    assets_root = Path(cfg["paths"]["assets_root"])
    safe_id = "".join(ch for ch in str(item["asset_id"])[:12] if ch.isalnum() or ch in ("_", "-"))
    preview_name = f"bw_{safe_id}_{uuid.uuid4().hex[:10]}.png" if fresh_preview else f"bw_{safe_id}.png"
    preview_png = str(assets_root / "_Thumbnails" / preview_name)
    src_path = Path(str(item["path"]))
    out_dir = src_path.parent if src_path.is_file() else src_path
    out_blend = str(out_dir / f"{src_path.stem}_textured.blend")
    out_glb = str(out_dir / f"{src_path.stem}_game_ready.glb")
    return {"preview_png": preview_png, "out_blend": out_blend, "out_glb": out_glb}


def _clear_fresh_preview_before_worker(
    item: dict[str, Any],
    targets: dict[str, str],
    cfg: dict[str, Any],
) -> None:
    """Remove only this run's unique temporary preview so an old render cannot pass QA."""
    assets_root = Path(cfg["paths"]["assets_root"]).resolve()
    thumbs_root = (assets_root / "_Thumbnails").resolve()
    safe_id = "".join(ch for ch in str(item["asset_id"])[:12] if ch.isalnum() or ch in ("_", "-"))
    target = Path(str(targets.get("preview_png") or ""))
    if (
        not target.is_absolute()
        or target.suffix.lower() != ".png"
        or not target.name.startswith(f"bw_{safe_id}_")
        or target.parent.resolve() != thumbs_root
    ):
        raise ValueError("REFUSING_TO_CLEAR_NON_TEMPORARY_3D_PREVIEW")
    target.unlink(missing_ok=True)


def _cleanup_fresh_preview(item: dict[str, Any], targets: dict[str, str], cfg: dict[str, Any]) -> None:
    """Delete only the validated per-run preview after a failed worker or a committed copy."""
    _clear_fresh_preview_before_worker(item, targets, cfg)


async def run_station_once(
    station_name: str,
    item: dict[str, Any],
    targets: dict[str, str],
    plan: dict[str, Any],
    cfg: dict[str, Any] | None = None,
    retry_feedback: str = "",
) -> dict[str, Any]:
    cfg = cfg or _load_config()
    t3d = cfg.get("team_3d_settings", {})
    selected_model, _routing = resolve_3d_station_model(station_name, cfg)
    agent = build_station_agent(station_name, cfg)
    retry_note = f"\nCRITICAL RETRY FIX REQUIRED from Vision QA: {retry_feedback}" if retry_feedback else ""
    station_directives = {
        "mesh_uv_inspector": (
            f"1) Clear scene, import exact model file '{plan.get('model_file') or item['path']}', "
            "apply scale/rotation transforms, repair normals/non-manifold geometry, normalize metric scale "
            "(props ~0.8m-2.0m, characters ~1.75m), ensure valid UV map (Smart UV Project if missing), "
            "and list all mesh objects and material slots via record_subagent_memory."
        ),
        "pbr_material_artist": (
            f"2) Strategy={plan.get('strategy')}. Material plan JSON: "
            f"{json.dumps({'own_textures': plan.get('own_textures'), 'recommended_pbr_packs': plan.get('recommended_pbr_packs'), 'rules': plan.get('rules')}, ensure_ascii=False)}.\n"
            "Apply realistic Principled BSDF materials PER MATERIAL SLOT: "
            "use sRGB for Base Color & Emission, Non-Color for Normal/Roughness/Gloss/Metallic/AO; "
            "invert Gloss to Roughness if Gloss is provided; connect Emission if present. "
            f"Pack textures and save '{targets['out_blend']}', AND export game-ready GLB to '{targets['out_glb']}'."
        ),
        "lookdev_photographer": (
            f"3) Set EEVEE, resolution {t3d.get('resolution_x', 1024)}x{t3d.get('resolution_y', 768)}, "
            f"samples={t3d.get('samples', 48)}, color management={t3d.get('view_transform', 'AgX')} ({t3d.get('look', 'AgX - Medium High Contrast')}). "
            f"Use studio HDRI '{plan.get('studio_hdri', '')}' at low strength (0.55) for crisp metallic reflections + "
            f"3-point studio light rig + {t3d.get('camera_lens_mm', 65)}mm hero framing filling 70-80% of frame (exclude helper floor planes). "
            f"Render crisp PNG to exact path: '{targets['preview_png']}'.{retry_note}"
        ),
        "visual_qa_judge": (
            f"4) Call inspect_render_with_vision_model(image_path='{targets['preview_png']}', asset_name='{item['name']}'). "
            f"Then call commit_3d_asset_result(asset_id='{item['asset_id']}', preview_path='{targets['preview_png']}', "
            "vision_verdict=<PASS or REJECT>, notes=<reason>, rebuild_gallery=True). Log verified result via record_subagent_memory."
        ),
    }
    print(
        f"[3D_TEAM] Asset={item['name']} | Station={station_name} | Model={selected_model}",
        flush=True,
    )
    async with agent:
        prompt = (
            f"Single-Asset Station '{station_name}' for asset: {json.dumps(item, ensure_ascii=False)}.\n"
            f"Directive: {station_directives[station_name]}\n"
            "Execute your tools and reply concisely with verified evidence."
        )
        chat_resp = await agent.chat(prompt)
        collected: list[str] = []

        async def _drain() -> None:
            async for ch in chat_resp.chunks:
                txt = getattr(ch, "text", None)
                if txt:
                    collected.append(txt)
                    print(txt, end="", flush=True)

        await asyncio.wait_for(_drain(), timeout=int(cfg["models"].get("timeout_seconds", 180)))
        print("", flush=True)
    return {
        "asset_id": item["asset_id"],
        "asset_name": item["name"],
        "station": station_name,
        "model": selected_model,
        "status": "OK",
        "preview_png": targets["preview_png"],
        "out_blend": targets["out_blend"],
        "out_glb": targets["out_glb"],
        "reply": "".join(collected)[:1500],
    }


def run_blender_factory_worker(
    plan: dict[str, Any],
    targets: dict[str, str],
    settings: dict[str, Any],
    camera_angle: str = "hero",
    *,
    gpu_info: dict[str, Any] | None = None,
    use_gpu_guard: bool = True,
) -> dict[str, Any]:
    """Run Blender under a child-aware GPU guard, or reuse a caller-owned guard context."""
    from tools.gpu_guard import gpu_job

    def _run_with_guard_info(active_gpu_info: dict[str, Any]) -> dict[str, Any]:
        register_child = active_gpu_info.get("register_child")
        if not callable(register_child):
            raise RuntimeError("GPU_GUARD_CHILD_REGISTRATION_UNAVAILABLE")

        with tempfile.TemporaryDirectory(prefix="bw_factory_") as tmpdir:
            job_file = Path(tmpdir) / "job.json"
            res_file = Path(tmpdir) / "result.json"
            job_file.write_text(
                json.dumps(
                    {
                        "plan": plan,
                        "targets": targets,
                        "settings": settings,
                        "camera_angle": camera_angle,
                        "result_json": str(res_file),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            proc = subprocess.Popen(
                [str(BLENDER_EXE), "-b", "--factory-startup", "-P", str(FACTORY_WORKER), "--", str(job_file)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_NO_WINDOW,
            )
            register_child(proc.pid)
            try:
                stdout, stderr = proc.communicate(timeout=180)
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate(timeout=10)
                return {
                    "ok": False,
                    "returncode": proc.returncode,
                    "error": "BLENDER_FACTORY_TIMEOUT_180S",
                }
            if res_file.is_file():
                out = json.loads(res_file.read_text(encoding="utf-8"))
                out["returncode"] = proc.returncode
                return out
            return {
                "ok": False,
                "returncode": proc.returncode,
                "error": (stderr or stdout or "Blender worker produced no result")[-400:],
            }

    if use_gpu_guard:
        with gpu_job(owner="run_3d_team:blender_factory", uses_comfyui=False) as owned_gpu_info:
            return _run_with_guard_info(owned_gpu_info)

    if not isinstance(gpu_info, dict):
        raise ValueError("An active parent gpu_info context is required when use_gpu_guard=False")
    return _run_with_guard_info(gpu_info)


async def run_batch(
    batch_size: int,
    station: str | None = None,
    *,
    gpu_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = _load_config()
    t3d = cfg.get("team_3d_settings", {})
    max_retries = int(t3d.get("max_retries", 1))
    batch = get_next_relink_or_qa_batch(limit=batch_size)
    per_asset_results: list[dict[str, Any]] = []

    for idx, item in enumerate(batch["items"], 1):
        print(f"[3D_TEAM] === Processing {idx}/{batch['count']}: {item['name']} ({item['asset_id']}) ===", flush=True)
        targets = _artifact_targets_for_item(
            item,
            cfg,
            fresh_preview=station is None or station == "lookdev_photographer",
        )
        plan = inspect_asset_and_plan_materials(item["path"], item["name"])

        if station:
            st_res = await run_station_once(station, item, targets, plan, cfg)
            per_asset_results.append({"asset_id": item["asset_id"], "name": item["name"], "stations": [st_res]})
            continue

        print(f"[3D_TEAM] Strategy={plan.get('strategy')} | Running deterministic Blender Factory Worker...", flush=True)
        _clear_fresh_preview_before_worker(item, targets, cfg)
        wres = run_blender_factory_worker(
            plan,
            targets,
            t3d,
            camera_angle="hero",
            gpu_info=gpu_info,
            use_gpu_guard=False,
        )
        print(f"[3D_TEAM] Worker result: ok={wres.get('ok')} slots={wres.get('slots_wired')} glb={wres.get('glb_exported')} rendered={wres.get('rendered')}", flush=True)
        if (
            not wres.get("ok")
            or not wres.get("rendered")
            or not wres.get("glb_exported")
            or wres.get("returncode", 0) != 0
        ):
            _cleanup_fresh_preview(item, targets, cfg)
            per_asset_results.append({
                "asset_id": item["asset_id"],
                "name": item["name"],
                "strategy": plan.get("strategy"),
                "worker": wres,
                "status": "BLENDER_WORKER_FAILED",
                "commit": {"ok": False, "error": "Skipped vision/commit because Blender did not produce a fresh render and game-ready GLB."},
            })
            continue

        qa = inspect_render_with_vision_model(targets["preview_png"], item["name"])
        print(f"[3D_TEAM] Vision QA (attempt 1): verdict={qa.get('verdict')} | {qa.get('reason')}", flush=True)

        if qa.get("verdict") != "PASS" and max_retries >= 1:
            print("[3D_TEAM] Vision QA REJECTED -> Retrying with closer hero studio angle...", flush=True)
            _clear_fresh_preview_before_worker(item, targets, cfg)
            wres = run_blender_factory_worker(
                plan,
                targets,
                t3d,
                camera_angle="closeup",
                gpu_info=gpu_info,
                use_gpu_guard=False,
            )
            if (
                not wres.get("ok")
                or not wres.get("rendered")
                or not wres.get("glb_exported")
                or wres.get("returncode", 0) != 0
            ):
                _cleanup_fresh_preview(item, targets, cfg)
                per_asset_results.append({
                    "asset_id": item["asset_id"],
                    "name": item["name"],
                    "strategy": plan.get("strategy"),
                    "worker": wres,
                    "status": "BLENDER_RETRY_FAILED",
                    "commit": {"ok": False, "error": "Skipped vision/commit because the close-up retry did not produce a fresh render and game-ready GLB."},
                })
                continue
            qa = inspect_render_with_vision_model(targets["preview_png"], item["name"])
            print(f"[3D_TEAM] Vision QA (attempt 2): verdict={qa.get('verdict')} | {qa.get('reason')}", flush=True)

        qa_verdict = str(qa.get("verdict", "REJECT")).strip().upper()
        qa_passed = bool(qa.get("ok")) and qa_verdict == "PASS"
        commit = commit_3d_asset_result(
            asset_id=item["asset_id"],
            preview_path=targets["preview_png"],
            vision_verdict=qa_verdict if qa_passed else "REJECT",
            notes=str(qa.get("reason", "")),
            rebuild_gallery=bool(t3d.get("auto_rebuild_gallery", True)),
        )
        if commit.get("ok"):
            _cleanup_fresh_preview(item, targets, cfg)
        record_subagent_memory(
            "visual_qa_judge",
            f"Asset={item['name']} ({item['asset_id']}) | strategy={plan.get('strategy')} | glb={wres.get('glb_exported')} | verdict={qa.get('verdict')} | reason={qa.get('reason')} | commit={commit.get('ok')}",
            status=str(qa.get("verdict", "REJECT")),
        )
        per_asset_results.append({
            "asset_id": item["asset_id"],
            "name": item["name"],
            "strategy": plan.get("strategy"),
            "worker": wres,
            "vision_qa": qa,
            "status": (
                "VISION_QA_REJECTED"
                if not qa_passed
                else "OK" if commit.get("ok") else "ASSET_COMMIT_FAILED"
            ),
            "commit": commit,
            "targets": targets,
        })
    failed_assets = [
        item["asset_id"]
        for item in per_asset_results
        if item.get("status") in {
            "BLENDER_WORKER_FAILED",
            "BLENDER_RETRY_FAILED",
            "VISION_QA_REJECTED",
        }
        or (
            item.get("commit") is not None
            and not item.get("commit", {}).get("ok", False)
        )
    ]
    return {
        "status": "PARTIAL" if failed_assets else "OK",
        "batch_count": batch["count"],
        "failed_asset_ids": failed_assets,
        "assets": per_asset_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Standalone 4-Station 3D Asset Factory SDK Team")
    parser.add_argument("--dry-run", action="store_true", help="Verify Gate, 4 Stations, Hybrid Gateway, and print batch")
    parser.add_argument("--batch", type=int, default=1, help="Number of 3D assets to process")
    parser.add_argument("--station", choices=list(STATION_SPECS.keys()), default=None, help="Run only one station")
    parser.add_argument(
        "--allow-non-commercial",
        action="store_true",
        help="Explicitly allow configured local models for non-commercial R&D only.",
    )
    args = parser.parse_args()

    gate = audit_all_agents_and_quarantine(PROJECT_ROOT)
    if not gate["passed"]:
        print(f"[BLOCKED] Admission Gate FAILED: {gate['violations']}", file=sys.stderr)
        return 1

    cfg = _load_config()
    batch = get_next_relink_or_qa_batch(limit=args.batch)

    if args.dry_run:
        station_summary = {}
        for sname in STATION_SPECS:
            ag = build_station_agent(sname, cfg)
            station_summary[sname] = {
                "toolsets": ag._config.mcp_servers[0].args[-1],
                "base_url": ag._config.base_url,
                "persona": STATION_SPECS[sname]["persona_file"].name,
            }
        print(json.dumps({
            "admission_gate": "PASS",
            "routing_base_url": _resolve_base_url(cfg),
            "stations": station_summary,
            "next_batch_preview": batch,
        }, indent=2, ensure_ascii=False))
        return 0

    vision_active = args.station is None or args.station == "visual_qa_judge"
    vision_route = _resolve_vision_model_route(cfg.get("team_3d_settings", {})) if vision_active else None
    execution_context = build_3d_execution_context(
        cfg,
        station=args.station,
        vision_route=vision_route,
        vision_active=vision_active,
    )

    def _execute(gpu_info: dict[str, Any]) -> dict[str, Any]:
        model_validation = _validate_3d_model_runtime(
            cfg,
            station=args.station,
            execution_context=execution_context,
        )
        result = asyncio.run(
            run_batch(
                args.batch,
                station=args.station,
                gpu_info=gpu_info,
            )
        )
        if result.get("status") != "OK":
            raise RuntimeError(
                "3D team batch completed partially; some assets were not committed. "
                + json.dumps({
                    "failed_asset_ids": result.get("failed_asset_ids", []),
                    "batch_count": result.get("batch_count", 0),
                }, ensure_ascii=False)
            )
        return {
            "batch": result,
            "model_validation": model_validation,
        }

    try:
        orchestrated = run_orchestrated_job(
            "three_d_team_factory",
            _execute,
            allow_non_commercial=args.allow_non_commercial,
            pass_gpu_info=True,
            execution_context={
                **execution_context,
                "non_commercial_opt_in": args.allow_non_commercial,
            },
        )
    except Exception as exc:
        print(
            json.dumps(
                {"ok": False, "state": "JOB_FAILED", "error": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            ),
            file=sys.stderr,
            flush=True,
        )
        return 1

    if not orchestrated.get("ok"):
        print(json.dumps(orchestrated, indent=2, ensure_ascii=False), flush=True)
        return 2

    print(json.dumps(orchestrated.get("result"), indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
