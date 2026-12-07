#!/usr/bin/env python3
"""
Extract AI Generation Metadata from PNG/JPEG/WEBP files
========================================================
Reads: PNG tEXt/iTXt/zTXt chunks, JPEG EXIF/XMP, WEBP EXIF
Outputs: dict with prompt, model, loras, seed, workflow_json, etc.
"""

import json
from pathlib import Path
from PIL import Image, PngImagePlugin, ExifTags
import piexif

def extract_png_metadata(img_path: Path) -> dict:
    """Extract metadata from PNG tEXt/iTXt/zTXt chunks."""
    meta = {}
    try:
        with Image.open(img_path) as im:
            # Standard PNG text chunks
            for key, value in im.info.items():
                if key in ("parameters", "prompt", "negative_prompt", "model", "seed", "steps", "cfg", "sampler", "loras", "workflow"):
                    meta[key] = value
            
            # ComfyUI workflow in iTXt "prompt" or "workflow"
            if hasattr(im, 'text'):
                for chunk_type, chunk_data in im.text.items():
                    if chunk_type in ("prompt", "workflow", "parameters"):
                        try:
                            meta[chunk_type] = json.loads(chunk_data)
                        except json.JSONDecodeError:
                            meta[chunk_type] = chunk_data
    except Exception as e:
        meta["_png_error"] = str(e)
    return meta

def extract_jpeg_exif(img_path: Path) -> dict:
    """Extract EXIF/XMP from JPEG."""
    meta = {}
    try:
        exif_dict = piexif.load(str(img_path))
        for ifd_name in ("0th", "Exif", "GPS", "1st"):
            for tag, value in exif_dict.get(ifd_name, {}).items():
                tag_name = ExifTags.TAGS.get(tag, tag)
                if isinstance(value, bytes):
                    try:
                        value = value.decode('utf-8', errors='ignore')
                    except:
                        value = str(value)
                meta[f"exif_{ifd_name}_{tag_name}"] = value
        
        # UserComment often contains generation params
        user_comment = exif_dict.get("Exif", {}).get(piexif.ExifIFD.UserComment)
        if user_comment:
            try:
                meta["user_comment"] = user_comment.decode('utf-8', errors='ignore')
            except:
                meta["user_comment"] = str(user_comment)
    except Exception as e:
        meta["_jpeg_error"] = str(e)
    return meta

def extract_webp_exif(img_path: Path) -> dict:
    """Extract EXIF from WEBP."""
    meta = {}
    try:
        with Image.open(img_path) as im:
            if hasattr(im, 'info') and 'exif' in im.info:
                exif_dict = piexif.load(im.info['exif'])
                for ifd_name in ("0th", "Exif", "GPS"):
                    for tag, value in exif_dict.get(ifd_name, {}).items():
                        tag_name = ExifTags.TAGS.get(tag, tag)
                        if isinstance(value, bytes):
                            try:
                                value = value.decode('utf-8', errors='ignore')
                            except:
                                value = str(value)
                        meta[f"exif_{ifd_name}_{tag_name}"] = value
    except Exception as e:
        meta["_webp_error"] = str(e)
    return meta

def extract_aimetadata(img_path: Path) -> dict:
    """Main entry: extract all AI metadata from image file."""
    suffix = img_path.suffix.lower()
    
    if suffix == ".png":
        return extract_png_metadata(img_path)
    elif suffix in (".jpg", ".jpeg"):
        return extract_jpeg_exif(img_path)
    elif suffix == ".webp":
        return extract_webp_exif(img_path)
    else:
        return {"_unsupported": f"Format {suffix} not supported"}

def parse_comfyui_params(params_str: str) -> dict:
    """Parse ComfyUI/A1111 'parameters' string into structured dict."""
    if not params_str:
        return {}
    
    result = {}
    lines = params_str.strip().split('\n')
    
    # First line usually: positive prompt
    if lines:
        result["positive_prompt"] = lines[0].strip()
    
    # Parse key: value pairs
    for line in lines[1:]:
        if ':' in line:
            key, val = line.split(':', 1)
            key = key.strip().lower().replace(' ', '_')
            val = val.strip()
            # Try to parse numbers
            try:
                if '.' in val:
                    val = float(val)
                else:
                    val = int(val)
            except ValueError:
                pass
            result[key] = val
    
    return result

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            p = Path(arg)
            if p.exists():
                meta = extract_aimetadata(p)
                print(json.dumps(meta, ensure_ascii=False, indent=2))
            else:
                print(f"File not found: {arg}")