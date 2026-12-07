"""Phase 3 Synthetic End-to-End Acceptance Tests — Quality Framework, Capability Registry & Production Pipeline.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Uses temporary directories and temporary SQLite databases ONLY. Never touches production assets or queue rows.
"""

from __future__ import annotations

import json
import sqlite3
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import control_center  # noqa: E402
from tools import gpu_guard, production_pipeline, quality_framework, reprocess_queue_worker, tool_capability_registry  # noqa: E402
from tools.legacy_audit import ensure_audit_schema  # noqa: E402


def _make_temp_db(tmp_dir: str) -> Path:
    db_path = Path(tmp_dir) / "phase3_synthetic.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(
        """
        CREATE TABLE assets (
            asset_id TEXT PRIMARY KEY,
            name TEXT,
            track TEXT,
            top_cat TEXT,
            sub_cat TEXT,
            path TEXT,
            role TEXT,
            tags TEXT,
            preview_rel TEXT,
            qa_verified INTEGER DEFAULT 0,
            score INTEGER DEFAULT 0,
            manual_user_locked INTEGER DEFAULT 0
        );
        """
    )
    ensure_audit_schema(conn)
    reprocess_queue_worker.ensure_worker_schema(conn)
    quality_framework.ensure_quality_schema(conn)
    conn.commit()
    conn.close()
    return db_path


def _write_minimal_png(path: Path, width: int = 256, height: int = 256, rgba: bool = False) -> None:
    """Write a valid PNG image with specified dimensions and color type (RGB or RGBA) without heavy deps."""
    path.parent.mkdir(parents=True, exist_ok=True)
    color_type = 6 if rgba else 2
    bpp = 4 if rgba else 3
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    raw_row = b"\x00" + (b"\x80\x80\x80\xff"[:bpp] * width)
    idat = zlib.compress(raw_row * height, level=1)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    png_bytes = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def _write_synthetic_glb(
    path: Path,
    *,
    with_texture: bool = True,
    with_uv: bool = True,
    skin_bones: list[str] | None = None,
) -> None:
    """Build a valid minimal GLB binary container with optional textured material, UV, and skin."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # 3 vertices forming 1 valid triangle + 3 UV coords + 3 uint16 indices
    pos_bytes = struct.pack("<9f", 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    uv_bytes = struct.pack("<6f", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0)
    idx_bytes = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"  # padded to 4-byte boundary
    dummy_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24

    bin_blob = bytearray()
    bv_list: list[dict] = []
    acc_list: list[dict] = []

    def add_bv(data: bytes) -> int:
        off = len(bin_blob)
        bin_blob.extend(data)
        while len(bin_blob) % 4 != 0:
            bin_blob.append(0)
        bv_list.append({"buffer": 0, "byteOffset": off, "byteLength": len(data)})
        return len(bv_list) - 1

    bv_pos = add_bv(pos_bytes)
    acc_list.append({"bufferView": bv_pos, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 0.0]})
    bv_idx = add_bv(idx_bytes[:6])
    acc_list.append({"bufferView": bv_idx, "componentType": 5123, "count": 3, "type": "SCALAR"})

    attrs: dict[str, int] = {"POSITION": 0}
    if with_uv:
        bv_uv = add_bv(uv_bytes)
        acc_list.append({"bufferView": bv_uv, "componentType": 5126, "count": 3, "type": "VEC2"})
        attrs["TEXCOORD_0"] = len(acc_list) - 1

    gltf: dict = {
        "asset": {"version": "2.0", "generator": "phase3-synthetic-fixture"},
        "buffers": [{"byteLength": 0}],
        "bufferViews": bv_list,
        "accessors": acc_list,
        "meshes": [{"primitives": [{"attributes": attrs, "indices": 1, "material": 0, "mode": 4}]}],
        "nodes": [{"mesh": 0, "name": "MeshRoot"}],
        "materials": [{"name": "Mat0", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1.0]}}],
    }

    if with_texture:
        bv_img = add_bv(dummy_png)
        gltf["images"] = [{"bufferView": bv_img, "mimeType": "image/png"}]
        gltf["textures"] = [{"source": 0}]
        gltf["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}

    if skin_bones is not None:
        joint_indices: list[int] = []
        for bname in skin_bones:
            joint_indices.append(len(gltf["nodes"]))
            gltf["nodes"].append({"name": bname})
        gltf["skins"] = [{"joints": joint_indices}]

    while len(bin_blob) % 4 != 0:
        bin_blob.append(0)
    gltf["buffers"][0]["byteLength"] = len(bin_blob)
    js_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(js_bytes) % 4 != 0:
        js_bytes += b" "

    total_len = 12 + 8 + len(js_bytes) + 8 + len(bin_blob)
    glb = (
        struct.pack("<III", 0x46546C67, 2, total_len)
        + struct.pack("<II", len(js_bytes), 0x4E4F534A)
        + js_bytes
        + struct.pack("<II", len(bin_blob), 0x004E4942)
        + bytes(bin_blob)
    )
    path.write_bytes(glb)


class TestPhase3QualityAndPipeline(unittest.TestCase):
    def test_01_category_profiles_and_valid_static_prop_ready(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "crate.obj"
            src.write_text("v 0 0 0\n", encoding="utf-8")
            out_dir = Path(td) / "out"
            asset = {"asset_id": "prop_01", "name": "Wooden Crate Prop", "track": "3D_ASSET", "path": str(src)}

            def fake_exec(spec, rec, candidate_out: Path):
                _write_synthetic_glb(candidate_out, with_texture=True, with_uv=True)
                return {"ok": True, "output_path": str(candidate_out)}

            db = _make_temp_db(td)
            res = production_pipeline.execute_production_workflow(
                asset,
                "material_generation_consistency",
                output_dir=out_dir,
                db_path=db,
                executor_fn=fake_exec,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "confidence": 0.96, "reason": "Clean prop", "model_version": "mock-vision-1"},
                use_gpu_guard=False,
            )
            self.assertTrue(res["ok"])
            q = res["quality"]
            self.assertEqual(q["decision_state"], "ready")
            self.assertEqual(q["category"], "static_3d_prop")
            self.assertEqual(q["weighted_score"], 100.0)
            self.assertIsNotNone(q["source_checksum"])
            self.assertIsNotNone(q["output_checksum"])
            self.assertNotEqual(Path(res["output_path"]).resolve(), src.resolve())

            # Reproducible provenance persisted in DB
            summary = quality_framework.summarize_quality_validations(db)
            self.assertEqual(summary["total_validated"], 1)
            self.assertEqual(summary["by_state"]["ready"], 1)

    def test_02_prop_missing_textures_rejected_even_if_vision_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            glb = Path(td) / "no_tex.glb"
            # Zero materials / missing texture
            _write_synthetic_glb(glb, with_texture=False, with_uv=True)
            asset = {"asset_id": "prop_notex", "name": "Barrel Prop", "track": "3D_ASSET", "path": str(glb)}
            q = quality_framework.evaluate_asset_quality(
                asset,
                output_path=glb,
                processing_succeeded=True,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "LLM falsely optimistic"},
                extra_validators=[
                    lambda a, p: {"check_id": "missing_texture_contract", "validator": "materials", "title": "Texture required", "severity": "critical", "weight": 20.0, "threshold": {}, "applicable": True, "status": "FAIL", "measured": {"has_textured_material": False}, "message": "Missing required diffuse texture"}
                ],
            )
            self.assertEqual(q["decision_state"], "rejected")
            self.assertFalse(q["ok"])
            self.assertTrue(q["critical_failures"])

    def test_03_character_invalid_legacy_17_bone_rig_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            glb = Path(td) / "legacy_char.glb"
            legacy_bones = [
                "Hips", "Spine", "Chest", "Neck", "Head",
                "UpperArm.L", "LowerArm.L", "Hand.L", "UpperLeg.L", "LowerLeg.L", "Foot.L",
                "UpperArm.R", "LowerArm.R", "Hand.R", "UpperLeg.R", "LowerLeg.R", "Foot.R",
            ]
            _write_synthetic_glb(glb, with_texture=True, with_uv=True, skin_bones=legacy_bones)
            asset = {"asset_id": "char_legacy", "name": "Knight Character", "track": "3D_CHARACTER", "path": str(glb)}
            q = quality_framework.evaluate_asset_quality(
                asset,
                output_path=glb,
                processing_succeeded=True,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "Looks ok"},
            )
            self.assertEqual(q["category"], "character_humanoid")
            self.assertEqual(q["decision_state"], "rejected")
            self.assertTrue(any("humanoid_rig_validity" in c for c in q["critical_failures"]))

    def test_04_valid_pbr_material_set_and_invalid_texture_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pbr_dir = Path(td) / "stone_pbr"
            _write_minimal_png(pbr_dir / "Stone_Albedo.png", 512, 512)
            _write_minimal_png(pbr_dir / "Stone_Normal.png", 512, 512)
            _write_minimal_png(pbr_dir / "Stone_Roughness.png", 512, 512)
            asset_ok = {"asset_id": "pbr_ok", "name": "Stone Wall PBR", "track": "PBR_TEXTURE", "path": str(pbr_dir)}
            q_ok = quality_framework.evaluate_asset_quality(
                asset_ok,
                output_path=pbr_dir,
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "Clean seamless PBR"},
            )
            self.assertEqual(q_ok["category"], "pbr_material_set")
            self.assertEqual(q_ok["decision_state"], "ready")

            # Corrupt 2D/UI texture output -> rejected
            bad_tex = Path(td) / "corrupt_ui_icon.png"
            bad_tex.write_bytes(b"NOT_A_VALID_PNG_DATA" * 8)
            asset_bad = {"asset_id": "ui_bad", "name": "Health UI Icon", "track": "2D_ASSET", "path": str(bad_tex)}
            q_bad = quality_framework.evaluate_asset_quality(asset_bad, output_path=bad_tex)
            self.assertEqual(q_bad["category"], "ui_sprite")
            self.assertEqual(q_bad["decision_state"], "rejected")

    def test_05_processing_failure_and_validator_error_cannot_become_ready(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            db = _make_temp_db(td)
            asset = {"asset_id": "fail_proc", "name": "Pistol Weapon", "track": "3D_ASSET", "path": str(Path(td) / "pistol.obj")}

            def failing_exec(spec, rec, out_p: Path):
                return {"ok": False, "error": "SIMULATED_COMFY_OOM"}

            res = production_pipeline.execute_production_workflow(
                asset,
                "texture_generation_refinement",
                output_dir=out_dir,
                db_path=db,
                executor_fn=failing_exec,
                use_gpu_guard=False,
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["quality"]["decision_state"], "rejected")

            # Validator exception -> ERROR -> rejected
            glb = Path(td) / "ok_mesh.glb"
            _write_synthetic_glb(glb, with_texture=True, with_uv=True)

            def exploding_validator(rec, prof):
                raise RuntimeError("Validator crash")

            q_err = quality_framework.evaluate_asset_quality(
                {"asset_id": "err_val", "name": "Table Prop", "track": "3D_ASSET", "path": str(glb)},
                output_path=glb,
                extra_validators=[exploding_validator],
                vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "ok"},
            )
            self.assertEqual(q_err["decision_state"], "rejected")
            self.assertTrue(any("RuntimeError" in e for e in q_err["errors"]))

    def test_06_visual_uncertainty_routes_to_manual_review_never_ready(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            glb = Path(td) / "chair.glb"
            _write_synthetic_glb(glb, with_texture=True, with_uv=True)
            asset = {"asset_id": "vis_uncertain", "name": "Wooden Chair", "track": "3D_ASSET", "path": str(glb)}

            # Case A: visual model unavailable (vision_fn=None)
            q_none = quality_framework.evaluate_asset_quality(asset, output_path=glb, vision_fn=None)
            self.assertEqual(q_none["decision_state"], "needs_manual_review")
            self.assertTrue(q_none["requires_human_review"])

            # Case B: visual model returns NEEDS_REVIEW / UNCERTAIN
            q_unc = quality_framework.evaluate_asset_quality(
                asset,
                output_path=glb,
                vision_fn=lambda a, c, p: {"verdict": "NEEDS_REVIEW", "confidence": 0.41, "reason": "Possible seam artifact"},
            )
            self.assertEqual(q_unc["decision_state"], "needs_manual_review")

    def test_07_manual_lock_and_legacy_unverified_protection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            called = []
            locked_asset = {"asset_id": "locked_01", "name": "Hero Sword", "track": "3D_ASSET", "path": "", "manual_user_locked": 1}
            res = production_pipeline.execute_production_workflow(
                locked_asset,
                "material_generation_consistency",
                output_dir=out_dir,
                executor_fn=lambda s, a, p: (called.append(a), {"ok": True})[1],
                use_gpu_guard=False,
                persist_db=False,
            )
            self.assertFalse(res["executed"])
            self.assertEqual(called, [])
            self.assertEqual(res["quality"]["decision_state"], "manual_user_locked")

            # Legacy unverified preserves historical state without forcing rejection
            q_legacy = quality_framework.evaluate_asset_quality(
                {"asset_id": "leg_01", "name": "Old Barrel", "track": "3D_ASSET", "path": ""},
                legacy_only=True,
            )
            self.assertEqual(q_legacy["decision_state"], "legacy_unverified")

    def test_08_queue_integration_and_gpu_comfy_free_and_source_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            src_obj = Path(td) / "original_prop.obj"
            src_obj.write_bytes(b"v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
            orig_bytes = src_obj.read_bytes()

            conn = sqlite3.connect(str(db))
            conn.execute("INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES ('q1', 'Prop', '3D_ASSET', ?, 0)", (str(src_obj),))
            conn.executemany(
                "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?, 'queued', '2026-12-06', '2026-12-06')",
                [("q1", "factory_rerun_cleanup", 2, "topo"), ("q1", "hunyuan_paint", 1, "paint")],
            )
            conn.commit()
            conn.close()

            # Quality gate rejects stage 2 -> stage 3 (hunyuan_paint) MUST NOT execute!
            ran: list[str] = []
            reprocess_queue_worker.run_worker_batch(
                db_path=db,
                limit=5,
                max_retries=1,
                executor_fn=lambda t: (ran.append(t["action"]), {"ok": True})[1],
                quality_validator_fn=lambda t, r: {"decision_state": "rejected", "explanation": "Degenerate mesh"},
                use_gpu_guard=False,
            )
            self.assertEqual(ran, ["factory_rerun_cleanup"])
            self.assertEqual(src_obj.read_bytes(), orig_bytes)  # original source NEVER modified

            # Now test ComfyUI workflow invokes gpu_guard with uses_comfyui=True (calling comfy_free)
            lock_path = Path(td) / "gpu.lock"
            unhealthy_path = Path(td) / "gpu_unhealthy.json"
            with (
                mock.patch.object(gpu_guard, "GPU_LOCK", lock_path),
                mock.patch.object(gpu_guard, "UNHEALTHY_FLAG", unhealthy_path),
                mock.patch.object(gpu_guard, "port_open", return_value=False),
                mock.patch.object(gpu_guard, "comfy_free", return_value={"ok": True}) as mock_free,
            ):
                with (
                    mock.patch.object(production_pipeline, "gpu_job", side_effect=lambda **kw: gpu_guard.gpu_job(lock_path=lock_path, **kw)),
                ):
                    res = production_pipeline.execute_production_workflow(
                        {"asset_id": "hy1", "name": "Helmet", "track": "3D_ASSET", "path": str(src_obj)},
                        "texture_generation_refinement",
                        output_dir=Path(td) / "hy_out",
                        db_path=db,
                        executor_fn=lambda s, a, p: (_write_synthetic_glb(p, with_texture=True, with_uv=True), {"ok": True, "output_path": str(p)})[1],
                        vision_fn=lambda a, c, p: {"verdict": "PASS", "reason": "Clean"},
                        use_gpu_guard=True,
                    )
                    self.assertTrue(res["ok"])
            mock_free.assert_called_once()
            self.assertFalse(lock_path.exists())

    def test_09_capability_registry_and_control_center_phase3_status(self) -> None:
        reg = tool_capability_registry.build_capability_registry(probe_live=False)
        self.assertEqual(reg["registry_version"], tool_capability_registry.REGISTRY_VERSION)
        by_id = {t["tool_id"]: t for t in reg["tools"]}
        self.assertEqual(by_id["game_asset_optimizer"]["verification_state"], "missing")
        self.assertEqual(by_id["mvadapter"]["verification_state"], "installed_unverified")
        self.assertEqual(by_id["txtai_search_service"]["gpu_required"], False)

        st = control_center.get_phase3_status(probe_live=False)
        self.assertEqual(st["framework_version"], quality_framework.FRAMEWORK_VERSION)
        self.assertGreaterEqual(st["profile_count"], 11)
        self.assertEqual(len(st["workflow_families"]), 7)
        self.assertEqual(st["worker_lifecycle"]["mode"], "on_demand")


if __name__ == "__main__":
    unittest.main()
