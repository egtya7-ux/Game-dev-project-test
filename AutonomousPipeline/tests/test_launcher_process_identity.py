"""Regression tests for launcher PID-reuse protection."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from start_all_services import _owned_process_is_current, stop_all_owned_services, stop_service_by_id


class TestOwnedProcessIdentity(unittest.TestCase):
    def test_pid_reuse_with_different_creation_time_is_rejected(self):
        saved = {
            "service": {
                "verified": True,
                "pid": 123,
                "creation_date": "20261207080000.000000+120",
                "executable_path": r"c:\\python\\python.exe",
                "command_line": "python service.py",
            }
        }
        current = {
            "pid": 123,
            "creation_date": "20261207080100.000000+120",
            "executable_path": r"c:\\python\\python.exe",
            "command_line": "python service.py",
        }
        with (
            mock.patch("start_all_services._load_owned_processes", return_value=saved),
            mock.patch("start_all_services._query_process_identity", return_value=current),
        ):
            self.assertFalse(_owned_process_is_current("service", 123))

    def test_matching_process_identity_is_accepted(self):
        identity = {
            "pid": 123,
            "creation_date": "20261207080000.000000+120",
            "executable_path": r"c:\\python\\python.exe",
            "command_line": "python service.py",
        }
        saved = {"service": {"verified": True, **identity}}
        with (
            mock.patch("start_all_services._load_owned_processes", return_value=saved),
            mock.patch("start_all_services._query_process_identity", return_value=identity),
        ):
            self.assertTrue(_owned_process_is_current("service", 123))

    def test_shutdown_skips_legacy_pid_without_verified_identity(self):
        pids = {"legacy_service": 456}
        records = {}
        with (
            mock.patch("start_all_services._load_owned_pids", return_value=dict(pids)),
            mock.patch("start_all_services._load_owned_processes", return_value=dict(records)),
            mock.patch("start_all_services._pid_alive", return_value=True),
            mock.patch("start_all_services._owned_process_is_current", return_value=False),
            mock.patch("start_all_services._save_owned_pids") as save_pids,
            mock.patch("start_all_services._PROCESS_OWNERSHIP.remove_process") as remove_record,
            mock.patch("start_all_services.subprocess.run") as taskkill,
            mock.patch("start_all_services._log"),
            mock.patch("tools.comfyui_service._read_state", return_value=None),
        ):
            result = stop_all_owned_services()

        taskkill.assert_not_called()
        save_pids.assert_called_once_with({"legacy_service": 456})
        remove_record.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertEqual(result["stopped"], [])
        self.assertEqual(result["skipped"], ["legacy_service:456:identity_unverified"])

    def test_single_service_stop_requires_verified_identity(self):
        with (
            mock.patch("start_all_services._load_owned_pids", return_value={"gateway": 789}),
            mock.patch("start_all_services._port_open", return_value=True),
            mock.patch("start_all_services._pid_alive", return_value=True),
            mock.patch("start_all_services._owned_process_is_current", return_value=False),
            mock.patch("start_all_services.subprocess.run") as taskkill,
        ):
            result = stop_service_by_id("gateway")
        taskkill.assert_not_called()
        self.assertFalse(result["ok"])
        self.assertFalse(result["owned"])

    def test_single_service_stop_revalidates_identity_before_taskkill(self):
        with (
            mock.patch("start_all_services._load_owned_pids", return_value={"gateway": 789}),
            mock.patch("start_all_services._port_open", return_value=True),
            mock.patch("start_all_services._pid_alive", return_value=True),
            mock.patch("start_all_services._owned_process_is_current", side_effect=[True, False]),
            mock.patch("start_all_services.subprocess.run") as taskkill,
        ):
            result = stop_service_by_id("gateway")
        taskkill.assert_not_called()
        self.assertFalse(result["ok"])

    def test_bulk_shutdown_retains_ownership_when_taskkill_fails(self):
        failed = mock.Mock(returncode=1, stderr="access denied", stdout="")
        with (
            mock.patch("start_all_services._load_owned_pids", return_value={"gateway": 789}),
            mock.patch("start_all_services._load_owned_processes", return_value={"gateway": {"verified": True}}),
            mock.patch("start_all_services._pid_alive", return_value=True),
            mock.patch("start_all_services._owned_process_is_current", side_effect=[True, True]),
            mock.patch("start_all_services.subprocess.run", return_value=failed) as taskkill,
            mock.patch("start_all_services._save_owned_pids") as save_pids,
            mock.patch("start_all_services._PROCESS_OWNERSHIP.remove_process") as remove_record,
            mock.patch("start_all_services._log"),
        ):
            result = stop_all_owned_services()
        self.assertNotIn("/T", taskkill.call_args.args[0])
        self.assertEqual(result["stopped"], [])
        self.assertEqual(result["skipped"], ["gateway:789:taskkill_failed"])
        save_pids.assert_called_once_with({"gateway": 789})
        remove_record.assert_not_called()


if __name__ == "__main__":
    unittest.main()
