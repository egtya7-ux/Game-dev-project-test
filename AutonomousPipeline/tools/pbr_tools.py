"""Typed PBR library lookup, 3D batch queue, and subagent memory tools for SDK agents."""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
import struct
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
MEMORY_DIR = PROJECT_ROOT.parent / "docs" / "memory" / "subagents"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _load_cfg() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _db_path() -> Path:
    return Path(_load_cfg()["paths"]["knowledge_db"])


def _png_dimensions(path: Path) -> tuple[int, int]:
    """Read PNG width/height directly from header without external dependencies."""
    data = path.read_bytes()
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    return 0, 0


def _classify_texture_files(
    folder: Path,
    allow_generic_diffuse: bool = False,
    filename_prefix: str = "",
) -> dict[str, list[str]]:
    """Classify image files in an asset/PBR folder into exact PBR channel roles."""
    channels: dict[str, list[str]] = {
        "diffuse": [],
        "normal": [],
        "roughness": [],
        "gloss": [],
        "metallic": [],
        "ao": [],
        "emission": [],
        "alpha": [],
    }
    if not folder.exists() or not folder.is_dir():
        return channels
    img_exts = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".webp", ".exr"}
    ignore_tokens = (
        "uv", "wire", "preview", "thumb", "render", "screenshot", "promo",
        "banner", "cover", "cloudy", "sky", "backdrop", "logo", "turntable",
    )
    pref_low = filename_prefix.lower().strip()
    candidates: list[Path] = []
    for p in folder.rglob("*"):
        if p.is_file() and p.suffix.lower() in img_exts:
            if pref_low and pref_low not in p.stem.lower():
                continue
            if len(candidates) >= 120:
                break
            candidates.append(p)
    unclassified: list[Path] = []
    for p in sorted(candidates):
        stem = p.stem.lower()
        if any(tok in stem for tok in ignore_tokens):
            continue
        if any(k in stem for k in ("norm", "nrm", "_nor", "bump")):
            channels["normal"].append(str(p))
        elif any(k in stem for k in ("rough", "rgh")):
            channels["roughness"].append(str(p))
        elif any(k in stem for k in ("gloss", "gls")):
            channels["gloss"].append(str(p))
        elif any(k in stem for k in ("metal", "met_", "_met", "spec")):
            channels["metallic"].append(str(p))
        elif any(k in stem for k in ("_ao", "ao_", "ambient", "occlusion")):
            channels["ao"].append(str(p))
        elif any(k in stem for k in ("emit", "emissive", "glow")):
            channels["emission"].append(str(p))
        elif any(k in stem for k in ("alpha", "opacity", "opac", "transp", "_mask")):
            channels["alpha"].append(str(p))
        elif any(k in stem for k in ("diff", "albedo", "basecolor", "base_color", "color", "_col", "_d", "_bc")):
            channels["diffuse"].append(str(p))
        else:
            unclassified.append(p)
    if allow_generic_diffuse and not channels["diffuse"] and unclassified:
        unclassified.sort(key=lambda x: -x.stat().st_size)
        channels["diffuse"].append(str(unclassified[0]))
    return channels


def _infer_procedural_preset(asset_name: str) -> str:
    low = asset_name.lower()
    if any(k in low for k in ("gold", "brass", "bullet", "coin", "crown", "trophy")):
        return "gold_brass"
    if any(k in low for k in ("glass", "crystal", "bottle", "potion", "gem", "diamond")):
        return "glass_crystal"
    if any(k in low for k in ("chrome", "silver", "katana", "mirror")):
        return "polished_metal"
    return ""


def _infer_semantic_pbr_queries(asset_name: str) -> list[str]:
    low = asset_name.lower()
    if any(k in low for k in ("gold", "brass", "bullet", "coin", "crown", "treasure", "trophy")):
        return ["gold", "metal", "wood"]
    if any(k in low for k in ("axe", "sword", "dagger", "weapon", "blade", "gun", "rifle", "hammer", "shield", "armor")):
        return ["metal", "wood", "leather"]
    if any(k in low for k in ("rock", "stone", "wall", "castle", "house", "building", "brick", "ruin", "column", "statue")):
        return ["stone", "concrete", "wood"]
    if any(k in low for k in ("car", "truck", "tank", "ship", "mech", "robot", "substation", "sci", "cyber", "industrial")):
        return ["metal", "iron", "asphalt"]
    if any(k in low for k in ("tree", "wood", "barrel", "crate", "chest", "chair", "table", "door", "fence", "bridge")):
        return ["wood", "metal"]
    if any(k in low for k in ("char", "knight", "warrior", "soldier", "hero", "monster", "creature")):
        return ["leather", "fabric", "metal"]
    return ["metal", "stone", "wood"]


def _pick_studio_hdri(assets_root: Path) -> str:
    hdri_root = assets_root / "05_Textures_Materials" / "02_HDRI_Skies"
    if not hdri_root.exists():
        return ""
    preferred = [
        hdri_root / "PolyHaven_4K_HDRI_Pack" / "abandoned_hall_01_4k.exr",
        hdri_root / "PolyHaven_4K_HDRI_Pack" / "abandoned_garage_4k.exr",
        hdri_root / "DaySkyHDRI063B_8K" / "DaySkyHDRI063B_8K_HDR.exr",
    ]
    for p in preferred:
        if p.is_file():
            return str(p)
    for p in hdri_root.rglob("*"):
        if p.is_file() and p.suffix.lower() in (".exr", ".hdr"):
            return str(p)
    return ""


def _get_asset_db_context(asset_path: str, asset_name: str) -> dict[str, Any]:
    """Fetch rich semantic context for an asset from knowledge.db (category, style, role, themes, summary)."""
    db = _db_path()
    if not db.exists():
        return {"name": asset_name}
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            """
            SELECT name, top_cat, sub_cat, track, art_style, role, themes_json, arabic_summary, tech_desc
            FROM assets
            WHERE path = ? OR name = ?
            LIMIT 1
            """,
            (asset_path, asset_name),
        ).fetchone()
        return dict(row) if row else {"name": asset_name}
    finally:
        conn.close()


def _get_curated_pbr_catalog(limit: int = 26) -> list[dict[str, Any]]:
    """Load a balanced, high-quality catalog of local PBR packs across all material families."""
    db = _db_path()
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT asset_id, name, sub_cat, path
            FROM assets
            WHERE top_cat = '05_Textures_Materials'
              AND sub_cat LIKE '01_PBR_Surfaces%'
              AND sub_cat NOT LIKE '%AI_Generated_PBR_Pack%'
            ORDER BY
              CASE
                WHEN name LIKE '%Metal 0%' OR name LIKE '%Gold %' THEN 0
                WHEN name LIKE '%rust%' THEN 3
                ELSE 1
              END,
              score DESC, max_tex_res DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        catalog: list[dict[str, Any]] = []
        for r in rows:
            p = Path(r["path"])
            if not p.exists():
                continue
            pref = ""
            if p.is_file():
                # Strip channel suffix from file stem so sibling maps in a shared pack folder match ONLY this material
                st = p.stem.lower()
                for suf in ("_albedo", "_basecolor", "_diffuse", "_diff", "_color", "_normal", "_roughness", "_metallic"):
                    if st.endswith(suf):
                        st = st[: -len(suf)]
                        break
                pref = st
            ch = _classify_texture_files(p if p.is_dir() else p.parent, allow_generic_diffuse=True, filename_prefix=pref)
            if ch["diffuse"]:
                catalog.append({
                    "name": r["name"],
                    "sub_cat": r["sub_cat"],
                    "diffuse": ch["diffuse"][0],
                    "normal": ch["normal"][0] if ch["normal"] else "",
                    "roughness": ch["roughness"][0] if ch["roughness"] else "",
                    "metallic": ch["metallic"][0] if ch["metallic"] else "",
                })
        return catalog
    finally:
        conn.close()


def _select_smart_pbr_with_llm(asset_ctx: dict[str, Any], catalog: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Use local LLM Art Director (ministral-8b-16k) to choose logically matched PBR packs from full asset context."""
    if not catalog:
        return None
    cfg = _load_cfg()
    models_cfg = cfg.get("models") or {}
    model = str(models_cfg.get("supervisor_model", "ministral-8b-16k:latest") or "").strip()
    configured_provider = str(models_cfg.get("supervisor_provider") or "").strip().lower()
    if "::" in model:
        model_provider, configured_model_id = model.split("::", 1)
        model_provider = model_provider.strip().lower()
        if configured_provider and configured_provider != model_provider:
            return None
        configured_provider = model_provider
        # This planner currently calls Ollama's native /api/generate endpoint.
        # A provider-qualified LocalAI/other reference must not be sent to Ollama
        # as a model name; fall back to deterministic catalogue matching instead.
        if model_provider != "ollama" or not configured_model_id.strip():
            return None
        model = configured_model_id.strip()
    elif configured_provider and configured_provider != "ollama":
        return None
    if not model:
        return None
    cat_lines = "\n".join(f"{i}: {c['name']} ({c['sub_cat']})" for i, c in enumerate(catalog))
    prompt = (
        "You are a Senior 3D Game Art Director assigning realistic PBR materials to an untextured 3D model.\n"
        f"Asset Context: {json.dumps(asset_ctx, ensure_ascii=False)}\n"
        f"Available Local PBR Catalog:\n{cat_lines}\n\n"
        "Rules:\n"
        "- Understand what the object is in the real/game world from its category, role, style, and description — NOT just keywords.\n"
        "- Modern guns/weapons/tactical helmets -> choose gunmetal, tactical carbon armor, military fabric, or clean metal — NEVER rusty orange iron unless it is explicitly described as rusted/ancient/abandoned.\n"
        "- Organic/creatures/animals/characters -> choose leather, fabric, skin, or fur-like cloth — NEVER industrial metal or stone.\n"
        "- Pure gold/brass/glass/crystal objects -> set procedural_preset to 'gold_brass', 'glass_crystal', or 'polished_metal'; otherwise ''.\n"
        "Reply ONLY as JSON: {\"primary_index\": <int>, \"secondary_index\": <int>, \"procedural_preset\": \"\", \"reason\": \"short reason\"}."
    )
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1, "num_predict": 140},
    }).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        parsed = json.loads(str(body.get("response", "{}")).strip())
        pi = int(parsed.get("primary_index", 0))
        si = int(parsed.get("secondary_index", pi))
        if not (0 <= pi < len(catalog)):
            return None
        if not (0 <= si < len(catalog)):
            si = pi
        preset = str(parsed.get("procedural_preset", "")).strip()
        if preset not in ("", "gold_brass", "glass_crystal", "polished_metal"):
            preset = ""
        return {
            "primary": catalog[pi],
            "secondary": catalog[si],
            "procedural_preset": preset,
            "reason": str(parsed.get("reason", ""))[:200],
        }
    except Exception:
        return None


def inspect_asset_and_plan_materials(asset_path: str, asset_name: str) -> dict[str, Any]:
    """Inspect a 3D asset folder, locate its primary model, classify original textures,
    and if missing textures, use AI Art Director + local PBR catalog + studio HDRI."""
    cfg = _load_cfg()
    assets_root = Path(cfg["paths"]["assets_root"])
    p = Path(asset_path)
    folder = p.parent if p.is_file() else p

    model_file = str(p) if p.is_file() else ""
    if not model_file and folder.is_dir():
        priority = {".blend": 0, ".glb": 1, ".gltf": 2, ".fbx": 3, ".obj": 4}
        models = [
            f for f in folder.rglob("*")
            if f.is_file()
            and f.suffix.lower() in priority
            and not f.stem.lower().endswith(("_textured", "_game_ready"))
        ]
        if models:
            models.sort(key=lambda f: (priority[f.suffix.lower()], -f.stat().st_size))
            model_file = str(models[0])

    own_channels = _classify_texture_files(folder)
    has_own_diffuse = len(own_channels["diffuse"]) > 0
    strategy = "ORIGINAL_TEXTURES" if has_own_diffuse else "LOCAL_PBR_LIBRARY_OR_PROCEDURAL"

    recommended_pbr_packs: list[dict[str, Any]] = []
    procedural_preset = ""
    selection_reason = ""
    if not has_own_diffuse:
        asset_ctx = _get_asset_db_context(asset_path, asset_name)
        catalog = _get_curated_pbr_catalog(limit=26)
        llm_choice = _select_smart_pbr_with_llm(asset_ctx, catalog)
        if llm_choice:
            procedural_preset = llm_choice["procedural_preset"]
            selection_reason = llm_choice["reason"]
            for role_hint, pk in [("primary", llm_choice["primary"]), ("secondary", llm_choice["secondary"])]:
                recommended_pbr_packs.append({
                    "role_hint": role_hint,
                    "pack_name": pk["name"],
                    "diffuse": pk["diffuse"],
                    "normal": pk["normal"],
                    "roughness": pk["roughness"],
                    "metallic": pk["metallic"],
                })
        else:
            procedural_preset = _infer_procedural_preset(asset_name)
            for q in _infer_semantic_pbr_queries(asset_name):
                found = find_matching_pbr_materials(q, limit=2)
                for m in found.get("matches", []):
                    pack_path = Path(m["path"])
                    pack_ch = _classify_texture_files(pack_path if pack_path.is_dir() else pack_path.parent, allow_generic_diffuse=True)
                    if pack_ch["diffuse"]:
                        recommended_pbr_packs.append({
                            "role_hint": q,
                            "pack_name": m["name"],
                            "diffuse": pack_ch["diffuse"][0],
                            "normal": pack_ch["normal"][0] if pack_ch["normal"] else "",
                            "roughness": pack_ch["roughness"][0] if pack_ch["roughness"] else "",
                            "metallic": pack_ch["metallic"][0] if pack_ch["metallic"] else "",
                        })
                        break

    return {
        "ok": bool(model_file),
        "asset_name": asset_name,
        "model_file": model_file,
        "folder": str(folder),
        "strategy": strategy,
        "procedural_preset": procedural_preset,
        "selection_reason": selection_reason,
        "own_textures": own_channels,
        "recommended_pbr_packs": recommended_pbr_packs,
        "studio_hdri": _pick_studio_hdri(assets_root),
        "rules": {
            "color_space_albedo": "sRGB",
            "color_space_data_maps": "Non-Color (Normal, Roughness, Gloss, Metallic, AO)",
            "gloss_handling": "If gloss map is used instead of roughness, invert it before Roughness input.",
            "emission_handling": "If emission map is present, connect to Emission Color (sRGB) with Emission Strength=2.0.",
        },
    }


def find_matching_pbr_materials(query: str, limit: int = 5) -> dict[str, Any]:
    """Search the local 659 PBR texture packs in knowledge.db by material keyword or theme."""
    db = _db_path()
    if not db.exists():
        return {"count": 0, "matches": [], "error": "knowledge.db not found"}

    bounded_limit = max(1, min(int(limit), 20))
    term = f"%{query.strip()}%"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT asset_id, name, path, pbr_channels_json, themes_json, art_style
            FROM assets
            WHERE track = 'PBR_TEXTURE'
              AND (name LIKE ? OR path LIKE ? OR COALESCE(themes_json, '') LIKE ? OR COALESCE(arabic_summary, '') LIKE ?)
            ORDER BY score DESC, max_tex_res DESC
            LIMIT ?
            """,
            (term, term, term, term, bounded_limit),
        ).fetchall()
        matches = [
            {
                "asset_id": r["asset_id"],
                "name": r["name"],
                "path": r["path"],
                "pbr_channels": r["pbr_channels_json"],
                "art_style": r["art_style"],
            }
            for r in rows
        ]
        return {"query": query, "count": len(matches), "matches": matches}
    finally:
        conn.close()


def get_next_relink_or_qa_batch(limit: int = 5) -> dict[str, Any]:
    """Return the next prioritized 3D assets needing relinking, UV/mesh repair, or Visual QA."""
    db = _db_path()
    if not db.exists():
        return {"count": 0, "items": [], "error": "knowledge.db not found"}

    bounded_limit = max(1, min(int(limit), 25))
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT asset_id, name, track, path, score, relink_status, vision_qa_status, user_flagged
            FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND COALESCE(manual_user_locked, 0) = 0
              AND (
                relink_status = 'RELINK_FAILED'
                OR COALESCE(user_flagged, 0) = 1
                OR vision_qa_status LIKE 'REJECT:%'
                OR vision_qa_status = 'NEEDS_REAL_PREVIEW'
              )
            ORDER BY
              CASE WHEN relink_status = 'RELINK_FAILED' THEN 0 ELSE 1 END,
              COALESCE(user_flagged, 0) DESC,
              score ASC
            LIMIT ?
            """,
            (bounded_limit,),
        ).fetchall()
        items = [dict(r) for r in rows]
        return {"count": len(items), "items": items}
    finally:
        conn.close()


def record_subagent_memory(subagent_name: str, summary: str, status: str = "OK") -> dict[str, str]:
    """Append a verified timestamped run record to docs/memory/subagents/<subagent_name>.md."""
    safe_name = "".join(ch for ch in subagent_name if ch.isalnum() or ch in ("_", "-"))
    if not safe_name:
        return {"logged": "false", "error": "invalid subagent_name"}
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    target = MEMORY_DIR / f"{safe_name}.md"
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    entry = f"\n- `[{ts}]` **{status}** — {summary}\n"
    with open(target, "a", encoding="utf-8") as f:
        f.write(entry)
    return {"logged": "true", "path": str(target), "timestamp": ts}


def _resolve_vision_model_route(team_3d_settings: dict[str, Any]) -> dict[str, str]:
    """Resolve the independent Vision QA model to one exact local provider."""
    configured_model = str(
        team_3d_settings.get("vision_qa_model", "qwen35-08b-vision:latest") or ""
    ).strip()
    configured_provider = str(team_3d_settings.get("vision_qa_provider", "") or "").strip().lower()

    if "::" in configured_model:
        embedded_provider, model_id = configured_model.split("::", 1)
        embedded_provider = embedded_provider.strip().lower()
        if configured_provider and configured_provider != embedded_provider:
            raise ValueError(
                "VISION_PROVIDER_CONFLICT: vision_qa_provider conflicts with vision_qa_model prefix."
            )
        provider = embedded_provider
    else:
        provider = configured_provider or "ollama"
        model_id = configured_model

    if provider not in {"localai", "ollama"}:
        raise ValueError(f"VISION_PROVIDER_UNSUPPORTED: {provider or '(empty)'}")
    if not model_id.strip():
        raise ValueError("VISION_MODEL_EMPTY")

    return {
        "provider": provider,
        "model_id": model_id.strip(),
        "qualified_model": f"{provider}::{model_id.strip()}",
    }


def _assert_vision_model_capable(
    provider: str,
    model_id: str,
    opener: Any = None,
) -> None:
    """Fail closed unless the selected provider explicitly reports image input support."""
    open_url = opener or urllib.request.urlopen
    if provider == "ollama":
        request = urllib.request.Request(
            "http://127.0.0.1:11434/api/show",
            data=json.dumps({"model": model_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with open_url(request, timeout=10) as response:
            metadata = json.loads(response.read().decode("utf-8", errors="replace"))
        capabilities = metadata.get("capabilities", [])
        if not isinstance(capabilities, list) or "vision" not in capabilities:
            raise ValueError(f"VISION_CAPABILITY_MISSING: Ollama model '{model_id}' does not declare vision.")
        return

    if provider == "localai":
        request = urllib.request.Request(
            "http://127.0.0.1:8080/v1/models/capabilities",
            headers={"Accept": "application/json"},
            method="GET",
        )
        with open_url(request, timeout=10) as response:
            catalogue = json.loads(response.read().decode("utf-8", errors="replace"))
        entries = catalogue.get("data", []) if isinstance(catalogue, dict) else []
        selected = next(
            (item for item in entries if str(item.get("id", "")) == model_id),
            None,
        )
        if not selected:
            raise ValueError(f"VISION_MODEL_NOT_FOUND: LocalAI model '{model_id}' is not in its live catalogue.")
        capabilities = selected.get("capabilities", [])
        modalities = selected.get("input_modalities", [])
        if not (
            isinstance(capabilities, list) and "vision" in capabilities
            or isinstance(modalities, list) and "image" in modalities
        ):
            raise ValueError(f"VISION_CAPABILITY_MISSING: LocalAI model '{model_id}' does not declare image input.")
        return

    raise ValueError(f"VISION_PROVIDER_UNSUPPORTED: {provider}")


def _build_vision_chat_payload(
    qualified_model: str,
    prompt: str,
    image_base64: str,
) -> dict[str, Any]:
    """Build an OpenAI-compatible multimodal request for the Hybrid Gateway."""
    return {
        "model": qualified_model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_base64}"},
                    },
                ],
            }
        ],
        "temperature": 0.1,
        "max_tokens": 160,
        "response_format": {"type": "json_object"},
        "stream": False,
    }


def _extract_vision_response_text(body: dict[str, Any]) -> str:
    choices = body.get("choices", [])
    if not isinstance(choices, list) or not choices:
        raise ValueError("VISION_EMPTY_RESPONSE: Gateway returned no completion choices.")
    message = choices[0].get("message", {})
    content = message.get("content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") in {"text", "output_text"}
        ).strip()
    raise ValueError("VISION_INVALID_RESPONSE: completion content has an unsupported shape.")


def _parse_vision_verdict(raw: str) -> tuple[str, str]:
    """Accept only an explicit PASS/REJECT verdict; malformed output fails closed."""
    try:
        first = raw.find("{")
        last = raw.rfind("}")
        if first < 0 or last <= first:
            raise ValueError("missing JSON object")
        parsed = json.loads(raw[first : last + 1])
        verdict = str(parsed.get("verdict", "")).strip().upper()
        if verdict not in {"PASS", "REJECT"}:
            raise ValueError("missing explicit PASS/REJECT verdict")
        reason = str(parsed.get("reason", "") or raw)[:240]
        return verdict, reason
    except Exception as exc:
        return "REJECT", f"INVALID_VISION_QA_RESPONSE:{exc}"


def inspect_render_with_vision_model(image_path: str, asset_name: str) -> dict[str, Any]:
    """Inspect a rendered preview through the provider-pinned, GPU-lock-aware Gateway."""
    p = Path(image_path)
    if not p.is_file():
        return {"ok": False, "verdict": "REJECT", "reason": f"IMAGE_NOT_FOUND:{image_path}"}
    size_kb = round(p.stat().st_size / 1024, 1)
    w, h = _png_dimensions(p)
    if size_kb < 8.0 or (w > 0 and (w < 640 or h < 480)):
        return {
            "ok": False,
            "verdict": "REJECT",
            "reason": f"LOW_RES_OR_EMPTY({w}x{h}, {size_kb}KB)",
            "width": w,
            "height": h,
            "size_kb": size_kb,
        }

    vision_model = ""
    try:
        cfg = _load_cfg()
        route = _resolve_vision_model_route(cfg.get("team_3d_settings", {}))
        vision_model = route["qualified_model"]
        _assert_vision_model_capable(route["provider"], route["model_id"])

        prompt = (
            f"You are a strict 3D Game Asset Visual QA Lead inspecting '{asset_name}'. "
            "Check: (1) model is clearly framed and fills most of the view (not tiny/distant), "
            "(2) real PBR materials/textures are visible (not flat untextured grey/white clay or purple normal map), "
            "(3) lighting is crisp without blown-out white-wash or pitch-black shadows. "
            "Reply ONLY as compact JSON: {\"verdict\":\"PASS\" or \"REJECT\", \"reason\":\"short factual reason\"}."
        )
        payload = json.dumps(
            _build_vision_chat_payload(
                vision_model,
                prompt,
                base64.b64encode(p.read_bytes()).decode("ascii"),
            )
        ).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:8788/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as response:
            body = json.loads(response.read().decode("utf-8", errors="replace"))
        raw = _extract_vision_response_text(body)
        verdict, reason = _parse_vision_verdict(raw)
        return {
            "ok": verdict in {"PASS", "REJECT"} and not reason.startswith("INVALID_VISION_QA_RESPONSE:"),
            "verdict": verdict,
            "reason": reason,
            "width": w,
            "height": h,
            "size_kb": size_kb,
            "model": vision_model,
            "provider": route["provider"],
        }
    except Exception as exc:
        return {
            "ok": False,
            "verdict": "REJECT",
            "reason": f"VISION_API_ERROR:{exc}",
            "width": w,
            "height": h,
            "size_kb": size_kb,
            "model": vision_model or None,
        }

def commit_3d_asset_result(
    asset_id: str,
    preview_path: str,
    vision_verdict: str,
    notes: str = "",
    rebuild_gallery: bool = True,
) -> dict[str, Any]:
    """Commit a fresh, uniquely named preview only if the asset is still unlocked.

    The new preview is staged at a unique path first. An IMMEDIATE transaction
    rechecks the manual lock, updates the DB pointer, and commits. Only after
    that commit may the old thumbnail be deleted. A locked/missing asset never
    overwrites its existing thumbnail.
    """
    cfg = _load_cfg()
    assets_root = Path(cfg["paths"]["assets_root"])
    thumbs_dir = assets_root / "_Thumbnails"
    pipe_dir = Path(cfg["paths"]["pipeline_dir"])
    db = Path(cfg["paths"]["knowledge_db"])

    src = Path(preview_path)
    if not src.is_file():
        return {"ok": False, "error": f"PREVIEW_NOT_FOUND:{preview_path}"}
    size_kb = round(src.stat().st_size / 1024, 1)
    w, h = _png_dimensions(src)
    if size_kb < 8.0 or (w > 0 and (w < 640 or h < 480)):
        return {"ok": False, "error": f"INVALID_PREVIEW({w}x{h}, {size_kb}KB)"}

    safe_id = "".join(ch for ch in asset_id[:12] if ch.isalnum() or ch in ("_", "-"))
    if not safe_id:
        return {"ok": False, "error": "INVALID_ASSET_ID"}

    thumbs_dir.mkdir(parents=True, exist_ok=True)
    dst = thumbs_dir / f"bw_{safe_id}_{uuid.uuid4().hex[:12]}.png"
    preview_rel = f"_Thumbnails/{dst.name}"
    try:
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        if not dst.is_file() or dst.stat().st_size < 8000:
            raise OSError("Staged preview is missing or incomplete.")
    except Exception as exc:
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": False, "error": f"PREVIEW_STAGE_FAILED:{type(exc).__name__}:{exc}"}

    verdict_up = vision_verdict.strip().upper()
    is_pass = verdict_up == "PASS"

    import sys as _sys

    if str(pipe_dir) not in _sys.path:
        _sys.path.insert(0, str(pipe_dir))
    import studio_core  # approved write connection (WAL + busy_timeout)

    old_preview_rel = ""
    cursor_rowcount = 0
    try:
        conn = studio_core.get_db_connection(db)
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                """
                SELECT preview_rel, COALESCE(manual_user_locked, 0)
                FROM assets
                WHERE asset_id = ?
                """,
                (asset_id,),
            ).fetchone()
            if existing is None:
                conn.rollback()
                dst.unlink(missing_ok=True)
                return {"ok": False, "error": "ASSET_NOT_FOUND"}
            if int(existing[1] or 0) == 1:
                conn.rollback()
                dst.unlink(missing_ok=True)
                return {"ok": False, "error": "ASSET_MANUALLY_LOCKED"}

            old_preview_rel = str(existing[0] or "")
            if is_pass:
                cursor = conn.execute(
                    """
                    UPDATE assets
                    SET preview_rel = ?,
                        has_preview = 1,
                        relink_status = 'RELINKED_PASS',
                        vision_qa_status = 'PASS',
                        qa_verified = 1,
                        score = 5,
                        user_flagged = 0
                    WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                    """,
                    (preview_rel, asset_id),
                )
            else:
                cursor = conn.execute(
                    """
                    UPDATE assets
                    SET preview_rel = ?,
                        has_preview = 1,
                        relink_status = 'RELINK_FAILED',
                        vision_qa_status = ?
                    WHERE asset_id = ? AND COALESCE(manual_user_locked, 0) = 0
                    """,
                    (preview_rel, f"REJECT:{notes[:120] or 'VISUAL_QA_FAILED'}", asset_id),
                )
            cursor_rowcount = int(cursor.rowcount)
            if cursor_rowcount != 1:
                conn.rollback()
                dst.unlink(missing_ok=True)
                return {"ok": False, "error": "ASSET_LOCKED_OR_MISSING"}
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except Exception:
        try:
            dst.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    # The DB now points to the new immutable name. Only now may the old
    # thumbnail be removed, and only when it resolves directly inside _Thumbnails.
    superseded_preview_deleted = False
    superseded_preview_warning = None
    if old_preview_rel and old_preview_rel.startswith("_Thumbnails/") and old_preview_rel != preview_rel:
        try:
            old_path = (assets_root / old_preview_rel).resolve()
            thumbs_root = thumbs_dir.resolve()
            if (
                old_path.parent == thumbs_root
                and old_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
                and old_path.is_file()
                and old_path != dst.resolve()
            ):
                old_path.unlink()
                superseded_preview_deleted = True
        except (OSError, RuntimeError) as exc:
            superseded_preview_warning = f"{type(exc).__name__}: {exc}"[:500]

    gallery_rebuilt = False
    gallery_error = None
    if rebuild_gallery:
        sys_py = Path(r"C:\Users\mrfad\AppData\Local\Programs\Python\Python311\python.exe")
        builder = pipe_dir / "layer3_build_studio_gallery.py"
        if sys_py.is_file() and builder.is_file():
            try:
                proc = subprocess.run(
                    [str(sys_py), str(builder), "--force"],
                    cwd=str(pipe_dir),
                    capture_output=True,
                    text=True,
                    timeout=60,
                    creationflags=_NO_WINDOW,
                )
                gallery_rebuilt = proc.returncode == 0
                if not gallery_rebuilt:
                    gallery_error = (proc.stderr or proc.stdout or "gallery rebuild failed")[-1000:]
            except Exception as exc:
                gallery_error = f"{type(exc).__name__}: {exc}"[:500]

    return {
        "ok": cursor_rowcount == 1,
        "asset_id": asset_id,
        "verdict": "PASS" if is_pass else "REJECT",
        "preview_rel": preview_rel,
        "resolution": f"{w}x{h}",
        "size_kb": size_kb,
        "superseded_preview_deleted": superseded_preview_deleted,
        "superseded_preview_warning": superseded_preview_warning,
        "gallery_rebuilt": gallery_rebuilt,
        "gallery_error": gallery_error,
    }
