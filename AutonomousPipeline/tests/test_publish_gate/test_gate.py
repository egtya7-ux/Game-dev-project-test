"""Tests for content-bound publish approvals."""
import hashlib
from pathlib import Path

from asset_intake.publish_gate import gate


def _candidate(tmp_path: Path, candidate_id: str = "pg1"):
    source = tmp_path / "asset.bin"
    source.write_bytes(b"approved asset bytes")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    candidate = gate.PublishCandidate(candidate_id=candidate_id, source_path=str(source), sha256=digest, license="CC0")
    gate.register_candidate(candidate)
    return source, candidate


def _isolated_gate(monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "GATE_DIR", tmp_path / "gate")
    monkeypatch.setattr(gate, "APPROVALS_FILE", tmp_path / "gate" / "approvals.jsonl")
    monkeypatch.setattr(gate, "CANDIDATES_FILE", tmp_path / "gate" / "candidates.jsonl")


def test_pending_cannot_publish(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    _candidate(tmp_path)
    assert gate.can_publish("pg1") is False


def test_legacy_candidate_without_intake_evidence_cannot_publish(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    _, candidate = _candidate(tmp_path)
    gate.record_approval(gate.ApprovalEvent(candidate_id="pg1", decision=gate.GateStatus.APPROVED, approver="human", qa_evidence={"score": 5}, candidate_sha256=candidate.sha256))
    assert gate.latest_status("pg1") == gate.GateStatus.APPROVED
    assert gate.can_publish("pg1") is False


def test_changed_source_bytes_invalidate_approval(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    source, candidate = _candidate(tmp_path)
    gate.record_approval(gate.ApprovalEvent(candidate_id="pg1", decision=gate.GateStatus.APPROVED, approver="human", qa_evidence={"score": 5}, candidate_sha256=candidate.sha256))
    source.write_bytes(b"changed after approval")
    assert gate.can_publish("pg1") is False


def test_new_candidate_hash_invalidates_old_approval(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    source, candidate = _candidate(tmp_path)
    gate.record_approval(gate.ApprovalEvent(candidate_id="pg1", decision=gate.GateStatus.APPROVED, approver="human", qa_evidence={"score": 5}, candidate_sha256=candidate.sha256))
    source.write_bytes(b"replacement bytes")
    new_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    gate.register_candidate(gate.PublishCandidate(candidate_id="pg1", source_path=str(source), sha256=new_hash))
    assert gate.can_publish("pg1") is False


def test_legacy_approval_without_hash_cannot_publish(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    _candidate(tmp_path)
    gate.record_approval(gate.ApprovalEvent(candidate_id="pg1", decision=gate.GateStatus.APPROVED, approver="human", qa_evidence={"score": 5}))
    assert gate.can_publish("pg1") is False


def test_rejected_cannot_publish(tmp_path, monkeypatch):
    _isolated_gate(monkeypatch, tmp_path)
    _, candidate = _candidate(tmp_path)
    gate.record_approval(gate.ApprovalEvent(candidate_id="pg1", decision=gate.GateStatus.REJECTED, approver="human", candidate_sha256=candidate.sha256))
    assert gate.latest_status("pg1") == gate.GateStatus.REJECTED
    assert gate.can_publish("pg1") is False


def test_stable_uid():
    c = gate.PublishCandidate(candidate_id="pg2", source_path="b.fbx", sha256="bbb111")
    assert c.asset_uid == "uid_bbb111"
