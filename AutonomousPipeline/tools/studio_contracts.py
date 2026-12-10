"""Shared asset/job context contract for Gallery, Command Center and job records."""
from __future__ import annotations

import time
import uuid
from typing import Any


def _iso_timestamp(value: Any) -> str | None:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(float(value)))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def build_asset_context(
    asset_id: str, *, name: str = "", source_page: str = "asset_library",
    operation: str = "inspect", correlation_id: str | None = None,
    dry_run: bool = True, approval_state: str = "not_required",
) -> dict[str, Any]:
    """Create the stable cross-page identity envelope for one asset operation."""
    aid = str(asset_id or "").strip()
    if not aid:
        raise ValueError("asset_id is required")
    return {
        "asset_id": aid,
        "asset_name": str(name or ""),
        "source_page": str(source_page or "asset_library"),
        "operation": str(operation or "inspect"),
        "correlation_id": str(correlation_id or uuid.uuid4().hex),
        "dry_run": bool(dry_run),
        "approval_state": str(approval_state or "not_required"),
    }


def normalize_job_record(job: dict[str, Any], *, default_source_page: str = "command_center") -> dict[str, Any]:
    """Add backward-compatible normalized fields to the existing JSON job record."""
    if not isinstance(job, dict):
        raise TypeError("job must be a dictionary")
    out = dict(job)
    jid = str(out.get("job_id") or out.get("id") or uuid.uuid4().hex)
    out.setdefault("id", jid)
    out["job_id"] = jid
    context = out.get("asset_context") if isinstance(out.get("asset_context"), dict) else {}
    aid = str(out.get("asset_id") or context.get("asset_id") or "").strip()
    out["asset_id"] = aid or None
    out["source_page"] = str(out.get("source_page") or context.get("source_page") or default_source_page)
    out["operation"] = str(out.get("operation") or out.get("task_type") or "unknown")
    out["correlation_id"] = str(out.get("correlation_id") or context.get("correlation_id") or jid)
    out["dry_run"] = bool(out.get("dry_run", context.get("dry_run", False)))
    status = str(out.get("status") or "unknown").lower()
    approval = out.get("approval_state") or context.get("approval_state")
    if not approval:
        approval = "pending" if status in {"awaiting_approval", "waiting_approval", "staged"} else ("approved" if status == "approved" else "not_required")
    out["approval_state"] = str(approval)
    out["stage"] = str(out.get("stage") or out.get("stage_ar") or status)
    try:
        out["progress"] = max(0, min(100, int(out.get("progress", 0) or 0)))
    except (TypeError, ValueError):
        out["progress"] = 0
    out["error_detail"] = out.get("error_detail") or out.get("error")
    outputs = out.get("outputs") if isinstance(out.get("outputs"), list) else []
    evidence = out.get("evidence") if isinstance(out.get("evidence"), list) else outputs
    out["evidence"] = evidence
    out["resource_profile"] = out.get("resource_profile") or out.get("workload_id")
    out["cancel_supported"] = bool(out.get("cancel_supported", False))
    out["undo_supported"] = bool(out.get("undo_supported", False))
    out["created_at_iso"] = out.get("created_at_iso") or _iso_timestamp(out.get("created_at"))
    out["updated_at_iso"] = out.get("updated_at_iso") or _iso_timestamp(out.get("updated_at"))
    out["contract_version"] = "studio-job-v1"
    return out
