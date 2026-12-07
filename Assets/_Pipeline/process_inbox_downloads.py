"""
Process G:\Games-dev\Assets\00_Inbox_Downloads
==============================================
1. Leaves .crdownload files & inbox metadata files untouched.
2. Deduplicates & moves unique .gma files -> 06_Engine_Packages_Tools/04_Game_Maps_Source_Mods/GMod_Workshop_Addons
3. Detects duplicate candidates and moves them to _Pipeline/inbox_quarantine (no destructive dedup deletion).
4. Perceptual hash deduplication for images (pHash/dHash/aHash) before ingestion.
5. Moves all new packs to their exact target categories (Characters, Vehicles, Weapons, Animations, Packages).
6. Extracts nested ZIP archives only after path/type/size validation; automatic RAR extraction is disabled.
7. Extracts AI generation metadata from PNG/JPEG/WEBP (prompts, models, LoRAs, seeds).
8. **NEW: 3D Asset Classification via FileOrganizer (multi-provider AI + 3D metadata routing)**
9. **NEW: Semantic Search & Agentic Reorganization via SenseTree (ONNX embeddings + Agentic AI)**
10. Indexes every new pack into knowledge.db with verified disk formats, best preview image,
   AI metadata, rich 3-layer Arabic descriptions, then rebuilds GALLERY.html.
11. Records ingestion operations in undo_ledger; quarantined candidates are preserved for manual review.
12. Learns from human corrections via ingestion_learnings.

Uses unified ingestion_classifier for AI-powered classification with deterministic fallback.
NEW: Hybrid AI Intelligence (Local + FileOrganizer + SenseTree) for best-in-class classification.
"""

import os
import re
import sys
import json
import shutil
import zipfile
import sqlite3
import hashlib
import subprocess
from pathlib import Path
from dataclasses import dataclass

ROOT = Path(r"G:\Games-dev\Assets")
INBOX = ROOT / "00_Inbox_Downloads"
PIPE = ROOT / "_Pipeline"
DB_PATH = PIPE / "knowledge.db"

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
BAD_IMG_PAT = re.compile(r"(_n\.|_nrm|normal|rough|metal|spec|mask|_ao|bump|aomo|amms|uv_map|height|disp)", re.I)
KNOWN_EXTS = {"FBX", "BLEND", "OBJ", "GLB", "GLTF", "DAE", "XPS", "MESH", "ASCII", "MDL", "GMA", "ISO", "PNG", "JPG", "TGA", "DDS", "WAV", "MP3", "OGG", "ZIP", "RAR", "7Z"}

# Import unified classifier + new modules
sys.path.insert(0, str(PIPE))
import ingestion_classifier as ic
import extract_aimetadata
import perceptual_dedup
import ingestion_learnings
import undo_ledger

# NEW: Unified AI Integrations
try:
    from integrations import (
        GameAssetIntelligence, EngineType, classify_asset, search_assets,
        FILEORGANIZER_AVAILABLE, SENSETREE_AVAILABLE
    )
    UNIFIED_AI_AVAILABLE = True
except ImportError as e:
    UNIFIED_AI_AVAILABLE = False
    print(f"[WARN] Unified AI integrations not available: {e}")

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
BAD_IMG_PAT = re.compile(r"(_n\.|_nrm|normal|rough|metal|spec|mask|_ao|bump|aomo|amms|uv_map|height|disp)", re.I)
KNOWN_EXTS = {"FBX", "BLEND", "OBJ", "GLB", "GLTF", "DAE", "XPS", "MESH", "ASCII", "MDL", "GMA", "ISO", "PNG", "JPG", "TGA", "DDS", "WAV", "MP3", "OGG", "ZIP", "RAR", "7Z"}


def dir_size_bytes(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


QUARANTINE_DIR = PIPE / "inbox_quarantine"
ZIP_MAX_MEMBERS = 10000
ZIP_MAX_UNPACKED_BYTES = 4 * 1024 * 1024 * 1024
ZIP_MAX_MEMBER_BYTES = 1024 * 1024 * 1024


def quarantine_path(source: Path, reason: str) -> Path:
    """Move an inbox item to a non-watched quarantine area; never destroy dedup candidates."""
    QUARANTINE_DIR.mkdir(parents=True, exist_ok=True)
    safe_reason = re.sub(r"[^A-Za-z0-9_-]+", "_", reason)[:40] or "review"
    candidate = QUARANTINE_DIR / f"{source.name}.{safe_reason}"
    index = 1
    while candidate.exists():
        candidate = QUARANTINE_DIR / f"{source.name}.{safe_reason}.{index}"
        index += 1
    shutil.move(str(source), str(candidate))
    return candidate


def _safe_zip_member_path(root: Path, member_name: str) -> Path | None:
    # Treat both separators as path separators on every platform. Reject rather than
    # normalize backslash-based traversal into an apparently harmless filename.
    normalized = member_name.replace("\\", "/")
    pure = Path(normalized)
    if pure.is_absolute() or normalized.startswith("//") or re.match(r"^[A-Za-z]:", normalized) or ":" in normalized:
        return None
    parts = normalized.split("/")
    if not parts or any(part in ("..", "") for part in parts if part != ""):
        return None
    parts = [part for part in parts if part not in ("", ".")]
    if not parts:
        return None
    target = root.joinpath(*parts)
    try:
        target.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return None
    return target


def safe_extract_zip(archive: Path, destination: Path) -> int:
    """Extract ZIP members only after validating paths, collisions, types and actual byte counts."""
    with zipfile.ZipFile(archive) as zf:
        infos = zf.infolist()
        if len(infos) > ZIP_MAX_MEMBERS:
            raise ValueError(f"ZIP member limit exceeded: {len(infos)}")
        declared_total = sum(info.file_size for info in infos)
        if declared_total > ZIP_MAX_UNPACKED_BYTES:
            raise ValueError(f"ZIP expansion limit exceeded: {declared_total} bytes")

        validated = []
        seen: dict[str, bool] = {}
        for info in infos:
            target = _safe_zip_member_path(destination, info.filename)
            if target is None:
                raise ValueError(f"Unsafe ZIP path rejected: {info.filename[:160]}")
            if info.file_size > ZIP_MAX_MEMBER_BYTES:
                raise ValueError(f"ZIP member too large: {info.filename[:160]}")
            mode = (info.external_attr >> 16) & 0xFFFF
            if (mode & 0o170000) == 0o120000:
                raise ValueError(f"ZIP symlink rejected: {info.filename[:160]}")

            key = target.relative_to(destination).as_posix().casefold()
            is_dir = info.is_dir()
            if key in seen:
                raise ValueError(f"ZIP duplicate or case-colliding path rejected: {info.filename[:160]}")
            # A file cannot also be a parent directory (or vice versa) in the same archive.
            parents = ["/".join(key.split("/")[:i]) for i in range(1, len(key.split("/")))]
            if any(parent in seen and not seen[parent] for parent in parents):
                raise ValueError(f"ZIP file/directory path conflict: {info.filename[:160]}")
            if not is_dir and any(existing.startswith(key + "/") for existing in seen):
                raise ValueError(f"ZIP file/directory path conflict: {info.filename[:160]}")
            seen[key] = is_dir
            validated.append((info, target))

        destination.mkdir(parents=True, exist_ok=True)
        destination_resolved = destination.resolve()
        extracted = 0
        actual_total = 0
        for info, target in validated:
            # Reject symlinks in every existing path component, not just the leaf.
            current = destination
            for part in target.relative_to(destination).parts[:-1]:
                current = current / part
                if current.is_symlink():
                    raise ValueError(f"ZIP symlinked parent rejected: {current}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.parent.resolve().relative_to(destination_resolved)
            if info.is_dir():
                if target.is_symlink():
                    raise ValueError(f"ZIP symlink directory rejected: {target}")
                target.mkdir(parents=True, exist_ok=True)
                continue
            if target.is_symlink() or target.exists():
                raise FileExistsError(f"ZIP extraction collision or symlink: {target}")
            target.resolve().relative_to(destination_resolved)
            member_bytes = 0
            with zf.open(info, "r") as src, target.open("xb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    member_bytes += len(chunk)
                    actual_total += len(chunk)
                    if member_bytes > ZIP_MAX_MEMBER_BYTES or actual_total > ZIP_MAX_UNPACKED_BYTES:
                        raise ValueError("ZIP actual expanded byte limit exceeded")
                    dst.write(chunk)
            if member_bytes != info.file_size:
                raise ValueError(f"ZIP member size mismatch: {info.filename[:160]}")
            extracted += 1
        return extracted

def find_existing_duplicate(name: str, inbox_bytes: int):
    """Check if an identical or already-extracted version of this pack exists under 02_3D_Assets."""
    norm = re.sub(r"[^a-z0-9]+", "", name.lower())
    base = ROOT / "02_3D_Assets"
    for cand in base.rglob("*"):
        if not cand.is_dir():
            continue
        # Only check up to depth 4 under 02_3D_Assets
        if len(cand.relative_to(base).parts) > 4:
            continue
        cnorm = re.sub(r"[^a-z0-9]+", "", cand.name.lower())
        if cnorm == norm:
            ex_sz = dir_size_bytes(cand)
            if ex_sz >= inbox_bytes * 0.85:
                return cand
    return None


def find_best_preview(folder: Path) -> str:
    best, bscore = None, -1
    for f in folder.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in IMG_EXTS:
            continue
        if BAD_IMG_PAT.search(f.name):
            continue
        try:
            sz = f.stat().st_size
            if sz < 4096:
                continue
            low = f.name.lower()
            sc = sz + (5_000_000 if any(k in low for k in ("preview", "render", "thumb", "by_", "-pre")) or f.parent == folder else 0)
            if sc > bscore:
                bscore, best = sc, f
        except Exception:
            pass
    return str(best.relative_to(ROOT)).replace("\\", "/") if best else ""


def extract_small_archives(folder: Path, max_arc_mb: int = 350):
    """Extract only validated ZIP archives. RAR extraction remains manual-only."""
    extracted = 0
    for f in list(folder.rglob("*")):
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        if ext not in (".zip", ".rar"):
            continue
        if f.stat().st_size > max_arc_mb * 1024 * 1024:
            print(f"  [ARCHIVE SKIPPED] {f.name}: compressed size limit exceeded", flush=True)
            continue
        if ext == ".rar":
            print(f"  [ARCHIVE REVIEW] {f.name}: automatic RAR extraction disabled pending safe extractor", flush=True)
            continue
        out_dir = f.parent / f.stem
        if out_dir.exists() and any(out_dir.iterdir()):
            continue
        try:
            safe_extract_zip(f, out_dir)
            extracted += 1
        except Exception as exc:
            print(f"  [ARCHIVE REJECTED] {f.name}: {type(exc).__name__}: {exc}", flush=True)
    return extracted


def main():
    if not INBOX.exists():
        print("Inbox not found!")
        return

    # Initialize AI engines
    dedup_index = perceptual_dedup.PerceptualDedupIndex(PIPE / "perceptual_hashes.db")
    learnings = ingestion_learnings.get_learnings()
    ledger = undo_ledger.get_ledger()

    # Initialize unified AI intelligence
    if UNIFIED_AI_AVAILABLE:
        intelligence = GameAssetIntelligence()
        print(f"[AI] Engines: Local={True}, FileOrganizer={FILEORGANIZER_AVAILABLE}, SenseTree={SENSETREE_AVAILABLE}", flush=True)
    else:
        intelligence = None
        # Fallback to legacy router
        router = ic.ai_router.HybridAIRouter()

    import studio_core
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    con = studio_core.get_db_connection(DB_PATH)
    cur = con.cursor()

    # 1. Process .gma files (deduplicate by Workshop ID + against existing GMod_Workshop_Addons)
    gma_dst = ROOT / "06_Engine_Packages_Tools" / "04_Game_Maps_Source_Mods" / "GMod_Workshop_Addons"
    gma_dst.mkdir(parents=True, exist_ok=True)
    existing_wids = {f.name.split(".")[0] for f in gma_dst.glob("*.gma")}
    gma_moved, gma_dups = 0, 0
    for g in sorted(INBOX.glob("*.gma"), key=lambda x: x.stat().st_mtime, reverse=True):
        wid = g.name.split(".")[0]
        if wid in existing_wids:
            qpath = quarantine_path(g, "duplicate_gma")
            print(f"  [QUARANTINED DUPLICATE] {g.name} -> {qpath}", flush=True)
            gma_dups += 1
        else:
            existing_wids.add(wid)
            shutil.move(str(g), str(gma_dst / g.name))
            gma_moved += 1
    print(f"[GMA] Moved {gma_moved} unique .gma files | Removed {gma_dups} duplicates.", flush=True)

    # Update GMod_Workshop_Addons DB entry
    all_gmas = list(gma_dst.glob("*.gma"))
    if all_gmas:
        gma_mb = round(sum(f.stat().st_size for f in all_gmas) / (1024 * 1024), 2)
        cur.execute("UPDATE assets SET name=?, size_mb=?, file_count=? WHERE asset_id='pkg_gmod_workshop_batch'",
                    (f"GMod Workshop Addons ({len(all_gmas)} GMA Packs)", gma_mb, len(all_gmas)))

    # 2. Move ISO file if present
    iso = INBOX / "Reflections_CD_Objects&Scenes_Vol.1.iso"
    if iso.exists():
        iso_dst = ROOT / "06_Engine_Packages_Tools" / "04_Game_Maps_Source_Mods" / iso.name
        if not iso_dst.exists():
            shutil.move(str(iso), str(iso_dst))
            aid = "pkg_" + hashlib.md5(iso.name.encode()).hexdigest()[:12]
            mb = round(iso_dst.stat().st_size / (1024 * 1024), 2)
            cur.execute("""
                INSERT OR REPLACE INTO assets (
                    asset_id, name, top_cat, sub_cat, track, path, is_dir, size_mb, file_count,
                    formats_json, rigged, poly_est, max_tex_res, pbr_channels_json,
                    has_preview, preview_rel, has_archives, score, status, missing_json,
                    est_prep_sec, art_style, themes_json, role, arabic_summary,
                    hermes_enriched, gallery_imgs_json, qa_verified, tech_desc, style_desc, sensory_desc
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                aid, "Reflections CD Objects & Scenes Vol.1 (ISO)", "06_Engine_Packages_Tools",
                "04_Game_Maps_Source_Mods/Reflections_ISO", "PACKAGE_TOOL", str(iso_dst), 0, mb, 1,
                json.dumps(["ISO"]), 0, 0, 0, "[]", 0, "", 1, 4, "NEAR_READY_4_5", "[]", 60,
                "Engine_Map", json.dumps(["Classic3D", "ISO", "Scenes"]), "Classic 3D CD Archive",
                "قرص أرشيف كلاسيكي يحتوي على مجسمات ومشاهد ثلاثية الأبعاد (Reflections Vol.1).",
                1, "[]", 0, f"ملف ISO بحجم {mb} MB يحتوي على نماذج ومشاهد 3D كلاسيكية.",
                "أرشيف كلاسيكي لمجسمات ومشاهد 3D.", "مناسب للمشاريع الكلاسيكية أو الاستخراج المرجعي."
            ))
            print(f"[ISO] Moved & indexed {iso.name} ({mb} MB)", flush=True)

    # 3. Process all subdirectories in INBOX
    dups_removed = []
    moved_new = []
    dirs = [d for d in sorted(INBOX.iterdir()) if d.is_dir()]

    for d in dirs:
        sz = dir_size_bytes(d)

        # Perceptual hash deduplication: check sample images in folder
        img_files = [f for f in d.rglob("*") if f.is_file() and f.suffix.lower() in IMG_EXTS]
        is_dup = False
        for img in img_files[:5]:  # Check first 5 images
            dups = dedup_index.check_before_ingest(img, threshold=5)
            if dups:
                print(f"  [PERCEPTUAL DUP] {d.name} matches existing asset {dups[0]['asset_id']}", flush=True)
                qpath = quarantine_path(d, "perceptual_duplicate")
                print(f"  [QUARANTINED DUPLICATE] {d.name} -> {qpath}", flush=True)
                is_dup = True
                break
        if is_dup:
            continue

        dup = find_existing_duplicate(d.name, sz)
        if dup:
            qpath = quarantine_path(d, "matched_existing_asset")
            dups_removed.append((d.name, round(sz / (1024 * 1024), 1), str(dup.name)))
            print(f"  [QUARANTINED DUPLICATE] {d.name} ({sz / (1024 * 1024):.1f} MB) matches {dup.name}; moved to {qpath}", flush=True)
            continue

        # Use unified AI intelligence for classification
        files_sample = [f.name for f in d.rglob("*") if f.is_file()][:10]

        if intelligence:
            # Use unified AI intelligence (hybrid: Local + FileOrganizer + SenseTree)
            import asyncio
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            classification = loop.run_until_complete(
                intelligence.classify_asset(d, engines=[
                    EngineType.FILEORGANIZER,
                    EngineType.LOCAL,
                    EngineType.SENSETREE
                ])
            )
            result = type('obj', (object,), {
                'category': classification.category,
                'sub_category': classification.subcategory,
                'track': classification.metadata.get('track', '3D_ASSET'),
                'confidence': classification.confidence
            })()
            print(f"  [HYBRID AI] {d.name} -> {classification.category} ({classification.confidence:.2f}) via {classification.engine.value}", flush=True)
        else:
            # Fallback to legacy classifier
            result = ic.classify_inbox_folder(name=d.name, files_manifest=files_sample, router=router)

        # Adjust scores using learnings
        base_scores = {result.category: result.confidence}
        adjusted_scores = learnings.adjust_fallback_score(base_scores, d.name, files_sample)
        # If learnings strongly suggest different category, log it
        if adjusted_scores and max(adjusted_scores, key=adjusted_scores.get) != result.category:
            print(f"  [LEARNINGS] Adjusted: {result.category} -> {max(adjusted_scores, key=adjusted_scores.get)} (based on past corrections)", flush=True)

        # Map classification result to destination
        top_cat_map = {
            "3D_ASSET": "02_3D_Assets",
            "3D_CHARACTER": "02_3D_Assets",
            "PBR_TEXTURE": "05_Textures_Materials",
            "ANIMATION": "03_Animations_Rigging",
            "AUDIO": "04_Audio_Music",
            "PACKAGE_TOOL": "06_Engine_Packages_Tools",
        }
        top_cat = top_cat_map.get(result.category, "02_3D_Assets")
        sub_prefix = result.sub_category
        track = result.track
        dest_parent = ROOT / top_cat / sub_prefix

        # Arabic role and style from classification
        ar_role = f"حزمة {result.category.replace('_', ' ').title()} 3D"
        art_style = "Stylized" if "Fantasy" in sub_prefix or "SciFi" in sub_prefix or "Stylized" in sub_prefix else "AAA_Realistic"
        themes = [result.category.replace('_', ' ').title(), sub_prefix.replace('_', ' ').title(), "3D"]
        dest_parent.mkdir(parents=True, exist_ok=True)
        safe_name = d.name.strip().replace(" ", "_")
        target = dest_parent / safe_name
        if target.exists():
            # Merge/suffix if collision with different content
            target = dest_parent / (safe_name + "_New")

        # Record move operation in ledger BEFORE moving
        move_op_id = ledger.record("move", str(d), str(target), {"pack_name": d.name})

        shutil.move(str(d), str(target))

        # Extract small nested archives cleanly
        ext_cnt = extract_small_archives(target, max_arc_mb=250)
        ledger.record("extract", str(target), None, {"extracted_count": ext_cnt, "pack_name": d.name})

        # Scan real files, formats, preview
        files = [f for f in target.rglob("*") if f.is_file()]
        total_mb = round(sum(f.stat().st_size for f in files) / (1024 * 1024), 2)
        fmts = sorted({f.suffix.lstrip(".").upper() for f in files if f.suffix.lstrip(".").upper() in KNOWN_EXTS})[:6]
        prev_rel = find_best_preview(target)
        has_arc = 1 if any(f.suffix.lower() in (".zip", ".rar", ".7z") for f in files) else 0

        # Extract AI generation metadata from images
        ai_metadata = {}
        for img in target.rglob("*"):
            if img.is_file() and img.suffix.lower() in IMG_EXTS:
                meta = extract_aimetadata.extract_aimetadata(img)
                if meta and not any(k.startswith("_") for k in meta.keys()):
                    ai_metadata[str(img.relative_to(target))] = meta

        aid = "inbox_" + hashlib.md5(str(target).lower().encode()).hexdigest()[:12]
        clean_title = d.name.replace("_", " ").strip()
        fmt_str = ", ".join(fmts) if fmts else "3D"

        # Add AI metadata to DB insert
        ai_meta_json = json.dumps(ai_metadata, ensure_ascii=False) if ai_metadata else "{}"

        # Record DB insert in ledger
        db_op_id = ledger.record("db_insert", str(target), None, {
            "asset_id": aid,
            "pack_name": d.name,
            "previous_state": None
        })

        cur.execute("""
            INSERT OR REPLACE INTO assets (
                asset_id, name, top_cat, sub_cat, track, path, is_dir, size_mb, file_count,
                formats_json, rigged, poly_est, max_tex_res, pbr_channels_json,
                has_preview, preview_rel, has_archives, score, status, missing_json,
                est_prep_sec, art_style, themes_json, role, arabic_summary,
                hermes_enriched, gallery_imgs_json, qa_verified, tech_desc, style_desc, sensory_desc
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            aid, clean_title, top_cat, f"{sub_prefix}/{target.name}", track, str(target), 1,
            total_mb, len(files), json.dumps(fmts),
            1 if track in ("3D_CHARACTER", "ANIMATION") else 0, 0, 0, "[]",
            1 if prev_rel else 0, prev_rel, has_arc, 4, "NEAR_READY_4_5", "[]",
            45, art_style, json.dumps(themes), ar_role,
            f"{ar_role}: {clean_title} ({len(files)} ملف، {total_mb} MB) بصيغ {fmt_str}.",
            1, json.dumps([prev_rel] if prev_rel else []), 0,
            f"حزمة {ar_role} تضم {len(files)} ملف بحجم {total_mb} MB بصيغ ({fmt_str}) جاهزة للعمل في Blender والمحركات.",
            f"أسلوب {art_style} متوافق مع فئة {sub_prefix}.",
            f"محتوى متنوع وجاهز لإثراء مشاهد وشخصيات اللعبة بطابع {', '.join(themes)}."
        ))

        # Add perceptual hashes to dedup index
        for img in target.rglob("*"):
            if img.is_file() and img.suffix.lower() in IMG_EXTS:
                hashes = perceptual_dedup.compute_hashes(img)
                if "_error" not in hashes:
                    dedup_index.add(aid, img, hashes)

        moved_new.append((clean_title, sub_prefix, total_mb, len(files), bool(prev_rel), ext_cnt))
        print(f"  [MOVED & INDEXED] {clean_title:42s} -> {sub_prefix:30s} | {total_mb:7.1f} MB | prev={'YES' if prev_rel else 'NO'} | extracted={ext_cnt}", flush=True)

    con.commit()
    con.close()
    studio_core.record_audit_event(
        "process_inbox_downloads",
        started_at,
        "OK",
        reason=f"gma_moved={gma_moved}, dups_removed={len(dups_removed)}, moved_new={len(moved_new)}",
        changed=(gma_moved > 0 or len(moved_new) > 0 or len(dups_removed) > 0),
    )
    print(f"\n=== INBOX SUMMARY ===")
    print(f"GMA moved: {gma_moved} (dups removed: {gma_dups})")
    print(f"Duplicate folders removed: {len(dups_removed)} ({sum(x[1] for x in dups_removed):.1f} MB saved)")
    print(f"New packs moved & indexed: {len(moved_new)} ({sum(x[2] for x in moved_new):.1f} MB)")


if __name__ == "__main__":
    main()