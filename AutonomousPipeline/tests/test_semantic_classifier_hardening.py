"""Safety and observability tests for semantic asset classification."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
import sys
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import semantic_classifier as classifier
from tools.resource_orchestrator import preflight_check


class TestSemanticClassifierHardening(unittest.TestCase):
    def test_filename_fallback_is_explicitly_not_visual_evidence(self):
        with patch.object(classifier.urllib.request, "urlopen", side_effect=OSError("gateway offline")):
            result = classifier._gateway_text_fallback("military_helmet_pack", kind="3d")
        self.assertTrue(result["ok"])  # The fallback operation completed.
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["classification_basis"], "filename_text_only")
        self.assertFalse(result["visual_evidence"])

    def test_filename_fallback_cannot_be_persisted_as_visual_retag(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "knowledge.db"
            conn = sqlite3.connect(db_path)
            conn.execute("""CREATE TABLE assets (
                asset_id TEXT PRIMARY KEY, name TEXT, preview_rel TEXT,
                manual_user_locked INTEGER DEFAULT 0, themes_json TEXT, role TEXT
            )""")
            conn.execute(
                "INSERT INTO assets(asset_id,name,preview_rel,themes_json,role) VALUES(?,?,?,?,?)",
                ("asset-1", "military_helmet_pack", "preview.png", "[]", "old-role"),
            )
            conn.commit()
            conn.close()

            fallback = {
                "ok": True, "fallback_used": True,
                "classification_basis": "filename_text_only", "visual_evidence": False,
                "top_theme": "Military/Tactical", "top_role": "helmet",
                "all_themes": [("Military/Tactical", 0.5)],
            }
            with patch.object(classifier, "classify_image_siglip2", return_value=fallback):
                result = classifier.fix_asset_tags_in_db("asset-1", db_path=db_path)

            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "NON_VISUAL_FALLBACK_NOT_PERSISTED")
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT themes_json, role FROM assets WHERE asset_id='asset-1'").fetchone()
            conn.close()
            self.assertEqual(row, ("[]", "old-role"))

    def test_visual_suggestion_requires_explicit_approval_before_database_write(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "knowledge.db"
            conn = sqlite3.connect(db_path)
            conn.execute("""CREATE TABLE assets (
                asset_id TEXT PRIMARY KEY, name TEXT, preview_rel TEXT,
                manual_user_locked INTEGER DEFAULT 0, themes_json TEXT, role TEXT
            )""")
            conn.execute(
                "INSERT INTO assets(asset_id,name,preview_rel,themes_json,role) VALUES(?,?,?,?,?)",
                ("asset-2", "armored soldier", "preview.png", '["old"]', "old-role"),
            )
            conn.commit()
            conn.close()

            visual_suggestion = {
                "ok": True, "fallback_used": False, "visual_evidence": True,
                "classification_basis": "actual_image_pixels",
                "top_theme": "Military/Tactical", "top_role": "military/tactical character",
                "all_themes": [("Military/Tactical", 0.82), ("Sci-Fi", 0.10)],
            }
            with patch.object(classifier, "classify_image_siglip2", return_value=visual_suggestion):
                result = classifier.fix_asset_tags_in_db("asset-2", db_path=db_path)

            self.assertTrue(result["ok"])
            self.assertEqual(result["state"], "REVIEW_REQUIRED")
            self.assertFalse(result["persisted"])
            self.assertEqual(result["reason"], "HUMAN_APPROVAL_REQUIRED")
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT themes_json, role FROM assets WHERE asset_id='asset-2'").fetchone()
            conn.close()
            self.assertEqual(row, ('["old"]', "old-role"))

    def test_semantic_workloads_have_resource_profiles_and_license_metadata(self):
        resources = {
            "vram_free_mb": 0, "ram_free_mb": 8192,
            "gpu_lock_held": False, "unity_port_open": False,
        }
        for workload_id, expected_license in (
            ("semantic_siglip2", "Apache-2.0"),
            ("semantic_clap", "Apache-2.0"),
        ):
            with self.subTest(workload_id=workload_id):
                result = preflight_check(workload_id, resources=resources)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["profile"]["model_license"].split(" ")[0], expected_license)
                self.assertTrue(result["profile"]["sequential_only"])
                self.assertFalse(result["profile"]["requires_unity_stopped"])

    def test_batch_cli_wrapper_uses_resource_orchestrator_without_nested_gpu_guard(self):
        expected = {"ok": True, "complete": True, "processed": 3, "attempted": 3}
        orchestrated = {
            "ok": True, "state": "READY", "result": expected,
            "telemetry": {"event": "job_completed", "workload_id": "semantic_siglip2"},
        }
        with patch("tools.resource_orchestrator.run_orchestrated_job", return_value=orchestrated) as run:
            result = classifier._run_orchestrated_batch(
                "semantic_siglip2", lambda **kwargs: expected,
                limit=3, model_id="google/siglip2-base-patch16-224",
            )
        self.assertTrue(result["ok"])
        self.assertEqual(result["processed"], 3)
        self.assertEqual(result["orchestrator_state"], "READY")
        self.assertFalse(run.call_args.kwargs["manage_gpu_guard"])
        self.assertEqual(run.call_args.args[0], "semantic_siglip2")

    def test_local_model_failure_fallback_carries_filename_evidence_marker(self):
        fallback = {
            "ok": True, "fallback_used": True,
            "classification_basis": "filename_text_only", "visual_evidence": False,
        }
        with patch.object(classifier, "_get_siglip2", side_effect=RuntimeError("weights unavailable")), \
             patch.object(classifier, "_gateway_text_fallback", return_value=fallback):
            with tempfile.TemporaryDirectory() as td:
                image_path = Path(td) / "asset.png"
                image_path.write_bytes(b"placeholder")
                result = classifier.classify_image_siglip2(str(image_path), use_gpu_guard=False)
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["classification_basis"], "filename_text_only")
        self.assertFalse(result["visual_evidence"])
        self.assertIn("local_model_error", result)


if __name__ == "__main__":
    unittest.main()
