"""Regression tests for fail-closed inbox automation policy."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import studio_tools
from tools.inbox_policy import inbox_auto_processing_enabled
from workflows import studio_cycle
import control_center


class TestInboxAutomationPolicy(unittest.TestCase):
    def test_missing_or_disabled_flag_never_enables_automatic_processing(self) -> None:
        self.assertFalse(inbox_auto_processing_enabled({}))
        self.assertFalse(inbox_auto_processing_enabled([]))  # type: ignore[arg-type]
        self.assertFalse(inbox_auto_processing_enabled({"workflows": {}}))
        self.assertFalse(
            inbox_auto_processing_enabled({"workflows": {"auto_run_inbox_on_new_items": False}})
        )

    def test_only_explicit_boolean_true_enables_automatic_processing(self) -> None:
        self.assertTrue(
            inbox_auto_processing_enabled({"workflows": {"auto_run_inbox_on_new_items": True}})
        )
        self.assertFalse(
            inbox_auto_processing_enabled({"workflows": {"auto_run_inbox_on_new_items": "true"}})
        )

    def test_maintenance_cycle_reports_inbox_without_running_mutating_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pipe_dir = Path(td)
            (pipe_dir / "gpu.lock").write_text("test-lock", encoding="utf-8")
            cfg = {
                "paths": {"pipeline_dir": str(pipe_dir)},
                "workflows": {"auto_run_inbox_on_new_items": False},
            }

            with mock.patch.object(studio_cycle, "_run_script") as run_script:
                result = studio_cycle.run_maintenance_cycle(cfg, inbox_count=3)

            run_script.assert_not_called()
            self.assertEqual(result["status"], "WAITING_APPROVAL")
            self.assertEqual(
                result["steps"][0]["status"],
                "SKIPPED_MANUAL_REVIEW_REQUIRED",
            )
            self.assertEqual(result["steps"][0]["items_detected"], 3)

    def test_control_center_internal_worker_also_fails_closed(self) -> None:
        with mock.patch.object(control_center, "inbox_auto_processing_enabled", return_value=False):
            control_center._run_dispatch_worker("inbox", batch_size=1)

        job = control_center.DISPATCH_JOBS["inbox"]
        self.assertEqual(job["status"], "waiting_approval")
        self.assertIn("معطلة", job["message"])

    def test_inbox_scan_reports_monitor_only_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = {
                "paths": {"inbox_dir": td},
                "workflows": {"auto_run_inbox_on_new_items": False},
            }
            with mock.patch.object(studio_tools, "_load_config", return_value=cfg):
                result = studio_tools.scan_inbox_status()

        self.assertTrue(result["exists"])
        self.assertFalse(result["auto_processing_enabled"])
        self.assertEqual(result["automation_mode"], "monitor_only")

    def test_supervisor_tool_blocks_inbox_mutating_scripts_when_disabled(self) -> None:
        with (
            mock.patch.object(
                studio_tools,
                "_load_config",
                return_value={"workflows": {"auto_run_inbox_on_new_items": False}},
            ),
            mock.patch.object(studio_tools.subprocess, "run") as run_script,
        ):
            result = studio_tools.run_legacy_pipeline_step("fast_pipeline.py")

        run_script.assert_not_called()
        self.assertEqual(result["status"], "BLOCKED_MANUAL_REVIEW_REQUIRED")

    def test_control_center_direct_inbox_dispatch_requires_explicit_opt_in(self) -> None:
        with mock.patch.object(control_center, "inbox_auto_processing_enabled", return_value=False):
            result = control_center.dispatch_track("inbox", batch_size=1)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "WAITING_APPROVAL")
        self.assertIn("معطلة افتراضياً", result["error"])

    def test_supervisor_tool_keeps_non_inbox_scripts_available(self) -> None:
        cfg = {
            "paths": {"pipeline_dir": r"G:\\Games-dev\\Assets\\_Pipeline"},
            "workflows": {
                "auto_run_inbox_on_new_items": False,
                "allowed_legacy_scripts": ["studio_folder_audit.py"],
            },
        }
        with (
            mock.patch.object(studio_tools, "_load_config", return_value=cfg),
            mock.patch.object(studio_tools.Path, "is_file", return_value=True),
            mock.patch.object(
                studio_tools.subprocess,
                "run",
                return_value=mock.Mock(returncode=0, stdout="", stderr=""),
            ) as run_script,
        ):
            result = studio_tools.run_legacy_pipeline_step("studio_folder_audit.py")

        run_script.assert_called_once()
        self.assertEqual(result["status"], "OK")


if __name__ == "__main__":
    unittest.main()
