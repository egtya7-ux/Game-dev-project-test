"""Regression tests for atomic GPU lock acquisition and stale-lock recovery."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
PIPE_ROOT = REPO_ROOT / "Assets" / "_Pipeline"
if str(PIPE_ROOT) not in sys.path:
    sys.path.insert(0, str(PIPE_ROOT))

import studio_core


class TestAtomicGpuLockAcquisition(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.lock_path = Path(self.temp_dir.name) / "gpu.lock"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_lock(self, pid: int, owner: str = "test-owner"):
        self.lock_path.write_text(
            json.dumps({"pid": pid, "owner": owner, "acquired_at": "test"}),
            encoding="utf-8",
        )

    def test_fresh_lock_is_created_and_second_acquisition_is_refused(self):
        acquired, note = studio_core.acquire_lock(self.lock_path, "first")
        self.assertTrue(acquired)
        self.assertEqual(note, "FRESH_ACQUIRE_ATOMIC")
        original = self.lock_path.read_text(encoding="utf-8")

        acquired_again, note_again = studio_core.acquire_lock(self.lock_path, "second")
        self.assertFalse(acquired_again)
        self.assertIn("LOCK_ALREADY_OWNED_BY_THIS_PROCESS", note_again)
        self.assertEqual(self.lock_path.read_text(encoding="utf-8"), original)

    def test_active_foreign_lock_is_never_modified(self):
        self._write_lock(424242, "active-job")
        original = self.lock_path.read_text(encoding="utf-8")

        with mock.patch.object(studio_core, "_pid_is_alive", return_value=True):
            acquired, note = studio_core.acquire_lock(self.lock_path, "contender")

        self.assertFalse(acquired)
        self.assertIn("ACTIVE_LOCK_HELD", note)
        self.assertEqual(self.lock_path.read_text(encoding="utf-8"), original)

    def test_verified_dead_lock_is_recovered_atomically(self):
        self._write_lock(424242, "dead-job")

        with mock.patch.object(studio_core, "_pid_is_alive", return_value=False):
            acquired, note = studio_core.acquire_lock(self.lock_path, "replacement")

        self.assertTrue(acquired)
        self.assertIn("CLEARED_STALE_LOCK", note)
        data = json.loads(self.lock_path.read_text(encoding="utf-8"))
        self.assertEqual(data["pid"], studio_core.os.getpid())
        self.assertEqual(data["owner"], "replacement")
        self.assertFalse(self.lock_path.with_name("gpu.lock.recovery").exists())

    def test_unparseable_lock_fails_closed(self):
        self.lock_path.write_text("not-json-and-not-a-pid", encoding="utf-8")
        original = self.lock_path.read_text(encoding="utf-8")

        acquired, note = studio_core.acquire_lock(self.lock_path, "contender")

        self.assertFalse(acquired)
        self.assertIn("LOCK_OWNER_UNVERIFIABLE", note)
        self.assertEqual(self.lock_path.read_text(encoding="utf-8"), original)

    def test_existing_recovery_sidecar_blocks_automatic_stale_cleanup(self):
        self._write_lock(424242, "dead-job")
        guard = self.lock_path.with_name("gpu.lock.recovery")
        guard.write_text(
            json.dumps({"pid": 525252, "owner": "recovery-process"}),
            encoding="utf-8",
        )

        with mock.patch.object(studio_core, "_pid_is_alive", return_value=False):
            acquired, note = studio_core.acquire_lock(self.lock_path, "contender")

        self.assertFalse(acquired)
        self.assertIn("LOCK_RECOVERY_IN_PROGRESS_OR_STALE", note)
        self.assertTrue(self.lock_path.exists())
        self.assertTrue(guard.exists())

    def test_concurrent_fresh_acquisition_has_exactly_one_winner(self):
        workers = 24
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(
                pool.map(
                    lambda index: studio_core.acquire_lock(self.lock_path, f"worker-{index}"),
                    range(workers),
                )
            )

        winners = [result for result in results if result[0]]
        self.assertEqual(len(winners), 1)
        data = json.loads(self.lock_path.read_text(encoding="utf-8"))
        self.assertEqual(data["pid"], studio_core.os.getpid())
        self.assertTrue(data["owner"].startswith("worker-"))

    def test_concurrent_stale_recovery_has_exactly_one_winner(self):
        self._write_lock(424242, "dead-job")
        workers = 24
        with mock.patch.object(studio_core, "_pid_is_alive", return_value=False):
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(
                    pool.map(
                        lambda index: studio_core.acquire_lock(self.lock_path, f"worker-{index}"),
                        range(workers),
                    )
                )

        winners = [result for result in results if result[0]]
        self.assertEqual(len(winners), 1)
        data = json.loads(self.lock_path.read_text(encoding="utf-8"))
        self.assertEqual(data["pid"], studio_core.os.getpid())
        self.assertFalse(self.lock_path.with_name("gpu.lock.recovery").exists())


if __name__ == "__main__":
    unittest.main()
