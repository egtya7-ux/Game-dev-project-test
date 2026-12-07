"""Unified Search Engine Facade for Games-dev Studio (Phase 1 — Step 5).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Unifies all three existing search backends behind one deterministic API:
  1. FTS5 full-text search (Assets/_Pipeline/integrations/fileorganizer_tools.py)
  2. txtai multilingual semantic search (AutonomousPipeline/tools/txtai_search_engine.py)
  3. smart_scene_finder BM25 + RRF scene search (Assets/_Pipeline/smart_scene_finder.py)

Rules enforced:
  - Strictly read-only SQLite access (?mode=ro).
  - Rank fusion via smart_scene_finder.rrf_fuse() (never adding incompatible raw scores).
  - Graceful fallback when any backend (txtai, FTS5, scene) is unavailable.
  - Stable deduplication by asset_id + explicit per-result engine provenance.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
ROOT = PIPE.parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import smart_scene_finder as ssf  # noqa: E402
from integrations import fileorganizer_tools as ft  # noqa: E402

DB_PATH = PIPE / "knowledge.db"
TXTAI_SERVICE_URL = "http://127.0.0.1:8789"
COMFY_PY = Path(r"G:\Games-dev\Tools\ComfyUI\.venv\Scripts\python.exe")
TXTAI_SCRIPT = Path(r"G:\Games-dev\AutonomousPipeline\tools\txtai_search_engine.py")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _open_ro(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _default_fts5(query: str, limit: int, db_path: Path) -> dict[str, Any]:
    """Query FTS5 and map returned file paths back to asset_ids via ?mode=ro."""
    try:
        res = ft.search_fts5(query, limit=limit)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "ids": []}
    if not res.get("ok", True) and not res.get("results"):
        return {"ok": False, "error": res.get("error", "FTS5_UNAVAILABLE"), "ids": []}
    paths = [r.get("path") for r in res.get("results", []) if r.get("path")]
    if not paths:
        return {"ok": True, "ids": []}
    conn = _open_ro(db_path)
    try:
        placeholders = ",".join("?" for _ in paths)
        rows = conn.execute(
            f"SELECT asset_id, path FROM assets WHERE path IN ({placeholders})",
            tuple(paths),
        ).fetchall()
        by_path = {r["path"]: r["asset_id"] for r in rows}
        ids = [by_path[p] for p in paths if p in by_path]
        return {"ok": True, "ids": list(dict.fromkeys(ids))}
    finally:
        conn.close()


def _default_semantic(query: str, limit: int, service_url: str = TXTAI_SERVICE_URL) -> dict[str, Any]:
    """Query the persistent in-memory txtai service (8789) with fast bounded timeout.
    Never spawns a 45s cold-start PyTorch subprocess on an HTTP request; when 8789 is down,
    fails fast and explicitly reports TXTAI_SERVICE_UNAVAILABLE so FTS5 + BM25 serve immediately."""
    url = f"{service_url.rstrip('/')}/search?q={urllib.parse.quote(query)}&limit={int(limit)}"
    try:
        with urllib.request.urlopen(url, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return {
            "ok": bool(data.get("ok")),
            "ids": [str(x) for x in data.get("ids", [])],
            "scores": data.get("scores", {}),
            "error": data.get("error"),
        }
    except Exception as exc:
        return {"ok": False, "error": f"TXTAI_SERVICE_UNAVAILABLE:{exc}", "ids": []}


def _expand_scene_keywords(query: str) -> list[str]:
    """Deterministic Arabic + English keyword expansion using smart_scene_finder's dictionary."""
    kws = ssf.tokenize(query)
    for ar_word, en_list in ssf.ARABIC_FALLBACK_DICT.items():
        if ar_word in query:
            kws.extend(en_list)
    return list(dict.fromkeys(kws))


def _default_scene_bm25(query: str, limit: int, db_path: Path, track: str = "") -> dict[str, Any]:
    """Run smart_scene_finder BM25 + RRF quality fusion over knowledge.db (read-only, no LLM)."""
    kws = _expand_scene_keywords(query)
    if not kws:
        return {"ok": True, "ids": [], "keywords": []}
    conn = _open_ro(db_path)
    try:
        sql = (
            "SELECT asset_id, name, path, track, top_cat, sub_cat, score, qa_verified, arabic_summary, themes_json, role "
            "FROM assets"
        )
        params: tuple[Any, ...] = ()
        if track:
            sql += " WHERE track = ?"
            params = (track,)
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    docs = []
    for r in rows:
        hay = " ".join(str(x or "") for x in (r["name"], r["path"], r["top_cat"], r["sub_cat"], r["arabic_summary"], r["themes_json"], r["role"]))
        docs.append({
            "asset_id": r["asset_id"],
            "path": r["asset_id"],  # key rrf_fuse uniquely by asset_id
            "score": r["score"] or 0,
            "qa_verified": bool(r["qa_verified"]),
            "_hay": hay,
        })
    bm25_all = ssf.bm25_score_docs(docs, kws)
    hits = [d for sc, d in bm25_all if sc > 0]
    if not hits:
        return {"ok": True, "ids": [], "keywords": kws}
    quality_ranked = sorted(hits, key=lambda d: (d["qa_verified"], d["score"], d["asset_id"]), reverse=True)
    fused = ssf.rrf_fuse(hits[: max(limit * 2, 40)], quality_ranked[: max(limit * 2, 40)], top_n=limit)
    return {"ok": True, "ids": [d["asset_id"] for d in fused], "keywords": kws}


def fuse_engine_rankings(
    ranked_lists: dict[str, list[str]],
    *,
    k: int = 60,
    top_n: int = 60,
) -> list[tuple[str, float, list[str]]]:
    """Fuse 1..N engine rankings via Reciprocal Rank Fusion (using smart_scene_finder.rrf_fuse for pairwise
    consistency and generalized RRF across all contributing engines) with deterministic tie-breaking."""
    non_empty = [(eng, ids) for eng, ids in ranked_lists.items() if ids]
    if not non_empty:
        return []
    scores: dict[str, float] = {}
    sources: dict[str, list[str]] = {}
    # Use smart_scene_finder.rrf_fuse when 2 engines contribute so we reuse the canonical fusion function
    if len(non_empty) == 2:
        (e1, l1), (e2, l2) = non_empty
        d1 = [{"path": aid, "asset_id": aid} for aid in dict.fromkeys(l1)]
        d2 = [{"path": aid, "asset_id": aid} for aid in dict.fromkeys(l2)]
        fused_docs = ssf.rrf_fuse(d1, d2, k=k, top_n=top_n)
        s1 = set(l1)
        s2 = set(l2)
        out: list[tuple[str, float, list[str]]] = []
        r1 = {aid: i for i, aid in enumerate(dict.fromkeys(l1), 1)}
        r2 = {aid: i for i, aid in enumerate(dict.fromkeys(l2), 1)}
        for d in fused_docs:
            aid = d["asset_id"]
            sc = (1.0 / (k + r1[aid]) if aid in r1 else 0.0) + (0.5 / (k + r2[aid]) if aid in r2 else 0.0)
            srcs = [e for e, s in ((e1, s1), (e2, s2)) if aid in s]
            out.append((aid, round(sc, 6), srcs))
        return out

    for eng, ids in non_empty:
        for rank, aid in enumerate(dict.fromkeys(ids), 1):
            scores[aid] = scores.get(aid, 0.0) + 1.0 / (k + rank)
            sources.setdefault(aid, []).append(eng)
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(aid, round(sc, 6), sources[aid]) for aid, sc in ordered[:top_n]]


def unified_search(
    query: str,
    *,
    mode: str = "hybrid",
    limit: int = 40,
    track: str = "",
    category: str = "",
    min_score: int | None = None,
    qa_only: bool = False,
    db_path: Path = DB_PATH,
    fts5_fn: Callable[[str, int], dict[str, Any]] | None = None,
    semantic_fn: Callable[[str, int], dict[str, Any]] | None = None,
    scene_fn: Callable[[str, int], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Unified search entry point across FTS5, txtai semantic, and smart_scene_finder BM25+RRF."""
    q = (query or "").strip()
    mode_norm = (mode or "hybrid").strip().lower()
    if mode_norm not in ("hybrid", "fts5", "semantic", "scene"):
        mode_norm = "hybrid"
    lim = max(1, min(int(limit or 40), 120))
    if not q:
        return {
            "ok": True, "query": q, "mode": mode_norm, "count": 0, "ids": [],
            "results": [], "engines_used": [], "engines_unavailable": {},
        }

    ranked: dict[str, list[str]] = {}
    engines_used: list[str] = []
    engines_unavailable: dict[str, str] = {}

    def _run_engine(name: str, fn: Callable[[], dict[str, Any]]) -> None:
        try:
            res = fn()
            if res.get("ok"):
                engines_used.append(name)
                ranked[name] = [str(x) for x in res.get("ids", [])]
            else:
                engines_unavailable[name] = str(res.get("error") or "UNAVAILABLE")
        except Exception as exc:
            engines_unavailable[name] = str(exc)

    fetch_lim = max(lim * 2, 60)
    if mode_norm in ("hybrid", "fts5"):
        _run_engine("fts5", lambda: fts5_fn(q, fetch_lim) if fts5_fn else _default_fts5(q, fetch_lim, db_path))
    if mode_norm in ("hybrid", "semantic"):
        _run_engine("txtai", lambda: semantic_fn(q, fetch_lim) if semantic_fn else _default_semantic(q, fetch_lim))
    if mode_norm in ("hybrid", "scene"):
        _run_engine("scene_bm25", lambda: scene_fn(q, fetch_lim) if scene_fn else _default_scene_bm25(q, fetch_lim, db_path, track=track))

    fused = fuse_engine_rankings(ranked, top_n=fetch_lim)
    if not fused:
        return {
            "ok": True, "query": q, "mode": mode_norm, "count": 0, "ids": [],
            "results": [], "engines_used": engines_used, "engines_unavailable": engines_unavailable,
        }

    # Fetch canonical metadata via ?mode=ro and apply optional filters
    cand_ids = [aid for aid, _, _ in fused]
    conn = _open_ro(db_path)
    try:
        placeholders = ",".join("?" for _ in cand_ids)
        rows = conn.execute(
            f"""
            SELECT asset_id, name, track, top_cat, sub_cat, score, qa_verified, preview_rel, role, art_style
            FROM assets WHERE asset_id IN ({placeholders})
            """,
            tuple(cand_ids),
        ).fetchall()
        meta = {r["asset_id"]: dict(r) for r in rows}
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for aid, rrf_sc, srcs in fused:
        m = meta.get(aid)
        if not m:
            continue
        if track and str(m.get("track") or "").upper() != track.upper():
            continue
        if category and category.lower() not in f"{m.get('top_cat', '')} {m.get('sub_cat', '')}".lower():
            continue
        if min_score is not None and int(m.get("score") or 0) < int(min_score):
            continue
        if qa_only and not bool(m.get("qa_verified")):
            continue
        results.append({
            "asset_id": aid,
            "name": m["name"],
            "track": m["track"],
            "top_cat": m["top_cat"],
            "sub_cat": m["sub_cat"],
            "score": m["score"],
            "qa_verified": bool(m["qa_verified"]),
            "preview_rel": m["preview_rel"],
            "sources": srcs,
            "rrf_score": rrf_sc,
        })
        if len(results) >= lim:
            break

    return {
        "ok": True,
        "query": q,
        "mode": mode_norm,
        "count": len(results),
        "ids": [r["asset_id"] for r in results],
        "results": results,
        "engines_used": engines_used,
        "engines_unavailable": engines_unavailable,
    }
