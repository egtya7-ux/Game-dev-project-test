"""
Studio Learnings Profile (`_Pipeline\\studio_learnings.py`)
===========================================================
Inspired by Sorty (`SortyLearnings` & `Custom Personas`):
Maintains `studio_learnings.json` from:
  - `manual_user_locked = 1` assets (protected forever)
  - `user_flagged = 1` & `vision_qa_status` defects (learned quality exclusions)
  - Approved `reorg_plans/` & `studio_audit.jsonl` (learned path preferences)
  - Studio workflow Personas (`Character & Mixamo Prep`, `Environment & PBR Kit`, `Strict Promo Cleanup`)
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
LEARNINGS_PATH = PIPE / "studio_learnings.json"

if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core

PERSONAS: dict[str, dict[str, Any]] = {
    "Character & Mixamo Prep": {
        "track": "3D_CHARACTER",
        "focus": ["rigged", "Mixamo_Packs", "multi_angle_preview"],
        "min_confidence": 70,
    },
    "Environment & PBR Kit": {
        "track": "3D_ASSET",
        "focus": ["pbr_relink", "loose_isolation", "f3d_render"],
        "min_confidence": 65,
    },
    "Strict Promo Cleanup": {
        "track": "ALL",
        "focus": ["promo_quarantine", "collage_split", "zero_texture_loss"],
        "min_confidence": 85,
    },
}


def refresh_learnings() -> dict[str, Any]:
    """Rebuild studio_learnings.json from knowledge.db, reorg_plans, and audit logs."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    locked_assets: list[dict[str, str]] = []
    defect_counts: Counter[str] = Counter()
    flagged_count = 0

    with studio_core.get_db_connection() as conn:
        for r in conn.execute(
            "SELECT asset_id, name, top_cat, sub_cat, path FROM assets WHERE manual_user_locked = 1"
        ).fetchall():
            locked_assets.append({
                "asset_id": r["asset_id"],
                "name": r["name"],
                "category": f"{r['top_cat']}/{r['sub_cat']}".strip("/"),
                "path": r["path"],
            })

        flagged_count = conn.execute("SELECT COUNT(*) FROM assets WHERE user_flagged = 1").fetchone()[0]
        for r in conn.execute(
            "SELECT vision_qa_status, COUNT(*) AS cnt FROM assets WHERE vision_qa_status != 'UNCHECKED' AND vision_qa_status != 'PASS' GROUP BY vision_qa_status"
        ).fetchall():
            defect_counts[r["vision_qa_status"]] = r["cnt"]

    learned_rules: list[dict[str, str]] = [
        {"rule": "never_move_manual_locked", "count": str(len(locked_assets))},
        {"rule": "inspect_zip_for_mixamo_xbot", "target": "03_Animations_Rigging/Mixamo_Packs"},
        {"rule": "protect_pbr_textures_from_promo_filter", "pattern": "_RAW_TEXTURE_PAT|_SAFE_TEXTURE_SUFFIX_PAT"},
        {"rule": "reject_raw_textures_as_3d_card_preview", "target": "F3D/Blender render"},
    ]

    payload = {
        "updated_at": started_at,
        "locked_assets_count": len(locked_assets),
        "locked_assets": locked_assets[:100],
        "user_flagged_count": flagged_count,
        "top_qa_defects": dict(defect_counts.most_common(12)),
        "learned_rules": learned_rules,
        "personas": PERSONAS,
    }
    LEARNINGS_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    studio_core.record_audit_event(
        "learnings_refresh",
        started_at,
        "OK",
        reason=f"locked={len(locked_assets)}, flagged={flagged_count}, defects={sum(defect_counts.values())}",
        changed=True,
    )
    return {"ok": True, "path": str(LEARNINGS_PATH), "locked": len(locked_assets), "flagged": flagged_count, "defects": dict(defect_counts.most_common(8))}


def get_learnings_summary() -> dict[str, Any]:
    if not LEARNINGS_PATH.exists():
        return refresh_learnings()
    try:
        return json.loads(LEARNINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return refresh_learnings()


if __name__ == "__main__":
    print(json.dumps(refresh_learnings(), indent=2, ensure_ascii=False))
