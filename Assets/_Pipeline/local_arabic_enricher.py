r"""
Local Zero-Rate-Limit 3-Layer Arabic Metadata Enricher (Ollama + Qwen3.5-4B)
=============================================================================
Enriches assets in G:\Games-dev\Assets\_Pipeline\knowledge.db with rich Arabic:
  - tech_desc (الوصف التقني)
  - style_desc (الوصف الفني/النمطي)
  - sensory_desc (الوصف الحسي/الأجواء)
  - arabic_summary (ملخص عربي مكثف)
  - art_style, themes_json, role
Runs 100% locally on RTX 5060 via Ollama (`studio-fast-ar` -> Qwen3.5-4B-Q4_K_M)
with ZERO cloud rate-limits and strict schema validation (never touches score/qa_verified).
"""

import argparse
import json
import re
import sqlite3
import time
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
DB_PATH = ROOT / "_Pipeline" / "knowledge.db"
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "studio-fast-ar"

AR_RE = re.compile(r"[\u0600-\u06FF]")


def has_good_arabic(text: str, min_ar_chars: int = 12) -> bool:
    if not text:
        return False
    return len(AR_RE.findall(text)) >= min_ar_chars


def ollama_generate(model: str, prompt: str, timeout: int = 90) -> str:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.2, "num_predict": 450},
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return (data.get("response") or "").strip()


def enrich_one(row: dict, model: str) -> dict | None:
    prompt = (
        "أنت مدير فني ومهندس أصول ألعاب محترف. اكتب وصفاً عربياً دقيقاً ومفيداً لهذا الأصل في مكتبة ألعاب.\n"
        "أعد كائن JSON واحد فقط بهذه المفاتيح بالضبط (بدون أي نص إضافي):\n"
        '{"art_style":"AAA_Realistic|Stylized|LowPoly|Pixel_Art|Vector_2D|Audio_SFX|Audio_Music|PBR_Texture|Engine_Map",'
        '"themes":["وسم1","وسم2","وسم3"],'
        '"role":"دور مختصر بالعربية",'
        '"tech_desc":"وصف تقني عربي دقيق (الصيغ، الحجم، العظام/الجاهزية للمحركات)",'
        '"style_desc":"وصف فني ونمطي عربي (الأسلوب البصري والمدرسة الفنية)",'
        '"sensory_desc":"وصف حسي وأجوائي عربي (المزاج والإضاءة والبيئة المناسبة)",'
        '"arabic_summary":"ملخص عربي احترافي في جملة واحدة واضحة"}\n\n'
        f"بيانات الأصل:\n"
        f"- الاسم: {row['name']}\n"
        f"- المسار: {row['path']}\n"
        f"- القسم: {row['top_cat']} / {row['sub_cat']}\n"
        f"- المسار النوعي: {row['track']}\n"
        f"- الصيغ: {row['formats_json']}\n"
        f"- الحجم: {row['size_mb']} MB | عدد الملفات: {row['file_count']} | مريّج بعظام: {bool(row['rigged'])}\n"
    )
    raw = ollama_generate(model, prompt)
    # Parse JSON safely
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1:
        return None
    obj = json.loads(raw[start : end + 1])
    # Validate Arabic presence
    if not has_good_arabic(str(obj.get("arabic_summary", "")), 8):
        return None
    if not has_good_arabic(str(obj.get("tech_desc", "")), 8):
        return None
    return obj


def main():
    parser = argparse.ArgumentParser(description="Local Ollama 3-Layer Arabic Metadata Enricher")
    parser.add_argument("--limit", type=int, default=40, help="Max assets to enrich per run")
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL, help="Ollama model alias")
    args = parser.parse_args()

    con = sqlite3.connect(str(DB_PATH), timeout=30)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    # Select assets missing rich Arabic 3-layer descriptions or having short/non-Arabic summaries
    candidates = cur.execute(
        """
        SELECT asset_id, name, top_cat, sub_cat, track, path, size_mb, file_count,
               formats_json, rigged, arabic_summary, tech_desc, style_desc, sensory_desc
        FROM assets
        WHERE hermes_enriched = 0
           OR arabic_summary IS NULL OR length(trim(arabic_summary)) < 25
           OR tech_desc IS NULL OR length(trim(tech_desc)) < 20
           OR style_desc IS NULL OR length(trim(style_desc)) < 15
           OR sensory_desc IS NULL OR length(trim(sensory_desc)) < 15
        ORDER BY CASE track
            WHEN '3D_CHARACTER' THEN 1
            WHEN 'ANIMATION' THEN 2
            WHEN 'PBR_TEXTURE' THEN 3
            WHEN '3D_ASSET' THEN 4
            ELSE 5
        END, size_mb DESC
        LIMIT ?
        """,
        (args.limit * 2,),
    ).fetchall()

    # Filter strictly to those genuinely needing Arabic enrichment
    todo = []
    for r in candidates:
        d = dict(r)
        if not (
            has_good_arabic(d["arabic_summary"], 10)
            and has_good_arabic(d["tech_desc"], 10)
            and has_good_arabic(d["style_desc"], 8)
            and has_good_arabic(d["sensory_desc"], 8)
        ):
            todo.append(d)
        if len(todo) >= args.limit:
            break

    print(f"[LOCAL_AR] Found {len(todo)} assets needing rich Arabic 3-layer enrichment (model={args.model}).")
    ok_count = 0
    fail_count = 0
    t0 = time.time()

    for idx, row in enumerate(todo, 1):
        try:
            res = enrich_one(row, args.model)
            if not res:
                fail_count += 1
                continue
            themes = res.get("themes")
            if not isinstance(themes, list):
                themes = []
            cur.execute(
                """
                UPDATE assets
                SET art_style = COALESCE(NULLIF(?, ''), art_style),
                    themes_json = ?,
                    role = COALESCE(NULLIF(?, ''), role),
                    tech_desc = ?,
                    style_desc = ?,
                    sensory_desc = ?,
                    arabic_summary = ?,
                    hermes_enriched = 1
                WHERE asset_id = ?
                """,
                (
                    str(res.get("art_style", "")).strip(),
                    json.dumps(themes[:6], ensure_ascii=False),
                    str(res.get("role", "")).strip(),
                    str(res.get("tech_desc", "")).strip(),
                    str(res.get("style_desc", "")).strip(),
                    str(res.get("sensory_desc", "")).strip(),
                    str(res.get("arabic_summary", "")).strip(),
                    row["asset_id"],
                ),
            )
            con.commit()
            ok_count += 1
            if idx % 10 == 0 or idx == len(todo):
                print(f"[LOCAL_AR] Progress {idx}/{len(todo)} | ok={ok_count} fail={fail_count} | {time.time()-t0:.1f}s", flush=True)
        except Exception as e:
            fail_count += 1
            print(f"[LOCAL_AR] Err on {row['name']}: {e}", flush=True)

    con.close()
    print(f"[LOCAL_AR] DONE: ok={ok_count}, fail={fail_count}, elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
