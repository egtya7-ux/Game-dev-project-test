"""Safe handoff of explicitly approved multi-file LOD bundles to UnityAssetLab."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

_LOD_FILE_RE = re.compile(r"_LOD\d+\.glb$", re.IGNORECASE)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _output_file(job_dir: Path, output: Any) -> tuple[str, Path] | None:
    if not isinstance(output, dict):
        return None
    raw_name = str(output.get("filename") or "").strip()
    if not raw_name or Path(raw_name).name != raw_name or "/" in raw_name or "\\" in raw_name:
        return None

    raw_path = output.get("local_path")
    candidate = Path(str(raw_path)) if raw_path else job_dir / raw_name
    try:
        resolved = candidate.resolve(strict=True)
        if not resolved.is_file() or resolved.name != raw_name or not resolved.is_relative_to(job_dir):
            return None
    except (OSError, RuntimeError):
        return None
    return raw_name, resolved


def find_latest_approved_lod_bundle(jobs_dir: Path | str, asset_id: str) -> dict[str, Any] | None:
    """Return the newest valid, approved mesh_optimize LOD bundle for one asset."""
    jobs_root = Path(jobs_dir).resolve()
    if not jobs_root.is_dir() or not str(asset_id).strip():
        return None

    candidates: list[dict[str, Any]] = []
    for job_file in jobs_root.glob("*/job.json"):
        job_dir = job_file.parent.resolve()
        if not job_dir.is_relative_to(jobs_root) or not job_file.resolve().is_relative_to(jobs_root):
            continue
        try:
            job = json.loads(job_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(job, dict):
            continue

        if (
            str(job.get("asset_id") or "") != str(asset_id)
            or job.get("task_type") != "mesh_optimize"
            or job.get("status") != "approved"
            or job.get("approved") is not True
        ):
            continue

        outputs = job.get("outputs")
        if not isinstance(outputs, list):
            continue

        files: dict[str, Path] = {}
        for output in outputs:
            parsed = _output_file(job_dir, output)
            if parsed is None:
                continue
            name, path = parsed
            if name.endswith("_prep.glb") or name.endswith("_lod_metadata.json") or _LOD_FILE_RE.search(name):
                files[name] = path

        prep_names = [name for name in files if name.endswith("_prep.glb")]
        metadata_names = [name for name in files if name.endswith("_lod_metadata.json")]
        if len(prep_names) != 1 or len(metadata_names) != 1:
            continue

        prep_name = prep_names[0]
        metadata_name = metadata_names[0]
        prep_stem = Path(prep_name).stem[:-5]
        metadata_stem = Path(metadata_name).stem[:-13]
        if not prep_stem or prep_stem != metadata_stem:
            continue

        try:
            metadata = json.loads(files[metadata_name].read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if not isinstance(metadata, dict):
            continue

        lod_entries = metadata.get("lods")
        if not isinstance(lod_entries, list) or len(lod_entries) < 2:
            continue

        referenced_lods: set[str] = set()
        valid_metadata = True
        for entry in lod_entries:
            if not isinstance(entry, dict):
                valid_metadata = False
                break
            name = str(entry.get("file") or "")
            if (
                not name
                or Path(name).name != name
                or "/" in name
                or "\\" in name
                or not _LOD_FILE_RE.search(name)
            ):
                valid_metadata = False
                break
            referenced_lods.add(name)

        actual_lods = {name for name in files if _LOD_FILE_RE.search(name)}
        if not valid_metadata or not referenced_lods or referenced_lods != actual_lods:
            continue

        level_values = [entry.get("level") for entry in lod_entries if isinstance(entry, dict)]
        if any(not isinstance(level, int) or isinstance(level, bool) for level in level_values):
            continue
        levels = set(level_values)
        if not levels or min(levels) != 0 or levels != set(range(max(levels) + 1)):
            continue

        try:
            created_at = float(job.get("created_at") or 0)
            updated_at = float(job.get("updated_at") or created_at)
        except (TypeError, ValueError, OverflowError):
            continue
        candidates.append({
            "job_id": str(job.get("id") or job_file.parent.name),
            "asset_id": str(asset_id),
            "job_dir": job_dir,
            "created_at": created_at,
            "updated_at": updated_at,
            "prep_file": prep_name,
            "metadata_file": metadata_name,
            "lod_files": sorted(referenced_lods, key=str.casefold),
            "files": files,
        })

    if not candidates:
        return None
    return max(candidates, key=lambda item: (item["updated_at"], item["created_at"], item["job_id"]))


def copy_approved_lod_bundle(bundle: dict[str, Any], destination_dir: Path | str) -> list[str]:
    """Copy a validated bundle without overwriting different files already in UnityImport."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("files"), dict):
        raise ValueError("Invalid approved LOD bundle.")
    job_dir = Path(bundle.get("job_dir", "")).resolve()
    if not job_dir.is_dir():
        raise ValueError("Approved job directory is unavailable.")
    destination = Path(destination_dir)
    destination.mkdir(parents=True, exist_ok=True)
    destination_resolved = destination.resolve()
    if destination_resolved.is_relative_to(job_dir) or job_dir.is_relative_to(destination_resolved):
        raise ValueError("Unity import destination must be outside the approved job directory.")

    files: dict[str, Path] = {}
    for name, raw_source in bundle["files"].items():
        if not isinstance(name, str) or Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("Unsafe LOD bundle filename.")
        source = Path(raw_source).resolve(strict=True)
        if not source.is_file() or not source.is_relative_to(job_dir):
            raise ValueError("LOD bundle source escaped its approved job directory.")
        if not (name.endswith("_prep.glb") or name.endswith("_lod_metadata.json") or _LOD_FILE_RE.search(name)):
            raise ValueError("Unexpected file in approved LOD bundle.")
        files[name] = source

    prep_count = sum(name.endswith("_prep.glb") for name in files)
    metadata_count = sum(name.endswith("_lod_metadata.json") for name in files)
    lod_count = sum(bool(_LOD_FILE_RE.search(name)) for name in files)
    if prep_count != 1 or metadata_count != 1 or lod_count < 2:
        raise ValueError("Approved LOD bundle must contain one prep GLB, one metadata sidecar, and at least two LOD GLBs.")

    missing: dict[str, Path] = {}
    for name, source in files.items():
        target = destination / name
        if target.exists():
            if not target.is_file() or _sha256(target) != _sha256(source):
                raise FileExistsError(f"Existing Unity import file differs; preserved without overwrite: {target}")
        else:
            missing[name] = source

    if not missing:
        return sorted(files, key=str.casefold)

    created: list[Path] = []
    staging_root = job_dir.parent
    with tempfile.TemporaryDirectory(prefix=".unity_lod_export_", dir=str(staging_root)) as temp_name:
        staging = Path(temp_name)
        try:
            for name, source in missing.items():
                shutil.copy2(source, staging / name)
            for name in missing:
                staged_file = staging / name
                target = destination / name
                os.rename(staged_file, target)
                created.append(target)
        except Exception:
            for target in created:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
            raise

    return sorted(files, key=str.casefold)
