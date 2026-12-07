"""Phase 4 Targeted Tests — Calibrated Quality Profiles (v3.1.0), Ollama v2 Detection & Legacy Requalification.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools import legacy_requalification, quality_framework, tool_capability_registry  # noqa: E402
from tests.test_phase3_quality_and_pipeline import _write_minimal_png, _write_synthetic_glb  # noqa: E402


class TestPhase4CalibrationAndRequalification(unittest.TestCase):
    def test_01_calibrated_category_detection_fixes_real_inventory_mismatches(self) -> None:
        # 1) Composite SigLIP2 role '3D humanoid character or creature' MUST NOT misclassify humanoid as creature
        char_rec = {"name": "Soldier Hero", "track": "3D_CHARACTER", "role": "3D humanoid character or creature", "sub_cat": "01_Characters"}
        self.assertEqual(quality_framework.detect_asset_category(char_rec), "character_humanoid")

        # True creature name still classifies as creature
        dragon_rec = {"name": "Fire Dragon Boss", "track": "3D_CHARACTER", "role": "3D humanoid character or creature", "sub_cat": "Creatures"}
        self.assertEqual(quality_framework.detect_asset_category(dragon_rec), "creature")

        # 2) Substring 'ui' inside 'quicksilver' MUST NOT trigger ui_sprite
        qs_rec = {"name": "Quicksilver Artwork", "track": "2D_ASSET", "sub_cat": "Illustrations", "role": ""}
        self.assertEqual(quality_framework.detect_asset_category(qs_rec), "texture_2d_image")

        # True UI icon triggers ui_sprite
        ui_rec = {"name": "Health HUD Icon", "track": "2D_ASSET", "sub_cat": "UI_Icons", "role": ""}
        self.assertEqual(quality_framework.detect_asset_category(ui_rec), "ui_sprite")

        # 3) Small prop in environment kit folder resolves to static_3d_prop
        prop_rec = {"name": "Harbor Containers", "track": "3D_ASSET", "sub_cat": "01_Modular_Building_Kits", "role": "small prop, furniture, container, or tool"}
        self.assertEqual(quality_framework.detect_asset_category(prop_rec), "static_3d_prop")

    def test_02_profile_version_reproducibility_v300_and_v310(self) -> None:
        p31 = quality_framework.get_quality_profile("static_3d_prop")
        p30 = quality_framework.get_quality_profile("static_3d_prop", version="3.0.0")
        self.assertEqual(p31["version"], "3.1.0")
        self.assertEqual(p30["version"], "3.0.0")

    def test_03_untextured_glb_routes_to_review_and_dir_2d_anim_supported(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Untextured GLB with blank material slot -> NEEDS_REVIEW (no silent PASS!)
            glb = Path(td) / "untextured.glb"
            _write_synthetic_glb(glb, with_texture=False, with_uv=True)
            q_ut = quality_framework.evaluate_asset_quality(
                {"asset_id": "ut1", "name": "Plain Box Prop", "track": "3D_ASSET", "path": str(glb)},
                output_path=glb,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "ok"},
            )
            self.assertEqual(q_ut["decision_state"], "needs_manual_review")
            mat_chk = [c for c in q_ut["checks"] if c["check_id"] == "material_texture_integrity"][0]
            self.assertEqual(mat_chk["status"], "NEEDS_REVIEW")

            # Directory-based 2D asset -> valid PNGs inside folder pass image check!
            d2 = Path(td) / "pack_2d"
            _write_minimal_png(d2 / "banner.png", 256, 256)
            q_2d = quality_framework.evaluate_asset_quality(
                {"asset_id": "d2_1", "name": "Concept Art", "track": "2D_ASSET", "path": str(d2)},
                output_path=d2,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "ok"},
            )
            self.assertEqual(q_2d["decision_state"], "ready")

            # Directory-based ANIMATION asset with .fbx -> NEEDS_REVIEW (not false FAIL!)
            da = Path(td) / "locomotion"
            da.mkdir()
            (da / "walk.fbx").write_bytes(b"Kaydara FBX Binary  \x00" + b"\x00" * 128)
            q_an = quality_framework.evaluate_asset_quality(
                {"asset_id": "an1", "name": "Walk Pack", "track": "ANIMATION", "path": str(da)},
                output_path=da,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "ok"},
            )
            self.assertEqual(q_an["decision_state"], "needs_manual_review")
            self.assertEqual(q_an["critical_failures"], [])

    def test_04_ollama_v2_manifests_detected_in_capability_registry(self) -> None:
        reg = tool_capability_registry.build_capability_registry(probe_live=False)
        self.assertEqual(reg["registry_version"], tool_capability_registry.REGISTRY_VERSION)
        by_id = {t["tool_id"]: t for t in reg["tools"]}
        self.assertIn("qwen35-08b-vision:latest", by_id["ollama_local_models"]["version"])

    def test_05_requalification_preserves_history_and_locked_assets(self) -> None:
        locked = {"asset_id": "lk1", "name": "Locked Hero", "track": "3D_CHARACTER", "path": "", "score": 5, "qa_verified": 1, "manual_user_locked": 1}
        rec = legacy_requalification.build_requalification_record(locked)
        self.assertEqual(rec["decision_delta"], "LOCKED_PRESERVED")
        self.assertEqual(rec["previous_classification"]["score"], 5)
        self.assertTrue(rec["previous_classification"]["qa_verified"])

    def test_06_read_only_pilot_proposal_covers_diverse_real_categories(self) -> None:
        prop = legacy_requalification.generate_pilot_proposal()
        self.assertFalse(prop["executed"])
        self.assertGreaterEqual(prop["pilot_count"], 12)
        self.assertLessEqual(prop["pilot_count"], 20)
        cats = {c["category"] for c in prop["candidates"]}
        self.assertIn("static_3d_prop", cats)
        self.assertIn("character_humanoid", cats)
        self.assertIn("pbr_material_set", cats)


if __name__ == "__main__":
    unittest.main()
