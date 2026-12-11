"""Orchestration engine: routing, parallel execution, retry, artifact collection."""
from __future__ import annotations

import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from agents.orchestrator.task import TaskRecord, TaskStatus, append_ledger, compute_input_hash

# Agent specialization routing table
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
}


class OrchestratorEngine:
    """Routes tasks to agents, runs independent tasks in parallel with resource caps."""

    def __init__(self, max_workers: int = 4, resource_cap_mb: int = 2048):
        self.max_workers = max(1, min(max_workers, 8))
        self.resource_cap_mb = resource_cap_mb
        self._seen_keys: set = set()
        self._lock = threading.Lock()

    def route(self, task_name: str) -> str:
        return AGENT_ROUTES.get(task_name, "general")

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

        record.status = TaskStatus.RUNNING
        record.started_at = time.time()
        append_ledger(record)

        last_err = ""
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

    def run_parallel(self, items: List[Dict[str, Any]]) -> List[TaskRecord]:
        """items: list of {record, handler}"""
        results: List[TaskRecord] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futs = {pool.submit(self.run_task, it["record"], it["handler"]): it for it in items}
            for f in as_completed(futs):
                results.append(f.result())
        return results
