"""Tests for the unified studio launcher readiness contract."""
from __future__ import annotations

import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()
