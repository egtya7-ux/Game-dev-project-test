"""Mandatory Admission & Compliance Gate for AutonomousPipeline agents & tools."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

IRON_LAW_TEXT = "NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE"

GATE_FUNCTION_TEXT = """NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

BEFORE claiming any status or expressing satisfaction:
1. IDENTIFY: What command proves this claim?
2. RUN: Execute the FULL command (fresh, complete)
3. READ: Full output, check exit code, count failures
4. VERIFY: Does output confirm the claim?
   - If NO: State actual status with evidence
   - If YES: State claim WITH evidence
5. ONLY THEN: Make the claim
Skip any step = lying, not verifying"""

REQUIRED_SKILLS = (
    "verification-before-completion",
    "agent-memory-systems",
    "using-superpowers",
    "agy-customizations",
    "agent-tool-builder",
    "ai-agent-tool-routing",
)

from tools.mcp_access_policy import audit_mcp_access_policy


QUARANTINED_LEGACY_NAMES = {
    "autonomous_studio_daemon.py",
    "studio_5h_worker.py",
    "hermes_lookdev_swarm.py",
}


def audit_all_agents_and_quarantine(project_root: Path) -> dict[str, Any]:
    """Verify every active agent, subagent, tool, and memory log meets AGENTS.md minimum bar."""
    violations: list[str] = []
    cfg_path = project_root / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    # 0. Role-scoped MCP admission (default deny; validate before agents are built)
    violations.extend(audit_mcp_access_policy(cfg))

    # 1. Supervisor check
    sup_src = (project_root / "supervisor.py").read_text(encoding="utf-8")
    if IRON_LAW_TEXT not in sup_src:
        violations.append("supervisor.py missing verbatim verification-before-completion Iron Law")
    if "compliance_gate" not in sup_src:
        violations.append("supervisor.py does not enforce compliance_gate before running")

    # 2. Subagents check (config + memory files + builder)
    sub_src = (project_root / "agents" / "subagents.py").read_text(encoding="utf-8")
    if IRON_LAW_TEXT not in sub_src:
        violations.append("agents/subagents.py missing verbatim Iron Law injection")

    memory_root = project_root.parent / "docs" / "memory" / "subagents"
    for group_key in ("subagents", "team_3d_subagents"):
        for sub in cfg.get(group_key, []):
            if not sub.get("enabled", True):
                continue
            name = sub["name"]
            if not (memory_root / f"{name}.md").is_file():
                violations.append(f"Subagent '{name}' missing memory log at docs/memory/subagents/{name}.md")
            for sp in sub.get("skills_paths", []):
                if not Path(sp).exists():
                    violations.append(f"Subagent '{name}' references missing skill path: {sp}")

    # 3. Tool schema & docstring check (agent-tool-builder)
    from agents.subagents import TOOL_REGISTRY, TOOL_REGISTRY_3D

    for reg in (TOOL_REGISTRY, TOOL_REGISTRY_3D):
        for sub_name, funcs in reg.items():
            if not funcs:
                violations.append(f"Subagent '{sub_name}' has empty TOOL_REGISTRY")
            for fn in funcs:
                if not (inspect.getdoc(fn) or "").strip():
                    violations.append(f"Tool '{fn.__name__}' missing docstring")
                sig = inspect.signature(fn)
                if sig.return_annotation is inspect.Signature.empty:
                    violations.append(f"Tool '{fn.__name__}' missing return type annotation")

    # 4. Quarantined legacy scripts must not be in allowlist or active _Pipeline root
    allowed = set(cfg.get("workflows", {}).get("allowed_legacy_scripts", []))
    bad_allowed = sorted(allowed & QUARANTINED_LEGACY_NAMES)
    if bad_allowed:
        violations.append(f"Quarantined scripts present in config.json allowlist: {bad_allowed}")

    pipe_dir = Path(cfg["paths"]["pipeline_dir"])
    for qname in sorted(QUARANTINED_LEGACY_NAMES):
        if (pipe_dir / qname).exists():
            violations.append(f"Non-compliant legacy script not quarantined: {pipe_dir / qname}")

    return {"passed": len(violations) == 0, "violations": violations}
