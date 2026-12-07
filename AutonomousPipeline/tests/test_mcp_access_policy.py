"""Tests for default-deny, role-scoped MCP access."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.mcp_access_policy import resolve_role_mcp_server, role_has_mcp_access


class TestMcpAccessPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((PROJECT_ROOT / "config.json").read_text(encoding="utf-8"))

    def test_supervisor_is_explicitly_denied_mcp(self):
        self.assertFalse(role_has_mcp_access("supervisor", self.config))
        with self.assertRaises(PermissionError):
            resolve_role_mcp_server("supervisor", self.config)

    def test_unknown_roles_are_denied_by_default(self):
        self.assertFalse(role_has_mcp_access("unregistered_agent", self.config))
        with self.assertRaises(PermissionError):
            resolve_role_mcp_server("unregistered_agent", self.config)

    def test_each_blender_station_receives_only_its_configured_toolsets(self):
        expected = {
            "mesh_uv_inspector": ["scene", "file_ops", "mesh_quality", "uv"],
            "pbr_material_artist": ["scene", "materials", "baking", "file_ops"],
            "lookdev_photographer": ["scene", "lighting", "camera", "rendering", "render_settings"],
            "visual_qa_judge": ["screenshot"],
        }

        for role, toolsets in expected.items():
            with self.subTest(role=role):
                resolved = resolve_role_mcp_server(role, self.config)
                self.assertEqual(resolved["toolsets"], toolsets)
                self.assertEqual(resolved["args"][-2:], ["--toolsets", ",".join(toolsets)])
                self.assertNotIn("auto", resolved["args"])
                self.assertEqual(
                    resolved["env"]["BLENDERWRIGHT_TOOLSETS"],
                    ",".join(toolsets),
                )

    def test_coordinator_toolsets_are_explicit_not_auto(self):
        resolved = resolve_role_mcp_server("3d_factory_coordinator", self.config)

        self.assertTrue(resolved["toolsets"])
        self.assertNotIn("auto", resolved["toolsets"])
        self.assertEqual(resolved["args"][-2], "--toolsets")

    def test_missing_server_definition_fails_closed(self):
        cfg = {
            "mcp_access_policy": {
                "mesh_uv_inspector": {
                    "enabled": True,
                    "server": "missing-server",
                    "toolsets": ["scene"],
                }
            },
            "mcp_servers": {},
        }

        with self.assertRaisesRegex(ValueError, "not defined"):
            resolve_role_mcp_server("mesh_uv_inspector", cfg)

    def test_wildcard_auto_toolset_is_rejected(self):
        cfg = {
            "mcp_access_policy": {
                "mesh_uv_inspector": {
                    "enabled": True,
                    "server": "blenderwright",
                    "toolsets": ["auto"],
                }
            },
            "mcp_servers": {
                "blenderwright": {
                    "name": "blenderwright",
                    "command": "blenderwright",
                    "args": ["--toolsets", "auto"],
                    "env": {},
                }
            },
        }

        with self.assertRaisesRegex(ValueError, "Unsafe or invalid MCP toolset"):
            resolve_role_mcp_server("mesh_uv_inspector", cfg)


if __name__ == "__main__":
    unittest.main()
