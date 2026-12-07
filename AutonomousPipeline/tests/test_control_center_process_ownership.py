"""Regression tests for Control Center process ownership enforcement."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from control_center import _control_center_owns_current_process, stop_service


class TestControlCenterProcessOwnership(unittest.TestCase):
    def test_pid_reuse_or_changed_command_line_is_rejected(self):
        record = {
            "verified": True,
            "pid": 321,
            "creation_date": "20261207080000.000000+120",
            "executable_path": r"c:\python\python.exe",
            "command_line": "python old_service.py",
        }
        current = {
            "pid": 321,
            "creation_date": "20261207080000.000000+120",
            "executable_path": r"c:\python\python.exe",
            "command_line": "python unrelated.py",
        }
        with (
            mock.patch("control_center._load_control_center_ownership", return_value={"hybrid_gateway": record}),
            mock.patch("control_center._query_process_identity", return_value=current),
        ):
            owned, pid = _control_center_owns_current_process("hybrid_gateway")
        self.assertFalse(owned)
        self.assertEqual(pid, 321)

    def test_stop_does_not_kill_unowned_or_unverifiable_service(self):
        with (
            mock.patch("control_center._control_center_owns_current_process", return_value=(False, 654)),
            mock.patch("control_center.subprocess.run") as taskkill,
        ):
            result = stop_service("hybrid_gateway")
        taskkill.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertFalse(result["owned"])

    def test_matching_process_identity_is_owned(self):
        identity = {
            "pid": 321,
            "creation_date": "20261207080000.000000+120",
            "executable_path": r"c:\python\python.exe",
            "command_line": "python service.py",
        }
        with (
            mock.patch("control_center._load_control_center_ownership", return_value={
                "hybrid_gateway": {"verified": True, **identity}
            }),
            mock.patch("control_center._query_process_identity", return_value=identity),
        ):
            owned, pid = _control_center_owns_current_process("hybrid_gateway")
        self.assertTrue(owned)
        self.assertEqual(pid, 321)

    def test_stop_revalidates_identity_before_taskkill(self):
        with (
            mock.patch("control_center._control_center_owns_current_process", side_effect=[(True, 321), (False, 321)]),
            mock.patch("control_center.subprocess.run") as taskkill,
        ):
            result = stop_service("hybrid_gateway")
        taskkill.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertFalse(result["owned"])


if __name__ == "__main__":
    unittest.main()
