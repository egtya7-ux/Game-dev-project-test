"""Tests for the shared owner-scoped process ownership registry."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.process_ownership import (
    ProcessOwnershipError,
    ProcessOwnershipRegistry,
)


class TestProcessOwnershipRegistry(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.logs = self.root / "logs"
        self.logs.mkdir()
        self.registry = ProcessOwnershipRegistry(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_migrates_both_legacy_files_without_owner_collision(self):
        launcher = {
            "hybrid_gateway": {
                "verified": True,
                "pid": 111,
                "creation_date": "created-a",
                "executable_path": r"c:\python\python.exe",
                "command_line": "python gateway.py",
            }
        }
        control_center = {
            "hybrid_gateway": {
                "verified": True,
                "pid": 222,
                "creation_date": "created-b",
                "executable_path": r"c:\python\python.exe",
                "command_line": "python gateway.py",
            }
        }
        (self.logs / "studio_owned_processes.json").write_text(json.dumps(launcher), encoding="utf-8")
        (self.logs / "control_center_owned_processes.json").write_text(json.dumps(control_center), encoding="utf-8")

        self.assertEqual(self.registry.read_owner("launcher"), launcher)
        self.assertEqual(self.registry.read_owner("control_center"), control_center)
        migrated = json.loads((self.logs / "process_ownership.json").read_text(encoding="utf-8"))
        self.assertEqual(migrated["owners"]["launcher"]["hybrid_gateway"]["pid"], 111)
        self.assertEqual(migrated["owners"]["control_center"]["hybrid_gateway"]["pid"], 222)
        self.assertTrue((self.logs / "studio_owned_processes.json").exists())
        self.assertTrue((self.logs / "control_center_owned_processes.json").exists())

    def test_same_service_key_is_isolated_by_owner(self):
        launcher = {"pid": 111, "creation_date": "a", "executable_path": "x", "command_line": "one"}
        control_center = {"pid": 222, "creation_date": "b", "executable_path": "y", "command_line": "two"}
        self.assertTrue(self.registry.record_process("launcher", "gateway", 111, launcher))
        self.assertTrue(self.registry.record_process("control_center", "gateway", 222, control_center))

        self.assertEqual(self.registry.read_owner("launcher")["gateway"]["pid"], 111)
        self.assertEqual(self.registry.read_owner("control_center")["gateway"]["pid"], 222)
        self.assertTrue(self.registry.remove_process("launcher", "gateway", expected_pid=111))
        self.assertNotIn("gateway", self.registry.read_owner("launcher"))
        self.assertIn("gateway", self.registry.read_owner("control_center"))

    def test_identity_mismatch_and_pid_reuse_fail_closed(self):
        identity = {
            "pid": 123,
            "creation_date": "created-original",
            "executable_path": r"c:\python\python.exe",
            "command_line": "python service.py",
        }
        self.registry.record_process("launcher", "service", 123, identity)
        changed = {**identity, "creation_date": "created-later"}
        with mock.patch("tools.process_ownership.query_windows_process_identity", return_value=changed):
            owned, pid = self.registry.owns_current_process("launcher", "service")
        self.assertFalse(owned)
        self.assertEqual(pid, 123)

    def test_exact_identity_is_accepted(self):
        identity = {
            "pid": 456,
            "creation_date": "created",
            "executable_path": r"c:\python\python.exe",
            "command_line": "python service.py",
        }
        self.registry.record_process("control_center", "service", 456, identity)
        with mock.patch("tools.process_ownership.query_windows_process_identity", return_value=identity):
            owned, pid = self.registry.owns_current_process("control_center", "service")
        self.assertTrue(owned)
        self.assertEqual(pid, 456)

    def test_unverifiable_identity_is_stored_but_never_owned(self):
        self.assertFalse(self.registry.record_process("launcher", "service", 789, None))
        owned, pid = self.registry.owns_current_process("launcher", "service")
        self.assertFalse(owned)
        self.assertIsNone(pid)

    def test_incomplete_identity_is_not_marked_verified(self):
        incomplete = {
            "pid": 790,
            "creation_date": "created",
            "executable_path": r"c:\\python\\python.exe",
            "command_line": "",
        }
        self.assertFalse(self.registry.record_process("launcher", "service", 790, incomplete))
        record = self.registry.read_owner("launcher")["service"]
        self.assertIs(record["verified"], False)
        self.assertEqual(record["pid"], 790)

    def test_remove_process_is_pid_guarded_and_preserves_concurrent_records(self):
        first = {"pid": 801, "creation_date": "a", "executable_path": "x", "command_line": "one"}
        second = {"pid": 802, "creation_date": "b", "executable_path": "y", "command_line": "two"}
        self.registry.record_process("launcher", "first", 801, first)
        self.registry.record_process("launcher", "second", 802, second)
        self.assertFalse(self.registry.remove_process("launcher", "first", expected_pid=999))
        self.assertTrue(self.registry.remove_process("launcher", "first", expected_pid=801))
        self.assertEqual(set(self.registry.read_owner("launcher")), {"second"})

    def test_corrupt_central_registry_fails_closed(self):
        (self.logs / "process_ownership.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(ProcessOwnershipError):
            self.registry.read_owner("launcher")

    def test_owner_replacement_preserves_other_namespaces(self):
        self.registry.replace_owner("launcher", {"one": {"verified": False, "pid": 1}})
        self.registry.replace_owner("control_center", {"two": {"verified": False, "pid": 2}})
        self.registry.replace_owner("launcher", {"three": {"verified": False, "pid": 3}})
        self.assertEqual(list(self.registry.read_owner("launcher")), ["three"])
        self.assertEqual(list(self.registry.read_owner("control_center")), ["two"])

    def test_registry_write_is_atomic_and_leaves_no_temp_artifacts(self):
        self.registry.replace_owner("launcher", {"service": {"verified": False, "pid": 1}})
        self.assertTrue((self.logs / "process_ownership.json").is_file())
        self.assertEqual(list(self.logs.glob("process_ownership.*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
