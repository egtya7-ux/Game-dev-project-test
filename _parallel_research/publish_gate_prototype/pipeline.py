from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import re
import shutil
import struct
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from pyblish import api, util


ROLE_EXTENSIONS: dict[str, set[str]] = {
    "model": {".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply"},
    "texture": {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".exr"},
    "preview": {".png", ".jpg", ".jpeg", ".webp"},
    "audio": {".wav", ".ogg", ".mp3", ".flac"},
    "video": {".mp4", ".mov", ".webm"},
    "source": {".blend", ".blend1", ".fbx", ".obj", ".glb", ".gltf"},
    "metadata": {".json"},
}
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class PublishGateError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative_path(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PublishGateError("Each file path must be a non-empty relative string.")
    if "\x00" in value or "\\" in value:
        raise PublishGateError(f"Invalid path separators or null byte: {value!r}")
    if PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute():
        raise PublishGateError(f"Absolute paths are not allowed: {value!r}")
    parts = PurePosixPath(value).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise PublishGateError(f"Path traversal or empty path component: {value!r}")
    if ":" in parts[0]:
        raise PublishGateError(f"Drive-qualified paths are not allowed: {value!r}")
    return PurePosixPath(*parts).as_posix()


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_file_signature(path: Path) -> None:
    suffix = path.suffix.lower()
    size = path.stat().st_size

    if suffix == ".glb":
        if size < 20:
            raise PublishGateError(f"GLB is shorter than the minimum header and JSON chunk: {path.name}")
        with path.open("rb") as stream:
            header = stream.read(12)
            magic, version, declared_length = struct.unpack("<4sII", header)
            if magic != b"glTF" or version != 2 or declared_length != size:
                raise PublishGateError(
                    f"Invalid GLB header/version/length: {path.name} "
                    f"(magic={magic!r}, version={version}, declared={declared_length}, actual={size})"
                )

            offset = 12
            json_chunk = None
            while offset < size:
                chunk_header = stream.read(8)
                if len(chunk_header) != 8:
                    raise PublishGateError(f"Truncated GLB chunk header: {path.name}")
                chunk_length, chunk_type = struct.unpack("<II", chunk_header)
                if chunk_length % 4 != 0 or offset + 8 + chunk_length > size:
                    raise PublishGateError(f"Invalid GLB chunk length: {path.name}")
                chunk_data = stream.read(chunk_length)
                if len(chunk_data) != chunk_length:
                    raise PublishGateError(f"Truncated GLB chunk data: {path.name}")
                if chunk_type == 0x4E4F534A:
                    if offset != 12 or json_chunk is not None:
                        raise PublishGateError(f"GLB JSON chunk must be first and unique: {path.name}")
                    json_chunk = chunk_data
                offset += 8 + chunk_length

        if offset != size or json_chunk is None:
            raise PublishGateError(f"GLB is missing its JSON chunk: {path.name}")
        try:
            document = json.loads(json_chunk.rstrip(b" \t\r\n\0").decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise PublishGateError(f"Invalid GLB JSON chunk: {path.name}: {exc}") from exc
        asset_info = document.get("asset") if isinstance(document, dict) else None
        if not isinstance(asset_info, dict) or asset_info.get("version") != "2.0":
            raise PublishGateError(f"GLB JSON must declare asset.version '2.0': {path.name}")

    elif suffix == ".gltf":
        try:
            with path.open("r", encoding="utf-8") as stream:
                document = json.load(stream)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise PublishGateError(f"Invalid glTF JSON: {path.name}: {exc}") from exc
        asset_info = document.get("asset") if isinstance(document, dict) else None
        if not isinstance(asset_info, dict) or asset_info.get("version") != "2.0":
            raise PublishGateError(f"glTF must declare asset.version '2.0': {path.name}")

    elif suffix == ".png":
        with path.open("rb") as stream:
            signature = stream.read(8)
        if signature != b"\x89PNG\r\n\x1a\n":
            raise PublishGateError(f"Invalid PNG signature: {path.name}")

    elif suffix in {".jpg", ".jpeg"}:
        with path.open("rb") as stream:
            signature = stream.read(3)
        if not signature.startswith(b"\xff\xd8\xff"):
            raise PublishGateError(f"Invalid JPEG signature: {path.name}")

    elif suffix == ".wav":
        with path.open("rb") as stream:
            header = stream.read(12)
        if len(header) != 12 or header[:4] != b"RIFF" or header[8:12] != b"WAVE":
            raise PublishGateError(f"Invalid WAV header: {path.name}")

    elif suffix == ".json":
        try:
            with path.open("r", encoding="utf-8") as stream:
                json.load(stream)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise PublishGateError(f"Invalid JSON metadata: {path.name}: {exc}") from exc


class CollectFiles(api.Collector):
    order = 0
    label = "Collect manifest files"

    def process(self, context):
        manifest = context.data["manifest"]
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise PublishGateError("Manifest must be an object with schema_version=1.")

        asset_id = manifest.get("asset_id")
        display_name = manifest.get("display_name")
        version = manifest.get("version")
        files = manifest.get("files")

        if not isinstance(asset_id, str) or not ASSET_ID_RE.fullmatch(asset_id):
            raise PublishGateError("asset_id must be 1-128 safe ASCII letters, numbers, dots, underscores or hyphens.")
        if not isinstance(display_name, str) or not display_name.strip():
            raise PublishGateError("display_name is required.")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise PublishGateError("version must be a positive integer.")
        if not isinstance(files, list) or not files:
            raise PublishGateError("files must be a non-empty array.")

        seen_paths: set[str] = set()
        for entry in files:
            if not isinstance(entry, dict):
                raise PublishGateError("Each files[] entry must be an object.")
            relative_path = _safe_relative_path(entry.get("path"))
            role = entry.get("role")
            required = entry.get("required", True)
            if role not in ROLE_EXTENSIONS:
                raise PublishGateError(f"Unsupported file role for {relative_path!r}: {role!r}")
            if not isinstance(required, bool):
                raise PublishGateError(f"required must be boolean for {relative_path!r}")
            if relative_path.casefold() in seen_paths:
                raise PublishGateError(f"Duplicate manifest path: {relative_path}")
            seen_paths.add(relative_path.casefold())

            context.create_instance(
                relative_path,
                family="publish_file",
                relative_path=relative_path,
                role=role,
                required=required,
                asset_id=asset_id,
                version=version,
                skipped=False,
            )


class ValidateFiles(api.Validator):
    order = 1
    label = "Validate file paths, formats and hashes"
    families = ["publish_file"]

    def process(self, instance):
        context = instance.context
        input_root = Path(context.data["input_root"]).resolve(strict=True)
        relative_path = instance.data["relative_path"]
        candidate = input_root.joinpath(*PurePosixPath(relative_path).parts)

        if not candidate.exists():
            if instance.data["required"]:
                raise PublishGateError(f"Required file is missing: {relative_path}")
            instance.data["skipped"] = True
            context.data.setdefault("optional_files_missing", []).append(relative_path)
            return

        resolved = candidate.resolve(strict=True)
        if not _is_within(resolved, input_root):
            raise PublishGateError(f"File resolves outside the input root: {relative_path}")
        if not resolved.is_file():
            raise PublishGateError(f"Expected a regular file: {relative_path}")

        suffix = resolved.suffix.lower()
        role = instance.data["role"]
        if suffix not in ROLE_EXTENSIONS[role]:
            allowed = ", ".join(sorted(ROLE_EXTENSIONS[role]))
            raise PublishGateError(
                f"{relative_path} has extension {suffix!r}, not allowed for role {role!r}. "
                f"Allowed: {allowed}"
            )

        size = resolved.stat().st_size
        if size <= 0:
            raise PublishGateError(f"File is empty: {relative_path}")

        _validate_file_signature(resolved)
        instance.data["source_path"] = str(resolved)
        instance.data["size_bytes"] = size
        instance.data["sha256"] = sha256_file(resolved)


class ExtractToStaging(api.Extractor):
    order = 2
    label = "Copy validated files into scratch staging"
    families = ["publish_file"]

    def process(self, instance):
        if instance.data["skipped"]:
            return

        context = instance.context
        staging_root = Path(context.data["staging_root"])
        asset_id = instance.data["asset_id"]
        version = instance.data["version"]
        run_id = context.data["run_id"]
        stage_dir = staging_root / asset_id / f"v{version:04d}" / run_id
        context.data["stage_dir"] = str(stage_dir)

        role_dir = stage_dir / instance.data["role"]
        destination = role_dir.joinpath(
            *PurePosixPath(instance.data["relative_path"]).parts
        )
        destination.parent.mkdir(parents=True, exist_ok=True)

        if destination.exists():
            raise PublishGateError(f"Refusing to overwrite staged file: {destination}")

        temporary = destination.with_name(destination.name + ".partial")
        try:
            shutil.copy2(instance.data["source_path"], temporary)
            copied_hash = sha256_file(temporary)
            if copied_hash != instance.data["sha256"]:
                raise PublishGateError(f"Hash mismatch after staging: {destination.name}")
            temporary.replace(destination)
        finally:
            if temporary.exists():
                temporary.unlink()

        context.data.setdefault("staged_files", []).append(
            {
                "role": instance.data["role"],
                "source_relative_path": instance.data["relative_path"],
                "staged_path": str(destination),
                "size_bytes": destination.stat().st_size,
                "sha256": copied_hash,
            }
        )
        context.data["stage_dir"] = str(stage_dir)


class DryRunIntegrator(api.Integrator):
    order = 3
    label = "Write non-promoting publish plan"

    def process(self, context):
        prior_failures = [
            result for result in context.data.get("results", [])
            if result.get("error") is not None
        ]
        if prior_failures:
            return

        staged_files = context.data.get("staged_files", [])
        if not staged_files:
            raise PublishGateError("No validated files were staged; nothing can be proposed.")

        manifest = context.data["manifest"]
        stage_dir = Path(context.data["stage_dir"])
        plan = {
            "schema_version": 1,
            "dry_run": True,
            "promotion_authorized": False,
            "published": False,
            "status": "awaiting_manual_review",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "asset": {
                "asset_id": manifest["asset_id"],
                "display_name": manifest["display_name"],
                "version": manifest["version"],
            },
            "files": staged_files,
            "optional_files_missing": context.data.get("optional_files_missing", []),
            "proposed_next_action": "Review staged files, then promote through the platform's approved service.",
        }
        plan_path = stage_dir / "promotion-plan.json"
        plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        context.data["promotion_plan_path"] = str(plan_path)


def run_publish(
    manifest_path: Path | str,
    input_root: Path | str,
    staging_root: Path | str,
) -> dict[str, Any]:
    manifest_file = Path(manifest_path).resolve(strict=True)
    input_path = Path(input_root).resolve(strict=True)
    staging_path = Path(staging_root).resolve()

    if not manifest_file.is_file():
        raise PublishGateError(f"Manifest is not a file: {manifest_file}")
    if not input_path.is_dir():
        raise PublishGateError(f"Input root is not a directory: {input_path}")
    if staging_path == input_path or _is_within(staging_path, input_path):
        raise PublishGateError("Staging root must be outside the input root.")
    if _is_within(input_path, staging_path):
        raise PublishGateError("Input root must not be inside the staging root.")

    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PublishGateError(f"Could not read manifest: {exc}") from exc

    run_id = uuid.uuid4().hex[:12]
    context = api.Context()
    context.data.update(
        {
            "manifest": manifest,
            "input_root": str(input_path),
            "staging_root": str(staging_path),
            "run_id": run_id,
            "optional_files_missing": [],
            "staged_files": [],
        }
    )

    logging.getLogger("pyblish.plugin").setLevel(logging.CRITICAL)
    logging.getLogger("pyblish.logic").setLevel(logging.CRITICAL)
    engine_output = io.StringIO()
    with contextlib.redirect_stdout(engine_output):
        util.publish(
            context,
            plugins=[CollectFiles, ValidateFiles, ExtractToStaging, DryRunIntegrator],
        )

    results = context.data.get("results", [])
    failures = [
        {
            "plugin": getattr(result.get("plugin"), "__name__", "unknown"),
            "error": str(result.get("error")),
        }
        for result in results
        if result.get("error") is not None
    ]
    ok = not failures and bool(context.data.get("promotion_plan_path"))
    staging_cleaned = False
    if not ok:
        raw_stage_dir = context.data.get("stage_dir")
        if raw_stage_dir:
            failed_stage = Path(raw_stage_dir).resolve()
            canonical_staging_root = staging_path.resolve()
            if failed_stage != canonical_staging_root and _is_within(failed_stage, canonical_staging_root):
                shutil.rmtree(failed_stage, ignore_errors=True)
                staging_cleaned = True
        context.data["staged_files"] = []
        context.data.pop("promotion_plan_path", None)

    return {
        "ok": ok,
        "failed_stage_cleaned": staging_cleaned,
        "run_id": run_id,
        "asset_id": manifest.get("asset_id") if isinstance(manifest, dict) else None,
        "engine_messages": engine_output.getvalue().strip(),
        "plugin_results": [
            {
                "plugin": getattr(result.get("plugin"), "__name__", "unknown"),
                "success": bool(result.get("success")),
                "duration_ms": result.get("duration"),
                "error": str(result.get("error")) if result.get("error") else None,
            }
            for result in results
        ],
        "staged_files": context.data.get("staged_files", []),
        "optional_files_missing": context.data.get("optional_files_missing", []),
        "promotion_plan_path": context.data.get("promotion_plan_path"),
        "promotion_authorized": False,
        "published": False,
        "failures": failures,
    }
