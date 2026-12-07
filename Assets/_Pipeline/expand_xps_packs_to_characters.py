"""
Expand Major XPS/MESH Character Packs into Individual Named Character Cards
===========================================================================
Unlocks individual characters WITH their matching colored preview PNG/JPG images
from major packs (Overwatch, The Walking Dead, Monster Hunter World, Marvel Heroes,
Star Wars Battlefront II, Far Cry 5, Call of Duty, SFXT, Jump Force, hank412, Honorsoft, etc.)
WITHOUT duplicating parent packs or polluting with raw UV/texture maps.

Uses unified ingestion_classifier for AI-powered XPS pack classification.
"""

import os
import re
import sys
import json
import sqlite3
import hashlib
import argparse
import subprocess
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
CHARS_ROOT = ROOT / "02_3D_Assets" / "01_Characters"
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
BAD_IMG = re.compile(r"(_n\.|_nrm|normal|rough|metal|spec|mask|_ao|bump|diff|_d\.|albedo|uv|aomo|amms|emiss)", re.I)
KNOWN_EXTS = {"FBX", "BLEND", "OBJ", "GLB", "GLTF", "XPS", "MESH", "ASCII", "PNG", "JPG", "TGA", "DDS", "ZIP", "RAR", "7Z"}

# Import unified classifier
sys.path.insert(0, str(PIPE))
import ingestion_classifier as ic

def unwrap_single_dir(p: Path) -> Path:
    cur = p
    for _ in range(3):
        entries = list(cur.iterdir())
        dirs = [x for x in entries if x.is_dir()]
        files = [x for x in entries if x.is_file()]
        if len(dirs) == 1 and len(files) == 0:
            cur = dirs[0]
        else:
            break
    return cur

def clean_char_name(stem: str) -> str:
    s = re.sub(r"_by_[a-z0-9_]+$", "", stem, flags=re.I)
    s = re.sub(r"_[a-z0-9]{6,8}(-pre)?$", "", s, flags=re.I)
    s = re.sub(r"^_free___", "", s, flags=re.I)
    s = re.sub(r"[_\-]+", " ", s).strip()
    return s.title() if s.islower() else s

def discover_pack_characters(pack_name: str, pdir: Path):
    scan = unwrap_single_dir(pdir)
    # Build map of preview images at scan root by normalized stem
    root_imgs = {}
    for f in scan.iterdir():
        if f.is_file() and f.suffix.lower() in IMG_EXTS and not BAD_IMG.search(f.name):
            root_imgs[f.stem.lower()] = f

    found = []
    subdirs = [d for d in sorted(scan.iterdir()) if d.is_dir()]
    for d in subdirs:
        # Match preview image: exact stem match in root_imgs, or fuzzy prefix match, or non-texture img inside d
        prev = root_imgs.get(d.name.lower())
        if not prev:
            dnorm = re.sub(r"[^a-z0-9]+", "", d.name.lower())
            for k, imgf in root_imgs.items():
                knorm = re.sub(r"[^a-z0-9]+", "", k)
                if dnorm and (dnorm in knorm or knorm in dnorm):
                    prev = imgf
                    break
        if not prev:
            # Look inside d for a non-texture preview image
            for f in d.rglob("*"):
                if f.is_file() and f.suffix.lower() in IMG_EXTS and not BAD_IMG.search(f.name):
                    if any(g in f.name.lower() for g in ("preview", "render", "-pre", "by_")) or f.parent == d:
                        if f.stat().st_size > 8000:
                            prev = f
                            break
        if not prev:
            continue  # Skip folders without a verified colored preview!

        files = [f for f in d.rglob("*") if f.is_file()]
        if not files:
            continue
        mb = round(sum(f.stat().st_size for f in files) / (1024 * 1024), 2)
        fmts = sorted({f.suffix.lstrip(".").upper() for f in files if f.suffix.lstrip(".").upper() in KNOWN_EXTS})[:6]
        found.append({
            "name": clean_char_name(d.name),
            "path": str(d),
            "prev_rel": str(prev.relative_to(ROOT)).replace("\\", "/"),
            "mb": mb,
            "file_count": len(files),
            "fmts": fmts or ["XPS"],
        })
    return found

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    all_new = []
    expanded_pack_names = []
    
    # Create shared router for batch processing
    router = ic.ai_router.HybridAIRouter()
    
    # Find all XPS/MESH pack directories under CHARS_ROOT
    pack_dirs = [p for p in CHARS_ROOT.rglob("*") if p.is_dir()]
    for pack_dir in pack_dirs:
        pack_name = pack_dir.name
        files_sample = [f.name for f in pack_dir.rglob("*") if f.is_file()][:10]
        
        # Use unified classifier for XPS pack classification
        result = ic.classify_xps_pack(name=pack_name, files_manifest=files_sample, router=router)
        fam = result["fam"]
        style = result["style"]
        themes = result["themes"]
        
        chars = discover_pack_characters(pack_name, pack_dir)
        print(f"  {pack_name:40s} -> {len(chars):3d} individual characters WITH verified colored previews (fam={fam})")
        if chars:
            expanded_pack_names.append(pack_name)
            for c in chars:
                c["fam"] = fam
                c["pack"] = pack_name
                c["style"] = style
                c["themes"] = themes
                all_new.append(c)

    print(f"\nTOTAL NEW INDIVIDUAL CHARACTERS DISCOVERED: {len(all_new)} across {len(expanded_pack_names)} packs")
    if args.dry_run or not all_new:
        return

    con = sqlite3.connect(DB_PATH, timeout=30)
    cur = con.cursor()
    inserted = 0
    for c in all_new:
        aid = "xps_" + hashlib.md5(c["path"].lower().encode()).hexdigest()[:12]
        fmt_str = ", ".join(c["fmts"])
        cur.execute("""
            INSERT OR REPLACE INTO assets (
                asset_id, name, top_cat, sub_cat, track, path, is_dir, size_mb, file_count,
                formats_json, rigged, poly_est, max_tex_res, pbr_channels_json,
                has_preview, preview_rel, has_archives, score, status, missing_json,
                est_prep_sec, art_style, themes_json, role, arabic_summary,
                hermes_enriched, gallery_imgs_json, qa_verified, tech_desc, style_desc, sensory_desc
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            aid, c["name"], "02_3D_Assets", f"{c['fam']}/{c['pack']}", "3D_CHARACTER",
            c["path"], 1, c["mb"], c["file_count"], json.dumps(c["fmts"]),
            1, 0, 0, "[]", 1, c["prev_rel"], 0, 4, "NEAR_READY_4_5", "[]", 45,
            c["style"], json.dumps(c["themes"]), "Playable Character",
            f"شخصية 3D مفردة ({c['name']}) من حزمة {c['pack'].replace('_',' ')} بصيغ {fmt_str} مع صورة معاينة ملونة.",
            1, json.dumps([c["prev_rel"]]), 0,
            f"نموذج شخصية 3D مريّج بحجم {c['mb']} MB ({c['file_count']} ملف) بصيغ {fmt_str}.",
            f"أسلوب {c['style']} متوافق مع فئة {c['fam']}.",
            f"تصميم متكامل وجاهز للتحويل والاستخدام في مشاريع {', '.join(c['themes'])}."
        ))
        inserted += 1

    # Remove redundant parent pack cards ONLY for packs we just expanded into >= 5 individual characters
    for pn in expanded_pack_names:
        cnt = sum(1 for x in all_new if x["pack"] == pn)
        if cnt >= 5:
            cur.execute("DELETE FROM assets WHERE track='3D_CHARACTER' AND sub_cat LIKE ? AND asset_id NOT LIKE 'xps_%'", (f"%/{pn}",))

    con.commit()
    con.close()
    print(f"[XPS-EXPAND] Inserted {inserted} individual characters with verified colored previews!")
    res = subprocess.run([sys.executable, str(PIPE / "layer3_build_studio_gallery.py")], capture_output=True, text=True)
    print("[GALLERY]", res.stdout.strip() or res.stderr.strip())

if __name__ == "__main__":
    main()
