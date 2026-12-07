"""
Smart Scene Asset Finder (Gate 5 — BM25 + RRF + Top-20 Rerank + AI Cache)
=========================================================================
Implements SenseTree's hybrid retrieval architecture in pure Python:
  1. Arabic/English query decomposition via ai_router.HybridAIRouter (use_cache=True).
  2. BM25 scoring across knowledge.db, CMU_INDEX.json, and 04_Mixamo_Library.
  3. Reciprocal Rank Fusion (RRF) combining BM25 relevance + QA/5-of-5 quality.
  4. Top-20 Cross-Encoder Rerank via qwen3-reranker-0.6b-q8_0:latest (ai_router task="rerank").
"""

import argparse
from contextlib import closing
import json
import math
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"
CMU_INDEX = ROOT / "03_Animations_Rigging" / "01_Locomotion_Movement" / "CMU_FBX_2548_Categorized" / "CMU_INDEX.json"
MIXAMO_DIR = ROOT / "03_Animations_Rigging" / "04_Mixamo_Library"

if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core
import ai_router

ARABIC_FALLBACK_DICT = {
    "زقاق": ["alley", "street", "urban", "city", "building"],
    "ليل": ["night", "dark", "moon", "street"],
    "ليلي": ["night", "dark", "neon", "city"],
    "مطر": ["rain", "wet", "puddle", "storm", "water"],
    "ممطر": ["rain", "wet", "storm", "overcast"],
    "جندي": ["soldier", "military", "tactical", "trooper", "combat"],
    "تكتيكي": ["tactical", "military", "rifle", "combat", "stealth"],
    "غابة": ["forest", "tree", "wood", "nature", "foliage"],
    "صحراء": ["desert", "sand", "rock", "arid", "dune"],
    "خيال": ["fantasy", "medieval", "magic", "sword", "dragon"],
    "فارس": ["knight", "medieval", "armor", "sword", "combat"],
    "رعب": ["horror", "zombie", "dark", "monster", "blood"],
    "سايبر": ["cyberpunk", "scifi", "neon", "futuristic", "robot"],
    "سيارة": ["car", "vehicle", "truck", "wheel", "road"],
    "مشي": ["walk", "run", "locomotion", "idle", "turn"],
    "قتال": ["combat", "fight", "attack", "punch", "sword"],
    "خطوات": ["footstep", "walk", "step", "ground"],
}


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(t) >= 2]


def extract_search_plan(user_query: str, router: ai_router.HybridAIRouter) -> dict:
    """Decompose Arabic/English scene query into English keywords per track (cached)."""
    prompt = (
        "You are a game asset search query expander for 3D Characters, Props, 4K HDRI, PBR Textures, Audio, and Animations.\n"
        "Analyze the scene description and return ONLY JSON with 3 to 6 English search keywords per category:\n"
        '{"characters":["kw1","kw2"],"props_env":["kw1","kw2"],"animations":["kw1","kw2"],'
        '"hdri":["kw1","kw2"],"pbr":["kw1","kw2"],"audio":["kw1","kw2"]}\n\n'
        f"Scene: {user_query}"
    )
    res = router.route_and_call(
        task="arabic_enrich",
        prompt=prompt,
        json_mode=True,
        use_cache=True,
        timeout_sec=35,
    )
    if res.get("ok") and isinstance(res.get("parsed_json"), dict):
        plan = res["parsed_json"]
        if any(plan.get(k) for k in ("characters", "props_env", "animations", "hdri", "pbr", "audio")):
            return plan

    # Deterministic Arabic+English fallback
    expanded: list[str] = tokenize(user_query)
    for ar_word, en_list in ARABIC_FALLBACK_DICT.items():
        if ar_word in user_query:
            expanded.extend(en_list)
    if not expanded:
        expanded = ["character", "prop", "environment", "sky", "walk", "ambient"]
    dedup = list(dict.fromkeys(expanded))[:8]
    return {
        "characters": dedup,
        "props_env": dedup,
        "animations": dedup + ["walk", "idle", "run"],
        "hdri": dedup + ["hdri", "sky", "4k"],
        "pbr": dedup + ["ground", "wall", "surface"],
        "audio": dedup + ["ambient", "sfx"],
    }


def bm25_score_docs(docs: list[dict], keywords: list[str], k1: float = 1.5, b: float = 0.75) -> list[tuple[float, dict]]:
    """Pure Python BM25 scoring over candidate documents."""
    q_tokens = tokenize(" ".join(str(k) for k in keywords))
    if not docs or not q_tokens:
        return [(0.0, d) for d in docs]

    doc_tokens = [tokenize(d["_hay"]) for d in docs]
    n_docs = len(docs)
    avgdl = sum(len(dt) for dt in doc_tokens) / max(n_docs, 1)

    df: Counter[str] = Counter()
    for dt in doc_tokens:
        for t in set(dt):
            df[t] += 1

    scored: list[tuple[float, dict]] = []
    for doc, dt in zip(docs, doc_tokens):
        dl = len(dt)
        tf = Counter(dt)
        score = 0.0
        for qt in q_tokens:
            if qt not in tf:
                continue
            idf = math.log((n_docs - df[qt] + 0.5) / (df[qt] + 0.5) + 1.0)
            freq = tf[qt]
            denom = freq + k1 * (1.0 - b + b * (dl / max(avgdl, 1.0)))
            score += idf * ((freq * (k1 + 1.0)) / max(denom, 1e-6))
        scored.append((score, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


def rrf_fuse(bm25_ranked: list[dict], quality_ranked: list[dict], k: int = 60, top_n: int = 20) -> list[dict]:
    """Reciprocal Rank Fusion (SenseTree pattern) combining BM25 rank + quality rank."""
    scores: dict[str, float] = {}
    by_key: dict[str, dict] = {}
    for rank, doc in enumerate(bm25_ranked, 1):
        key = doc.get("path", str(rank))
        by_key[key] = doc
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)
    for rank, doc in enumerate(quality_ranked, 1):
        key = doc.get("path", str(rank))
        by_key[key] = doc
        scores[key] = scores.get(key, 0.0) + 0.5 / (k + rank)
    ordered = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    return [by_key[key] for key, _ in ordered[:top_n]]


def rerank_candidates(query: str, candidates: list[dict], top_k: int, router: ai_router.HybridAIRouter) -> list[dict]:
    """Top-20 Cross-Encoder Rerank using fast local reranker via ai_router (cached)."""
    if not candidates:
        return []
    top20 = candidates[:20]
    if len(top20) <= top_k:
        return top20
    # Avoid slow cloud round-trips for rerank when local rerank model is unavailable
    rerank_model = ai_router.LOCAL_TASK_MODELS.get("rerank", "")
    if rerank_model not in ai_router.get_local_registered_models():
        return top20[:top_k]

    items = []
    for i, c in enumerate(top20):
        name = c.get("name") or c.get("description") or Path(c.get("path", "")).name
        summary = c.get("summary") or c.get("description", "")
        items.append(f"{i}: {name} - {str(summary)[:100]}")

    prompt = (
        "Rank the following candidate game assets by relevance to the user query. "
        'Return ONLY JSON object: {"indices": [most_relevant_idx, ...]}.\n\n'
        f"Query: {query}\n\n"
        "Candidates:\n" + "\n".join(items)
    )
    res = router.route_and_call(task="rerank", prompt=prompt, json_mode=True, use_cache=True, timeout_sec=25)
    parsed = res.get("parsed_json")
    indices = None
    if isinstance(parsed, dict):
        indices = parsed.get("indices") or parsed.get("value")
    elif isinstance(parsed, list):
        indices = parsed

    if isinstance(indices, list):
        reranked = []
        seen_idx: set[int] = set()
        for idx in indices:
            if isinstance(idx, int) and 0 <= idx < len(top20) and idx not in seen_idx:
                seen_idx.add(idx)
                reranked.append(top20[idx])
        for i, c in enumerate(top20):
            if i not in seen_idx:
                reranked.append(c)
        return reranked[:top_k]

    return top20[:top_k]


def search_db_hybrid(cur, track_filter: str, keywords: list[str], extra_where: str = "", broad_fallback: bool = False) -> list[dict]:
    sql = (
        "SELECT name, path, score, qa_verified, size_mb, formats_json, arabic_summary, themes_json, sub_cat "
        f"FROM assets WHERE track = ? {extra_where}"
    )
    rows = cur.execute(sql, (track_filter,)).fetchall()
    docs = []
    for r in rows:
        hay = " ".join(str(x or "") for x in (r[0], r[1], r[6], r[7], r[8]))
        docs.append({
            "name": r[0],
            "path": str(ROOT / r[1]) if not Path(r[1]).is_absolute() else r[1],
            "score": r[2] or 0,
            "qa_verified": bool(r[3]),
            "size_mb": r[4],
            "summary": r[6] or "",
            "_hay": hay,
        })
    if not docs:
        return []

    bm25_all = bm25_score_docs(docs, keywords)
    bm25_hits = [d for sc, d in bm25_all if sc > 0]
    if not bm25_hits and broad_fallback:
        bm25_hits = [d for _, d in bm25_all]

    quality_ranked = sorted(bm25_hits, key=lambda d: (d["qa_verified"], d["score"]), reverse=True)
    fused = rrf_fuse(bm25_hits[:40], quality_ranked[:40], top_n=20)
    for d in fused:
        d.pop("_hay", None)
    return fused


def search_cmu_and_mixamo(keywords: list[str], top_n: int = 20) -> list[dict]:
    docs = []
    if CMU_INDEX.exists():
        data = json.loads(CMU_INDEX.read_text(encoding="utf-8"))
        for item in data:
            hay = f"{item.get('new_file', '')} {item.get('description', '')} {item.get('category', '')}"
            docs.append({
                "source": "CMU_FBX",
                "description": item.get("description", ""),
                "path": str(CMU_INDEX.parent / item["new_file"]),
                "qa_verified": True,
                "score": 4,
                "_hay": hay,
            })
    if MIXAMO_DIR.exists():
        for fbx in MIXAMO_DIR.rglob("*.fbx"):
            docs.append({
                "source": "MIXAMO",
                "description": fbx.stem,
                "path": str(fbx),
                "qa_verified": True,
                "score": 5,
                "_hay": fbx.stem.replace("_", " "),
            })
    if not docs:
        return []

    bm25_all = bm25_score_docs(docs, keywords)
    hits = [d for sc, d in bm25_all if sc > 0][:top_n]
    if not hits:
        hits = [d for _, d in bm25_all[:top_n]]
    for d in hits:
        d.pop("_hay", None)
        d.pop("qa_verified", None)
        d.pop("score", None)
    return hits


def find_scene_bundle(user_query: str) -> dict:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    t0 = time.perf_counter()
    router = ai_router.HybridAIRouter()
    plan = extract_search_plan(user_query, router)

    with closing(studio_core.get_db_connection(DB_PATH)) as con:
        cur = con.cursor()
        chars_cands = search_db_hybrid(cur, "3D_CHARACTER", plan.get("characters", []), broad_fallback=True)
        props_cands = search_db_hybrid(cur, "3D_ASSET", plan.get("props_env", []), broad_fallback=True)
        hdri_cands = search_db_hybrid(cur, "PBR_TEXTURE", plan.get("hdri", []), extra_where="AND sub_cat LIKE '%HDRI%'", broad_fallback=True)
        pbr_cands = search_db_hybrid(cur, "PBR_TEXTURE", plan.get("pbr", []), extra_where="AND sub_cat NOT LIKE '%HDRI%'", broad_fallback=True)
        audio_cands = search_db_hybrid(cur, "AUDIO", plan.get("audio", []), broad_fallback=True)
        anim_cands = search_cmu_and_mixamo(plan.get("animations", []), top_n=20)

    bundle = {
        "query": user_query,
        "latency_sec": round(time.perf_counter() - t0, 3),
        "expanded_keywords": plan,
        "characters": rerank_candidates(user_query, chars_cands, top_k=5, router=router),
        "props_and_env": rerank_candidates(user_query, props_cands, top_k=5, router=router),
        "hdri_skies": rerank_candidates(user_query, hdri_cands, top_k=4, router=router),
        "pbr_materials": rerank_candidates(user_query, pbr_cands, top_k=5, router=router),
        "audio": rerank_candidates(user_query, audio_cands, top_k=5, router=router),
        "animations_cmu_mixamo": rerank_candidates(user_query, anim_cands, top_k=8, router=router),
    }
    bundle["latency_sec"] = round(time.perf_counter() - t0, 3)

    studio_core.record_audit_event(
        "smart_scene_finder",
        started_at,
        "OK",
        reason=f"chars={len(bundle['characters'])}, props={len(bundle['props_and_env'])}, hdri={len(bundle['hdri_skies'])}, anims={len(bundle['animations_cmu_mixamo'])}",
        changed=False,
        details={"query": user_query, "latency_sec": bundle["latency_sec"]},
    )
    return bundle


def main():
    parser = argparse.ArgumentParser(description="Smart Scene Asset Finder (Gate 5 — BM25 + RRF + Top-20 Rerank)")
    parser.add_argument("query", type=str, help="Arabic or English description of the game scene")
    parser.add_argument("--out", type=str, default="", help="Optional JSON output file")
    args = parser.parse_args()

    bundle = find_scene_bundle(args.query)
    if args.out:
        Path(args.out).write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(bundle, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
