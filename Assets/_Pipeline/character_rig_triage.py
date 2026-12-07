"""
Character Rig & Format Triage (`_Pipeline\\character_rig_triage.py`)
====================================================================
Fast multi-threaded triage over all 3D_CHARACTER assets in knowledge.db
using FileOrganizer's Stage-1 3D metadata (`metadata.py`) + DB fields
to route every character into its exact Rigging / Mixamo / Unity queue:
  - RIGGED_READY_FOR_UNITY_HUMANOID
  - NEEDS_RIG_STATIC
  - XPS_OR_SPECIAL
  - NEEDS_UNPACK_OR_MISSING
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
REPORT_PATH = PIPE / "character_rig_triage_report.json"

for p in (str(PIPE), str(PIPE / "integrations")):
    if p not in sys.path:
        sys.path.insert(0, p)

import studio_core
from integrations.fileorganizer_3d import extract_3d_metadata


def _triage_one(row: dict[str, Any]) -> dict[str, Any]:
    path_str = row.get("path") or ""
    p = Path(path_str)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return {"asset_id": row["asset_id"], "name": row["name"], "bucket": "NEEDS_UNPACK_OR_MISSING", "reason": "missing_on_disk"}

    try:
        formats = [f.lower() for f in json.loads(row.get("formats_json") or "[]")]
    except Exception:
        formats = []

    meta_3d = extract_3d_metadata(p) if p.is_dir() else {}
    has_rig = bool(row.get("rigged")) or bool(meta_3d.get("has_rigging"))
    lower_path = str(p).lower()

    if any(k in lower_path for k in ("_source_xps", "xnalara", ".xps", ".mesh.ascii")) or any("xps" in f for f in formats):
        bucket = "XPS_OR_SPECIAL"
        reason = "xps_source_needs_fbx_glb_conversion"
    elif has_rig and any(f in (".fbx", ".glb", ".gltf", "fbx", "glb", "gltf") for f in formats + [p.suffix.lower()]):
        bucket = "RIGGED_READY_FOR_UNITY_HUMANOID"
        reason = "rigged_fbx_or_glb_ready_for_unity_mixamo"
    elif has_rig:
        bucket = "RIGGED_READY_FOR_UNITY_HUMANOID"
        reason = "rigged_blend_export_fbx_for_unity"
    else:
        bucket = "NEEDS_RIG_STATIC"
        reason = "no_rig_detected_needs_autorig"

    return {
        "asset_id": row["asset_id"],
        "name": row["name"],
        "path": str(p),
        "score": row.get("score", 0),
        "user_flagged": int(row.get("user_flagged") or 0),
        "bucket": bucket,
        "reason": reason,
    }


def run_triage(max_workers: int = 16) -> dict[str, Any]:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    with studio_core.get_db_connection() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT asset_id, name, path, formats_json, rigged, score, user_flagged FROM assets WHERE track = '3D_CHARACTER'"
            ).fetchall()
        ]

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [pool.submit(_triage_one, r) for r in rows]
        for f in as_completed(futs):
            results.append(f.result())

    counts = Counter(r["bucket"] for r in results)
    grouped = {
        b: [r for r in results if r["bucket"] == b][:100]
        for b in counts
    }
    report = {
        "generated_at": started_at,
        "total_3d_characters": len(rows),
        "counts": dict(counts),
        "samples": grouped,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    studio_core.record_audit_event(
        "character_rig_triage",
        started_at,
        "OK",
        reason=json.dumps(dict(counts)),
        changed=False,
    )
    return {"ok": True, "total": len(rows), "counts": dict(counts), "report_path": str(REPORT_PATH)}


if __name__ == "__main__":
    print(json.dumps(run_triage(), indent=2, ensure_ascii=False))
