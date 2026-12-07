"""Phase 1 Unit Tests — Legacy Audit, Rescue Dispatch, Unified Search, DB Safety.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

All tests run against temporary SQLite databases and mocked dependencies.
Zero real library mutation, zero GPU required.
"""

from __future__ import annotations

import json
import sqlite3
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import control_center  # noqa: E402
import studio_core  # noqa: E402
import unified_search as usearch  # noqa: E402
from tools import close_non3d_gaps, gpu_guard, legacy_audit, rescue_corrupt_assets  # noqa: E402


def _create_temp_db(db_path: Path, rows: list[dict]) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE assets (
            asset_id TEXT PRIMARY KEY,
            name TEXT,
            top_cat TEXT,
            sub_cat TEXT,
            track TEXT,
            path TEXT,
            is_dir INTEGER DEFAULT 1,
            size_mb REAL DEFAULT 1.0,
            file_count INTEGER DEFAULT 1,
            formats_json TEXT DEFAULT '[]',
            rigged INTEGER DEFAULT 0,
            poly_est INTEGER DEFAULT 0,
            max_tex_res TEXT DEFAULT '',
            pbr_channels_json TEXT DEFAULT '[]',
            audio_sample_rel TEXT DEFAULT '',
            has_preview INTEGER DEFAULT 0,
            preview_rel TEXT DEFAULT '',
            score INTEGER DEFAULT 5,
            status TEXT DEFAULT 'READY',
            role TEXT DEFAULT '',
            art_style TEXT DEFAULT '',
            arabic_summary TEXT DEFAULT '',
            themes_json TEXT DEFAULT '[]',
            qa_verified INTEGER DEFAULT 1,
            vision_qa_status TEXT DEFAULT 'PASS',
            relink_status TEXT DEFAULT 'RELINKED_PASS',
            user_flagged INTEGER DEFAULT 0,
            manual_user_locked INTEGER DEFAULT 0
        )
    """)
    for r in rows:
        cols = list(r.keys())
        placeholders = ",".join("?" for _ in cols)
        conn.execute(f"INSERT INTO assets ({','.join(cols)}) VALUES ({placeholders})", tuple(r[c] for c in cols))
    conn.commit()
    conn.close()


def _make_minimal_glb(path: Path, *, joints: list[str] | None = None, broken_tex: bool = False,
                      textured: bool = True, degenerate: bool = False) -> None:
    """Build a valid binary GLB file in pure Python for structural inspection tests."""
    if degenerate:
        # 3 identical vertices -> degenerate triangle
        pos_bytes = struct.pack("<9f", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        pmin, pmax = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    else:
        pos_bytes = struct.pack("<9f", 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
        pmin, pmax = [0.0, 0.0, 0.0], [1.0, 1.0, 0.0]
    uv_bytes = struct.pack("<6f", 0.0, 0.0, 1.0, 0.0, 0.0, 1.0)
    idx_bytes = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"  # pad to 4-byte alignment
    png_stub = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    binc = pos_bytes + uv_bytes + idx_bytes + png_stub
    while len(binc) % 4 != 0:
        binc += b"\x00"

    bv = [
        {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes)},
        {"buffer": 0, "byteOffset": len(pos_bytes), "byteLength": len(uv_bytes)},
        {"buffer": 0, "byteOffset": len(pos_bytes) + len(uv_bytes), "byteLength": 6},
        {"buffer": 0, "byteOffset": len(pos_bytes) + len(uv_bytes) + len(idx_bytes), "byteLength": len(png_stub)},
    ]
    accessors = [
        {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": pmin, "max": pmax},
        {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"},
        {"bufferView": 2, "componentType": 5123, "count": 3, "type": "SCALAR"},
    ]
    mat: dict = {"name": "TestMat", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.4, 0.2, 1.0]}}
    textures = []
    images = []
    if textured:
        mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        textures.append({"source": 99 if broken_tex else 0})
        images.append({"bufferView": 3, "mimeType": "image/png"})

    nodes = [{"name": "MeshNode", "mesh": 0}]
    skins = []
    if joints:
        joint_indices = []
        for jn in joints:
            joint_indices.append(len(nodes))
            nodes.append({"name": jn})
        skins.append({"joints": joint_indices})

    js = {
        "asset": {"version": "2.0", "generator": "TestSuite"},
        "buffers": [{"byteLength": len(binc)}],
        "bufferViews": bv,
        "accessors": accessors,
        "materials": [mat],
        "textures": textures,
        "images": images,
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
        "nodes": nodes,
        "skins": skins,
    }
    js_bytes = json.dumps(js).encode("utf-8")
    while len(js_bytes) % 4 != 0:
        js_bytes += b" "
    total_len = 12 + 8 + len(js_bytes) + 8 + len(binc)
    glb = struct.pack("<III", 0x46546C67, 2, total_len)
    glb += struct.pack("<II", len(js_bytes), 0x4E4F534A) + js_bytes
    glb += struct.pack("<II", len(binc), 0x004E4942) + binc
    path.write_bytes(glb)


class TestPhase1AuditAndSearch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "knowledge.db"

    def tearDown(self):
        self.tmp.cleanup()

    def _base_row(self, **kw) -> dict:
        row = {
            "asset_id": "a1", "name": "Knight", "top_cat": "01_Characters", "sub_cat": "Medieval",
            "track": "3D_CHARACTER", "path": str(self.root / "a1"), "score": 5, "qa_verified": 1,
            "vision_qa_status": "PASS", "relink_status": "RELINKED_PASS", "rigged": 1,
            "manual_user_locked": 0, "poly_est": 0, "preview_rel": "", "audio_sample_rel": "",
            "pbr_channels_json": "[]", "role": "hero", "arabic_summary": "فارس", "themes_json": '["Fantasy"]',
        }
        row.update(kw)
        return row

    def test_01_legacy_17_bone_detection_on_humanoid(self):
        glb_p = self.root / "knight_game_ready.glb"
        _make_minimal_glb(glb_p, joints=sorted(legacy_audit.LEGACY_RIG_BONES))
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        glb["triangles"] = 500
        ev = {"path_exists": True, "source_models": ["knight.fbx"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 1}
        f = legacy_audit.evaluate_asset(self._base_row(), ev)
        self.assertIn("legacy_17_bone_rig", f["reason_codes"])
        self.assertEqual(f["state"], "legacy_suspect")
        self.assertEqual(f["next_action"], "professional_rerig")

    def test_02_non_humanoid_exclusion_and_misapplied_rig_flag(self):
        self.assertTrue(legacy_audit.is_non_humanoid({"name": "Horse Big", "role": "animal", "sub_cat": ""}))
        self.assertFalse(legacy_audit.is_non_humanoid({"name": "Armored Knight", "role": "character", "sub_cat": ""}))
        glb_p = self.root / "horse_game_ready.glb"
        _make_minimal_glb(glb_p, joints=sorted(legacy_audit.LEGACY_RIG_BONES))
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        glb["triangles"] = 500
        ev = {"path_exists": True, "source_models": ["horse.fbx"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 1}
        f = legacy_audit.evaluate_asset(self._base_row(name="Horse Big"), ev)
        self.assertIn("humanoid_rig_on_nonhumanoid", f["reason_codes"])
        self.assertEqual(f["state"], "repair_required")

    def test_03_stale_historical_qa_detection(self):
        glb_p = self.root / "old_game_ready.glb"
        _make_minimal_glb(glb_p)
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH - 86400  # older than factory v2
        glb["triangles"] = 100
        ev = {"path_exists": True, "source_models": ["old.fbx"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 1}
        f = legacy_audit.evaluate_asset(self._base_row(track="3D_ASSET", rigged=0, score=5, qa_verified=1), ev)
        self.assertIn("legacy_workflow_v1", f["reason_codes"])
        self.assertTrue(f["stale_approval"])

    def test_04_valid_original_material_preserved_passes(self):
        glb_p = self.root / "good_game_ready.glb"
        _make_minimal_glb(glb_p, textured=True, broken_tex=False)
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        glb["triangles"] = 100
        ev = {"path_exists": True, "source_models": ["good.fbx"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 2}
        f = legacy_audit.evaluate_asset(self._base_row(track="3D_ASSET", rigged=0), ev)
        self.assertEqual(f["state"], "verified_current")
        self.assertFalse(f["stale_approval"])

    def test_05_broken_material_detection(self):
        glb_p = self.root / "broken_game_ready.glb"
        _make_minimal_glb(glb_p, textured=True, broken_tex=True)
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        glb["triangles"] = 100
        ev = {"path_exists": True, "source_models": ["broken.fbx"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 1}
        f = legacy_audit.evaluate_asset(self._base_row(track="3D_ASSET", rigged=0), ev)
        self.assertIn("broken_texture_refs", f["reason_codes"])
        self.assertEqual(f["state"], "repair_required")

    def test_06_topology_defect_classification(self):
        glb_p = self.root / "degen_game_ready.glb"
        _make_minimal_glb(glb_p, degenerate=True)
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        ev = {"path_exists": True, "source_models": ["degen.obj"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 1}
        f = legacy_audit.evaluate_asset(self._base_row(track="3D_ASSET", rigged=0), ev)
        self.assertIn("degenerate_triangles_high", f["reason_codes"])
        self.assertEqual(f["state"], "repair_required")

    def test_07_missing_source_handling(self):
        f = legacy_audit.evaluate_asset(self._base_row(path=str(self.root / "does_not_exist")), {"path_exists": False})
        self.assertEqual(f["state"], "missing_source")
        self.assertFalse(f["safe_to_queue"])
        self.assertTrue(f["manual_intervention"])

    def test_08_locked_asset_exclusion(self):
        row = self._base_row(manual_user_locked=1, score=5, qa_verified=1)
        f = legacy_audit.evaluate_asset(row, {"path_exists": False})
        self.assertEqual(f["state"], "locked_skip")
        self.assertTrue(f["locked_skip"])
        self.assertFalse(f["safe_to_queue"])

        _create_temp_db(self.db, [row])
        conn = studio_core.get_db_connection(self.db)
        try:
            st = legacy_audit.apply_findings(conn, [f], "run-lock-test", demote=True)
            self.assertEqual(st["queued"], 0)
            self.assertEqual(st["demoted_qa"], 0)
            qa = conn.execute("SELECT qa_verified FROM assets WHERE asset_id='a1'").fetchone()[0]
            self.assertEqual(qa, 1)
        finally:
            conn.close()

    def test_09_idempotent_queue_creation(self):
        row = self._base_row(asset_id="q1", track="3D_ASSET", rigged=0, relink_status="NEEDS_HY3D_PAINT")
        _create_temp_db(self.db, [row])
        glb_p = self.root / "q1_game_ready.glb"
        _make_minimal_glb(glb_p, textured=False)
        glb = legacy_audit.inspect_glb(glb_p)
        glb["mtime"] = legacy_audit.FACTORY_V2_EPOCH + 100
        glb["triangles"] = 100
        ev = {"path_exists": True, "source_models": ["q1.obj"], "external_models": [],
              "glb": glb, "preview": {"exists": True}, "image_files": 0}
        f = legacy_audit.evaluate_asset(row, ev)
        conn = studio_core.get_db_connection(self.db)
        try:
            s1 = legacy_audit.apply_findings(conn, [f], "run-1")
            s2 = legacy_audit.apply_findings(conn, [f], "run-2")
            cnt = conn.execute("SELECT COUNT(*) FROM reprocess_queue WHERE asset_id='q1'").fetchone()[0]
            self.assertGreaterEqual(s1["queued"], 1)
            self.assertEqual(s2["queued"], 0, "Second run must be idempotent and not duplicate queue rows")
            self.assertEqual(cnt, s1["queued"])
        finally:
            conn.close()

    def test_10_rescue_and_non3d_dispatch_registration(self):
        self.assertIn("rescue_corrupt", control_center.DISPATCH_JOBS)
        self.assertIn("close_non3d", control_center.DISPATCH_JOBS)
        self.assertIn("legacy_audit", control_center.DISPATCH_JOBS)
        self.assertNotIn("rescue_corrupt", control_center._GPU_TRACKS)
        self.assertNotIn("close_non3d", control_center._GPU_TRACKS)

    def test_11_search_fusion_and_fallbacks(self):
        rows = [
            self._base_row(asset_id="id1", name="Tactical Helmet", track="3D_ASSET", score=5, qa_verified=1),
            self._base_row(asset_id="id2", name="SciFi Rifle", track="3D_ASSET", score=5, qa_verified=1),
            self._base_row(asset_id="id3", name="Forest Ambient", track="AUDIO", score=4, qa_verified=0),
        ]
        _create_temp_db(self.db, rows)
        # Hybrid fusion across all 3 engines
        res = usearch.unified_search(
            "tactical", mode="hybrid", db_path=self.db,
            fts5_fn=lambda q, lim: {"ok": True, "ids": ["id1", "id2"]},
            semantic_fn=lambda q, lim: {"ok": True, "ids": ["id2", "id1"]},
            scene_fn=lambda q, lim: {"ok": True, "ids": ["id1"]},
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["ids"][0], "id1")
        self.assertEqual(set(res["engines_used"]), {"fts5", "txtai", "scene_bm25"})
        self.assertEqual(len(res["ids"]), len(set(res["ids"])))

        # Fallback when txtai is unavailable
        res_no_txtai = usearch.unified_search(
            "tactical", mode="hybrid", db_path=self.db,
            fts5_fn=lambda q, lim: {"ok": True, "ids": ["id1"]},
            semantic_fn=lambda q, lim: {"ok": False, "error": "TXTAI_DOWN", "ids": []},
            scene_fn=lambda q, lim: {"ok": True, "ids": ["id1", "id2"]},
        )
        self.assertTrue(res_no_txtai["ok"])
        self.assertIn("txtai", res_no_txtai["engines_unavailable"])
        self.assertIn("id1", res_no_txtai["ids"])

        # Fallback when FTS5 is unavailable
        res_no_fts5 = usearch.unified_search(
            "tactical", mode="hybrid", db_path=self.db,
            fts5_fn=lambda q, lim: {"ok": False, "error": "FTS5_DOWN", "ids": []},
            semantic_fn=lambda q, lim: {"ok": True, "ids": ["id2"]},
            scene_fn=lambda q, lim: {"ok": True, "ids": ["id1"]},
        )
        self.assertTrue(res_no_fts5["ok"])
        self.assertIn("fts5", res_no_fts5["engines_unavailable"])
        self.assertEqual(set(res_no_fts5["ids"]), {"id1", "id2"})

    def test_12_backward_compatible_search_routes_present(self):
        src = (PIPE_DIR / "studio_gallery_server.py").read_text(encoding="utf-8")
        for route in ('"/api/search"', '"/api/search-semantic"', '"/api/search-fts5"', '"/api/similar-visual"'):
            self.assertIn(route, src)

    def test_13_readonly_db_blocks_writes_and_transaction_rollback(self):
        _create_temp_db(self.db, [self._base_row(asset_id="ro1")])
        ro = legacy_audit.open_ro(self.db)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                ro.execute("UPDATE assets SET score=1 WHERE asset_id='ro1'")
        finally:
            ro.close()

        # Transaction rollback on failure in apply_findings
        conn = studio_core.get_db_connection(self.db)
        try:
            bad_finding = {"asset_id": "ro1", "state": "repair_required", "track": "3D_ASSET",
                           "prev": {"score": 5, "qa_verified": 1, "vision_qa_status": "PASS", "relink_status": "RELINKED_PASS"},
                           "reason_codes": None, "reason": "boom", "evidence": {}, "next_action": "x",
                           "priority": 1, "safe_to_queue": True, "manual_intervention": False,
                           "locked_skip": False, "stale_approval": True, "unreliable_approval": True, "workflow": "v1"}
            with self.assertRaises(TypeError):
                legacy_audit.apply_findings(conn, [bad_finding], "run-rb")
            cnt = conn.execute("SELECT COUNT(*) FROM asset_audit").fetchone()[0]
            self.assertEqual(cnt, 0, "Failed transaction must roll back completely")
        finally:
            conn.close()

    def test_14_no_accidental_asset_production_during_audit_and_dry_run_rescue(self):
        asset_dir = self.root / "asset_dir"
        asset_dir.mkdir()
        src_obj = asset_dir / "prop.obj"
        src_obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="utf-8")
        _create_temp_db(self.db, [self._base_row(asset_id="p1", track="3D_ASSET", path=str(asset_dir), rigged=0)])
        before_files = set(asset_dir.iterdir())
        prod_rep_mtime = legacy_audit.REPORT_PATH.stat().st_mtime_ns if legacy_audit.REPORT_PATH.exists() else None
        prod_fnd_mtime = legacy_audit.FINDINGS_PATH.stat().st_mtime_ns if legacy_audit.FINDINGS_PATH.exists() else None
        tmp_rep = self.root / "tmp_audit_report.json"
        tmp_fnd = self.root / "tmp_audit_findings.jsonl"
        legacy_audit.run_audit(
            db_path=self.db, apply=False, assets_root=self.root, workers=1,
            report_path=tmp_rep, findings_path=tmp_fnd,
        )
        self.assertEqual(set(asset_dir.iterdir()), before_files, "Audit must never create new asset files")
        self.assertTrue(tmp_rep.is_file() and tmp_fnd.is_file())
        if prod_rep_mtime is not None:
            self.assertEqual(legacy_audit.REPORT_PATH.stat().st_mtime_ns, prod_rep_mtime, "Test leaked write to production report")
        if prod_fnd_mtime is not None:
            self.assertEqual(legacy_audit.FINDINGS_PATH.stat().st_mtime_ns, prod_fnd_mtime, "Test leaked write to production findings")

        # Non-3D close_non3d_gaps dry-run + strict evidence (thumbnail alone does not promote)
        pbr_dir = self.root / "pbr_only_thumb"
        pbr_dir.mkdir()
        (pbr_dir / "preview.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
        db2 = self.root / "knowledge2.db"
        _create_temp_db(db2, [self._base_row(asset_id="pbr1", track="PBR_TEXTURE", path=str(pbr_dir), score=4, qa_verified=0)])
        res = close_non3d_gaps.close_non3d_gaps(dry_run=True, db_path=db2, assets_root=self.root)
        self.assertEqual(res["upgraded"]["PBR_TEXTURE"], 0, "Single image without PBR channels must not auto-promote")

    def test_15_legacy_17_bone_alt_naming_and_custom_17_joint_not_flagged(self):
        # 1. Legacy alternate naming (Pelvis / Forearm / Thigh / Shin) -> detected
        glb_alt = self.root / "soldier_alt_game_ready.glb"
        _make_minimal_glb(glb_alt, joints=sorted(legacy_audit.LEGACY_RIG_BONES_V1_ALT))
        rig_alt = legacy_audit.analyze_rig(legacy_audit.inspect_glb(glb_alt))
        self.assertTrue(rig_alt["legacy_17_signature"])

        # 2. Original naming (Hips / LowerArm / UpperLeg / LowerLeg) -> still detected
        glb_orig = self.root / "soldier_orig_game_ready.glb"
        _make_minimal_glb(glb_orig, joints=sorted(legacy_audit.LEGACY_RIG_BONES))
        rig_orig = legacy_audit.analyze_rig(legacy_audit.inspect_glb(glb_orig))
        self.assertTrue(rig_orig["legacy_17_signature"])

        # 3. Custom / arbitrary 17-joint rig -> NOT blindly flagged as legacy defect
        custom_17 = [f"CustomBone_{i:02d}" for i in range(17)]
        glb_custom = self.root / "custom_17_game_ready.glb"
        _make_minimal_glb(glb_custom, joints=custom_17)
        rig_custom = legacy_audit.analyze_rig(legacy_audit.inspect_glb(glb_custom))
        self.assertEqual(rig_custom["joints"], 17)
        self.assertFalse(rig_custom["legacy_17_signature"])

    def test_16_queue_stage_ordering_topology_before_paint(self):
        # Topology/UV priority (3) must strictly precede Materials/Hunyuan Paint (4), and Rig (2) precedes both
        self.assertLess(legacy_audit.REASONS["rig_claimed_but_no_skin"][0], legacy_audit.REASONS["nonmanifold_high"][0])
        self.assertLess(legacy_audit.REASONS["nonmanifold_high"][0], legacy_audit.REASONS["material_untextured_needs_paint"][0])
        self.assertLess(legacy_audit.REASONS["textured_material_without_uv"][0], legacy_audit.REASONS["material_untextured_needs_paint"][0])
        ordered = legacy_audit.order_asset_actions([
            "regenerate_preview", "hunyuan_paint", "factory_rerun_cleanup", "verify_rig_in_original_then_rerun"
        ])
        self.assertEqual(
            ordered,
            ["verify_rig_in_original_then_rerun", "factory_rerun_cleanup", "hunyuan_paint", "regenerate_preview"],
        )

    def test_17_gallery_gpu_routes_use_shared_gpu_guard_and_release_on_error(self):
        src = (PIPE_DIR / "studio_gallery_server.py").read_text(encoding="utf-8")
        self.assertIn("verification-before-completion", src)
        self.assertIn('gpu_job(owner=f"gallery_reclassify:{aid}", uses_comfyui=False)', src)
        self.assertIn('gpu_job(owner=f"gallery_hunyuan_paint:{aid}", uses_comfyui=True)', src)

        # Verify gpu_job acquires & releases a temp lock cleanly on both success and exception (no real GPU touched)
        tmp_lock = self.root / "gpu.lock"
        with mock.patch.object(gpu_guard, "port_open", return_value=False), \
             mock.patch.object(gpu_guard, "is_unhealthy", return_value=False), \
             mock.patch.object(gpu_guard, "comfy_free", return_value={"ok": True}) as mock_free:
            with gpu_guard.gpu_job("test_ok", uses_comfyui=True, lock_path=tmp_lock):
                self.assertTrue(tmp_lock.exists())
            self.assertFalse(tmp_lock.exists())
            mock_free.assert_called_once()

            with self.assertRaises(RuntimeError):
                with gpu_guard.gpu_job("test_fail", uses_comfyui=True, lock_path=tmp_lock):
                    self.assertTrue(tmp_lock.exists())
                    raise RuntimeError("simulated timeout")
            self.assertFalse(tmp_lock.exists())
            self.assertEqual(mock_free.call_count, 2)


if __name__ == "__main__":
    unittest.main()
