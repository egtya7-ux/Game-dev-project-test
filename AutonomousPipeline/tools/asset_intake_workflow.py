"""Unified, sidecar-backed Asset Intake review workflow.

This module deliberately does not mutate source assets or knowledge.db. Human
review decisions are append-only JSONL events tied to a manifest fingerprint.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_DECISION_LOCK = threading.RLock()
_ALLOWED_DECISIONS = {"approve", "reject", "defer"}
_REVIEWABLE_STATUSES = {"READY_FOR_REVIEW", "DUPLICATE", "CROSS_LIBRARY_DUPLICATE",
                        "UNSUPPORTED", "SUSPICIOUS", "SCAN_ERROR"}


class IntakeWorkflowError(ValueError):
    """Invalid manifest, asset, or review operation."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _manifest_fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_manifest_path(manifest_path: str | Path, manifest_root: Path) -> Path:
    root = Path(manifest_root).resolve()
    candidate = Path(manifest_path)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise IntakeWorkflowError("Manifest must be inside the configured intake manifest directory") from exc
    if not resolved.is_file() or resolved.suffix.lower() != ".json":
        raise IntakeWorkflowError("Manifest JSON file not found")
    return resolved


def _load_manifest(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise IntakeWorkflowError(f"Could not read manifest: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
        raise IntakeWorkflowError("Invalid intake manifest: assets array is required")
    return data


def _read_events(decisions_path: Path) -> list[dict[str, Any]]:
    if not decisions_path.exists():
        return []
    events = []
    try:
        with decisions_path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    # Preserve append-only history but surface corruption instead
                    # of silently pretending the review history is complete.
                    raise IntakeWorkflowError(f"Corrupt decision log at line {line_number}")
                if isinstance(event, dict):
                    events.append(event)
    except OSError as exc:
        raise IntakeWorkflowError(f"Could not read decision log: {exc}") from exc
    return events


def _latest_decisions(events: list[dict[str, Any]], fingerprint: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for event in events:
        if event.get("manifest_sha256") == fingerprint and event.get("asset_key"):
            latest[str(event["asset_key"])] = event
    return latest


def _asset_key(asset: dict[str, Any]) -> str:
    # Relative path is stable within a source root; hash disambiguates replacement
    # files at the same path. Missing hashes remain reviewable but less strongly bound.
    rel_path = str(asset.get("rel_path") or "").replace("\\", "/").strip("/")
    sha256 = str(asset.get("sha256") or "").lower()
    if not rel_path:
        raise IntakeWorkflowError("Manifest asset is missing rel_path")
    return hashlib.sha256(f"{rel_path}\0{sha256}".encode("utf-8")).hexdigest()


def list_manifests(manifest_root: Path, decisions_path: Path) -> dict[str, Any]:
    root = Path(manifest_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifests = []
    errors = []
    for path in sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = _load_manifest(path)
            fingerprint = _manifest_fingerprint(path)
            events = _read_events(Path(decisions_path))
            latest = _latest_decisions(events, fingerprint)
            counts = {"pending": 0, "approved": 0, "rejected": 0, "deferred": 0}
            for asset in data["assets"]:
                decision = latest.get(_asset_key(asset), {}).get("decision")
                bucket = {"approve": "approved", "reject": "rejected", "defer": "deferred"}.get(decision, "pending")
                counts[bucket] += 1
            manifests.append({
                "name": path.name, "manifest": path.name,
                "generated_at": data.get("generated_at"),
                "source_root": data.get("source_root"),
                "total_assets": len(data["assets"]),
                "review": counts,
                "cross_library_check": data.get("cross_library_check", {"status": "unknown"}),
            })
        except IntakeWorkflowError as exc:
            errors.append({"name": path.name, "error": str(exc)})
    return {"ok": True, "manifests": manifests, "errors": errors,
            "manifest_root": str(root), "read_only_sources": True, "database_writes": False}


def get_review_queue(manifest_path: str | Path, manifest_root: Path,
                     decisions_path: Path, *, limit: int = 500,
                     status: str = "all") -> dict[str, Any]:
    path = _safe_manifest_path(manifest_path, manifest_root)
    data = _load_manifest(path)
    fingerprint = _manifest_fingerprint(path)
    events = _read_events(Path(decisions_path))
    latest = _latest_decisions(events, fingerprint)
    rows = []
    for asset in data["assets"]:
        if not isinstance(asset, dict):
            continue
        asset_status = str(asset.get("status") or "UNKNOWN")
        if status != "all" and asset_status != status:
            continue
        key = _asset_key(asset)
        decision = latest.get(key)
        rows.append({
            "asset_key": key,
            "rel_path": asset.get("rel_path"),
            "file_name": asset.get("file_name"),
            "extension": asset.get("extension"),
            "size_bytes": asset.get("size_bytes"),
            "sha256": asset.get("sha256"),
            "category": asset.get("category"),
            "subcategory": asset.get("subcategory"),
            "intake_status": asset_status,
            "error_message": asset.get("error_message"),
            "duplicate_of": asset.get("duplicate_of"),
            "cross_library_match": asset.get("cross_library_match"),
            "decision": decision.get("decision") if decision else "pending",
            "decision_reason": decision.get("reason") if decision else "",
            "reviewed_at": decision.get("created_at") if decision else None,
        })
    rows.sort(key=lambda row: (row["decision"] != "pending", row["intake_status"], str(row["rel_path"] or "").casefold()))
    cap = max(1, min(int(limit), 2000))
    return {
        "ok": True, "manifest": path.name, "manifest_sha256": fingerprint,
        "generated_at": data.get("generated_at"), "source_root": data.get("source_root"),
        "total": len(rows), "assets": rows[:cap], "truncated": len(rows) > cap,
        "read_only_sources": True, "database_writes": False,
    }


def get_review_evidence(manifest_path: str | Path, asset_key: str,
                        manifest_root: Path, decisions_path: Path) -> dict[str, Any]:
    """Return immutable evidence for the latest APPROVE decision on one READY_FOR_REVIEW row."""
    path = _safe_manifest_path(manifest_path, manifest_root)
    data = _load_manifest(path)
    fingerprint = _manifest_fingerprint(path)
    asset = next((item for item in data["assets"] if isinstance(item, dict)
                  and _asset_key(item) == str(asset_key)), None)
    if asset is None:
        raise IntakeWorkflowError("Asset key does not belong to this manifest")
    intake_status = str(asset.get("status") or "UNKNOWN")
    if intake_status != "READY_FOR_REVIEW":
        raise IntakeWorkflowError(f"Publish candidates require READY_FOR_REVIEW, got {intake_status}")

    events = _read_events(Path(decisions_path))
    event = _latest_decisions(events, fingerprint).get(str(asset_key))
    if not event or event.get("decision") != "approve":
        raise IntakeWorkflowError("Asset does not have a current APPROVE review decision")
    if event.get("manifest_sha256") != fingerprint or event.get("sha256") != asset.get("sha256"):
        raise IntakeWorkflowError("Review decision is not bound to the current manifest row")
    if not str(event.get("reviewer") or "").strip() or not event.get("created_at"):
        raise IntakeWorkflowError("Review decision is missing reviewer or timestamp")

    event_bytes = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    event_sha256 = hashlib.sha256(event_bytes).hexdigest()
    return {
        "manifest_path": str(path),
        "manifest_name": path.name,
        "manifest_sha256": fingerprint,
        "source_root": str(data.get("source_root") or ""),
        "asset_key": str(asset_key),
        "asset": dict(asset),
        "intake_status": intake_status,
        "review_event": dict(event),
        "review_event_sha256": event_sha256,
    }


def record_review_decision(manifest_path: str | Path, asset_key: str, decision: str,
                           manifest_root: Path, decisions_path: Path, *,
                           reason: str = "", reviewer: str = "local_operator") -> dict[str, Any]:
    decision = str(decision).strip().lower()
    if decision not in _ALLOWED_DECISIONS:
        raise IntakeWorkflowError("decision must be approve, reject, or defer")
    path = _safe_manifest_path(manifest_path, manifest_root)
    data = _load_manifest(path)
    fingerprint = _manifest_fingerprint(path)
    asset = next((item for item in data["assets"] if isinstance(item, dict)
                  and _asset_key(item) == str(asset_key)), None)
    if asset is None:
        raise IntakeWorkflowError("Asset key does not belong to this manifest")
    intake_status = str(asset.get("status") or "UNKNOWN")
    if intake_status not in _REVIEWABLE_STATUSES:
        raise IntakeWorkflowError(f"Unsupported intake status: {intake_status}")
    event = {
        "schema_version": 1, "created_at": _utc_now(),
        "manifest": path.name, "manifest_sha256": fingerprint,
        "asset_key": str(asset_key), "rel_path": asset.get("rel_path"),
        "sha256": asset.get("sha256"), "intake_status": intake_status,
        "decision": decision, "reason": str(reason)[:2000],
        "reviewer": str(reviewer)[:120],
        "side_effects": {"source_files_modified": False, "knowledge_db_modified": False,
                         "asset_moved": False, "preview_modified": False},
    }
    destination = Path(decisions_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with _DECISION_LOCK:
        # Re-read before append to keep the log's append operation serialized
        _read_events(destination)
        with destination.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
    return {"ok": True, "decision": event, "requires_separate_import_approval": decision == "approve"}


def build_fileorganizer_dry_run(manifest_path: str | Path, manifest_root: Path,
                                decisions_path: Path) -> dict[str, Any]:
    """Describe eligible approved files without moving/copying anything."""
    queue = get_review_queue(manifest_path, manifest_root, decisions_path, limit=2000)
    approved = [row for row in queue["assets"]
                if row["decision"] == "approve" and row["intake_status"] == "READY_FOR_REVIEW"]
    plan = [{
        "source": row["rel_path"], "category": row["category"],
        "subcategory": row["subcategory"], "sha256": row["sha256"],
        "action": "would_stage_for_fileorganizer",
    } for row in approved]
    return {"ok": True, "mode": "dry_run", "planned": len(plan), "items": plan,
            "executed": False, "source_files_modified": False,
            "knowledge_db_modified": False}
