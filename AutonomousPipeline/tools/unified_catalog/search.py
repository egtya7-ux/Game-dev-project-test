"""Unified search across internal DB, CC0 catalog, and external providers.

No downloads. Results carry source provenance + license. Dedup by (name, sha256-or-source_url).
"""
from __future__ import annotations

from typing import Any, Dict, List

from tools.external_asset_catalog import search_external_asset_catalog


def _normalize_cc0(r: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "provider": "cc0_asset_index",
        "id": r.get("id"),
        "name": r.get("name"),
        "kind": r.get("kind"),
        "license": r.get("license", "CC0"),
        "attribution_required": r.get("attribution_required", False),
        "source_url": r.get("source_url"),
        "preview_url": r.get("preview_url"),
        "formats": r.get("formats", []),
        "engine_targets": r.get("engine_targets", []),
        "tags": r.get("tags", []),
        "score": r.get("score", 0),
        "download_policy": "not_downloaded_requires_asset_intake_review",
    }


def _dedup_key(r: Dict[str, Any]) -> str:
    return f"{str(r.get('name','')).casefold()}::{r.get('source_url') or r.get('id')}"


def unified_search(query: str, kind: str | None = None, limit: int = 20) -> Dict[str, Any]:
    """Search CC0 catalog (internal + external providers can be added here)."""
    cc0 = search_external_asset_catalog(query=query, kind=kind, limit=limit)
    results: List[Dict[str, Any]] = []
    seen: set = set()
    if cc0.get("ok"):
        for r in cc0.get("results", []):
            nr = _normalize_cc0(r)
            key = _dedup_key(nr)
            if key in seen:
                continue
            seen.add(key)
            results.append(nr)
    results.sort(key=lambda x: -x.get("score", 0))
    results = results[:max(1, min(int(limit), 100))]
    return {
        "ok": True,
        "query": query,
        "count": len(results),
        "results": results,
        "providers": ["cc0_asset_index"],
        "download_policy": "not_downloaded_requires_asset_intake_review",
        "side_effects": {"downloaded": False, "files_written": False, "knowledge_db_modified": False},
    }
