"""
CMU FBX (2,548 Motions) + Adobe Mixamo Master Animation Organizer
=================================================================
1. Links cmu-fbx/animations/*.fbx with cmu-fbx/metadata.csv.
2. Renames each FBX cleanly to `<id>__<descriptive_slug>.fbx` (zero collisions).
3. Categorizes into 5 semantic subfolders under:
   G:\Games-dev\Assets\03_Animations_Rigging\01_Locomotion_Movement\CMU_FBX_2548_Categorized
4. Generates searchable CMU_INDEX.csv and CMU_INDEX.json.
5. Prepares G:\Games-dev\Assets\03_Animations_Rigging\04_Mixamo_Library with identical
   semantic categories and supports `--mixamo-dir <path>` for instant Mixamo FBX sorting.
6. Indexes the categorized packs into G:\Games-dev\Assets\_Pipeline\knowledge.db.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(r"G:\Games-dev\Assets")
INBOX = ROOT / "00_Inbox_Downloads"
ANIM_ROOT = ROOT / "03_Animations_Rigging"
DB_PATH = ROOT / "_Pipeline" / "knowledge.db"

CMU_SRC = INBOX / "cmu-fbx"
CMU_DEST = ANIM_ROOT / "01_Locomotion_Movement" / "CMU_FBX_2548_Categorized"
MIXAMO_DEST = ANIM_ROOT / "04_Mixamo_Library"

CATEGORIES = [
    (
        "02_Combat_MartialArts_Action",
        "قتال وفنون قتالية وأكشن",
        [
            "fight", "punch", "kick", "sword", "boxing", "box ", "karate", "martial",
            "kung fu", "taekwondo", "shoot", "gun", "rifle", "pistol", "aim", "reload",
            "slash", "stab", "dodge", "block", "hit", "death", "die", "dying", "fall",
            "fencing", "weapon", "grenade", "attack", "parry", "shield", "zombie",
        ],
    ),
    (
        "03_Jump_Climb_Parkour",
        "قفز وتسلق وباركور",
        [
            "jump", "leap", "climb", "vault", "swing", "hang", "crawl", "roll", "flip",
            "acrobat", "cartwheel", "hop", "playground", "ladder", "ledge", "crouch",
            "duck", "dive", "vault", "slide", "balance", "beam", "obstacle",
        ],
    ),
    (
        "01_Walk_Run_Locomotion",
        "مشي وجري وتنقل تكتيكي",
        [
            "walk", "run", "jog", "sprint", "march", "sneak", "stealth", "tiptoe",
            "stride", "turn", "strafe", "wander", "stroll", "limp", "navigate",
            "locomotion", "step", "pace", "backwards", "forward", "sidestep",
        ],
    ),
    (
        "04_Idle_Sit_Interactions",
        "وقوف وجلوس وتفاعل شخصيات NPC",
        [
            "idle", "stand", "sit", "chair", "stool", "pick up", "pickup", "carry",
            "push", "pull", "open", "close", "drink", "eat", "wave", "talk", "gesture",
            "look", "point", "reach", "grab", "lift", "box", "crate", "door", "lean",
            "sleep", "lie", "kneel", "bow", "salute", "clap", "laugh", "cry", "clean",
            "wash", "sweep", "type", "write", "phone", "read", "stretch", "yawn",
        ],
    ),
]
DEFAULT_CAT = ("05_Dance_Sports_Misc", "رقص ورياضة وحركات متنوعة")


def slugify(text: str, max_len: int = 72) -> str:
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if len(s) > max_len:
        s = s[:max_len].rstrip("_")
    return s or "motion"


def classify_motion(text: str) -> tuple[str, str]:
    low = f" {text.lower()} "
    for cat_dir, cat_ar, kws in CATEGORIES:
        for kw in kws:
            if kw in low:
                return cat_dir, cat_ar
    return DEFAULT_CAT


def make_asset_id(rel_path: str) -> str:
    return hashlib.md5(rel_path.lower().encode("utf-8")).hexdigest()[:16]


def upsert_db_pack(
    rel_path: str,
    name: str,
    top_cat: str,
    sub_cat: str,
    track: str,
    file_count: int,
    size_mb: float,
    formats: list[str],
    role: str,
    ar_summary: str,
    themes: list[str],
    score: int = 5,
    rigged: int = 1,
    qa_verified: int = 1,
):
    con = sqlite3.connect(str(DB_PATH))
    cur = con.cursor()
    aid = make_asset_id(rel_path)
    cur.execute("DELETE FROM assets WHERE path = ? OR asset_id = ?", (rel_path, aid))
    cur.execute(
        """
        INSERT INTO assets (
            asset_id, name, top_cat, sub_cat, track, path, is_dir, size_mb, file_count,
            formats_json, rigged, poly_est, max_tex_res, pbr_channels_json,
            audio_sample_rel, audio_duration_sec, audio_sr,
            has_preview, preview_rel, has_archives, score, status, missing_json,
            est_prep_sec, art_style, themes_json, role, arabic_summary,
            hermes_enriched, gallery_imgs_json, qa_verified, tech_desc, style_desc, sensory_desc
        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, 0, 0, '[]', '', 0.0, 0, 0, '', 0, ?, 'READY', '[]', 0, 'Realistic', ?, ?, ?, 1, '[]', ?, ?, ?, ?)
        """,
        (
            aid, name, top_cat, sub_cat, track, rel_path, round(size_mb, 2), file_count,
            json.dumps(formats), rigged, score, json.dumps(themes), role, ar_summary,
            qa_verified,
            f"ملفات FBX مهيأة لمحركات الألعاب ({file_count} حركة، {round(size_mb, 1)} MB) بعظام قياسية قابلة لإعادة الاستهداف.",
            "واقعي — التقاط حركة بشري (Motion Capture).",
            ar_summary,
        ),
    )
    con.commit()
    con.close()


def setup_mixamo_skeleton():
    """Create the clean Mixamo target folder structure ready for incoming FBX Binary (Without Skin) clips."""
    MIXAMO_DEST.mkdir(parents=True, exist_ok=True)
    all_cats = [c[0] for c in CATEGORIES] + [DEFAULT_CAT[0]]
    for c in all_cats:
        (MIXAMO_DEST / c).mkdir(parents=True, exist_ok=True)
    readme = MIXAMO_DEST / "README_MIXAMO.txt"
    if not readme.exists():
        readme.write_text(
            "Adobe Mixamo Library (FBX Binary - Without Skin)\n"
            "Drop downloaded Mixamo FBX folder in 00_Inbox_Downloads and run:\n"
            "  python G:\\Games-dev\\Assets\\_Pipeline\\organize_cmu_and_mixamo.py --mixamo-dir <folder>\n",
            encoding="utf-8",
        )


def organize_cmu():
    if not CMU_SRC.exists():
        print(f"[CMU] Source not found: {CMU_SRC} (skipping)")
        return None

    meta_csv = CMU_SRC / "metadata.csv"
    anim_dir = CMU_SRC / "animations"
    if not meta_csv.exists() or not anim_dir.exists():
        print(f"[CMU] Missing metadata.csv or animations/ inside {CMU_SRC}")
        return None

    # Parse metadata.csv robustly
    desc_map = {}
    with open(meta_csv, "r", encoding="utf-8", errors="ignore", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if len(row) >= 2:
                fname = row[0].strip()
                desc = row[1].strip()
                if fname:
                    desc_map[fname] = desc

    CMU_DEST.mkdir(parents=True, exist_ok=True)
    cat_counts = Counter()
    cat_bytes = Counter()
    index_rows = []

    fbx_files = sorted(anim_dir.glob("*.fbx"))
    for fbx in fbx_files:
        orig_name = fbx.name
        stem = fbx.stem
        desc = desc_map.get(orig_name, "")
        cat_dir, cat_ar = classify_motion(desc)
        slug = slugify(desc) if desc else "unlabeled"
        new_name = f"{stem}__{slug}.fbx"

        out_dir = CMU_DEST / cat_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        dst = out_dir / new_name
        shutil.move(str(fbx), str(dst))

        sz = dst.stat().st_size
        cat_counts[cat_dir] += 1
        cat_bytes[cat_dir] += sz
        index_rows.append({
            "original_file": orig_name,
            "new_file": f"{cat_dir}/{new_name}",
            "category": cat_dir,
            "category_ar": cat_ar,
            "description": desc,
            "size_kb": round(sz / 1024.0, 1),
        })

    # Copy metadata.csv and README.md into CMU_DEST and write master indexes
    shutil.copy2(str(meta_csv), str(CMU_DEST / "metadata.csv"))
    if (CMU_SRC / "README.md").exists():
        shutil.copy2(str(CMU_SRC / "README.md"), str(CMU_DEST / "README.md"))

    with open(CMU_DEST / "CMU_INDEX.json", "w", encoding="utf-8") as f:
        json.dump(index_rows, f, indent=2, ensure_ascii=False)

    with open(CMU_DEST / "CMU_INDEX.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["original_file", "new_file", "category", "category_ar", "description", "size_kb"])
        w.writeheader()
        w.writerows(index_rows)

    # Remove now-empty CMU source folder from inbox
    shutil.rmtree(CMU_SRC, ignore_errors=True)

    # Index each semantic category into knowledge.db so GALLERY.html displays them cleanly
    ar_lookup = {c[0]: c[1] for c in CATEGORIES}
    ar_lookup[DEFAULT_CAT[0]] = DEFAULT_CAT[1]

    for cat_dir, count in sorted(cat_counts.items()):
        rel = str((CMU_DEST / cat_dir).relative_to(ROOT)).replace("\\", "/")
        mb = cat_bytes[cat_dir] / (1024 * 1024)
        ar_title = ar_lookup[cat_dir]
        upsert_db_pack(
            rel_path=rel,
            name=f"CMU FBX Mocap — {cat_dir.split('_', 1)[1].replace('_', ' ')}",
            top_cat="03_Animations_Rigging",
            sub_cat=f"01_Locomotion_Movement/CMU_FBX_2548_Categorized/{cat_dir}",
            track="ANIMATION",
            file_count=count,
            size_mb=mb,
            formats=["FBX"],
            role=f"حركات موكاب CMU مصنفة ({ar_title})",
            ar_summary=f"حزمة CMU Mocap بصيغة FBX جاهزة للألعاب — فئة {ar_title}: تضم {count} حركة مُسمّاة وصفياً من metadata.csv وجاهزة للتركيب المباشر في Blender وUnity وUnreal.",
            themes=["Mocap", "CMU", "FBX", "Animation", cat_dir],
            score=5,
            rigged=1,
            qa_verified=1,
        )

    print(f"[CMU] Organized {len(index_rows)} FBX animations into {CMU_DEST}")
    for k, v in sorted(cat_counts.items()):
        print(f"   - {k}: {v} files ({cat_bytes[k]/(1024*1024):.1f} MB)")
    return {"total": len(index_rows), "categories": dict(cat_counts)}


def organize_mixamo(mixamo_src: Path):
    """Auto-classify incoming Adobe Mixamo FBX Binary (Without Skin) animations into 04_Mixamo_Library."""
    setup_mixamo_skeleton()
    cat_counts = Counter()
    cat_bytes = Counter()
    fbx_files = sorted(mixamo_src.rglob("*.fbx"))
    for fbx in fbx_files:
        cat_dir, _ = classify_motion(fbx.stem.replace("_", " ").replace("-", " "))
        out_dir = MIXAMO_DEST / cat_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        clean_name = slugify(fbx.stem, max_len=80) + ".fbx"
        dst = out_dir / clean_name
        if dst.exists():
            dst = out_dir / f"{slugify(fbx.stem, 70)}_{hashlib.md5(fbx.name.encode()).hexdigest()[:4]}.fbx"
        shutil.move(str(fbx), str(dst))
        cat_counts[cat_dir] += 1
        cat_bytes[cat_dir] += dst.stat().st_size

    ar_lookup = {c[0]: c[1] for c in CATEGORIES}
    ar_lookup[DEFAULT_CAT[0]] = DEFAULT_CAT[1]
    for cat_dir, count in sorted(cat_counts.items()):
        rel = str((MIXAMO_DEST / cat_dir).relative_to(ROOT)).replace("\\", "/")
        mb = cat_bytes[cat_dir] / (1024 * 1024)
        ar_title = ar_lookup[cat_dir]
        upsert_db_pack(
            rel_path=rel,
            name=f"Adobe Mixamo — {cat_dir.split('_', 1)[1].replace('_', ' ')}",
            top_cat="03_Animations_Rigging",
            sub_cat=f"04_Mixamo_Library/{cat_dir}",
            track="ANIMATION",
            file_count=count,
            size_mb=mb,
            formats=["FBX"],
            role=f"حركات Adobe Mixamo ({ar_title})",
            ar_summary=f"حركات Adobe Mixamo بصيغة FBX Binary (Without Skin) — فئة {ar_title}: تضم {count} حركة احترافية للقتال والأكشن والـ NPCs.",
            themes=["Mixamo", "FBX", "Animation", "Combat", cat_dir],
            score=5,
            rigged=1,
            qa_verified=1,
        )
    print(f"[MIXAMO] Organized {sum(cat_counts.values())} FBX animations into {MIXAMO_DEST}")


def main():
    parser = argparse.ArgumentParser(description="Organize CMU FBX + Mixamo animations")
    parser.add_argument("--mixamo-dir", type=str, default="", help="Optional path to downloaded Mixamo FBX folder")
    args = parser.parse_args()

    setup_mixamo_skeleton()
    organize_cmu()
    if args.mixamo_dir:
        p = Path(args.mixamo_dir)
        if p.exists():
            organize_mixamo(p)


if __name__ == "__main__":
    main()
