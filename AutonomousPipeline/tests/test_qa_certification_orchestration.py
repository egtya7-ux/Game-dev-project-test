"""Regression tests for the RAM-aware, orchestrated Blender QA certification factory."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = PROJECT_ROOT.parent
PIPE_DIR = REPOSITORY_ROOT / "Assets" / "_Pipeline"
for candidate in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import batch_certify_5of5_qa as qa  # noqa: E402


class _FakeProcess:
    def __init__(self, pid: int = 43210, returncode: int = 0):
        self.pid = pid
        self.returncode = returncode

    def communicate(self, timeout=None):
        return "blender stdout", ""


class TestQACertificationResourceBudget(unittest.TestCase):
    def test_worker_count_respects_reserve_per_worker_and_six_worker_cap(self):
        self.assertEqual(qa.calculate_qa_max_workers(0), 0)
        self.assertEqual(qa.calculate_qa_max_workers(4095), 0)
        self.assertEqual(qa.calculate_qa_max_workers(4096), 1)
        self.assertEqual(qa.calculate_qa_max_workers(6144), 2)
        self.assertEqual(qa.calculate_qa_max_workers(16384), 6)

    def test_invalid_memory_sample_fails_closed(self):
        self.assertEqual(qa.calculate_qa_max_workers(None), 0)
        self.assertEqual(qa.calculate_qa_max_workers("unknown"), 0)


class TestQACertificationChunkRunner(unittest.TestCase):
    def test_blender_child_is_registered_and_jsonl_result_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root / "qa_worker.py"
            worker.write_text("# test placeholder\n", encoding="utf-8")
            registered = []
            process = _FakeProcess()

            def launch(command, **_kwargs):
                manifest = Path(command[-1])
                Path(str(manifest) + ".jsonl").write_text(
                    json.dumps({"id": "asset-1", "pass": True, "verts": 120, "bones": 8}) + "\n",
                    encoding="utf-8",
                )
                return process

            with (
                mock.patch.object(qa, "PIPE", root),
                mock.patch.object(qa, "QA_WORKER", worker),
                mock.patch.object(qa.subprocess, "Popen", side_effect=launch),
            ):
                results, status = qa.run_chunk(
                    0,
                    [{"id": "asset-1", "model": "asset.glb"}],
                    registered.append,
                )

            self.assertEqual(registered, [process.pid])
            self.assertEqual(results[0]["id"], "asset-1")
            self.assertTrue(status["ok"])
            self.assertEqual(status["returned"], 1)

    def test_partial_jsonl_is_kept_but_failed_chunk_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root / "qa_worker.py"
            worker.write_text("# test placeholder\n", encoding="utf-8")
            registered = []
            process = _FakeProcess(returncode=1)

            def launch(command, **_kwargs):
                manifest = Path(command[-1])
                Path(str(manifest) + ".jsonl").write_text(
                    json.dumps({"id": "asset-1", "pass": True}) + "\n",
                    encoding="utf-8",
                )
                return process

            with (
                mock.patch.object(qa, "PIPE", root),
                mock.patch.object(qa, "QA_WORKER", worker),
                mock.patch.object(qa.subprocess, "Popen", side_effect=launch),
            ):
                results, status = qa.run_chunk(
                    3,
                    [
                        {"id": "asset-1", "model": "one.glb"},
                        {"id": "asset-2", "model": "two.glb"},
                    ],
                    registered.append,
                )

            self.assertEqual([item["id"] for item in results], ["asset-1"])
            self.assertEqual(registered, [process.pid])
            self.assertFalse(status["ok"])
            self.assertEqual(status["missing_ids"], ["asset-2"])


class TestQACertificationDatabaseSafety(unittest.TestCase):
    def test_manual_user_locked_assets_are_not_selected_or_promoted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "knowledge.db"
            con = sqlite3.connect(db_path)
            con.execute("""
                CREATE TABLE assets (
                    asset_id TEXT PRIMARY KEY,
                    name TEXT,
                    track TEXT,
                    path TEXT,
                    qa_verified INTEGER,
                    manual_user_locked INTEGER,
                    score INTEGER,
                    status TEXT,
                    rigged INTEGER,
                    poly_est INTEGER
                )
            """)
            con.executemany(
                """
                INSERT INTO assets (
                    asset_id, name, track, path, qa_verified, manual_user_locked,
                    score, status, rigged, poly_est
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("open-asset", "Open Asset", "3D_ASSET", "open", 0, 0, 3, "NEEDS_WORK", 0, 0),
                    ("locked-asset", "Locked Asset", "3D_ASSET", "locked", 0, 1, 3, "NEEDS_WORK", 0, 0),
                ],
            )
            con.commit()
            con.close()

            seen_chunks = []

            def fake_run_chunk(index, chunk, register_child):
                seen_chunks.append([item["id"] for item in chunk])
                self.assertTrue(callable(register_child))
                return (
                    [{"id": chunk[0]["id"], "pass": True, "verts": 120, "bones": 8}],
                    {"chunk": index, "ok": True, "returncode": 0},
                )

            completed = __import__("subprocess").CompletedProcess(
                ["gallery"], 0, "gallery rebuilt", ""
            )
            with (
                mock.patch.object(qa, "PIPE", root),
                mock.patch.object(qa, "DB_PATH", db_path),
                mock.patch.object(qa, "write_qa_worker"),
                mock.patch.object(qa, "find_best_model", return_value=root / "model.glb"),
                mock.patch.object(qa, "sample_live_resources", return_value={"ram_free_mb": 8192}),
                mock.patch.object(qa, "run_chunk", side_effect=fake_run_chunk),
                mock.patch.object(qa.subprocess, "run", return_value=completed),
            ):
                summary = qa._run_qa_certification_workload(
                    {"register_child": lambda _pid: None}
                )

            self.assertEqual(seen_chunks, [["open-asset"]])
            self.assertEqual(summary["certified_assets"], 1)
            check = sqlite3.connect(db_path)
            rows = {
                row[0]: row[1:]
                for row in check.execute(
                    "SELECT asset_id, qa_verified, score, status, rigged FROM assets"
                )
            }
            check.close()
            self.assertEqual(rows["open-asset"], (1, 5, "READY_5_5", 1))
            self.assertEqual(rows["locked-asset"], (0, 3, "NEEDS_WORK", 0))


class TestQACertificationOrchestratorEntry(unittest.TestCase):
    def test_direct_entry_routes_through_orchestrator_and_passes_child_registrar(self):
        expected = {"ok": True, "state": "READY", "result": {"ok": True}}
        with mock.patch.object(qa, "run_orchestrated_job", return_value=expected) as orchestrator:
            result = qa.run_qa_certification()

        self.assertEqual(result, expected)
        orchestrator.assert_called_once()
        args, kwargs = orchestrator.call_args
        self.assertEqual(args[0], "blender_qa_certification")
        self.assertIs(args[1], qa._run_qa_certification_workload)
        self.assertTrue(kwargs["pass_gpu_info"])


if __name__ == "__main__":
    unittest.main()
