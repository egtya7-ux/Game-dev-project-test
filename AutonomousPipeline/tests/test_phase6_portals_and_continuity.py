"""Phase 6 Integration Tests — Unity Portal, Visual Studio Portal, Unified Capability Registry & Workflow Continuity.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools import reprocess_queue_worker, tool_capability_registry  # noqa: E402
from tools.legacy_audit import ensure_audit_schema  # noqa: E402


def _make_temp_db(tmp_dir: str) -> Path:
    db = Path(tmp_dir) / "phase6_continuity.db"
    conn = sqlite3.connect(str(db))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE assets (asset_id TEXT PRIMARY KEY, name TEXT, track TEXT, path TEXT, manual_user_locked INTEGER DEFAULT 0)")
    ensure_audit_schema(conn)
    reprocess_queue_worker.ensure_worker_schema(conn)
    conn.commit()
    conn.close()
    return db


class TestPhase6PortalsAndContinuity(unittest.TestCase):
    def test_01_phase5_pilot_manifest_closed_as_deferred(self) -> None:
        mf = PIPE_DIR / "pilot_staging" / "pilot_manifest.json"
        self.assertTrue(mf.is_file())
        data = json.loads(mf.read_text(encoding="utf-8"))
        self.assertEqual(data["authorization_status"], "DEFERRED_BY_PHASE6")
        self.assertTrue(data["deferred"])
        self.assertFalse(data["executed"])
        self.assertEqual(data["candidate_count"], 17)

    def test_02_unity_portal_discovery_and_optional_isolation(self) -> None:
        up = tool_capability_registry.discover_unity_portal(probe_live=False)
        self.assertEqual(up["portal"], "unity")
        self.assertGreaterEqual(up["package_count"], 50)
        by_id = {c["tool_id"]: c for c in up["capabilities"]}
        self.assertEqual(by_id["unity_editor_project"]["verification_state"], "verified")
        self.assertEqual(by_id["unity_cli"]["verification_state"], "verified")
        self.assertEqual(by_id["unity_mcp_ai_game_dev"]["verification_state"], "verified")
        self.assertEqual(by_id["unity_gltfast_prefab_importer"]["verification_state"], "verified")
        # Optional integrations distinguish absent packages from installed-but-not-integrated assets.
        for optional_id in ("unity_convai_sdk", "unity_ultimate_preview"):
            capability = by_id[optional_id]
            expected_state = "installed_unintegrated" if capability["installed"] else "missing"
            self.assertEqual(capability["verification_state"], expected_state)
            self.assertFalse(capability["integrated"])

    def test_03_visualstudio_portal_discovery(self) -> None:
        vs = tool_capability_registry.discover_visualstudio_portal(probe_live=False)
        self.assertEqual(vs["portal"], "visual_studio")
        by_id = {c["tool_id"]: c for c in vs["capabilities"]}
        self.assertEqual(by_id["vs2026_ide_and_mcp"]["verification_state"], "verified")
        self.assertEqual(by_id["vs2026_msbuild"]["verification_state"], "verified")
        self.assertEqual(by_id["dotnet_sdk"]["verification_state"], "verified")
        self.assertEqual(by_id["msvc_cpp_and_winsdk"]["verification_state"], "verified")
        self.assertEqual(by_id["unity_solution_workspace"]["verification_state"], "verified")

    def test_04_unified_capability_resolution_and_explicit_fallback(self) -> None:
        # Direct verified resolution
        r_cs = tool_capability_registry.resolve_capability("csharp_compilation", probe_live=False)
        self.assertTrue(r_cs["ok"])
        self.assertEqual(r_cs["selected_tool_id"], "vs2026_msbuild")
        self.assertFalse(r_cs["fallback_used"])

        # Unverified installed tool MUST NOT be treated as production-ready
        r_sf3d = tool_capability_registry.resolve_capability("single_image_3d_reconstruction", probe_live=False, allow_fallback=False)
        self.assertFalse(r_sf3d["ok"])
        self.assertEqual(r_sf3d["readiness_state"], "blocked_by_dependency")

        # Missing optional tool (mio3_uv -> uv_layout_pack) explicitly falls back to verified xatlas (uv_reparametrization)
        r_fb = tool_capability_registry.resolve_capability(
            "uv_layout_pack", probe_live=False, allow_fallback=True, fallback_capabilities=["uv_reparametrization"]
        )
        self.assertTrue(r_fb["ok"])
        self.assertTrue(r_fb["fallback_used"])
        self.assertEqual(r_fb["selected_tool_id"], "mesh_optimizer_xatlas")
        self.assertIn("uv_reparametrization", r_fb["fallback_reason"])

    def test_05_workflow_continuity_graceful_skip_does_not_block_unrelated_assets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = _make_temp_db(td)
            conn = sqlite3.connect(str(db))
            conn.executemany(
                "INSERT INTO assets(asset_id, name, track, path, manual_user_locked) VALUES (?, ?, '3D_ASSET', '', 0)",
                [("asset_max", "LegacyMaxTable",), ("asset_good", "CleanProp")],
            )
            conn.executemany(
                "INSERT INTO reprocess_queue(asset_id, action, priority, reason, status, created_at, updated_at) VALUES (?,?,?,?, 'queued', '2026-12-06', '2026-12-06')",
                [
                    ("asset_max", "factory_rerun_cleanup", 1, "max_only"),
                    ("asset_max", "hunyuan_paint", 2, "downstream_of_max"),
                    ("asset_good", "factory_rerun_cleanup", 3, "eligible_prop"),
                ],
            )
            conn.commit()
            conn.close()

            executed: list[str] = []

            def exec_fn(task: dict) -> dict:
                executed.append(f"{task['asset_id']}:{task['action']}")
                if task["asset_id"] == "asset_max":
                    return {"ok": False, "defer_status": "unsupported_format", "error": "Proprietary .max format"}
                return {"ok": True}

            res = reprocess_queue_worker.run_worker_batch(
                db_path=db, limit=5, max_retries=3, executor_fn=exec_fn, use_gpu_guard=False
            )
            # asset_max deferred immediately on 1st attempt (no retry loop!), its downstream blocked, AND asset_good completed!
            self.assertEqual(executed, ["asset_max:factory_rerun_cleanup", "asset_good:factory_rerun_cleanup"])
            self.assertEqual(res["completed"], 1)

            conn = sqlite3.connect(str(db))
            rows = dict(conn.execute("SELECT asset_id || ':' || action, status FROM reprocess_queue").fetchall())
            conn.close()
            self.assertEqual(rows["asset_max:factory_rerun_cleanup"], "unsupported_format")  # NEVER completed!
            self.assertEqual(rows["asset_max:hunyuan_paint"], "queued")  # blocked by deferred prerequisite
            self.assertEqual(rows["asset_good:factory_rerun_cleanup"], "completed")  # unrelated work continued!

    def test_06_comfyui_rollback_freeze_recorded(self) -> None:
        freeze = PROJECT_ROOT / "logs" / "comfyui_venv_rollback_freeze.txt"
        self.assertTrue(freeze.is_file())
        txt = freeze.read_text(encoding="utf-8")
        self.assertIn("torch==2.7.1+cu128", txt)


if __name__ == "__main__":
    unittest.main()
