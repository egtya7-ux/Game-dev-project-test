"""Bridge approved Asset Intake review rows into the existing append-only Publish Gate.

This module creates evidence and candidate records only. It never moves assets,
writes knowledge.db, or performs production promotion.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from typing import Any

from asset_intake.publish_gate import gate
from tools.asset_intake_workflow import get_review_evidence


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _write_immutable_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != content:
            raise FileExistsError(f"Refusing to overwrite different publish evidence: {path}")
        return
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _source_paths(asset: dict[str, Any], source_root_value: str) -> tuple[Path, Path]:
    source_root_raw = Path(source_root_value)
    if not source_root_raw.is_absolute():
        source_root_raw = Path.cwd() / source_root_raw
    source_root = source_root_raw.resolve(strict=True)

    rel_path = str(asset.get("rel_path") or "").replace("\\", "/")
    pure_rel = PurePosixPath(rel_path)
    if not rel_path or pure_rel.is_absolute() or any(part in ("", ".", "..") for part in pure_rel.parts):
        raise ValueError("Intake row has an unsafe rel_path.")

    raw_source = asset.get("source_path")
    source_path = Path(str(raw_source)) if raw_source else source_root.joinpath(*pure_rel.parts)
    if not source_path.is_absolute():
        source_path = source_root / source_path
    source_path = source_path.resolve(strict=True)
    if not source_path.is_file() or not source_path.is_relative_to(source_root):
        raise ValueError("Intake source file is missing or escapes source_root.")
    return source_root, source_path


def register_candidate_from_review(
    manifest_path: str | Path,
    asset_key: str,
    manifest_root: Path,
    decisions_path: Path,
    *,
    license: str,
    source_provenance: str,
    qa_evidence: dict[str, Any],
) -> gate.PublishCandidate:
    """Create a one-file publish manifest and review-evidence report for an approved intake row."""
    license_value = str(license or "").strip()
    provenance_value = str(source_provenance or "").strip()
    if not license_value or license_value.upper() == "UNKNOWN":
        raise ValueError("A known license is required before creating a publish candidate.")
    if not provenance_value:
        raise ValueError("Source provenance is required before creating a publish candidate.")
    if not isinstance(qa_evidence, dict) or not qa_evidence:
        raise ValueError("Non-empty QA evidence is required before creating a publish candidate.")

    # Validate JSON serializability before any durable writes.
    qa_json = json.loads(json.dumps(qa_evidence, ensure_ascii=False, sort_keys=True))
    evidence = get_review_evidence(manifest_path, asset_key, Path(manifest_root), Path(decisions_path))
    asset = evidence["asset"]
    source_root, source_path = _source_paths(asset, evidence["source_root"])
    source_sha256 = str(asset.get("sha256") or "").lower()
    if not source_sha256 or gate.sha256_file(str(source_path)) != source_sha256:
        raise ValueError("Current source bytes do not match the approved intake manifest SHA-256.")

    manifest_root_resolved = Path(manifest_root).resolve(strict=True)
    manifest_path_resolved = Path(evidence["manifest_path"]).resolve(strict=True)
    decisions_path_resolved = Path(decisions_path).resolve(strict=True)
    if not manifest_path_resolved.is_relative_to(manifest_root_resolved):
        raise ValueError("Intake manifest escapes the configured manifest root.")

    seed = {
        "asset_key": evidence["asset_key"],
        "intake_manifest_sha256": evidence["manifest_sha256"],
        "source_sha256": source_sha256,
        "review_event_sha256": evidence["review_event_sha256"],
        "license": license_value,
        "source_provenance": provenance_value,
        "qa_evidence": qa_json,
    }
    candidate_id = "intake_" + hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()[:20]

    review_evidence_payload = {
        "schema_version": 1,
        "candidate_id": candidate_id,
        "manifest_path": str(manifest_path_resolved),
        "manifest_sha256": evidence["manifest_sha256"],
        "asset_key": evidence["asset_key"],
        "intake_status": evidence["intake_status"],
        "asset": asset,
        "review_event": evidence["review_event"],
        "review_event_sha256": evidence["review_event_sha256"],
    }
    review_evidence_path = gate.GATE_DIR / "review_evidence" / f"{candidate_id}.json"
    _write_immutable_json(review_evidence_path, review_evidence_payload)
    review_evidence_sha256 = gate.sha256_file(str(review_evidence_path))

    publish_manifest_payload = {
        "schema_version": 1,
        "candidate_id": candidate_id,
        "asset_key": evidence["asset_key"],
        "intake_status": evidence["intake_status"],
        "intake_manifest_path": str(manifest_path_resolved),
        "intake_manifest_sha256": evidence["manifest_sha256"],
        "source_root": str(source_root),
        "rel_path": str(asset.get("rel_path") or ""),
        "source_path": str(source_path),
        "source_sha256": source_sha256,
        "license": license_value,
        "source_provenance": provenance_value,
        "qa_evidence": qa_json,
        "review_event_sha256": evidence["review_event_sha256"],
        "review_evidence_path": str(review_evidence_path.resolve()),
        "review_evidence_sha256": review_evidence_sha256,
    }
    publish_manifest_path = gate.GATE_DIR / "publish_manifests" / f"{candidate_id}.json"
    _write_immutable_json(publish_manifest_path, publish_manifest_payload)
    publish_manifest_sha256 = gate.sha256_file(str(publish_manifest_path))

    review_event = evidence["review_event"]
    candidate = gate.PublishCandidate(
        candidate_id=candidate_id,
        source_path=str(source_path),
        sha256=source_sha256,
        rel_path=str(asset.get("rel_path") or ""),
        license=license_value,
        source_provenance=provenance_value,
        qa_evidence=qa_json,
        notes=str(review_event.get("reason") or ""),
        asset_key=evidence["asset_key"],
        intake_status=evidence["intake_status"],
        intake_manifest_sha256=evidence["manifest_sha256"],
        intake_manifest_path=str(manifest_path_resolved),
        intake_manifest_root=str(manifest_root_resolved),
        review_decisions_path=str(decisions_path_resolved),
        review_decision="approve",
        review_event_sha256=evidence["review_event_sha256"],
        reviewer=str(review_event["reviewer"]),
        reviewed_at=str(review_event["created_at"]),
        source_root=str(source_root),
        publish_manifest_path=str(publish_manifest_path.resolve()),
        publish_manifest_sha256=publish_manifest_sha256,
        review_evidence_path=str(review_evidence_path.resolve()),
        review_evidence_sha256=review_evidence_sha256,
    )

    existing = next((item for item in reversed(gate.read_candidates()) if item.candidate_id == candidate_id), None)
    if existing is not None:
        compare_fields = (
            "source_path", "sha256", "asset_key", "intake_manifest_sha256",
            "review_event_sha256", "publish_manifest_sha256", "review_evidence_sha256",
        )
        if any(getattr(existing, name) != getattr(candidate, name) for name in compare_fields):
            raise FileExistsError(f"Candidate ID collision with different evidence: {candidate_id}")
        return existing

    gate.register_candidate(candidate)
    return candidate


def record_publish_approval(
    candidate_id: str,
    approver: str,
    *,
    decision: gate.GateStatus = gate.GateStatus.APPROVED,
    qa_evidence: dict[str, Any] | None = None,
    notes: str = "",
) -> gate.ApprovalEvent:
    """Append the separate human import approval; this does not promote or publish the asset."""
    approver_value = str(approver or "").strip()
    if not approver_value:
        raise ValueError("A non-empty human approver identity is required.")
    if decision not in (gate.GateStatus.APPROVED, gate.GateStatus.REJECTED, gate.GateStatus.DEFERRED):
        raise ValueError("Decision must be APPROVED, REJECTED, or DEFERRED.")

    candidate = next((item for item in reversed(gate.read_candidates()) if item.candidate_id == candidate_id), None)
    if candidate is None:
        raise ValueError("Publish candidate was not found.")
    qa = qa_evidence if isinstance(qa_evidence, dict) else {}
    if decision == gate.GateStatus.APPROVED:
        if not qa:
            raise ValueError("QA evidence is required for a separate APPROVED decision.")
        if not gate.candidate_evidence_valid(candidate):
            raise ValueError("Candidate intake/review/source evidence is stale or invalid.")

    event = gate.ApprovalEvent(
        candidate_id=candidate.candidate_id,
        decision=decision,
        approver=approver_value,
        notes=str(notes or "")[:2000],
        qa_evidence=qa,
        candidate_sha256=candidate.sha256,
        asset_key=candidate.asset_key,
        intake_manifest_sha256=candidate.intake_manifest_sha256,
        review_event_sha256=candidate.review_event_sha256,
        publish_manifest_sha256=candidate.publish_manifest_sha256,
        review_evidence_sha256=candidate.review_evidence_sha256,
    )
    gate.record_approval(event)
    return event
