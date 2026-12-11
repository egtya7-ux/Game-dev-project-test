"""Phase 8 Agent Orchestrator skeleton.

Read-only by contract: no DB writes, no GPU concurrency, no source mutation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


@dataclass
class OrchestratorTask:
    task_id: str
    name: str
    handler: Callable[["AgentOrchestrator", "OrchestratorTask"], Any]
    status: TaskStatus = TaskStatus.PENDING
    result: Any = None
    error: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class AgentOrchestrator:
    """Minimal sequential orchestrator for subagent tasks (Phase 8 skeleton)."""

    def __init__(self) -> None:
        self.tasks: List[OrchestratorTask] = []

    def enqueue(self, task: OrchestratorTask) -> None:
        self.tasks.append(task)

    def run(self) -> List[OrchestratorTask]:
        for t in self.tasks:
            if t.status not in (TaskStatus.PENDING,):
                continue
            t.status = TaskStatus.RUNNING
            try:
                t.result = t.handler(self, t)
                t.status = TaskStatus.DONE
            except Exception as exc:  # noqa: BLE001
                t.status = TaskStatus.FAILED
                t.error = str(exc)
        return self.tasks

    def summary(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for t in self.tasks:
            out[t.status.value] = out.get(t.status.value, 0) + 1
        return out
