"""Phase 1 legacy-aware library audit engine for the Games-dev asset studio.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Design contract (see AGENTS.md + .agents/rules):
  * Reads the library through read-only SQLite URIs (``?mode=ro``).
  * Every write goes through ``studio_core.get_db_connection()`` inside one transaction
    that is rolled back on failure.
  * Never touches original asset files, never writes to ``manual_user_locked=1`` rows.
  * No GPU, no Blender, no Ollama: structure is inspected from GLB/OBJ metadata only.
  * Historical score / QA values are preserved in ``asset_audit_history`` before any change.

CLI:
    python legacy_audit.py --backup
    python legacy_audit.py --manifest OUT.json.gz        (pre-change source hashes)
    python legacy_audit.py --audit [--apply] [--limit N]  (dry-run unless --apply)
    python legacy_audit.py --verify-manifest OUT.json.gz
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import sys
import time
import uuid
from array import array
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
ASSETS_ROOT = PIPE.parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core  # noqa: E402  (approved DB connection + audit trail)

CRITERIA_VERSION = "legacy-audit-v1"
LOGS_DIR = PROJECT_ROOT / "logs"
REPORT_PATH = LOGS_DIR / "legacy_audit_report.json"
FINDINGS_PATH = LOGS_DIR / "legacy_audit_findings.jsonl"

# Evidence: the material-preserving + auto-rig worker edit (blender_factory_worker.py) was
# completed at 2026-12-05 14:04:17 local (+02:00) and logged in docs/memory/MAIN_AGENT_LOG.md.
FACTORY_V2_EPOCH = datetime(2026, 12, 5, 14, 4, 17, tzinfo=timezone(timedelta(hours=2))).timestamp()

LEGACY_RIG_BONES = frozenset({
    "Hips", "Spine", "Chest", "Neck", "Head",
    "UpperArm.L", "LowerArm.L", "Hand.L", "UpperLeg.L", "LowerLeg.L", "Foot.L",
    "UpperArm.R", "LowerArm.R", "Hand.R", "UpperLeg.R", "LowerLeg.R", "Foot.R",
})
LEGACY_RIG_BONES_V1_ALT = frozenset({
    "Pelvis", "Spine", "Chest", "Neck", "Head",
    "UpperArm.L", "Forearm.L", "Hand.L", "Thigh.L", "Shin.L", "Foot.L",
    "UpperArm.R", "Forearm.R", "Hand.R", "Thigh.R", "Shin.R", "Foot.R",
})
LEGACY_RIG_BONE_SETS = (LEGACY_RIG_BONES, LEGACY_RIG_BONES_V1_ALT)
NON_HUMANOID_KEYWORDS = (
    "horse", "bird", "dragon", "spider", "wolf", "dog", "cat ", "snake", "fish", "shark",
    "bear", "tank", "car ", "truck", "vehicle", "plane", "ship", "boat", "helicopter",
    "turret", "crab", "insect", "bug", "scorpion", "deer", "cow", "pig",
)

MESH_EXTS = {".glb", ".gltf", ".fbx", ".obj", ".blend", ".dae", ".stl", ".ply", ".3ds", ".mesh"}
EXTERNAL_EXTS = {".xps", ".pmx", ".pmd"}
AUDIO_EXTS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"}
IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".dds", ".tif", ".tiff", ".exr", ".hdr"}
PKG_EXTS = {".unitypackage", ".zip", ".rar", ".7z", ".gz", ".tar", ".tgz", ".pdf", ".txt", ".md", ".cs", ".py", ".json"}
ANIM_EXTS = {".bvh", ".anim", ".fbx", ".glb", ".gltf", ".dae"}
DERIVATIVE_SUFFIXES = ("_game_ready", "_textured", "_rescued", "_xatlas_opt", "_hy3d_painted")
IMG_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"BM", b"DDS ", b"II*\x00", b"MM\x00*", b"#?RADIANCE", b"v/1\x01")
NO_MAGIC_IMG_EXTS = {".tga", ".exr", ".hdr", ".dds", ".tif", ".tiff"}  # no reliable header; size>0 is the evidence
BULK_TAGGED_RELINK = {"EXTERNAL_FORMAT_XPS_PMX", "RESCUED_RECLASSIFIED"}
THREE_D = ("3D_ASSET", "3D_CHARACTER")

PRIORITY_NAMES = {1: "broken_or_unusable", 2: "critical_rig_defect", 3: "topology_or_uv_defect",
                  4: "missing_or_broken_materials", 5: "old_but_usable_upgrade", 6: "minor_improvement"}

# Strict per-asset pipeline execution stage order (must be enforced by Phase 2 queue worker):
# 1. Rig verification/repair -> 2. Topology cleanup & UV -> 3. Materials / Hunyuan Paint -> 4. Preview & QA
ACTION_STAGE_ORDER: dict[str, int] = {
    "professional_rerig": 10,
    "verify_rig_in_original_then_rerun": 11,
    "restore_from_original_rerun": 20,
    "factory_rerun_cleanup": 21,
    "factory_rerun_uv_unwrap": 22,
    "factory_rerun_relink_textures": 30,
    "hunyuan_paint": 31,
    "factory_rerun": 40,
    "regenerate_preview": 41,
    "regenerate_audio_sample": 42,
    "reclassify_track": 50,
}


def order_asset_actions(actions: Iterable[str]) -> list[str]:
    """Return deduplicated actions for one asset in strict dependency order (Rig -> Topology/UV -> Materials/Paint -> Preview)."""
    return sorted(set(actions), key=lambda a: (ACTION_STAGE_ORDER.get(a, 99), a))


# reason code -> (priority, next_action, safe_to_queue, manual_intervention)
REASONS: dict[str, tuple[int, str, bool, bool]] = {
    "glb_parse_error": (1, "factory_rerun", True, False),
    "glb_no_geometry": (1, "factory_rerun", True, False),
    "glb_index_errors": (1, "factory_rerun", True, False),
    "glb_nan_positions": (1, "factory_rerun", True, False),
    "glb_degenerate_bbox": (1, "factory_rerun", True, False),
    "corrupt_source_unprocessable": (1, "convert_source_format_manually", False, True),
    "humanoid_rig_on_nonhumanoid": (2, "professional_rerig", True, False),
    "legacy_17_bone_rig": (2, "professional_rerig", True, False),
    "rig_claimed_but_no_skin": (2, "verify_rig_in_original_then_rerun", True, False),
    "degenerate_triangles_high": (3, "factory_rerun_cleanup", True, False),
    "nonmanifold_high": (3, "factory_rerun_cleanup", True, False),
    "destructive_simplification_suspect": (3, "restore_from_original_rerun", True, False),
    "textured_material_without_uv": (3, "factory_rerun_uv_unwrap", True, False),
    "abnormally_low_topology": (3, "manual_topology_review", False, True),
    "broken_texture_refs": (4, "factory_rerun_relink_textures", True, False),
    "source_textures_not_applied": (4, "factory_rerun_relink_textures", True, False),
    "material_untextured_needs_paint": (4, "hunyuan_paint", True, False),
    "no_deliverable_glb": (5, "factory_rerun", True, False),
    "legacy_workflow_v1": (5, "factory_rerun", True, False),
    "preview_missing": (5, "regenerate_preview", True, False),
    "external_format_unprocessed": (5, "needs_xps_pmx_converter", False, True),
    "audio_sample_missing": (5, "regenerate_audio_sample", True, False),
    "no_category_evidence": (5, "manual_category_review", False, True),
}
CONCRETE_DEFECTS = {
    "glb_parse_error", "glb_no_geometry", "glb_index_errors", "glb_nan_positions", "glb_degenerate_bbox",
    "corrupt_source_unprocessable", "humanoid_rig_on_nonhumanoid", "material_untextured_needs_paint",
    "broken_texture_refs", "source_textures_not_applied", "textured_material_without_uv",
    "degenerate_triangles_high", "nonmanifold_high", "destructive_simplification_suspect",
}
STATE_ORDER = ["locked_skip", "missing_source", "classification_error", "repair_required",
               "legacy_suspect", "reaudit_required", "verified_current"]


# --------------------------------------------------------------------------- DB helpers
def open_ro(db_path: Path = studio_core.DB_PATH) -> sqlite3.Connection:
    """Open the library database strictly read-only."""
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def open_rw(db_path: Path = studio_core.DB_PATH) -> sqlite3.Connection:
    """Open the only approved write connection (studio_core, WAL + busy_timeout)."""
    return studio_core.get_db_connection(Path(db_path))


def db_fingerprint(db_path: Path = studio_core.DB_PATH) -> dict[str, Any]:
    """Deterministic fingerprint of the assets table for before/after reconciliation."""
    conn = open_ro(db_path)
    try:
        h = hashlib.sha256()
        n = 0
        for r in conn.execute("SELECT asset_id, track, score, qa_verified, vision_qa_status, relink_status, "
                              "manual_user_locked FROM assets ORDER BY asset_id"):
            h.update(("|".join(str(x) for x in tuple(r)) + "\n").encode("utf-8"))
            n += 1
        return {"assets": n, "sha256": h.hexdigest(),
                "integrity_check": conn.execute("PRAGMA integrity_check").fetchone()[0]}
    finally:
        conn.close()


def backup_database(db_path: Path = studio_core.DB_PATH, dest_dir: Path | None = None, tag: str = "phase1") -> dict[str, Any]:
    """Create and verify a consistent SQLite backup (online backup API, no writes to knowledge.db)."""
    dest_dir = Path(dest_dir) if dest_dir else Path(db_path).parent / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"knowledge_{time.strftime('%Y%m%d_%H%M%S')}_{tag}.db"
    before = db_fingerprint(db_path)
    src = open_rw(db_path)  # WAL snapshot source; backup() only reads from it
    try:
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    after = db_fingerprint(dest)
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    ok = after["integrity_check"] == "ok" and after["assets"] == before["assets"] and after["sha256"] == before["sha256"]
    return {"ok": ok, "backup": str(dest), "bytes": dest.stat().st_size, "file_sha256": sha,
            "source_fingerprint": before, "backup_fingerprint": after}


def ensure_audit_schema(conn: sqlite3.Connection) -> None:
    """Additive, idempotent schema for audit results, history and the reprocess queue."""
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS asset_audit (
        asset_id TEXT PRIMARY KEY, audit_run_id TEXT NOT NULL, criteria_version TEXT NOT NULL,
        audit_state TEXT NOT NULL, category TEXT, prev_score INTEGER, prev_qa_verified INTEGER,
        prev_vision_qa_status TEXT, prev_relink_status TEXT, reason_codes TEXT, reason TEXT,
        evidence_json TEXT, next_action TEXT, priority INTEGER, safe_to_queue INTEGER NOT NULL DEFAULT 0,
        manual_intervention INTEGER NOT NULL DEFAULT 0, locked_skip INTEGER NOT NULL DEFAULT 0,
        stale_approval INTEGER NOT NULL DEFAULT 0, workflow TEXT, audited_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS asset_audit_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, audit_run_id TEXT NOT NULL, asset_id TEXT NOT NULL,
        changed_at TEXT NOT NULL, field TEXT NOT NULL, old_value TEXT, new_value TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS reprocess_queue (
        asset_id TEXT NOT NULL, action TEXT NOT NULL, priority INTEGER NOT NULL, reason TEXT,
        status TEXT NOT NULL DEFAULT 'queued', audit_run_id TEXT, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, PRIMARY KEY (asset_id, action));
    CREATE INDEX IF NOT EXISTS idx_asset_audit_state ON asset_audit(audit_state);
    CREATE INDEX IF NOT EXISTS idx_reprocess_queue_status ON reprocess_queue(status, priority);
    """)


# --------------------------------------------------------------------------- filesystem
def _is_derivative(name: str) -> bool:
    stem = Path(name).stem.lower()
    return stem.endswith(DERIVATIVE_SUFFIXES)


def resolve_asset_path(raw: str, assets_root: Path = ASSETS_ROOT) -> Path:
    p = Path(raw or "")
    return p if p.is_absolute() else assets_root / p


def scan_dir(root: Path, cap: int = 4000) -> dict[str, Any]:
    """Bounded recursive listing: [(path, size, mtime)] with extension counters."""
    files: list[dict[str, Any]] = []
    ext_counts: Counter[str] = Counter()
    truncated = False
    root = Path(root)
    iterable: Iterable[tuple[str, list[str], list[str]]]
    if root.is_file():
        iterable = [(str(root.parent), [], [root.name])]
    else:
        iterable = os.walk(root)
    for dirpath, _dirs, names in iterable:
        for nm in names:
            if len(files) >= cap:
                truncated = True
                break
            fp = Path(dirpath) / nm
            try:
                st = fp.stat()
            except OSError:
                continue
            ext = fp.suffix.lower()
            if nm.lower().endswith(".mesh.ascii"):
                ext = ".xps"
            ext_counts[ext] += 1
            files.append({"path": str(fp), "name": nm, "ext": ext, "size": st.st_size, "mtime": st.st_mtime})
        if truncated:
            break
    return {"files": files, "ext_counts": dict(ext_counts), "truncated": truncated}


def looks_like_image(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return False
    return any(head.startswith(m) for m in IMG_MAGIC) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


# --------------------------------------------------------------------------- GLB inspection
_COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def parse_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    data = Path(path).read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not_a_glb")
    off, js, binc = 12, None, b""
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        off += 8
        chunk = data[off:off + clen]
        off += clen
        if ctype == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            binc = chunk
    if js is None:
        raise ValueError("missing_json_chunk")
    return js, binc


def read_accessor(js: dict[str, Any], binc: bytes, idx: int, max_count: int = 10_000_000) -> list[float] | array:
    acc = js["accessors"][idx]
    fmt, size = _COMP[acc["componentType"]]
    ncomp = _NCOMP[acc["type"]]
    count = min(int(acc["count"]), max_count)
    if "bufferView" not in acc:
        return array(fmt, [0] * (count * ncomp))
    bv = js["bufferViews"][acc["bufferView"]]
    start = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    stride = int(bv.get("byteStride", 0)) or size * ncomp
    out = array(fmt)
    if stride == size * ncomp:
        out.frombytes(binc[start:start + count * size * ncomp])
    else:
        for i in range(count):
            o = start + i * stride
            out.frombytes(binc[o:o + size * ncomp])
    return out


def _texture_source(js: dict[str, Any], tex_ref: dict[str, Any] | None) -> int | None:
    if not tex_ref:
        return None
    textures = js.get("textures", [])
    idx = tex_ref.get("index")
    if idx is None or idx >= len(textures):
        return -1
    tex = textures[idx]
    if "source" in tex:
        return tex["source"]
    for ext in tex.get("extensions", {}).values():
        if isinstance(ext, dict) and "source" in ext:
            return ext["source"]
    return -1


def _image_ok(js: dict[str, Any], src: int | None) -> bool:
    images = js.get("images", [])
    if src is None or src < 0 or src >= len(images):
        return False
    img = images[src]
    if "bufferView" in img:
        bvs = js.get("bufferViews", [])
        bvi = img["bufferView"]
        return 0 <= bvi < len(bvs) and int(bvs[bvi].get("byteLength", 0)) > 16
    return bool(img.get("uri"))


def inspect_glb(path: Path, topo_tri_cap: int = 150_000) -> dict[str, Any]:
    """Structural facts from a GLB: geometry, UV, materials, skins, topology health."""
    out: dict[str, Any] = {"path": str(path)}
    try:
        st = Path(path).stat()
        out["size"], out["mtime"] = st.st_size, st.st_mtime
        js, binc = parse_glb(path)
    except Exception as exc:  # noqa: BLE001 - recorded as evidence
        out["parse_error"] = f"{type(exc).__name__}: {exc}"[:160]
        return out

    tris = verts = prim_no_uv = idx_errors = nan_pos = 0
    prim_count = 0
    textured_prims_no_uv = 0
    welded_tris: list[tuple[int, int, int]] = []
    weld: dict[tuple[int, int, int], int] = {}
    topo_ok = True
    materials = js.get("materials", [])
    mat_textured = [bool(((m.get("pbrMetallicRoughness") or {}).get("baseColorTexture"))) for m in materials]

    for mesh in js.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4:
                continue
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            prim_count += 1
            pos_acc = js["accessors"][attrs["POSITION"]]
            vcount = int(pos_acc["count"])
            verts += vcount
            has_uv = "TEXCOORD_0" in attrs
            if not has_uv:
                prim_no_uv += 1
                mi = prim.get("material")
                if mi is not None and 0 <= mi < len(mat_textured) and mat_textured[mi]:
                    textured_prims_no_uv += 1
            if "indices" in prim:
                icount = int(js["accessors"][prim["indices"]]["count"])
            else:
                icount = vcount
            tris += icount // 3
            if topo_ok and tris <= topo_tri_cap:
                try:
                    pos = read_accessor(js, binc, attrs["POSITION"])
                    ind = read_accessor(js, binc, prim["indices"]) if "indices" in prim else array("I", range(vcount))
                    ids: list[int] = []
                    for i in range(vcount):
                        x, y, z = pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]
                        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                            nan_pos += 1
                            ids.append(-1)
                            continue
                        key = (round(x * 1e4), round(y * 1e4), round(z * 1e4))
                        ids.append(weld.setdefault(key, len(weld)))
                    for t in range(len(ind) // 3):
                        a, b, c = ind[3 * t], ind[3 * t + 1], ind[3 * t + 2]
                        if a >= vcount or b >= vcount or c >= vcount:
                            idx_errors += 1
                            continue
                        welded_tris.append((ids[a], ids[b], ids[c]))
                except Exception:
                    idx_errors += 1
            else:
                topo_ok = False

    degenerate = 0
    edges: Counter[tuple[int, int]] = Counter()
    if topo_ok:
        for a, b, c in welded_tris:
            if a == b or b == c or a == c or min(a, b, c) < 0:
                degenerate += 1
                continue
            for e in ((a, b), (b, c), (c, a)):
                edges[(e[0], e[1]) if e[0] < e[1] else (e[1], e[0])] += 1
    nonmanifold = sum(1 for n in edges.values() if n > 2)

    # bounding box from POSITION accessor min/max
    max_extent = 0.0
    for mesh in js.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pa = (prim.get("attributes") or {}).get("POSITION")
            if pa is None:
                continue
            acc = js["accessors"][pa]
            if "min" in acc and "max" in acc:
                max_extent = max(max_extent, max(abs(hi - lo) for lo, hi in zip(acc["min"], acc["max"])))

    # materials & texture channels
    mat_info: list[dict[str, Any]] = []
    broken = 0
    for m in materials:
        pbr = m.get("pbrMetallicRoughness") or {}
        refs = {"base_color": pbr.get("baseColorTexture"), "normal": m.get("normalTexture"),
                "metal_rough": pbr.get("metallicRoughnessTexture"), "occlusion": m.get("occlusionTexture"),
                "emissive": m.get("emissiveTexture")}
        info: dict[str, Any] = {"name": m.get("name", ""), "factor": pbr.get("baseColorFactor", [1, 1, 1, 1])}
        for ch, ref in refs.items():
            has = ref is not None
            info[ch] = has
            if has and not _image_ok(js, _texture_source(js, ref)):
                broken += 1
        mat_info.append(info)

    skins = []
    nodes = js.get("nodes", [])
    for sk in js.get("skins", []):
        names = [nodes[j].get("name", "") for j in sk.get("joints", []) if j < len(nodes)]
        skins.append(names)

    out.update({
        "meshes": len(js.get("meshes", [])), "primitives": prim_count, "triangles": tris, "vertices": verts,
        "prims_without_uv": prim_no_uv, "textured_prims_without_uv": textured_prims_no_uv,
        "index_errors": idx_errors, "nan_positions": nan_pos, "max_extent": max_extent,
        "degenerate_triangles": degenerate, "nonmanifold_edges": nonmanifold, "edges": len(edges),
        "topology_inspected": topo_ok, "materials": mat_info, "broken_texture_refs": broken,
        "has_textured_material": any(m["base_color"] for m in mat_info),
        "skins": skins, "animations": len(js.get("animations", [])),
        "generator": (js.get("asset") or {}).get("generator", ""),
    })
    return out


def analyze_rig(glb: dict[str, Any] | None) -> dict[str, Any]:
    """Verifiable rig facts. The 17-bone signature is only an indicator for re-evaluation."""
    if not glb or "parse_error" in glb:
        return {"has_skin": False, "joints": 0, "legacy_17_signature": False}
    skins = glb.get("skins") or []
    joints = max((len(s) for s in skins), default=0)
    norm = [{re.sub(r"^.*\|", "", n) for n in s} for s in skins]
    legacy = any(s in LEGACY_RIG_BONE_SETS for s in norm)
    return {"has_skin": bool(skins), "joints": joints, "legacy_17_signature": legacy}


def is_non_humanoid(row: dict[str, Any]) -> bool:
    hay = f" {row.get('name', '')} {row.get('role', '')} {row.get('sub_cat', '')} ".lower()
    return any(k in hay for k in NON_HUMANOID_KEYWORDS)


# --------------------------------------------------------------------------- evidence + evaluation
def expected_glb_path(src: Path) -> Path:
    folder = src.parent if src.is_file() else src
    return folder / f"{src.stem}_game_ready.glb"


def gather_evidence(row: dict[str, Any], assets_root: Path = ASSETS_ROOT, scan_cap: int = 4000) -> dict[str, Any]:
    """Collect filesystem facts for one asset (read-only)."""
    src = resolve_asset_path(row.get("path", ""), assets_root)
    ev: dict[str, Any] = {"path": str(src), "path_exists": src.exists()}
    if not ev["path_exists"]:
        return ev
    folder = src.parent if src.is_file() else src
    scan = scan_dir(folder if src.is_file() else src, cap=scan_cap)
    files = scan["files"]
    ev["ext_counts"] = scan["ext_counts"]
    ev["scan_truncated"] = scan["truncated"]
    ev["files_scanned"] = len(files)
    originals = [f for f in files if not _is_derivative(f["name"])]
    ev["source_models"] = [f["path"] for f in originals if f["ext"] in MESH_EXTS]
    ev["external_models"] = [f["path"] for f in originals if f["ext"] in EXTERNAL_EXTS]
    ev["audio_files"] = sum(1 for f in originals if f["ext"] in AUDIO_EXTS)
    ev["image_files"] = sum(1 for f in originals if f["ext"] in IMG_EXTS)
    ev["package_files"] = sum(1 for f in originals if f["ext"] in PKG_EXTS)
    ev["anim_files"] = sum(1 for f in originals if f["ext"] in ANIM_EXTS)
    ev["empty_files"] = sum(1 for f in originals if f["size"] == 0)
    ev["valid_images"] = sum(1 for f in originals if f["ext"] in IMG_EXTS and f["size"] > 0
                             and (f["ext"] in NO_MAGIC_IMG_EXTS or looks_like_image(f["path"]))
                             ) if row.get("track") in ("2D_ASSET", "PBR_TEXTURE") else None
    if row.get("track") in THREE_D:
        cand = expected_glb_path(src)
        if not cand.is_file():
            alt = [Path(f["path"]) for f in files if f["name"].lower().endswith("_game_ready.glb")
                   and Path(f["path"]).parent == folder]
            cand = max(alt, key=lambda p: p.stat().st_mtime) if alt else None
        ev["glb"] = inspect_glb(cand) if cand else None
    prev = row.get("preview_rel") or ""
    pp = resolve_asset_path(prev, assets_root) if prev else None
    ev["preview"] = {"rel": prev, "exists": bool(pp and pp.is_file() and pp.stat().st_size > 2048)}
    sample = row.get("audio_sample_rel") or ""
    sp = resolve_asset_path(sample, assets_root) if sample else None
    ev["audio_sample_exists"] = bool(sp and sp.is_file())
    return ev


def _approved(row: dict[str, Any]) -> bool:
    return (row.get("score") or 0) >= 5 or bool(row.get("qa_verified")) or str(row.get("vision_qa_status", "")).upper() == "PASS"


def _classify_non_3d_mismatch(row: dict[str, Any], ev: dict[str, Any]) -> str | None:
    """Return the suggested track if a 3D asset only holds non-3D content."""
    if ev.get("source_models") or ev.get("external_models"):
        return None
    if ev.get("audio_files"):
        return "AUDIO"
    if ev.get("image_files"):
        return "2D_ASSET"
    if ev.get("package_files"):
        return "PACKAGE_TOOL"
    return None


def evaluate_asset(row: dict[str, Any], ev: dict[str, Any]) -> dict[str, Any]:
    """Pure decision function: DB row + collected evidence -> audit finding."""
    track = row.get("track") or ""
    codes: list[str] = []
    evidence: dict[str, Any] = {"criteria_version": CRITERIA_VERSION}
    suggested_track: str | None = None
    state = "verified_current"
    workflow = "n/a"
    relink = str(row.get("relink_status") or "")
    vqa = str(row.get("vision_qa_status") or "")

    def finish() -> dict[str, Any]:
        prios = [REASONS[c][0] for c in codes if c in REASONS]
        top = min(prios) if prios else None
        primary = next((c for c in codes if c in REASONS and REASONS[c][0] == top), None)
        action = REASONS[primary][1] if primary else ("none" if state == "verified_current" else "manual_review")
        safe = bool(primary and REASONS[primary][2]) and state not in ("locked_skip", "missing_source")
        manual = any(REASONS[c][3] for c in codes if c in REASONS) or state == "missing_source"
        if state == "classification_error":
            action, safe, manual = "reclassify_track", True, False
            top = top or 5
        if state == "missing_source":
            action, safe, manual, top = "restore_or_unregister_source", False, True, None
        if state == "locked_skip":
            action, safe, manual, top = "none_user_locked", False, False, None
        approved = _approved(row)
        bulk_tagged = relink in BULK_TAGGED_RELINK
        stale = approved and state not in ("verified_current", "locked_skip")
        unreliable = stale and (state in ("repair_required", "classification_error", "missing_source") or bulk_tagged)
        return {
            "asset_id": row.get("asset_id"), "name": row.get("name"), "track": track, "state": state,
            "priority": top, "priority_name": PRIORITY_NAMES.get(top, ""), "reason_codes": codes,
            "reason": "; ".join(codes) if codes else "all structural criteria passed",
            "evidence": evidence, "next_action": action, "safe_to_queue": safe,
            "manual_intervention": manual, "locked_skip": state == "locked_skip",
            "stale_approval": stale, "unreliable_approval": unreliable, "suggested_track": suggested_track,
            "workflow": workflow,
            "prev": {"score": row.get("score"), "qa_verified": row.get("qa_verified"),
                     "vision_qa_status": vqa, "relink_status": relink, "rigged": row.get("rigged")},
        }

    if row.get("manual_user_locked"):
        state = "locked_skip"
        return finish()
    if not ev.get("path_exists"):
        state = "missing_source"
        codes.append("missing_source")
        return finish()

    evidence.update({k: ev.get(k) for k in ("files_scanned", "scan_truncated", "ext_counts", "audio_files",
                                           "image_files", "package_files", "anim_files") if k in ev})

    if track in THREE_D:
        suggested_track = _classify_non_3d_mismatch(row, ev)
        if suggested_track:
            state = "classification_error"
            codes.append(f"registered_3d_but_only_{suggested_track.lower()}_content")
            return finish()
        glb = ev.get("glb")
        rig = analyze_rig(glb)
        evidence["rig"] = rig
        if relink == "CORRUPT_3D_AUDIT" or vqa.startswith("CORRUPT:"):
            codes.append("corrupt_source_unprocessable")
        if ev.get("external_models") and not ev.get("source_models") and not glb:
            codes.append("external_format_unprocessed")
        elif glb is None:
            if "corrupt_source_unprocessable" not in codes:
                codes.append("no_deliverable_glb")
        elif "parse_error" in glb:
            codes.append("glb_parse_error")
            evidence["glb_error"] = glb["parse_error"]
        else:
            evidence["glb"] = {k: glb.get(k) for k in (
                "size", "triangles", "vertices", "meshes", "primitives", "degenerate_triangles",
                "nonmanifold_edges", "edges", "topology_inspected", "has_textured_material", "broken_texture_refs",
                "prims_without_uv", "animations", "generator")}
            evidence["materials"] = glb.get("materials")
            workflow = ("factory_v2_material_preserving" if glb.get("mtime", 0) >= FACTORY_V2_EPOCH
                        else "factory_v1_or_unverified")
            if glb["triangles"] == 0:
                codes.append("glb_no_geometry")
            if glb["index_errors"]:
                codes.append("glb_index_errors")
            if glb["nan_positions"]:
                codes.append("glb_nan_positions")
            if glb["triangles"] > 0 and glb["max_extent"] < 1e-6:
                codes.append("glb_degenerate_bbox")
            if glb["broken_texture_refs"]:
                codes.append("broken_texture_refs")
            if glb["textured_prims_without_uv"]:
                codes.append("textured_material_without_uv")
            default_color = all(
                all(abs(c - 1.0) < 0.02 for c in (m["factor"][:3] if len(m["factor"]) >= 3 else (1, 1, 1))) or
                (abs(m["factor"][0] - m["factor"][1]) < 0.02 and abs(m["factor"][1] - m["factor"][2]) < 0.02)
                for m in glb["materials"]) if glb["materials"] else True
            if not glb["has_textured_material"]:
                if ev.get("image_files", 0) > 0 and relink != "NEEDS_HY3D_PAINT":
                    codes.append("source_textures_not_applied")
                elif default_color or relink == "NEEDS_HY3D_PAINT":
                    codes.append("material_untextured_needs_paint")
            if glb["topology_inspected"] and glb["triangles"] > 0:
                if glb["degenerate_triangles"] / max(glb["triangles"], 1) > 0.05:
                    codes.append("degenerate_triangles_high")
                if glb["edges"] and glb["nonmanifold_edges"] / glb["edges"] > 0.05:
                    codes.append("nonmanifold_high")
            poly_est = row.get("poly_est") or 0
            if poly_est > 2000 and 0 < glb["triangles"] < 0.25 * poly_est:
                codes.append("destructive_simplification_suspect")
            low_threshold = 300 if track == "3D_CHARACTER" else 12
            if 0 < glb["triangles"] < low_threshold:
                codes.append("abnormally_low_topology")
            if workflow == "factory_v1_or_unverified" and _approved(row):
                codes.append("legacy_workflow_v1")
            if track == "3D_CHARACTER":
                if rig["legacy_17_signature"]:
                    codes.append("humanoid_rig_on_nonhumanoid" if is_non_humanoid(row) else "legacy_17_bone_rig")
                elif row.get("rigged") and not rig["has_skin"]:
                    codes.append("rig_claimed_but_no_skin")
        if not ev["preview"]["exists"]:
            codes.append("preview_missing")
        evidence["preview_exists"] = ev["preview"]["exists"]
        evidence["qa_visual_traceable"] = False  # Phase 1 is GPU-free; visual QA is not re-run here
    elif track == "AUDIO":
        if not ev.get("audio_files"):
            suggested_track = "PACKAGE_TOOL" if ev.get("package_files") else ("2D_ASSET" if ev.get("image_files") else None)
            state = "classification_error" if suggested_track else "reaudit_required"
            codes.append("no_category_evidence")
            return finish()
        if not ev.get("audio_sample_exists"):
            codes.append("audio_sample_missing")
    elif track == "2D_ASSET":
        if not ev.get("valid_images"):
            codes.append("no_category_evidence")
    elif track == "PBR_TEXTURE":
        try:
            channels = json.loads(row.get("pbr_channels_json") or "[]")
        except Exception:
            channels = []
        names = set(channels.keys()) if isinstance(channels, dict) else {str(c).lower() for c in channels}
        evidence["pbr_channels"] = sorted(names)
        if not ev.get("valid_images"):
            codes.append("no_category_evidence")
        elif not names or not any(k in " ".join(names).lower() for k in ("diffuse", "albedo", "base", "color")):
            codes.append("no_category_evidence")
    elif track == "PACKAGE_TOOL":
        if not ev.get("package_files") and not ev.get("files_scanned"):
            codes.append("no_category_evidence")
        elif ev.get("empty_files") and ev.get("empty_files") >= ev.get("files_scanned", 1):
            codes.append("no_category_evidence")
    elif track == "ANIMATION":
        if not ev.get("anim_files"):
            codes.append("no_category_evidence")
    else:
        codes.append("no_category_evidence")

    # derive state
    if any(c in CONCRETE_DEFECTS for c in codes):
        state = "repair_required"
    elif "legacy_17_bone_rig" in codes or "legacy_workflow_v1" in codes:
        state = "legacy_suspect"
    elif codes:
        state = "reaudit_required"
    else:
        state = "verified_current"
    return finish()


# --------------------------------------------------------------------------- persistence
def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def apply_findings(conn: sqlite3.Connection, findings: list[dict[str, Any]], run_id: str, demote: bool = True) -> dict[str, int]:
    """Persist findings, history, queue entries and (optionally) demote unreliable approvals. One transaction."""
    stats = {"audit_rows": 0, "history_rows": 0, "queued": 0, "queue_resolved": 0, "demoted_qa": 0}
    ensure_audit_schema(conn)
    now = _now()
    try:
        conn.execute("BEGIN")
        for f in findings:
            aid = f["asset_id"]
            prev = conn.execute("SELECT audit_state FROM asset_audit WHERE asset_id=?", (aid,)).fetchone()
            if prev is None or prev[0] != f["state"]:
                conn.execute(
                    "INSERT INTO asset_audit_history(audit_run_id,asset_id,changed_at,field,old_value,new_value,note) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (run_id, aid, now, "audit_state", prev[0] if prev else None, f["state"], f["reason"][:300]))
                stats["history_rows"] += 1
            conn.execute(
                "INSERT OR REPLACE INTO asset_audit(asset_id,audit_run_id,criteria_version,audit_state,category,"
                "prev_score,prev_qa_verified,prev_vision_qa_status,prev_relink_status,reason_codes,reason,"
                "evidence_json,next_action,priority,safe_to_queue,manual_intervention,locked_skip,stale_approval,"
                "workflow,audited_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (aid, run_id, CRITERIA_VERSION, f["state"], f["track"], f["prev"]["score"], f["prev"]["qa_verified"],
                 f["prev"]["vision_qa_status"], f["prev"]["relink_status"], ",".join(f["reason_codes"]), f["reason"],
                 json.dumps(f["evidence"], ensure_ascii=False, default=str), f["next_action"], f["priority"],
                 int(f["safe_to_queue"]), int(f["manual_intervention"]), int(f["locked_skip"]),
                 int(f["stale_approval"]), f["workflow"], now))
            stats["audit_rows"] += 1
            if f["locked_skip"]:
                continue  # never queue / modify locked assets
            if f["safe_to_queue"] and f["state"] != "verified_current" and f["priority"]:
                actions = {REASONS[c][1] for c in f["reason_codes"] if c in REASONS and REASONS[c][2]}
                if f["state"] == "classification_error":
                    actions = {"reclassify_track"}
                for act in sorted(actions):
                    pr = min(REASONS[c][0] for c in f["reason_codes"] if c in REASONS and REASONS[c][1] == act) \
                        if act != "reclassify_track" else 5
                    cur = conn.execute("SELECT status FROM reprocess_queue WHERE asset_id=? AND action=?", (aid, act)).fetchone()
                    if cur is None:
                        conn.execute(
                            "INSERT INTO reprocess_queue(asset_id,action,priority,reason,status,audit_run_id,created_at,updated_at) "
                            "VALUES (?,?,?,?,'queued',?,?,?)", (aid, act, pr, f["reason"][:300], run_id, now, now))
                        stats["queued"] += 1
                    elif cur[0] != "in_progress":
                        conn.execute(
                            "UPDATE reprocess_queue SET priority=?, reason=?, status='queued', audit_run_id=?, updated_at=? "
                            "WHERE asset_id=? AND action=?", (pr, f["reason"][:300], run_id, now, aid, act))
            elif f["state"] == "verified_current":
                n = conn.execute(
                    "UPDATE reprocess_queue SET status='resolved_by_audit', updated_at=?, audit_run_id=? "
                    "WHERE asset_id=? AND status='queued'", (now, run_id, aid)).rowcount
                stats["queue_resolved"] += n
            if demote and f["unreliable_approval"] and f["prev"]["qa_verified"]:
                n = conn.execute(
                    "UPDATE assets SET qa_verified=0 WHERE asset_id=? AND COALESCE(manual_user_locked,0)=0 AND qa_verified=1",
                    (aid,)).rowcount
                if n:
                    conn.execute(
                        "INSERT INTO asset_audit_history(audit_run_id,asset_id,changed_at,field,old_value,new_value,note) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (run_id, aid, now, "assets.qa_verified", "1", "0",
                         f"unreliable approval ({f['state']}: {f['reason'][:200]})"))
                    stats["demoted_qa"] += 1
                    stats["history_rows"] += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return stats


def run_audit(db_path: Path = studio_core.DB_PATH, apply: bool = False, limit: int | None = None,
              demote: bool = True, assets_root: Path = ASSETS_ROOT, workers: int = 4,
              report_path: Path | None = REPORT_PATH, findings_path: Path | None = FINDINGS_PATH) -> dict[str, Any]:
    """Audit every registered asset (including approved ones). Dry-run unless apply=True."""
    t0 = time.time()
    run_id = f"audit-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    ro = open_ro(db_path)
    try:
        rows = [dict(r) for r in ro.execute("SELECT * FROM assets ORDER BY asset_id" + (f" LIMIT {int(limit)}" if limit else ""))]
    finally:
        ro.close()
    before = db_fingerprint(db_path)

    def work(row: dict[str, Any]) -> dict[str, Any]:
        ev = {"path_exists": True, "path": row.get("path")} if row.get("manual_user_locked") else gather_evidence(row, assets_root)
        return evaluate_asset(row, ev)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        findings = list(pool.map(work, rows))

    by_state = Counter(f["state"] for f in findings)
    by_track_state: dict[str, Counter[str]] = {}
    for f in findings:
        by_track_state.setdefault(f["track"], Counter())[f["state"]] += 1
    reason_counts: Counter[str] = Counter(c for f in findings for c in f["reason_codes"])
    summary: dict[str, Any] = {
        "run_id": run_id, "criteria_version": CRITERIA_VERSION, "applied": apply, "audited": len(findings),
        "by_state": dict(by_state), "by_track_state": {k: dict(v) for k, v in by_track_state.items()},
        "reason_counts": dict(reason_counts.most_common()),
        "legacy_found": by_state.get("legacy_suspect", 0) + sum(1 for f in findings if "legacy_17_bone_rig" in f["reason_codes"]
                                                               and f["state"] != "legacy_suspect"),
        "legacy_17_bone": reason_counts.get("legacy_17_bone_rig", 0) + reason_counts.get("humanoid_rig_on_nonhumanoid", 0),
        "stale_qa_approvals": sum(1 for f in findings if f["stale_approval"]),
        "unreliable_approvals": sum(1 for f in findings if f["unreliable_approval"]),
        "locked_skipped": sum(1 for f in findings if f["locked_skip"]),
        "queue_candidates": sum(1 for f in findings if f["safe_to_queue"] and f["state"] != "verified_current"),
        "manual_intervention": sum(1 for f in findings if f["manual_intervention"]),
        "db_fingerprint_before": before,
    }
    if findings_path is not None:
        fp_out = Path(findings_path)
        fp_out.parent.mkdir(parents=True, exist_ok=True)
        with open(fp_out, "w", encoding="utf-8") as fh:
            for f in findings:
                fh.write(json.dumps(f, ensure_ascii=False, default=str) + "\n")
    if apply:
        conn = open_rw(db_path)
        try:
            summary["apply_stats"] = apply_findings(conn, findings, run_id, demote=demote)
            q = conn.execute("SELECT status, COUNT(*) FROM reprocess_queue GROUP BY status").fetchall()
            summary["queue_by_status"] = {r[0]: r[1] for r in q}
            qp = conn.execute("SELECT priority, COUNT(*) FROM reprocess_queue WHERE status='queued' GROUP BY priority ORDER BY priority").fetchall()
            summary["queue_by_priority"] = {str(r[0]): r[1] for r in qp}
            summary["queue_distinct_assets"] = conn.execute(
                "SELECT COUNT(DISTINCT asset_id) FROM reprocess_queue WHERE status='queued'").fetchone()[0]
        finally:
            conn.close()
        try:
            studio_core.record_audit_event("legacy_audit_phase1", time.strftime("%Y-%m-%d %H:%M:%S"), "OK",
                                           reason=run_id, changed=True, details={"audited": len(findings)})
        except Exception:
            pass
    summary["db_fingerprint_after"] = db_fingerprint(db_path)
    summary["elapsed_sec"] = round(time.time() - t0, 1)
    if report_path is not None:
        rp_out = Path(report_path)
        rp_out.parent.mkdir(parents=True, exist_ok=True)
        rp_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return summary


# --------------------------------------------------------------------------- source manifest
MODEL_HASH_CAP = 512 * 1024 * 1024


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(db_path: Path = studio_core.DB_PATH, assets_root: Path = ASSETS_ROOT, workers: int = 4) -> dict[str, Any]:
    """Stat every original file of every asset; SHA-256 the original model/audio sources (<=512 MB)."""
    ro = open_ro(db_path)
    try:
        rows = [dict(r) for r in ro.execute("SELECT asset_id, path, track FROM assets ORDER BY asset_id")]
    finally:
        ro.close()
    entries: dict[str, dict[str, Any]] = {}
    for row in rows:
        src = resolve_asset_path(row["path"], assets_root)
        if not src.exists():
            continue
        for f in scan_dir(src if src.is_dir() else src, cap=4000)["files"]:
            if _is_derivative(f["name"]) or f["path"] in entries:
                continue
            entries[f["path"]] = {"size": f["size"], "mtime_ns": os.stat(f["path"]).st_mtime_ns, "sha256": None,
                                  "hash": f["ext"] in (MESH_EXTS | EXTERNAL_EXTS | AUDIO_EXTS) and f["size"] <= MODEL_HASH_CAP}
    to_hash = [p for p, e in entries.items() if e["hash"]]

    def h(p: str) -> tuple[str, str]:
        try:
            return p, _sha256(p)
        except OSError:
            return p, ""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for p, digest in pool.map(h, to_hash):
            entries[p]["sha256"] = digest or None
    return {"created_at": _now(), "files": len(entries), "hashed": len(to_hash),
            "bytes_hashed": sum(entries[p]["size"] for p in to_hash), "entries": entries}


def save_manifest(manifest: dict[str, Any], out: Path) -> None:
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        json.dump(manifest, fh)


def verify_manifest(manifest_path: Path) -> dict[str, Any]:
    """Re-check every manifest entry; any size/mtime/hash drift of an original is a violation."""
    with gzip.open(manifest_path, "rt", encoding="utf-8") as fh:
        m = json.load(fh)
    changed: list[str] = []
    missing: list[str] = []
    verified_hash = 0
    for p, e in m["entries"].items():
        try:
            st = os.stat(p)
        except OSError:
            missing.append(p)
            continue
        if st.st_size != e["size"] or st.st_mtime_ns != e["mtime_ns"]:
            changed.append(p)
            continue
        if e.get("sha256"):
            verified_hash += 1
            if _sha256(p) != e["sha256"]:
                changed.append(p)
    return {"ok": not changed and not missing, "files": m["files"], "hashes_verified": verified_hash,
            "changed": changed[:50], "changed_count": len(changed), "missing": missing[:50], "missing_count": len(missing)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 1 legacy-aware library audit")
    ap.add_argument("--backup", action="store_true")
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--verify-manifest", type=Path)
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--apply", action="store_true", help="Persist audit rows + queue (default is a dry-run)")
    ap.add_argument("--no-demote", action="store_true", help="Do not demote unreliable qa_verified flags")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    if args.backup:
        print(json.dumps(backup_database(), indent=2, ensure_ascii=False))
    if args.manifest:
        man = build_manifest()
        save_manifest(man, args.manifest)
        print(json.dumps({k: v for k, v in man.items() if k != "entries"}, indent=2))
    if args.audit:
        print(json.dumps(run_audit(apply=args.apply, limit=args.limit, demote=not args.no_demote), indent=2,
                         ensure_ascii=False, default=str))
    if args.verify_manifest:
        res = verify_manifest(args.verify_manifest)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
