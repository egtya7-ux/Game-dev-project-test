"""Tests for orchestrated six-worker Blender QA batch execution."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PROJECT_ROOT.parent
PIPE_SCRIPT_ROOT = REPO_ROOT / "Assets" / "_Pipeline"
for candidate in (str(PROJECT_ROOT), str(PIPE_SCRIPT_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import batch_certify_5of5_qa as qa  # noqa: E402


class TestVisualQABatchOrchestration(unittest.TestCase):
    def test_run_chunk_registers_blender_child_and_reads_flushed_results(self):
        with tempfile.TemporaryDirectory() as td:
            pipe = Path(td)
            jobs = [
                {"id": "asset-one", "track": "3D_ASSET", "model": str(pipe / "one.fbx")},
                {"id": "asset-two", "track": "3D_CHARACTER", "model": str(pipe / "two.glb")},
            ]
            registered = []

            def fake_popen(command, **_kwargs):
                manifest = Path(command[-1])
                chunk_jobs = json.loads(manifest.read_text(encoding="utf-8"))
                result_path = Path(str(manifest) + ".jsonl")
                result_path.write_text(
                    "\n".join(json.dumps({
                        "id": item["id"],
                        "pass": True,
                        "reason": "PBR_COMPLETE",
                        "verts": 150,
                        "bones": 8,
                        "textures": 2,
                    }) for item in chunk_jobs) + "\n",
                    encoding="utf-8",
                )
                proc = mock.Mock()
                proc.pid = 32100
                proc.returncode = 0
                proc.communicate.return_value = ("ok", "")
                return proc

            with (
                mock.patch.object(qa, "PIPE", pipe),
                mock.patch.object(qa, "QA_WORKER", pipe / "qa_worker.py"),
                mock.patch.object(qa, "BLENDER", "blender.exe"),
                mock.patch.object(qa.subprocess, "Popen", side_effect=fake_popen) as popen,
            ):
                results, status = qa.run_chunk(0, jobs, registered.append)

            self.assertEqual(registered, [32100])
            self.assertEqual([item["id"] for item in results], ["asset-one", "asset-two"])
            self.assertTrue(all(item["pass"] for item in results))
            self.assertTrue(status["ok"], msg=status)
            popen.assert_called_once()

    def test_timed_out_chunk_returns_explicit_failures_for_unreported_assets(self):
        with tempfile.TemporaryDirectory() as td:
            pipe = Path(td)
            jobs = [{"id": "asset-timeout", "track": "3D_ASSET", "model": str(pipe / "large.fbx")}]
            registered = []

            def fake_popen(command, **_kwargs):
                proc = mock.Mock()
                proc.pid = 32101
                proc.returncode = -9
                proc.communicate.side_effect = [
                    __import__("subprocess").TimeoutExpired(command, timeout=180),
                    ("", "terminated"),
                ]
                return proc

            with (
                mock.patch.object(qa, "PIPE", pipe),
                mock.patch.object(qa, "QA_WORKER", pipe / "qa_worker.py"),
                mock.patch.object(qa, "BLENDER", "blender.exe"),
                mock.patch.object(qa.subprocess, "Popen", side_effect=fake_popen),
            ):
                results, status = qa.run_chunk(1, jobs, registered.append)

            self.assertEqual(registered, [32101])
            self.assertEqual(results, [])
            self.assertFalse(status["ok"], msg=status)
            self.assertTrue(status["timed_out"])
            self.assertEqual(status["missing_ids"], ["asset-timeout"])

    def test_main_stops_before_work_when_resource_preflight_blocks(self):
        blocked = {
            "ok": False,
            "state": "BLOCKED_INSUFFICIENT_RAM",
            "reason": "six-worker QA needs more available RAM",
        }
        with mock.patch.object(qa, "run_orchestrated_job", return_value=blocked) as orchestrated:
            exit_code = qa.main()

        self.assertEqual(exit_code, 2)
        args, kwargs = orchestrated.call_args
        self.assertEqual(args[0], "blender_qa_certification")
        self.assertIs(args[1], qa._run_qa_certification_workload)
        self.assertTrue(kwargs["pass_gpu_info"])

    def test_main_uses_orchestrator_and_reports_success(self):
        with (
            mock.patch.object(qa, "run_orchestrated_job", return_value={
                "ok": True,
                "result": {"ok": True, "inspected": 12, "certified_assets": 9},
            }) as orchestrated,
            mock.patch("builtins.print"),
        ):
            exit_code = qa.main()

        self.assertEqual(exit_code, 0)
        args, kwargs = orchestrated.call_args
        self.assertEqual(args[0], "blender_qa_certification")
        self.assertIs(args[1], qa._run_qa_certification_workload)
        self.assertTrue(kwargs["pass_gpu_info"])


if __name__ == "__main__":
    unittest.main()
