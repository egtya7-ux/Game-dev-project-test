"""Read-only CC0 external asset catalog adapter.

Catalog records are discovery metadata only. Downloads/imports remain separate
and must enter the existing Asset Intake review flow.
Upstream: https://github.com/Jpalmer95/cc0-asset-index (MIT; see vendor license).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG = PROJECT_ROOT / "vendor" / "cc0-asset-index" / "data" / "assets.jsonl"


def load_catalog(path: str | Path = DEFAULT_CATALOG) -> tuple[list[dict[str, Any]], list[str]]:
    """Load only well-formed, explicitly CC0, non-attribution records."""
    source = Path(path)
    if not source.is_file():
        return [], [f"catalog_not_found:{source}"]
    records: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    with source.open("r", encoding="utf-8-sig") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError("record_not_object")
                asset_id = str(item.get("id") or "").strip()
                src = item.get("source") if isinstance(item.get("source"), dict) else {}
                if not asset_id or not item.get("name") or not str(src.get("url") or "").startswith("https://"):
                    raise ValueError("missing_identity_or_https_source")
                if item.get("license") != "CC0" or item.get("attribution_required") is not False:
                    errors.append(f"rejected_non_cc0:{line_no}")
                    continue
                if asset_id in records:
                    errors.append(f"duplicate_id:{line_no}:{asset_id}")
                    continue
                records[asset_id] = item
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                errors.append(f"invalid_record:{line_no}:{exc}")
    return list(records.values()), errors


def search_external_asset_catalog(
    query: str,
    kind: str | None = None,
    engine: str | None = None,
    limit: int = 20,
    # Keep the default JSON-schema value primitive: the Antigravity SDK serializes
    # callable defaults while registering tools and cannot encode pathlib.Path.
    catalog_path: str | Path = str(DEFAULT_CATALOG),
) -> dict[str, Any]:
    """Search the imported CC0 metadata catalog; never downloads or imports assets."""
    terms = [part.casefold() for part in str(query or "").split() if part.strip()]
    if not terms:
        return {"ok": False, "error": "query_required", "results": [], "count": 0}
    try:
        cap = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        cap = 20
    records, errors = load_catalog(catalog_path)
    hits = []
    for item in records:
        if kind and item.get("kind") != kind:
            continue
        if engine and engine.casefold() not in [str(x).casefold() for x in item.get("engine_targets", [])]:
            continue
        haystack = " ".join([str(item.get("name", "")), str(item.get("description", "")),
                             " ".join(map(str, item.get("tags", []))),
                             " ".join(map(str, item.get("categories", [])))]).casefold()
        if not all(term in haystack for term in terms):
            continue
        score = sum(4 for term in terms if term in str(item.get("name", "")).casefold())
        score += sum(2 for term in terms if term in [str(x).casefold() for x in item.get("tags", [])])
        score += sum(1 for term in terms if term in haystack)
        score += {"gold": 2, "silver": 1, "bronze": 0, "archive": -10}.get(item.get("grade"), 0)
        if item.get("grade") == "archive":
            continue
        hits.append((score, item))
    hits.sort(key=lambda pair: (-pair[0], str(pair[1].get("id", ""))))
    results = []
    for score, item in hits[:cap]:
        source = item.get("source") or {}
        results.append({
            "id": item["id"], "name": item["name"], "kind": item.get("kind"),
            "license": "CC0", "attribution_required": False,
            "provider": source.get("provider"), "source_url": source.get("url"),
            "preview_url": item.get("preview_url"), "formats": item.get("formats", []),
            "engine_targets": item.get("engine_targets", []),
            "tags": item.get("tags", []), "score": score,
            "download_policy": "not_downloaded_requires_asset_intake_review",
        })
    return {"ok": True, "count": len(results), "total_matches": len(hits),
            "results": results, "catalog_errors": errors[:20],
            "catalog_path": str(Path(catalog_path)),
            "side_effects": {"downloaded": False, "files_written": False,
                             "knowledge_db_modified": False}}
