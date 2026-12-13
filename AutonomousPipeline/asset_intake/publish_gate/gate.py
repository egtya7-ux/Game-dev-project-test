"""Publish Gate: content-bound human approval + append-only audit trail.

Invariants:
- No writes to knowledge.db before approval.
- Approval is append-only and bound to the exact candidate SHA-256.
- Publishing requires the source file to still exist and match the approved hash.
- Identity (asset_uid) is stable and content-addressed (sha256).
- Source provenance + license and QA evidence are recorded.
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
    asset_uid: str = ""
    license: str = "UNKNOWN"
    source_provenance: str = ""
    qa_evidence: Dict[str, Any] = field(default_factory=dict)
    status: GateStatus = GateStatus.PENDING
    created_at: float = field(default_factory=time.time)
    approved_by: str = ""
    approved_at: Optional[float] = None
    notes: str = ""
    asset_key: str = ""
    intake_status: str = ""
    intake_manifest_sha256: str = ""
    intake_manifest_path: str = ""
    intake_manifest_root: str = ""
    review_decisions_path: str = ""
    review_decision: str = ""
    review_event_sha256: str = ""
    reviewer: str = ""
    reviewed_at: str = ""
    source_root: str = ""
    publish_manifest_path: str = ""
    publish_manifest_sha256: str = ""
    review_evidence_path: str = ""
    review_evidence_sha256: str = ""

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
    candidate_sha256: str = ""
    asset_key: str = ""
    intake_manifest_sha256: str = ""
    review_event_sha256: str = ""
    publish_manifest_sha256: str = ""
    review_evidence_sha256: str = ""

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
        try:
            if line.strip():
                out.append(PublishCandidate.from_dict(json.loads(line)))
        except Exception:
            continue
    return out


def read_approvals() -> List[ApprovalEvent]:
    if not APPROVALS_FILE.exists():
        return []
    out = []
    for line in APPROVALS_FILE.read_text(encoding="utf-8").splitlines():
        try:
            if not line.strip():
                continue
            d = json.loads(line)
            d["decision"] = GateStatus(d["decision"])
            # Older events deserialize for audit, but cannot authorize publishing
            # because candidate_sha256 is absent/empty.
            out.append(ApprovalEvent(**d))
        except Exception:
            continue
    return out


def latest_status(candidate_id: str) -> GateStatus:
    evts = [e for e in read_approvals() if e.candidate_id == candidate_id]
    return evts[-1].decision if evts else GateStatus.PENDING


def _latest_candidate(candidate_id: str) -> Optional[PublishCandidate]:
    candidates = [c for c in read_candidates() if c.candidate_id == candidate_id]
    return candidates[-1] if candidates else None


def _canonical_json_sha256(value: Dict[str, Any]) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def candidate_evidence_valid(candidate: PublishCandidate) -> bool:
    """Revalidate intake, review, source, publish-manifest and evidence bindings."""
    try:
        if (
            not candidate.asset_key
            or candidate.intake_status != "READY_FOR_REVIEW"
            or candidate.review_decision != "approve"
            or not candidate.intake_manifest_sha256
            or not candidate.review_event_sha256
            or not candidate.reviewer
            or not candidate.reviewed_at
            or not candidate.source_root
            or not candidate.intake_manifest_root
            or not candidate.review_decisions_path
            or not candidate.publish_manifest_path
            or not candidate.publish_manifest_sha256
            or not candidate.review_evidence_path
            or not candidate.review_evidence_sha256
            or not str(candidate.license or "").strip()
            or str(candidate.license or "").strip().upper() == "UNKNOWN"
            or not candidate.source_provenance
            or not candidate.qa_evidence
        ):
            return False

        source_root = Path(candidate.source_root).resolve(strict=True)
        source_path = Path(candidate.source_path).resolve(strict=True)
        manifest_root = Path(candidate.intake_manifest_root).resolve(strict=True)
        manifest_path = Path(candidate.intake_manifest_path).resolve(strict=True)
        gate_root = GATE_DIR.resolve(strict=True)
        publish_manifest_path = Path(candidate.publish_manifest_path).resolve(strict=True)
        review_evidence_path = Path(candidate.review_evidence_path).resolve(strict=True)
        decisions_path = Path(candidate.review_decisions_path).resolve(strict=True)

        if not source_path.is_relative_to(source_root) or not manifest_path.is_relative_to(manifest_root):
            return False
        if not publish_manifest_path.is_relative_to(gate_root) or not review_evidence_path.is_relative_to(gate_root):
            return False
        if not source_path.is_file() or not manifest_path.is_file() or not decisions_path.is_file():
            return False
        if sha256_file(str(source_path)) != candidate.sha256:
            return False
        if sha256_file(str(manifest_path)) != candidate.intake_manifest_sha256:
            return False
        if sha256_file(str(publish_manifest_path)) != candidate.publish_manifest_sha256:
            return False
        if sha256_file(str(review_evidence_path)) != candidate.review_evidence_sha256:
            return False

        latest_review = None
        for line in decisions_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                return False
            if not isinstance(event, dict):
                return False
            if (
                event.get("manifest_sha256") == candidate.intake_manifest_sha256
                and event.get("asset_key") == candidate.asset_key
            ):
                latest_review = event

        if not latest_review or latest_review.get("decision") != "approve":
            return False
        if (
            latest_review.get("sha256") != candidate.sha256
            or latest_review.get("reviewer") != candidate.reviewer
            or latest_review.get("created_at") != candidate.reviewed_at
            or _canonical_json_sha256(latest_review) != candidate.review_event_sha256
        ):
            return False

        publish_manifest = json.loads(publish_manifest_path.read_text(encoding="utf-8"))
        review_evidence = json.loads(review_evidence_path.read_text(encoding="utf-8"))
        if not isinstance(publish_manifest, dict) or not isinstance(review_evidence, dict):
            return False
        if (
            publish_manifest.get("candidate_id") != candidate.candidate_id
            or publish_manifest.get("asset_key") != candidate.asset_key
            or publish_manifest.get("intake_status") != candidate.intake_status
            or publish_manifest.get("intake_manifest_path") != str(manifest_path)
            or publish_manifest.get("intake_manifest_sha256") != candidate.intake_manifest_sha256
            or publish_manifest.get("source_root") != str(source_root)
            or publish_manifest.get("source_path") != str(source_path)
            or publish_manifest.get("rel_path") != candidate.rel_path
            or publish_manifest.get("source_sha256") != candidate.sha256
            or publish_manifest.get("license") != candidate.license
            or publish_manifest.get("source_provenance") != candidate.source_provenance
            or publish_manifest.get("qa_evidence") != candidate.qa_evidence
            or publish_manifest.get("review_event_sha256") != candidate.review_event_sha256
            or publish_manifest.get("review_evidence_path") != str(review_evidence_path)
            or publish_manifest.get("review_evidence_sha256") != candidate.review_evidence_sha256
            or review_evidence.get("candidate_id") != candidate.candidate_id
            or review_evidence.get("manifest_path") != str(manifest_path)
            or review_evidence.get("asset_key") != candidate.asset_key
            or review_evidence.get("intake_status") != candidate.intake_status
            or review_evidence.get("manifest_sha256") != candidate.intake_manifest_sha256
            or review_evidence.get("review_event_sha256") != candidate.review_event_sha256
            or review_evidence.get("review_event") != latest_review
            or review_evidence.get("asset", {}).get("sha256") != candidate.sha256
            or review_evidence.get("asset", {}).get("rel_path") != candidate.rel_path
        ):
            return False
        return True
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        return False


def can_publish(candidate_id: str) -> bool:
    """Fail closed unless the latest separate approval matches the live intake/review evidence."""
    evts = [e for e in read_approvals() if e.candidate_id == candidate_id]
    if not evts:
        return False
    last = evts[-1]
    if last.decision != GateStatus.APPROVED or not last.qa_evidence or not last.candidate_sha256 or not str(last.approver or "").strip():
        return False
    candidate = _latest_candidate(candidate_id)
    if candidate is None or candidate.sha256 != last.candidate_sha256:
        return False
    if (
        last.asset_key != candidate.asset_key
        or last.intake_manifest_sha256 != candidate.intake_manifest_sha256
        or last.review_event_sha256 != candidate.review_event_sha256
        or last.publish_manifest_sha256 != candidate.publish_manifest_sha256
        or last.review_evidence_sha256 != candidate.review_evidence_sha256
    ):
        return False
    return candidate_evidence_valid(candidate)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
