from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from google.antigravity import types

from supervisor import (
    _chat_response_summary,
    _json_for_prompt,
    build_supervisor_agent,
    load_config,
    write_status_and_audit,
)


class TestSupervisorPathSerialization(unittest.TestCase):
    def test_chat_response_text_accessor_is_awaited(self):
        class FakeResponse:
            async def text(self):
                return "local model response"

        self.assertEqual(
            asyncio.run(_chat_response_summary(FakeResponse())),
            "local model response",
        )

    def test_prompt_snapshot_serializes_windows_paths_as_strings(self):
        root = Path(r"G:\Games-dev\Assets")
        encoded = _json_for_prompt({"asset_root": root, "nested": {"cache": root / "cache"}})
        decoded = json.loads(encoded)
        self.assertEqual(decoded["asset_root"], str(root))
        self.assertEqual(decoded["nested"]["cache"], str(root / "cache"))

    def test_status_and_audit_files_serialize_nested_windows_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            audit_path = Path(temp_dir) / "supervisor_audit.jsonl"
            status_path = Path(temp_dir) / "supervisor_status.json"
            cfg = {
                "runtime": {
                    "audit_file": str(audit_path),
                    "status_file": str(status_path),
                }
            }
            asset_root = Path(r"G:\Games-dev\Assets")
            cycle = {
                "status": "OK",
                "health": {"assets_root": asset_root},
                "agent_summary": "serialization verified",
            }

            write_status_and_audit(cfg, cycle)

            audit_record = json.loads(audit_path.read_text(encoding="utf-8").splitlines()[0])
            status_record = json.loads(status_path.read_text(encoding="utf-8"))
            self.assertEqual(audit_record["health"]["assets_root"], str(asset_root))
            self.assertEqual(status_record["health"]["assets_root"], str(asset_root))


    def test_supervisor_builtin_tools_are_explicitly_least_privilege(self):
        agent = build_supervisor_agent(load_config())
        enabled = set(agent._config.capabilities.enabled_tools)
        self.assertEqual(
            enabled,
            {types.BuiltinTools.INVOKE_SUBAGENT, types.BuiltinTools.FINISH},
        )
        self.assertTrue(agent._config.capabilities.enable_subagents)
        self.assertNotIn(types.BuiltinTools.RUN_COMMAND, enabled)
        self.assertNotIn(types.BuiltinTools.VIEW_FILE, enabled)
        self.assertNotIn(types.BuiltinTools.CREATE_FILE, enabled)
        self.assertNotIn(types.BuiltinTools.EDIT_FILE, enabled)

    def test_all_supervisor_subagents_use_custom_tools_only(self):
        agent = build_supervisor_agent(load_config())
        for subagent in agent._config.subagents:
            self.assertEqual(
                list(subagent.capabilities.enabled_tools),
                [types.BuiltinTools.FINISH],
                msg=subagent.name,
            )


if __name__ == "__main__":
    unittest.main()
