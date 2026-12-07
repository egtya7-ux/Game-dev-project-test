"""Multilingual Semantic Search Engine (Arabic + English) powered by neuml/txtai + FAISS.

Builds and queries a persistent vector index over all 3,131+ assets in knowledge.db.

Usage (run with G:\\Games-dev\\Tools\\ComfyUI\\.venv\\Scripts\\python.exe):
    python txtai_search_engine.py --build
    python txtai_search_engine.py --query "خوذة تكتيكية عسكرية" --limit 20
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any

KNOWLEDGE_DB = Path(r"G:\Games-dev\Assets\_Pipeline\knowledge.db")
INDEX_DIR = Path(r"G:\Games-dev\Assets\_Pipeline\txtai_index")
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def _make_embeddings():
    from txtai import Embeddings
    return Embeddings({"path": EMBED_MODEL, "content": False})


def build_index() -> dict[str, Any]:
    """Index all assets from knowledge.db into a persistent txtai FAISS index."""
    if not KNOWLEDGE_DB.exists():
        return {"ok": False, "error": "knowledge.db not found"}
    conn = sqlite3.connect(f"file:{KNOWLEDGE_DB}?mode=ro", uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT asset_id, name, top_cat, sub_cat, track, art_style, role, themes_json, arabic_summary, tech_desc
            FROM assets
            """
        ).fetchall()
    finally:
        conn.close()

    docs: list[tuple[str, str, None]] = []
    for r in rows:
        themes = r["themes_json"] or ""
        text = " | ".join(
            p for p in [
                str(r["name"] or ""),
                str(r["top_cat"] or ""),
                str(r["sub_cat"] or ""),
                str(r["track"] or ""),
                str(r["role"] or ""),
                str(r["art_style"] or ""),
                str(themes),
                str(r["arabic_summary"] or ""),
                str(r["tech_desc"] or "")[:120],
            ] if p.strip()
        )
        docs.append((str(r["asset_id"]), text, None))

    emb = _make_embeddings()
    emb.index(docs)
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    emb.save(str(INDEX_DIR))
    return {"ok": True, "indexed_count": len(docs), "model": EMBED_MODEL, "index_dir": str(INDEX_DIR)}


def search_semantic(query: str, limit: int = 40) -> dict[str, Any]:
    """Query the persistent txtai semantic index and return ranked asset_ids."""
    q = query.strip()
    if not q:
        return {"ok": True, "query": q, "count": 0, "ids": []}
    if not (INDEX_DIR / "config").exists() and not (INDEX_DIR / "config.json").exists():
        return {"ok": False, "error": "INDEX_NOT_BUILT", "ids": []}

    emb = _make_embeddings()
    emb.load(str(INDEX_DIR))
    hits = emb.search(q, max(1, min(int(limit), 120)))
    ids = [str(h[0]) for h in hits if h and h[1] > 0.20]
    scores = {str(h[0]): round(float(h[1]), 4) for h in hits if h and h[1] > 0.20}
    return {"ok": True, "query": q, "count": len(ids), "ids": ids, "scores": scores}


def main() -> int:
    parser = argparse.ArgumentParser(description="txtai Multilingual Semantic Search for Games-dev Studio")
    parser.add_argument("--build", action="store_true", help="Build/refresh the txtai FAISS index from knowledge.db")
    parser.add_argument("--query", help="Search query (Arabic or English)")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()

    if args.build:
        print(json.dumps(build_index(), indent=2, ensure_ascii=False))
        return 0
    if args.query:
        print(json.dumps(search_semantic(args.query, args.limit), indent=2, ensure_ascii=False))
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
