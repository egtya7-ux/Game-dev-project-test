from __future__ import annotations

import hashlib
import json
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

RESEARCH_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RESEARCH_ROOT))
sys.path.insert(0, str(RESEARCH_ROOT / "vendor" / "pyblish-base"))

from publish_gate_prototype.pipeline import PublishGateError, run_publish


class PublishGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.input_root = self.root / "input"
        self.input_root.mkdir()
        self.staging_root = self.root / "staging"
        self.manifest_path = self.root / "manifest.json"

    def tearDown(self):
        self.temp.cleanup()

    def write_manifest(self, files, asset_id="tree-oak-demo"):
        self.manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "asset_id": asset_id,
                    "display_name": "Demo Oak Tree",
                    "version": 1,
                    "files": files,
                }
            ),
            encoding="utf-8",
        )

    def glb_bytes(self):
        json_chunk = json.dumps({"asset": {"version": "2.0"}}).encode("utf-8")
        json_chunk += b" " * ((-len(json_chunk)) % 4)
        total_length = 12 + 8 + len(json_chunk)
        return (
            struct.pack("<4sII", b"glTF", 2, total_length)
            + struct.pack("<II", len(json_chunk), 0x4E4F534A)
            + json_chunk
        )

    def write_glb(self, relative="tree.glb"):
        path = self.input_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.glb_bytes())
        return path

    def test_successful_run_is_dry_run_only(self):
        self.write_glb()
        (self.input_root / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"demo")
        self.write_manifest(
            [
                {"path": "tree.glb", "role": "model", "required": True},
                {"path": "preview.png", "role": "preview", "required": False},
                {"path": "textures/albedo.png", "role": "texture", "required": False},
            ]
        )

        result = run_publish(self.manifest_path, self.input_root, self.staging_root)

        self.assertTrue(result["ok"], result["failures"])
        self.assertFalse(result["promotion_authorized"])
        self.assertFalse(result["published"])
        self.assertEqual(len(result["staged_files"]), 2)
        self.assertEqual(result["optional_files_missing"], ["textures/albedo.png"])
        self.assertEqual(len(result["plugin_results"]), 8)

        plan = json.loads(Path(result["promotion_plan_path"]).read_text(encoding="utf-8"))
        self.assertTrue(plan["dry_run"])
        self.assertFalse(plan["promotion_authorized"])
        self.assertFalse(plan["published"])
        for entry in plan["files"]:
            staged = Path(entry["staged_path"])
            self.assertTrue(staged.is_file())
            self.assertEqual(entry["sha256"], hashlib.sha256(staged.read_bytes()).hexdigest())

    def test_preserves_nested_relative_paths_in_staging(self):
        self.write_glb("models/trees/oak/tree.glb")
        self.write_manifest(
            [{"path": "models/trees/oak/tree.glb", "role": "model", "required": True}]
        )

        result = run_publish(self.manifest_path, self.input_root, self.staging_root)

        self.assertTrue(result["ok"], result["failures"])
        staged = Path(result["staged_files"][0]["staged_path"])
        self.assertEqual(
            staged.relative_to(self.staging_root).parts[-5:],
            ("model", "models", "trees", "oak", "tree.glb"),
        )
        self.assertTrue(staged.is_file())

    def test_rejects_unsafe_path_variants(self):
        unsafe_paths = [
            "../outside.glb",
            "/absolute.glb",
            "C:/drive-relative.glb",
            "folder\\nested.glb",
            "folder/../outside.glb",
        ]
        for index, unsafe_path in enumerate(unsafe_paths):
            with self.subTest(path=unsafe_path):
                staging = self.root / f"staging-{index}"
                self.write_manifest(
                    [{"path": unsafe_path, "role": "model", "required": True}]
                )
                result = run_publish(self.manifest_path, self.input_root, staging)
                self.assertFalse(result["ok"])
                self.assertTrue(result["failures"])
                self.assertFalse(staging.exists())

    def test_rejects_invalid_glb_header(self):
        (self.input_root / "bad.glb").write_bytes(b"not-a-glb")
        self.write_manifest([{"path": "bad.glb", "role": "model", "required": True}])

        result = run_publish(self.manifest_path, self.input_root, self.staging_root)

        self.assertFalse(result["ok"])
        self.assertTrue(any("GLB" in failure["error"] for failure in result["failures"]))
        self.assertFalse(result["promotion_plan_path"])

    def test_rejects_missing_required_file(self):
        self.write_manifest([{"path": "missing.glb", "role": "model", "required": True}])

        result = run_publish(self.manifest_path, self.input_root, self.staging_root)

        self.assertFalse(result["ok"])
        self.assertTrue(any("missing" in failure["error"].lower() for failure in result["failures"]))

    def test_cleans_partial_stage_on_extract_failure(self):
        self.write_glb("folder_a/tree.glb")
        self.write_glb("folder_b/tree.glb")
        self.write_manifest(
            [
                {"path": "folder_a/tree.glb", "role": "model", "required": True},
                {"path": "folder_b/tree.glb", "role": "model", "required": True},
            ]
        )
        real_copy = shutil.copy2
        copy_count = 0

        def fail_on_second_copy(source, destination):
            nonlocal copy_count
            copy_count += 1
            if copy_count == 2:
                raise OSError("simulated disk-copy failure")
            return real_copy(source, destination)

        with patch("publish_gate_prototype.pipeline.shutil.copy2", side_effect=fail_on_second_copy):
            result = run_publish(self.manifest_path, self.input_root, self.staging_root)

        self.assertFalse(result["ok"])
        self.assertTrue(result["failed_stage_cleaned"])
        self.assertEqual(result["staged_files"], [])
        self.assertFalse(result["promotion_plan_path"])
        version_root = self.staging_root / "tree-oak-demo" / "v0001"
        self.assertFalse(version_root.exists() and any(version_root.iterdir()))

    def test_staging_cannot_be_inside_input(self):
        self.write_glb()
        self.write_manifest([{"path": "tree.glb", "role": "model", "required": True}])

        with self.assertRaises(PublishGateError):
            run_publish(self.manifest_path, self.input_root, self.input_root / "staging")


if __name__ == "__main__":
    unittest.main()
