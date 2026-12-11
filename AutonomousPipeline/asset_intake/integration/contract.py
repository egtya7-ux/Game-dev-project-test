"""Dry-run integration contract: intake manifest → proposals (no DB writes)."""
from __future__ import annotations
import json, time, hashlib
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List

PROPOSALS_DIR = Path(__file__).resolve().parents[2] / "logs" / "intake_proposals"
PROPOSALS_FILE = PROPOSALS_DIR / "proposals.jsonl"


@dataclass
class IntakeProposal:
    proposal_id: str
    source_path: str
    sha256: str
    suggested_category: str = ""
    suggested_tags: List[str] = field(default_factory=list)
    suggested_preview_rel: str = ""
    confidence: float = 0.0
    status: str = "PENDING_REVIEW"  # PENDING_REVIEW / APPROVED / REJECTED
    created_at: float = field(default_factory=time.time)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _ensure():
    PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)


def generate_proposals(manifest_path: str | Path) -> List[IntakeProposal]:
    """Read intake manifest (read-only), produce proposals (append-only). No DB writes."""
    _ensure()
    proposals: List[IntakeProposal] = []
    path = Path(manifest_path)
    if not path.is_file():
        return proposals
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        src = entry.get("source_path", "")
        sha = entry.get("sha256", "")
        if not src or not sha:
            continue
        pid = "prop_" + hashlib.sha256(f"{src}:{sha}".encode()).hexdigest()[:12]
        prop = IntakeProposal(
            proposal_id=pid,
            source_path=src,
            sha256=sha,
            suggested_category=entry.get("category", ""),
            confidence=0.5,
            notes="dry-run proposal; requires human approval before DB write",
        )
        proposals.append(prop)
    # append-only
    with PROPOSALS_FILE.open("a", encoding="utf-8") as f:
        for p in proposals:
            f.write(json.dumps(p.to_dict(), ensure_ascii=False) + "\n")
    return proposals


def read_proposals() -> List[IntakeProposal]:
    if not PROPOSALS_FILE.exists():
        return []
    out = []
    for line in PROPOSALS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
            out.append(IntakeProposal(**d))
        except Exception:
            continue
    return out
