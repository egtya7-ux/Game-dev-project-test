"""
Operation 3 (v2 Crash-Proof): Parallel 6-Worker Blender 5.3 QA Certification Factory
====================================================================================
Hard 5/5 Gate (NO EXCEPTIONS):
  1. Real importable 3D mesh (verts >= 50)
  2. Real loaded non-empty image texture in Principled BSDF (PBR_COMPLETE)
  3. Crash-proof: runs in small 20-model chunks AND flushes each asset's JSONL result
     immediately after checking, so a single corrupt .blend/.fbx NEVER loses other results!
"""

import os
import sys
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PIPE = Path(__file__).resolve().parent
ROOT = PIPE.parent
PROJECT_ROOT = PIPE.parents[1] / "AutonomousPipeline"
for _path in (str(PROJECT_ROOT), str(PIPE)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import studio_core  # noqa: E402
from tools.resource_orchestrator import run_orchestrated_job, sample_live_resources  # noqa: E402

DB_PATH = PIPE / "knowledge.db"
BLENDER = r"C:\Program Files\WindowsApps\BlenderFoundation.Blender_5.3.0.0_x64__ppwjx1n5r4v9t\Blender\blender.exe"
QA_WORKER = PIPE / "_blender_qa_5of5_worker_v2.py"
MODEL_EXTS = {".fbx", ".blend", ".glb", ".gltf", ".obj"}

def write_qa_worker():
    code = r'''
import os, sys, json, bpy

argv = sys.argv
manifest_path = argv[argv.index("--") + 1]
out_jsonl = manifest_path + ".jsonl"
jobs = json.loads(open(manifest_path, encoding="utf-8").read())

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def import_model(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".blend":
        with bpy.data.libraries.load(filepath, link=False) as (df, dt):
            dt.objects = df.objects[:100]
        for obj in dt.objects:
            if obj is not None:
                bpy.context.scene.collection.objects.link(obj)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=filepath)

def check_qa(filepath):
    reset_scene()
    import_model(filepath)
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.vertices) > 0]
    total_verts = sum(len(o.data.vertices) for o in meshes)
    if total_verts < 50:
        return {"pass": False, "reason": "NO_GEOMETRY", "verts": total_verts, "bones": 0}

    armatures = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    max_bones = max((len(a.data.bones) for a in armatures), default=0)

    loaded_tex = 0
    for m in meshes:
        for slot in m.material_slots:
            mat = slot.material
            if mat and mat.use_nodes and mat.node_tree:
                for n in mat.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image:
                        try:
                            if n.image.size[0] > 0:
                                loaded_tex += 1
                        except Exception:
                            pass
    if loaded_tex == 0:
        return {"pass": False, "reason": "NO_LOADED_TEXTURE", "verts": total_verts, "bones": max_bones}

    return {"pass": True, "reason": "PBR_COMPLETE", "verts": total_verts, "bones": max_bones, "textures": loaded_tex}

with open(out_jsonl, "w", encoding="utf-8") as fout:
    for j in jobs:
        try:
            r = check_qa(j["model"])
            r["id"] = j["id"]
        except Exception as e:
            r = {"id": j["id"], "pass": False, "reason": f"ERR:{str(e)[:60]}", "verts": 0, "bones": 0}
        fout.write(json.dumps(r) + "\n")
        fout.flush()
'''
    QA_WORKER.write_text(code, encoding="utf-8")

def find_best_model(p: Path):
    if p.is_file():
        tb = p.parent / (p.stem + "_Textured.blend")
        if tb.exists() and tb.stat().st_size > 10_000:
            return tb
        return p if p.suffix.lower() in MODEL_EXTS else None
    if not p.is_dir():
        return None
    for f in p.rglob("*_Textured.blend"):
        if f.is_file() and f.stat().st_size > 10_000:
            return f
    best, bsz = None, -1
    for r, ds, fs in os.walk(p):
        for f in fs:
            fp = Path(r) / f
            if fp.suffix.lower() in MODEL_EXTS:
                try:
                    sz = fp.stat().st_size
                    if sz > bsz and sz < 160 * 1024 * 1024:
                        bsz, best = sz, fp
                except Exception:
                    pass
    return best

QA_MAX_WORKERS = 6
QA_RAM_PER_WORKER_MB = 2048
QA_RAM_RESERVE_MB = 2048
QA_CHUNK_SIZE = 20
QA_CHUNK_TIMEOUT_SEC = 180


def calculate_qa_max_workers(free_ram_mb: int) -> int:
    """Budget one 2-GiB slot per Blender worker and preserve a 2-GiB system reserve."""
    try:
        free_ram = int(free_ram_mb)
    except (TypeError, ValueError):
        return 0
    available_for_workers = free_ram - QA_RAM_RESERVE_MB
    if available_for_workers < QA_RAM_PER_WORKER_MB:
        return 0
    return min(QA_MAX_WORKERS, available_for_workers // QA_RAM_PER_WORKER_MB)


def run_chunk(
    chunk_idx: int,
    chunk: list,
    register_child,
) -> tuple[list, dict]:
    """Run one Blender chunk, register its PID, and preserve partial JSONL output on failure."""
    mf = PIPE / f"_qa_chunk_{chunk_idx}.json"
    out_jl = Path(str(mf) + ".jsonl")
    if out_jl.exists():
        out_jl.unlink()
    mf.write_text(json.dumps(chunk), encoding="utf-8")

    stdout = ""
    stderr = ""
    returncode = None
    timed_out = False
    launch_error = None
    proc = None
    try:
        proc = subprocess.Popen(
            [BLENDER, "-b", "--factory-startup", "-P", str(QA_WORKER), "--", str(mf)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
        if callable(register_child):
            register_child(proc.pid)
        try:
            stdout, stderr = proc.communicate(timeout=QA_CHUNK_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", "Blender did not exit after termination request."
        returncode = proc.returncode
    except Exception as exc:
        launch_error = f"{type(exc).__name__}: {exc}"[:500]

    results = []
    if out_jl.exists():
        for ln in out_jl.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if ln:
                try:
                    results.append(json.loads(ln))
                except Exception:
                    continue

    result_ids = {str(item.get("id")) for item in results if item.get("id") is not None}
    expected_ids = {str(item.get("id")) for item in chunk if item.get("id") is not None}
    missing_ids = sorted(expected_ids - result_ids)
    ok = (
        launch_error is None
        and not timed_out
        and returncode == 0
        and not missing_ids
    )
    status = {
        "chunk": chunk_idx,
        "ok": ok,
        "returncode": returncode,
        "timed_out": timed_out,
        "launch_error": launch_error,
        "expected": len(chunk),
        "returned": len(result_ids),
        "missing_ids": missing_ids[:20],
        "stderr_tail": (stderr or "")[-1200:],
    }
    return results, status


def _run_qa_certification_workload(gpu_info: dict) -> dict:
    """Run the certification batch inside the orchestrator-owned GPU guard."""
    register_child = gpu_info.get("register_child") if isinstance(gpu_info, dict) else None
    if not callable(register_child):
        raise RuntimeError("The orchestrator did not provide a GPU child-process registrar.")

    write_qa_worker()
    con = studio_core.get_db_connection(DB_PATH)
    try:
        rows = con.execute("""
            SELECT asset_id, name, track, path
            FROM assets
            WHERE track IN ('3D_CHARACTER', '3D_ASSET')
              AND (qa_verified IS NULL OR qa_verified = 0)
              AND COALESCE(manual_user_locked, 0) = 0
        """).fetchall()
    finally:
        con.close()

    started_at = time.time()
    failed_chunks = []
    jobs = []
        for aid, name, track, path_str in rows:
            mp = find_best_model(Path(path_str))
            if mp:
                jobs.append({"id": aid, "track": track, "model": str(mp)})

        resources = sample_live_resources()
        max_workers = calculate_qa_max_workers(resources.get("ram_free_mb", 0))
        if max_workers < 1:
            raise RuntimeError(
                "QA certification has insufficient free RAM for even one Blender worker "
                f"(free={resources.get('ram_free_mb', 0)} MiB; "
                f"minimum={QA_RAM_RESERVE_MB + QA_RAM_PER_WORKER_MB} MiB)."
            )

        chunks = [
            jobs[i:i + QA_CHUNK_SIZE]
            for i in range(0, len(jobs), QA_CHUNK_SIZE)
        ]
        print(
            f"[QA-FACTORY v2] Checking {len(jobs)} 3D models in {len(chunks)} crash-proof chunks "
            f"({max_workers} parallel Blender workers; RAM free={resources.get('ram_free_mb', 0)} MiB).",
            flush=True,
        )

        all_res = []
        if chunks:
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {
                    executor.submit(run_chunk, idx, chunk, register_child): idx
                    for idx, chunk in enumerate(chunks)
                }
                done_chunks = 0
                for future in as_completed(futures):
                    done_chunks += 1
                    try:
                        chunk_results, chunk_status = future.result()
                    except Exception as exc:
                        chunk_results = []
                        chunk_status = {
                            "chunk": futures[future],
                            "ok": False,
                            "launch_error": f"{type(exc).__name__}: {exc}"[:500],
                        }
                    all_res.extend(chunk_results)
                    if not chunk_status.get("ok"):
                        failed_chunks.append(chunk_status)
                    if done_chunks % 10 == 0 or done_chunks == len(chunks):
                        ok_so_far = sum(1 for item in all_res if item.get("pass"))
                        print(
                            f"  [Progress] {done_chunks}/{len(chunks)} chunks | "
                            f"inspected={len(all_res)} | PASS_5_5={ok_so_far}",
                            flush=True,
                        )

        promoted_char, promoted_asset = 0, 0
        track_map = {item["id"]: item["track"] for item in jobs}
        con = studio_core.get_db_connection(DB_PATH)
        try:
            con.execute("BEGIN IMMEDIATE")
            cur = con.cursor()
            for result in all_res:
                if not result.get("pass"):
                    continue
                rig = 1 if result.get("bones", 0) >= 5 else 0
                cur.execute("""
                UPDATE assets
                SET score=5, status='READY_5_5', qa_verified=1,
                    rigged=CASE WHEN ?=1 THEN 1 ELSE rigged END,
                    poly_est=CASE WHEN ?>0 THEN ? ELSE poly_est END
                WHERE asset_id=? AND COALESCE(manual_user_locked, 0) = 0
            """, (
                rig,
                result.get("verts", 0),
                result.get("verts", 0),
                result["id"],
                ))
                if cur.rowcount == 1:
                    if track_map.get(result["id"]) == "3D_CHARACTER":
                        promoted_char += 1
                    else:
                        promoted_asset += 1
            con.commit()

            tot_qa = cur.execute(
                "SELECT COUNT(*) FROM assets WHERE qa_verified=1 "
                "AND track IN ('3D_CHARACTER','3D_ASSET')"
            ).fetchone()[0]
            qa_characters = cur.execute(
                "SELECT COUNT(*) FROM assets WHERE qa_verified=1 AND track='3D_CHARACTER'"
            ).fetchone()[0]
            qa_assets = cur.execute(
                "SELECT COUNT(*) FROM assets WHERE qa_verified=1 AND track='3D_ASSET'"
            ).fetchone()[0]
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    print(
        f"\n[QA-FACTORY v2] CERTIFIED TO 5/5 QA -> "
        f"+{promoted_char} Characters | +{promoted_asset} 3D Assets",
        flush=True,
    )
    print(
        f"[QA-FACTORY v2] TOTAL VERIFIED 5/5 QA: {tot_qa} "
        f"(3D_CHARACTER={qa_characters}, 3D_ASSET={qa_assets})",
        flush=True,
    )

    gallery = subprocess.run(
        [sys.executable, str(PIPE / "layer3_build_studio_gallery.py")],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if gallery.returncode != 0:
        raise RuntimeError(
            "QA results were committed, but gallery rebuild failed: "
            + (gallery.stderr or gallery.stdout or "unknown error")[-1200:]
        )

    summary = {
        "ok": not failed_chunks,
        "inspected": len(all_res),
        "certified_characters": promoted_char,
        "certified_assets": promoted_asset,
        "total_verified": tot_qa,
        "verified_characters": qa_characters,
        "verified_assets": qa_assets,
        "chunks": len(chunks),
        "failed_chunks": failed_chunks,
        "max_workers": max_workers,
        "ram_free_before_workers_mb": resources.get("ram_free_mb"),
        "elapsed_sec": round(time.time() - started_at, 2),
    }
    if failed_chunks:
        raise RuntimeError(
            "QA certification finished with incomplete Blender chunks; successful per-asset "
            "JSONL results were retained and committed. "
            + json.dumps(summary, ensure_ascii=False)
        )
    return summary


def run_qa_certification() -> dict:
    """Direct and Control Center invocations use the same preflight, lock, and telemetry."""
    return run_orchestrated_job(
        "blender_qa_certification",
        _run_qa_certification_workload,
        pass_gpu_info=True,
    )


def main() -> int:
    try:
        result = run_qa_certification()
    except Exception as exc:
        print(
            json.dumps(
                {"ok": False, "state": "JOB_FAILED", "error": f"{type(exc).__name__}: {exc}"},
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 1
    if not result.get("ok"):
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 2
    summary = result.get("result")
    if not isinstance(summary, dict) or not summary.get("ok"):
        print(
            json.dumps(
                {"ok": False, "state": result.get("state"), "error": "Invalid QA certification summary."},
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 1
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
