"""Durable provenance and human-review ledger for local asset description suggestions.

This sidecar does not mutate canonical asset metadata or the library database.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LEDGER_PATH = Path(__file__).resolve().parents[2] / "Assets" / "_Pipeline" / "description_suggestions.json"
_LOCK = threading.RLock()
_ALLOWED_DECISIONS = {"approved_for_manual_use", "rejected"}
_MAX_RECORDS = 5000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read() -> dict[str, Any]:
    if not _LEDGER_PATH.exists():
        return {"schema_version": 1, "records": []}
    try:
        data = json.loads(_LEDGER_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            raise ValueError("invalid ledger structure")
        return {"schema_version": 1, "records": data["records"][-_MAX_RECORDS:]}
    except Exception as exc:
        raise RuntimeError(f"DESCRIPTION_LEDGER_UNREADABLE:{exc}") from exc


def _write(data: dict[str, Any]) -> None:
    _LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".description_suggestions_", suffix=".tmp", dir=str(_LEDGER_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, _LEDGER_PATH)
    finally:
        try:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        except OSError:
            pass


def record_suggestion(result: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(result, dict) or not result.get("ok"):
        raise ValueError("ONLY_SUCCESSFUL_SUGGESTIONS_CAN_BE_RECORDED")
    suggestion = result.get("suggestion")
    if not isinstance(suggestion, dict) or not str(suggestion.get("description") or "").strip():
        raise ValueError("MISSING_DESCRIPTION_TEXT")
    with _LOCK:
        data = _read()
        record = {
            "suggestion_id": str(uuid.uuid4()),
            "asset_id": str(result.get("asset_id") or ""),
            "asset_name": str(result.get("asset_name") or ""),
            "image_rel": str(result.get("image_rel") or ""),
            "suggestion": suggestion,
            "suggestion_state": "suggested_not_verified",
            "evidence_modality": str(result.get("evidence_modality") or "unknown"),
            "provider": str(result.get("provider") or "unknown"),
            "model": str(result.get("model") or "unknown"),
            "latency_sec": result.get("latency_sec"),
            "image_dimensions": result.get("image_dimensions") or {},
            "created_at": _now(),
            "review": {"decision": "pending", "reviewed_at": None, "note": ""},
            "history": [{"event": "suggested", "at": _now()}],
        }
        data["records"].append(record)
        data["records"] = data["records"][-_MAX_RECORDS:]
        _write(data)
        return record


def list_suggestions(asset_id: str = "", limit: int = 100) -> dict[str, Any]:
    with _LOCK:
        records = _read()["records"]
    aid = str(asset_id or "").strip()
    if aid:
        records = [r for r in records if r.get("asset_id") == aid]
    safe_limit = max(1, min(int(limit), 500))
    records = records[-safe_limit:]
    return {"ok": True, "count": len(records), "records": records}


def review_suggestion(suggestion_id: str, decision: str, note: str = "") -> dict[str, Any]:
    sid = str(suggestion_id or "").strip()
    choice = str(decision or "").strip().lower()
    if not sid or choice not in _ALLOWED_DECISIONS:
        return {"ok": False, "error": "INVALID_REVIEW_DECISION"}
    with _LOCK:
        data = _read()
        for record in data["records"]:
            if record.get("suggestion_id") != sid:
                continue
            previous = (record.get("review") or {}).get("decision", "pending")
            if previous != "pending":
                return {"ok": False, "error": "SUGGESTION_ALREADY_REVIEWED", "decision": previous}
            reviewed_at = _now()
            record["review"] = {"decision": choice, "reviewed_at": reviewed_at, "note": str(note or "")[:500]}
            record.setdefault("history", []).append({"event": choice, "at": reviewed_at})
            _write(data)
            return {"ok": True, "record": record, "canonical_metadata_updated": False}
    return {"ok": False, "error": "SUGGESTION_NOT_FOUND"}
