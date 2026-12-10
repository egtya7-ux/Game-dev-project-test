"""Tests for the unified studio launcher readiness contract."""
from __future__ import annotations

import sys
import unittest
from unittest import mock
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import start_all_services


class TestStartupReadinessSummary(unittest.TestCase):
    def test_all_required_services_ready_returns_success(self):
        checks = {
            "control_center": True,
            "hybrid_gateway": True,
            "gallery": True,
            "txtai_search": True,
            "watchdog_inbox": True,
            "supervisor": True,
        }
        result = start_all_services._summarize_readiness(checks)
        self.assertTrue(result["ok"])
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["checks"], checks)

    def test_any_missing_core_service_prevents_success(self):
        checks = {
            "control_center": True,
            "hybrid_gateway": False,
            "gallery": True,
            "txtai_search": True,
            "watchdog_inbox": True,
            "supervisor": True,
        }
        result = start_all_services._summarize_readiness(checks)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failed"], ["hybrid_gateway"])

    def test_requested_optional_service_becomes_required_for_that_launch(self):
        checks = {
            "control_center": True,
            "hybrid_gateway": True,
            "gallery": True,
            "txtai_search": True,
            "watchdog_inbox": True,
            "supervisor": True,
            "comfyui": False,
        }
        result = start_all_services._summarize_readiness(checks)
        self.assertFalse(result["ok"])
        self.assertEqual(result["failed"], ["comfyui"])



    def test_process_match_does_not_count_its_own_powershell_query(self):
        with mock.patch.object(start_all_services.subprocess, "check_output", return_value="4242") as check:
            self.assertTrue(start_all_services._proc_running("txtai_search_service.py"))
        command = check.call_args.args[0][3]
        self.assertIn("Name -notin @('powershell.exe','pwsh.exe')", command)

    def test_watchdog_is_disabled_until_manual_approval_guard_is_present(self):
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "AutonomousPipeline"
            pipeline = root / "Assets" / "_Pipeline"
            (project / "tools").mkdir(parents=True)
            pipeline.mkdir(parents=True)
            policy = project / "tools" / "inbox_policy.py"
            watchdog = pipeline / "watchdog_inbox.py"

            with (
                mock.patch.object(start_all_services, "PROJECT_ROOT", project),
                mock.patch.object(start_all_services, "ASSETS_PIPE", pipeline),
            ):
                self.assertFalse(start_all_services._watchdog_manual_approval_guard_present())
                policy.write_text("# manual approval policy", encoding="utf-8")
                watchdog.write_text("print('legacy watchdog')", encoding="utf-8")
                self.assertFalse(start_all_services._watchdog_manual_approval_guard_present())
                watchdog.write_text(
                    "from tools.inbox_policy import inbox_auto_processing_enabled\n",
                    encoding="utf-8",
                )
                self.assertTrue(start_all_services._watchdog_manual_approval_guard_present())


if __name__ == "__main__":
    unittest.main()
