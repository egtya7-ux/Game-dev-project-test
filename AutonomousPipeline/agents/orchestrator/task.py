"""Task model + ledger for the agent orchestrator."""
from __future__ import annotations

import json
import hashlib
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

LEDGER_DIR = Path(__file__).resolve().parents[2] / "logs" / "orchestrator"
LEDGER_FILE = LEDGER_DIR / "tasks.jsonl"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    RETRYING = "RETRYING"


@dataclass
class TaskRecord:
    task_id: str
    name: str
    agent: str
    status: TaskStatus = TaskStatus.PENDING
    input_hash: str = ""
    attempts: int = 0
    max_attempts: int = 3
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    duration_s: float = 0.0
    cost_usd: float = 0.0
    error: str = ""
    artifacts: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TaskRecord":
        d = dict(d)
        d["status"] = TaskStatus(d.get("status", "PENDING"))
        return cls(**d)

    def idempotency_key(self) -> str:
        return f"{self.task_id}:{self.input_hash}"


def compute_input_hash(payload: Any) -> str:
    try:
        blob = json.dumps(payload, sort_keys=True, default=str).encode()
    except Exception:
        blob = repr(payload).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def append_ledger(record: TaskRecord) -> None:
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    with LEDGER_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")


def read_ledger() -> List[TaskRecord]:
    if not LEDGER_FILE.exists():
        return []
    out: List[TaskRecord] = []
    for line in LEDGER_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(TaskRecord.from_dict(json.loads(line)))
        except Exception:
            continue
    return out
