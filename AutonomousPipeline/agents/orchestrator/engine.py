"""Orchestration engine: routing, registered dispatch, resource admission and retries."""
from __future__ import annotations

import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from agents.orchestrator.task import TaskRecord, TaskStatus, append_ledger

# Agent specialization routing table. A route is descriptive; dispatch still
# requires an explicitly registered handler and never falls back to a generic one.
AGENT_ROUTES: Dict[str, str] = {
    "inbox_curator": "inbox",
    "asset_catalog_researcher": "catalog",
    "game_design_lead": "design",
    "game_audio_designer": "audio",
    "game_animation_technical_artist": "animation",
    "gameplay_qa_engineer": "qa",
    "procedural_world_designer": "world",
    "unity_engine_integrator": "unity",
    "godot_engine_integrator": "godot",
    "asset_qa_auditor": "qa",
    "docs_maintainer": "docs",
    "mesh_uv_inspector": "mesh",
    "pbr_material_artist": "pbr",
    "lookdev_photographer": "lookdev",
    "visual_qa_judge": "visual_qa",
    "unreal_engine_integrator": "unreal",
}


class OrchestratorEngine:
    """Routes tasks and enforces a conservative, metadata-declared memory budget."""

    def __init__(self, max_workers: int = 4, resource_cap_mb: int = 2048):
        self.max_workers = max(1, min(max_workers, 8))
        self.resource_cap_mb = max(1, int(resource_cap_mb))
        self._reserved_mb = 0
        self._seen_keys: set[str] = set()
        self._lock = threading.Lock()

    def route(self, task_name: str) -> str:
        """Return the specialization label; unknown labels remain descriptive only."""
        return AGENT_ROUTES.get(task_name, "general")

    def _reserve_resources(self, record: TaskRecord) -> tuple[bool, int, str]:
        """Reserve declared resource_mb atomically; missing declarations cost zero."""
        raw = record.metadata.get("resource_mb", 0)
        try:
            requested = int(raw)
        except (TypeError, ValueError):
            return False, 0, f"invalid resource_mb declaration: {raw!r}"
        if requested < 0:
            return False, 0, "resource_mb must be non-negative"
        if requested > self.resource_cap_mb:
            return False, 0, f"resource request {requested} MB exceeds cap {self.resource_cap_mb} MB"
        with self._lock:
            if self._reserved_mb + requested > self.resource_cap_mb:
                return False, 0, f"resource budget exhausted: {self._reserved_mb}+{requested}>{self.resource_cap_mb} MB"
            self._reserved_mb += requested
        return True, requested, ""

    def _release_resources(self, amount_mb: int) -> None:
        with self._lock:
            self._reserved_mb = max(0, self._reserved_mb - amount_mb)

    def is_duplicate(self, record: TaskRecord) -> bool:
        key = record.idempotency_key()
        with self._lock:
            if key in self._seen_keys:
                return True
            self._seen_keys.add(key)
            return False

    def run_task(self, record: TaskRecord, handler: Callable[[TaskRecord], Any]) -> TaskRecord:
        if self.is_duplicate(record):
            record.status = TaskStatus.BLOCKED
            record.error = "duplicate idempotency key; skipped"
            append_ledger(record)
            return record

        admitted, reserved_mb, reason = self._reserve_resources(record)
        if not admitted:
            record.status = TaskStatus.BLOCKED
            record.error = reason
            append_ledger(record)
            return record

        record.status = TaskStatus.RUNNING
        record.started_at = time.time()
        last_err = ""
        try:
            # Ledger I/O is inside the reservation scope so even an I/O failure
            # cannot leak a resource reservation.
            append_ledger(record)
            for attempt in range(1, record.max_attempts + 1):
                record.attempts = attempt
                record.status = TaskStatus.RUNNING if attempt == 1 else TaskStatus.RETRYING
                try:
                    result = handler(record)
                    record.result = result
                    record.status = TaskStatus.DONE
                    record.finished_at = time.time()
                    record.duration_s = record.finished_at - (record.started_at or record.finished_at)
                    append_ledger(record)
                    return record
                except Exception as exc:  # noqa: BLE001
                    last_err = str(exc)
                    if attempt < record.max_attempts:
                        time.sleep(min(2 ** attempt, 8))
            record.status = TaskStatus.FAILED
            record.error = last_err
            record.finished_at = time.time()
            record.duration_s = record.finished_at - (record.started_at or record.finished_at)
            append_ledger(record)
            return record
        finally:
            self._release_resources(reserved_mb)

    def dispatch_task(self, record: TaskRecord) -> TaskRecord:
        """Resolve only an explicitly registered handler; unknown/unimplemented agents block."""
        if record.agent not in AGENT_ROUTES:
            record.status = TaskStatus.BLOCKED
            record.error = f"unknown agent route: {record.agent}"
            append_ledger(record)
            return record
        try:
            from agents.orchestrator.runners import get_handler
            handler = get_handler(record.agent)
        except Exception as exc:  # noqa: BLE001
            handler = None
            import_error = str(exc)
        else:
            import_error = ""
        if handler is None:
            detail = f"; handler import failed: {import_error}" if import_error else ""
            record.status = TaskStatus.BLOCKED
            record.error = f"no registered handler for agent '{record.agent}'{detail}"
            append_ledger(record)
            return record
        return self.run_task(record, handler)

    def run_parallel(self, items: List[Dict[str, Any]]) -> List[TaskRecord]:
        """Run explicit {record, handler} pairs concurrently under the shared resource cap."""
        results: List[TaskRecord] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futs = {pool.submit(self.run_task, it["record"], it["handler"]): it for it in items}
            for f in as_completed(futs):
                results.append(f.result())
        return results
