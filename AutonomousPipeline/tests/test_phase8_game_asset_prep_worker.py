"""Deterministic tests for Phase 8 Game-Asset Prep Worker.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import hashlib
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools import game_asset_prep_worker as prep  # noqa: E402


class TestGameAssetPrepWorker(unittest.TestCase):
    """Focused tests using temporary fixtures only (zero production DB/asset mutation)."""

    def test_01_urp_mask_map_channel_packing_cpu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mask_map.png"
            res = prep.pack_urp_mask_map(
                str(out),
                metallic_val=200,
                ao_val=180,
                roughness_val=55,  # Smoothness = 255 - 55 = 200
                detail_val=0,
                default_size=(16, 16),
            )
            self.assertTrue(res["ok"], msg=res)
            self.assertEqual(res["size"], [16, 16])
            raw_png = out.read_bytes()
            self.assertTrue(raw_png.startswith(b"\x89PNG\r\n\x1a\n"))
            # Parse first IDAT chunk to verify exact RGBA pixel values (200, 180, 0, 200)
            idx = raw_png.index(b"IDAT")
            idat_len = struct.unpack(">I", raw_png[idx - 4 : idx])[0]
            scanlines = zlib.decompress(raw_png[idx + 4 : idx + 4 + idat_len])
            # Byte 0 is filter type 0; bytes 1..5 are first pixel RGBA
            self.assertEqual(tuple(scanlines[1:5]), (200, 180, 0, 200))

    def test_02_refuses_in_place_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prop.glb"
            src.write_bytes(b"dummy")
            res = prep.run_game_asset_prep(str(src), tmp)
            self.assertFalse(res["ok"])
            self.assertIn("REFUSED_IN_PLACE_OUTPUT", res["error"])

    def test_03_headless_blender_fixture_lod_collider_and_wheel_pivot(self) -> None:
        if not Path(prep.DEFAULT_BLENDER_EXE).is_file():
            self.skipTest("Blender 5.3 executable not present")
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "src"
            out_dir = Path(tmp) / "staged"
            src_dir.mkdir()
            fixture_glb = src_dir / "car_fixture.glb"
            gen_py = Path(tmp) / "make_fixture.py"
            gen_py.write_text(
                "import bpy, sys\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                "bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1.0)\n"
                "bpy.context.active_object.name = 'Chassis'\n"
                "bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.4, depth=0.25)\n"
                "bpy.context.active_object.name = 'Wheel_FL'\n"
                "bpy.ops.export_scene.gltf(filepath=sys.argv[sys.argv.index('--')+1], export_format='GLB')\n",
                encoding="utf-8",
            )
            r = subprocess.run(
                [prep.DEFAULT_BLENDER_EXE, "--background", "--factory-startup", "--python", str(gen_py), "--", str(fixture_glb)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(r.returncode, 0, msg=r.stderr)
            before_sha = hashlib.sha256(fixture_glb.read_bytes()).hexdigest()

            res = prep.run_game_asset_prep(str(fixture_glb), str(out_dir), export_fbx=True)
            self.assertTrue(res["ok"], msg=res)
            self.assertEqual(before_sha, hashlib.sha256(fixture_glb.read_bytes()).hexdigest())
            val = res["validation"]
            self.assertEqual(val["mesh_count"], 2)
            self.assertIn("UCX_Chassis", val["colliders_generated"])
            self.assertIn("UCX_Wheel_FL", val["colliders_generated"])
            self.assertIn("Chassis_LOD1", val["lod_generated"])
            self.assertIn("Chassis_LOD2", val["lod_generated"])
            self.assertTrue(any(w["object"] == "Wheel_FL" and w["pivot_centered_ok"] for w in val["wheel_pivot_checks"]))
            self.assertGreater(res["exports"]["glb_bytes"], 0)
            self.assertGreater(res["exports"]["fbx_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
