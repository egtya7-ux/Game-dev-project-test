"""Read-only MCP bridge for the standalone AssetFurnace worker.

Only status, engine catalog, asset listing and version inspection are exposed.
This bridge never starts the studio, creates assets, downloads models, installs
backends/add-ons, changes assets, or deletes files.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("ASSETFURNACE_ROOT", r"G:\Games-dev\Tools\AssetFurnace")).resolve()
if not ROOT.is_dir():
    raise RuntimeError(f"AssetFurnace root is unavailable: {ROOT}")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from image_to_3dlab import __version__  # noqa: E402
from image_to_3dlab.mcp_server import (  # noqa: E402
    Studio,
    StudioError,
    list_assets as _list_assets,
    list_engines as _list_engines,
    list_versions as _list_versions,
    status as _status,
)
from mcp.server.mcpserver import MCPServer  # noqa: E402

ALLOWED_TOOLSETS = frozenset({"status", "engines", "assets", "versions"})
BASE_URL = os.environ.get("ASSETFURNACE_URL", "http://127.0.0.1:8777")


def _refuse_start() -> None:
    raise StudioError(
        "AssetFurnace is not running. Start it from its desktop launcher; "
        "the read-only bridge will not start services or install anything."
    )


STUDIO = Studio(BASE_URL, start=_refuse_start)


def _require_running() -> Studio:
    if not STUDIO._alive():
        raise StudioError(
            "ASSETFURNACE_STUDIO_NOT_RUNNING: open AssetFurnace from its desktop launcher first."
        )
    return STUDIO


def _safe(call):
    try:
        return call()
    except StudioError as exc:
        return {"error": str(exc)}


def parse_toolsets(argv: list[str] | None = None) -> list[str]:
    parser = argparse.ArgumentParser(prog="assetfurnace-readonly-mcp")
    parser.add_argument("--toolsets", required=True)
    args = parser.parse_args(argv)
    selected = [item.strip() for item in args.toolsets.split(",") if item.strip()]
    env_selected = [
        item.strip()
        for item in os.environ.get("ASSETFURNACE_READONLY_TOOLSETS", "").split(",")
        if item.strip()
    ]
    if not selected or selected != env_selected:
        raise SystemExit("MCP toolsets must exactly match ASSETFURNACE_READONLY_TOOLSETS.")
    if len(selected) != len(set(selected)) or not set(selected).issubset(ALLOWED_TOOLSETS):
        raise SystemExit("Only status,engines,assets,versions are allowed; wildcard/auto is denied.")
    return selected


def build_server(toolsets: list[str]) -> MCPServer:
    server = MCPServer(
        "assetfurnace-readonly",
        title="AssetFurnace Read-only Observer",
        version=__version__,
        instructions=(
            "Read-only inspection only. You may inspect service status, available engines, "
            "existing assets and their versions. Never create, continue, cancel, install, "
            "download, rename, hide, delete, or modify anything."
        ),
    )

    if "status" in toolsets:
        @server.tool(name="status", structured_output=False)
        def tool_status() -> dict[str, Any]:
            """Inspect whether the local AssetFurnace studio is already running and its readiness."""
            return _safe(lambda: _status(_require_running()))

    if "engines" in toolsets:
        @server.tool(name="engines", structured_output=False)
        def tool_engines() -> dict[str, Any]:
            """List installed/available image and 3D engines without installing or downloading them."""
            return _safe(lambda: {"engines": _list_engines(_require_running())})

    if "assets" in toolsets:
        @server.tool(name="assets", structured_output=False)
        def tool_assets(search: str = "", kind: str | None = None, limit: int = 20) -> dict[str, Any]:
            """Read the existing AssetFurnace library; this tool never changes asset records or files."""
            return _safe(lambda: _list_assets(_require_running(), search=search, kind=kind, limit=limit))

    if "versions" in toolsets:
        @server.tool(name="versions", structured_output=False)
        def tool_versions(asset_id: str) -> dict[str, Any]:
            """Inspect all existing versions of one asset without changing the selected/main version."""
            return _safe(lambda: _list_versions(_require_running(), asset_id=asset_id))

    return server


def main(argv: list[str] | None = None) -> int:
    selected = parse_toolsets(argv)
    build_server(selected).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
