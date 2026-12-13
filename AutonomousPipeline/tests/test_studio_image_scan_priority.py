from __future__ import annotations
import sys
import tempfile
import unittest
from unittest import mock
from PIL import Image, ImageDraw
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Assets" / "_Pipeline"))
import studio_image_agent as agent


class TestStudioImageScanPriority(unittest.TestCase):
    def test_presentation_and_model_sibling_images_precede_textures_and_promos(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            model = folder / "Knight.blend"
            model.write_bytes(b"blend")
            candidates = [
                folder / "coupon.png",
                folder / "albedo.png",
                folder / "idle.png",
                folder / "Knight_preview.png",
                folder / "spritesheet.png",
                folder / "render.png",
            ]
            ordered = sorted(candidates, key=lambda p: agent._preview_scan_priority(p, "3D_ASSET", model, folder))
            self.assertEqual(
                [p.name for p in ordered],
                ["Knight_preview.png", "render.png", "idle.png", "spritesheet.png", "albedo.png", "coupon.png"],
            )

    def test_collection_subfolders_never_compete_for_one_global_hero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "SpriteCollection"
            folder.mkdir()
            images = [
                {"name": "Idle.png", "rel": "SpriteCollection/Skeleton_Archer/Idle.png"},
                {"name": "Walk.png", "rel": "SpriteCollection/Skeleton_Archer/Walk.png"},
                {"name": "Idle.png", "rel": "SpriteCollection/Skeleton_Spearman/Idle.png"},
            ]
            def choose(paths, track, current_preview_rel=None):
                return paths[0], "TEST_SELECTED"
            with mock.patch.object(agent, "select_best_preview", side_effect=choose):
                groups, selected, reason = agent._build_grouped_preview_recommendations(
                    images, folder, root, "2D_ASSET"
                )
            self.assertEqual(selected, "")
            self.assertEqual(reason, "MULTIPLE_ASSET_GROUPS_REVIEW_REQUIRED")
            self.assertEqual({g["group_key"] for g in groups}, {"Skeleton_Archer", "Skeleton_Spearman"})
            self.assertEqual(sum(1 for item in images if item.get("recommended_in_group")), 2)
            self.assertFalse(any(item.get("recommended") for item in images))

    def test_single_folder_group_can_have_global_recommendation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "OneAsset"
            folder.mkdir()
            images = [{"name": "preview.png", "rel": "OneAsset/preview.png"}]
            def choose(paths, track, current_preview_rel=None):
                return paths[0], "TEST_SELECTED"
            with mock.patch.object(agent, "select_best_preview", side_effect=choose):
                groups, selected, reason = agent._build_grouped_preview_recommendations(
                    images, folder, root, "2D_ASSET"
                )
            self.assertEqual(selected, "OneAsset/preview.png")
            self.assertEqual(reason, "TEST_SELECTED")
            self.assertEqual(len(groups), 1)

    def test_2d_sprite_preview_prefers_idle_over_hurt_when_quality_is_equal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idle = root / "Idle.png"
            hurt = root / "Hurt.png"
            import random
            rng = random.Random(17)
            pixels = [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(512 * 256)]
            for target in (idle, hurt):
                image = Image.new("RGB", (512, 256))
                image.putdata(pixels)
                image.save(target)
            with mock.patch.object(agent, "_score_preview_sharpness_and_framing", return_value=30.0):
                selected, reason = agent.select_best_preview([hurt, idle], track="2D_ASSET")
            self.assertEqual(selected, idle)
            self.assertEqual(reason, "SELECTED_BEST_SHARP")

    def test_scan_limits_are_clamped_and_expandable(self):
        self.assertEqual(agent._normalize_browse_scan_limits(160, 48), (160, 48))
        self.assertEqual(agent._normalize_browse_scan_limits(480, 96), (480, 96))
        self.assertEqual(agent._normalize_browse_scan_limits(99999, 99999), (1200, 256))
        self.assertEqual(agent._normalize_browse_scan_limits(1, 1), (40, 16))

    def test_preview_folders_are_walked_before_texture_and_sample_folders(self):
        names = ["Textures", "Samples", "Previews", "Knight_Model", "Misc"]
        ordered = sorted(names, key=lambda name: agent._scan_directory_priority(name, "knight"))
        self.assertEqual(ordered[0], "Previews")
        self.assertLess(ordered.index("Knight_Model"), ordered.index("Textures"))


if __name__ == "__main__":
    unittest.main()
