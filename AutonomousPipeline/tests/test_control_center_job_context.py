from __future__ import annotations
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "AutonomousPipeline"))
import control_center
from tools import studio_job_runner


class TestControlCenterJobContext(unittest.TestCase):
    def _handler(self):
        handler = object.__new__(control_center.Handler)
        handler.sent = []
        handler._send_json = lambda data, status=200: handler.sent.append((data, status))
        return handler

    def test_asset_job_keeps_gallery_correlation(self):
        handler = self._handler()
        context = {
            "asset_id": "asset-1", "asset_name": "Demo",
            "source_page": "asset_library", "operation": "mesh_optimize",
            "correlation_id": "corr-gallery-1", "dry_run": False,
            "approval_state": "pending",
        }
        with mock.patch.object(studio_job_runner, "_update_job", return_value={}) as update:
            handler._send_job_json(
                {"id": "job-1", "status": "awaiting_approval", "asset_id": "asset-1"},
                {"asset_id": "asset-1", "asset_context": context,
                 "source_page": "asset_library", "correlation_id": "corr-gallery-1"},
                "mesh_optimize",
            )
        fields = update.call_args.kwargs
        self.assertEqual(fields["correlation_id"], "corr-gallery-1")
        self.assertEqual(fields["source_page"], "asset_library")
        self.assertEqual(fields["asset_context"]["asset_id"], "asset-1")
        self.assertEqual(handler.sent[0][0]["correlation_id"], "corr-gallery-1")


    def test_status_process_discovery_uses_one_cim_snapshot(self):
        rows = [
            {"ProcessId": 101, "Name": "python.exe", "CommandLine": "python studio_gallery_server.py"},
            {"ProcessId": 102, "Name": "python.exe", "CommandLine": "python control_center.py"},
            {"ProcessId": 103, "Name": "python.exe", "CommandLine": "python txtai_search_service.py"},
        ]
        with mock.patch.object(control_center.subprocess, "check_output",
                               return_value=__import__("json").dumps(rows)) as check:
            found = control_center._find_service_pids_snapshot()
        self.assertEqual(check.call_count, 1)
        self.assertIn(101, found["gallery_server"])
        self.assertIn(103, found["txtai_search_service"])

    def test_batch_job_preserves_multi_asset_identity(self):
        handler = self._handler()
        with mock.patch.object(studio_job_runner, "_update_job", return_value={}) as update:
            handler._send_job_json(
                {"id": "job-batch", "status": "running"},
                {"asset_ids": ["asset-a", "asset-b"], "source_page": "command_center",
                 "correlation_id": "corr-batch"},
                "batch_queue",
            )
        fields = update.call_args.kwargs
        self.assertEqual(fields["asset_ids"], ["asset-a", "asset-b"])
        self.assertEqual(fields["correlation_id"], "corr-batch")
        self.assertIsNone(fields["asset_id"])


    def test_comfyui_service_start_uses_managed_cu130_launcher(self):
        import start_all_services
        expected = {"ok": True, "started": False, "already_running": True}
        with mock.patch.object(start_all_services, "start_comfyui_managed", return_value=expected) as managed:
            result = control_center.start_service("comfyui_hunyuan3d")
        managed.assert_called_once_with()
        self.assertEqual(result, expected)

    def test_comfyui_service_stop_uses_queue_aware_manager(self):
        import start_all_services
        expected = {"ok": False, "stopped": False, "message": "QUEUE_NOT_EMPTY"}
        with mock.patch.object(start_all_services, "stop_comfyui_managed", return_value=expected) as managed:
            result = control_center.stop_service("comfyui_hunyuan3d")
        managed.assert_called_once_with()
        self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
