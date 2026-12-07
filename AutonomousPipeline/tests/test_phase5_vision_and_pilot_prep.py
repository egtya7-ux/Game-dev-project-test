"""Phase 5 Targeted Tests — Guarded Vision QA Contract & Pilot Staging Manifest Preparation.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools import legacy_requalification, quality_framework, vision_qa_client  # noqa: E402
from tests.test_phase3_quality_and_pipeline import _write_minimal_png, _write_synthetic_glb  # noqa: E402


class TestPhase5VisionAndPilotPrep(unittest.TestCase):
    def test_01_visual_qa_schema_validation_and_low_confidence_routing(self) -> None:
        valid = {
            "visual_status": "PASS",
            "observed_defects": [],
            "missing_surfaces": False,
            "texture_observations": "Clean albedo",
            "material_observations": "Matte wood",
            "silhouette_observations": "Intact prop silhouette",
            "confidence": 0.91,
            "requires_human_review": False,
            "evidence_summary": "Clean visual render.",
        }
        ok, norm, errs = vision_qa_client.validate_visual_qa_response(valid)
        self.assertTrue(ok)
        self.assertEqual(errs, [])
        self.assertFalse(norm["requires_human_review"])

        # Low confidence automatically triggers requires_human_review=True
        low_conf = dict(valid, confidence=0.45)
        ok2, norm2, _ = vision_qa_client.validate_visual_qa_response(low_conf)
        self.assertTrue(ok2)
        self.assertTrue(norm2["requires_human_review"])

        # Missing required keys rejected cleanly
        ok3, _, errs3 = vision_qa_client.validate_visual_qa_response({"visual_status": "PASS"})
        self.assertFalse(ok3)
        self.assertTrue(errs3)

    def test_02_run_ollama_vision_qa_timeout_error_and_non_override(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "preview.png"
            _write_minimal_png(png, 128, 128)

            # Valid mocked inference
            good_payload = {
                "visual_status": "PASS", "observed_defects": [], "missing_surfaces": False,
                "texture_observations": "ok", "material_observations": "ok", "silhouette_observations": "ok",
                "confidence": 0.92, "requires_human_review": False, "evidence_summary": "Clean.",
            }
            res_ok = vision_qa_client.run_ollama_vision_qa(
                png, "static_3d_prop", use_gpu_guard=False,
                request_fn=lambda p, t: {"message": {"content": json.dumps(good_payload)}},
            )
            self.assertEqual(res_ok["verdict"], "PASS")
            self.assertEqual(res_ok["structured"]["confidence"], 0.92)

            # Timeout routes to NEEDS_REVIEW (never PASS)
            def raise_to(p, t):
                raise TimeoutError("simulated timeout")

            res_to = vision_qa_client.run_ollama_vision_qa(png, "static_3d_prop", use_gpu_guard=False, request_fn=raise_to)
            self.assertEqual(res_to["verdict"], "NEEDS_REVIEW")
            self.assertTrue(res_to["requires_human_review"])

            # Deterministic critical failure cannot be overridden even when vision returns PASS
            corrupt_glb = Path(td) / "bad.glb"
            corrupt_glb.write_bytes(b"NOT_A_GLB" * 20)
            q = quality_framework.evaluate_asset_quality(
                {"asset_id": "bad1", "name": "Broken Prop", "track": "3D_ASSET", "path": str(corrupt_glb)},
                output_path=corrupt_glb,
                vision_fn=lambda a, c, p: res_ok,
            )
            self.assertEqual(q["decision_state"], "rejected")

    def test_03_source_format_state_distinction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_max = Path(td) / "table_dir"
            p_max.mkdir()
            (p_max / "table.max").write_bytes(b"MAXDATA")
            self.assertEqual(legacy_requalification.classify_source_state(p_max, has_deliverable_glb=False, track="3D_ASSET")["state"], "source_exists_unsupported_format")

            p_fbx = Path(td) / "char_dir"
            p_fbx.mkdir()
            (p_fbx / "hero.fbx").write_bytes(b"FBXDATA")
            self.assertEqual(legacy_requalification.classify_source_state(p_fbx, has_deliverable_glb=False, track="3D_CHARACTER")["state"], "source_exists_requires_conversion")

            p_glb = Path(td) / "glb_dir"
            p_glb.mkdir()
            (p_glb / "model.glb").write_bytes(b"glTF")
            self.assertEqual(legacy_requalification.classify_source_state(p_glb, has_deliverable_glb=False, track="3D_ASSET")["state"], "source_exists_deliverable_naming_mismatch")

            self.assertEqual(legacy_requalification.classify_source_state(Path(td) / "missing", has_deliverable_glb=False, track="3D_ASSET")["state"], "no_source_asset")

    def test_04_pilot_staging_manifest_is_non_destructive_and_corrected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            manifest = legacy_requalification.prepare_pilot_staging_manifest(staging_root=Path(td) / "pilot_staging", write_manifest=True)
            self.assertEqual(manifest["authorization_status"], "AWAITING_EXPLICIT_USER_APPROVAL")
            self.assertFalse(manifest["executed"])
            self.assertTrue((Path(td) / "pilot_staging" / "pilot_manifest.json").is_file())
            by_id = {c["asset_id"]: c for c in manifest["candidates"]}
            self.assertIn("xps_af7e5d0163cb", by_id)
            self.assertEqual(by_id["xps_af7e5d0163cb"]["staging_category"], "vehicle")
            self.assertNotIn("xps_0e1fae58e3f6", by_id)  # replaced with genuine 2D pack
            for c in manifest["candidates"]:
                self.assertTrue(c["source_checksum"])
                self.assertTrue(c["rollback_strategy"])


if __name__ == "__main__":
    unittest.main()
