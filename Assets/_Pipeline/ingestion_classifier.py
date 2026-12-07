"""
Ingestion Classifier — Unified AI Classification for Asset Pipeline
====================================================================
Single source of truth for classifying asset packs via Hybrid AI Router.
Replaces all hardcoded if/else keyword routing in ingestion scripts.

Uses: ai_router.HybridAIRouter with task="ultra_fast_bg" (classification) 
and task="validator" (confidence check). Local-first with cloud failover.

Design Principles:
- Local-first, cloud-failover via HybridAIRouter (respects GPU lock, RAM, Ollama health)
- Router reuse: accept optional shared HybridAIRouter instance for batch processing
- Strict validation: track, category, allowlist must match approved values
- Deterministic fallback: regex-based (Arabic + English keywords) when AI fails
- Cloud rotation handled by HybridAIRouter internally (15s cooldown, NVIDIA priority)
- Local fallback always available via deterministic regex matching
"""

import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import ai_router
import studio_core


# ──────────────────────────────────────────────────────────────────────────────
# Valid Constants (Single Source of Truth)
# ──────────────────────────────────────────────────────────────────────────────

VALID_TRACKS = frozenset({
    "3D_ASSET", "3D_CHARACTER", "PBR_TEXTURE", "ANIMATION", "AUDIO", "PACKAGE_TOOL"
})

DEFAULT_ALLOWLIST = [
    "3D_ASSET", "3D_CHARACTER", "PBR_TEXTURE", "ANIMATION", "AUDIO", "PACKAGE_TOOL"
]

PBR_FAMILIES = [
    "01_Wood_Bark_Wicker", "02_Stone_Concrete_Bricks_Tiles",
    "03_Asphalt_Roads_Urban", "04_Metal_Chainmail_Industrial",
    "05_Fabric_Leather_Carpet_Paper", "06_Surface_Imperfections_Misc"
]

XPS_FAMILIES = [
    "01_Superheroes_Marvel", "02_Military_Tactical",
    "03_SciFi_Mecha_Cyberpunk", "04_Fantasy_RPG_Anime",
    "05_Creatures_Animals_Monsters", "06_Stylized_LowPoly_Characters"
]


# ──────────────────────────────────────────────────────────────────────────────
# Data Classes
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class ClassificationResult:
    """Structured result from asset pack classification."""
    category: str
    sub_category: str
    track: str
    confidence: float
    reasoning: str
    primary_category: str
    secondary_categories: list = field(default_factory=list)
    needs_human_review: bool = False
    model_used: str = ""
    route_used: str = ""
    latency_sec: float = 0.0
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"))


@dataclass
class ValidationResult:
    """Result of validating a classification against an allowlist."""
    valid: bool
    error: Optional[str] = None


# ──────────────────────────────────────────────────────────────────────────────
# Core Classification Function
# ──────────────────────────────────────────────────────────────────────────────

def classify_asset_pack(
    name: str,
    files_manifest: list[str] = None,
    track_hint: str = "3D_ASSET",
    allowlist: list[str] = None,
    timeout_sec: int = 30,
    router: Optional[ai_router.HybridAIRouter] = None,
) -> ClassificationResult:
    """
    Classify an asset pack using Hybrid AI Router (task="ultra_fast_bg").

    Args:
        name: Folder/pack name from inbox
        files_manifest: List of sample filenames inside the pack (first 10-20)
        track_hint: Expected track hint for the router
        allowlist: Valid categories to restrict output (e.g., ["3D_ASSET", "PBR_TEXTURE"])
        timeout_sec: Max seconds to wait for router response
        router: Optional shared HybridAIRouter instance for batch reuse

    Returns:
        ClassificationResult with category, sub_category, track, confidence, etc.
    """
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    t0 = time.perf_counter()

    if files_manifest is None:
        files_manifest = [name]
    if allowlist is None:
        allowlist = DEFAULT_ALLOWLIST[:]
    if router is None:
        router = ai_router.HybridAIRouter()

    # Build classification prompt
    allowlist_str = ", ".join(f'"{c}"' for c in allowlist)
    files_sample = files_manifest[:15]
    files_str = ", ".join(files_sample) if files_sample else "none"

    prompt = (
        "You are a game asset pack classifier for a studio pipeline. "
        "Classify the following pack into ONE primary category from the allowlist.\n\n"
        f"Allowlist: [{allowlist_str}]\n"
        f"Track hint: {track_hint}\n"
        f"Pack name: {name}\n"
        f"Sample files: {files_str}\n\n"
        "Return ONLY JSON with keys:\n"
        '  "category": primary category from allowlist\n'
        '  "sub_category": specific sub-category path (e.g., "03_Weapons_Combat", "04_Metal_Chainmail_Industrial")\n'
        '  "track": DB track (3D_ASSET, 3D_CHARACTER, PBR_TEXTURE, ANIMATION, AUDIO, PACKAGE_TOOL)\n'
        '  "confidence": 0.0-1.0\n'
        '  "reasoning": short English phrase explaining the decision\n'
        '  "secondary_categories": array of alternative categories if content is mixed (empty if pure)\n'
        '  "needs_human_review": true if confidence < 0.5 or genuinely ambiguous\n'
        'Example: {"category": "3D_ASSET", "sub_category": "03_Weapons_Combat", "track": "3D_ASSET", "confidence": 0.92, "reasoning": "Pack name contains \'Weapons\' and files are weapon FBX models", "secondary_categories": [], "needs_human_review": false}'
    )

    res = router.route_and_call(
        task="ultra_fast_bg",
        prompt=prompt,
        json_mode=True,
        timeout_sec=timeout_sec,
    )

    latency = round(time.perf_counter() - t0, 3)

    # Parse and validate result with strict checks
    if res.get("ok") and res.get("parsed_json"):
        parsed = res["parsed_json"]
        # Handle both direct dict and wrapped {"value": {...}} format
        if isinstance(parsed, dict) and "value" in parsed and isinstance(parsed["value"], dict):
            parsed = parsed["value"]

        # Strict validation: category must be in allowlist
        category = str(parsed.get("category", "")).strip()
        if category not in allowlist:
            category = allowlist[0]

        # Strict validation: track must be a valid track
        track = str(parsed.get("track", track_hint)).strip()
        if track not in VALID_TRACKS:
            track = track_hint if track_hint in VALID_TRACKS else "3D_ASSET"

        # sub_category fallback
        sub_category = str(parsed.get("sub_category", "")).strip() or _default_sub_category(category)

        result = ClassificationResult(
            category=category,
            sub_category=sub_category,
            track=track,
            confidence=max(0.0, min(1.0, float(parsed.get("confidence", 0.5)))),
            reasoning=str(parsed.get("reasoning", "")).strip()[:200],
            primary_category=category,
            secondary_categories=list(parsed.get("secondary_categories", [])) if isinstance(parsed.get("secondary_categories"), list) else [],
            needs_human_review=bool(parsed.get("needs_human_review", False)) or parsed.get("confidence", 0.5) < 0.5,
            model_used=str(res.get("model", "")).strip(),
            route_used=str(res.get("route_used", "")).strip(),
            latency_sec=latency,
        )
    else:
        # Deterministic fallback
        result = _deterministic_fallback(name, files_manifest, track_hint, allowlist)
        result.latency_sec = latency
        result.route_used = "fallback"
        result.model_used = "deterministic_fallback"

    # Audit logging
    studio_core.record_audit_event(
        "ingestion_classify",
        started_at,
        "OK" if result.confidence > 0 else "FAILED",
        reason=f"category={result.category}, sub={result.sub_category}, confidence={result.confidence:.2f}, route={result.route_used}",
        changed=result.confidence > 0,
        details={
            "name": name,
            "files_sample": files_manifest[:5],
            "track_hint": track_hint,
            "allowlist": allowlist,
            "result_category": result.category,
            "result_confidence": result.confidence,
            "route_used": result.route_used,
            "model_used": result.model_used,
            "latency_sec": result.latency_sec,
        },
    )

    return result


def validate_classification(result: ClassificationResult, allowlist: list[str]) -> ValidationResult:
    """Validate classification result against allowlist and confidence thresholds."""
    if result.category not in allowlist:
        return ValidationResult(False, f"Category '{result.category}' not in allowlist: {allowlist}")
    if result.track not in VALID_TRACKS:
        return ValidationResult(False, f"Invalid track: {result.track}")
    if result.confidence < 0.1:
        return ValidationResult(False, f"Confidence too low: {result.confidence}")
    return ValidationResult(True)


# ──────────────────────────────────────────────────────────────────────────────
# Deterministic Fallback (Regex-based) — Arabic + English Keywords
# ──────────────────────────────────────────────────────────────────────────────

def _default_sub_category(category: str) -> str:
    """Default sub-category for a given category."""
    defaults = {
        "3D_CHARACTER": "04_Fantasy_RPG_Anime",
        "3D_ASSET": "04_Fantasy_RPG_Anime",
        "PBR_TEXTURE": "06_Surface_Imperfections_Misc",
        "ANIMATION": "01_Locomotion_Movement",
        "AUDIO": "02_Ambience_Environments",
        "PACKAGE_TOOL": "04_Game_Maps_Source_Mods",
    }
    return defaults.get(category, "MISC")


def _deterministic_fallback(
    name: str,
    files_manifest: list[str],
    track_hint: str,
    allowlist: list[str],
) -> ClassificationResult:
    """Regex-based fallback when AI router fails. Supports Arabic + English keywords."""
    low = name.lower()
    all_text = " ".join([low] + [f.lower() for f in (files_manifest or [])])

    # Weapon packs (English + Arabic)
    if any(k in all_text for k in (
        "weapon", "gun", "rifle", "pistol", "sword", "blade", "gta_v_ultimate",
        "سلاح", "أسلحة", "بندقية", "مسدس", "سيف", "راية"
    )):
        return ClassificationResult(
            category="3D_ASSET", sub_category="03_Weapons_Combat", track="3D_ASSET",
            confidence=0.7, reasoning="Keyword match: weapon-related terms (EN/AR)",
            primary_category="3D_ASSET", needs_human_review=False,
        )

    # Vehicles / Tanks (English + Arabic)
    if any(k in all_text for k in (
        "tank", "vehicle", "car", "truck", "world of tanks", "e-75",
        "دبابة", "مركبة", "سيارة", "شاحنة", "عربة"
    )):
        return ClassificationResult(
            category="3D_ASSET", sub_category="04_Vehicles_Transport", track="3D_ASSET",
            confidence=0.7, reasoning="Keyword match: vehicle/tank terms (EN/AR)",
            primary_category="3D_ASSET", needs_human_review=False,
        )

    # Marvel / Superheroes
    if "marvel" in all_text or "مارفل" in all_text:
        return ClassificationResult(
            category="3D_CHARACTER", sub_category="01_Superheroes_Marvel", track="3D_CHARACTER",
            confidence=0.8, reasoning="Keyword match: Marvel (EN/AR)",
            primary_category="3D_CHARACTER", needs_human_review=False,
        )

    # Creatures / Animals (English + Arabic)
    if any(k in all_text for k in (
        "creature", "animal", "monster", "deer", "fox", "wolf", "bear", "horse", "dragon",
        "مخلوق", "حيوان", "وحوش", "غزال", "ثعلب", "ذئب", "دب", "حصان", "تنين"
    )):
        return ClassificationResult(
            category="3D_CHARACTER", sub_category="05_Creatures_Animals_Monsters", track="3D_CHARACTER",
            confidence=0.7, reasoning="Keyword match: creature/animal terms (EN/AR)",
            primary_category="3D_CHARACTER", needs_human_review=False,
        )

    # Military / Tactical (English + Arabic)
    if any(k in all_text for k in (
        "military", "tactical", "soldier", "combat", "war", "killzone", "call_of_duty",
        "عسكري", "تكتيكي", "جندي", "قتال", "حرب"
    )):
        return ClassificationResult(
            category="3D_CHARACTER", sub_category="02_Military_Tactical", track="3D_CHARACTER",
            confidence=0.7, reasoning="Keyword match: military/tactical terms (EN/AR)",
            primary_category="3D_CHARACTER", needs_human_review=False,
        )

    # SciFi / Mecha (English + Arabic)
    if any(k in all_text for k in (
        "scifi", "mecha", "cyberpunk", "robot", "overwatch", "star_wars", "destiny",
        "خيال علمي", "ميكا", "روبوت", "فضائي"
    )):
        return ClassificationResult(
            category="3D_CHARACTER", sub_category="03_SciFi_Mecha_Cyberpunk", track="3D_CHARACTER",
            confidence=0.7, reasoning="Keyword match: sci-fi/mecha terms (EN/AR)",
            primary_category="3D_CHARACTER", needs_human_review=False,
        )

    # PBR Textures (English + Arabic)
    if any(k in all_text for k in (
        "pbr", "texture", "material", "hdri", "sky", "ambient", "roughness", "normal", "albedo", "metalness",
        "خامة", "نسيج", "مادة", "سماء", "إضاءة", "خشونة", "عادية", "ألبدو", "معدنية"
    )):
        # Determine PBR family
        if any(k in all_text for k in (
            "metal", "chainmail", "rust", "corrugated", "industrial",
            "معدن", "سلسلة", "صدأ", "موج", "صناعي", "حديد", "صلب"
        )):
            sub = "04_Metal_Chainmail_Industrial"
        elif any(k in all_text for k in (
            "wood", "bark", "wicker", "plank", "bamboo",
            "خشب", "لحاء", "قش", "لوحة", "خيزران"
        )):
            sub = "01_Wood_Bark_Wicker"
        elif any(k in all_text for k in (
            "stone", "concrete", "brick", "tile", "marble", "rock", "plaster", "gravel", "sand",
            "حجر", "خرسانة", "طوب", "بلاط", "رخام", "صخر", "جص", "حصى", "رمل"
        )):
            sub = "02_Stone_Concrete_Bricks_Tiles"
        elif any(k in all_text for k in (
            "fabric", "leather", "carpet", "paper", "cloth", "velvet", "denim",
            "قماش", "جلد", "سجاد", "ورق", "مخمل", "دينيم"
        )):
            sub = "05_Fabric_Leather_Carpet_Paper"
        elif any(k in all_text for k in (
            "asphalt", "road", "urban", "street", "tactile",
            "أسفلت", "طريق", "حضري", "شارع", "لمسي"
        )):
            sub = "03_Asphalt_Roads_Urban"
        else:
            sub = "06_Surface_Imperfections_Misc"

        return ClassificationResult(
            category="PBR_TEXTURE", sub_category=sub, track="PBR_TEXTURE",
            confidence=0.65, reasoning="Keyword match: PBR/texture terms (EN/AR)",
            primary_category="PBR_TEXTURE", needs_human_review=False,
        )

    # Animations (English + Arabic)
    if any(k in all_text for k in (
        "animation", "motion", "mocap", "cmu", "mixamo", "locomotion", "walk", "run",
        "انيميشن", "حركة", "موكاب", "مشي", "ركض"
    )):
        return ClassificationResult(
            category="ANIMATION", sub_category="01_Locomotion_Movement", track="ANIMATION",
            confidence=0.7, reasoning="Keyword match: animation/motion terms (EN/AR)",
            primary_category="ANIMATION", needs_human_review=False,
        )

    # Audio (English + Arabic) — fixed " Foley" spacing
    if any(k in all_text for k in (
        "audio", "sound", "sfx", "music", "ambience", "footstep", "foley",
        "صوت", "أصوات", "موسيقى", "أجواء", "خطوة", "فولي"
    )):
        return ClassificationResult(
            category="AUDIO", sub_category="02_Ambience_Environments", track="AUDIO",
            confidence=0.7, reasoning="Keyword match: audio/sound terms (EN/AR)",
            primary_category="AUDIO", needs_human_review=False,
        )

    # Default: first allowlist item
    default_cat = allowlist[0] if allowlist else "3D_ASSET"
    return ClassificationResult(
        category=default_cat, sub_category=_default_sub_category(default_cat), track=track_hint,
        confidence=0.3, reasoning="Deterministic fallback: no keyword matches (EN/AR)",
        primary_category=default_cat, needs_human_review=True,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Specialized Classifiers for Each Ingestion Script
# ──────────────────────────────────────────────────────────────────────────────

def classify_pbr_family(
    name: str,
    files_manifest: list[str] = None,
    router: Optional[ai_router.HybridAIRouter] = None,
) -> tuple[str, str]:
    """Classify PBR pack into one of 6 families. Returns (sub_category, arabic_label)."""
    if router is None:
        router = ai_router.HybridAIRouter()

    prompt = (
        "You are a PBR material pack classifier. Classify into ONE of these 6 families:\n"
        "1. 01_Wood_Bark_Wicker — wood, bark, wicker, plank, bamboo, cork, lumber\n"
        "2. 02_Stone_Concrete_Bricks_Tiles — stone, concrete, brick, tile, marble, rock, plaster, gravel, sand\n"
        "3. 03_Asphalt_Roads_Urban — asphalt, road, sidewalk, curb, street, tactile\n"
        "4. 04_Metal_Chainmail_Industrial — metal, chainmail, rust, steel, corrugated, iron, copper, gold, industrial\n"
        "5. 05_Fabric_Leather_Carpet_Paper — fabric, leather, carpet, paper, cardboard, cloth, velvet, denim\n"
        "6. 06_Surface_Imperfections_Misc — imperfection, scratch, fingerprint, decal, glass, plastic, rubber, foliage\n\n"
        f"Pack name: {name}\n"
        f"Sample files: {', '.join((files_manifest or [name])[:10])}\n\n"
        "CRITICAL: Return ONLY JSON with these EXACT field names and values:\n"
        '  "category": "PBR_TEXTURE"  (MUST be exactly this string)\n'
        '  "sub_category": ONE of these 6 codes: "01_Wood_Bark_Wicker", "02_Stone_Concrete_Bricks_Tiles", "03_Asphalt_Roads_Urban", "04_Metal_Chainmail_Industrial", "05_Fabric_Leather_Carpet_Paper", "06_Surface_Imperfections_Misc"\n'
        '  "track": "PBR_TEXTURE"  (MUST be exactly this string)\n'
        '  "confidence": 0.0-1.0\n'
        '  "reasoning": short phrase\n'
        '  "secondary_categories": []\n'
        '  "needs_human_review": false\n\n'
        'Example: {"category": "PBR_TEXTURE", "sub_category": "04_Metal_Chainmail_Industrial", "track": "PBR_TEXTURE", "confidence": 0.9, "reasoning": "name contains rusted corrugated iron", "secondary_categories": [], "needs_human_review": false}'
    )

    res = router.route_and_call(
        task="ultra_fast_bg",
        prompt=prompt,
        json_mode=True,
        timeout_sec=30,
    )

    try:
        if res.get("ok") and res.get("parsed_json"):
            parsed = res["parsed_json"]
            if isinstance(parsed, dict) and "value" in parsed and isinstance(parsed["value"], dict):
                parsed = parsed["value"]
            sub_cat = str(parsed.get("sub_category", "")).strip()
            # Strict validation: category must be "PBR_TEXTURE", track must be "PBR_TEXTURE"
            cat = str(parsed.get("category", "")).strip()
            trk = str(parsed.get("track", "")).strip()
            if cat != "PBR_TEXTURE" or trk != "PBR_TEXTURE" or sub_cat not in PBR_FAMILIES:
                raise ValueError("Invalid format")
        else:
            raise ValueError("No result")
    except Exception:
        # Deterministic fallback (Arabic + English)
        low = name.lower()
        if any(k in low for k in ("metal", "chainmail", "rust", "corrugated", "industrial", "iron", "steel", "معدن", "سلسلة", "صدأ", "موج", "صناعي", "حديد", "صلب")):
            sub_cat = "04_Metal_Chainmail_Industrial"
        elif any(k in low for k in ("wood", "bark", "wicker", "plank", "bamboo", "خشب", "لحاء", "قش", "لوحة", "خيزران")):
            sub_cat = "01_Wood_Bark_Wicker"
        elif any(k in low for k in ("stone", "concrete", "brick", "tile", "marble", "rock", "حجر", "خرسانة", "طوب", "بلاط", "رخام", "صخر")):
            sub_cat = "02_Stone_Concrete_Bricks_Tiles"
        elif any(k in low for k in ("fabric", "leather", "carpet", "paper", "cloth", "قماش", "جلد", "سجاد", "ورق")):
            sub_cat = "05_Fabric_Leather_Carpet_Paper"
        elif any(k in low for k in ("asphalt", "road", "urban", "street", "أسفلت", "طريق", "حضري", "شارع")):
            sub_cat = "03_Asphalt_Roads_Urban"
        else:
            sub_cat = "06_Surface_Imperfections_Misc"

    ar_labels = {
        "01_Wood_Bark_Wicker": "خشب ولحاء وقش",
        "02_Stone_Concrete_Bricks_Tiles": "حجر وخرسانة وطوب وبلاط",
        "03_Asphalt_Roads_Urban": "أسفلت وطرق وبيئات حضرية",
        "04_Metal_Chainmail_Industrial": "معادن ودروع وصناعي",
        "05_Fabric_Leather_Carpet_Paper": "أقمشة وجلود وسجاد وورق",
        "06_Surface_Imperfections_Misc": "خامات PBR متنوعة",
    }
    return sub_cat, ar_labels.get(sub_cat, "خامات PBR متنوعة")


def classify_xps_pack(
    name: str,
    files_manifest: list[str] = None,
    router: Optional[ai_router.HybridAIRouter] = None,
) -> dict:
    """Classify XPS/MESH character pack into family. Returns dict with fam, style, themes."""
    if router is None:
        router = ai_router.HybridAIRouter()

    prompt = (
        "You are an XPS/MESH character pack classifier. Classify into ONE of these 6 families:\n"
        "1. 01_Superheroes_Marvel — Marvel, superhero, comic, avengers, spiderman, ironman\n"
        "2. 02_Military_Tactical — military, tactical, soldier, combat, call of duty, killzone, walking dead\n"
        "3. 03_SciFi_Mecha_Cyberpunk — scifi, mecha, cyberpunk, robot, overwatch, star wars, destiny\n"
        "4. 04_Fantasy_RPG_Anime — fantasy, rpg, anime, fighting, mortal kombat, street fighter, tekken\n"
        "5. 05_Creatures_Animals_Monsters — creature, animal, monster, dragon, beast, wildlife, zombie\n"
        "6. 06_Stylized_LowPoly_Characters — lowpoly, stylized, cartoon, chibi, blocky, minimal\n\n"
        f"Pack name: {name}\n"
        f"Sample files: {', '.join((files_manifest or [name])[:10])}\n\n"
        "CRITICAL: Return ONLY JSON with these EXACT field names and values:\n"
        '  "category": "3D_CHARACTER"  (MUST be exactly this string)\n'
        '  "sub_category": ONE of these 6 codes: "01_Superheroes_Marvel", "02_Military_Tactical", "03_SciFi_Mecha_Cyberpunk", "04_Fantasy_RPG_Anime", "05_Creatures_Animals_Monsters", "06_Stylized_LowPoly_Characters"\n'
        '  "track": "3D_CHARACTER"  (MUST be exactly this string)\n'
        '  "confidence": 0.0-1.0\n'
        '  "reasoning": short phrase\n'
        '  "secondary_categories": []\n'
        '  "needs_human_review": false\n\n'
        'Example: {"category": "3D_CHARACTER", "sub_category": "03_SciFi_Mecha_Cyberpunk", "track": "3D_CHARACTER", "confidence": 0.9, "reasoning": "pack name contains Overwatch", "secondary_categories": [], "needs_human_review": false}'
    )

    res = router.route_and_call(
        task="ultra_fast_bg",
        prompt=prompt,
        json_mode=True,
        timeout_sec=30,
    )

    try:
        if res.get("ok") and res.get("parsed_json"):
            parsed = res["parsed_json"]
            if isinstance(parsed, dict) and "value" in parsed and isinstance(parsed["value"], dict):
                parsed = parsed["value"]
            sub_cat = str(parsed.get("sub_category", "")).strip()
            # Strict validation: category must be "3D_CHARACTER", track must be "3D_CHARACTER"
            cat = str(parsed.get("category", "")).strip()
            trk = str(parsed.get("track", "")).strip()
            if cat != "3D_CHARACTER" or trk != "3D_CHARACTER" or sub_cat not in XPS_FAMILIES:
                raise ValueError("Invalid format")
        else:
            raise ValueError("No result")
    except Exception:
        # Deterministic fallback using original PACK_FAMILIES logic (Arabic + English)
        low = name.lower()
        if any(k in low for k in ("marvel", "superhero", "spiderman", "ironman", "avengers", "مارفل", "بطل", "رجل عنكبوت", "آيرن مان")):
            sub_cat = "01_Superheroes_Marvel"
        elif any(k in low for k in ("military", "tactical", "soldier", "call_of_duty", "killzone", "walking_dead", "عسكري", "تكتيكي", "جندي", "نداء الواجب")):
            sub_cat = "02_Military_Tactical"
        elif any(k in low for k in ("overwatch", "scifi", "mecha", "cyberpunk", "robot", "star_wars", "destiny", "أوفرواتش", "خيال علمي", "ميكا", "روبوت", "حرب النجوم")):
            sub_cat = "03_SciFi_Mecha_Cyberpunk"
        elif any(k in low for k in ("fantasy", "rpg", "anime", "mortal_kombat", "street_fighter", "tekken", "فانتازيا", "أنمي", "قتال")):
            sub_cat = "04_Fantasy_RPG_Anime"
        elif any(k in low for k in ("creature", "animal", "monster", "dragon", "beast", "zombie", "مخلوق", "حيوان", "وحوش", "تنين", "زومبي")):
            sub_cat = "05_Creatures_Animals_Monsters"
        elif any(k in low for k in ("lowpoly", "stylized", "cartoon", "chibi", "منخفض", "مصمم", "كرتون", "شيب")):
            sub_cat = "06_Stylized_LowPoly_Characters"
        else:
            sub_cat = "04_Fantasy_RPG_Anime"

    fam_style_themes = {
        "01_Superheroes_Marvel": ("01_Superheroes_Marvel", "AAA_Realistic", ["Marvel", "Superhero", "Character"]),
        "02_Military_Tactical": ("02_Military_Tactical", "AAA_Realistic", ["Military", "Tactical", "Survival"]),
        "03_SciFi_Mecha_Cyberpunk": ("03_SciFi_Mecha_Cyberpunk", "Stylized", ["SciFi", "Action", "3D"]),
        "04_Fantasy_RPG_Anime": ("04_Fantasy_RPG_Anime", "Stylized", ["Fighting", "Fantasy", "Anime"]),
        "05_Creatures_Animals_Monsters": ("05_Creatures_Animals_Monsters", "Realistic", ["Animals", "Creatures", "Wildlife"]),
        "06_Stylized_LowPoly_Characters": ("06_Stylized_LowPoly_Characters", "Stylized", ["LowPoly", "Character", "Stylized"]),
    }
    fam, style, themes = fam_style_themes.get(sub_cat, ("04_Fantasy_RPG_Anime", "Stylized", ["Fantasy", "RPG", "Anime"]))
    return {"fam": fam, "style": style, "themes": themes, "pack": name, "confidence": 0.9 if res.get("ok") else 0.6}


def classify_animation_pack(
    name: str,
    files_manifest: list[str] = None,
    router: Optional[ai_router.HybridAIRouter] = None,
) -> tuple[ClassificationResult, ValidationResult]:
    """Classify unknown animation pack. Returns (result, validation)."""
    result = classify_asset_pack(
        name=name,
        files_manifest=files_manifest,
        track_hint="ANIMATION",
        allowlist=["ANIMATION", "3D_CHARACTER", "3D_ASSET"],
        router=router,
    )
    validation = validate_classification(result, ["ANIMATION", "3D_CHARACTER", "3D_ASSET"])
    return result, validation


def classify_inbox_folder(
    name: str,
    files_manifest: list[str] = None,
    router: Optional[ai_router.HybridAIRouter] = None,
) -> ClassificationResult:
    """Classify general inbox folder for process_inbox_downloads.py."""
    return classify_asset_pack(
        name=name,
        files_manifest=files_manifest,
        track_hint="3D_ASSET",
        allowlist=DEFAULT_ALLOWLIST,
        router=router,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Module Exports
# ──────────────────────────────────────────────────────────────────────────────

__all__ = [
    "ClassificationResult",
    "ValidationResult",
    "classify_asset_pack",
    "validate_classification",
    "classify_pbr_family",
    "classify_xps_pack",
    "classify_animation_pack",
    "classify_inbox_folder",
    "VALID_TRACKS",
    "DEFAULT_ALLOWLIST",
    "PBR_FAMILIES",
    "XPS_FAMILIES",
]