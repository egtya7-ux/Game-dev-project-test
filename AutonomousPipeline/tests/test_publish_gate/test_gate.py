"""Tests for publish gate."""
import sys
sys.path.insert(0, "AutonomousPipeline")
from asset_intake.publish_gate.gate import PublishCandidate, ApprovalEvent, GateStatus, register_candidate, record_approval, can_publish, latest_status

def test_pending_cannot_publish():
    c = PublishCandidate(candidate_id="pg1", source_path="a.fbx", sha256="aaa", license="CC0")
    register_candidate(c)
    assert can_publish("pg1") is False

def test_approved_with_qa_can_publish():
    record_approval(ApprovalEvent(candidate_id="pg1", decision=GateStatus.APPROVED, approver="human", qa_evidence={"score":5}))
    assert latest_status("pg1") == GateStatus.APPROVED
    assert can_publish("pg1") is True

def test_rejected_cannot_publish():
    record_approval(ApprovalEvent(candidate_id="pg1", decision=GateStatus.REJECTED, approver="human"))
    assert latest_status("pg1") == GateStatus.REJECTED
    assert can_publish("pg1") is False

def test_stable_uid():
    c = PublishCandidate(candidate_id="pg2", source_path="b.fbx", sha256="bbb111")
    assert c.asset_uid == "uid_bbb111"
