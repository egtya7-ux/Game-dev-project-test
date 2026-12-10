"""Tests for conservative, read-only asset dependency discovery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import asset_dependency_mapper as mapper


class TestAssetDependencyMapper(unittest.TestCase):
    def test_maps_models_textures_and_lod_in_same_folder(self):
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "soldier_DM"
            root.mkdir(parents=True)
            (root / "soldier_DM_game_ready.glb").write_bytes(b"glb")
            (root / "soldier_DM_LOD0.fbx").write_bytes(b"fbx")
            (root / "soldier_DM_LOD1.fbx").write_bytes(b"fbx")
            (root / "soldier_metalness.jpg").write_bytes(b"img")
            (root / "soldier_NM.png").write_bytes(b"img")
            (root / "soldier_rough.jpg").write_bytes(b"img")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertTrue(result["ok"], result)
            self.assertFalse(result["persisted"])
            group = result["groups"][0]
            self.assertEqual(len(group["models"]), 3)
            self.assertEqual({x["kind"] for x in group["texture_inventory"]}, {"metallic", "normal", "roughness"})
            self.assertTrue(any(x["lod_level"] == 1 for x in group["models"]))

    def test_does_not_merge_different_subfolders(self):
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "pack"
            (root / "CharacterA").mkdir(parents=True)
            (root / "CharacterB").mkdir()
            (root / "CharacterA" / "A.fbx").write_bytes(b"fbx")
            (root / "CharacterA" / "A_Normal.png").write_bytes(b"img")
            (root / "CharacterB" / "B.fbx").write_bytes(b"fbx")
            (root / "CharacterB" / "B_Roughness.png").write_bytes(b"img")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertTrue(result["ok"], result)
            self.assertEqual({g["folder"] for g in result["groups"]}, {"CharacterA", "CharacterB"})
            self.assertEqual(result["groups"][0]["models"][0]["texture_candidates"][0]["evidence"], "shared_normalized_filename_stem")

    def test_maps_rig_animation_and_lod_family_from_primary_model(self):
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "HeroPack"
            root.mkdir(parents=True)
            for name in ("Hero_game_ready.glb", "Hero_LOD0.fbx", "Hero_LOD1.fbx", "Hero_Rig.fbx", "Hero_Walk.fbx", "Hero_Idle.anim"):
                (root / name).write_bytes(b"asset")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertTrue(result["ok"], result)
            models = result["groups"][0]["models"]
            primary = next(row for row in models if row["primary_candidate"])
            self.assertEqual(set(primary["lod_family"]), {"Hero_LOD0.fbx", "Hero_LOD1.fbx"})
            self.assertIn("Hero_Rig.fbx", primary["rig_candidates"])
            self.assertEqual(set(primary["animation_candidates"]), {"Hero_Walk.fbx", "Hero_Idle.anim"})
            self.assertEqual(result["summary"]["rig_file_count"], 1)
            self.assertEqual(result["summary"]["animation_file_count"], 2)

    def test_short_prefix_does_not_create_false_texture_link(self):
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "pack"
            root.mkdir(parents=True)
            (root / "A.fbx").write_bytes(b"fbx")
            (root / "AB_Normal.png").write_bytes(b"img")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["groups"][0]["models"][0]["texture_candidates"], [])

    def test_reads_explicit_gltf_texture_and_buffer_uris_across_subfolders(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "gltf_pack"
            (root / "textures").mkdir(parents=True)
            (root / "geometry").mkdir()
            (root / "textures" / "unrelated_diffuse.png").write_bytes(b"img")
            (root / "geometry" / "mesh.bin").write_bytes(b"buffer")
            gltf = {"images": [{"uri": "../textures/unrelated_diffuse.png"}], "buffers": [{"uri": "mesh.bin"}]}
            (root / "geometry" / "scene.gltf").write_text(json.dumps(gltf), encoding="utf-8")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertTrue(result["ok"], result)
            model = next(m for g in result["groups"] for m in g["models"] if m["path"] == "geometry/scene.gltf")
            self.assertEqual({x["path"] for x in model["explicit_dependencies"]}, {"textures/unrelated_diffuse.png", "geometry/mesh.bin"})
            self.assertTrue(all(x["confidence"] == 1.0 for x in model["explicit_dependencies"]))
            self.assertEqual(result["summary"]["explicit_dependency_count"], 2)

    def test_reports_missing_embedded_and_remote_gltf_references(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "broken_pack"
            root.mkdir(parents=True)
            gltf = {"images": [{"uri": "missing.png"}, {"uri": "data:image/png;base64,AAAA"}, {"uri": "https://example.com/tex.png"}], "buffers": [{"uri": "absent.bin"}]}
            (root / "scene.gltf").write_text(json.dumps(gltf), encoding="utf-8")
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            model = result["groups"][0]["models"][0]
            statuses = [x["status"] for x in model["dependency_findings"]]
            self.assertEqual(statuses.count("missing"), 2)
            self.assertIn("embedded_data_uri", statuses)
            self.assertIn("external_or_remote", statuses)
            self.assertEqual(result["summary"]["missing_dependency_count"], 2)

    def test_reads_glb_v2_json_chunk_for_external_and_missing_dependencies(self):
        import json, struct
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            root = assets_root / "glb_pack"
            root.mkdir(parents=True)
            (root / "albedo.png").write_bytes(b"image")
            document = {"images": [{"uri": "albedo.png"}, {"uri": "missing_normal.png"}], "buffers": [{"byteLength": 4}]}
            chunk = json.dumps(document).encode("utf-8")
            chunk += b" " * ((4 - len(chunk) % 4) % 4)
            glb = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(chunk)) + struct.pack("<II", len(chunk), 0x4E4F534A) + chunk
            (root / "scene.glb").write_bytes(glb)
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            model = next(m for g in result["groups"] for m in g["models"] if m["path"] == "scene.glb")
            self.assertEqual([x["path"] for x in model["explicit_dependencies"]], ["albedo.png"])
            self.assertIn("missing", [x["status"] for x in model["dependency_findings"]])
            self.assertEqual(model["parser_support"], "gltf_glb_json_uri_scan")

    def test_rejects_paths_outside_asset_library(self):
        with tempfile.TemporaryDirectory() as td:
            assets_root = Path(td) / "Assets"
            assets_root.mkdir()
            root = Path(td) / "external"
            root.mkdir()
            with patch.object(mapper, "ASSETS_ROOT", assets_root):
                result = mapper.analyze_asset_dependencies(root)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "ASSET_PATH_OUTSIDE_LIBRARY")


if __name__ == "__main__":
    unittest.main()
