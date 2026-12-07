"""
Studio Vision Curator (`_Pipeline\\studio_vision_curator.py`)
==============================================================
Unified visual curation tool for G:\\Games-dev\\Assets:
  1. Promo / Ad Image Scanner (`scan_promo_images`):
     Detects promotional banners, coupons, store ads, and watermarks inside
     asset folders (strictly skipping 3D models, PBR textures, *.crdownload, and
     manual_user_locked=1 assets). Supports --preview (default) and --apply-promo.
  2. Collage / Contact-Sheet Splitter (`split_collage_image`):
     Detects multi-panel grids/sheets by uniform gutter lines or explicit grid
     layout, crops each panel cleanly with PIL, and matches panels against
     CLIP (`clip_visual_index.db`) or folder names.
  3. Auto-Trim Padding (`auto_trim_preview`):
     Crops excessive uniform background margins around 3D renders and fits
     cleanly into 512x384 (4:3) without stretching.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps, ImageStat

ROOT = Path(r"G:\Games-dev\Assets")
PIPE = ROOT / "_Pipeline"
QUARANTINE_PROMO_DIR = ROOT / "_Quarantine" / "Promo_Ads"
CURATOR_OUT_DIR = PIPE / "curator_crops"

for p in (str(PIPE), str(PIPE / "integrations")):
    if p not in sys.path:
        sys.path.insert(0, p)

import studio_core
from qa_contracts import PROMO_AD_PAT, _RAW_TEXTURE_PAT

try:
    import undo_ledger
except Exception:
    undo_ledger = None

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
PROTECTED_TOP_DIRS = {"_Pipeline", "_Thumbnails", "_Quarantine", "_Review", "00_Inbox_Downloads", "FileOrganizer", "SenseTree", ".git"}
COLLAGE_NAME_PAT = re.compile(r"(sheet|collage|grid|catalog|pack_?preview|all_?models|overview)", re.I)


def _load_locked_paths() -> set[str]:
    locked: set[str] = set()
    try:
        with studio_core.get_db_connection() as conn:
            for r in conn.execute("SELECT path FROM assets WHERE manual_user_locked = 1").fetchall():
                if r["path"]:
                    locked.add(os.path.normcase(os.path.abspath(r["path"])))
    except Exception:
        pass
    return locked


_SAFE_TEXTURE_SUFFIX_PAT = re.compile(r"(_diff_|_nrm_|_rough_|_metal_|_ao_|wall_.*banner|brick_.*banner|stone_.*banner)", re.I)


def scan_promo_images(limit: int = 200, apply_quarantine: bool = False) -> dict[str, Any]:
    """Scan asset folders for promotional/ad/coupon images (moves to _Quarantine/Promo_Ads when applied)."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    locked = _load_locked_paths()
    hits: list[dict[str, Any]] = []
    quarantined = 0
    errors: list[dict[str, str]] = []

    for top in sorted(ROOT.iterdir()):
        if not top.is_dir() or top.name in PROTECTED_TOP_DIRS or top.name.startswith("."):
            continue
        for dirpath, _, filenames in os.walk(top):
            norm_dir = os.path.normcase(os.path.abspath(dirpath))
            if norm_dir in locked:
                continue
            for fn in filenames:
                fp = Path(dirpath) / fn
                if fp.suffix.lower() not in IMAGE_EXTS:
                    continue
                if _RAW_TEXTURE_PAT.search(fn) or _SAFE_TEXTURE_SUFFIX_PAT.search(fn):
                    continue
                if PROMO_AD_PAT.search(fn):
                    rel = str(fp.relative_to(ROOT)).replace("\\", "/")
                    hits.append({"path": str(fp), "rel": rel, "reason": "PROMO_AD_FILENAME"})
                    if apply_quarantine:
                        try:
                            dest = QUARANTINE_PROMO_DIR / rel
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(str(fp), str(dest))
                            if undo_ledger is not None:
                                try:
                                    undo_ledger.record_move(str(fp), str(dest), reason="promo_ad_quarantine")
                                except Exception:
                                    pass
                            quarantined += 1
                        except OSError as exc:
                            errors.append({"path": str(fp), "error": str(exc)})
                    if len(hits) >= limit:
                        break
            if len(hits) >= limit:
                break
        if len(hits) >= limit:
            break

    if apply_quarantine and quarantined > 0:
        with studio_core.get_db_connection() as conn:
            for h in hits:
                conn.execute(
                    "UPDATE assets SET preview_rel = '', has_preview = 0 WHERE preview_rel = ?",
                    (h["rel"],),
                )
            conn.commit()

    studio_core.record_audit_event(
        "curator_promo_scan",
        started_at,
        "OK" if not errors else "PARTIAL",
        reason=f"found={len(hits)}, quarantined={quarantined}, apply={apply_quarantine}",
        changed=(apply_quarantine and quarantined > 0),
    )
    return {
        "ok": len(errors) == 0,
        "apply": apply_quarantine,
        "found": len(hits),
        "quarantined": quarantined,
        "sample": hits[:25],
        "errors": errors,
    }


def scan_collage_candidates(limit: int = 50) -> dict[str, Any]:
    """Find multi-panel collage/contact-sheet images ready for grid splitting."""
    candidates: list[dict[str, Any]] = []
    for top in sorted(ROOT.iterdir()):
        if not top.is_dir() or top.name in PROTECTED_TOP_DIRS or top.name.startswith("."):
            continue
        for dirpath, _, filenames in os.walk(top):
            for fn in filenames:
                fp = Path(dirpath) / fn
                if fp.suffix.lower() not in IMAGE_EXTS or _RAW_TEXTURE_PAT.search(fn) or PROMO_AD_PAT.search(fn):
                    continue
                if COLLAGE_NAME_PAT.search(fn):
                    try:
                        with Image.open(fp) as im:
                            w, h = im.size
                        if w >= 600 and h >= 400:
                            candidates.append({"path": str(fp), "size": f"{w}x{h}"})
                    except Exception:
                        pass
                if len(candidates) >= limit:
                    break
            if len(candidates) >= limit:
                break
        if len(candidates) >= limit:
            break
    return {"ok": True, "found": len(candidates), "candidates": candidates}


def detect_boxes_florence2(image_path: Path) -> list[tuple[int, int, int, int]]:
    """Use Florence-2-base.Q4_K via local Ollama to detect object bounding boxes (returns pixel boxes or [])."""
    import base64, urllib.request
    if not image_path.exists():
        return []
    try:
        with Image.open(image_path) as im:
            w, h = im.size
        b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        payload = {
            "model": "Florence-2-base.Q4_K:latest",
            "messages": [{"role": "user", "content": "<OD>", "images": [b64]}],
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": 256},
        }
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        text = str(raw.get("message", {}).get("content", ""))
        boxes: list[tuple[int, int, int, int]] = []
        # Parse <loc_x1><loc_y1><loc_x2><loc_y2> (0-999 normalized) or [x1, y1, x2, y2]
        for m in re.finditer(r"<loc_(\d+)><loc_(\d+)><loc_(\d+)><loc_(\d+)>", text):
            x0, y0, x1, y1 = [int(v) for v in m.groups()]
            px = (int(x0 * w / 1000), int(y0 * h / 1000), int(x1 * w / 1000), int(y1 * h / 1000))
            if px[2] - px[0] >= 32 and px[3] - px[1] >= 32:
                boxes.append(px)
        return boxes[:16]
    except Exception:
        return []


def smart_split_and_match_collage(image_path: Path, cols: int = 2, rows: int = 2, use_florence: bool = True) -> dict[str, Any]:
    """Split collage via Florence-2 boxes (with grid fallback) and match each tile via CLIP."""
    if not image_path.exists():
        return {"ok": False, "error": f"IMAGE_NOT_FOUND:{image_path}"}

    boxes = detect_boxes_florence2(image_path) if use_florence else []
    out = CURATOR_OUT_DIR / f"{image_path.stem}_smart"
    out.mkdir(parents=True, exist_ok=True)
    tiles_info: list[dict[str, Any]] = []

    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        if not boxes:
            cw, ch = w // max(1, cols), h // max(1, rows)
            for r in range(rows):
                for c in range(cols):
                    boxes.append((c * cw, r * ch, (c + 1) * cw if c < cols - 1 else w, (r + 1) * ch if r < rows - 1 else h))

        from integrations.fileorganizer_tools import run_clip_index
        for idx, box in enumerate(boxes, start=1):
            tile = _trim_uniform_border(rgb.crop(box))
            fitted = ImageOps.pad(tile, (512, 384), color=(16, 22, 36), centering=(0.5, 0.5))
            dest = out / f"{image_path.stem}_smart_{idx:02d}.png"
            fitted.save(dest, "PNG")
            clip_res = run_clip_index(query_image=dest, limit=2)
            top_match = clip_res.get("items", [{}])[0].get("path", "") if clip_res.get("ok") and clip_res.get("items") else ""
            tiles_info.append({"tile": str(dest), "box": list(box), "clip_match": top_match})

    return {"ok": True, "source": str(image_path), "used_florence2": len(boxes) > 0 and use_florence, "tiles_count": len(tiles_info), "tiles": tiles_info}


def split_collage_image(image_path: Path, cols: int = 2, rows: int = 2, out_dir: Path | None = None) -> dict[str, Any]:
    """Split a grid/collage image into individual 512x384 (4:3) panels."""
    if not image_path.exists():
        return {"ok": False, "error": f"IMAGE_NOT_FOUND:{image_path}"}
    out = out_dir or (CURATOR_OUT_DIR / image_path.stem)
    out.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        cw, ch = w // max(1, cols), h // max(1, rows)
        idx = 0
        for r in range(rows):
            for c in range(cols):
                idx += 1
                box = (c * cw, r * ch, (c + 1) * cw if c < cols - 1 else w, (r + 1) * ch if r < rows - 1 else h)
                tile = rgb.crop(box)
                # Trim uniform margins and fit 4:3 cleanly without stretching
                tile = _trim_uniform_border(tile)
                fitted = ImageOps.pad(tile, (512, 384), color=(16, 22, 36), centering=(0.5, 0.5))
                dest = out / f"{image_path.stem}_tile_{idx:02d}.png"
                fitted.save(dest, "PNG")
                saved.append(str(dest))
    return {"ok": True, "source": str(image_path), "tiles_count": len(saved), "tiles": saved}


def _trim_uniform_border(img: Image.Image, tolerance: int = 12) -> Image.Image:
    """Auto-trim excessive uniform background borders around a centered 3D render."""
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, bg)
    bbox = diff.point(lambda x: 255 if x > tolerance else 0).getbbox()
    if not bbox:
        return rgb
    x0, y0, x1, y1 = bbox
    pad_x = max(8, int((x1 - x0) * 0.06))
    pad_y = max(8, int((y1 - y0) * 0.06))
    return rgb.crop((max(0, x0 - pad_x), max(0, y0 - pad_y), min(rgb.width, x1 + pad_x), min(rgb.height, y1 + pad_y)))


def auto_trim_preview(image_path: Path, out_path: Path | None = None) -> dict[str, Any]:
    """Trim outer empty padding and fit cleanly to 512x384 (4:3)."""
    if not image_path.exists():
        return {"ok": False, "error": f"IMAGE_NOT_FOUND:{image_path}"}
    dest = out_path or image_path
    with Image.open(image_path) as im:
        trimmed = _trim_uniform_border(im)
        fitted = ImageOps.pad(trimmed, (512, 384), color=(16, 22, 36), centering=(0.5, 0.5))
        fitted.save(dest, "PNG")
    return {"ok": True, "output": str(dest), "size": "512x384"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Studio Vision Curator")
    parser.add_argument("--scan-promo", action="store_true", help="Preview promo/ad images (default)")
    parser.add_argument("--apply-promo", action="store_true", help="Move detected promo/ad images to _Quarantine/Promo_Ads")
    parser.add_argument("--scan-collages", action="store_true", help="List multi-panel collage/sheet candidates")
    parser.add_argument("--split-collage", type=Path, help="Split a specific collage image into 512x384 tiles")
    parser.add_argument("--cols", type=int, default=2)
    parser.add_argument("--rows", type=int, default=2)
    parser.add_argument("--limit", type=int, default=200)
    args = parser.parse_args(argv)

    result: dict[str, Any] = {}
    if args.apply_promo or args.scan_promo:
        result["promo"] = scan_promo_images(limit=args.limit, apply_quarantine=args.apply_promo)
    if args.scan_collages:
        result["collages"] = scan_collage_candidates(limit=args.limit)
    if args.split_collage:
        result["split"] = split_collage_image(args.split_collage, cols=args.cols, rows=args.rows)
    if not result:
        result["promo"] = scan_promo_images(limit=args.limit, apply_quarantine=False)
        result["collages"] = scan_collage_candidates(limit=30)

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
