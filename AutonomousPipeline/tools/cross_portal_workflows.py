"""Phase 7 Active Cross-Portal Development Workflows (Visual Studio + Unity + Studio Pipeline).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Implements three reusable, capability-routed workflows:
  1. `unity_csharp_compile_diagnose`: MSBuild / .NET SDK bounded C# compilation + structured diagnostics.
  2. `unity_asset_import_verify`: Unity glTFast / StudioAutoPrefabImporter verification separating
     source_exists -> import_completed -> prefab_generated -> prefab_structure_valid -> materials_linked -> game_ready.
  3. `unity_development_validation`: Orchestrated Compile -> Unity Import -> Validation pipeline with
     fail-fast compile gating, bounded transient-infra retries (never retrying deterministic source errors),
     and Stage 5 Visual QA contract attachment (Ollama native /api/chat, deterministic non-override).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools import tool_capability_registry, vision_qa_client  # noqa: E402

WORKFLOW_STATES = (
    "pending",
    "running",
    "completed",
    "failed",
    "deferred",
    "blocked_by_dependency",
    "needs_manual_review",
)

SUPPORTED_PROJECT_EXTS = {".csproj", ".sln", ".slnx"}
SUPPORTED_UNITY_3D_EXTS = {".glb", ".gltf", ".fbx", ".obj"}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

_MSBUILD_DIAG_RE = re.compile(
    r"^(?P<file>.*?)\((?P<line>\d+)(?:,(?P<col>\d+))?\):\s*(?P<sev>error|warning)\s+(?P<code>[A-Za-z0-9]+):\s*(?P<msg>.*)$",
    re.IGNORECASE,
)
_GENERIC_DIAG_RE = re.compile(
    r"^(?:MSBUILD\s*:\s*)?(?P<sev>error|warning)\s+(?P<code>[A-Za-z0-9]+):\s*(?P<msg>.*)$",
    re.IGNORECASE,
)

_HISTORY_LOCK = threading.Lock()
_WORKFLOW_HISTORY: list[dict[str, Any]] = []
_MAX_HISTORY = 50


WORKFLOW_DEFINITIONS: dict[str, dict[str, Any]] = {
    "unity_csharp_compile_diagnose": {
        "workflow_id": "unity_csharp_compile_diagnose",
        "title": "Automated Unity C# Compile & Diagnose (Visual Studio / MSBuild / .NET)",
        "required_capabilities": ["csharp_compilation"],
        "fallback_capabilities": ["dotnet_build_test"],
        "gpu_required": False,
        "modifies_source": False,
    },
    "unity_asset_import_verify": {
        "workflow_id": "unity_asset_import_verify",
        "title": "Unity Asset Import & Prefab Verification (glTFast + StudioAutoPrefabImporter)",
        "required_capabilities": ["unity_glb_import"],
        "fallback_capabilities": [],
        "gpu_required": False,
        "modifies_source": False,
    },
    "unity_development_validation": {
        "workflow_id": "unity_development_validation",
        "title": "Combined Compile -> Unity Import -> Validation Pipeline",
        "required_capabilities": ["csharp_compilation", "unity_glb_import"],
        "fallback_capabilities": ["dotnet_build_test"],
        "gpu_required": False,
        "modifies_source": False,
    },
}


def _record_history(entry: dict[str, Any]) -> None:
    with _HISTORY_LOCK:
        _WORKFLOW_HISTORY.append(entry)
        if len(_WORKFLOW_HISTORY) > _MAX_HISTORY:
            del _WORKFLOW_HISTORY[:-_MAX_HISTORY]


def get_workflow_history(limit: int = 20) -> list[dict[str, Any]]:
    """Return recent cross-portal workflow runs (newest first)."""
    with _HISTORY_LOCK:
        return list(reversed(_WORKFLOW_HISTORY[-max(1, int(limit)):]))


def get_workflows_status(*, probe_live: bool = False) -> dict[str, Any]:
    """Return deterministic availability and readiness of all Phase 7 cross-portal workflows."""
    out: dict[str, Any] = {}
    for wid, spec in WORKFLOW_DEFINITIONS.items():
        resolved: dict[str, Any] = {}
        all_ready = True
        for cap in spec["required_capabilities"]:
            r = tool_capability_registry.resolve_capability(
                cap,
                probe_live=probe_live,
                allow_fallback=bool(spec["fallback_capabilities"]),
                fallback_capabilities=spec["fallback_capabilities"],
            )
            resolved[cap] = r
            if not r.get("ok"):
                all_ready = False
        out[wid] = {
            **spec,
            "workflow_ready": all_ready,
            "readiness_state": "ready" if all_ready else "blocked_by_dependency",
            "capability_resolution": resolved,
        }
    return {
        "workflows": out,
        "recent_runs": get_workflow_history(15),
    }


def parse_msbuild_diagnostics(output_text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Normalize MSBuild / dotnet build stdout+stderr into structured error and warning records."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int, str]] = set()
    for raw_line in (output_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = _MSBUILD_DIAG_RE.match(line)
        if m:
            rec = {
                "file": m.group("file").strip(),
                "line": int(m.group("line")),
                "column": int(m.group("col") or 0),
                "severity": m.group("sev").lower(),
                "code": m.group("code"),
                "message": m.group("msg").strip(),
            }
        else:
            m2 = _GENERIC_DIAG_RE.match(line)
            if not m2:
                continue
            rec = {
                "file": "",
                "line": 0,
                "column": 0,
                "severity": m2.group("sev").lower(),
                "code": m2.group("code"),
                "message": m2.group("msg").strip(),
            }
        key = (rec["severity"], rec["code"], rec["line"], rec["message"][:80])
        if key in seen:
            continue
        seen.add(key)
        if rec["severity"] == "error":
            errors.append(rec)
        else:
            warnings.append(rec)
    return errors, warnings


def _find_build_command(
    project_path: Path,
    *,
    selected_tool_id: str,
    staging_dir: Path,
) -> tuple[list[str], str] | None:
    """Construct bounded build command with isolated staging output paths."""
    msbuild_exe = tool_capability_registry.VS2026_ROOT / "MSBuild" / "Current" / "Bin" / "MSBuild.exe"
    dotnet_exe = shutil.which("dotnet")

    if selected_tool_id == "dotnet_sdk" and dotnet_exe:
        cmd = [
            dotnet_exe,
            "build",
            str(project_path),
            "--nologo",
            "-v",
            "minimal",
            f"-p:BaseIntermediateOutputPath={staging_dir / 'obj'}{Path('/').anchor if False else ''}/",
            f"-p:OutputPath={staging_dir / 'bin'}/",
        ]
        return cmd, dotnet_exe

    if selected_tool_id == "vs2026_msbuild" and msbuild_exe.is_file():
        cmd = [
            str(msbuild_exe),
            str(project_path),
            "-nologo",
            "-v:minimal",
            "-m:2",
            "-restore",
            f"-p:BaseIntermediateOutputPath={staging_dir / 'obj'}\\",
            f"-p:OutputPath={staging_dir / 'bin'}\\",
        ]
        return cmd, str(msbuild_exe)

    if dotnet_exe:
        cmd = [
            dotnet_exe,
            "build",
            str(project_path),
            "--nologo",
            "-v",
            "minimal",
            f"-p:BaseIntermediateOutputPath={staging_dir / 'obj'}/",
            f"-p:OutputPath={staging_dir / 'bin'}/",
        ]
        return cmd, dotnet_exe
    return None


def run_unity_csharp_compile_diagnose(
    project_path: Path | str,
    *,
    staging_output_dir: Path | str | None = None,
    timeout_sec: float = 120.0,
    prefer_tool: str | None = None,
    runner_fn: Callable[[list[str], float], tuple[int, str, str]] | None = None,
    capability_resolver: Callable[..., dict[str, Any]] | None = None,
    record_run: bool = True,
) -> dict[str, Any]:
    """Workflow A: Compile a C#/.csproj/.sln/.slnx target safely and return structured diagnostics."""
    run_id = f"wfa-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    t0 = time.time()
    target = Path(project_path)

    def _finish(payload: dict[str, Any]) -> dict[str, Any]:
        payload["run_id"] = run_id
        payload["workflow_id"] = "unity_csharp_compile_diagnose"
        payload["target_project"] = str(target)
        payload["duration_sec"] = round(time.time() - t0, 3)
        payload["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if record_run:
            _record_history({
                "run_id": run_id,
                "workflow_id": payload["workflow_id"],
                "target": str(target),
                "status": payload["status"],
                "tool_selected": payload.get("tool_selected"),
                "duration_sec": payload["duration_sec"],
                "timestamp": payload["timestamp"],
            })
        return payload

    if not target.is_file() or target.suffix.lower() not in SUPPORTED_PROJECT_EXTS:
        return _finish({
            "ok": False,
            "status": "failed",
            "failure_kind": "invalid_target",
            "invocation_status": "not_invoked",
            "tool_selected": None,
            "tool_version": None,
            "exit_code": None,
            "build_succeeded": False,
            "errors": [{"code": "INVALID_TARGET", "severity": "error", "message": f"Target missing or unsupported: {target}"}],
            "warnings": [],
            "validation_status": "FAIL",
            "fallback_used": False,
            "fallback_reason": None,
        })

    resolver = capability_resolver or tool_capability_registry.resolve_capability
    primary_cap = "dotnet_build_test" if prefer_tool == "dotnet_sdk" else "csharp_compilation"
    fb_caps = ["csharp_compilation"] if primary_cap == "dotnet_build_test" else ["dotnet_build_test"]
    cap_res = resolver(primary_cap, probe_live=False, allow_fallback=True, fallback_capabilities=fb_caps)

    if not cap_res.get("ok") or not cap_res.get("selected_tool_id"):
        return _finish({
            "ok": False,
            "status": "blocked_by_dependency",
            "failure_kind": "infrastructure_failure",
            "invocation_status": "not_invoked",
            "tool_selected": None,
            "tool_version": None,
            "exit_code": None,
            "build_succeeded": False,
            "errors": [{"code": "MISSING_BUILD_TOOL", "severity": "error", "message": cap_res.get("blocked_reason", "MSBuild and .NET SDK unavailable")}],
            "warnings": [],
            "validation_status": "BLOCKED",
            "fallback_used": False,
            "fallback_reason": cap_res.get("blocked_reason"),
        })

    selected_tool = str(cap_res["selected_tool_id"])
    temp_ctx = None
    if staging_output_dir is not None:
        stage_dir = Path(staging_output_dir)
        stage_dir.mkdir(parents=True, exist_ok=True)
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="phase7_compile_")
        stage_dir = Path(temp_ctx.name)

    try:
        built_cmd = _find_build_command(target, selected_tool_id=selected_tool, staging_dir=stage_dir)
        if built_cmd is None:
            return _finish({
                "ok": False,
                "status": "blocked_by_dependency",
                "failure_kind": "infrastructure_failure",
                "invocation_status": "not_invoked",
                "tool_selected": selected_tool,
                "tool_version": None,
                "exit_code": None,
                "build_succeeded": False,
                "errors": [{"code": "EXECUTABLE_NOT_FOUND", "severity": "error", "message": f"Executable not found for {selected_tool}"}],
                "warnings": [],
                "validation_status": "BLOCKED",
                "fallback_used": bool(cap_res.get("fallback_used")),
                "fallback_reason": cap_res.get("fallback_reason"),
            })

        cmd, exe_path = built_cmd
        try:
            if runner_fn is not None:
                rc, stdout, stderr = runner_fn(cmd, timeout_sec)
            else:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_sec,
                    creationflags=_NO_WINDOW,
                )
                rc, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            return _finish({
                "ok": False,
                "status": "failed",
                "failure_kind": "infrastructure_failure",
                "invocation_status": "timeout",
                "tool_selected": selected_tool,
                "tool_version": exe_path,
                "exit_code": None,
                "build_succeeded": False,
                "errors": [{"code": "BUILD_TIMEOUT", "severity": "error", "message": f"Build timed out after {timeout_sec}s"}],
                "warnings": [],
                "validation_status": "ERROR",
                "fallback_used": bool(cap_res.get("fallback_used")),
                "fallback_reason": cap_res.get("fallback_reason"),
            })
        except OSError as exc:
            return _finish({
                "ok": False,
                "status": "blocked_by_dependency",
                "failure_kind": "infrastructure_failure",
                "invocation_status": "launch_failed",
                "tool_selected": selected_tool,
                "tool_version": exe_path,
                "exit_code": None,
                "build_succeeded": False,
                "errors": [{"code": "TOOL_LAUNCH_ERROR", "severity": "error", "message": str(exc)}],
                "warnings": [],
                "validation_status": "ERROR",
                "fallback_used": bool(cap_res.get("fallback_used")),
                "fallback_reason": cap_res.get("fallback_reason"),
            })

        combined = f"{stdout}\n{stderr}"
        errors, warnings = parse_msbuild_diagnostics(combined)
        build_ok = rc == 0 and len(errors) == 0

        # Distinguish missing SDK / restore infrastructure errors from C# source-code errors
        infra_codes = {"MSB4236", "NETSDK1045", "NETSDK1004", "MSB3644"}
        is_infra_err = (not build_ok) and (
            any(e["code"] in infra_codes for e in errors)
            or ("was not found" in combined.lower() and "sdk" in combined.lower())
        )
        failure_kind = None if build_ok else ("infrastructure_failure" if is_infra_err else "source_code_error")
        if not build_ok and not errors:
            errors.append({"code": f"EXIT_{rc}", "severity": "error", "message": (stderr or stdout or "Build failed").strip()[-300:]})

        return _finish({
            "ok": build_ok,
            "status": "completed" if build_ok else ("blocked_by_dependency" if is_infra_err else "failed"),
            "failure_kind": failure_kind,
            "invocation_status": "invoked",
            "tool_selected": selected_tool,
            "tool_version": exe_path,
            "exit_code": rc,
            "build_succeeded": build_ok,
            "errors": errors,
            "warnings": warnings,
            "validation_status": "PASS" if build_ok else "FAIL",
            "fallback_used": bool(cap_res.get("fallback_used")),
            "fallback_reason": cap_res.get("fallback_reason"),
            "output_tail": combined.strip().splitlines()[-8:],
        })
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def inspect_unity_prefab_yaml(prefab_path: Path) -> dict[str, Any]:
    """Deterministically inspect a Unity YAML .prefab file for GameObject, Transform, Mesh/Renderer, and Materials."""
    if not prefab_path.is_file():
        return {"exists": False, "structure_valid": False, "materials_linked": False, "components": [], "missing_materials": True, "warnings": ["Prefab file not found"]}
    text = prefab_path.read_text(encoding="utf-8", errors="replace")
    if "%YAML" not in text[:128] and "!u!" not in text[:256]:
        return {"exists": True, "structure_valid": False, "materials_linked": False, "components": [], "missing_materials": True, "warnings": ["Not a valid Unity YAML prefab"]}

    has_go_or_inst = ("GameObject:" in text) or ("PrefabInstance:" in text)
    has_transform = ("Transform:" in text) or ("PrefabInstance:" in text)
    components = [c for c in ("GameObject", "Transform", "MeshFilter", "MeshRenderer", "SkinnedMeshRenderer", "PrefabInstance", "Animator") if f"{c}:" in text]

    # Check material references (m_Materials with non-empty guid or fileID != 0, or PrefabInstance referencing model)
    has_mat_block = "m_Materials:" in text
    has_missing_mat = bool(re.search(r"m_Materials:\s*\n\s*-\s*\{fileID:\s*0\}", text))
    has_valid_mat_guid = bool(re.search(r"m_Materials:[\s\S]{0,400}guid:\s*[0-9a-fA-F]{32}", text))
    is_prefab_instance = "PrefabInstance:" in text and bool(re.search(r"m_SourcePrefab:\s*\{fileID:.*guid:\s*[0-9a-fA-F]{32}", text))

    materials_linked = (has_valid_mat_guid and not has_missing_mat) or (is_prefab_instance and not has_missing_mat)
    warnings: list[str] = []
    if has_missing_mat:
        warnings.append("Prefab contains null/missing material reference ({fileID: 0})")
    elif not materials_linked and has_mat_block:
        warnings.append("Prefab m_Materials block has no linked material GUID")

    return {
        "exists": True,
        "structure_valid": bool(has_go_or_inst and has_transform),
        "materials_linked": bool(materials_linked),
        "components": components,
        "missing_materials": not materials_linked,
        "warnings": warnings,
    }


def attach_visual_qa_result(
    workflow_result: dict[str, Any],
    visual_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    """Stage 5 Visual QA contract attachment: validates 9-key schema and enforces deterministic non-override."""
    if visual_payload is None:
        workflow_result["visual_qa"] = {
            "attached": False,
            "invocation_path": "ollama_native_api_chat (think=False, format='json')",
            "status": "not_run",
            "requires_human_review": False,
        }
        return workflow_result

    raw_struct = visual_payload.get("structured") if isinstance(visual_payload.get("structured"), dict) else visual_payload
    ok, norm, errs = vision_qa_client.validate_visual_qa_response(raw_struct)
    if not ok:
        workflow_result["visual_qa"] = {
            "attached": True,
            "invocation_path": "ollama_native_api_chat (think=False, format='json')",
            "status": "NEEDS_REVIEW",
            "requires_human_review": True,
            "schema_errors": errs,
        }
        if workflow_result.get("status") == "completed":
            workflow_result["status"] = "needs_manual_review"
            workflow_result["ok"] = False
            if "stages" in workflow_result:
                workflow_result["stages"]["game_ready"] = False
        return workflow_result

    workflow_result["visual_qa"] = {
        "attached": True,
        "invocation_path": "ollama_native_api_chat (think=False, format='json')",
        "status": norm["visual_status"],
        "confidence": norm["confidence"],
        "requires_human_review": norm["requires_human_review"],
        "structured": norm,
    }
    # Deterministic non-override: if deterministic checks already failed, visual PASS CANNOT flip it to ready!
    if workflow_result.get("status") == "completed":
        if norm["visual_status"] == "FAIL":
            workflow_result["status"] = "failed"
            workflow_result["ok"] = False
            if "stages" in workflow_result:
                workflow_result["stages"]["game_ready"] = False
        elif norm["requires_human_review"] or norm["visual_status"] == "NEEDS_REVIEW":
            workflow_result["status"] = "needs_manual_review"
            workflow_result["ok"] = False
            if "stages" in workflow_result:
                workflow_result["stages"]["game_ready"] = False
    return workflow_result


def run_unity_asset_import_verify(
    source_path: Path | str,
    *,
    unity_project_root: Path | str = tool_capability_registry.UNITY_PROJECT_ROOT,
    prefab_name: str | None = None,
    probe_live: bool = True,
    import_fn: Callable[[Path, Path], dict[str, Any]] | None = None,
    vision_attachment: dict[str, Any] | None = None,
    capability_resolver: Callable[..., dict[str, Any]] | None = None,
    record_run: bool = True,
) -> dict[str, Any]:
    """Workflow B: Verify source -> Unity import -> Prefab generation -> YAML structure -> Materials -> Game readiness."""
    run_id = f"wfb-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    t0 = time.time()
    src = Path(source_path)
    u_root = Path(unity_project_root)

    stages = {
        "source_exists": src.is_file(),
        "import_completed": False,
        "prefab_generated": False,
        "prefab_structure_valid": False,
        "materials_linked": False,
        "game_ready": False,
    }

    def _finish(payload: dict[str, Any]) -> dict[str, Any]:
        payload["run_id"] = run_id
        payload["workflow_id"] = "unity_asset_import_verify"
        payload["source_path"] = str(src)
        payload["stages"] = stages
        payload["duration_sec"] = round(time.time() - t0, 3)
        payload["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
        attach_visual_qa_result(payload, vision_attachment)
        if record_run:
            _record_history({
                "run_id": run_id,
                "workflow_id": payload["workflow_id"],
                "target": str(src),
                "status": payload["status"],
                "tool_selected": payload.get("tool_selected"),
                "duration_sec": payload["duration_sec"],
                "timestamp": payload["timestamp"],
            })
        return payload

    if not stages["source_exists"]:
        return _finish({"ok": False, "status": "failed", "tool_selected": None, "error": "SOURCE_FILE_MISSING", "warnings": []})

    if src.suffix.lower() not in SUPPORTED_UNITY_3D_EXTS:
        return _finish({"ok": False, "status": "deferred", "defer_reason": "unsupported_format", "tool_selected": None, "error": f"UNSUPPORTED_FORMAT:{src.suffix.lower()}", "warnings": []})

    resolver = capability_resolver or tool_capability_registry.resolve_capability
    cap_res = resolver("unity_glb_import", probe_live=False, allow_fallback=False)
    if not cap_res.get("ok"):
        return _finish({"ok": False, "status": "blocked_by_dependency", "tool_selected": None, "error": cap_res.get("blocked_reason", "UNITY_IMPORT_UNAVAILABLE"), "warnings": []})

    tool_selected = str(cap_res["selected_tool_id"])
    if import_fn is None:
        unity_state = tool_capability_registry.discover_unity_portal(probe_live=probe_live)
        if probe_live and not unity_state.get("editor_port_7800_up"):
            return _finish({"ok": False, "status": "blocked_by_dependency", "tool_selected": tool_selected, "error": "UNITY_EDITOR_7800_NOT_CONNECTED", "warnings": []})
        # Non-destructive check of an already-imported prefab if present in StudioPrefabs (never overwrites!)
        pname = prefab_name or src.stem
        expected_prefab = u_root / "Assets" / "StudioPrefabs" / f"{pname}.prefab"
        stages["import_completed"] = expected_prefab.is_file()
        imp_res = {"ok": expected_prefab.is_file(), "prefab_path": str(expected_prefab)}
    else:
        try:
            imp_res = import_fn(src, u_root) or {}
            stages["import_completed"] = bool(imp_res.get("ok"))
        except Exception as exc:
            return _finish({"ok": False, "status": "failed", "tool_selected": tool_selected, "error": f"IMPORT_EXCEPTION:{exc}", "warnings": []})

    if not stages["import_completed"]:
        return _finish({"ok": False, "status": "failed", "tool_selected": tool_selected, "error": str(imp_res.get("error") or "UNITY_IMPORT_FAILED"), "warnings": list(imp_res.get("warnings") or [])})

    prefab_path = Path(str(imp_res.get("prefab_path") or (u_root / "Assets" / "StudioPrefabs" / f"{prefab_name or src.stem}.prefab")))
    prefab_info = inspect_unity_prefab_yaml(prefab_path)
    stages["prefab_generated"] = prefab_info["exists"]
    stages["prefab_structure_valid"] = prefab_info["structure_valid"]
    stages["materials_linked"] = prefab_info["materials_linked"]

    warnings = list(imp_res.get("warnings") or []) + list(prefab_info.get("warnings") or [])
    if not stages["prefab_generated"]:
        return _finish({"ok": False, "status": "failed", "tool_selected": tool_selected, "prefab_path": str(prefab_path), "prefab_inspection": prefab_info, "error": "PREFAB_NOT_GENERATED", "warnings": warnings})
    if not stages["prefab_structure_valid"]:
        return _finish({"ok": False, "status": "failed", "tool_selected": tool_selected, "prefab_path": str(prefab_path), "prefab_inspection": prefab_info, "error": "PREFAB_STRUCTURE_INVALID", "warnings": warnings})
    if not stages["materials_linked"]:
        return _finish({"ok": False, "status": "needs_manual_review", "tool_selected": tool_selected, "prefab_path": str(prefab_path), "prefab_inspection": prefab_info, "error": "MISSING_MATERIAL_REFERENCES", "warnings": warnings})

    stages["game_ready"] = True
    return _finish({"ok": True, "status": "completed", "tool_selected": tool_selected, "prefab_path": str(prefab_path), "prefab_inspection": prefab_info, "error": None, "warnings": warnings})


def run_unity_development_validation(
    project_path: Path | str,
    asset_source_path: Path | str,
    *,
    staging_output_dir: Path | str | None = None,
    max_infra_retries: int = 1,
    compile_runner_fn: Callable[[list[str], float], tuple[int, str, str]] | None = None,
    unity_import_fn: Callable[[Path, Path], dict[str, Any]] | None = None,
    vision_attachment: dict[str, Any] | None = None,
    capability_resolver: Callable[..., dict[str, Any]] | None = None,
    probe_live: bool = False,
) -> dict[str, Any]:
    """Workflow C: Orchestrate Compile -> Unity Import -> Validation with fail-fast gating & bounded infra retries."""
    run_id = f"wfc-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    t0 = time.time()

    # Stage 1: Compile (retry ONLY on transient infrastructure_failure, NEVER on deterministic source_code_error!)
    compile_attempts = 0
    compile_res: dict[str, Any] = {}
    for attempt in range(max(1, int(max_infra_retries) + 1)):
        compile_attempts = attempt + 1
        compile_res = run_unity_csharp_compile_diagnose(
            project_path,
            staging_output_dir=staging_output_dir,
            runner_fn=compile_runner_fn,
            capability_resolver=capability_resolver,
            record_run=False,
        )
        if compile_res["ok"] or compile_res.get("failure_kind") != "infrastructure_failure":
            break

    if not compile_res.get("ok"):
        final_status = compile_res.get("status") or "failed"
        out = {
            "ok": False,
            "run_id": run_id,
            "workflow_id": "unity_development_validation",
            "status": final_status,
            "compile_attempts": compile_attempts,
            "compile_stage": compile_res,
            "unity_stage": {
                "status": "skipped_due_to_compile_failure",
                "executed": False,
                "reason": "Compilation failed; dependent Unity stage blocked.",
            },
            "duration_sec": round(time.time() - t0, 3),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        _record_history({"run_id": run_id, "workflow_id": out["workflow_id"], "target": f"{project_path} + {asset_source_path}", "status": final_status, "tool_selected": compile_res.get("tool_selected"), "duration_sec": out["duration_sec"], "timestamp": out["timestamp"]})
        return out

    # Stage 2: Unity Import & Prefab Verification (preserves successful compile diagnostics even if Unity fails/defers)
    unity_res = run_unity_asset_import_verify(
        asset_source_path,
        probe_live=probe_live,
        import_fn=unity_import_fn,
        vision_attachment=vision_attachment,
        capability_resolver=capability_resolver,
        record_run=False,
    )
    final_status = unity_res["status"]
    out = {
        "ok": final_status == "completed",
        "run_id": run_id,
        "workflow_id": "unity_development_validation",
        "status": final_status,
        "compile_attempts": compile_attempts,
        "compile_stage": compile_res,
        "unity_stage": unity_res,
        "duration_sec": round(time.time() - t0, 3),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _record_history({"run_id": run_id, "workflow_id": out["workflow_id"], "target": f"{project_path} + {asset_source_path}", "status": final_status, "tool_selected": f"{compile_res.get('tool_selected')}+{unity_res.get('tool_selected')}", "duration_sec": out["duration_sec"], "timestamp": out["timestamp"]})
    return out
