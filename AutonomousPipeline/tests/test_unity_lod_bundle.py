import json
from pathlib import Path

import pytest

from tools.unity_lod_bundle import (
    copy_approved_lod_bundle,
    find_latest_approved_lod_bundle,
)


def _make_job(jobs_dir: Path, job_id: str, *, asset_id="asset-1", approved=True, created_at=1, bad_lod_path=None):
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    prep = job_dir / "tank_prep.glb"
    lod0 = job_dir / "tank_Chassis_LOD0.glb"
    lod1 = job_dir / "tank_Chassis_LOD1.glb"
    metadata = job_dir / "tank_lod_metadata.json"
    optimized = job_dir / "tank_optimized.glb"

    prep.write_bytes(b"prep-bundle-bytes")
    lod0.write_bytes(b"lod0-bytes")
    lod1.write_bytes(b"lod1-bytes")
    optimized.write_bytes(b"optimized-copy-not-for-lod-import")
    metadata.write_text(json.dumps({
        "lods": [
            {"level": 0, "file": lod0.name, "mesh_name": "Chassis", "screen_relative_size": 1.0},
            {"level": 1, "file": lod1.name, "mesh_name": "Chassis", "screen_relative_size": 0.25},
        ],
        "colliders": ["UCX_Chassis"],
    }), encoding="utf-8")

    outputs = []
    for path in (optimized, prep, lod0, lod1, metadata):
        local_path = bad_lod_path if path == lod1 and bad_lod_path is not None else path
        outputs.append({"filename": path.name, "local_path": str(local_path)})

    job = {
        "id": job_id,
        "asset_id": asset_id,
        "task_type": "mesh_optimize",
        "status": "approved" if approved else "awaiting_approval",
        "approved": approved,
        "created_at": created_at,
        "updated_at": created_at,
        "outputs": outputs,
    }
    (job_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return job_dir


def test_finds_latest_explicitly_approved_lod_bundle(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    _make_job(jobs, "pending-newer", approved=False, created_at=30)
    _make_job(jobs, "approved-older", approved=True, created_at=10)
    _make_job(jobs, "approved-newest", approved=True, created_at=20)

    bundle = find_latest_approved_lod_bundle(jobs, "asset-1")

    assert bundle is not None
    assert bundle["job_id"] == "approved-newest"
    assert bundle["prep_file"] == "tank_prep.glb"
    assert bundle["metadata_file"] == "tank_lod_metadata.json"
    assert set(bundle["lod_files"]) == {"tank_Chassis_LOD0.glb", "tank_Chassis_LOD1.glb"}
    assert "tank_optimized.glb" not in bundle["files"]


def test_ignores_unapproved_or_wrong_asset_jobs(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    _make_job(jobs, "not-approved", approved=False)
    _make_job(jobs, "other-asset", asset_id="asset-2", approved=True)

    assert find_latest_approved_lod_bundle(jobs, "asset-1") is None


def test_rejects_bundle_with_path_escape_or_missing_lod(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    outside = tmp_path / "outside.glb"
    outside.write_bytes(b"outside")
    _make_job(jobs, "escaped", bad_lod_path=outside)

    assert find_latest_approved_lod_bundle(jobs, "asset-1") is None


def test_rejects_metadata_path_traversal(tmp_path):
    jobs = tmp_path / "jobs"
    job_dir = _make_job(jobs, "traversal")
    metadata_path = job_dir / "tank_lod_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["lods"][1]["file"] = "../outside.glb"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

    assert find_latest_approved_lod_bundle(jobs, "asset-1") is None


def test_copy_is_idempotent_and_only_copies_import_bundle_files(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    _make_job(jobs, "approved")
    bundle = find_latest_approved_lod_bundle(jobs, "asset-1")
    assert bundle is not None

    destination = tmp_path / "UnityAssetLab" / "Assets" / "StudioImport" / "Tank"
    first = copy_approved_lod_bundle(bundle, destination)
    second = copy_approved_lod_bundle(bundle, destination)

    assert first == second
    assert set(first) == {
        "tank_prep.glb",
        "tank_lod_metadata.json",
        "tank_Chassis_LOD0.glb",
        "tank_Chassis_LOD1.glb",
    }
    assert not (destination / "tank_optimized.glb").exists()
    assert (destination / "tank_prep.glb").read_bytes() == b"prep-bundle-bytes"


def test_copy_conflict_preserves_existing_file_and_copies_nothing_else(tmp_path):
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    _make_job(jobs, "approved")
    bundle = find_latest_approved_lod_bundle(jobs, "asset-1")
    assert bundle is not None

    destination = tmp_path / "UnityImport" / "Tank"
    destination.mkdir(parents=True)
    existing = destination / "tank_prep.glb"
    existing.write_bytes(b"user-owned-different-file")

    with pytest.raises(FileExistsError):
        copy_approved_lod_bundle(bundle, destination)

    assert existing.read_bytes() == b"user-owned-different-file"
    assert not (destination / "tank_lod_metadata.json").exists()
    assert not (destination / "tank_Chassis_LOD0.glb").exists()
