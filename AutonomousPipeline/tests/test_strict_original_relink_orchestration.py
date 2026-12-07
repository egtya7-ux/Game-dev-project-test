"""Regression tests for strict original relink orchestration and manual-lock safety."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PIPE_DIR = REPOSITORY_ROOT / "Assets" / "_Pipeline"
PROJECT_ROOT = REPOSITORY_ROOT / "AutonomousPipeline"
for candidate in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import strict_original_relink as relink  # noqa: E402


class _FakeMemory:
    def __init__(self):
        self.episodes = []
        self.saved = False

    def record_episode(self, *args):
        self.episodes.append(args)

    def save(self):
        self.saved = True


class _FakeProcess:
    def __init__(self, pid=54432, returncode=0):
        self.pid = pid
        self.returncode = returncode

    def communicate(self, timeout=None):
        return "worker finished", ""


class TestStrictRelinkDatabaseSafety(unittest.TestCase):
    def test_locked_assets_are_not_updated_or_deleted_and_memory_tracks_only_commits(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "knowledge.db"
            conn = sqlite3.connect(db_path)
            conn.execute("""
                CREATE TABLE assets (
                    asset_id TEXT PRIMARY KEY,
                    preview_rel TEXT,
                    has_preview INTEGER,
                    vision_qa_status TEXT,
                    relink_status TEXT,
                    user_flagged INTEGER,
                    manual_user_locked INTEGER
                )
            """)
            conn.executemany(
                """
                INSERT INTO assets (
                    asset_id, preview_rel, has_preview, vision_qa_status,
                    relink_status, user_flagged, manual_user_locked
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("locked-pass", "old/locked.png", 1, "NEEDS_REAL_PREVIEW", "PENDING", 1, 1),
                    ("open-pass", "old/open.png", 1, "NEEDS_REAL_PREVIEW", "PENDING", 1, 0),
                    ("locked-fail", "old/locked-fail.png", 1, "NEEDS_REAL_PREVIEW", "PENDING", 1, 1),
                    ("open-fail", "old/open-fail.png", 1, "NEEDS_REAL_PREVIEW", "PENDING", 1, 0),
                ],
            )
            conn.commit()
            conn.close()

            locked_pass = {"asset_id": "locked-pass", "track": "3D_ASSET", "old_prev": "old/locked.png"}
            open_pass = {"asset_id": "open-pass", "track": "3D_ASSET", "old_prev": "old/open.png"}
            locked_fail = {"asset_id": "locked-fail", "track": "3D_ASSET", "reason": "VLM_REJECT"}
            open_fail = {"asset_id": "open-fail", "track": "3D_ASSET", "reason": "LOW_SATURATION"}
            passed = [
                (locked_pass, Path("locked.png"), "_Thumbnails/new-locked.png", 30.0),
                (open_pass, Path("open.png"), "_Thumbnails/new-open.png", 35.0),
            ]
            failed = [locked_fail, open_fail]
            memory = _FakeMemory()
            deleted = []

            def open_database():
                c = sqlite3.connect(db_path)
                c.row_factory = sqlite3.Row
                return c

            with (
                mock.patch.object(relink.studio_core, "get_db_connection", side_effect=open_database),
                mock.patch.object(relink.img_agent, "delete_superseded_thumb", side_effect=lambda old, new: deleted.append((old, new)) or True),
            ):
                result = relink._commit_relink_results(passed, failed, memory)

            check = sqlite3.connect(db_path)
            rows = {
                row[0]: row[1:]
                for row in check.execute(
                    "SELECT asset_id, preview_rel, relink_status, manual_user_locked FROM assets"
                )
            }
            check.close()

            self.assertEqual(rows["locked-pass"], ("old/locked.png", "PENDING", 1))
            self.assertEqual(rows["open-pass"], ("_Thumbnails/new-open.png", "RELINKED_PASS", 0))
            self.assertEqual(rows["locked-fail"], ("old/locked-fail.png", "PENDING", 1))
            self.assertEqual(rows["open-fail"], ("old/open-fail.png", "RELINK_FAILED", 0))
            self.assertEqual(deleted, [("old/open.png", "_Thumbnails/new-open.png")])
            self.assertEqual(result["skipped_locked_or_missing"], ["locked-fail", "locked-pass"])
            self.assertEqual([episode[0] for episode in memory.episodes], ["open-pass", "open-fail"])
            self.assertTrue(memory.saved)

    def test_rejected_database_update_does_not_delete_superseded_thumbnail(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "knowledge.db"
            conn = sqlite3.connect(db_path)
            conn.execute("""
                CREATE TABLE assets (
                    asset_id TEXT PRIMARY KEY,
                    preview_rel TEXT,
                    has_preview INTEGER,
                    vision_qa_status TEXT,
                    relink_status TEXT,
                    user_flagged INTEGER,
                    manual_user_locked INTEGER
                )
            """)
            conn.execute(
                "INSERT INTO assets VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("gone-or-locked", "keep.png", 1, "NEEDS_REAL_PREVIEW", "PENDING", 1, 1),
            )
            conn.commit()
            conn.close()

            deleted = []
            memory = _FakeMemory()
            with (
                mock.patch.object(
                    relink.studio_core,
                    "get_db_connection",
                    side_effect=lambda: sqlite3.connect(db_path),
                ),
                mock.patch.object(
                    relink.img_agent,
                    "delete_superseded_thumb",
                    side_effect=lambda *args: deleted.append(args),
                ),
            ):
                result = relink._commit_relink_results(
                    [
                        (
                            {"asset_id": "gone-or-locked", "track": "3D_ASSET", "old_prev": "keep.png"},
                            Path("new.png"),
                            "_Thumbnails/new.png",
                            30.0,
                        )
                    ],
                    [],
                    memory,
                )
            self.assertEqual(result["skipped_locked_or_missing"], ["gone-or-locked"])
            self.assertEqual(deleted, [])
            self.assertEqual(memory.episodes, [])


class TestStrictRelinkChildLifecycle(unittest.TestCase):
    def test_blender_child_is_registered_and_manifest_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "jobs.json"
            worker = root / "worker.py"
            worker.write_text("# worker placeholder\n", encoding="utf-8")
            registered = []
            process = _FakeProcess()

            def launch(command, **_kwargs):
                output = Path(str(Path(command[-1])) + ".out.json")
                output.write_text(
                    json.dumps([{"asset_id": "asset-1", "status": "RENDERED"}]),
                    encoding="utf-8",
                )
                return process

            with (
                mock.patch.object(relink, "JOBS_JSON", manifest),
                mock.patch.object(relink, "WORKER", worker),
                mock.patch.object(relink, "THUMBS", root / "_Thumbnails"),
                mock.patch.object(relink.subprocess, "Popen", side_effect=launch),
            ):
                outputs, status = relink._run_relink_blender(
                    [{"asset_id": "asset-1"}],
                    registered.append,
                )

            self.assertEqual(registered, [process.pid])
            self.assertEqual(outputs[0]["asset_id"], "asset-1")
            self.assertEqual(status["returncode"], 0)
            self.assertFalse(status["timed_out"])

    def test_generated_render_cleanup_is_limited_to_cache_busted_thumbnails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            thumbs = root / "_Thumbnails"
            thumbs.mkdir()
            generated = thumbs / "origrelink_test_token.png"
            unrelated = root / "keep.png"
            generated.write_bytes(b"generated")
            unrelated.write_bytes(b"keep")
            generated_blend = root / "Asset_OrigRelinked_run-123.blend"
            unrelated_blend = root / "Asset_OrigRelinked_other-run.blend"
            generated_blend.write_bytes(b"generated blend")
            unrelated_blend.write_bytes(b"other run")
            generated_plan = {
                "run_token": "run-123",
                "out_png": str(generated),
                "out_blend": str(generated_blend),
            }
            unrelated_plan = {
                "run_token": "run-123",
                "out_png": str(unrelated),
                "out_blend": str(unrelated_blend),
            }
            with mock.patch.object(relink, "THUMBS", thumbs), mock.patch.object(relink, "ROOT", root):
                relink._cleanup_generated_outputs(generated_plan)
                relink._cleanup_generated_outputs(unrelated_plan)
            self.assertFalse(generated.exists())
            self.assertFalse(generated_blend.exists())
            self.assertTrue(unrelated.exists())
            self.assertTrue(unrelated_blend.exists())


class TestStrictRelinkOrchestratorEntry(unittest.TestCase):
    def test_explicit_non_commercial_choice_is_passed_to_orchestrator(self):
        plans = [{"asset_id": "asset-1"}]
        orchestrated = {"ok": False, "state": "LICENSE_REVIEW_REQUIRED", "reason": "license gate"}
        with (
            mock.patch.object(relink, "WORKER", mock.Mock(is_file=mock.Mock(return_value=True))),
            mock.patch.object(relink, "scan_relink_candidates", return_value=plans),
            mock.patch.object(relink, "run_orchestrated_job", return_value=orchestrated) as runner,
            mock.patch.object(relink.studio_core, "record_audit_event"),
        ):
            result = relink.main(limit=1, allow_non_commercial=False)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["state"], "LICENSE_REVIEW_REQUIRED")
        runner.assert_called_once()
        self.assertFalse(runner.call_args.kwargs["allow_non_commercial"])
        self.assertTrue(runner.call_args.kwargs["pass_gpu_info"])

    def test_partial_workload_result_is_returned_and_marked_failed_for_orchestration(self):
        plans = [{"asset_id": "asset-1"}]
        partial = {"status": "PARTIAL", "passed": 1, "failed": 1}

        def fake_orchestrator(_workload, workload_fn, **kwargs):
            workload_result = workload_fn({"register_child": lambda _pid: None})
            self.assertFalse(kwargs["result_is_success"](workload_result))
            return {"ok": False, "state": "JOB_PARTIAL", "result": workload_result}

        with (
            mock.patch.object(relink, "WORKER", mock.Mock(is_file=mock.Mock(return_value=True))),
            mock.patch.object(relink, "scan_relink_candidates", return_value=plans),
            mock.patch.object(relink, "_run_strict_original_relink_workload", return_value=partial),
            mock.patch.object(relink, "run_orchestrated_job", side_effect=fake_orchestrator),
        ):
            result = relink.main(limit=1, allow_non_commercial=True)

        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["orchestrator_state"], "JOB_PARTIAL")

    def test_partial_result_uses_failure_exit_code(self):
        self.assertEqual(relink._exit_code_for_status("PARTIAL"), 1)
        self.assertEqual(relink._exit_code_for_status("OK"), 0)


if __name__ == "__main__":
    unittest.main()
