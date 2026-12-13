"""Central Hybrid Resource Orchestrator for G:\Games-dev Studio Backbone.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Built strictly on top of `tools/gpu_guard.py` (`Assets/_Pipeline/gpu.lock`) —
NEVER creates a competing GPU lock system.

Provides:
  1. Live dynamic VRAM (`nvidia-smi`) and System RAM (`GlobalMemoryStatusEx`) telemetry.
  2. Model-specific preflight checks (never assumes RAM offload guarantees execution).
  3. Explicit blocked/waiting states (`READY`, `READY_WITH_LOWVRAM_OFFLOAD`,
     `WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS`, `BLOCKED_INSUFFICIENT_VRAM`,
     `BLOCKED_INSUFFICIENT_RAM`, `BLOCKED_GPU_LOCK_HELD`, `EXTERNAL_SERVER_ONLY`,
     `LICENSE_REVIEW_REQUIRED`).
  4. Never force-closes user applications without explicit approval.
  5. JSONL execution telemetry in `AutonomousPipeline/logs/resource_orchestrator_telemetry.jsonl`.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_PIPELINE_ROOT = Path(__file__).resolve().parent.parent
if str(_PIPELINE_ROOT) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_ROOT))

from tools import gpu_guard  # noqa: E402

TELEMETRY_LOG = _PIPELINE_ROOT / "logs" / "resource_orchestrator_telemetry.jsonl"


@dataclass(frozen=True)
class WorkloadProfile:
    """Resource, licensing, and execution profile for a studio backbone workload."""

    workload_id: str
    display_name: str
    classification: str
    min_vram_mb: int
    recommended_vram_mb: int
    min_free_ram_mb: int
    supports_lowvram: bool
    supports_cpu_offload: bool
    supports_tiling: bool
    uses_comfyui: bool
    sequential_only: bool
    requires_unity_stopped: bool
    code_license: str
    model_license: str
    commercial_cleared: bool
    external_server_only: bool = False
    notes: str = ""


BACKBONE_PROFILES: dict[str, WorkloadProfile] = {
    "hunyuan3d_paint": WorkloadProfile(
        workload_id="hunyuan3d_paint",
        display_name="Hunyuan3D 2.1 PBR Paint (ComfyUI --lowvram)",
        classification="LICENSE_ACCEPTED_SUBJECT_TO_TERMS",
        min_vram_mb=5500,
        recommended_vram_mb=21000,
        min_free_ram_mb=12000,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=True,
        uses_comfyui=True,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Tencent Hunyuan 3D 2.1 Community",
        model_license="Tencent Hunyuan 3D 2.1 Community (Commercial/Regional restrictions)",
        commercial_cleared=True,
        notes="Owner accepted the current Tencent Community License; use remains subject to Territory, >1M MAU, AUP, no-other-model-training, and third-party disclosure terms. First RTX 5060 8GB inference still requires explicit low-VRAM approval.",
    ),
    "hunyuan3d_shape": WorkloadProfile(
        workload_id="hunyuan3d_shape",
        display_name="Hunyuan3D 2.1 Shape Generation (DiT)",
        classification="RESOURCE_LIMITED",
        min_vram_mb=7200,
        recommended_vram_mb=10000,
        min_free_ram_mb=16000,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=True,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Tencent Hunyuan 3D 2.1 Community",
        model_license="Tencent Hunyuan 3D 2.1 Community (Weights not downloaded)",
        commercial_cleared=False,
        notes="Official spec ~10GB VRAM (~29GB combined with paint). Weights not downloaded.",
    ),
    "unirig": WorkloadProfile(
        workload_id="unirig",
        display_name="VAST-AI UniRig (Auto-Rigging)",
        classification="RESOURCE_LIMITED",
        min_vram_mb=7200,
        recommended_vram_mb=8192,
        min_free_ram_mb=12000,
        supports_lowvram=False,
        supports_cpu_offload=False,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="MIT",
        model_license="MIT (Weights ~3-5GB not downloaded)",
        commercial_cleared=True,
        notes="Repo lists 8GB VRAM minimum with zero safety margin; requires isolated Py3.11 venv.",
    ),
    "skintokens": WorkloadProfile(
        workload_id="skintokens",
        display_name="SkinTokens / TokenRig (UniRig Successor)",
        classification="EXTERNAL_SERVER_ONLY",
        min_vram_mb=14000,
        recommended_vram_mb=16000,
        min_free_ram_mb=16000,
        supports_lowvram=False,
        supports_cpu_offload=False,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="MIT",
        model_license="MIT (Qwen3-0.6B backbone)",
        commercial_cleared=True,
        external_server_only=True,
        notes="Official minimum >=14GB VRAM; exceeds RTX 5060 8GB local budget.",
    ),
    "autoremesher": WorkloadProfile(
        workload_id="autoremesher",
        display_name="AutoRemesher (Quad Remeshing)",
        classification="INTEGRATION_PRESENT_BUT_INCOMPLETE",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=2048,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=False,
        requires_unity_stopped=False,
        code_license="MIT",
        model_license="N/A (Algorithmic C++)",
        commercial_cleared=True,
        notes="Quad-remeshing only (not universal mesh repair); C++ source cloned in Tools/AutoRemesher (unbuilt).",
    ),
    "flux1_schnell_q4": WorkloadProfile(
        workload_id="flux1_schnell_q4",
        display_name="FLUX.1-schnell GGUF Q4_K_S (ComfyUI-GGUF)",
        classification="READY_FOR_CONTROLLED_TEST",
        min_vram_mb=5500,
        recommended_vram_mb=8192,
        min_free_ram_mb=14000,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=True,
        uses_comfyui=True,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Apache 2.0 (ComfyUI-GGUF)",
        model_license="Apache 2.0 (FLUX.1-schnell; weights ~8-10GB not downloaded yet)",
        commercial_cleared=True,
        notes="ComfyUI-GGUF node installed; awaits explicit weight download approval.",
    ),
    "material_maker": WorkloadProfile(
        workload_id="material_maker",
        display_name="Material Maker (Procedural PBR)",
        classification="INTEGRATION_PRESENT_BUT_INCOMPLETE",
        min_vram_mb=512,
        recommended_vram_mb=1024,
        min_free_ram_mb=2048,
        supports_lowvram=True,
        supports_cpu_offload=False,
        supports_tiling=True,
        uses_comfyui=False,
        sequential_only=False,
        requires_unity_stopped=False,
        code_license="MIT",
        model_license="N/A (Procedural)",
        commercial_cleared=True,
        notes="MIT source cloned in Tools/material-maker; needs prebuilt Windows release binary.",
    ),
    "gvhmr": WorkloadProfile(
        workload_id="gvhmr",
        display_name="GVHMR (Video 3D Human Motion Recovery)",
        classification="RESEARCH_ONLY",
        min_vram_mb=12000,
        recommended_vram_mb=16000,
        min_free_ram_mb=16000,
        supports_lowvram=False,
        supports_cpu_offload=False,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Non-Commercial Research",
        model_license="Non-Commercial Research + Proprietary MPI SMPL registration",
        commercial_cleared=False,
        external_server_only=True,
        notes="12-16GB VRAM recommended, Linux-targeted, non-commercial SMPL license.",
    ),
    "trellis": WorkloadProfile(
        workload_id="trellis",
        display_name="Microsoft TRELLIS (Image-to-3D)",
        classification="EXTERNAL_SERVER_ONLY",
        min_vram_mb=16000,
        recommended_vram_mb=24000,
        min_free_ram_mb=24000,
        supports_lowvram=False,
        supports_cpu_offload=False,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="MIT",
        model_license="MIT",
        commercial_cleared=True,
        external_server_only=True,
        notes="Officially requires 16GB+ VRAM and Linux-tested stack. Do NOT install locally on RTX 5060 8GB.",
    ),
    "game_asset_prep": WorkloadProfile(
        workload_id="game_asset_prep",
        display_name="Blender 5.3 Game-Asset Prep Worker + gltf-transform",
        classification="INSTALLED_AND_VERIFIED",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=2048,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=False,
        requires_unity_stopped=False,
        code_license="Studio-Owned / MIT (gltf-transform)",
        model_license="N/A",
        commercial_cleared=True,
        notes="CPU-only geometry prep (LOD0-2, UCX colliders, wheel pivots, MaskMap, meshopt GLB).",
    ),
    "blender_headless_geometry": WorkloadProfile(
        workload_id="blender_headless_geometry",
        display_name="Blender 5.3 Headless Mesh Cleanup and Rigify",
        classification="LOCAL_BLENDER_WORKLOAD",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=2048,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Blender GPL / Studio-owned scripts",
        model_license="N/A (no external model)",
        commercial_cleared=True,
        notes="Headless mesh cleanup and Rigify; RAM preflight plus the existing shared GPU lock and child-PID lifecycle guard. No model-specific VRAM threshold is asserted.",
    ),
    "blender_studio_factory": WorkloadProfile(
        workload_id="blender_studio_factory",
        display_name="Blender 5.3 Studio Factory Worker",
        classification="LOCAL_BLENDER_WORKLOAD",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=2048,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Blender GPL / Studio-owned factory scripts",
        model_license="Config-selected Ollama models.supervisor_model used by optional PBR Art Director (license review required)",
        commercial_cleared=False,
        notes="Per-asset Blender factory actions. PBR planning can invoke the configured local Ollama supervisor model when original textures are missing; keep commercial use blocked until that model's license is reviewed. Explicit non-commercial opt-in is required meanwhile.",
    ),
    "blender_qa_certification": WorkloadProfile(
        workload_id="blender_qa_certification",
        display_name="Blender 5.3 Six-Worker QA Certification",
        classification="LOCAL_BLENDER_QA_WORKLOAD",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=4096,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Blender GPL / Studio-owned QA worker script",
        model_license="N/A (deterministic mesh and loaded-texture checks; no AI model)",
        commercial_cleared=True,
        notes="Directly guarded six-worker maximum. Runtime concurrency is capped at one worker per 2 GiB free RAM after retaining a 2 GiB system reserve; no model-specific VRAM minimum is asserted.",
    ),
    "strict_original_relink": WorkloadProfile(
        workload_id="strict_original_relink",
        display_name="Strict Original-Only Texture Relinking + Local Vision QA",
        classification="LOCAL_BLENDER_AND_VISION_WORKLOAD",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=4096,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Blender GPL / Studio-owned strict relink worker",
        model_license="Local Ollama model aliases: qwen35-08b-vision:latest, qwen3vl-8b-vision:latest, gemma4-e4b-vision:latest; exact model manifests and applicable terms require confirmation.",
        commercial_cleared=False,
        notes="Uses Blender EEVEE plus local Ollama vision verification. No model-specific VRAM minimum is asserted. Commercial execution remains fail-closed until exact local model builds and licenses are verified.",
    ),
    "three_d_team_factory": WorkloadProfile(
        workload_id="three_d_team_factory",
        display_name="Provider-Aware 3D Team and Blender Factory",
        classification="LOCAL_BLENDER_AND_MULTI_MODEL_WORKFLOW",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=4096,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=True,
        code_license="Blender GPL / Studio-owned factory scripts and MCP integration",
        model_license="Coordinator, enabled 3D station models and independent Vision QA are selected from config.json; exact model manifests, routes and terms must be confirmed per selection.",
        commercial_cleared=False,
        notes="Live provider/model catalogue checks are performed for configured selections. Per-model VRAM requirements are not inferred from names; optional resource profiles may be added when measured or documented. Explicit non-commercial R&D opt-in is required until every selected model is commercially cleared.",
    ),
    "semantic_siglip2": WorkloadProfile(
        workload_id="semantic_siglip2",
        display_name="SigLIP 2 Local Visual Asset Classification",
        classification="LOCAL_SEMANTIC_IMAGE_INFERENCE",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=4096,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=False,
        code_license="Studio-owned classifier; Transformers/PyTorch and image dependencies retain their respective OSS notices",
        model_license="Apache-2.0 as declared by google/siglip2-base-patch16-224 model card",
        commercial_cleared=True,
        notes="No unverified VRAM minimum is asserted. CPU fallback is allowed; execution is serialized through the shared gpu_guard. Model card license declaration does not replace dependency notices or asset-license review.",
    ),
    "semantic_clap": WorkloadProfile(
        workload_id="semantic_clap",
        display_name="LAION CLAP Local Audio Asset Classification",
        classification="LOCAL_SEMANTIC_AUDIO_INFERENCE",
        min_vram_mb=0,
        recommended_vram_mb=0,
        min_free_ram_mb=3072,
        supports_lowvram=True,
        supports_cpu_offload=True,
        supports_tiling=False,
        uses_comfyui=False,
        sequential_only=True,
        requires_unity_stopped=False,
        code_license="Studio-owned classifier; Transformers/PyTorch/librosa dependencies retain their respective OSS notices",
        model_license="Apache-2.0 as declared by laion/clap-htsat-unfused model card",
        commercial_cleared=True,
        notes="No unverified VRAM minimum is asserted. CPU fallback is allowed; execution is serialized through the shared gpu_guard. Model card license declaration does not replace dependency notices or asset-license review.",
    ),
}


def sample_live_resources() -> dict[str, Any]:
    """Read live resources and treat a verified inherited/current-process lock as available to this job."""
    vram_total, vram_used, vram_free, gpu_name = 0, 0, 0, "UNKNOWN"
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 4:
                gpu_name = parts[0]
                vram_total, vram_used, vram_free = int(parts[1]), int(parts[2]), int(parts[3])
    except Exception:
        pass

    ram_total_mb, ram_free_mb = 0, 0
    try:
        class _MEMSTAT(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        ms = _MEMSTAT()
        ms.dwLength = ctypes.sizeof(_MEMSTAT)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            ram_total_mb = int(ms.ullTotalPhys // (1024 * 1024))
            ram_free_mb = int(ms.ullAvailPhys // (1024 * 1024))
    except Exception:
        pass

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "gpu_name": gpu_name,
        "vram_total_mb": vram_total,
        "vram_used_mb": vram_used,
        "vram_free_mb": vram_free,
        "ram_total_mb": ram_total_mb,
        "ram_free_mb": ram_free_mb,
        "gpu_lock_held": (
            gpu_guard.GPU_LOCK.exists()
            and not gpu_guard.is_lock_owned_by_current_process(gpu_guard.GPU_LOCK)
        ),
        "unity_port_open": gpu_guard.port_open(gpu_guard.UNITY_PORT),
    }


def preflight_check(
    workload_id: str,
    *,
    resources: dict[str, Any] | None = None,
    allow_non_commercial: bool = False,
) -> dict[str, Any]:
    """Evaluate dynamic VRAM/RAM/lock/license readiness without modifying running apps."""
    if workload_id not in BACKBONE_PROFILES:
        return {"ok": False, "state": "UNKNOWN_WORKLOAD", "workload_id": workload_id}

    prof = BACKBONE_PROFILES[workload_id]
    res = resources if resources is not None else sample_live_resources()

    if prof.external_server_only:
        return {
            "ok": False,
            "state": "EXTERNAL_SERVER_ONLY",
            "reason": f"{prof.display_name} requires >={prof.min_vram_mb} MiB VRAM; exceeds RTX 5060 8GB local hardware.",
            "profile": asdict(prof),
            "resources": res,
        }

    if not prof.commercial_cleared and not allow_non_commercial:
        return {
            "ok": False,
            "state": "LICENSE_REVIEW_REQUIRED",
            "reason": f"Commercial clearance required for {prof.model_license}. Pass allow_non_commercial=True only for non-commercial R&D.",
            "profile": asdict(prof),
            "resources": res,
        }

    if prof.sequential_only and res.get("gpu_lock_held"):
        return {
            "ok": False,
            "state": "BLOCKED_GPU_LOCK_HELD",
            "reason": "Shared Assets/_Pipeline/gpu.lock is currently held by another GPU job.",
            "profile": asdict(prof),
            "resources": res,
        }

    if prof.requires_unity_stopped and res.get("unity_port_open"):
        return {
            "ok": False,
            "state": "WAITING_FOR_USER_APPROVAL_TO_CLOSE_APPS",
            "reason": f"Unity Editor is open on port {gpu_guard.UNITY_PORT}. Ask user before closing.",
            "profile": asdict(prof),
            "resources": res,
        }

    free_vram = int(res.get("vram_free_mb", 0))
    free_ram = int(res.get("ram_free_mb", 0))

    if free_ram < prof.min_free_ram_mb:
        return {
            "ok": False,
            "state": "BLOCKED_INSUFFICIENT_RAM",
            "reason": f"Free RAM {free_ram} MiB < required {prof.min_free_ram_mb} MiB.",
            "profile": asdict(prof),
            "resources": res,
        }

    if prof.min_vram_mb > 0 and free_vram < prof.min_vram_mb:
        return {
            "ok": False,
            "state": "BLOCKED_INSUFFICIENT_VRAM",
            "reason": f"Free VRAM {free_vram} MiB < minimum {prof.min_vram_mb} MiB (RAM offload does not guarantee execution).",
            "profile": asdict(prof),
            "resources": res,
        }

    if prof.min_vram_mb > 0 and free_vram < prof.recommended_vram_mb:
        state = "READY_WITH_LOWVRAM_OFFLOAD" if (prof.supports_lowvram or prof.supports_cpu_offload) else "READY"
    else:
        state = "READY"

    return {
        "ok": True,
        "state": state,
        "reason": "Dynamic VRAM, RAM, lock, and license preflight passed.",
        "profile": asdict(prof),
        "resources": res,
    }


def _append_telemetry(record: dict[str, Any], log_path: Path = TELEMETRY_LOG) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _append_telemetry_best_effort(record: dict[str, Any], log_path: Path) -> str | None:
    """Append telemetry without changing the workload/preflight outcome.

    Returns a diagnostic warning when persistence fails; callers surface it
    without turning a completed job or blocked preflight into a false failure.
    """
    try:
        _append_telemetry(record, log_path)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def run_orchestrated_job(
    workload_id: str,
    fn: Callable[..., Any],
    *,
    result_is_success: Callable[[Any], bool] | None = None,
    allow_non_commercial: bool = False,
    telemetry_path: Path = TELEMETRY_LOG,
    manage_gpu_guard: bool = True,
    pass_gpu_info: bool = False,
    execution_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a workload with preflight and telemetry, optionally passing its guard context.

    Set manage_gpu_guard=False only when fn acquires the same shared gpu_guard itself.
    Set pass_gpu_info=True only when manage_gpu_guard=True and fn accepts the guard info
    as its first argument, allowing child PID registration in this exact guard scope.
    result_is_success can classify structured partial outcomes without discarding them.
    execution_context is a JSON-serializable snapshot of selected providers/models and
    per-model execution policy; it is written into blocked, failed and completed telemetry.
    """
    if execution_context is not None:
        if not isinstance(execution_context, dict):
            raise TypeError("execution_context must be a dictionary")
        try:
            # Snapshot now so later caller mutation cannot rewrite the audit record.
            execution_context = json.loads(json.dumps(execution_context, ensure_ascii=False))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"execution_context must be JSON-serializable: {exc}") from exc
    pre = preflight_check(workload_id, allow_non_commercial=allow_non_commercial)
    if not pre["ok"]:
        blocked_record = {
            "event": "preflight_blocked",
            "workload_id": workload_id,
            "state": pre["state"],
            "reason": pre.get("reason"),
            "execution_context": execution_context,
        }
        telemetry_warning = _append_telemetry_best_effort(blocked_record, telemetry_path)
        result = dict(pre)
        if telemetry_warning:
            result["telemetry_warning"] = telemetry_warning
            result["telemetry_write_error"] = telemetry_warning
        return result

    prof = BACKBONE_PROFILES[workload_id]
    t0 = time.time()
    pre_res = pre["resources"]

    try:
        guard = (
            gpu_guard.gpu_job(
                owner=f"orchestrator:{workload_id}",
                uses_comfyui=prof.uses_comfyui,
                require_unity_stopped=prof.requires_unity_stopped,
            )
            if manage_gpu_guard
            else nullcontext()
        )
        if pass_gpu_info and not manage_gpu_guard:
            raise ValueError("pass_gpu_info requires manage_gpu_guard=True")
        with guard as gpu_info:
            result = fn(gpu_info) if pass_gpu_info else fn()
        succeeded = (
            bool(result_is_success(result))
            if result_is_success is not None
            else True
        )
    except Exception as exc:
        elapsed = round(time.time() - t0, 3)
        try:
            post_res = sample_live_resources()
        except Exception:
            post_res = {}
        record = {
            "event": "job_failed",
            "workload_id": workload_id,
            "state": pre["state"],
            "elapsed_sec": elapsed,
            "error_type": type(exc).__name__,
            "error": str(exc)[:1000],
            "vram_free_before_mb": pre_res.get("vram_free_mb"),
            "vram_free_after_mb": post_res.get("vram_free_mb"),
            "ram_free_before_mb": pre_res.get("ram_free_mb"),
            "ram_free_after_mb": post_res.get("ram_free_mb"),
            "execution_context": execution_context,
        }
        # Preserve the original workload/guard exception if telemetry itself is unavailable.
        _append_telemetry_best_effort(record, telemetry_path)
        raise

    # A failed post-run snapshot or telemetry write must not turn a successful side effect
    # into an apparent workload failure that the caller may retry.
    try:
        post_res = sample_live_resources()
    except Exception:
        post_res = {}
    elapsed = round(time.time() - t0, 3)
    record = {
        "event": "job_completed" if succeeded else "job_partial",
        "workload_id": workload_id,
        "state": pre["state"],
        "result_status": (
            str(result.get("status"))
            if isinstance(result, dict) and result.get("status") is not None
            else None
        ),
        "elapsed_sec": elapsed,
        "vram_free_before_mb": pre_res.get("vram_free_mb"),
        "vram_free_after_mb": post_res.get("vram_free_mb"),
        "ram_free_before_mb": pre_res.get("ram_free_mb"),
        "ram_free_after_mb": post_res.get("ram_free_mb"),
        "execution_context": execution_context,
    }
    telemetry_warning = _append_telemetry_best_effort(record, telemetry_path)
    if telemetry_warning:
        record["telemetry_write_error"] = telemetry_warning
    outcome = {
        "ok": succeeded,
        "state": pre["state"] if succeeded else "JOB_PARTIAL",
        "result": result,
        "telemetry": record,
        "execution_context": execution_context,
    }
    if telemetry_warning:
        outcome["telemetry_warning"] = telemetry_warning
    return outcome
