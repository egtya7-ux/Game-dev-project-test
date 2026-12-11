"""Publish Gate: human approval + audit trail before canonical DB writes.

Invariants:
- No writes to knowledge.db before approval.
- Approval is append-only and auditable.
- Identity (asset_uid) is stable and content-addressed (sha256).
- Source provenance + license recorded.
- QA evidence attached.
"""
from __future__ import annotations

import json
import time
import hashlib
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

GATE_DIR = Path(__file__).resolve().parents[2] / "logs" / "publish_gate"
APPROVALS_FILE = GATE_DIR / "approvals.jsonl"
CANDIDATES_FILE = GATE_DIR / "candidates.jsonl"


class GateStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    DEFERRED = "DEFERRED"


@dataclass
class PublishCandidate:
    candidate_id: str
    source_path: str
    sha256: str
    rel_path: str = ""
    asset_uid: str = ""            # stable content-addressed id
    license: str = "UNKNOWN"       # CC0, CC-BY, proprietary, ...
    source_provenance: str = ""    # origin URL / author / package
    qa_evidence: Dict[str, Any] = field(default_factory=dict)
    status: GateStatus = GateStatus.PENDING
    created_at: float = field(default_factory=time.time)
    approved_by: str = ""
    approved_at: Optional[float] = None
    notes: str = ""

    def __post_init__(self):
        if not self.asset_uid and self.sha256:
            self.asset_uid = "uid_" + self.sha256[:12]

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PublishCandidate":
        d = dict(d)
        d["status"] = GateStatus(d.get("status", "PENDING"))
        return cls(**d)


@dataclass
class ApprovalEvent:
    candidate_id: str
    decision: GateStatus
    approver: str
    timestamp: float = field(default_factory=time.time)
    notes: str = ""
    qa_evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["decision"] = self.decision.value
        return d


def _ensure_dir():
    GATE_DIR.mkdir(parents=True, exist_ok=True)


def register_candidate(cand: PublishCandidate) -> None:
    _ensure_dir()
    with CANDIDATES_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(cand.to_dict(), ensure_ascii=False) + "\n")


def record_approval(evt: ApprovalEvent) -> None:
    _ensure_dir()
    with APPROVALS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(evt.to_dict(), ensure_ascii=False) + "\n")


def read_candidates() -> List[PublishCandidate]:
    if not CANDIDATES_FILE.exists():
        return []
    out = []
    for line in CANDIDATES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(PublishCandidate.from_dict(json.loads(line)))
        except Exception:
            continue
    return out


def read_approvals() -> List[ApprovalEvent]:
    if not APPROVALS_FILE.exists():
        return []
    out = []
    for line in APPROVALS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
            d["decision"] = GateStatus(d["decision"])
            out.append(ApprovalEvent(**d))
        except Exception:
            continue
    return out


def latest_status(candidate_id: str) -> GateStatus:
    """Resolve final status from approvals (append-only)."""
    evts = [e for e in read_approvals() if e.candidate_id == candidate_id]
    if not evts:
        return GateStatus.PENDING
    return evts[-1].decision


def can_publish(candidate_id: str) -> bool:
    """True only if latest approval is APPROVED with QA evidence."""
    evts = [e for e in read_approvals() if e.candidate_id == candidate_id]
    if not evts:
        return False
    last = evts[-1]
    if last.decision != GateStatus.APPROVED:
        return False
    return bool(last.qa_evidence)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
