"""Subagent builders for AutonomousPipeline using google-antigravity SDK."""

from __future__ import annotations

from typing import Any

from google.antigravity import types

from tools.compliance_gate import GATE_FUNCTION_TEXT
from tools.agent_model_runtime import (
    resolve_configured_agent_routing,
    resolve_3d_team_routing,
)
from tools.pbr_tools import (
    find_matching_pbr_materials,
    get_next_relink_or_qa_batch,
    record_subagent_memory,
)
from tools.external_asset_catalog import search_external_asset_catalog
from tools.assetfurnace_tools import (
    assetfurnace_list_assets,
    assetfurnace_list_engines,
    assetfurnace_list_versions,
    assetfurnace_status,
)
from tools.studio_tools import (
    get_studio_health,
    run_legacy_pipeline_step,
    scan_inbox_status,
    update_work_log,
)

MANDATORY_SUBAGENT_HEADER = (
    "MANDATORY CONSTITUTION (AGENTS.md):\n"
    "NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE\n"
    f"{GATE_FUNCTION_TEXT}\n"
    "- Follow agent-memory-systems: update docs/memory/subagents/<name>.md via record_subagent_memory() or update_work_log().\n"
    "- Follow using-superpowers, agy-customizations, agent-tool-builder, and ai-agent-tool-routing.\n"
)

TOOL_REGISTRY = {
    "inbox_curator": [scan_inbox_status, run_legacy_pipeline_step, update_work_log],
    "asset_catalog_researcher": [search_external_asset_catalog, update_work_log],
    "game_design_lead": [search_external_asset_catalog, update_work_log],
    "game_audio_designer": [update_work_log],
    "game_animation_technical_artist": [update_work_log],
    "gameplay_qa_engineer": [get_studio_health, update_work_log],
    "procedural_world_designer": [search_external_asset_catalog, update_work_log],
    "unity_engine_integrator": [get_studio_health, update_work_log],
    "godot_engine_integrator": [get_studio_health, update_work_log],
    "unreal_engine_integrator": [get_studio_health, update_work_log],
    "asset_qa_auditor": [get_studio_health, update_work_log],
    "docs_maintainer": [update_work_log],
    "assetfurnace_observer": [
        assetfurnace_status,
        assetfurnace_list_engines,
        assetfurnace_list_assets,
        assetfurnace_list_versions,
    ],
}

TOOL_REGISTRY_3D = {
    "mesh_uv_inspector": [get_next_relink_or_qa_batch, record_subagent_memory],
    "pbr_material_artist": [find_matching_pbr_materials, record_subagent_memory],
    "lookdev_photographer": [get_studio_health, record_subagent_memory],
    "visual_qa_judge": [get_studio_health, record_subagent_memory],
}


def build_subagents(config: dict[str, Any]) -> list[types.SubagentConfig]:
    """Build enabled core subagents with the resolved provider-pinned model when configured."""
    routing = resolve_configured_agent_routing(config)
    subagents: list[types.SubagentConfig] = []
    for item in config.get("subagents", []):
        if not item.get("enabled", True):
            continue
        name = item["name"]
        base_instr = item.get("system_instructions") or ""
        full_instr = f"{MANDATORY_SUBAGENT_HEADER}\nSubagent Role ({name}):\n{base_instr}".strip()
        selected_model = routing["subagent_models"].get(name)
        skills_paths = item.get("skills_paths") or []
        skills_cfg = (
            types.SubagentOverrideSkillsConfig(skills_paths=skills_paths)
            if skills_paths else None
        )
        subagents.append(
            types.SubagentConfig(
                name=name,
                description=item["description"],
                system_instructions=full_instr,
                model=selected_model,
                capabilities=types.SubagentCapabilities(
                    # Subagents use only their explicitly registered custom tools.
                    enabled_tools=[types.BuiltinTools.FINISH],
                ),
                tools=TOOL_REGISTRY.get(name, [get_studio_health]),
                skills_config=skills_cfg,
            )
        )
    return subagents


def build_3d_team_subagents(config: dict[str, Any]) -> list[types.SubagentConfig]:
    """Build the four 3D station subagents with shared provider-aware model resolution."""
    routing = resolve_3d_team_routing(config)
    subagents: list[types.SubagentConfig] = []
    for item in config.get("team_3d_subagents", []):
        if not item.get("enabled", True):
            continue
        name = item["name"]
        base_instr = item.get("system_instructions") or ""
        full_instr = f"{MANDATORY_SUBAGENT_HEADER}\n3D Factory Role ({name}):\n{base_instr}".strip()
        skills_paths = item.get("skills_paths") or []
        skills_cfg = (
            types.SubagentOverrideSkillsConfig(skills_paths=skills_paths)
            if skills_paths
            else None
        )
        subagents.append(
            types.SubagentConfig(
                name=name,
                description=item["description"],
                system_instructions=full_instr,
                model=routing["station_models"][name],
                capabilities=types.SubagentCapabilities(
                    enabled_tools=[types.BuiltinTools.FINISH],
                ),
                tools=TOOL_REGISTRY_3D.get(name, [record_subagent_memory]),
                skills_config=skills_cfg,
            )
        )
    return subagents
