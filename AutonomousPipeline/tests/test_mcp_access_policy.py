"""Tests for default-deny, role-scoped MCP access."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.mcp_access_policy import (
    audit_mcp_access_policy,
    resolve_role_mcp_server,
    role_has_mcp_access,
)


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

    def test_current_policy_passes_startup_admission_audit(self):
        self.assertEqual(audit_mcp_access_policy(self.config), [])

    def test_assethub_role_is_read_only_and_uses_its_own_toolset_environment(self):
        resolved = resolve_role_mcp_server("asset_catalog_researcher", self.config)
        self.assertEqual(resolved["toolsets"], ["search", "details", "sources", "history"])
        self.assertEqual(resolved["args"], [self.config["mcp_servers"]["assethub"]["args"][0]])
        self.assertEqual(resolved["env"]["ASSETHUB_TOOLSETS"], "search,details,sources,history")
        self.assertNotIn("BLENDERWRIGHT_TOOLSETS", resolved["env"])

    def test_assetfurnace_observer_is_read_only_and_has_an_explicit_toolset(self):
        resolved = resolve_role_mcp_server("assetfurnace_observer", self.config)
        self.assertEqual(resolved["toolsets"], ["status", "engines", "assets", "versions"])
        self.assertEqual(
            resolved["args"][-2:],
            ["--toolsets", "status,engines,assets,versions"],
        )
        self.assertEqual(
            resolved["env"]["ASSETFURNACE_READONLY_TOOLSETS"],
            "status,engines,assets,versions",
        )
        self.assertEqual(resolved["env"]["I3D_NO_USAGE"], "1")
        self.assertNotIn("BLENDERWRIGHT_TOOLSETS", resolved["env"])

    def test_startup_audit_rejects_supervisor_mcp_access(self):
        cfg = json.loads(json.dumps(self.config))
        cfg["mcp_access_policy"]["supervisor"]["enabled"] = True

        violations = audit_mcp_access_policy(cfg)

        self.assertTrue(any("Supervisor must remain explicitly MCP-disabled" in item for item in violations))

    def test_startup_audit_rejects_missing_required_role(self):
        cfg = json.loads(json.dumps(self.config))
        del cfg["mcp_access_policy"]["visual_qa_judge"]

        violations = audit_mcp_access_policy(cfg)

        self.assertTrue(any("visual_qa_judge" in item for item in violations))

    def test_startup_audit_rejects_auto_toolsets_before_startup(self):
        cfg = json.loads(json.dumps(self.config))
        cfg["mcp_access_policy"]["mesh_uv_inspector"]["toolsets"] = ["auto"]

        violations = audit_mcp_access_policy(cfg)

        self.assertTrue(any("mesh_uv_inspector" in item and "Unsafe or invalid" in item for item in violations))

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
