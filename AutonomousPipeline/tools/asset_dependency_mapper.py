"""Read-only asset dependency discovery for models, textures, LODs, rigs and animation files.

No database writes or filesystem mutations are performed. Relationships carry explicit
path/name evidence and conservative confidence; ambiguous cross-folder links are omitted.
"""
from __future__ import annotations

import json
import re
from urllib.parse import unquote, urlparse
from collections import defaultdict
from pathlib import Path
from typing import Any

ASSETS_ROOT = Path(r"G:\Games-dev\Assets")

MODEL_EXTS = {".fbx", ".obj", ".blend", ".glb", ".gltf", ".dae", ".3ds", ".abc", ".usd", ".usdz"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".exr", ".hdr"}
ANIMATION_EXTS = {".anim", ".bvh", ".motion", ".take", ".vmd", ".dae", ".abc", ".fbx"}
TEXTURE_MARKERS = {
    "albedo": ("albedo", "basecolor", "base_color", "diffuse", "_d."),
    "normal": ("normal", "_n.", "_nm", "nor."),
    "roughness": ("roughness", "rough", "_r."),
    "metallic": ("metallic", "metalness", "metal", "_m."),
    "ambient_occlusion": ("ambientocclusion", "ambient_occlusion", "_ao", "occlusion"),
    "height": ("height", "displacement", "_disp"),
    "emissive": ("emissive", "emission", "_emit"),
    "opacity": ("opacity", "alpha", "_opac"),
}
SKIP_DIRS = {".git", ".archify", "__pycache__", "node_modules", "library", "temp", "obj"}
LOD_RE = re.compile(r"^(?P<base>.+?)[_.-]LOD[_-]?(?P<level>\d+)$", re.I)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _texture_kind(name: str) -> str | None:
    low = name.lower()
    for kind, markers in TEXTURE_MARKERS.items():
        if any(marker in low for marker in markers):
            return kind
    return None


def _family_key(stem: str) -> str:
    value = re.sub(r"(?i)([_ .-](game[_ .-]?ready|textured|source|export|final|optimized|rig|skeleton|armature|skin|walk|run|idle|jump|attack|anim|animation|motion|take))+$", "", stem)
    value = re.sub(r"(?i)[_.-]LOD[_-]?\d+$", "", value)
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _texture_family_key(name: str) -> str:
    """Remove map-channel words before comparing texture/model families."""
    value = Path(name).stem.lower()
    value = re.sub(r"(?i)(?:[_ .-]?(?:albedo|base[_ .-]?color|diffuse|normal|nm|nor|roughness|rough|metallic|metalness|metal|ambient[_ .-]?occlusion|ao|occlusion|height|displacement|disp|emissive|emission|emit|opacity|alpha|opac))+$", "", value)
    return _family_key(value)


def _same_family(left: str, right: str) -> bool:
    """Require a complete token-family match; avoid short-prefix false positives."""
    a = re.sub(r"[^a-z0-9]+", " ", left.lower()).split()
    b = re.sub(r"[^a-z0-9]+", " ", right.lower()).split()
    return bool(a and b and (a == b or (min(len(a), len(b)) >= 2 and (a[:len(b)] == b or b[:len(a)] == a))))


def _load_gltf_document(model: Path) -> dict[str, Any] | None:
    """Load bounded glTF JSON from .gltf text or the JSON chunk of a GLB v2 file."""
    try:
        if model.stat().st_size > 32 * 1024 * 1024:
            return None
        if model.suffix.lower() == ".gltf":
            data = json.loads(model.read_text(encoding="utf-8-sig"))
        elif model.suffix.lower() == ".glb":
            raw = model.read_bytes()
            if len(raw) < 20 or raw[:4] != b"glTF":
                return None
            version = int.from_bytes(raw[4:8], "little")
            declared_length = int.from_bytes(raw[8:12], "little")
            if version != 2 or declared_length != len(raw):
                return None
            offset = 12
            data = None
            while offset + 8 <= len(raw):
                chunk_len = int.from_bytes(raw[offset:offset+4], "little")
                chunk_type = int.from_bytes(raw[offset+4:offset+8], "little")
                offset += 8
                if chunk_len > len(raw) - offset:
                    return None
                chunk = raw[offset:offset+chunk_len]
                offset += chunk_len
                if chunk_type == 0x4E4F534A:
                    data = json.loads(chunk.decode("utf-8").rstrip(" \t\r\n\0"))
                    break
            if data is None:
                return None
        else:
            return None
        return data if isinstance(data, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return None


def _gltf_references(model: Path, root: Path) -> list[dict[str, Any]]:
    """Read explicit external URI references from textual glTF JSON only."""
    if model.suffix.lower() not in {".gltf", ".glb"}:
        return []
    data = _load_gltf_document(model)
    if data is None:
        return []
    found: list[dict[str, Any]] = []
    for section, kind in (("images", "image"), ("buffers", "buffer")):
        for entry in data.get(section, []) if isinstance(data.get(section, []), list) else []:
            uri = entry.get("uri") if isinstance(entry, dict) else None
            if not isinstance(uri, str) or not uri or uri.startswith("data:"):
                continue
            parsed = urlparse(uri)
            if parsed.scheme or parsed.netloc:
                continue
            try:
                target = (model.parent / unquote(parsed.path)).resolve(strict=True)
                if not _inside(target, root) or target.is_symlink() or not target.is_file():
                    continue
                found.append({
                    "path": target.relative_to(root).as_posix(),
                    "kind": kind,
                    "uri": uri,
                    "confidence": 1.0,
                    "evidence": "explicit_gltf_uri_reference",
                })
            except (OSError, RuntimeError, ValueError):
                continue
    return found


def _gltf_reference_audit(model: Path, root: Path) -> list[dict[str, Any]]:
    """Report unresolved, embedded and remote glTF references instead of dropping them."""
    if model.suffix.lower() not in {".gltf", ".glb"}:
        return []
    data = _load_gltf_document(model)
    if data is None:
        return [{"kind": "document", "status": "unreadable_or_invalid", "evidence": "gltf_or_glb_json_parse_failed"}]
    findings: list[dict[str, Any]] = []
    for section, kind in (("images", "image"), ("buffers", "buffer")):
        entries = data.get(section, [])
        if not isinstance(entries, list):
            findings.append({"kind": kind, "status": "invalid_section", "evidence": f"invalid_{section}_array"})
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                findings.append({"kind": kind, "index": index, "status": "invalid_entry", "evidence": "non_object_uri_entry"})
                continue
            uri = entry.get("uri")
            if uri is None:
                # Buffer/image may be embedded in a GLB binary chunk or bufferView.
                findings.append({"kind": kind, "index": index, "status": "embedded_or_buffer_view", "evidence": "uri_not_declared"})
                continue
            if not isinstance(uri, str) or not uri:
                findings.append({"kind": kind, "index": index, "status": "invalid_uri", "evidence": "uri_not_string_or_empty"})
                continue
            if uri.lower().startswith("data:"):
                findings.append({"kind": kind, "index": index, "uri": uri[:96], "status": "embedded_data_uri", "evidence": "data_uri"})
                continue
            parsed = urlparse(uri)
            if parsed.scheme or parsed.netloc:
                findings.append({"kind": kind, "index": index, "uri": uri[:512], "status": "external_or_remote", "evidence": "uri_has_scheme_or_host"})
                continue
            try:
                target = (model.parent / unquote(parsed.path)).resolve(strict=False)
                if not _inside(target, root):
                    status, evidence = "outside_asset_root", "relative_uri_escapes_asset_root"
                elif not target.exists():
                    status, evidence = "missing", "referenced_file_not_found"
                elif target.is_symlink() or not target.is_file():
                    status, evidence = "invalid_target", "target_not_regular_file"
                else:
                    continue
                findings.append({"kind": kind, "index": index, "uri": uri[:512], "path": target.as_posix(), "status": status, "evidence": evidence})
            except (OSError, RuntimeError, ValueError):
                findings.append({"kind": kind, "index": index, "uri": uri[:512], "status": "invalid_path", "evidence": "uri_resolution_failed"})
    return findings


def _model_roles(path: Path) -> list[str]:
    low = path.stem.lower()
    roles = []
    if re.search(r"(^|[_ .-])(rig|skeleton|armature|skin|skinned)([_ .-]|$)", low):
        roles.append("rig")
    if re.search(r"(^|[_ .-])(anim|animation|motion|walk|run|idle|jump|attack|take)([_ .-]|$)", low):
        roles.append("animation")
    return roles


def _model_rank(path: Path, asset_name: str) -> tuple[int, int, int]:
    low = path.stem.lower()
    ext_rank = {".glb": 0, ".gltf": 1, ".fbx": 2, ".blend": 3, ".obj": 4, ".dae": 5}.get(path.suffix.lower(), 9)
    ready_rank = 0 if "game_ready" in low or "game-ready" in low else 1
    name_rank = 0 if _family_key(path.stem) == _family_key(asset_name) else 1
    return ready_rank, name_rank, ext_rank


def analyze_asset_dependencies(asset_path: str | Path, *, max_files: int = 3000) -> dict[str, Any]:
    """Inspect one asset directory and return conservative, review-only dependency candidates."""
    raw = Path(asset_path)
    try:
        root = raw.resolve(strict=True)
        if root.is_file():
            root = root.parent
        assets_root = ASSETS_ROOT.resolve(strict=True)
        if not _inside(root, assets_root) or root == assets_root:
            return {"ok": False, "error": "ASSET_PATH_OUTSIDE_LIBRARY"}
        if not root.is_dir() or root.is_symlink():
            return {"ok": False, "error": "ASSET_DIRECTORY_INVALID"}
    except (OSError, RuntimeError):
        return {"ok": False, "error": "ASSET_PATH_UNAVAILABLE"}

    scanned: list[Path] = []
    truncated = False
    for current, dirs, names in __import__("os").walk(root, followlinks=False):
        base = Path(current)
        dirs[:] = [
            d for d in dirs
            if d.lower() not in SKIP_DIRS and not (base / d).is_symlink()
        ]
        for name in names:
            candidate = base / name
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if candidate.suffix.lower() not in MODEL_EXTS | IMAGE_EXTS | ANIMATION_EXTS:
                continue
            if len(scanned) >= max(1, min(int(max_files), 20000)):
                truncated = True
                break
            scanned.append(candidate)
        if truncated:
            break

    by_dir: dict[Path, list[Path]] = defaultdict(list)
    for path in scanned:
        by_dir[path.parent].append(path)

    groups: list[dict[str, Any]] = []
    for folder, files in sorted(by_dir.items(), key=lambda item: str(item[0]).lower()):
        models = sorted((p for p in files if p.suffix.lower() in MODEL_EXTS),
                        key=lambda p: _model_rank(p, root.name))
        textures = [p for p in files if p.suffix.lower() in IMAGE_EXTS and _texture_kind(p.name)]
        other_images = [p for p in files if p.suffix.lower() in IMAGE_EXTS and p not in textures]
        animation_files = [p for p in files if p.suffix.lower() in ANIMATION_EXTS and _model_roles(p) and "animation" in _model_roles(p)]
        rig_files = [p for p in files if p.suffix.lower() in ANIMATION_EXTS and "rig" in _model_roles(p)]
        if not models and not textures and not animation_files and not rig_files:
            continue

        family_counts: dict[str, int] = defaultdict(int)
        for model in models:
            family_counts[_family_key(model.stem)] += 1

        model_rows = []
        for model in models:
            lod = LOD_RE.match(model.stem)
            family = _family_key(lod.group("base") if lod else model.stem)
            companions = []
            for texture in textures:
                tex_stem = _texture_family_key(texture.stem)
                exact = _same_family(family, tex_stem)
                if exact:
                    companions.append({
                        "path": texture.relative_to(root).as_posix(),
                        "kind": _texture_kind(texture.name),
                        "confidence": 0.95,
                        "evidence": "shared_normalized_filename_stem",
                    })
            lod_files = [p.relative_to(root).as_posix() for p in models
                         if (m := LOD_RE.match(p.stem)) and _family_key(m.group("base")) == family]
            family_animations = [p.relative_to(root).as_posix() for p in animation_files
                                 if _same_family(family, _family_key(p.stem))]
            family_rigs = [p.relative_to(root).as_posix() for p in rig_files
                           if _same_family(family, _family_key(p.stem))]
            explicit_refs = _gltf_references(model, root)
            model_rows.append({
                "path": model.relative_to(root).as_posix(),
                "format": model.suffix.lower().lstrip("."),
                "family_key": family,
                "primary_candidate": model == models[0],
                "lod_level": int(lod.group("level")) if lod else None,
                "lod_family": lod_files,
                "rig_candidates": family_rigs,
                "animation_candidates": family_animations,
                "model_roles": _model_roles(model),
                "texture_candidates": companions,
                "explicit_dependencies": explicit_refs,
                "dependency_findings": _gltf_reference_audit(model, root),
                "parser_support": "gltf_glb_json_uri_scan" if model.suffix.lower() in {".gltf", ".glb"} else ("not_implemented" if model.suffix.lower() == ".fbx" else "filename_and_folder_evidence_only"),
                "evidence": "same_asset_directory_and_model_filename",
            })

        rel_folder = folder.relative_to(root).as_posix()
        if rel_folder == ".":
            rel_folder = ""
        folder_low = folder.name.lower()
        folder_roles = []
        if any(k in folder_low for k in ("texture", "material", "maps")):
            folder_roles.append("texture_folder")
        if any(k in folder_low for k in ("rig", "skeleton", "armature")):
            folder_roles.append("rig_folder")
        if any(k in folder_low for k in ("anim", "motion", "actions")):
            folder_roles.append("animation_folder")
        groups.append({
            "folder": rel_folder or ".",
            "models": model_rows,
            "texture_inventory": [
                {"path": p.relative_to(root).as_posix(), "kind": _texture_kind(p.name)}
                for p in textures
            ],
            "rig_inventory": [p.relative_to(root).as_posix() for p in rig_files],
            "animation_inventory": [p.relative_to(root).as_posix() for p in animation_files],
            "other_images": [p.relative_to(root).as_posix() for p in other_images[:30]],
            "folder_roles": folder_roles,
            "confidence": "high" if models and textures else "medium" if models else "low",
        })

    related_folders = []
    visited_dirs = 0
    for current, dirs, _names in __import__("os").walk(root, followlinks=False):
        base = Path(current)
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not (base / d).is_symlink()]
        for dirname in dirs:
            folder = base / dirname
            low = dirname.lower()
            roles = []
            if any(k in low for k in ("rig", "skeleton", "armature")):
                roles.append("rig")
            if any(k in low for k in ("anim", "motion", "actions")):
                roles.append("animation")
            if any(k in low for k in ("texture", "material", "maps")):
                roles.append("textures")
            if roles:
                related_folders.append({
                    "path": folder.relative_to(root).as_posix(),
                    "roles": roles,
                    "confidence": "folder_name_only",
                    "requires_review": True,
                })
            visited_dirs += 1
            if len(related_folders) >= 80 or visited_dirs >= 2000:
                break
        if len(related_folders) >= 80 or visited_dirs >= 2000:
            break

    return {
        "ok": True,
        "asset_root": str(root),
        "scan_mode": "read_only",
        "persisted": False,
        "scanned_file_count": len(scanned),
        "scan_truncated": truncated,
        "scan_limit": max(1, min(int(max_files), 20000)),
        "next_scan_limit": min(max(1, min(int(max_files), 20000)) * 2, 20000) if truncated and max_files < 20000 else None,
        "groups": groups,
        "related_folders": related_folders,
        "summary": {
            "model_count": sum(len(g["models"]) for g in groups),
            "texture_count": sum(len(g["texture_inventory"]) for g in groups),
            "rig_file_count": sum(len(g["rig_inventory"]) for g in groups),
            "animation_file_count": sum(len(g["animation_inventory"]) for g in groups),
            "explicit_dependency_count": sum(len(m["explicit_dependencies"]) for g in groups for m in g["models"]),
            "dependency_finding_count": sum(len(m.get("dependency_findings", [])) for g in groups for m in g["models"]),
            "missing_dependency_count": sum(1 for g in groups for m in g["models"] for f in m.get("dependency_findings", []) if f.get("status") == "missing"),
            "unsupported_fbx_count": sum(1 for g in groups for m in g["models"] if m.get("format") == "fbx"),
            "folder_group_count": len(groups),
            "related_folder_count": len(related_folders),
        },
        "review_required": True,
    }
