"""
Layer 3: Studio Gallery Builder v4 (Powered by SQLite knowledge.db + Hermes AI)
===============================================================================
Upgrades:
1. Direct `3D Characters` top filter + Dynamic Subfolder (`sub_cat`) dropdown selector.
2. Zero-crop image display (`object-fit: contain`) + Multi-Image Lightbox Carousel (◀ / ▶)
   for browsing ALL valid preview images found inside an asset's original folder + Blender renders.
3. Strict `5/5 QA Certified` badge distinction (`qa_verified = 1`, real PBR textures required).
4. Hermes AI Arabic summaries, Art Style, Themes, and Role displayed prominently on cards.
5. Built-in lightweight In-Page Image QA Agent (`🕵️ فاحص الصور`):
   - Audits loaded images for broken links, tiny/corrupt dimensions, missing 3D previews,
     and user-flagged bad thumbnails (`🚩`), with 1-click export of `fix_previews_queue.json`.
"""

import os
import sys
import json
import sqlite3
from pathlib import Path
from urllib.parse import quote

ROOT = r"G:\Games-dev\Assets"
PIPE = os.path.join(ROOT, "_Pipeline")
if PIPE not in sys.path:
    sys.path.insert(0, PIPE)

from studio_core import (
    get_db_connection,
    ensure_gate1_schema,
    get_unified_metrics,
    GALLERY_STATE_FILE,
)

# Preview filtering is deliberately applied while building the actual gallery,
# not only inside the per-asset editor. This prevents stale DB pointers and
# promo artwork from leaking into the cards users see every day.
from PIL import Image, ImageFile
import warnings
import re
from qa_contracts import PROMO_AD_PAT, _RAW_TEXTURE_PAT

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga"}
_PROMO_CONTEXT_PAT = re.compile(
    r"(unity[_ -]?asset[_ -]?store|unreal[_ -]?marketplace|free[_ -]?download|"
    r"buy[_ -]?now|limited[_ -]?time|watermark|advertisement|marketing[_ -]?banner|"
    r"coupon|sponsor|promo|discount|sale[_ -]?banner)", re.I
)
_RAW_MAP_PAT = re.compile(
    r"(^|[_ .-])(normal|nrm|roughness|rough|metallic|metalness|specular|spec|"
    r"height|displacement|bump|ambient[_ -]?occlusion|ao|opacity|alpha|mask|"
    r"orm|mra|rma|uv)([_ .-]|$)", re.I
)
_PREVIEW_CACHE = {}

def _gallery_preview_check(rel_path: str, track: str, full_check: bool = True) -> tuple[bool, str]:
    """Validate a stored preview before embedding it in the user-facing gallery."""
    rel = (rel_path or "").replace("\\", "/").strip()
    if not rel:
        return False, "\u0644\u0627 \u062a\u0648\u062c\u062f \u0635\u0648\u0631\u0629 \u0645\u0639\u0627\u064a\u0646\u0629 \u0645\u0633\u062c\u0644\u0629"
    key = (rel, track or "", full_check)
    if key in _PREVIEW_CACHE:
        return _PREVIEW_CACHE[key]
    root = Path(ROOT).resolve()
    try:
        candidate = (root / rel).resolve(strict=True)
        candidate.relative_to(root)
        if candidate.is_symlink() or not candidate.is_file():
            raise ValueError("\u0644\u064a\u0633 \u0645\u0644\u0641 \u0635\u0648\u0631\u0629 \u0639\u0627\u062f\u064a\u064b\u0627 \u062f\u0627\u062e\u0644 \u0627\u0644\u0645\u0643\u062a\u0628\u0629")
        if candidate.suffix.lower() not in _IMAGE_EXTS:
            raise ValueError("\u0635\u064a\u063a\u0629 \u0627\u0644\u0635\u0648\u0631\u0629 \u063a\u064a\u0631 \u0645\u062f\u0639\u0648\u0645\u0629")
        if PROMO_AD_PAT.search(candidate.name) or _PROMO_CONTEXT_PAT.search(str(candidate)):
            raise ValueError("\u062a\u0645 \u0631\u0641\u0636 \u0627\u0644\u0645\u0639\u0627\u064a\u0646\u0629: \u064a\u0628\u062f\u0648 \u0623\u0646 \u0627\u0644\u0645\u0644\u0641 \u0635\u0648\u0631\u0629 \u062f\u0639\u0627\u0626\u064a\u0629 \u0623\u0648 \u062a\u0633\u0648\u064a\u0642\u064a\u0629")
        if (track or "") not in {"PBR_TEXTURE", "2D_ASSET", "AUDIO", "ANIMATION"} and _RAW_MAP_PAT.search(candidate.stem):
            raise ValueError("\u0647\u0630\u0647 \u062e\u0631\u064a\u0637\u0629 \u062e\u0627\u0645\u0629 \u0648\u0644\u064a\u0633\u062a \u0635\u0648\u0631\u0629 \u0639\u0631\u0636 \u0644\u0644\u0645\u062c\u0633\u0645")
        if (track or "") not in {"PBR_TEXTURE", "2D_ASSET", "AUDIO", "ANIMATION"}:
            lower_name = candidate.name.lower()
            if any(k in lower_name for k in ("atlas", "spritesheet", "sprite_sheet", "contact", "collage", "grid")):
                raise ValueError("هذه صورة تجميعية وليست صورة عرض للجسم")

        if candidate.stat().st_size < 1800:
            raise ValueError("\u0627\u0644\u0635\u0648\u0631\u0629 \u0635\u063a\u064a\u0631\u0629 \u0623\u0648 \u0641\u0627\u0631\u063a\u0629")
        if full_check:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(candidate) as im:
                    width, height = im.size
                    if width < 120 or height < 120:
                        raise ValueError("\u0623\u0628\u0639\u0627\u062f \u0627\u0644\u0635\u0648\u0631\u0629 \u0623\u0635\u063a\u0631 \u0645\u0646 \u0627\u0644\u062d\u062f \u0627\u0644\u0623\u062f\u0646\u0649 \u0644\u0644\u0639\u0631\u0636")
                    if width * height > 48_000_000:
                        raise ValueError("\u062f\u0642\u0629 \u0627\u0644\u0635\u0648\u0631\u0629 \u062a\u062a\u062c\u0627\u0648\u0632 \u062d\u062f \u0627\u0644\u0623\u0645\u0627\u0646")
                    if (track or "") not in {"PBR_TEXTURE", "2D_ASSET"} and max(width, height) / max(1, min(width, height)) > 3.8:
                        raise ValueError("\u0646\u0633\u0628\u0629 \u0623\u0628\u0639\u0627\u062f \u0628\u0627\u0646\u0631 \u0639\u0631\u064a\u0636\u061b \u064a\u062d\u062a\u0627\u062c \u0645\u0631\u0627\u062c\u0639\u0629 \u0642\u0628\u0644 \u0639\u0631\u0636\u0647")
                    im.verify()
        result = (True, "\u0627\u062c\u062a\u0627\u0632\u062a \u0641\u062d\u0635 \u0627\u0644\u0645\u0644\u0641 \u0648\u0627\u0644\u0623\u0628\u0639\u0627\u062f \u0648\u0627\u0644\u0627\u0633\u0645")
    except Exception as exc:
        result = (False, str(exc)[:180])
    _PREVIEW_CACHE[key] = result
    return result

def _preview_integrity_check(rel_path: str, track: str, asset_name: str, asset_path: str) -> tuple[bool, str]:
    rel = (rel_path or "").replace("\\", "/").strip()
    if not rel:
        return False, "لا توجد معاينة مسجلة في قاعدة البيانات"
    root = Path(ROOT).resolve()
    try:
        candidate = (root / rel).resolve(strict=True)
    except Exception:
        return False, "ملف المعاينة غير موجود"
    try:
        candidate.relative_to(root)
    except ValueError:
        return False, "مسار المعاينة خارج المكتبة"
    if not candidate.is_file():
        return False, "ملف المعاينة غير موجود"
    if asset_path:
        asset_p = Path(asset_path)
        if not asset_p.is_absolute():
            asset_p = root / asset_p
        asset_resolved = asset_p.resolve()
        if asset_resolved.is_dir() or (not asset_resolved.exists() and not asset_resolved.suffix):
            asset_folder = asset_resolved
        else:
            asset_folder = asset_resolved.parent
        try:
            candidate.relative_to(asset_folder)
            return True, ""
        except ValueError:
            pass
    if "/_thumbnails/" in ("/" + rel.lower()):
        stem = candidate.stem.lower()
        def _tokens(text):
            return {t for t in re.split(r"[^0-9a-z]+", (text or "").lower()) if len(t) >= 3}
        stem_tokens = _tokens(stem)
        path_obj = Path(asset_path) if asset_path else Path("")
        name_tokens = _tokens(asset_name) | _tokens(path_obj.name) | _tokens(path_obj.stem)
        uid_tokens = {t for t in name_tokens if len(t) >= 6 and any(ch.isdigit() for ch in t)}
        if (name_tokens & stem_tokens) or (uid_tokens & stem_tokens):
            return True, ""
        joined_stem = re.sub(r"[^0-9a-z]", "", stem)
        for source in (asset_name or "", path_obj.name, path_obj.stem):
            joined = re.sub(r"[^0-9a-z]", "", (source or "").lower())
            if len(joined) >= 3 and joined in joined_stem:
                return True, ""
        if asset_name and asset_name.lower() in stem:
            return True, ""
        if re.match(r"(bw|wav|card|studio3d|clean|auto2d|auto3d|manual|sibling|f3d|mst3d|auditfix|origrelink|blend)[-_][0-9a-z_-]*[0-9a-f]{6,}", stem):
            return True, ""
    return False, "معاينة تعود لأصل آخر (غير مرتبطة بهذا الأصل)"

DB_PATH = os.path.join(ROOT, r"_Pipeline\knowledge.db")
OUT_HTML = os.path.join(ROOT, "GALLERY.html")


def path_to_uri(p):
    fp = Path(p)
    if not fp.is_absolute():
        fp = Path(ROOT) / fp
    return "file:///" + quote(str(fp).replace("\\", "/"), safe="/:")


def main(force: bool = False):
    conn = get_db_connection(Path(DB_PATH))
    ensure_gate1_schema(conn)
    metrics = get_unified_metrics(conn)

    # Idempotency check: skip redundant rebuild if DB fingerprint & GALLERY.html are unchanged
    if not force and os.path.exists(OUT_HTML) and GALLERY_STATE_FILE.exists():
        try:
            prev = json.loads(GALLERY_STATE_FILE.read_text(encoding="utf-8"))
            if prev.get("db_fingerprint") == metrics["db_fingerprint"]:
                conn.close()
                print(
                    f"STUDIO GALLERY SKIPPED (no DB changes, fp={metrics['db_fingerprint']}) | "
                    f"Rated5={metrics['ready_5']} | QACertAll={metrics['qa_cert_all']} | "
                    f"QACert3D={metrics['qa_cert_3d']} | Near4={metrics['near_4']} | "
                    f"Needs={metrics['needs_work']} | Chars3D={metrics['chars_3d']} | "
                    f"Hermes={metrics['hermes_enriched']}"
                )
                return
        except Exception:
            pass

    cols = {r[1] for r in conn.execute("PRAGMA table_info(assets)")}
    has_gal = "gallery_imgs_json" in cols
    has_qav = "qa_verified" in cols
    has_rich = "tech_desc" in cols
    rows = conn.execute("SELECT * FROM assets ORDER BY size_mb DESC").fetchall()
    conn.close()

    items = []
    cat_stats = {}
    char_count = 0
    char_mb = 0.0
    rated5 = near4 = needs = rigged_cnt = enriched_cnt = audio_cnt = qa_cert_cnt = 0
    valid_preview_cnt = rejected_preview_cnt = 0
    total_mb = 0.0
    total_files = 0

    for r in rows:
        total_mb += r["size_mb"]
        total_files += r["file_count"]
        if r["score"] == 5: rated5 += 1
        elif r["score"] == 4: near4 += 1
        else: needs += 1
        if r["rigged"]: rigged_cnt += 1
        if r["hermes_enriched"]: enriched_cnt += 1
        if r["audio_sample_rel"]: audio_cnt += 1
        qav = bool(r["qa_verified"]) if has_qav else False
        if qav: qa_cert_cnt += 1

        top = r["top_cat"]
        if r["track"] == "3D_CHARACTER":
            char_count += 1
            char_mb += r["size_mb"]
        else:
            if top not in cat_stats:
                cat_stats[top] = {"count": 0, "mb": 0.0}
            cat_stats[top]["count"] += 1
            cat_stats[top]["mb"] += r["size_mb"]

        raw_gal = json.loads(r["gallery_imgs_json"] or "[]") if has_gal else []
        vision_status = str(r["vision_qa_status"] or "UNCHECKED") if "vision_qa_status" in r.keys() else "UNCHECKED"
        preview_rel = str(r["preview_rel"] or "")
        preview_rejected = vision_status.startswith("REJECT:") or vision_status == "NEEDS_REAL_PREVIEW"
        preview_rejection_reason = vision_status.split(":", 1)[1] if ":" in vision_status else vision_status
        # Filter every embedded image URL, not just the selected preview.
        gal_urls = []
        rejected_gallery_reasons = []
        for candidate_rel in raw_gal:
            if not candidate_rel:
                continue
            if preview_rejected and candidate_rel.replace("\\", "/") == preview_rel.replace("\\", "/"):
                continue
            ok_image, image_reason = _gallery_preview_check(candidate_rel, r["track"] or "", full_check=False)
            if ok_image:
                url = quote(candidate_rel, safe="/")
                if url not in gal_urls:
                    gal_urls.append(url)
            elif len(rejected_gallery_reasons) < 3:
                rejected_gallery_reasons.append(image_reason)
        thumb_ok, thumb_reason = _gallery_preview_check(preview_rel, r["track"] or "")
        if thumb_ok:
            integrity_ok, integrity_reason = _preview_integrity_check(preview_rel, r["track"] or "", r["name"] or "", r["path"] or "")
            if not integrity_ok:
                thumb_ok, thumb_reason = False, integrity_reason
        if preview_rejected:
            thumb_ok, thumb_reason = False, f"تم إخفاء المعاينة بعد رفض الفحص البصري: {preview_rejection_reason}"
        thumb_url = quote(preview_rel, safe="/") if thumb_ok else ""
        if thumb_ok:
            valid_preview_cnt += 1
            if thumb_url not in gal_urls:
                gal_urls.insert(0, thumb_url)
        else:
            rejected_preview_cnt += 1
        preview_issue = "" if thumb_ok else thumb_reason

        items.append({
            "id": r["asset_id"],
            "name": r["name"],
            "top": top,
            "sub": r["sub_cat"],
            "track": r["track"],
            "path": r["path"],
            "uri": path_to_uri(r["path"]),
            "mb": round(r["size_mb"], 2),
            "files": r["file_count"],
            "tags": json.loads(r["formats_json"] or "[]"),
            "rigged": bool(r["rigged"]),
            "qav": qav,
            "qa_status": vision_status,
            "preview_issue": preview_issue,
            "rejected_gallery_reasons": rejected_gallery_reasons,
            "res": r["max_tex_res"] or "",
            "audio": quote(r["audio_sample_rel"], safe="/") if r["audio_sample_rel"] else "",
            "dur": r["audio_duration_sec"] or 0,
            "thumb": thumb_url,
            "imgs": gal_urls,
            "score": r["score"],
            "status": r["status"],
            "missing": json.loads(r["missing_json"] or "[]"),
            "prep_sec": r["est_prep_sec"] or 0,
            "style": r["art_style"] or "",
            "themes": json.loads(r["themes_json"] or "[]"),
            "role": r["role"] or "",
            "ar": r["arabic_summary"] or "",
            "tech": (r["tech_desc"] or "") if has_rich else "",
            "sdesc": (r["style_desc"] or "") if has_rich else "",
            "sens": (r["sensory_desc"] or "") if has_rich else "",
            "ai": bool(r["hermes_enriched"]),
            "user_flagged": bool(r["user_flagged"]) if "user_flagged" in r.keys() else False,
            "flag_reason": (r["user_flag_reason"] or "") if "user_flag_reason" in r.keys() else "",
            "bot_locked": bool(r["manual_user_locked"]) if "manual_user_locked" in r.keys() else False,
        })

    for k in cat_stats:
        cat_stats[k]["gb"] = round(cat_stats[k]["mb"] / 1024.0, 2)
    cat_stats["__3D_CHARS__"] = {"count": char_count, "mb": char_mb, "gb": round(char_mb / 1024.0, 2)}

    data_json = json.dumps({
        "summary": {
            "total_gb": round(total_mb / 1024.0, 2),
            "total_items": len(items),
            "total_files": total_files,
            "rated5": rated5,
            "valid_previews": valid_preview_cnt,
            "rejected_previews": rejected_preview_cnt,
            "qa_cert": qa_cert_cnt,
            "near4": near4,
            "needs": needs,
            "rigged": rigged_cnt,
            "enriched": enriched_cnt,
            "audio": audio_cnt,
        },
        "cats": cat_stats,
        "items": items,
    }, ensure_ascii=False)
    # Prevent corrupt legacy metadata bytes from leaking as U+FFFD into the browser UI.
    data_json = data_json.replace("\ufffd", "")

    TEMPLATE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🎮 استوديو معرفة وجاهزية الأصول v4 — G:\Games-dev\Assets</title>
<style>
  :root {
    --bg: #0b1020; --surface: #131b2e; --card: #18233a;
    --border: rgba(148, 163, 184, 0.16); --text: #f1f5f9; --muted: #94a3b8;
    --accent: #38bdf8; --blue: #60a5fa; --amber: #f59e0b; --green: #22c55e; --red: #ef4444; --purple: #a78bfa;
    --shadow: 0 18px 44px rgba(0, 0, 0, 0.38), 0 1px 0 rgba(255, 255, 255, 0.05) inset;
    --shadow-card: 0 12px 30px rgba(0, 0, 0, 0.28);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'Segoe UI', Tahoma, system-ui, sans-serif;
    background: radial-gradient(circle at 20% 0%, #172542 0%, var(--bg) 55%);
    color: var(--text); min-height: 100vh; padding: 28px 28px 96px; line-height: 1.55;
  }
  .header, .controls, .folder-nav, .status-line, .grid, .load-more {
    max-width: 1440px; margin-inline: auto;
  }
  .header {
    background: var(--surface); border: 1px solid var(--border); border-radius: 24px;
    padding: 24px 28px; margin-bottom: 24px; box-shadow: var(--shadow);
  }
  .header-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px; margin-bottom: 20px; }
  .title h1 { font-size: 22px; font-weight: 800; color: #f8fafc; }
  .title p { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .top-actions { display: flex; gap: 10px; flex-wrap: wrap; }
  .action-pill {
    background: var(--card); border: 1px solid var(--border); color: var(--text);
    padding: 9px 16px; border-radius: 999px; font-size: 12.5px; font-weight: 700; cursor: pointer;
    transition-property: transform, opacity, background-color, border-color;
    transition-duration: 150ms; transition-timing-function: ease-out;
    -webkit-tap-highlight-color: transparent;
  }
  .action-pill:hover { border-color: var(--accent); transform: translateY(-2px); }
  .action-pill.cart { background: rgba(245,158,11,0.16); border-color: rgba(245,158,11,0.45); color: #fde68a; }
  .action-pill.prep { background: rgba(167,139,250,0.16); border-color: rgba(167,139,250,0.45); color: #ddd6fe; }
  .action-pill.qa { background: rgba(34,197,94,0.16); border-color: rgba(34,197,94,0.45); color: #bbf7d0; }

  .app-shell {
    display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: 20px;
    max-width: 1640px; margin: 0 auto; align-items: start;
  }
  .studio-sidebar {
    position: sticky; top: 18px; background: rgba(15, 23, 42, 0.88); backdrop-filter: blur(18px);
    border: 1px solid rgba(148, 163, 184, 0.16); border-radius: 22px; padding: 18px;
    box-shadow: 0 20px 50px rgba(0,0,0,0.45); display: flex; flex-direction: column; gap: 16px;
    max-height: calc(100vh - 36px); overflow-y: auto;
  }
  @media (max-width: 900px) {
    .app-shell { grid-template-columns: 1fr; }
    .studio-sidebar { position: static; max-height: none; overflow-y: visible; }
  }
  .brand-box { padding-bottom: 14px; border-bottom: 1px solid rgba(148,163,184,0.14); }
  .brand-box h1 {
    font-size: 17px; font-weight: 900; margin: 0;
    background: linear-gradient(135deg, #38bdf8, #818cf8, #34d399);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  }
  .brand-box p { font-size: 11.5px; color: var(--muted); margin-top: 4px; }
  .side-sec-lbl { font-size: 10.5px; font-weight: 800; color: #64748b; text-transform: uppercase; letter-spacing: 0.6px; margin-bottom: 6px; }
  .cat-bar { display: flex; flex-direction: column; gap: 6px; }
  .cat-pill {
    background: rgba(30, 41, 59, 0.45); border: 1px solid transparent; border-radius: 12px;
    padding: 9px 12px; cursor: pointer; display: flex; justify-content: space-between; align-items: center;
    transition: all 140ms ease-out;
  }
  .cat-pill:hover { background: rgba(56,189,248,0.12); border-color: rgba(56,189,248,0.3); }
  .cat-pill.active { background: linear-gradient(135deg, rgba(56,189,248,0.22), rgba(99,102,241,0.18)); border-color: rgba(56,189,248,0.55); box-shadow: 0 6px 18px rgba(56,189,248,0.14); }
  .cat-pill.char-pill.active { border-color: var(--purple); background: rgba(167,139,250,0.22); }
  .cat-pill .cname { font-size: 12.5px; font-weight: 700; }
  .cat-pill .cmeta { font-size: 10.5px; color: var(--muted); }
  .cat-pill .cbadge { background: rgba(2,6,23,0.55); padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 800; color: var(--accent); font-variant-numeric: tabular-nums; }
  .side-links { display: flex; flex-direction: column; gap: 6px; }
  .side-link {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 11px; border-radius: 11px; font-size: 12px; font-weight: 700;
    background: rgba(30,41,59,0.45); border: 1px solid rgba(148,163,184,0.12);
    color: var(--text); text-decoration: none; cursor: pointer; transition: all 140ms;
  }
  .side-link:hover { border-color: var(--accent); background: rgba(56,189,248,0.12); }
  .studio-main { min-width: 0; display: flex; flex-direction: column; gap: 16px; }
  .top-command-bar {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
    background: rgba(15, 23, 42, 0.85); backdrop-filter: blur(16px);
    padding: 12px 16px; border-radius: 20px; border: 1px solid rgba(148,163,184,0.16);
    box-shadow: 0 12px 32px rgba(0,0,0,0.35);
  }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 10px; font-variant-numeric: tabular-nums; }
  .kpi { background: rgba(15,23,42,0.75); border: 1px solid rgba(148,163,184,0.14); border-radius: 14px; padding: 11px 14px; }
  .kpi .val { font-size: 19px; font-weight: 800; color: var(--accent); }
  .kpi.green .val { color: var(--green); }
  .kpi.amber .val { color: var(--amber); }
  .kpi.purple .val { color: var(--purple); }
  .kpi.red .val { color: var(--red); }
  .kpi .lbl { font-size: 11px; color: var(--muted); margin-top: 2px; }

  .controls {
    display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 20px;
    background: var(--surface); padding: 14px 20px; border-radius: 24px; border: 1px solid var(--border);
    box-shadow: var(--shadow);
  }
  .search-pill-group {
    display: flex; align-items: center; flex: 1; min-width: 280px; gap: 8px;
    background: var(--bg); border: 1px solid var(--border); border-radius: 999px; padding: 4px 6px 4px 12px;
  }
  .search-pill-group:focus-within { border-color: var(--accent); }
  .search-pill-group .search-box {
    border: none; background: transparent; padding: 6px 8px; min-width: 0; flex: 1;
  }
  .search-pill-group .fbtn { border-radius: 999px; padding: 7px 14px; background: rgba(56,189,248,0.18); border-color: rgba(56,189,248,0.4); color: #bae6fd; }
  /* MODERN VISUAL FOLDER EXPLORER + BREADCRUMBS */
  .folder-nav {
    background: var(--surface); border: 1px solid var(--border); border-radius: 24px;
    padding: 16px 20px; margin-bottom: 20px; box-shadow: var(--shadow);
  }
  .info-modal-backdrop {
    position: fixed; inset: 0; background: rgba(5, 10, 20, 0.72); backdrop-filter: blur(8px);
    display: none; align-items: center; justify-content: center; z-index: 1200; padding: 24px;
  }
  .info-modal-backdrop.open { display: flex; }
  .info-modal-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 24px;
    max-width: 680px; width: 100%; max-height: 82vh; overflow-y: auto; padding: 24px 28px;
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55); overscroll-behavior: contain;
  }
  .info-modal-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; padding-bottom: 12px; border-bottom: 1px solid var(--border); }
  .info-modal-head h3 { font-size: 1.15rem; color: var(--accent); margin: 0; }
  .info-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .info-stat { background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 12px 14px; font-variant-numeric: tabular-nums; }
  .info-stat .iv { font-size: 1.25rem; font-weight: 800; color: var(--accent); }
  .info-stat .il { font-size: 0.78rem; color: var(--muted); margin-top: 2px; }
  .info-list { list-style: none; display: flex; flex-direction: column; gap: 8px; }
  .info-list li { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 10px 14px; font-size: 0.85rem; }
  .breadcrumb-bar {
    display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-bottom: 10px;
    font-size: 12px; color: var(--muted);
  }
  .bc-item {
    background: rgba(255,255,255,0.06); border: 1px solid var(--border); color: var(--text);
    padding: 4px 10px; border-radius: 8px; cursor: pointer; font-weight: 700; transition: all 0.14s;
  }
  .bc-item:hover { border-color: var(--accent); color: var(--accent); }
  .bc-item.current { background: rgba(56,189,248,0.18); border-color: var(--accent); color: #bae6fd; }
  .bc-sep { opacity: 0.45; font-weight: 800; }
  .folder-group-lbl { font-size: 11px; color: var(--muted); font-weight: 700; margin: 6px 0 6px; display: flex; align-items: center; gap: 6px; }
  .folder-chips { display: flex; flex-wrap: wrap; gap: 7px; max-height: 165px; overflow-y: auto; padding-bottom: 2px; }
  .fchip {
    display: inline-flex; align-items: center; gap: 7px; padding: 6px 11px; border-radius: 9px;
    background: rgba(21,29,46,0.92); border: 1px solid var(--border); border-right: 3px solid var(--chip-col, var(--accent));
    color: var(--text); font-size: 12px; font-weight: 700; cursor: pointer; transition: all 0.14s;
  }
  .fchip:hover { transform: translateY(-1px); border-color: var(--chip-col, var(--accent)); background: rgba(255,255,255,0.07); }
  .fchip.active { background: color-mix(in srgb, var(--chip-col, #38bdf8) 24%, #0c1220); border-color: var(--chip-col, var(--accent)); color: #fff; box-shadow: 0 0 12px color-mix(in srgb, var(--chip-col, #38bdf8) 25%, transparent); }
  .fchip.sub-lvl { font-size: 11.5px; font-weight: 600; padding: 5px 10px; border-right-width: 2px; opacity: 0.95; }
  .fchip .fcnt { background: rgba(0,0,0,0.35); padding: 1px 7px; border-radius: 99px; font-size: 10.5px; color: #cbd5e1; }
  .search-box {
    flex: 1; min-width: 210px; background: var(--bg); border: 1px solid var(--border);
    color: var(--text); padding: 8px 12px; border-radius: 9px; font-size: 13px; outline: none;
  }
  .search-box:focus { border-color: var(--accent); }
  select, .fbtn {
    background: var(--card); color: var(--text); border: 1px solid var(--border);
    padding: 7px 10px; border-radius: 8px; font-size: 12px; cursor: pointer; font-weight: 600;
    max-width: 240px; font-variant-numeric: tabular-nums;
    transition-property: transform, opacity, background-color, border-color;
    transition-duration: 150ms; transition-timing-function: ease-out;
    -webkit-tap-highlight-color: transparent;
  }
  .fbtn:active, .action-pill:active, .fchip:active { transform: scale(0.96); }
  .fbtn.active { background: var(--accent); color: #040812; border-color: var(--accent); }
  .fbtn.r5.active { background: var(--green); color: #04140d; border-color: var(--green); }
  .fbtn.r4.active { background: var(--amber); color: #1a0f02; border-color: var(--amber); }

  .status-line { display: flex; justify-content: space-between; color: var(--muted); font-size: 12px; margin-bottom: 12px; flex-wrap: wrap; gap: 8px; font-variant-numeric: tabular-nums; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(248px, 1fr)); gap: 16px; width: 100%; min-width: 0; }
  .card { min-width: 0; }
  .mosaic-2x2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(0, 1fr)); width: 100%; height: 100%; gap: 2px; background: #0b1120; overflow: hidden; }
  .mosaic-2x2 img { width: 100%; height: 100%; min-width: 0; min-height: 0; object-fit: cover; display: block; }
  .mosaic-empty { display: flex; align-items: center; justify-content: center; font-size: 28px; color: var(--muted); background: #131c31; min-width: 0; min-height: 0; }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 14px; overflow: hidden;
    display: flex; flex-direction: column; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    transition-property: transform, border-color; transition-duration: 150ms; transition-timing-function: ease-out;
  }
  @media (hover: hover) { .card:hover { transform: translateY(-2px); border-color: rgba(56,189,248,0.45); } }
  .card.in-cart { border-color: var(--amber); box-shadow: 0 0 14px rgba(245,158,11,0.18); }
  .card.img-flagged { border-color: var(--red); }

  /* FULL UNCROPPED DISPLAY (object-fit: contain) */
  .thumb-wrap {
    height: 185px; background: radial-gradient(circle at 50% 45%, #1c2840, #090e19); position: relative;
    display: flex; align-items: center; justify-content: center; overflow: hidden; padding: 6px;
  }
  .thumb-wrap img { max-width: 100%; max-height: 100%; width: auto; height: auto; object-fit: contain; cursor: pointer; border-radius: 6px; outline: 1px solid oklch(1 0 0 / 0.1); outline-offset: -1px; }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: 0.01ms !important; } }
  .placeholder-icon { font-size: 42px; opacity: 0.75; }
  .score-badge {
    position: absolute; top: 8px; left: 8px; font-size: 10.5px; font-weight: 800; padding: 3px 8px; border-radius: 99px;
    backdrop-filter: blur(6px);
  }
  .score-5 { background: rgba(16,185,129,0.28); border: 1px solid rgba(52,211,153,0.65); color: #6ee7b7; }
  .score-4 { background: rgba(245,158,11,0.25); border: 1px solid rgba(251,191,36,0.55); color: #fde68a; }
  .score-low { background: rgba(251,113,133,0.22); border: 1px solid rgba(251,113,133,0.5); color: #fda4af; }
  .rig-badge {
    position: absolute; top: 8px; right: 8px; font-size: 10px; font-weight: 800; padding: 3px 7px; border-radius: 99px;
    background: rgba(167,139,250,0.3); border: 1px solid rgba(167,139,250,0.65); color: #e9d5ff;
  }
  .multi-badge {
    position: absolute; bottom: 7px; left: 8px; font-size: 10px; font-weight: 800; padding: 2px 7px;
    border-radius: 6px; background: rgba(56,189,248,0.22); border: 1px solid rgba(56,189,248,0.45); color: #bae6fd; cursor: pointer;
  }
  .size-badge {
    position: absolute; bottom: 7px; right: 8px; font-size: 10px; font-weight: 700; padding: 2px 7px;
    border-radius: 6px; background: rgba(5,8,16,0.84); color: #e2e8f0; direction: ltr;
  }
  .card-body { padding: 12px 13px; flex: 1; display: flex; flex-direction: column; gap: 6px; }
  .card-title { font-size: 13.5px; font-weight: 700; color: var(--text); text-decoration: none; direction: ltr; text-align: left; word-break: break-word; }
  .card-title:hover { color: var(--accent); }
  .ar-desc { font-size: 12px; color: #cbd5e1; background: rgba(56,189,248,0.09); padding: 5px 8px; border-radius: 7px; border-right: 2px solid var(--accent); line-height: 1.45; }
  .missing-box { font-size: 11px; color: #fde68a; background: rgba(245,158,11,0.10); padding: 4px 8px; border-radius: 7px; }
  .card-sub { font-size: 11px; color: var(--muted); direction: ltr; text-align: left; word-break: break-all; }
  .tags { display: flex; flex-wrap: wrap; gap: 4px; direction: ltr; }
  .tag { font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 5px; background: rgba(56,189,248,0.14); color: #7dd3fc; }
  .tag.theme { background: rgba(52,211,153,0.14); color: #6ee7b7; }
  .tag.style { background: rgba(167,139,250,0.18); color: #d8b4fe; }
  audio { width: 100%; height: 28px; margin-top: 3px; filter: invert(0.88) hue-rotate(180deg); }
  .card-actions { display: flex; gap: 5px; margin-top: auto; padding-top: 8px; border-top: 1px solid var(--border); }
  .btn {
    flex: 1; text-align: center; text-decoration: none; background: rgba(56,189,248,0.14); color: var(--accent);
    border: 1px solid rgba(56,189,248,0.28); padding: 5px 6px; border-radius: 7px; font-size: 11px; font-weight: 700; cursor: pointer;
  }
  .btn:hover { background: var(--accent); color: #050810; }
  .btn.star { flex: 0 0 34px; background: rgba(245,158,11,0.14); color: #fde68a; border-color: rgba(245,158,11,0.35); }
  .btn.star.on { background: var(--amber); color: #090c12; }
  .btn.flag { flex: 0 0 34px; background: rgba(251,113,133,0.12); color: #fda4af; border-color: rgba(251,113,133,0.35); }
  .btn.flag.on { background: var(--red); color: #190408; }
  .btn.copy { background: rgba(255,255,255,0.06); color: var(--text); border-color: var(--border); }

  .drawer {
    display: none; position: fixed; top: 0; left: 0; width: 440px; max-width: 95vw; height: 100vh;
    background: #0d1320; border-right: 1px solid var(--border); z-index: 950; padding: 20px; overflow-y: auto;
    box-shadow: 10px 0 40px rgba(0,0,0,0.75);
  }
  .drawer.open { display: block; }
  .drawer h2 { font-size: 17px; margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; }
  .drawer-item { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 10px; margin-bottom: 8px; font-size: 12px; }
  .load-more { display: block; margin: 22px auto 0; padding: 11px 30px; background: linear-gradient(135deg, var(--accent), var(--purple)); color: #050810; font-weight: 800; border: none; border-radius: 11px; cursor: pointer; }

  /* MULTI-IMAGE LIGHTBOX */
  .lightbox { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.94); z-index: 999; flex-direction: column; align-items: center; justify-content: center; gap: 12px; padding: 20px; }
  .lightbox.open { display: flex; }
  .lb-stage { display: flex; align-items: center; justify-content: center; gap: 14px; max-width: 94vw; max-height: 82vh; }
  .lb-stage img { max-width: 82vw; max-height: 80vh; object-fit: contain; border-radius: 10px; background: #0c1220; }
  .lb-nav { background: rgba(255,255,255,0.12); color: #fff; border: 1px solid rgba(255,255,255,0.22); border-radius: 50%; width: 44px; height: 44px; font-size: 20px; cursor: pointer; }
  .lb-nav:hover { background: var(--accent); color: #050810; }
  .lb-bar { color: #cbd5e1; font-size: 13px; display: flex; gap: 14px; align-items: center; }
  .toast { position: fixed; bottom: 20px; right: 20px; background: var(--green); color: #04130c; font-weight: 800; padding: 10px 16px; border-radius: 9px; display: none; z-index: 1000; }
</style>
</head>
<body>

<nav aria-label="التنقل الموحّد للاستوديو" style="max-width:1640px;margin:0 auto 14px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 16px;background:#14171e;border:1px solid #252a35;border-radius:12px;font-size:13px;">
  <div style="font-weight:700;color:#f1f3f7;">استوديو Games-dev — مكتبة الأصول</div>
  <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:center;">
    <a href="http://127.0.0.1:8787/" style="color:#d6dce6;text-decoration:none;">الرئيسية</a>
    <span style="color:#ffffff;font-weight:700;border-bottom:1px solid #f1f3f7;padding-bottom:2px;">مكتبة الأصول</span>
    <a href="http://127.0.0.1:8787/#generation" style="color:#d6dce6;text-decoration:none;">مركز التوليد</a>
    <a href="http://127.0.0.1:8188/" target="_blank" style="color:#d6dce6;text-decoration:none;">ComfyUI</a>
  </div>
</nav>

<div class="app-shell">
  <aside class="studio-sidebar">
    <div class="brand-box">
      <h1>🎮 GAMES-DEV HUB v5</h1>
      <p>مكتبة أصول الألعاب الذكية • 360° + SigLIP 2 + txtai + Unity</p>
    </div>
    <div>
      <div class="side-sec-lbl">الأقسام الرئيسية</div>
      <div class="cat-bar" id="catBar"></div>
    </div>
    <div>
      <div class="side-sec-lbl">تصفية الجاهزية</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;">
        <button class="fbtn r5" id="btnR5" onclick="setReadiness('5')">\u062f\u0631\u062c\u0629 \u0645\u0633\u062c\u0644\u0629 5/5</button>
        <button class="fbtn r4" id="btnR4" onclick="setReadiness('4')">\u062f\u0631\u062c\u0629 \u0645\u0633\u062c\u0644\u0629 4/5</button>
        <button class="fbtn" id="btnRlow" onclick="setReadiness('low')">🟠 ≤3/5</button>
        <button class="fbtn" id="btnRig" onclick="toggleRigOnly()">\U0001f9b4 \u0645\u0631\u064a\u0651\u062c</button>
      </div>
    </div>
    <div>
      <div class="side-sec-lbl">التنقل الموحّد للاستوديو</div>
      <div class="side-links">
        <a class="side-link" href="http://127.0.0.1:8787/" target="_blank"><span>الرئيسية — الاستوديو الموحّد</span><span>↗</span></a>
        <a class="side-link" href="http://127.0.0.1:8787/#generation" target="_blank"><span>مركز التوليد</span><span>↗</span></a>
        <a class="side-link" href="http://127.0.0.1:8188/" target="_blank"><span>فتح ComfyUI</span><span>↗</span></a>
        <a class="side-link" href="/ARCHITECTURE_VISUAL.html" target="_blank"><span>المخطط البصري</span><span>↗</span></a>
        <button class="side-link" onclick="showLibraryHealth()"><span>صحة المكتبة والفهرس</span><span>›</span></button>
        <button class="side-link" onclick="showOperationHistory()"><span>سجل العمليات</span><span>›</span></button>
        <button class="side-link" onclick="showLogDiagnosis()"><span>تشخيص الأعطال</span><span>›</span></button>
        <button class="side-link" onclick="openPreviewReviewQueue()"><span>مراجعة المعاينات المقترحة</span><span>???</span></button>
        <button class="side-link" onclick="openAgentReportModal()"><span>تقرير التصوير</span><span>›</span></button>
      </div>
    </div>
  </aside>

  <main class="studio-main">
    <div class="top-command-bar">
      <div class="search-pill-group">
        <input class="search-box" id="searchInput" type="text" placeholder="ابحث بالاسم أو المعنى (عربي أو إنجليزي) مثل: خوذة تكتيكية، مسدس، موسيقى معركة..." />
        <button class="fbtn" id="btnFTS5" onclick="runFTS5Search()" title="بحث فوري FTS5 عبر SQLite">⚡ FTS5</button>
        <button class="fbtn" id="btnSemantic" style="background:rgba(167,139,250,0.22);border-color:rgba(167,139,250,0.45);color:#e9d5ff;" onclick="runSemanticSearch()" title="بحث دلالي بالمعنى عبر txtai + FAISS">🧠 بحث دلالي</button>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <button class="fbtn" id="btnResetSmartFilter" style="display:none;border-color:var(--amber);color:var(--amber);" onclick="clearSmartFilter()">✖ إلغاء الفلتر</button>
        <select id="sortSelect">
          <option value="score">\u0623\u0639\u0644\u0649 \u062f\u0631\u062c\u0629 \u0645\u0633\u062c\u0644\u0629 (\u0644\u064a\u0633\u062a \u0627\u0639\u062a\u0645\u0627\u062f\u064b\u0627)</option>
          <option value="size">الأكبر حجماً</option>
          <option value="name">أبجدياً</option>
        </select>
        <button class="action-pill qa" onclick="toggleDrawer('qaDrawer')">🕵️ QA (<span id="qaIssueCnt">0</span>)</button>
        <button class="action-pill prep" onclick="toggleDrawer('prepDrawer')">🔧 أولويات (<span id="prepCnt">0</span>)</button>
        <button class="action-pill cart" onclick="toggleDrawer('cartDrawer')">⭐ سلة Unity (<span id="cartCnt">0</span>)</button>
      </div>
    </div>

    <div class="kpis" id="kpis"></div>
    <div class="status-line" style="margin-top:-12px;margin-bottom:14px;border-color:rgba(245,158,11,.35);color:#fde68a;">
      &#x62A;&#x646;&#x628;&#x64A;&#x647;: &#x62F;&#x631;&#x62C;&#x629; 5/5 &#x647;&#x64A; &#x642;&#x64A;&#x645;&#x629; &#x645;&#x633;&#x62C;&#x644;&#x629; &#x641;&#x64A; &#x642;&#x627;&#x639;&#x62F;&#x629; &#x627;&#x644;&#x628;&#x64A;&#x627;&#x646;&#x627;&#x62A; &#x648;&#x644;&#x64A;&#x633;&#x62A; &#x634;&#x647;&#x627;&#x62F;&#x629; &#x62C;&#x648;&#x62F;&#x629;. &#x627;&#x644;&#x627;&#x639;&#x62A;&#x645;&#x627;&#x62F; &#x627;&#x644;&#x62D;&#x642;&#x64A;&#x642;&#x64A; &#x64A;&#x638;&#x647;&#x631; &#x641;&#x642;&#x637; &#x639;&#x646;&#x62F; &#x648;&#x62C;&#x648;&#x62F; &#x627;&#x62C;&#x62A;&#x64A;&#x627;&#x632; QA. &#x627;&#x644;&#x635;&#x648;&#x631; &#x627;&#x644;&#x62A;&#x64A; &#x644;&#x627; &#x62A;&#x62C;&#x62A;&#x627;&#x632; &#x641;&#x62D;&#x635; &#x627;&#x644;&#x645;&#x644;&#x641; &#x62A;&#x64F;&#x62E;&#x641;&#x649; &#x645;&#x646; &#x627;&#x644;&#x628;&#x637;&#x627;&#x642;&#x627;&#x62A;.
    </div>

    <div class="folder-nav" id="folderNav" style="margin-bottom:0;">
      <div class="breadcrumb-bar" id="breadcrumbBar"></div>
      <div id="folderExplorerBody"></div>
    </div>

    <div class="status-line" style="margin-bottom:0;">
      <span id="resultCount">...</span>
      <span>💡 اضغط أي بطاقة لمعاينة 3D تفاعلية 360° + قصّ الصور + تصحيح التصنيف (SigLIP 2)</span>
    </div>

    <div class="grid" id="grid"></div>
    <button class="load-more" id="loadMoreBtn" style="display:none;">عرض المزيد</button>
  </main>
</div>

<div class="drawer" id="qaDrawer">
  <h2><span>🕵️ عميل فحص الصور المدمج (In-Page QA)</span><button class="fbtn" onclick="toggleDrawer('qaDrawer')">✕</button></h2>
  <p style="font-size:12px;color:var(--muted);margin-bottom:10px;">يفحص الصور تلقائياً داخل الصفحة لاكتشاف الروابط المكسورة، الصور الصغيرة جداً، أو العناصر الثلاثية بلا معاينة، بالإضافة لما تبلّغ عنه بزر 🚩:</p>
  <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;">
    <button class="btn" onclick="runInPageImageAudit()">🔄 فحص الصور المعروضة الآن</button>
    <button class="btn" style="background:rgba(52,211,153,0.18);border-color:rgba(52,211,153,0.5);color:#a7f3d0;" onclick="runAutoFixPreviews()">🔧 إصلاح الصور الناقصة والتالفة تلقائياً (F3D)</button>
    <button class="btn copy" onclick="exportFixQueue()">💾 تصدير fix_previews_queue.json</button>
  </div>
  <div id="qaSummary" class="drawer-item" style="border-color:rgba(52,211,153,0.4);"></div>
  <div id="qaList"></div>
</div>

<div class="drawer" id="prepDrawer">
  <h2><span>🔧 أولويات التجهيز (4/5 → 5/5)</span><button class="fbtn" onclick="toggleDrawer('prepDrawer')">✕</button></h2>
  <div id="prepList"></div>
</div>

<div class="drawer" id="cartDrawer">
  <h2><span>⭐ سلة المشروع (Project Cart)</span><button class="fbtn" onclick="toggleDrawer('cartDrawer')">✕</button></h2>
  <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap;">
    <button class="btn" style="background:linear-gradient(135deg,#10b981,#06b6d4);color:#04130c;" onclick="exportCartToUnity()">🎮 تصدير إلى Unity (glTFast)</button>
    <button class="btn copy" onclick="exportCart()">💾 JSON</button>
    <button class="btn copy" onclick="clearCart()">🗑️ تفريغ</button>
  </div>
  <div id="cartList"></div>
</div>

<div class="lightbox" id="lightbox" onclick="if(event.target.id==='lightbox') closeLightbox()">
  <div class="lb-stage">
    <button class="lb-nav" id="lbPrev" onclick="stepLightbox(-1)">❯</button>
    <img id="lightboxImg" src="" />
    <button class="lb-nav" id="lbNext" onclick="stepLightbox(1)">❮</button>
  </div>
  <div class="lb-bar">
    <span id="lbTitle" style="font-weight:700;direction:ltr;"></span>
    <span id="lbCounter"></span>
    <button class="fbtn" onclick="closeLightbox()">✕ إغلاق</button>
  </div>
</div>
<div class="toast" id="toast">✅ تم!</div>

<script>
const DATA = __DATA_JSON__;
const CAT_META = {
  "ALL": { label: "🌟 الكل", icon: "🗂️" },
  "__3D_CHARS__": { label: "شخصيات 3D", icon: "👤", special: true },
  "__3D_HUMANOIDS__": { label: "شخصيات بشرية", icon: "🧍", special: true },
  "__3D_CREATURES__": { label: "حيوانات ومخلوقات", icon: "🐾", special: true },
  "__3D_OTHER_CHARS__": { label: "شخصيات أخرى", icon: "🧩", special: true },
  "02_3D_Assets": { label: "كل مجسمات 3D", icon: "🧊" },
  "01_2D_Assets": { label: "أصول 2D", icon: "🎨" },
  "04_Audio_Music": { label: "صوتيات", icon: "🎵" },
  "05_Textures_Materials": { label: "خامات PBR", icon: "🧱" },
  "03_Animations_Rigging": { label: "تحريك وريغ", icon: "🏃" },
  "06_Engine_Packages_Tools": { label: "حزم وخرائط", icon: "🛠️" }
};

let activeCat = "ALL", activeGroup = "ALL", activeSub = "ALL", activeReadiness = "ALL", rigOnly = false, aiOnly = false, visibleLimit = 60;
const FOLDER_COLORS = ["#38bdf8", "#a78bfa", "#34d399", "#f59e0b", "#fb7185", "#2dd4bf", "#f472b6", "#818cf8"];
function colorForKey(k) {
  let h = 0; for (let i = 0; i < k.length; i++) h = (h * 31 + k.charCodeAt(i)) >>> 0;
  return FOLDER_COLORS[h % FOLDER_COLORS.length];
}
const CREATURE_NAME_RE = /\b(animal|animals|creature|creatures|monster|monsters|beast|dragon|wolf|fox|bear|cow|chick|deer|fish|dog|cat|rat|raccoon|horse|bird|spider|troll|goblin|orc|skeleton|zombie|dinosaur|lizard|snake|serpent|shark|boar|pig|sheep|goat|crab|octopus|bat|bunny|rabbit|pet|pets|insect|bug|mammal|owl|eagle|tiger|lion|elephant|camel|frog|toad|turtle|whale|demon|undead)\b/i;
const HUMANOID_NAME_RE = /\b(human|woman|man|male|female|cowboy|cowgirl|warrior|soldier|hero|superhero|knight|assassin|villager|npc|police|agent|fighter|trooper|mercenary|pilot|ninja|samurai|pirate)\b/i;
function characterKind(it) {
  if (it.track !== "3D_CHARACTER") return "";
  const name = String(it.name || "");
  const sub = String(it.sub || "");
  if (CREATURE_NAME_RE.test(name) || (/05_Creatures_Animals_Monsters|Pets_and_Buddies|Animals_Pack/i.test(sub) && !HUMANOID_NAME_RE.test(name))) return "creature";
  if (HUMANOID_NAME_RE.test(name) || /01_Superheroes_Marvel|01_Military_Tactical|02_Military_Tactical|02_SciFi_Mecha_Cyberpunk|04_Fantasy_RPG_Anime/i.test(sub)) return "humanoid";
  return "other";
}
function itemsForVirtualCategory(key) {
  return DATA.items.filter(it => matchesVirtualCategory(it, key));
}
function matchesVirtualCategory(it, key) {
  if (key === "__3D_CHARS__") return it.track === "3D_CHARACTER";
  if (key === "__3D_HUMANOIDS__") return characterKind(it) === "humanoid";
  if (key === "__3D_CREATURES__") return characterKind(it) === "creature";
  if (key === "__3D_OTHER_CHARS__") return characterKind(it) === "other";
  return false;
}
const MATERIAL_FAMILY_META = {
  "02_Stone_Concrete_Bricks_Tiles": { label: "حجر وخرسانة وبلاط", icon: "🪨" },
  "04_Metal_Chainmail_Industrial": { label: "معادن وحديد وصناعي", icon: "⚙️" },
  "05_Fabric_Leather_Carpet_Paper": { label: "أقمشة وجلود وورق", icon: "🧵" },
  "01_Wood_Bark_Wicker": { label: "خشب ولحاء وخيزران", icon: "🪵" },
  "03_Asphalt_Roads_Urban": { label: "أسفلت وطرق حضرية", icon: "🛣️" },
  "06_Surface_Imperfections_Misc": { label: "تفاصيل سطحية وخدوش", icon: "✨" },
  "AI_Generated_PBR_Pack": { label: "خامات PBR مولّدة (AI)", icon: "🤖" },
  "02_HDRI_Skies": { label: "سماوات وإضاءة HDRI", icon: "🌤️" },
  "02_Decals_Overlays": { label: "ملصقات وتأثيرات Decals", icon: "🏷️" },
  "01_PBR_Surfaces": { label: "حزم خامات عامة", icon: "📦" }
};
function cleanFolderLabel(s) {
  if (MATERIAL_FAMILY_META[s]) return MATERIAL_FAMILY_META[s].label;
  return s.replace(/^0\d_/, "").replace(/_/g, " ");
}
function getItemGroupAndPack(it) {
  const parts = (it.sub || "").split("/").filter(Boolean);
  if (it.top === "05_Textures_Materials") {
    if (!parts.length) return { grp: "01_PBR_Surfaces", pack: "" };
    if (parts[0] === "01_PBR_Surfaces" && parts.length >= 2) {
      const sub2 = parts[1];
      if (/^(gold_|corrugated_iron|Metal)/i.test(sub2)) {
        return { grp: "04_Metal_Chainmail_Industrial", pack: sub2 };
      }
      return { grp: sub2, pack: parts.length >= 3 ? parts[parts.length - 1] : "" };
    }
    return { grp: parts[0], pack: parts.length >= 2 ? parts[parts.length - 1] : "" };
  }
  if (!parts.length) return { grp: "(عام)", pack: "" };
  const grp = parts[0];
  const pack = parts.length >= 2 ? parts[parts.length - 1] : "";
  return { grp, pack };
}
let cart = new Set(JSON.parse(localStorage.getItem("asset_cart_v3") || "[]"));
let flaggedImgs = new Set(JSON.parse(localStorage.getItem("asset_flagged_imgs_v4") || "[]"));
let brokenImgIds = new Set();
let lbImages = [], lbIdx = 0, lbName = "";

const s = DATA.summary;
document.getElementById("prepCnt").textContent = s.near4;
document.getElementById("kpis").innerHTML = `
  <div class="kpi"><div class="val">${s.total_gb} GB</div><div class="lbl">${s.total_items} أصل (${s.total_files.toLocaleString()} ملف)</div></div>
  <div class="kpi green"><div class="val">${s.qa_cert}</div><div class="lbl">\u{1f6e1} \u0623\u0635\u0648\u0644 \u0627\u062c\u062a\u0627\u0632\u062a \u0627\u0639\u062a\u0645\u0627\u062f QA \u0627\u0644\u0641\u0639\u0644\u064a</div></div>
  <div class="kpi green"><div class="val">${s.rated5}</div><div class="lbl">\u2705 \u062f\u0631\u062c\u0629 \u0645\u0633\u062c\u0644\u0629 5/5 \u2014 \u0644\u064a\u0633\u062a \u0627\u0639\u062a\u0645\u0627\u062f \u062c\u0648\u062f\u0629</div></div>
  <div class="kpi amber"><div class="val">${s.valid_previews}</div><div class="lbl">\u{1f5bc} \u0645\u0639\u0627\u064a\u0646\u0627\u062a \u0627\u062c\u062a\u0627\u0632\u062a \u0641\u062d\u0635 \u0627\u0644\u0645\u0644\u0641</div></div>
  <div class="kpi red"><div class="val">${s.rejected_previews}</div><div class="lbl">\u26a0 \u0645\u0639\u0627\u064a\u0646\u0627\u062a \u0645\u062e\u0641\u064a\u0629 \u0648\u062a\u062d\u062a\u0627\u062c \u0645\u0631\u0627\u062c\u0639\u0629</div></div>
  <div class="kpi purple"><div class="val">${s.rigged}</div><div class="lbl">\u{1f9b4} \u0634\u062e\u0635\u064a\u0627\u062a \u0630\u0627\u062a \u0647\u064a\u0643\u0644 \u062a\u062d\u0631\u064a\u0643</div></div>
`;

function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.style.display = "block";
  setTimeout(() => t.style.display = "none", 1900);
}

function renderCats() {
  const keys = ["ALL", "__3D_CHARS__", "__3D_HUMANOIDS__", "__3D_CREATURES__", "__3D_OTHER_CHARS__", "02_3D_Assets", "01_2D_Assets", "04_Audio_Music", "05_Textures_Materials", "06_Engine_Packages_Tools"];
  const homeItems = DATA.items.filter(x => x.top !== "03_Animations_Rigging" && x.top !== "05_Textures_Materials");
  const homeCnt = homeItems.length;
  const homeGb = (homeItems.reduce((a, x) => a + (x.mb || 0), 0) / 1024).toFixed(1);
  document.getElementById("catBar").innerHTML = keys.map(k => {
    const m = CAT_META[k];
    const virtualItems = m.special ? itemsForVirtualCategory(k) : null;
    const cnt = k === "ALL" ? homeCnt : (m.special ? virtualItems.length : (DATA.cats[k]?.count || 0));
    const gb = k === "ALL" ? homeGb : (m.special ? (virtualItems.reduce((a, x) => a + (x.mb || 0), 0) / 1024).toFixed(1) : (DATA.cats[k]?.gb || 0));
    return `<div class="cat-pill ${m.special?'char-pill':''} ${activeCat===k?'active':''}" onclick="setCat('${k}')">
      <div><div class="cname">${m.icon} ${m.label}</div><div class="cmeta">${gb} GB</div></div>
      <div class="cbadge">${cnt}</div>
    </div>`;
  }).join("");
}

function populateSubCats() {
  // Build modern 2-level Color-Coded Visual Folder Explorer + Breadcrumbs
  const catLbl = CAT_META[activeCat]?.label || "الكل";
  let bcHtml = `<span style="opacity:.7;">📍 المسار:</span>
    <button class="bc-item ${activeCat==='ALL'?'current':''}" onclick="setCat('ALL')">🌟 الكل</button>`;
  if (activeCat !== "ALL") {
    bcHtml += `<span class="bc-sep">‹</span><button class="bc-item ${activeGroup==='ALL'?'current':''}" onclick="setGroup('ALL')">${CAT_META[activeCat]?.icon||''} ${catLbl}</button>`;
  }
  if (activeGroup !== "ALL") {
    bcHtml += `<span class="bc-sep">‹</span><button class="bc-item ${activeSub==='ALL'?'current':''}" onclick="setSub('ALL')">📂 ${cleanFolderLabel(activeGroup)}</button>`;
  }
  if (activeSub !== "ALL") {
    bcHtml += `<span class="bc-sep">‹</span><span class="bc-item current">📦 ${cleanFolderLabel(activeSub)}</span>`;
  }
  document.getElementById("breadcrumbBar").innerHTML = bcHtml;

  // When in "ALL", show ONLY the 6 active visual library sections (Animations deferred to Unity track)
  if (activeCat === "ALL") {
    const topKeys = ["__3D_CHARS__", "__3D_HUMANOIDS__", "__3D_CREATURES__", "__3D_OTHER_CHARS__", "02_3D_Assets", "01_2D_Assets", "04_Audio_Music", "05_Textures_Materials", "06_Engine_Packages_Tools"];
    let bodyHtml = `<div class="folder-group-lbl">🗂️ الأقسام الرئيسية (6) — اختر قسماً لتصفح مجلداته الداخلية:</div><div class="folder-chips">`;
    for (const k of topKeys) {
      const m = CAT_META[k];
      const cnt = CAT_META[k].special ? itemsForVirtualCategory(k).length : (DATA.cats[k]?.count || 0);
      const col = colorForKey(k);
      bodyHtml += `<div class="fchip" style="--chip-col:${col}" onclick="setCat('${k}')">${m.icon} ${m.label} <span class="fcnt">${cnt}</span></div>`;
    }
    bodyHtml += `</div>`;
    document.getElementById("folderExplorerBody").innerHTML = bodyHtml;
    return;
  }

  const pool = DATA.items.filter(it => {
    if (CAT_META[activeCat]?.special) return matchesVirtualCategory(it, activeCat);
    if (activeCat === "02_3D_Assets") return it.top === "02_3D_Assets" && it.track !== "3D_CHARACTER";
    return it.top === activeCat;
  });

  const grpMap = new Map();
  const packMap = new Map();
  for (const it of pool) {
    const { grp, pack } = getItemGroupAndPack(it);
    grpMap.set(grp, (grpMap.get(grp) || 0) + 1);
    if (activeGroup !== "ALL" && grp === activeGroup && pack && pack !== grp) {
      packMap.set(pack, (packMap.get(pack) || 0) + 1);
    }
  }

  // Level 1: Color-coded Main Subfolder Chips (sorted cleanly numerically/alphabetically!)
  const sortedGrps = [...grpMap.entries()].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }));
  let bodyHtml = `<div class="folder-group-lbl">🗂️ المجلدات داخل ${CAT_META[activeCat]?.icon||''} ${catLbl} (${sortedGrps.length}) — اضغط أي مجلد للتصفية الفورية:</div><div class="folder-chips">`;
  bodyHtml += `<div class="fchip ${activeGroup==='ALL'?'active':''}" style="--chip-col:#94a3b8" onclick="setGroup('ALL')">✨ الكل <span class="fcnt">${pool.length}</span></div>`;
  for (const [g, cnt] of sortedGrps) {
    const col = colorForKey(g);
    const escG = g.replace(/'/g, "\\'");
    bodyHtml += `<div class="fchip ${activeGroup===g?'active':''}" style="--chip-col:${col}" onclick="setGroup('${escG}')">📁 ${cleanFolderLabel(g)} <span class="fcnt">${cnt}</span></div>`;
  }
  bodyHtml += `</div>`;

  // Level 2: Inner Pack Chips (appear automatically when a main folder is selected!)
  if (activeGroup !== "ALL" && packMap.size > 0) {
    const sortedPacks = [...packMap.entries()].sort((a, b) => b[1] - a[1]);
    const gCol = colorForKey(activeGroup);
    bodyHtml += `<div class="folder-group-lbl" style="margin-top:10px;">📦 الحزم الداخلية داخل <b style="color:${gCol}">${cleanFolderLabel(activeGroup)}</b> (${sortedPacks.length}):</div><div class="folder-chips">`;
    bodyHtml += `<div class="fchip sub-lvl ${activeSub==='ALL'?'active':''}" style="--chip-col:${gCol}" onclick="setSub('ALL')">الكل</div>`;
    for (const [pk, cnt] of sortedPacks) {
      const escPk = pk.replace(/'/g, "\\'");
      bodyHtml += `<div class="fchip sub-lvl ${activeSub===pk?'active':''}" style="--chip-col:${gCol}" onclick="setSub('${escPk}')">📦 ${cleanFolderLabel(pk)} <span class="fcnt">${cnt}</span></div>`;
    }
    bodyHtml += `</div>`;
  }
  document.getElementById("folderExplorerBody").innerHTML = bodyHtml;
}

function setCat(c) { activeCat = c; activeGroup = "ALL"; activeSub = "ALL"; visibleLimit = 60; renderCats(); populateSubCats(); renderGrid(); }
function setGroup(g) { activeGroup = (activeGroup === g && g !== "ALL") ? "ALL" : g; activeSub = "ALL"; visibleLimit = 60; populateSubCats(); renderGrid(); }
function setSub(s) { activeSub = (activeSub === s && s !== "ALL") ? "ALL" : s; visibleLimit = 60; populateSubCats(); renderGrid(); }
function setReadiness(r) {
  activeReadiness = (activeReadiness === r) ? "ALL" : r;
  document.getElementById("btnR5").classList.toggle("active", activeReadiness === "5");
  document.getElementById("btnR4").classList.toggle("active", activeReadiness === "4");
  document.getElementById("btnRlow").classList.toggle("active", activeReadiness === "low");
  visibleLimit = 60; renderGrid();
}
function toggleRigOnly() { rigOnly = !rigOnly; document.getElementById("btnRig").classList.toggle("active", rigOnly); visibleLimit = 60; renderGrid(); }
function toggleAIOnly() { aiOnly = !aiOnly; document.getElementById("btnAI").classList.toggle("active", aiOnly); visibleLimit = 60; renderGrid(); }

function toggleCart(id) {
  if (cart.has(id)) cart.delete(id); else cart.add(id);
  localStorage.setItem("asset_cart_v3", JSON.stringify([...cart]));
  updateCartUI(); renderGrid();
}
const FLAG_REASON_LABELS = {
  PREVIEW_BAD: "صورة خاطئة / إعادة رندر",
  COLOR_TEXTURE: "إكساء / ألوان خاطئة",
  SCALE_AXIS: "مقياس أو زاوية خاطئة",
  CORRUPT_FORMAT: "ملف تالف / أرشيف",
  WRONG_CATEGORY: "تصنيف أو اسم خاطئ",
};
let flaggedReasons = JSON.parse(localStorage.getItem("asset_flagged_reasons_v5") || "{}");

function submitFlagReason(id, reason) {
  if (!reason) return;
  const isClear = reason === "CLEAR_FLAG";
  if (isClear) {
    flaggedImgs.delete(id);
    delete flaggedReasons[id];
  } else {
    flaggedImgs.add(id);
    flaggedReasons[id] = reason;
  }
  const item = DATA.items.find(x => x.id === id);
  if (item) { item.user_flagged = !isClear; item.flag_reason = isClear ? "" : reason; }
  localStorage.setItem("asset_flagged_imgs_v4", JSON.stringify([...flaggedImgs]));
  localStorage.setItem("asset_flagged_reasons_v5", JSON.stringify(flaggedReasons));
  fetch("http://127.0.0.1:8765/api/flag", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: id, flagged: !isClear, reason: isClear ? "" : reason })
  }).catch(() => {});
  updateQACount(); renderGrid();
  toast(isClear ? "تمت إزالة البلاغ بنجاح" : ("تم حفظ الحالة: " + (FLAG_REASON_LABELS[reason] || reason)));
}

function toggleFlagImg(id) {
  submitFlagReason(id, flaggedImgs.has(id) ? "CLEAR_FLAG" : "PREVIEW_BAD");
}
function clearCart() { cart.clear(); localStorage.setItem("asset_cart_v3", "[]"); updateCartUI(); renderGrid(); }
function exportCart() {
  const selected = DATA.items.filter(x => cart.has(x.id));
  const blob = new Blob([JSON.stringify({ count: selected.length, items: selected }, null, 2)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "selection.json"; a.click();
  toast("✅ تم تصدير selection.json!");
}
function exportCartToUnity() {
  const ids = [...cart];
  if (!ids.length) { toast("⚠️ السلة فارغة — أضف أصولاً بالضغط على ⭐ أولاً"); return; }
  toast("🎮 جاري تصدير " + ids.length + " أصل إلى UnityAssetLab/Assets/StudioImport...");
  fetch("http://127.0.0.1:8765/api/export-unity", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_ids: ids })
  })
  .then(r => r.json())
  .then(d => {
    if (d.ok) {
      openStudioInfoModal("🎮 تم التصدير إلى Unity (glTFast)", `
        <div class="info-grid">
          <div class="info-stat"><div class="iv">${d.exported_count}</div><div class="il">أصول تم تصديرها</div></div>
          <div class="info-stat"><div class="iv">${d.failed_count}</div><div class="il">أصول فشلت</div></div>
        </div>
        <div style="font-size:12px;color:#94a3b8;margin-bottom:10px;direction:ltr;">📁 ${d.unity_dir}</div>
        <ul class="info-list">${(d.exported || []).map(x => `<li>✅ <b>${x.name}</b> — ${x.files} ملف</li>`).join("")}</ul>
      `);
    } else toast("⚠️ فشل التصدير: " + (d.error || ""));
  })
  .catch(() => toast("⚠️ خادم المكتبة غير متصل"));
}
function reclassifyAssetSigLIP(assetId) {
  if (!assetId) return;
  toast("🧠 جاري إعادة تصنيف الأصل بواسطة SigLIP 2 (CUDA)...");
  fetch("http://127.0.0.1:8765/api/reclassify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: assetId })
  })
  .then(r => r.json())
  .then(d => {
    if (d.ok) {
      const it = DATA.items.find(x => x.id === assetId);
      if (it && d.updated_themes) { it.themes = d.updated_themes; renderGrid(); }
      toast("✅ SigLIP 2: " + (d.classification?.top_role || (d.updated_themes || []).join(", ")));
    } else toast("⚠️ " + (d.error || "فشل التصنيف"));
  })
  .catch(() => toast("⚠️ تعذر الاتصال بالخادم"));
}
function runHunyuanPaintAsset(assetId) {
  if (!assetId) return;
  toast("🎨 جاري إرسال المجسم إلى Hunyuan3D-2.1 Paint (ComfyUI 8188)...");
  fetch("http://127.0.0.1:8765/api/hunyuan-paint", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: assetId })
  })
  .then(r => r.json())
  .then(d => {
    if (d.ok) toast("✅ اكتمل الإكساء 360° PBR (" + (d.elapsed_sec || 0) + "s) وحُفظ ملف GLB في مجلد الأصل!");
    else toast("⚠️ Hunyuan3D-Paint: " + (d.error || "تعذر التنفيذ"));
  })
  .catch(() => toast("⚠️ تعذر الاتصال بخادم المعرض أو ComfyUI"));
}
function runRemeshUVAsset(assetId) {
  if (!assetId) return;
  toast("⚡ جاري تحسين UV والمضلعات (xatlas + trimesh)...");
  fetch("http://127.0.0.1:8765/api/remesh-uv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: assetId, max_faces: 50000 })
  })
  .then(r => r.json())
  .then(d => {
    if (d.ok) toast("✅ xatlas: " + d.new_faces + " وجه | " + d.output_kb + " KB");
    else toast("⚠️ xatlas: " + (d.error || "تعذر التحسين"));
  })
  .catch(() => toast("⚠️ تعذر الاتصال بالخادم"));
}

// IN-PAGE IMAGE QA AGENT
function onImgError(id, el) {
  brokenImgIds.add(id);
  el.style.display = "none";
  updateQACount();
}
function updateQACount() {
  const missing3D = DATA.items.filter(x => (x.track === "3D_CHARACTER" || x.track === "3D_ASSET") && !x.thumb).length;
  document.getElementById("qaIssueCnt").textContent = brokenImgIds.size + flaggedImgs.size + missing3D;
}
async function runInPageImageAudit() {
  const imgs = Array.from(document.querySelectorAll(".thumb-wrap img"));
  if (!imgs.length) {
    toast("ℹ️ لا توجد صور معروضة حالياً للفحص.");
    return;
  }
  toast(`🕵️ جاري فحص ${imgs.length} صورة معروضة...`);
  let ok = 0, tiny = 0, broken = 0;
  for (const img of imgs) {
    const id = img.dataset.id;
    const src = img.getAttribute("src");
    if (!src) { broken++; if (id) brokenImgIds.add(id); continue; }
    if (img.complete && img.naturalWidth > 0) {
      if (img.naturalWidth < 120 || img.naturalHeight < 120) { tiny++; if (id) flaggedImgs.add(id); }
      else { ok++; }
    } else {
      await new Promise(resolve => {
        const probe = new Image();
        probe.onload = () => {
          if (probe.naturalWidth < 120 || probe.naturalHeight < 120) { tiny++; if (id) flaggedImgs.add(id); }
          else { ok++; }
          resolve();
        };
        probe.onerror = () => { broken++; if (id) brokenImgIds.add(id); resolve(); };
        probe.src = src;
      });
    }
  }
  localStorage.setItem("asset_flagged_imgs_v4", JSON.stringify([...flaggedImgs]));
  updateQACount(); renderQADrawer(ok, tiny, broken);
  toast(`✅ اكتمل الفحص: ${ok} سليمة | ${broken} مكسورة | ${tiny} صغيرة جداً`);
}
async function runAutoFixPreviews() {
  toast("🔧 جاري تشغيل الإصلاح التلقائي للصور التالفة والناقصة عبر F3D...");
  try {
    const r = await fetch("http://127.0.0.1:8787/api/jobs/qa-audit-fix", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_fix: 5 })
    });
    const j = await r.json();
    if (!j.id) { toast("⚠️ تعذر بدء الإصلاح"); return; }
    const iv = setInterval(async () => {
      const sr = await fetch("http://127.0.0.1:8787/api/jobs/" + encodeURIComponent(j.id));
      const d = await sr.json();
      document.getElementById("qaSummary").innerHTML = `<div><b>🔧 ${d.stage_ar || "جاري الإصلاح..."} (${d.progress || 0}%)</b></div>`;
      if (d.status === "done" || d.status === "error") {
        clearInterval(iv);
        toast(d.status === "done" ? "✅ " + d.stage_ar : "⚠️ " + d.stage_ar);
      }
    }, 1200);
  } catch (e) {
    toast("⚠️ تأكد من تشغيل لوحة التحكم على 8787");
  }
}
function renderQADrawer(ok = null, tiny = null, broken = null) {
  const missing3D = DATA.items.filter(x => (x.track === "3D_CHARACTER" || x.track === "3D_ASSET") && !x.thumb);
  const flaggedList = DATA.items.filter(x => flaggedImgs.has(x.id) || brokenImgIds.has(x.id));
  document.getElementById("qaSummary").innerHTML = `
    <div><b>📊 ملخص الفحص الآلي:</b></div>
    <div style="margin-top:4px;color:#cbd5e1;">
      • 3D بدون معاينة حالياً: <b>${missing3D.length}</b><br>
      • صور مبلّغ عنها (🚩) أو مكسورة: <b>${flaggedList.length}</b>
      ${ok !== null ? `<br>• آخر فحص حي للبطاقات الظاهرة: <b>${ok}</b> سليمة، <b>${broken}</b> مكسورة، <b>${tiny}</b> صغيرة` : ""}
    </div>`;
  const combined = [...flaggedList, ...missing3D.filter(m => !flaggedImgs.has(m.id))].slice(0, 60);
  document.getElementById("qaList").innerHTML = combined.map(x => `
    <div class="drawer-item">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span style="font-weight:700;direction:ltr;">${x.name}</span>
        <span style="color:${flaggedImgs.has(x.id)?'var(--red)':'var(--amber)'};font-size:11px;">${flaggedImgs.has(x.id)?'🚩 مبلّغ عنها':'🖼️ بلا صورة'}</span>
      </div>
      <div style="color:var(--muted);font-size:11px;margin-top:3px;direction:ltr;">${x.track} • ${x.sub}</div>
    </div>`).join("");
}
function exportFixQueue() {
  const ids = new Set([...flaggedImgs, ...brokenImgIds]);
  DATA.items.forEach(x => { if ((x.track === "3D_CHARACTER" || x.track === "3D_ASSET") && !x.thumb) ids.add(x.id); });
  const queue = DATA.items.filter(x => ids.has(x.id)).map(x => ({ id: x.id, name: x.name, track: x.track, path: x.path, reason: flaggedImgs.has(x.id) ? "USER_FLAGGED_BAD_PREVIEW" : "MISSING_OR_BROKEN_PREVIEW" }));
  const blob = new Blob([JSON.stringify({ count: queue.length, queue }, null, 2)], { type: "application/json" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "fix_previews_queue.json"; a.click();
  toast(`💾 تم تصدير fix_previews_queue.json (${queue.length} عنصر)`);
}

function updateCartUI() {
  document.getElementById("cartCnt").textContent = cart.size;
  const sel = DATA.items.filter(x => cart.has(x.id));
  document.getElementById("cartList").innerHTML = sel.length ? sel.map(x => `
    <div class="drawer-item">
      <div style="font-weight:700;direction:ltr;text-align:left;">${x.name}</div>
      <div style="color:var(--muted);margin:3px 0;">${x.score}/5 • ${x.mb} MB • ${x.track}</div>
      <button class="fbtn" onclick="toggleCart('${x.id}')">إزالة</button>
    </div>`).join("") : "<p style='color:var(--muted);font-size:13px;'>السلة فارغة.</p>";
}
function renderPrepQueue() {
  const q = DATA.items.filter(x => x.score === 4).sort((a, b) => a.prep_sec - b.prep_sec || b.mb - a.mb).slice(0, 60);
  document.getElementById("prepList").innerHTML = q.map(x => `
    <div class="drawer-item">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span style="font-weight:700;direction:ltr;">${x.name}</span>
        <span style="color:var(--amber);font-weight:800;">~${x.prep_sec}s</span>
      </div>
      <div style="color:#fde68a;margin-top:4px;">النقص: ${x.missing.join(" • ") || "يحتاج فحص QA"}</div>
      <div style="color:var(--muted);font-size:11px;margin-top:3px;direction:ltr;">${x.sub} (${x.mb} MB)</div>
    </div>`).join("");
}
function toggleDrawer(id) {
  const d = document.getElementById(id);
  const open = !d.classList.contains("open");
  document.querySelectorAll(".drawer").forEach(x => x.classList.remove("open"));
  if (open) {
    d.classList.add("open");
    if (id === "prepDrawer") renderPrepQueue();
    if (id === "cartDrawer") updateCartUI();
    if (id === "qaDrawer") renderQADrawer();
  }
}

function copyPath(p) { navigator.clipboard.writeText(p).then(() => toast("✅ تم نسخ المسار!")); }

// MULTI-IMAGE LIGHTBOX
function openGalleryLightbox(id) {
  const it = DATA.items.find(x => x.id === id);
  if (!it || !it.imgs.length) return;
  lbImages = it.imgs; lbIdx = 0; lbName = it.name;
  updateLightboxView();
  document.getElementById("lightbox").classList.add("open");
}
function stepLightbox(dir) {
  if (!lbImages.length) return;
  lbIdx = (lbIdx + dir + lbImages.length) % lbImages.length;
  updateLightboxView();
}
function updateLightboxView() {
  document.getElementById("lightboxImg").src = lbImages[lbIdx];
  document.getElementById("lbTitle").textContent = lbName;
  document.getElementById("lbCounter").textContent = `صورة ${lbIdx + 1} من ${lbImages.length}`;
  const multi = lbImages.length > 1;
  document.getElementById("lbPrev").style.visibility = multi ? "visible" : "hidden";
  document.getElementById("lbNext").style.visibility = multi ? "visible" : "hidden";
}
function closeLightbox() { document.getElementById("lightbox").classList.remove("open"); }
document.addEventListener("keydown", e => {
  if (!document.getElementById("lightbox").classList.contains("open")) return;
  if (e.key === "Escape") closeLightbox();
  if (e.key === "ArrowLeft") stepLightbox(1);
  if (e.key === "ArrowRight") stepLightbox(-1);
});

let smartFilterIds = null;
let smartFilterLabel = "";

function renderGrid() {
  const q = document.getElementById("searchInput").value.trim().toLowerCase();
  const sort = document.getElementById("sortSelect").value;
  let list = DATA.items.filter(it => {
    if (it.top === "03_Animations_Rigging") return false;
    if (activeCat === "ALL" && !q && !smartFilterIds && it.top === "05_Textures_Materials") return false;
    if (smartFilterIds && !smartFilterIds.has(it.id)) return false;
    if (CAT_META[activeCat]?.special && !matchesVirtualCategory(it, activeCat)) return false;
    if (activeCat === "02_3D_Assets" && (it.top !== "02_3D_Assets" || it.track === "3D_CHARACTER")) return false;
    if (activeCat !== "ALL" && !CAT_META[activeCat]?.special && activeCat !== "02_3D_Assets" && it.top !== activeCat) return false;
    if (activeGroup !== "ALL" || activeSub !== "ALL") {
      const gp = getItemGroupAndPack(it);
      if (activeGroup !== "ALL" && gp.grp !== activeGroup) return false;
      if (activeSub !== "ALL" && gp.pack !== activeSub) return false;
    }
    if (activeReadiness === "5" && it.score !== 5) return false;
    if (activeReadiness === "4" && it.score !== 4) return false;
    if (activeReadiness === "low" && it.score > 3) return false;
    if (rigOnly && !it.rigged) return false;
    if (aiOnly && !it.ai) return false;
    if (q && !smartFilterIds) {
      const hay = (it.name + " " + it.sub + " " + it.track + " " + it.ar + " " + it.tech + " " + it.sdesc + " " + it.sens + " " + it.style + " " + it.role + " " + it.themes.join(" ") + " " + it.tags.join(" ")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  // Grouped Material Families View when browsing 05_Textures_Materials top-level
  if (activeCat === "05_Textures_Materials" && activeGroup === "ALL" && !q && !smartFilterIds && activeReadiness === "ALL") {
    const famMap = new Map();
    for (const it of list) {
      const { grp } = getItemGroupAndPack(it);
      if (!famMap.has(grp)) famMap.set(grp, []);
      famMap.get(grp).push(it);
    }
    const fams = [...famMap.entries()].sort((a, b) => b[1].length - a[1].length);
    document.getElementById("resultCount").textContent = `عرض ${fams.length} مجموعات خامات متشابهة (${list.length} خامة) — اضغط أي مجموعة لاستعراض عناصرها`;
    document.getElementById("grid").innerHTML = fams.map(([grp, items]) => {
      const meta = MATERIAL_FAMILY_META[grp] || { label: cleanFolderLabel(grp), icon: "🧱" };
      const totalMb = items.reduce((a, x) => a + (x.mb || 0), 0);
      const sizeText = totalMb >= 1024 ? (totalMb / 1024).toFixed(2) + " GB" : Math.round(totalMb) + " MB";
      const thumbs = items.filter(x => x.thumb).slice(0, 4).map(x => x.thumb);
      const escG = grp.replace(/'/g, "\\'");
      const mosaicCells = [0, 1, 2, 3].map(i => thumbs[i] ? `<img src="${thumbs[i]}" loading="lazy" />` : `<div class="mosaic-empty">${meta.icon}</div>`).join("");
      return `<div class="card" style="cursor:pointer;" onclick="setGroup('${escG}')">
        <div class="thumb-wrap">
          <div class="mosaic-2x2">${mosaicCells}</div>
          <span class="score-badge score-5">🧱 ${items.length} خامة</span>
          <span class="size-badge">${sizeText}</span>
        </div>
        <div class="card-body">
          <div class="card-title">${meta.icon} ${meta.label}</div>
          <div class="ar-desc">مجموعة متكاملة تضم ${items.length} خامة ونسيج PBR متشابهة جاهزة للاستخدام والإكساء.</div>
          <div class="card-actions" style="margin-top:auto;">
            <button class="btn" style="flex:1;justify-content:center;" onclick="event.stopPropagation();setGroup('${escG}')">📂 استعراض المجموعة (${items.length})</button>
          </div>
        </div>
      </div>`;
    }).join("");
    document.getElementById("loadMoreBtn").style.display = "none";
    return;
  }

  if (sort === "size") list.sort((a, b) => b.mb - a.mb);
  else if (sort === "score") list.sort((a, b) => (b.qav ? 1 : 0) - (a.qav ? 1 : 0) || b.score - a.score || b.mb - a.mb);
  else list.sort((a, b) => a.name.localeCompare(b.name));

  document.getElementById("resultCount").textContent = (smartFilterLabel ? `${smartFilterLabel} • ` : "") + `عرض ${Math.min(visibleLimit, list.length)} من أصل ${list.length} عنصر`;

  document.getElementById("grid").innerHTML = list.slice(0, visibleLimit).map(it => {
    const kind = characterKind(it);
    const roleConflict = it.track === "3D_CHARACTER" && /vehicle|car|aircraft|building|architecture|melee weapon|firearm|small prop|furniture|container|tool|texture|sound|audio/i.test(String(it.role || ""));
    const icon = it.track === "3D_CHARACTER" ? (kind === "creature" ? "🐾" : (kind === "humanoid" ? "👤" : "🧩")) : (CAT_META[it.top]?.icon || "📦");
    const scCls = it.score === 5 ? "score-5" : (it.score === 4 ? "score-4" : "score-low");
    const scTxt = it.qav ? "🛡️ 5/5 QA" : (it.score === 5 ? "✅ 5/5" : (it.score === 4 ? "🟡 4/5" : `🟠 ${it.score}/5`));
    const sizeText = it.mb >= 1024 ? (it.mb / 1024).toFixed(2) + " GB" : it.mb + " MB";
    const escP = it.path.replace(/\\/g, "\\\\").replace(/'/g, "\\'");
    const inC = cart.has(it.id);
    const isFl = flaggedImgs.has(it.id);
    const curReason = flaggedReasons[it.id] || it.flag_reason || (isFl ? "PREVIEW_BAD" : "");

    return `<div class="card ${inC?'in-cart':''} ${isFl?'img-flagged':''}" data-bot-locked="${it.bot_locked?1:0}">
      <div class="thumb-wrap" onclick="openManualEditor('${it.id}')" style="cursor:pointer;" title="افتح محرر الأصل لمراجعة الصور والمعاينة">
        ${it.thumb ? `<img src="${it.thumb}" data-id="${it.id}" loading="lazy" onerror="onImgError('${it.id}', this)" />` : `<div class="placeholder-icon">${icon}<small style="display:block;font-size:10px;color:#fbbf24;">${it.preview_issue || "لا توجد معاينة موثوقة"}</small></div>`}
        <span class="score-badge ${scCls}" title="${it.qav ? 'اعتماد QA مسجل' : 'درجة قاعدة البيانات فقط'}">${it.qav ? "اجتاز QA" : `درجة ${it.score}/5 — غير معتمد`}</span>
        ${it.rigged ? `<span class="rig-badge">🦴 Rigged</span>` : ""}
        ${it.imgs.length > 1 ? `<span class="multi-badge">🖼️ ${it.imgs.length} صور</span>` : ""}
        <span class="size-badge">${sizeText}</span>
      </div>
      <div class="card-body">
        <a class="card-title" href="javascript:void(0)" onclick="openManualEditor('${it.id}')">${it.name}</a>
        ${it.ar ? `<div class="ar-desc">${it.ar}</div>` : ""}
        ${it.preview_issue ? `<div class="missing-box">&#x26A0; &#x623;&#x64F;&#x62E;&#x641;&#x64A;&#x62A; &#x627;&#x644;&#x645;&#x639;&#x627;&#x64A;&#x646;&#x629;: ${it.preview_issue}</div>` : ""}
        ${it.missing.length ? `<div class="missing-box">⚠️ ${it.missing[0]}</div>` : ""}
        <div class="card-sub">${it.sub} • ${it.files} ملف ${it.res ? "• " + it.res : ""}</div>
        <div class="card-sub" style="color:${it.qav ? "#6ee7b7" : (String(it.qa_status||"").startsWith("CORRUPT") ? "#fda4af" : "#fbbf24")};">حالة الفحص: ${it.qav ? "معتمد QA" : (String(it.qa_status||"").startsWith("CORRUPT") ? "تعذر الاستيراد / ملف تالف" : (it.qa_status === "PASS" ? "اجتاز الفحص المرئي" : "لم يُفحص بعد"))}</div>
        <div class="tags">
          ${it.tags.map(t => `<span class="tag">${t}</span>`).join("")}
          ${it.style ? `<span class="tag style">${it.style}</span>` : ""}
          ${roleConflict ? `<span class="tag" title="الدور المحفوظ يتعارض مع مسار الأصل؛ يحتاج مراجعة">⚠️ راجع التصنيف</span>` : (it.role ? `<span class="tag style">${it.role}</span>` : "")}
          ${it.themes.map(th => `<span class="tag theme">${th}</span>`).join("")}
        </div>
        ${it.audio ? `<audio controls preload="none" src="${it.audio}"></audio>` : ""}
        <div class="card-actions">
          <button class="btn" onclick="openAssetFolder('${it.id}', '${escP}')">📂 فتح المجلد</button>
          <select class="btn flag ${isFl?'on':''}" onchange="submitFlagReason('${it.id}', this.value);" title="حدد حالة أو مشكلة الأصل" style="flex:1;min-width:120px;padding:6px 8px;cursor:pointer;">
            <option value="" ${!curReason?'selected':''}>بلاغ مشكلة...</option>
            <option value="PREVIEW_BAD" ${curReason==='PREVIEW_BAD'?'selected':''}>صورة خاطئة / إعادة رندر</option>
            <option value="COLOR_TEXTURE" ${curReason==='COLOR_TEXTURE'?'selected':''}>إكساء / ألوان خاطئة</option>
            <option value="SCALE_AXIS" ${curReason==='SCALE_AXIS'?'selected':''}>مقياس أو زاوية خاطئة</option>
            <option value="CORRUPT_FORMAT" ${curReason==='CORRUPT_FORMAT'?'selected':''}>ملف تالف / أرشيف</option>
            <option value="WRONG_CATEGORY" ${curReason==='WRONG_CATEGORY'?'selected':''}>تصنيف أو اسم خاطئ</option>
            ${isFl ? `<option value="CLEAR_FLAG">✅ إزالة البلاغ (تم الحل)</option>` : ``}
          </select>
          <button class="btn star ${inC?'on':''}" onclick="toggleCart('${it.id}')" title="إضافة لسلة المشروع">⭐</button>
        </div>
      </div>
    </div>`;
  }).join("");

  const btn = document.getElementById("loadMoreBtn");
  btn.style.display = list.length > visibleLimit ? "block" : "none";
  btn.textContent = `عرض المزيد (${list.length - visibleLimit} متبقي)`;
}

document.getElementById("searchInput").addEventListener("input", () => { visibleLimit = 60; renderGrid(); });
document.getElementById("sortSelect").addEventListener("change", renderGrid);
document.getElementById("loadMoreBtn").addEventListener("click", () => { visibleLimit += 60; renderGrid(); });

DATA.items.forEach(it => {
  if (it.user_flagged) {
    flaggedImgs.add(it.id);
    if (it.flag_reason && !flaggedReasons[it.id]) flaggedReasons[it.id] = it.flag_reason;
  }
});

function openStudioInfoModal(title, bodyHtml) {
  let modal = document.getElementById("studioInfoModal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "studioInfoModal";
    modal.className = "info-modal-backdrop";
    modal.onclick = (e) => { if (e.target === modal) modal.classList.remove("open"); };
    modal.innerHTML = `<div class="info-modal-box">
      <div class="info-modal-head"><h3 id="studioInfoTitle"></h3><button class="fbtn" onclick="document.getElementById('studioInfoModal').classList.remove('open')">✕ إغلاق</button></div>
      <div id="studioInfoBody"></div>
    </div>`;
    document.body.appendChild(modal);
  }
  document.getElementById("studioInfoTitle").textContent = title;
  document.getElementById("studioInfoBody").innerHTML = bodyHtml;
  modal.classList.add("open");
}
document.addEventListener("keydown", e => {
  if (e.key === "Escape") document.getElementById("studioInfoModal")?.classList.remove("open");
});

function clearSmartFilter() {
  smartFilterIds = null;
  smartFilterLabel = "";
  document.getElementById("btnResetSmartFilter").style.display = "none";
  visibleLimit = 60;
  renderGrid();
}

async function runSemanticSearch() {
  const q = document.getElementById("searchInput").value.trim();
  if (!q) { toast("اكتب وصفاً للبحث الموحّد أولاً"); return; }
  toast("🧠 جاري البحث الهجين الموحد (FTS5 + txtai + Scene BM25/RRF)...");
  fetch(STUDIO_API + "/api/search?mode=hybrid&q=" + encodeURIComponent(q) + "&limit=60")
    .then(r => r.json())
    .then(d => {
      if (!d.ok) { toast("⚠️ " + (d.error || "تعذر البحث الموحّد")); return; }
      smartFilterIds = new Set(d.ids || []);
      const eng = (d.engines_used || []).join("+") || "hybrid";
      smartFilterLabel = `🧠 بحث موحّد [${eng}] (${d.count} نتيجة لـ "${q}")`;
      document.getElementById("btnResetSmartFilter").style.display = "inline-flex";
      visibleLimit = 60;
      renderGrid();
      toast(`🧠 تم العثور على ${d.count} أصل (${eng})`);
    })
    .catch(() => toast("⚠️ خادم المكتبة غير متصل"));
}
async function runFTS5Search() {
  const q = document.getElementById("searchInput").value.trim();
  if (!q) { toast("⚠️ اكتب كلمة بحث أولاً في صندوق البحث"); return; }
  toast("⚡ جاري البحث عبر المحرك الموحد (FTS5)...");
  try {
    const r = await fetch(STUDIO_API + "/api/search?mode=fts5&q=" + encodeURIComponent(q) + "&limit=80");
    const d = await r.json();
    if (!d.ok) { toast("❌ " + (d.error || "خطأ في FTS5")); return; }
    smartFilterIds = new Set(d.ids || []);
    smartFilterLabel = `⚡ نتائج FTS5 لـ "${q}" (${d.count})`;
    document.getElementById("btnResetSmartFilter").style.display = "inline-flex";
    visibleLimit = 80;
    renderGrid();
  } catch (e) { toast("❌ تعذر الاتصال بسيرفر الاستوديو"); }
}

async function findSimilarVisual(assetId) {
  toast("🔍 جاري البحث عن الأصول المشابهة بصرياً بـ CLIP...");
  try {
    const r = await fetch(STUDIO_API + "/api/similar-visual?asset_id=" + encodeURIComponent(assetId) + "&limit=16");
    const d = await r.json();
    if (!d.ok) { toast("❌ " + (d.error || "تعذر البحث البصري")); return; }
    smartFilterIds = new Set(d.ids || []);
    smartFilterLabel = `🔍 مشابه بصرياً لـ "${d.name || assetId}" (${d.count})`;
    document.getElementById("btnResetSmartFilter").style.display = "inline-flex";
    visibleLimit = 60;
    renderGrid();
  } catch (e) { toast("❌ تعذر الاتصال بسيرفر الاستوديو"); }
}

async function showLibraryHealth() {
  try {
    const r = await fetch(STUDIO_API + "/api/library-health");
    const d = await r.json();
    if (!d.ok) { toast("❌ خطأ في قراءة صحة المكتبة"); return; }
    const a = d.audit || {};
    openStudioInfoModal("🏥 صحة المكتبة والفهرس", `
      <div class="info-grid">
        <div class="info-stat"><div class="iv">${d.db_total ?? 0}</div><div class="il">إجمالي الأصول</div></div>
        <div class="info-stat"><div class="iv" style="color:var(--green)">${a.loose_category_models ?? 0}</div><div class="il">موديلات سائبة</div></div>
        <div class="info-stat"><div class="iv">${a.empty_dirs ?? 0}</div><div class="il">مجلدات فارغة</div></div>
        <div class="info-stat"><div class="iv" style="color:${d.fts5_db_exists?'var(--green)':'var(--red)'}">${d.fts5_db_exists ? "نشط" : "معطل"}</div><div class="il">فهرس FTS5</div></div>
        <div class="info-stat"><div class="iv" style="color:${d.clip_db_exists?'var(--green)':'var(--red)'}">${d.clip_db_exists ? "نشط" : "معطل"}</div><div class="il">فهرس CLIP</div></div>
      </div>
    `);
  } catch (e) { toast("❌ تأكد من تشغيل studio_gallery_server.py"); }
}

async function showOperationHistory() {
  try {
    const r = await fetch(STUDIO_API + "/api/history");
    const d = await r.json();
    if (!d.ok) { toast("❌ تعذر قراءة السجل"); return; }
    const rows = (d.events || []).slice(0, 10).map(ev =>
      `<li><b style="color:var(--accent)">[${ev.status || "OK"}]</b> ${ev.task || ev.action || "عملية"} — <span style="color:var(--muted)">${ev.reason || ""}</span></li>`
    ).join("");
    openStudioInfoModal("📜 سجل عمليات الاستوديو", `<ul class="info-list">${rows || "<li>لا توجد عمليات مسجلة بعد</li>"}</ul>`);
  } catch (e) { toast("❌ تعذر الاتصال بسيرفر الاستوديو"); }
}

async function showLogDiagnosis() {
  try {
    const r = await fetch(STUDIO_API + "/api/analyze-logs");
    const d = await r.json();
    if (!d.ok) { toast("❌ تعذر تحليل السجلات"); return; }
    const b = d.backlog || {};
    const defs = (d.top_defects || []).map(x => `<li><b>${x.status}</b>: <span style="color:var(--amber)">${x.count}</span></li>`).join("");
    openStudioInfoModal("🧠 تشخيص الاستوديو والأعطال", `
      <div class="info-grid">
        <div class="info-stat"><div class="iv" style="color:var(--red)">${b.user_flagged ?? 0}</div><div class="il">مُبلّغ عنها</div></div>
        <div class="info-stat"><div class="iv" style="color:var(--amber)">${b.near4 ?? 0}</div><div class="il">أولوية 4/5</div></div>
        <div class="info-stat"><div class="iv">${b.needs ?? 0}</div><div class="il">ناقص ≤3/5</div></div>
      </div>
      <h4 style="margin:12px 0 8px;color:var(--muted);font-size:0.85rem;">أبرز أعطال الصور المسجلة:</h4>
      <ul class="info-list">${defs || "<li>لا توجد أعطال مسجلة</li>"}</ul>
    `);
  } catch (e) { toast("❌ تعذر الاتصال بسيرفر الاستوديو"); }
}

async function showLearnings() {
  try {
    const r = await fetch(STUDIO_API + "/api/learnings");
    const d = await r.json();
    const info = d.data || {};
    const rules = (info.learned_rules || []).map(x => `<li>${x.rule}</li>`).join("");
    openStudioInfoModal("🎓 ملف التعلّم والقيود", `
      <div class="info-grid">
        <div class="info-stat"><div class="iv">${info.locked_assets_count || 0}</div><div class="il">الأصول المقفولة يدوياً</div></div>
        <div class="info-stat"><div class="iv" style="color:var(--amber)">${info.user_flagged_count || 0}</div><div class="il">الأصول المبلّغ عنها</div></div>
      </div>
      <h4 style="margin:12px 0 8px;color:var(--muted);font-size:0.85rem;">القواعد المتعلَّمة:</h4>
      <ul class="info-list">${rules || "<li>لا توجد قواعد إضافية بعد</li>"}</ul>
    `);
  } catch (e) { toast("❌ تعذر قراءة ملف التعلّم"); }
}

async function cycleColorTag(assetId) {
  const choices = ["جاهز للعبة", "يحتاج إكساء", "مفضل Mixamo", "مراجعة"];
  const picked = prompt("🏷️ اختر وسماً للأصل (اكتب الرقم 1-4):\\n1 = جاهز للعبة\\n2 = يحتاج إكساء\\n3 = مفضل Mixamo\\n4 = مراجعة");
  if (!picked) return;
  const idx = parseInt(picked.trim(), 10) - 1;
  const tag = choices[idx] || picked.trim();
  try {
    const r = await fetch(STUDIO_API + "/api/tags", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ asset_id: assetId, tag })
    });
    const d = await r.json();
    if (d.ok) toast(`🏷️ الوسوم الحالية: ${(d.tags || []).join(" • ") || "بدون"}`);
  } catch (e) { toast("❌ تعذر حفظ الوسم"); }
}

function openCmdK() {
  const inp = prompt("⌘ لوحة الأوامر السريعة (Ctrl+K)\\nاكتب رقم أو نص بحث:\\n1 = صحة المكتبة\\n2 = سجل العمليات\\n3 = عرض ≤3/5 (Needs)\\n4 = بحث FTS5 عن النص الحالي\\nأو اكتب كلمة بحث مباشرة:");
  if (inp === null) return;
  const v = inp.trim();
  if (v === "1") showLibraryHealth();
  else if (v === "2") showOperationHistory();
  else if (v === "3") setReadiness("low");
  else if (v === "4") runFTS5Search();
  else if (v) { document.getElementById("searchInput").value = v; runFTS5Search(); }
}

document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    openCmdK();
  }
});

renderCats(); populateSubCats(); updateCartUI(); updateQACount(); renderGrid();
</script>

<!-- Manual Asset Folder Browser & Crop/Local Editor Modal -->
<div id="manualEditorModal" style="display:none;position:fixed;inset:0;background:rgba(9,12,18,0.88);z-index:9999;align-items:center;justify-content:center;padding:20px;">
  <div style="background:#111827;border:1px solid #334155;border-radius:18px;max-width:960px;width:100%;max-height:92vh;overflow:auto;padding:20px;color:#e2e8f0;direction:rtl;">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px;">
      <h3 id="meTitle" style="margin:0;font-size:16px;">معاينة الأصل والملفات والاقتصاص</h3>
      <div style="display:flex;gap:8px;align-items:center;">
        <button id="meTabImg" class="btn" style="flex:0 0 auto;padding:6px 12px;" onclick="switchModalTab('img')">🖼️ الصور والاقتصاص</button>
        <button id="meTab3D" class="btn copy" style="flex:0 0 auto;padding:6px 12px;" onclick="switchModalTab('3d')">🧊 معاينة 3D تفاعلية 360°</button>
        <button class="btn copy" style="flex:0 0 auto;padding:7px 14px;" onclick="closeManualEditor()">✕ إغلاق</button>
      </div>
    </div>
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:12px;background:#0f172a;padding:10px 12px;border-radius:12px;border:1px solid #1e293b;">
      <div id="meFolder" style="font-size:12px;color:#94a3b8;word-break:break-all;direction:ltr;text-align:left;flex:1;min-width:180px;"></div>
      <button class="btn copy" style="flex:0 0 auto;padding:7px 11px;" onclick="reclassifyAssetSigLIP(meState.assetId)">🧠 SigLIP 2</button>
      <button class="btn copy" style="flex:0 0 auto;padding:7px 11px;border-color:rgba(167,139,250,0.45);color:#ddd6fe;" onclick="runHunyuanPaintAsset(meState.assetId)">🎨 إكساء 360° AI</button>
      <button class="btn copy" style="flex:0 0 auto;padding:7px 11px;border-color:rgba(245,158,11,0.45);color:#fde68a;" onclick="runRemeshUVAsset(meState.assetId)">⚡ تحسين UV</button>
      <button class="btn" style="flex:0 0 auto;padding:7px 11px;background:linear-gradient(135deg,#10b981,#06b6d4);color:#04130c;" onclick="cart.add(meState.assetId);exportCartToUnity()">🎮 تصدير Unity</button>
      <button class="btn" style="flex:0 0 auto;padding:7px 12px;" onclick="openAssetFolder(meState.assetId)">📂 فتح المجلد</button>
    </div>
    <div id="me3DContainer" style="display:none;background:#0b1120;border:1px solid #334155;border-radius:14px;padding:12px;margin-bottom:10px;">
      <div id="me3DStatus" style="font-size:12px;color:#94a3b8;margin-bottom:8px;">جاري تحميل العارض ثلاثي الأبعاد (Online3DViewer)...</div>
      <div id="me3DViewport" style="width:100%;height:420px;border-radius:10px;overflow:hidden;background:#0f172a;"></div>
    </div>
    <div id="meImgContainer" style="display:grid;grid-template-columns:260px 1fr;gap:14px;">
      <div>
        <div style="font-size:12px;font-weight:700;margin-bottom:6px;">صور المجلد (اضغط للاختيار)</div>
        <div style="margin-bottom:10px;">
          <input id="meLocalFile" type="file" accept="image/*" style="display:none;" onchange="loadLocalFileImg(this)" />
          <button class="btn copy" style="width:100%;justify-content:center;padding:7px 10px;" onclick="document.getElementById('meLocalFile').click()">🖼️ رفع صورة معاينة بديلة</button>
        </div>
        <div id="meImageList" style="display:grid;grid-template-columns:1fr 1fr;gap:6px;max-height:250px;overflow:auto;"></div>
        <div style="font-size:12px;font-weight:700;margin:10px 0 6px;">ملفات الأصل داخل المجلد</div>
        <div id="meFileList" style="font-size:11px;color:#94a3b8;max-height:130px;overflow:auto;direction:ltr;text-align:left;"></div>
      </div>
      <div>
        <canvas id="meCanvas" width="512" height="384" style="width:100%;max-width:512px;background:#697b98;border:1px solid #475569;border-radius:10px;cursor:grab;"></canvas>
        <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;font-size:12px;align-items:center;">
          <button class="btn copy" style="flex:0 0 auto;" onclick="stepZoom(-0.15)">🔍-</button>
          <label style="display:flex;align-items:center;gap:6px;">تكبير <input id="meZoom" type="range" min="0.4" max="4.0" step="0.05" value="1" oninput="onZoomSlider(this.value)"> <span id="meZoomVal">1.00x</span></label>
          <button class="btn copy" style="flex:0 0 auto;" onclick="stepZoom(0.15)">🔍+</button>
          <button class="btn copy" style="flex:0 0 auto;" onclick="resetPanZoom()">إعادة ضبط</button>
          <button class="btn" style="background:#10b981;color:#052e16;font-weight:700;" onclick="saveManualEdit()">💾 حفظ وتثبيت الصورة</button>
        </div>
        <div style="font-size:11px;color:#94a3b8;margin-top:6px;">اسحب الصورة لتحريكها داخل الإطار (512×384) واستخدم عجلة الفأرة أو شريط التكبير.</div>
      </div>
    </div>
  </div>
</div>

<!-- Studio Image Agent Live Report Modal -->
<div id="agentReportModal" style="display:none;position:fixed;inset:0;background:rgba(9,12,18,0.88);z-index:9999;align-items:center;justify-content:center;padding:20px;">
  <div style="background:#111827;border:1px solid #334155;border-radius:12px;max-width:860px;width:100%;max-height:90vh;overflow:auto;padding:18px;color:#e2e8f0;direction:rtl;">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
      <h3 style="margin:0;font-size:16px;">📊 تقرير عميل التصوير والذاكرة طويلة الأمد</h3>
      <div style="display:flex;gap:8px;">
        <button class="btn copy" onclick="openAgentReportModal()">🔄 تحديث</button>
        <button class="btn copy" onclick="document.getElementById('agentReportModal').style.display='none'">✕ إغلاق</button>
      </div>
    </div>
    <div id="agentReportBody" style="font-size:12px;line-height:1.7;">Loading...</div>
  </div>
</div>

<script>
const STUDIO_API = "http://127.0.0.1:8765";
function openAssetFolder(id, fallbackPath) {
  fetch(STUDIO_API + "/api/open-folder", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: id })
  })
  .then(r => r.json())
  .then(d => {
    if (d.ok) toast("📂 Opened: " + d.opened_path);
    else toast("⚠️ " + (d.error || "Failed to open folder"));
  })
  .catch(() => {
    if (fallbackPath) navigator.clipboard?.writeText(fallbackPath);
    toast("Server offline — copied path");
  });
}
let meState = { assetId: "", img: null, zoom: 1.0, panX: 0, panY: 0, dragging: false, lastX: 0, lastY: 0 };
function openManualEditor(id) {
  meState = { assetId: id, img: null, zoom: 1.0, panX: 0, panY: 0, dragging: false, lastX: 0, lastY: 0 };
  document.getElementById("manualEditorModal").style.display = "flex";
  document.getElementById("meZoom").value = 1;
  document.getElementById("meZoomVal").textContent = "1.00x";
  document.getElementById("meImageList").innerHTML = "<div style='font-size:11px;color:#94a3b8;'>Loading folder...</div>";
  fetch(STUDIO_API + "/api/browse?asset_id=" + encodeURIComponent(id))
    .then(r => r.json())
    .then(d => {
      if (!d.ok) { toast("Folder browse failed"); return; }
      document.getElementById("meTitle").textContent = "Edit: " + d.name;
      document.getElementById("meFolder").textContent = d.folder;
      const listEl = document.getElementById("meImageList");
      const allImgs = d.current_preview ? [{ name: "Current Preview", rel: d.current_preview }, ...d.images] : d.images;
      if (allImgs.length === 0) {
        listEl.innerHTML = "<div style='grid-column:1/-1;font-size:11px;color:#fbbf24;'>No image files found in folder. Choose a file above.</div>";
      } else {
        listEl.innerHTML = allImgs.map(im => {
          const url = STUDIO_API + "/" + encodeURI(im.rel).replace(/#/g, "%23");
          return `<div style="cursor:pointer;border:1px solid #334155;border-radius:6px;padding:4px;" onclick="loadEditorImg('${im.rel.replace(/'/g, "\\'")}')"><img src="${url}" style="width:100%;height:70px;object-fit:cover;border-radius:4px;"/><div style="font-size:10px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${im.name}</div></div>`;
        }).join("");
        loadEditorImg(allImgs[0].rel);
      }
      document.getElementById("meFileList").innerHTML = (d.other_files || []).map(f => `<div>${f.name} (${f.size_kb} KB)</div>`).join("");
    })
    .catch(() => {
      document.getElementById("meImageList").innerHTML = "<div style='grid-column:1/-1;font-size:11px;color:#fb7185;'>Local server offline on 127.0.0.1:8765. Start studio_gallery_server.py or pick a local file above.</div>";
    });
}
function closeManualEditor() {
  document.getElementById("manualEditorModal").style.display = "none";
  switchModalTab("img");
}
let _o3dvLoaded = false, _o3dvViewer = null, _mvLoaded = false;
function _ensureModelViewer(cb) {
  if (customElements.get("model-viewer")) { cb(); return; }
  if (_mvLoaded) { setTimeout(() => _ensureModelViewer(cb), 150); return; }
  _mvLoaded = true;
  const sc = document.createElement("script");
  sc.type = "module";
  sc.src = "https://ajax.googleapis.com/ajax/libs/model-viewer/3.5.0/model-viewer.min.js";
  sc.onload = () => setTimeout(cb, 120);
  sc.onerror = () => { document.getElementById("me3DStatus").textContent = "⚠️ تعذر تحميل model-viewer CDN — تحقق من الاتصال."; };
  document.head.appendChild(sc);
}
function switchModalTab(mode) {
  const imgC = document.getElementById("meImgContainer");
  const d3C = document.getElementById("me3DContainer");
  if (!imgC || !d3C) return;
  if (mode === "3d") {
    imgC.style.display = "none";
    d3C.style.display = "block";
    loadInteractive3DPreview(meState.assetId);
  } else {
    d3C.style.display = "none";
    imgC.style.display = "grid";
  }
}
function _ensureO3DV(cb) {
  if (window.OV) { cb(); return; }
  if (_o3dvLoaded) { setTimeout(() => _ensureO3DV(cb), 200); return; }
  _o3dvLoaded = true;
  const sc = document.createElement("script");
  sc.src = "https://cdn.jsdelivr.net/npm/online-3d-viewer@0.15.0/build/engine/o3dv.min.js";
  sc.onload = () => cb();
  sc.onerror = () => { document.getElementById("me3DStatus").textContent = "تعذر تحميل Online3DViewer CDN — تحقق من الاتصال."; };
  document.head.appendChild(sc);
}
function loadInteractive3DPreview(assetId) {
  const st = document.getElementById("me3DStatus");
  const vp = document.getElementById("me3DViewport");
  st.textContent = "جاري البحث عن ملف 3D قابل للعرض (.glb / .obj / .fbx)...";
  vp.innerHTML = "";
  fetch(STUDIO_API + "/api/model-file?asset_id=" + encodeURIComponent(assetId))
    .then(r => r.json())
    .then(d => {
      if (!d.ok) {
        st.textContent = "⚠️ لا يوجد ملف .glb / .obj / .fbx مباشر لهذا الأصل (ربما ملف .blend فقط — شغّل مصنع الـ 3D لتصدير .glb).";
        return;
      }
      const modelUrl = STUDIO_API + "/" + encodeURI(d.rel_url).replace(/#/g, "%23");
      const ext = (d.filename || "").toLowerCase().split(".").pop();
      st.textContent = "🧊 جاري تحميل " + d.filename + " (اسحب للتدوير 360° • عجلة الفأرة للتكبير)...";
      if (ext === "glb" || ext === "gltf") {
        _ensureModelViewer(() => {
          vp.innerHTML = `<model-viewer src="${modelUrl}" camera-controls auto-rotate shadow-intensity="1" exposure="1.05" environment-image="neutral" style="width:100%;height:420px;background:#0f172a;border-radius:10px;"></model-viewer>`;
          st.textContent = "✅ عارض 3D PBR تفاعلي (WebP مدعوم) — " + d.filename + " (اسحب للتدوير 360° • عجلة الفأرة للتكبير)";
        });
      } else {
        _ensureO3DV(() => {
          vp.innerHTML = "";
          _o3dvViewer = new OV.EmbeddedViewer(vp, {
            backgroundColor: new OV.RGBAColor(15, 23, 42, 255),
            defaultColor: new OV.RGBColor(180, 190, 205),
            edgeSettings: new OV.EdgeSettings(false, new OV.RGBColor(0, 0, 0), 1)
          });
          _o3dvViewer.LoadModelFromUrlList([modelUrl]);
          st.textContent = "✅ Online3DViewer — " + d.filename + " (اسحب للتدوير 360° • عجلة الفأرة للتكبير)";
        });
      }
    })
    .catch(() => { st.textContent = "⚠️ خادم المكتبة غير متصل."; });
}
function loadLocalFileImg(input) {
  if (!input.files || !input.files[0]) return;
  const reader = new FileReader();
  reader.onload = e => {
    const img = new Image();
    img.onload = () => { meState.img = img; resetPanZoom(); };
    img.src = e.target.result;
  };
  reader.readAsDataURL(input.files[0]);
}
function loadEditorImg(rel) {
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = () => { meState.img = img; resetPanZoom(); };
  img.src = STUDIO_API + "/" + encodeURI(rel).replace(/#/g, "%23");
}
function resetPanZoom() {
  meState.zoom = 1.0; meState.panX = 0; meState.panY = 0;
  document.getElementById("meZoom").value = 1.0;
  document.getElementById("meZoomVal").textContent = "1.00x";
  redrawManualCanvas();
}
function onZoomSlider(val) {
  meState.zoom = Math.max(0.4, Math.min(4.0, parseFloat(val) || 1.0));
  document.getElementById("meZoomVal").textContent = meState.zoom.toFixed(2) + "x";
  redrawManualCanvas();
}
function stepZoom(delta) { onZoomSlider(meState.zoom + delta); document.getElementById("meZoom").value = meState.zoom; }
function redrawManualCanvas() {
  const cv = document.getElementById("meCanvas");
  const ctx = cv.getContext("2d");
  ctx.fillStyle = "#697b98";
  ctx.fillRect(0, 0, cv.width, cv.height);
  if (!meState.img) return;
  const baseScale = Math.min(cv.width / meState.img.width, cv.height / meState.img.height);
  const drawW = meState.img.width * baseScale * meState.zoom;
  const drawH = meState.img.height * baseScale * meState.zoom;
  const dx = (cv.width - drawW) / 2 + meState.panX;
  const dy = (cv.height - drawH) / 2 + meState.panY;
  ctx.drawImage(meState.img, dx, dy, drawW, drawH);
}
const meCv = document.getElementById("meCanvas");
meCv.addEventListener("mousedown", e => { meState.dragging = true; meState.lastX = e.clientX; meState.lastY = e.clientY; meCv.style.cursor = "grabbing"; });
meCv.addEventListener("mousemove", e => {
  if (!meState.dragging) return;
  meState.panX += (e.clientX - meState.lastX);
  meState.panY += (e.clientY - meState.lastY);
  meState.lastX = e.clientX; meState.lastY = e.clientY;
  redrawManualCanvas();
});
window.addEventListener("mouseup", () => { meState.dragging = false; meCv.style.cursor = "grab"; });
meCv.addEventListener("wheel", e => { e.preventDefault(); stepZoom(e.deltaY < 0 ? 0.1 : -0.1); }, { passive: false });
function saveManualEdit() {
  if (!meState.img) return;
  const cv = document.getElementById("meCanvas");
  fetch(STUDIO_API + "/api/save-manual-edit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ asset_id: meState.assetId, image_base64: cv.toDataURL("image/png"), profile: "gallery" })
  })
  .then(r => r.json())
  .then(d => {
    if (!d.ok) { toast("Save failed: " + d.error); return; }
    const item = DATA.items.find(x => x.id === meState.assetId);
    if (item) { item.thumb = STUDIO_API + "/" + d.preview_rel; item.bot_locked = true; item.user_flagged = false; }
    flaggedImgs.delete(meState.assetId);
    localStorage.setItem("asset_flagged_imgs_v4", JSON.stringify([...flaggedImgs]));
    closeManualEditor(); updateQACount(); renderGrid();
    toast("Saved & locked for bot");
  })
  .catch(() => toast("Save failed: server offline"));
}

function openPreviewReviewQueue() {
  let modal = document.getElementById("previewReviewModal");
  if (!modal) {
    modal = document.createElement("div");
    modal.id = "previewReviewModal";
    modal.style.cssText = "display:none;position:fixed;inset:0;background:rgba(4,8,16,.92);z-index:10020;align-items:center;justify-content:center;padding:18px;direction:rtl;";
    modal.innerHTML = "<section style='width:min(1100px,98vw);max-height:92vh;overflow:auto;background:#111c30;border:1px solid #334155;border-radius:16px;padding:16px;color:#e2e8f0;'><header style='display:flex;justify-content:space-between;align-items:center;gap:12px;'><h2 id='previewReviewTitle' style='font-size:18px;margin:0;'></h2><button id='previewReviewClose' class='btn'>?</button></header><p id='previewReviewSummary' style='font-size:12px;color:#94a3b8;'></p><div id='previewReviewList' style='display:grid;gap:12px;'></div><div style='display:flex;justify-content:center;gap:10px;margin-top:12px;'><button id='previewReviewPrev' class='btn'></button><button id='previewReviewNext' class='btn'></button></div></section>";
    document.body.appendChild(modal);
    document.getElementById("previewReviewClose").onclick = () => modal.style.display = "none";
    document.getElementById("previewReviewPrev").onclick = () => { previewReviewOffset = Math.max(0, previewReviewOffset - 160); openPreviewReviewQueue(); };
    document.getElementById("previewReviewNext").onclick = () => { previewReviewOffset += 160; openPreviewReviewQueue(); };
  }
  const ar = {
    title:"\u0645\u0631\u0627\u062c\u0639\u0629 \u0627\u0644\u0645\u0639\u0627\u064a\u0646\u0627\u062a \u0627\u0644\u0645\u0642\u062a\u0631\u062d\u0629",
    loading:"\u062c\u0627\u0631\u064d \u062a\u062d\u0645\u064a\u0644 \u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0645\u0631\u0627\u062c\u0639\u0629...",
    empty:"\u0644\u0627 \u062a\u0648\u062c\u062f \u0639\u0646\u0627\u0635\u0631 \u062a\u062d\u062a\u0627\u062c \u0625\u0644\u0649 \u0645\u0631\u0627\u062c\u0639\u0629.",
    current:"\u0627\u0644\u0645\u0639\u0627\u064a\u0646\u0629 \u0627\u0644\u062d\u0627\u0644\u064a\u0629",
    suggested:"\u0627\u0644\u0628\u062f\u064a\u0644 \u0627\u0644\u0645\u0642\u062a\u0631\u062d",
    none:"\u0644\u0627 \u062a\u0648\u062c\u062f \u0635\u0648\u0631\u0629",
    approve:"\u062a\u0633\u062c\u064a\u0644 \u0627\u0639\u062a\u0645\u0627\u062f \u0627\u0644\u0627\u0642\u062a\u0631\u0627\u062d",
    reject:"\u0631\u0641\u0636 \u0627\u0644\u0627\u0642\u062a\u0631\u0627\u062d",
    defer:"\u062a\u0623\u062c\u064a\u0644",
    editor:"\u0641\u062a\u062d \u0645\u062d\u0631\u0631 \u0627\u0644\u0623\u0635\u0644",
    close:"\u0625\u063a\u0644\u0627\u0642",
    previous:"\u0627\u0644\u0633\u0627\u0628\u0642",
    next:"\u0627\u0644\u062a\u0627\u0644\u064a",
    error:"\u062a\u0639\u0630\u0631 \u062a\u062d\u0645\u064a\u0644 \u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0645\u0631\u0627\u062c\u0639\u0629"
  };
  document.getElementById("previewReviewTitle").textContent = ar.title;
  document.getElementById("previewReviewPrev").textContent = ar.previous;
  document.getElementById("previewReviewNext").textContent = ar.next;
  modal.style.display = "flex";
  const list = document.getElementById("previewReviewList");
  const summary = document.getElementById("previewReviewSummary");
  list.textContent = ar.loading;
  fetch(STUDIO_API + "/api/preview-review-queue?limit=40&scan_limit=120&image_check_limit=32&audit_limit=160&audit_offset=" + previewReviewOffset)
    .then(r => r.json()).then(data => {
      if (!data.ok) throw new Error(data.error || "QUEUE_LOAD_FAILED");
      const sm = data.summary || {};
      summary.textContent = "\u0627\u0644\u0639\u0646\u0627\u0635\u0631: " + (sm.returned || 0) + " | \u0628\u062f\u0627\u0626\u0644 \u0645\u0642\u062a\u0631\u062d\u0629: " + (sm.with_recommendation || 0) + " | \u0645\u0631\u0634\u062d\u0627\u062a \u0645\u0631\u0641\u0648\u0636\u0629: " + (sm.with_rejected_candidates || 0);
      list.replaceChildren();
      if (!data.items || !data.items.length) { list.textContent = ar.empty; return; }
      const imageUrl = rel => STUDIO_API + "/" + String(rel || "").split("/").map(encodeURIComponent).join("/");
      data.items.forEach(item => {
        const card = document.createElement("article");
        card.style.cssText = "background:#17243a;border:1px solid #3b4a62;border-radius:12px;padding:12px;";
        const title = document.createElement("strong"); title.textContent = item.name || item.asset_id;
        const meta = document.createElement("div"); meta.style.cssText = "font-size:11px;color:#94a3b8;margin:5px 0 10px;"; meta.textContent = (item.track || "") + " ? " + (item.asset_id || "") + " ? " + (item.reason || "");
        const pair = document.createElement("div"); pair.style.cssText = "display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px;";
        [[ar.current,item.current_preview],[ar.suggested,item.recommended_preview]].forEach(([label,rel]) => {
          const pane = document.createElement("div");
          const cap = document.createElement("div"); cap.textContent = label; cap.style.cssText = "font-size:12px;margin-bottom:5px;";
          pane.appendChild(cap);
          if (rel) { const im = document.createElement("img"); im.src = imageUrl(rel); im.alt = label; im.loading = "lazy"; im.style.cssText = "width:100%;height:210px;object-fit:contain;background:#0b1220;border-radius:8px;"; pane.appendChild(im); }
          else { const no = document.createElement("div"); no.textContent = ar.none; no.style.cssText = "height:210px;display:grid;place-items:center;background:#0b1220;color:#94a3b8;"; pane.appendChild(no); }
          const path = document.createElement("div"); path.textContent = rel || ""; path.style.cssText = "font-size:10px;color:#94a3b8;overflow-wrap:anywhere;margin-top:5px;"; pane.appendChild(path);
          pair.appendChild(pane);
        });
       const actions = document.createElement("div"); actions.style.cssText = "display:flex;gap:7px;flex-wrap:wrap;margin-top:10px;";
       const decision = (label, value) => { const b=document.createElement("button"); b.className="btn"; b.textContent=label; b.onclick=()=>fetch(STUDIO_API+"/api/preview-review-decision",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({asset_id:item.asset_id,candidate_rel:item.recommended_preview||"",decision:value})}).then(r=>r.json()).then(x=>{if(!x.ok)throw new Error(x.error||"FAILED");toast("\u062a\u0645 \u062a\u0633\u062c\u064a\u0644 \u0627\u0644\u0642\u0631\u0627\u0631 \u0641\u0642\u0637\u060c \u062f\u0648\u0646 \u062a\u063a\u064a\u064a\u0631 \u0627\u0644\u0645\u0639\u0627\u064a\u0646\u0629.");}).catch(e=>toast(String(e.message||e))); actions.appendChild(b); };
        if (item.recommendation_status === "HAS_CANDIDATE" && item.recommended_preview) decision(ar.approve,"APPROVE_CANDIDATE");
        else if (item.recommendation_status === "CURRENT_VALID") {
          const no = document.createElement("div"); no.textContent = "\u0627\u0644\u0645\u0639\u0627\u064a\u0646 \u0627\u0644\u062d\u0627\u0644\u064a \u0635\u0627\u0644\u062d — \u0644\u0627 \u064a\u0648\u062c\u062f \u0628\u062f\u0627\u062f \u0644\u0644\u0627\u0626\u062a\u0645\u064a\u0627\u0645"; no.style.cssText="font-size:11px;color:#94a3b8;margin-top:4px;"; actions.appendChild(no);
        } else if (item.recommendation_status === "NO_CANDIDATE_FOUND" || item.recommendation_status === "MULTIPLE_GROUPS") {
          const no = document.createElement("div"); no.textContent = "\u0644\u0627 \u062a\u0648\u062c\u062f \u0628\u062f\u0627\u062f \u0635\u0627\u0644\u062d \u0644\u0644\u0627\u0626\u062a\u0645\u064a\u0627\u0645"; no.style.cssText="font-size:11px;color:#94a3b8;margin-top:4px;"; actions.appendChild(no);
        }
       decision(ar.reject,"REJECT_CANDIDATE"); decision(ar.defer,"DEFER");
        const edit=document.createElement("button"); edit.className="btn"; edit.textContent=ar.editor; edit.onclick=()=>{modal.style.display="none";openManualEditor(item.asset_id);}; actions.appendChild(edit);
        card.append(title,meta,pair,actions); list.appendChild(card);
      });
    }).catch(err=>{summary.textContent=ar.error;list.textContent=String(err.message||err);});
}
let previewReviewOffset = 0;

function openAgentReportModal() {
  const modal = document.getElementById("agentReportModal");
  const body = document.getElementById("agentReportBody");
  modal.style.display = "flex";
  body.innerHTML = "جاري تحميل التقرير الحي من الخادم...";
  fetch(STUDIO_API + "/api/agent-report")
    .then(r => r.json())
    .then(d => {
      const qaRows = Object.entries(d.qa_breakdown || {}).map(([k, v]) => `<li><b>${k}</b>: ${v}</li>`).join("");
      const procRows = (d.procedural_recipes || []).map(p => `<li><code>${p.signature}</code> — <b>${p.status}</b> (score: ${p.score}, pass: ${p.success_count}, fail: ${p.fail_count})</li>`).join("");
      const audRows = (d.recent_audit || []).slice(0, 8).map(a => `<li>[${a.finished_at}] <b>${a.step}</b> (${a.status}) — ${a.reason || ""}</li>`).join("");
      body.innerHTML = `
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin-bottom:12px;">
          <div style="background:#1e293b;padding:10px;border-radius:8px;"><b>حالة الـ Daemon:</b><br>${d.daemon_alive ? "🟢 شغّال (PID " + d.daemon_pid + ")" : "🔴 متوقف"}<br>الدورة: ${d.daemon_cycle}</div>
          <div style="background:#1e293b;padding:10px;border-radius:8px;"><b>خادم Ollama:</b><br>${d.ollama_alive ? "🟢 متصل" : "🔴 غير متصل"}<br>آخر تحديث: ${d.daemon_updated_at || "-"}</div>
          <div style="background:#1e293b;padding:10px;border-radius:8px;"><b>🚩 مبلّغ عنها:</b> ${d.user_flagged_count}<br><b>🔒 مقفلة يدوياً:</b> ${d.manual_locked_count}</div>
        </div>
        <h4>توزيع حالات الرؤية (knowledge.db)</h4><ul>${qaRows}</ul>
        <h4>الذاكرة الإجرائية (Procedural Recipes)</h4><ul style="direction:ltr;text-align:left;">${procRows}</ul>
        <h4>آخر عمليات السجل (studio_audit.jsonl)</h4><ul style="direction:ltr;text-align:left;">${audRows}</ul>
      `;
    })
    .catch(() => {
      body.innerHTML = "<div style='color:#fb7185;'>تعذّر الاتصال بخادم الاستوديو المحلي (127.0.0.1:8765).</div>";
    });
}
// Deep-link support from Control Center (8787): GALLERY.html?asset=<asset_id>
(function checkDeepLinkAsset() {
  const aid = new URLSearchParams(window.location.search).get("asset");
  if (aid && DATA.items.some(x => x.id === aid)) {
    setTimeout(() => openManualEditor(aid), 250);
  }
})();
</script>
</body>
</html>"""

    with open(OUT_HTML, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.replace("__DATA_JSON__", data_json))

    GALLERY_STATE_FILE.write_text(
        json.dumps({"db_fingerprint": metrics["db_fingerprint"], "total_items": metrics["total_assets"]}, indent=2),
        encoding="utf-8",
    )

    print(
        f"STUDIO GALLERY v4 UPGRADED! Rated5={metrics['ready_5']} | "
        f"QACertAll={metrics['qa_cert_all']} | QACert3D={metrics['qa_cert_3d']} | "
        f"Near4={metrics['near_4']} | Needs={metrics['needs_work']} | "
        f"Chars3D={metrics['chars_3d']} | Hermes={metrics['hermes_enriched']} | "
        f"fp={metrics['db_fingerprint']}"
    )


if __name__ == "__main__":
    main(force=("--force" in sys.argv))


def rebuild_gallery(force: bool = True):
    """Rebuild GALLERY.html so users see corrected thumbnails immediately after auto-repair."""
    return main(force=force)
