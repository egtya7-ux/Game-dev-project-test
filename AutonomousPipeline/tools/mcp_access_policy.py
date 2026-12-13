"""Fail-closed, role-scoped MCP server configuration.

MCP servers provide tools/context; model provider selection is handled separately.
Every agent role must receive an explicit server and a narrow toolset allowlist.
"""

from __future__ import annotations

from typing import Any


def resolve_role_mcp_server(role: str, config: dict[str, Any]) -> dict[str, Any]:
    """Build a role-scoped stdio server config; deny unknown or disabled roles."""
    access = config.get("mcp_access_policy", {})
    if not isinstance(access, dict):
        raise ValueError("mcp_access_policy must be an object.")

    role_policy = access.get(role)
    if not isinstance(role_policy, dict) or role_policy.get("enabled") is not True:
        raise PermissionError(f"MCP access is not explicitly enabled for role '{role}'.")

    server_name = role_policy.get("server")
    raw_toolsets = role_policy.get("toolsets")
    if not isinstance(server_name, str) or not server_name.strip():
        raise ValueError(f"MCP server is missing for role '{role}'.")
    if not isinstance(raw_toolsets, list) or not raw_toolsets:
        raise ValueError(f"An explicit non-empty MCP toolset allowlist is required for role '{role}'.")

    toolsets: list[str] = []
    for item in raw_toolsets:
        if not isinstance(item, str):
            raise ValueError(f"Invalid MCP toolset in role '{role}'.")
        name = item.strip()
        if not name or name.lower() == "auto" or not name.replace("_", "").replace("-", "").isalnum():
            raise ValueError(f"Unsafe or invalid MCP toolset '{item}' in role '{role}'.")
        if name not in toolsets:
            toolsets.append(name)

    servers = config.get("mcp_servers", {})
    server_config = servers.get(server_name) if isinstance(servers, dict) else None
    if not isinstance(server_config, dict):
        raise ValueError(f"MCP server '{server_name}' is not defined in config.mcp_servers.")

    command = server_config.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ValueError(f"MCP server '{server_name}' has no executable command.")

    # Remove any broad or inherited toolset argument and replace it with this role's list.
    base_args = server_config.get("args", [])
    if not isinstance(base_args, list) or not all(isinstance(arg, str) for arg in base_args):
        raise ValueError(f"MCP server '{server_name}' args must be a list of strings.")
    clean_args: list[str] = []
    skip_next = False
    for arg in base_args:
        if skip_next:
            skip_next = False
            continue
        if arg == "--toolsets":
            skip_next = True
            continue
        clean_args.append(arg)

    toolsets_arg = ",".join(toolsets)
    args = clean_args
    if server_config.get("pass_toolsets_arg", True):
        args += ["--toolsets", toolsets_arg]
    env = dict(server_config.get("env") or {})
    toolsets_env_var = server_config.get("toolsets_env_var", "BLENDERWRIGHT_TOOLSETS")
    if not isinstance(toolsets_env_var, str) or not toolsets_env_var.isidentifier():
        raise ValueError(f"Invalid toolsets_env_var for MCP server '{server_name}'.")
    env[toolsets_env_var] = toolsets_arg

    return {
        "name": str(server_config.get("name") or server_name),
        "command": command,
        "args": args,
        "env": env,
        "toolsets": toolsets,
    }


REQUIRED_MCP_AGENT_ROLES = (
    "3d_factory_coordinator",
    "mesh_uv_inspector",
    "pbr_material_artist",
    "lookdev_photographer",
    "visual_qa_judge",
    "assetfurnace_observer",
)


def audit_mcp_access_policy(config: dict[str, Any]) -> list[str]:
    """Validate required role permissions before any agent process is admitted."""
    violations: list[str] = []
    if not isinstance(config, dict):
        return ["MCP access policy config must be an object."]

    access = config.get("mcp_access_policy")
    if not isinstance(access, dict):
        return ["config.mcp_access_policy is missing or is not an object."]

    supervisor_policy = access.get("supervisor")
    if not isinstance(supervisor_policy, dict) or supervisor_policy.get("enabled") is not False:
        violations.append("Supervisor must remain explicitly MCP-disabled.")

    for role in REQUIRED_MCP_AGENT_ROLES:
        role_policy = access.get(role)
        if not isinstance(role_policy, dict) or role_policy.get("enabled") is not True:
            violations.append(f"Required MCP role '{role}' must be explicitly enabled.")
            continue
        try:
            resolve_role_mcp_server(role, config)
        except (PermissionError, ValueError, TypeError) as exc:
            violations.append(f"MCP role '{role}' has invalid access configuration: {exc}")

    return violations


def role_has_mcp_access(role: str, config: dict[str, Any]) -> bool:
    """Return True only for a role with an explicit enabled MCP policy."""
    access = config.get("mcp_access_policy", {})
    if not isinstance(access, dict):
        return False
    role_policy = access.get(role)
    return isinstance(role_policy, dict) and role_policy.get("enabled") is True
