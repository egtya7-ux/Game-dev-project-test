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
import json
from pathlib import Path

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools import game_asset_prep_worker as prep  # noqa: E402


def _read_glb_json(path: Path) -> dict[str, object]:
    """Read the JSON chunk from a GLB for fixture-only structural assertions."""
    raw = path.read_bytes()
    if raw[:4] != b"glTF":
        raise AssertionError(f"Not a GLB file: {path}")
    chunk_length = struct.unpack_from("<I", raw, 12)[0]
    chunk_type = struct.unpack_from("<I", raw, 16)[0]
    if chunk_type != 0x4E4F534A:
        raise AssertionError(f"GLB has no leading JSON chunk: {path}")
    return json.loads(raw[20 : 20 + chunk_length].decode("utf-8").rstrip(" \t\r\n\0"))


def _read_glb_node_triangle_counts(path: Path) -> dict[str, int]:
    """Count exported GLB triangles per mesh node, including triangulated n-gons."""
    doc = _read_glb_json(path)
    accessors = doc.get("accessors", [])
    counts: dict[str, int] = {}
    for node in doc.get("nodes", []):
        mesh_index = node.get("mesh")
        if mesh_index is None:
            continue
        mesh = doc["meshes"][mesh_index]
        triangles = 0
        for primitive in mesh.get("primitives", []):
            if "indices" in primitive:
                index_count = accessors[primitive["indices"]]["count"]
            else:
                position_index = primitive["attributes"]["POSITION"]
                index_count = accessors[position_index]["count"]
            triangles += index_count // 3
        counts[node.get("name", mesh.get("name", str(mesh_index)))] = triangles
    return counts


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

    def test_03_collider_restore_matches_exported_lod0_mesh_name(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        lod_start = script.index('if cfg.get("generate_lods", True):')
        combined_start = script.index("# Export combined file with LOD0 + UCX colliders")
        combined_end = script.index('if cfg.get("export_fbx", False):', combined_start)
        combined_branch = script[combined_start:combined_end]

        self.assertLess(lod_start, combined_start)
        self.assertIn('"name": f"{obj.name}_LOD0"', script)
        self.assertIn('"mesh_name": obj.name', script)
        self.assertTrue(
            'obj.name == orig_name' in combined_branch,
            "UCX reconstruction must find the name used by the exported LOD0 GLB",
        )
        self.assertTrue('exports["glb"] = combined_out' in combined_branch,
                        "collider-enabled conversion must assign its combined GLB")

    def test_04_worker_exports_main_glb_when_lods_are_disabled_or_asset_is_rigged(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        fallback_start = script.index('# Fallback: export combined LOD0 meshes')
        metadata_start = script.index('# Write LOD metadata for Unity')
        fallback_branch = script[fallback_start:metadata_start]

        # Disabling LODs must still export the original mesh as the main GLB.
        self.assertTrue('if not cfg.get("generate_lods", True) and not is_rigged:' in script,
                        "LOD-disabled mode needs an explicit original-mesh export path")
        self.assertTrue('exports["glb"] =' in fallback_branch,
                        "LOD-disabled mode must assign the main GLB output")
        # Rigged assets skip LOD decimation, but still need a main GLB export path.
        self.assertIn('RIGGED_MESH_SKIPPED_TO_PRESERVE_SKIN_WEIGHTS', script)
        self.assertTrue('if is_rigged:\n    bpy.ops.object.select_all(action=\'DESELECT\')' in script,
                        "rigged assets need a dedicated non-decimating export path")
        rigged_start = script.index('# Rigged assets skip decimation')
        combined_start = script.index('# Export combined file with LOD0')
        rigged_branch = script[rigged_start:combined_start]
        self.assertTrue('exports["glb"] =' in rigged_branch,
                        "rigged assets must export their original mesh as the main GLB")

    def test_05_runner_bypasses_worker_for_lod_disabled_glb(self) -> None:
        runner_path = _PIPELINE_ROOT / "tools" / "studio_job_runner.py"
        runner_source = runner_path.read_text(encoding="utf-8")
        start = runner_source.index('def start_mesh_optimize_job(')
        end = runner_source.index('\ndef ', start + 1)
        runner_body = runner_source[start:end]
        self.assertTrue(
            'if generate_lods or in_path.suffix.lower() != ".glb":' in runner_body,
            "LOD-disabled GLB should have an explicit pass-through decision",
        )
        self.assertTrue('working_glb = in_path' in runner_body,
                        "pass-through must preserve the selected source GLB")
        self.assertTrue(
            'elif generate_lods or in_path.suffix.lower() != ".glb":' in runner_body,
            "a pass-through must not be reported as a failed conversion",
        )

    def test_06_headless_blender_fixture_lod_collider_and_wheel_pivot(self) -> None:
        if not Path(prep.DEFAULT_BLENDER_EXE).is_file():
            self.skipTest("Blender 5.3 executable not present")
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "src"
            out_dir = Path(tmp) / "staged"
            src_dir.mkdir()
            fixture_glb = src_dir / "car_fixture.glb"
            gen_py = Path(tmp) / "make_fixture.py"
            gen_py.write_text(
                "import bpy, os, sys\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                "bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1.0)\n"
                "bpy.context.active_object.name = 'Chassis'\n"
                "bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.4, depth=0.25)\n"
                "bpy.context.active_object.name = 'Wheel_FL'\n"
                "bpy.ops.export_scene.gltf(filepath=os.path.join(os.path.dirname(sys.argv[sys.argv.index('--')+1]), 'car_fixture.glb'), export_format='GLB')\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                "bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0)\n"
                "mesh = bpy.context.active_object\n"
                "mesh.name = 'SkinnedBody'\n"
                "arm_data = bpy.data.armatures.new('Rig')\n"
                "arm = bpy.data.objects.new('Rig', arm_data)\n"
                "bpy.context.collection.objects.link(arm)\n"
                "bpy.context.view_layer.objects.active = arm\n"
                "arm.select_set(True)\n"
                "bpy.ops.object.mode_set(mode='EDIT')\n"
                "bone = arm.data.edit_bones.new('Root')\n"
                "bone.head = (0, 0, 0)\n"
                "bone.tail = (0, 0, 1)\n"
                "bpy.ops.object.mode_set(mode='OBJECT')\n"
                "mesh.parent = arm\n"
                "mesh.vertex_groups.new(name='Root').add(list(range(len(mesh.data.vertices))), 1.0, 'REPLACE')\n"
                "bpy.ops.object.select_all(action='SELECT')\n"
                "bpy.ops.export_scene.gltf(filepath=os.path.join(os.path.dirname(sys.argv[sys.argv.index('--')+1]), 'rigged_fixture.glb'), export_format='GLB')\n",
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
            self.assertEqual(len(val["lod_topology"]), 4, msg=val.get("lod_topology"))
            self.assertTrue(all(item["topology_ok"] for item in val["lod_topology"]), msg=val["lod_topology"])
            for item in val["lod_topology"]:
                self.assertEqual(item["after_decimation"]["boundary_edges"], 0, msg=item)
                self.assertEqual(item["after_decimation"]["nonmanifold_edges"], 0, msg=item)
            self.assertTrue(any(w["object"] == "Wheel_FL" and w["pivot_centered_ok"] for w in val["wheel_pivot_checks"]))
            self.assertGreater(res["exports"]["glb_bytes"], 0)
            self.assertGreater(res["exports"]["fbx_bytes"], 0)
            default_doc = _read_glb_json(Path(res["exports"]["glb"]))
            default_names = {node.get("name", "") for node in default_doc.get("nodes", [])}
            self.assertTrue({"Chassis", "Wheel_FL", "UCX_Chassis", "UCX_Wheel_FL"}.issubset(default_names))
            default_triangle_counts = _read_glb_node_triangle_counts(Path(res["exports"]["glb"]))
            for collider_name in ("UCX_Chassis", "UCX_Wheel_FL"):
                self.assertIn(collider_name, default_triangle_counts)
                self.assertLessEqual(
                    default_triangle_counts[collider_name],
                    255,
                    f"Unity convex MeshCollider limit exceeded: {collider_name}="
                    f"{default_triangle_counts[collider_name]} triangles",
                )

            # Manual regression: disabling LOD must still retain source geometry and colliders.
            no_lod_dir = Path(tmp) / "no_lod"
            no_lod = prep.run_game_asset_prep(
                str(fixture_glb), str(no_lod_dir), generate_lods=False, generate_colliders=True
            )
            self.assertTrue(no_lod["ok"], msg=no_lod)
            no_lod_glb = Path(no_lod["exports"]["glb"])
            self.assertTrue(no_lod_glb.is_file())
            no_lod_doc = _read_glb_json(no_lod_glb)
            no_lod_names = {node.get("name", "") for node in no_lod_doc.get("nodes", [])}
            no_lod_triangle_counts = _read_glb_node_triangle_counts(no_lod_glb)
            manual_failures = []
            if "Chassis" not in no_lod_names:
                manual_failures.append(f"LOD-disabled output omitted source mesh; nodes={sorted(no_lod_names)}")
            if "UCX_Chassis" not in no_lod_names:
                manual_failures.append(f"LOD-disabled output omitted UCX collider; nodes={sorted(no_lod_names)}")
            for collider_name in ("UCX_Chassis", "UCX_Wheel_FL"):
                collider_triangles = no_lod_triangle_counts.get(collider_name)
                if collider_triangles is None:
                    manual_failures.append(f"LOD-disabled output omitted {collider_name} triangle data")
                elif collider_triangles > 255:
                    manual_failures.append(
                        f"LOD-disabled {collider_name} exceeds Unity convex limit: {collider_triangles} > 255"
                    )

            # Multi-mesh/no-collider integration: every LOD0 mesh must be present in the combined GLB.
            no_collider_dir = Path(tmp) / "no_colliders"
            no_collider = prep.run_game_asset_prep(
                str(fixture_glb), str(no_collider_dir), generate_lods=False, generate_colliders=False
            )
            self.assertTrue(no_collider["ok"], msg=no_collider)
            no_collider_doc = _read_glb_json(Path(no_collider["exports"]["glb"]))
            no_collider_names = {node.get("name", "") for node in no_collider_doc.get("nodes", [])}
            self.assertTrue({"Chassis", "Wheel_FL"}.issubset(no_collider_names), msg=no_collider_names)
            self.assertFalse(any(name.startswith("UCX_") for name in no_collider_names))
            self.assertTrue(no_collider["bundle_validation"]["structural_ok"])

            # Manual regression: rigged inputs skip decimation but retain an exportable main GLB.
            rigged_src = src_dir / "rigged_fixture.glb"
            rigged_out = Path(tmp) / "rigged_out"
            rigged = prep.run_game_asset_prep(str(rigged_src), str(rigged_out))
            if not rigged.get("ok"):
                manual_failures.append(f"Rigged conversion failed to produce a main GLB: {rigged}")
            else:
                if not rigged["validation"]["is_rigged"]:
                    manual_failures.append("Rigged fixture was not detected as rigged")
                if rigged["validation"]["lod_skipped_reason"] != "RIGGED_MESH_SKIPPED_TO_PRESERVE_SKIN_WEIGHTS":
                    manual_failures.append("Rigged fixture did not report safe LOD skip")
                rigged_path = Path(rigged["exports"].get("glb", ""))
                if not rigged_path.is_file() or rigged["exports"].get("glb_bytes", 0) <= 0:
                    manual_failures.append("Rigged conversion did not create a non-empty main GLB")
                else:
                    rigged_doc = _read_glb_json(rigged_path)
                    if not any(node.get("name") == "SkinnedBody" for node in rigged_doc.get("nodes", [])):
                        manual_failures.append("Rigged GLB omitted SkinnedBody")

            self.assertFalse(manual_failures, "Manual fixture regressions:\n- " + "\n- ".join(manual_failures))

    @staticmethod
    def _write_synthetic_glb(path: Path, node_specs: list[tuple[str, int, list[float], list[float]]]) -> None:
        """Write a minimal valid GLB JSON chunk for pure-CPU regression tests (zero Blender)."""
        accessors = []
        meshes = []
        nodes = []
        for idx, (name, tris, bmin, bmax) in enumerate(node_specs):
            pos_idx = len(accessors)
            accessors.append({"count": max(3, tris * 3), "min": bmin, "max": bmax})
            ind_idx = len(accessors)
            accessors.append({"count": tris * 3})
            meshes.append(
                {
                    "name": name,
                    "primitives": [{"attributes": {"POSITION": pos_idx}, "indices": ind_idx}],
                }
            )
            nodes.append({"name": name, "mesh": idx})
        doc = {"asset": {"version": "2.0"}, "accessors": accessors, "meshes": meshes, "nodes": nodes}
        json_bytes = json.dumps(doc).encode("utf-8")
        pad = (4 - (len(json_bytes) % 4)) % 4
        json_bytes += b" " * pad
        header = struct.pack("<III", 0x46546C67, 2, 20 + len(json_bytes))
        chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
        path.write_bytes(header + chunk)

    def test_07_ucx_simplification_guards_and_bounds_reporting(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        self.assertIn('hull.get("geom_unused", [])', script)
        self.assertIn("discard_by_identity = {}", script)
        self.assertIn("discard_by_identity[id(geom)] = geom", script)
        self.assertIn("discard = list(discard_by_identity.values())", script)
        self.assertIn("def _clamp_mesh_to_reference_bounds", script)
        self.assertIn("_clamp_mesh_to_reference_bounds(hull_mesh, source_points)", script)
        self.assertIn("_clamp_mesh_to_reference_bounds(candidate, source_points)", script)
        self.assertIn("if len(bm.faces) < 4:", script)
        self.assertIn("0 < candidate_triangles <= min(", script)
        self.assertIn('orig_name = col_name.removeprefix("UCX_")', script)
        self.assertIn('"bounds_max_delta":', script)
        self.assertIn("UNITY_CONVEX_COLLIDER_SIMPLIFICATION_FAILED:", script)

    def test_08_validate_prep_bundle_accepts_valid_ucx_and_separates_visual_acceptance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "car_prep.glb"
            meta = t / "car_lod_metadata.json"
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis", 184, [-1.0, -1.0, -1.0002], [1.0, 1.0, 1.0002]),
                    ("Wheel_FL", 92, [-0.4, -0.125, -0.4], [0.4, 0.125, 0.4]),
                    ("UCX_Wheel_FL", 92, [-0.4, -0.125, -0.4], [0.4, 0.125, 0.4]),
                ],
            )
            meta.write_text(
                json.dumps(
                    {
                        "lods": [
                            {"level": 0, "file": "c_lod0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"},
                            {"level": 1, "file": "c_lod1.glb", "screen_relative_size": 0.5, "mesh_name": "Chassis"},
                            {"level": 2, "file": "c_lod2.glb", "screen_relative_size": 0.25, "mesh_name": "Chassis"},
                        ],
                        "colliders": ["UCX_Chassis", "UCX_Wheel_FL"],
                    }
                ),
                encoding="utf-8",
            )
            for fname in ("c_lod0.glb", "c_lod1.glb", "c_lod2.glb"):
                self._write_synthetic_glb(
                    t / fname,
                    [("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])],
                )
            res = prep.validate_prep_bundle(str(glb), str(meta))
            self.assertTrue(res["structural_ok"], msg=res)
            self.assertFalse(res["visual_lod_switching_verified"])
            self.assertEqual(res["failures"], [])
            self.assertEqual(res["unverified_checks"], [])

    def test_09_validate_prep_bundle_rejects_ucx_over_255_and_empty_mesh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "bad_ucx.glb"
            meta = t / "bad_meta.json"
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis", 256, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("Wheel_FL", 92, [-0.4, -0.125, -0.4], [0.4, 0.125, 0.4]),
                    ("UCX_Wheel_FL", 0, [-0.4, -0.125, -0.4], [0.4, 0.125, 0.4]),
                ],
            )
            meta.write_text(
                json.dumps(
                    {
                        "lods": [{"level": 0, "file": "c_lod0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}],
                        "colliders": ["UCX_Chassis", "UCX_Wheel_FL"],
                    }
                ),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertFalse(res["structural_ok"])
            self.assertTrue(any("COLLIDER_EXCEEDS_UNITY_CAP:UCX_Chassis=256>255" in f for f in res["failures"]))
            self.assertTrue(any("COLLIDER_EMPTY_MESH:UCX_Wheel_FL" in f for f in res["failures"]))

    def test_10_validate_prep_bundle_rejects_bounds_drift_and_missing_collider_or_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "drift.glb"
            meta = t / "drift_meta.json"
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis", 180, [-1.0, -1.0, -1.25], [1.0, 1.0, 1.0]),
                    ("UCX_Orphan", 40, [0.0, 0.0, 0.0], [1.0, 1.0, 1.0]),
                ],
            )
            meta.write_text(
                json.dumps(
                    {
                        "lods": [{"level": 0, "file": "c_lod0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}],
                        "colliders": ["UCX_Chassis", "UCX_Orphan", "UCX_Missing"],
                    }
                ),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertFalse(res["structural_ok"])
            self.assertTrue(any("COLLIDER_BOUNDS_DRIFT:Chassis(UCX_Chassis)" in f for f in res["failures"]))
            self.assertTrue(any("COLLIDER_SOURCE_MESH_MISSING:Orphan" in f for f in res["failures"]))
            self.assertTrue(any("COLLIDER_MESH_MISSING:UCX_Missing" in f for f in res["failures"]))

    def test_11_validate_prep_bundle_rejects_duplicate_lods_and_bad_thresholds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "dup.glb"
            meta = t / "dup_meta.json"
            self._write_synthetic_glb(glb, [("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])])
            meta.write_text(
                json.dumps(
                    {
                        "lods": [
                            {"level": 0, "file": "c_lod0.glb", "screen_relative_size": 0.5, "mesh_name": "Chassis"},
                            {"level": 0, "file": "c_lod0.glb", "screen_relative_size": 0.5, "mesh_name": "Chassis"},
                            {"level": 1, "file": "c_lod1.glb", "screen_relative_size": 0.8, "mesh_name": "Chassis"},
                        ],
                        "colliders": [],
                    }
                ),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertFalse(res["structural_ok"])
            self.assertTrue(any("DUPLICATE_LOD_ENTRY" in f for f in res["failures"]))
            self.assertTrue(any("DUPLICATE_LOD_FILE" in f for f in res["failures"]))
            self.assertTrue(any("NON_DECREASING_LOD_THRESHOLD" in f for f in res["failures"]))

    def test_12_wheel_pivot_and_source_safety_contracts(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        self.assertIn("pivot_centered_ok", script)
        self.assertIn("offset_ratio <= 0.10", script)
        missing = prep.run_game_asset_prep(r"G:\Games-dev\nonexistent_asset_xyz.glb", tempfile.gettempdir())
        self.assertFalse(missing["ok"])
        self.assertIn("SOURCE_NOT_FOUND", missing["error"])

    def test_13_multi_mesh_no_colliders_combines_all_lod0_and_reports_missing_files(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        no_col_start = script.index("elif not is_rigged:")
        fbx_start = script.index('if cfg.get("export_fbx", False):')
        no_col_branch = script[no_col_start:fbx_start]
        self.assertIn('lod0_entries = [lod_info for lod_info in lod_metadata["lods"] if lod_info["level"] == 0]', no_col_branch)
        self.assertIn("bpy.ops.import_scene.gltf(filepath=glb_path)", no_col_branch)
        self.assertIn('combined_out = os.path.join(out_dir, f"{stem}_prep.glb")', no_col_branch)
        self.assertIn('exports["missing_lod0_files"] = missing_lod0_files', no_col_branch)
        self.assertIn('report_ok = exports.get("glb_bytes", 0) > 0 and not exports.get("missing_lod0_files")', script)

    def test_14_validate_prep_bundle_missing_glb_metadata_and_lod_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "present.glb"
            meta = t / "meta.json"
            r_no_glb = prep.validate_prep_bundle(str(t / "absent.glb"), str(meta))
            self.assertFalse(r_no_glb["structural_ok"])
            self.assertTrue(any("PREP_GLB_MISSING" in f for f in r_no_glb["failures"]))

            self._write_synthetic_glb(glb, [("Chassis", 100, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])])
            r_no_meta = prep.validate_prep_bundle(str(glb), str(t / "absent_meta.json"))
            self.assertFalse(r_no_meta["structural_ok"])
            self.assertTrue(any("METADATA_MISSING" in f for f in r_no_meta["failures"]))

            meta.write_text(
                json.dumps({"lods": [{"level": 0, "file": "missing_lod0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}], "colliders": []}),
                encoding="utf-8",
            )
            r_no_lodfile = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=True)
            self.assertFalse(r_no_lodfile["structural_ok"])
            self.assertTrue(any("MISSING_LOD_FILE:missing_lod0.glb" in f for f in r_no_lodfile["failures"]))

    def test_15_validate_prep_bundle_multi_ucx_union_bounds_and_per_ucx_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "multi_ucx.glb"
            meta = t / "multi_ucx_meta.json"
            # Two colliders for Chassis (180 + 180 = 360 total, but each <= 255) whose union matches [-1, 1]
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis_01", 180, [-1.0, -1.0, -1.0], [0.0, 1.0, 1.0]),
                    ("UCX_Chassis_02", 180, [0.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                ],
            )
            meta.write_text(
                json.dumps(
                    {
                        "lods": [{"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}],
                        "colliders": ["UCX_Chassis_01", "UCX_Chassis_02"],
                    }
                ),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertTrue(res["structural_ok"], msg=res)
            self.assertEqual(len(res["colliders"]), 2)
            self.assertTrue(all(c["bounds_max_delta"] == 0.0 for c in res["colliders"]))

    def test_16_validate_prep_bundle_rejects_lod_gaps_missing_mesh_and_glb_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "gap.glb"
            meta = t / "gap_meta.json"
            self._write_synthetic_glb(glb, [("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])])
            meta.write_text(
                json.dumps(
                    {
                        "lods": [
                            {"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"},
                            {"level": 0, "file": "w0.glb", "screen_relative_size": 1.0, "mesh_name": "Wheel_Missing"},
                            {"level": 2, "file": "c2.glb", "screen_relative_size": 0.25, "mesh_name": "Chassis"},
                        ],
                        "colliders": [],
                    }
                ),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertFalse(res["structural_ok"])
            self.assertTrue(any("MISSING_LOD_LEVEL_GAP" in f for f in res["failures"]))
            self.assertTrue(any("METADATA_MESH_MISSING_IN_GLB:Wheel_Missing" in f for f in res["failures"]))
            self.assertTrue(any("MISSING_MESH_IN_LOD_LEVEL:level=2" in f for f in res["failures"]))

    def test_17_validate_prep_bundle_rejects_non_finite_bounds_and_insufficient_bounds_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # Case A: invalid non-numeric bounds in GLB JSON
            glb_bad = t / "bad_bounds.glb"
            doc_bad = {
                "asset": {"version": "2.0"},
                "accessors": [
                    {"count": 12, "min": ["nan", 0, 0], "max": [1, 1, 1]},
                    {"count": 12},
                ],
                "meshes": [{"name": "Chassis", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
                "nodes": [{"name": "Chassis", "mesh": 0}],
            }
            jb = json.dumps(doc_bad).encode("utf-8")
            jb += b" " * ((4 - len(jb) % 4) % 4)
            glb_bad.write_bytes(struct.pack("<III", 0x46546C67, 2, 20 + len(jb)) + struct.pack("<II", len(jb), 0x4E4F534A) + jb)
            meta = t / "m.json"
            meta.write_text(json.dumps({"lods": [{"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}], "colliders": []}), encoding="utf-8")
            res_bad = prep.validate_prep_bundle(str(glb_bad), str(meta), verify_lod_files=False)
            self.assertFalse(res_bad["structural_ok"])
            self.assertTrue(any("INVALID_BOUNDS_NON_FINITE:Chassis" in f for f in res_bad["failures"]))

            # Case B: missing min/max on collider accessor -> must NOT silently pass!
            glb_missing_b = t / "missing_bounds.glb"
            doc_mb = {
                "asset": {"version": "2.0"},
                "accessors": [
                    {"count": 12, "min": [-1, -1, -1], "max": [1, 1, 1]},
                    {"count": 12},
                    {"count": 12},  # UCX_Chassis POSITION without min/max
                    {"count": 12},
                ],
                "meshes": [
                    {"name": "Chassis", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]},
                    {"name": "UCX_Chassis", "primitives": [{"attributes": {"POSITION": 2}, "indices": 3}]},
                ],
                "nodes": [{"name": "Chassis", "mesh": 0}, {"name": "UCX_Chassis", "mesh": 1}],
            }
            jb2 = json.dumps(doc_mb).encode("utf-8")
            jb2 += b" " * ((4 - len(jb2) % 4) % 4)
            glb_missing_b.write_bytes(struct.pack("<III", 0x46546C67, 2, 20 + len(jb2)) + struct.pack("<II", len(jb2), 0x4E4F534A) + jb2)
            meta.write_text(
                json.dumps({"lods": [{"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}], "colliders": ["UCX_Chassis"]}),
                encoding="utf-8",
            )
            res_mb = prep.validate_prep_bundle(str(glb_missing_b), str(meta), verify_lod_files=False)
            self.assertFalse(res_mb["structural_ok"])
            self.assertTrue(any("INSUFFICIENT_BOUNDS_DATA:collider=UCX_Chassis" in u for u in res_mb["unverified_checks"]))

    def test_18_validate_prep_bundle_advisory_bounds_policy_when_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "adv.glb"
            meta = t / "adv_meta.json"
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 320, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis", 180, [-1.0, -1.0, -1.05], [1.0, 1.0, 1.0]),
                ],
            )
            meta.write_text(
                json.dumps({"lods": [{"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}], "colliders": ["UCX_Chassis"]}),
                encoding="utf-8",
            )
            res = prep.validate_prep_bundle(str(glb), str(meta), max_bounds_delta=None, verify_lod_files=False)
            self.assertTrue(res["structural_ok"], msg=res)
            self.assertEqual(res["bounds_tolerance_policy"]["origin"], "advisory_only_no_hard_cap")
            self.assertTrue(any("ADVISORY_BOUNDS_DELTA" in w for w in res["warnings"]))


    def test_05b_lod_decimation_welds_gltf_split_vertices_before_collapse(self) -> None:
        script = prep._BLENDER_PREP_SCRIPT
        self.assertIn("def _weld_mesh_for_lod_decimation", script)
        self.assertIn("bmesh.ops.remove_doubles", script)
        self.assertIn("LOD_TOPOLOGY_INVALID:", script)

    def test_05a_worker_enforces_bundle_validation_before_success(self) -> None:
        source = Path(prep.__file__).read_text(encoding="utf-8")
        self.assertIn("bundle = validate_prep_bundle(", source)
        self.assertIn('data["bundle_validation"] = bundle', source)
        self.assertIn('data["error"] = "PREP_BUNDLE_VALIDATION_FAILED"', source)

    def test_19_validate_prep_bundle_applies_node_transforms_to_world_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "transformed.glb"
            meta = t / "transformed_meta.json"
            self._write_synthetic_glb(
                glb,
                [
                    ("Chassis", 120, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]),
                    ("UCX_Chassis", 80, [-0.9, -1.0, -1.0], [1.1, 1.0, 1.0]),
                ],
            )
            doc = _read_glb_json(glb)
            doc["nodes"][0]["translation"] = [10.0, 0.0, 0.0]
            doc["nodes"][1]["translation"] = [9.9, 0.0, 0.0]
            payload = json.dumps(doc).encode("utf-8")
            payload += b" " * ((4 - len(payload) % 4) % 4)
            glb.write_bytes(
                struct.pack("<III", 0x46546C67, 2, 20 + len(payload))
                + struct.pack("<II", len(payload), 0x4E4F534A)
                + payload
            )
            meta.write_text(
                json.dumps({
                    "lods": [{"level": 0, "file": "c0.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}],
                    "colliders": ["UCX_Chassis"],
                }),
                encoding="utf-8",
            )
            result = prep.validate_prep_bundle(str(glb), str(meta), verify_lod_files=False)
            self.assertTrue(result["structural_ok"], msg=result)
            self.assertEqual(result["colliders"][0]["bounds_max_delta"], 0.0)
            self.assertEqual(result["nodes"]["Chassis"]["min"], [9.0, -1.0, -1.0])

    def test_21_validate_prep_bundle_reports_malformed_metadata_without_raising(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "main.glb"
            meta = t / "broken.json"
            self._write_synthetic_glb(glb, [("Chassis", 120, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])])
            meta.write_text("{not-json", encoding="utf-8")
            result = prep.validate_prep_bundle(str(glb), str(meta))
            self.assertFalse(result["structural_ok"])
            self.assertTrue(any("INVALID_LOD_METADATA" in item for item in result["failures"]))

    def test_20_validate_prep_bundle_rejects_invalid_lod_glb_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            glb = t / "main.glb"
            meta = t / "main_meta.json"
            self._write_synthetic_glb(
                glb,
                [("Chassis", 120, [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0])],
            )
            (t / "bad_lod.glb").write_bytes(b"glTF")
            meta.write_text(
                json.dumps({
                    "lods": [{"level": 0, "file": "bad_lod.glb", "screen_relative_size": 1.0, "mesh_name": "Chassis"}],
                    "colliders": [],
                }),
                encoding="utf-8",
            )
            result = prep.validate_prep_bundle(str(glb), str(meta))
            self.assertFalse(result["structural_ok"])
            self.assertTrue(any("INVALID_LOD_GLB:bad_lod.glb" in item for item in result["failures"]))

if __name__ == "__main__":
    unittest.main()
