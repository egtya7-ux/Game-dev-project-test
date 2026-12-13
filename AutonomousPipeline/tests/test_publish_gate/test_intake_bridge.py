"""End-to-end tests for hash-bound Asset Intake -> Publish Gate handoff."""
import hashlib
import json
import pytest
from asset_intake.publish_gate import gate
from asset_intake.publish_gate.intake_bridge import record_publish_approval, register_candidate_from_review
from tools.asset_intake_workflow import get_review_queue, record_review_decision


def _fixture(tmp_path, monkeypatch, *, status="READY_FOR_REVIEW"):
    gate_dir = tmp_path / "gate"
    monkeypatch.setattr(gate, "GATE_DIR", gate_dir)
    monkeypatch.setattr(gate, "APPROVALS_FILE", gate_dir / "approvals.jsonl")
    monkeypatch.setattr(gate, "CANDIDATES_FILE", gate_dir / "candidates.jsonl")
    source_root = tmp_path / "source"
    source = source_root / "models" / "vehicle.fbx"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"realistic-test-asset-bytes")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    manifest_root = tmp_path / "manifests"
    manifest_root.mkdir()
    manifest = manifest_root / "batch.json"
    manifest.write_text(json.dumps({"generated_at": "2026-12-12T10:00:00Z", "source_root": str(source_root), "assets": [{"rel_path": "models/vehicle.fbx", "source_path": str(source), "file_name": "vehicle.fbx", "extension": ".fbx", "size_bytes": source.stat().st_size, "sha256": digest, "category": "3D Model", "subcategory": "FBX", "status": status}]}), encoding="utf-8")
    decisions = tmp_path / "review" / "decisions.jsonl"
    queue = get_review_queue("batch.json", manifest_root, decisions)
    return source, manifest, manifest_root, decisions, queue["assets"][0]["asset_key"]


def test_full_intake_review_and_separate_publish_approval(tmp_path, monkeypatch):
    _, _, root, decisions, key = _fixture(tmp_path, monkeypatch)
    record_review_decision("batch.json", key, "approve", root, decisions, reviewer="intake-reviewer", reason="Visual review passed")
    candidate = register_candidate_from_review("batch.json", key, root, decisions, license="CC-BY-4.0", source_provenance="User-provided source archive", qa_evidence={"geometry_check": "passed", "texture_check": "passed"})
    assert gate.can_publish(candidate.candidate_id) is False
    event = record_publish_approval(candidate.candidate_id, "publish-approver", qa_evidence={"final_review": "passed"})
    assert event.review_event_sha256 == candidate.review_event_sha256
    assert gate.latest_status(candidate.candidate_id) == gate.GateStatus.APPROVED
    assert gate.can_publish(candidate.candidate_id) is True


def test_latest_rejection_invalidates_previously_approved_intake(tmp_path, monkeypatch):
    _, _, root, decisions, key = _fixture(tmp_path, monkeypatch)
    record_review_decision("batch.json", key, "approve", root, decisions, reviewer="reviewer")
    candidate = register_candidate_from_review("batch.json", key, root, decisions, license="CC0", source_provenance="Verified source", qa_evidence={"qa": "passed"})
    record_publish_approval(candidate.candidate_id, "approver", qa_evidence={"final": "passed"})
    assert gate.can_publish(candidate.candidate_id) is True
    record_review_decision("batch.json", key, "reject", root, decisions, reviewer="reviewer", reason="New issue found")
    assert gate.can_publish(candidate.candidate_id) is False


def test_duplicate_intake_row_cannot_enter_publish_gate(tmp_path, monkeypatch):
    _, _, root, decisions, key = _fixture(tmp_path, monkeypatch, status="DUPLICATE")
    record_review_decision("batch.json", key, "approve", root, decisions, reviewer="reviewer")
    import pytest
    with pytest.raises(ValueError, match="READY_FOR_REVIEW"):
        register_candidate_from_review("batch.json", key, root, decisions, license="CC0", source_provenance="Verified source", qa_evidence={"qa": "passed"})


def _approved_candidate(tmp_path, monkeypatch):
    source, manifest, root, decisions, key = _fixture(tmp_path, monkeypatch)
    record_review_decision("batch.json", key, "approve", root, decisions, reviewer="reviewer")
    candidate = register_candidate_from_review(
        "batch.json", key, root, decisions, license="CC0",
        source_provenance="Verified source", qa_evidence={"qa": "passed"},
    )
    record_publish_approval(candidate.candidate_id, "approver",
                            qa_evidence={"final": "passed"})
    assert gate.can_publish(candidate.candidate_id) is True
    return source, manifest, candidate


def test_source_byte_change_after_approval_invalidates_publish(tmp_path, monkeypatch):
    source, _, candidate = _approved_candidate(tmp_path, monkeypatch)
    source.write_bytes(b"changed source payload")
    assert gate.can_publish(candidate.candidate_id) is False


def test_manifest_change_after_approval_invalidates_publish(tmp_path, monkeypatch):
    _, manifest, candidate = _approved_candidate(tmp_path, monkeypatch)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["assets"][0]["size_bytes"] += 1
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    assert gate.can_publish(candidate.candidate_id) is False


def test_license_provenance_and_qa_are_required_before_candidate_creation(tmp_path, monkeypatch):
    _, _, root, decisions, key = _fixture(tmp_path, monkeypatch)
    record_review_decision("batch.json", key, "approve", root, decisions, reviewer="reviewer")
    import pytest
    with pytest.raises(ValueError, match="known license"):
        register_candidate_from_review(
            "batch.json", key, root, decisions, license="UNKNOWN",
            source_provenance="Verified source", qa_evidence={"qa": "passed"},
        )
    with pytest.raises(ValueError, match="provenance"):
        register_candidate_from_review(
            "batch.json", key, root, decisions, license="CC0",
            source_provenance="", qa_evidence={"qa": "passed"},
        )
    with pytest.raises(ValueError, match="QA evidence"):
        register_candidate_from_review(
            "batch.json", key, root, decisions, license="CC0",
            source_provenance="Verified source", qa_evidence={},
        )


@pytest.mark.parametrize(("field", "replacement"), [
    ("license", "MIT"),
    ("source_provenance", "different source"),
    ("qa_evidence", {"qa": "altered"}),
    ("rel_path", "models/other.fbx"),
])
def test_candidate_record_metadata_tampering_invalidates_publish(tmp_path, monkeypatch, field, replacement):
    _, _, candidate = _approved_candidate(tmp_path, monkeypatch)
    rows = [json.loads(line) for line in gate.CANDIDATES_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows[-1][field] = replacement
    gate.CANDIDATES_FILE.write_text(json.dumps(rows[-1]) + "\\n", encoding="utf-8")
    assert gate.can_publish(candidate.candidate_id) is False
