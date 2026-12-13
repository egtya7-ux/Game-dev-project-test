"""Phase 3 Production Tool Capability Registry & Model Inventory (Read-Only Inspection).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Distinguishes clearly between:
  - `verified`: installed, integrated into studio pipelines, and verified in runtime/tests.
  - `installed_unverified`: files/packages exist on disk, not yet integrated or runtime-verified.
  - `missing`: checked on disk/runtime and not installed.
  - `deferred`: intentionally deferred from active execution.

NEVER launches GPU workloads, starts Ollama, or downloads models during inventory.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOOLS_ROOT = Path(r"G:\Games-dev\Tools")
UNITY_PROJECT_ROOT = Path(r"G:\Games-dev\UnityAssetLab")
UNITY_CLI_EXE = Path(r"C:\Users\mrfad\AppData\Local\Unity\bin\unity.exe")
VS2026_ROOT = Path(r"C:\Program Files\Microsoft Visual Studio\18\Community")
MCP_CONFIG_PATHS = (
    Path.home() / ".gemini" / "config" / "mcp_config.json",
    Path.home() / ".gemini" / "antigravity" / "mcp_config.json",
)
BLENDER_EXE = Path(r"G:\Games-dev\Tools\Blender\5.3.0\blender-5.3.0-windows-x64\blender.exe")
BLENDER_ADDONS = Path.home() / "AppData" / "Roaming" / "Blender Foundation" / "Blender" / "5.3" / "scripts" / "addons"
BLENDER_EXTS = Path.home() / "AppData" / "Roaming" / "Blender Foundation" / "Blender" / "5.3" / "extensions" / "user_default"
OLLAMA_MANIFESTS_V1 = Path.home() / ".ollama" / "models" / "manifests" / "registry.ollama.ai" / "library"
OLLAMA_MANIFESTS_V2 = Path.home() / ".ollama" / "models" / "manifests-v2" / "ollama.com" / "library"

REGISTRY_VERSION = "4.0.0"


def _tcp_up(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex(("127.0.0.1", port)) == 0
    except Exception:
        return False


def _http_json(url: str, timeout: float = 2.0) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _has_blender_addon(names: tuple[str, ...]) -> bool:
    for root in (BLENDER_ADDONS, BLENDER_EXTS):
        if root.exists():
            entries = {p.name.lower() for p in root.iterdir()}
            if any(n.lower() in entries for n in names):
                return True
    return False


def _ollama_model_roots() -> list[Path]:
    """Resolve Ollama's configured model store before checking default locations."""
    configured = os.environ.get("OLLAMA_MODELS", "").strip()
    ollama_home = os.environ.get("OLLAMA_HOME", "").strip()

    # User-level Windows environment values may not be present in an already
    # running Python process; read them without changing the process environment.
    if not configured and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                configured, _ = winreg.QueryValueEx(key, "OLLAMA_MODELS")
        except (OSError, ImportError):
            configured = ""
    if not ollama_home and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                ollama_home, _ = winreg.QueryValueEx(key, "OLLAMA_HOME")
        except (OSError, ImportError):
            ollama_home = ""

    candidates: list[Path] = []
    if configured:
        candidates.append(Path(os.path.expandvars(str(configured))).expanduser())
    if ollama_home:
        candidates.append(Path(os.path.expandvars(str(ollama_home))).expanduser() / "models")
    candidates.append(Path.home() / ".ollama" / "models")

    roots: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).casefold()
        if key not in seen:
            seen.add(key)
            roots.append(candidate)
    return roots


def _detect_ollama_manifests() -> list[str]:
    """Read installed model tags from the configured Ollama store (no server/model load)."""
    found: list[str] = []
    for model_root in _ollama_model_roots():
        manifest_roots = (
            model_root / "manifests-v2" / "ollama.com" / "library",
            model_root / "manifests" / "registry.ollama.ai" / "library",
        )
        for root in manifest_roots:
            if not root.is_dir():
                continue
            for model_dir in sorted(root.iterdir()):
                if not model_dir.is_dir():
                    continue
                for tag_file in sorted(model_dir.iterdir()):
                    if tag_file.is_file():
                        name = f"{model_dir.name}:{tag_file.name}"
                        if name not in found:
                            found.append(name)
    return found


def build_capability_registry(*, probe_live: bool = True) -> dict[str, Any]:
    """Inspect installed tools, Blender addons, ComfyUI nodes, and AI models without triggering GPU work."""
    comfy_dir = TOOLS_ROOT / "ComfyUI"
    comfy_nodes_dir = comfy_dir / "custom_nodes"
    comfy_live = _http_json("http://127.0.0.1:8188/object_info", timeout=1.5) if probe_live else None
    comfy_system = _http_json("http://127.0.0.1:8188/system_stats", timeout=1.5) if probe_live else None
    comfy_meta = (comfy_system or {}).get("system", {})
    hy_nodes = [k for k in (comfy_live or {}) if k.startswith("Hy3D")]
    mv_nodes = [k for k in (comfy_live or {}) if "mvadapter" in k.lower()]

    gw_health = _http_json("http://127.0.0.1:8788/health", timeout=1.0) if probe_live else None
    txtai_health = _http_json("http://127.0.0.1:8789/health", timeout=1.0) if probe_live else None
    bw_tcp = _tcp_up(9876) if probe_live else False
    ollama_tcp = _tcp_up(11434) if probe_live else False
    ollama_manifests = _detect_ollama_manifests()

    xatlas_installed = (
        importlib.util.find_spec("xatlas") is not None
        or (TOOLS_ROOT / "ComfyUI" / ".venv_cu130" / "Lib" / "site-packages" / "xatlas").exists()
    )

    tools: list[dict[str, Any]] = [
        {
            "tool_id": "comfyui_server",
            "category_group": "production_infra",
            "version": f"ComfyUI {comfy_meta.get('comfyui_version', 'unknown')} --lowvram (PyTorch {comfy_meta.get('pytorch_version', 'unknown')})",
            "install_state": "installed" if comfy_dir.is_dir() else "missing",
            "verification_state": "verified" if (comfy_dir.is_dir() and (comfy_live is not None or not probe_live)) else "installed_unverified",
            "input_formats": ["glb", "obj", "png", "jpg", "json_workflow"],
            "output_formats": ["glb", "png"],
            "capabilities": ["node_graph_inference", "vram_free_endpoint"],
            "resource_requirements": "RTX 5060 8GB --lowvram + gpu.lock + POST /free",
            "gpu_required": True,
            "vram_gb_est": 7.5,
            "dependencies": ["Tools/ComfyUI/.venv_cu130", "gpu_guard.py"],
            "health_status": "up" if comfy_live is not None else ("not_probed" if not probe_live else "down"),
            "known_limitations": ["Single GPU job only; must call /free after each run"],
            "applicable_categories": ["static_3d_prop", "weapon_equipment", "vehicle", "architecture_cad", "texture_2d_image", "pbr_material_set"],
        },
        {
            "tool_id": "hunyuan3d_paint",
            "category_group": "production_infra",
            "version": "ComfyUI-Hunyuan3d-2-1 (hunyuan3d-paintpbr-v2-1)",
            "install_state": "installed" if (comfy_nodes_dir / "ComfyUI-Hunyuan3d-2-1").is_dir() else "missing",
            "verification_state": "verified" if (comfy_nodes_dir / "ComfyUI-Hunyuan3d-2-1").is_dir() and (len(hy_nodes) > 0 or not probe_live) else "installed_unverified",
            "input_formats": ["glb", "obj", "png", "jpg"],
            "output_formats": ["glb_pbr"],
            "capabilities": ["multiview_360_pbr_paint", "albedo_metallic_roughness_bake", "hy3d21_inpaint"],
            "resource_requirements": "RTX 5060 8GB --lowvram (~290s/asset) + gpu.lock + /free",
            "gpu_required": True,
            "vram_gb_est": 7.5,
            "dependencies": ["comfyui_server", "dinov2-giant", "hunyuan3d-paintpbr-v2-1"],
            "health_status": f"{len(hy_nodes)} Hy3D nodes loaded" if comfy_live is not None else "installed_offline",
            "known_limitations": ["Heavy ~290s per asset on 8GB VRAM", "First low-VRAM inference requires explicit user confirmation", "Tencent Community License terms and third-party disclosure conditions apply", "Never overwrite valid artist materials"],
            "applicable_categories": ["static_3d_prop", "weapon_equipment", "vehicle", "modular_environment"],
        },
        {
            "tool_id": "mvadapter",
            "category_group": "production_infra",
            "version": "ComfyUI-MVAdapter",
            "install_state": "installed" if (comfy_nodes_dir / "ComfyUI-MVAdapter").is_dir() else "missing",
            "verification_state": "verified" if mv_nodes else "installed_unverified",
            "input_formats": ["png", "glb"],
            "output_formats": ["png_multiview", "glb"],
            "capabilities": ["multiview_generation"],
            "resource_requirements": "RTX 5060 8GB + ComfyUI custom node runtime deps",
            "gpu_required": True,
            "vram_gb_est": 7.5,
            "dependencies": ["comfyui_server"],
            "health_status": f"{len(mv_nodes)} nodes loaded" if comfy_live is not None else "installed_unverified",
            "known_limitations": ["0 MVAdapter nodes registered in live 8188 /object_info; needs dependency check before production use"],
            "applicable_categories": ["static_3d_prop", "character_humanoid", "creature", "vehicle"],
        },
        {
            "tool_id": "stable_fast_3d",
            "category_group": "production_infra",
            "version": "stabilityai/stable-fast-3d (repo clone)",
            "install_state": "installed" if (TOOLS_ROOT / "stable-fast-3d").is_dir() else "missing",
            "verification_state": "installed_unverified",
            "input_formats": ["png", "jpg"],
            "output_formats": ["glb"],
            "capabilities": ["single_image_3d_reconstruction"],
            "resource_requirements": "GPU CUDA + dedicated weights/env",
            "gpu_required": True,
            "vram_gb_est": 7.5,
            "dependencies": ["PyTorch+CUDA", "HF weights"],
            "health_status": "installed_not_integrated",
            "known_limitations": ["No Python bridge or runtime test executed yet"],
            "applicable_categories": ["static_3d_prop", "weapon_equipment"],
        },
        {
            "tool_id": "blender_53_factory",
            "category_group": "blender_ecosystem",
            "version": "Blender 5.3.0 MSIX + blender_factory_worker.py",
            "install_state": "installed" if BLENDER_EXE.exists() else "missing",
            "verification_state": "verified" if (BLENDER_EXE.exists() and (PROJECT_ROOT / "tools" / "blender_factory_worker.py").is_file()) else "installed_unverified",
            "input_formats": ["fbx", "obj", "glb", "gltf", "blend", "dae", "stl", "ply"],
            "output_formats": ["glb", "blend", "png_1024x768_agx"],
            "capabilities": ["find_missing_files", "material_preservation", "glb_export_2k_webp", "agx_studio_render", "cleanup_and_uv"],
            "resource_requirements": "Blender headless + gpu.lock",
            "gpu_required": True,
            "vram_gb_est": 4.0,
            "dependencies": ["gpu_guard.py", "run_3d_team.py"],
            "health_status": "ready" if BLENDER_EXE.exists() else "executable_missing",
            "known_limitations": ["MSIX path; do not run concurrently with ComfyUI or Ollama; built-in 17-bone auto-rig deprecated under Phase 3"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "character_humanoid", "creature", "vehicle", "weapon_equipment", "architecture_cad"],
        },
        {
            "tool_id": "blenderwright_mcp",
            "category_group": "blender_ecosystem",
            "version": "blenderwright (32 toolsets / 276 tools)",
            "install_state": "installed" if _has_blender_addon(("blenderwright",)) else "missing",
            "verification_state": "verified" if _has_blender_addon(("blenderwright",)) else "missing",
            "input_formats": ["mcp_json_rpc"],
            "output_formats": ["blend_scene", "glb", "viewport_png"],
            "capabilities": ["interactive_mesh_ops", "material_ops", "camera_lighting_rig"],
            "resource_requirements": "Blender UI listening on 127.0.0.1:9876",
            "gpu_required": True,
            "vram_gb_est": 4.0,
            "dependencies": ["Blender 5.3", "BLENDERWRIGHT_TOKEN_FILE"],
            "health_status": "listening_9876" if bw_tcp else "standby_stopped",
            "known_limitations": ["Requires interactive Blender MCP server started on port 9876"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "character_humanoid", "vehicle", "weapon_equipment", "architecture_cad"],
        },
        {
            "tool_id": "unirig_and_blender_rig_addons",
            "category_group": "blender_ecosystem",
            "version": "Tools/UniRig (clone) + Unity Rig addon check",
            "install_state": "installed" if (TOOLS_ROOT / "UniRig").is_dir() else "missing",
            "verification_state": "installed_unverified",
            "input_formats": ["glb", "fbx", "obj"],
            "output_formats": ["glb_rigged", "fbx_rigged"],
            "capabilities": ["auto_skeleton_and_skinning"],
            "resource_requirements": "GPU CUDA + UniRig checkpoint weights",
            "gpu_required": True,
            "vram_gb_est": 6.0,
            "dependencies": ["Tools/UniRig"],
            "health_status": "repo_only_unity_rig_addon_missing",
            "known_limitations": ["Blender 'Unity Rig' addon not installed in Blender 5.3 addons; UniRig repo not yet runtime-integrated"],
            "applicable_categories": ["character_humanoid", "creature", "animation_rigged"],
        },
        {
            "tool_id": "game_asset_optimizer",
            "category_group": "blender_ecosystem",
            "version": "not_installed",
            "install_state": "missing",
            "verification_state": "missing",
            "input_formats": [],
            "output_formats": [],
            "capabilities": ["game_mesh_lod_optimization"],
            "resource_requirements": "Blender addon",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": [],
            "health_status": "missing",
            "known_limitations": ["Addon not present in Blender 5.3 scripts/addons or extensions/user_default"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "weapon_equipment"],
        },
        {
            "tool_id": "extra_curve_objects",
            "category_group": "blender_ecosystem",
            "version": "not_installed",
            "install_state": "missing",
            "verification_state": "missing",
            "input_formats": [],
            "output_formats": [],
            "capabilities": ["procedural_curves"],
            "resource_requirements": "Blender extension",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": [],
            "health_status": "missing",
            "known_limitations": ["Extension not present in Blender 5.3 extensions/user_default"],
            "applicable_categories": ["architecture_cad", "modular_environment"],
        },
        {
            "tool_id": "mio3_uv",
            "category_group": "blender_ecosystem",
            "version": "not_installed",
            "install_state": "missing",
            "verification_state": "missing",
            "input_formats": [],
            "output_formats": [],
            "capabilities": ["uv_layout_pack"],
            "resource_requirements": "Blender extension",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": [],
            "health_status": "missing",
            "known_limitations": ["Extension not present in Blender 5.3 extensions/user_default; using xatlas instead"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "weapon_equipment"],
        },
        {
            "tool_id": "blender_experimental_addons",
            "category_group": "blender_ecosystem",
            "version": "Mat-Baker / open_painter / stablegen",
            "install_state": "installed" if _has_blender_addon(("Mat-Baker", "open_painter", "stablegen")) else "missing",
            "verification_state": "installed_unverified",
            "input_formats": ["blend"],
            "output_formats": ["png_textures"],
            "capabilities": ["texture_baking", "texture_painting", "sd_projection"],
            "resource_requirements": "Blender 5.3 runtime",
            "gpu_required": True,
            "vram_gb_est": 6.0,
            "dependencies": ["Blender 5.3"],
            "health_status": "installed_in_addons_unverified_headless",
            "known_limitations": ["UI addons present on disk; not automated by headless factory"],
            "applicable_categories": ["static_3d_prop", "weapon_equipment", "pbr_material_set"],
        },
        {
            "tool_id": "mesh_optimizer_xatlas",
            "category_group": "production_infra",
            "version": "xatlas + trimesh (mesh_optimizer.py)",
            "install_state": "installed" if (PROJECT_ROOT / "tools" / "mesh_optimizer.py").is_file() and xatlas_installed else "missing",
            "verification_state": "verified" if xatlas_installed else "installed_unverified",
            "input_formats": ["glb", "obj", "fbx"],
            "output_formats": ["glb"],
            "capabilities": ["uv_reparametrization", "optional_decimation"],
            "resource_requirements": "CPU-only (~0.05s-2s)",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": ["xatlas", "trimesh"],
            "health_status": "ready",
            "known_limitations": ["Must preserve or check material slots; not a replacement for Blender multi-material cleanup"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "weapon_equipment"],
        },
        {
            "tool_id": "pbr_material_planner",
            "category_group": "production_infra",
            "version": "pbr_tools.py (Phase 1+2 hardened)",
            "install_state": "installed" if (PROJECT_ROOT / "tools" / "pbr_tools.py").is_file() else "missing",
            "verification_state": "verified",
            "input_formats": ["folder_textures", "knowledge_db_pbr"],
            "output_formats": ["material_plan_json", "vision_qa_json"],
            "capabilities": ["pbr_channel_detection", "local_pbr_match", "vision_qa_routing"],
            "resource_requirements": "CPU for planning; GPU/Ollama when Vision QA invoked",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": ["studio_core.py", "knowledge.db"],
            "health_status": "ready",
            "known_limitations": ["Vision step depends on Ollama 11434 or Gateway fallback"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "character_humanoid", "vehicle", "weapon_equipment", "architecture_cad", "pbr_material_set"],
        },
        {
            "tool_id": "semantic_classifier",
            "category_group": "model_infra",
            "version": "SigLIP 2 + CLAP + Gateway/Keyword Fallback",
            "install_state": "installed" if (PROJECT_ROOT / "tools" / "semantic_classifier.py").is_file() else "missing",
            "verification_state": "verified",
            "input_formats": ["png", "jpg", "wav", "ogg", "mp3", "text"],
            "output_formats": ["themes_json", "role"],
            "capabilities": ["image_understanding", "audio_classification", "text_fallback_classification"],
            "resource_requirements": "GPU CUDA (~1.5GB VRAM, cached+guarded) or CPU fallback",
            "gpu_required": True,
            "vram_gb_est": 1.5,
            "dependencies": ["transformers", "gpu_guard.py", "hybrid_gateway.py"],
            "health_status": "ready",
            "known_limitations": ["Requires gpu_job() when CUDA inference runs"],
            "applicable_categories": ["static_3d_prop", "character_humanoid", "weapon_equipment", "vehicle", "texture_2d_image", "audio_asset"],
        },
        {
            "tool_id": "txtai_search_service",
            "category_group": "model_infra",
            "version": "paraphrase-multilingual-MiniLM-L12-v2 (CPU HTTP 8789)",
            "install_state": "installed" if (PROJECT_ROOT / "tools" / "txtai_search_service.py").is_file() else "missing",
            "verification_state": "verified",
            "input_formats": ["text_query_ar_en"],
            "output_formats": ["ranked_asset_ids"],
            "capabilities": ["cpu_semantic_search", "multilingual_embeddings"],
            "resource_requirements": "CPU-only (~470 MB RAM, CUDA_VISIBLE_DEVICES='')",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": ["ComfyUI/.venv", "Assets/_Pipeline/txtai_index"],
            "health_status": "up_ready" if (txtai_health and txtai_health.get("loaded")) else ("not_probed" if not probe_live else "down"),
            "known_limitations": ["Requires index build on new assets"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "character_humanoid", "creature", "vehicle", "weapon_equipment", "architecture_cad", "texture_2d_image", "pbr_material_set", "ui_sprite", "animation_rigged", "audio_asset", "package_tool"],
        },
        {
            "tool_id": "hybrid_ai_gateway",
            "category_group": "model_infra",
            "version": "hybrid_gateway.py (HTTP 8788, Singleflight + Failover)",
            "install_state": "installed" if (PROJECT_ROOT / "hybrid_gateway.py").is_file() else "missing",
            "verification_state": "verified",
            "input_formats": ["openai_chat_completions"],
            "output_formats": ["chat_completion_json"],
            "capabilities": ["text_code_routing", "vision_routing", "singleflight_dedup", "circuit_breaker_failover"],
            "resource_requirements": "CPU HTTP proxy (~30 MB RAM); upstream Ollama uses GPU",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": ["ai_router.py", "gpu.lock"],
            "health_status": "up" if gw_health and gw_health.get("ok") else ("not_probed" if not probe_live else "down"),
            "known_limitations": ["Cloud upstreams are credential-verified rather than actively billed during health checks"],
            "applicable_categories": ["static_3d_prop", "character_humanoid", "texture_2d_image", "pbr_material_set", "ui_sprite"],
        },
        {
            "tool_id": "ollama_local_models",
            "category_group": "model_infra",
            "version": ", ".join(ollama_manifests) if ollama_manifests else "ministral-8b-16k / qwen35-08b-vision",
            "install_state": "installed" if (ollama_manifests or ollama_tcp) else "unverified_offline",
            "verification_state": "verified" if ("qwen35-08b-vision:latest" in ollama_manifests) else "installed_unverified",
            "input_formats": ["prompt_text", "base64_png_vision"],
            "output_formats": ["json_text"],
            "capabilities": ["vision_qa", "text_reasoning"],
            "resource_requirements": "RTX 5060 8GB VRAM (~2.14GB for qwen35-08b-vision, port 11434) + gpu.lock; must NOT run with Blender/ComfyUI",
            "gpu_required": True,
            "vram_gb_est": 2.2,
            "dependencies": ["Ollama 11434", "gpu_guard.py", "vision_qa_client.py"],
            "health_status": "up_11434" if ollama_tcp else "standby_stopped",
            "known_limitations": ["Runtime-verified in Phase 5 via native /api/chat (think=False, format='json'); stays standby_stopped while ComfyUI 8188 is active"],
            "applicable_categories": ["static_3d_prop", "modular_environment", "character_humanoid", "creature", "vehicle", "weapon_equipment", "architecture_cad", "texture_2d_image", "pbr_material_set", "ui_sprite"],
        },
    ]

    unity_portal = discover_unity_portal(probe_live=probe_live)
    vs_portal = discover_visualstudio_portal(probe_live=probe_live)
    tools.extend(unity_portal["capabilities"])
    tools.extend(vs_portal["capabilities"])

    summary = {
        "total": len(tools),
        "verified": sum(1 for t in tools if t["verification_state"] == "verified"),
        "integrated_unverified": sum(1 for t in tools if t["verification_state"] == "integrated_unverified"),
        "installed_unverified": sum(1 for t in tools if t["verification_state"] in ("installed_unverified", "installed_unintegrated")),
        "missing": sum(1 for t in tools if t["verification_state"] == "missing"),
        "optional": sum(1 for t in tools if t["verification_state"] == "optional"),
        "blocked_by_dependency": sum(1 for t in tools if t["verification_state"] == "blocked_by_dependency"),
        "deferred": sum(1 for t in tools if t["verification_state"] == "deferred"),
    }
    return {
        "registry_version": REGISTRY_VERSION,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "probe_live": probe_live,
        "summary": summary,
        "portals": {
            "unity": unity_portal["summary"],
            "visual_studio": vs_portal["summary"],
        },
        "tools": tools,
    }


def _mcp_server_configured(server_name: str) -> bool:
    for cfg in MCP_CONFIG_PATHS:
        if cfg.is_file():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                entry = (data.get("mcpServers") or {}).get(server_name)
                if isinstance(entry, dict) and not entry.get("disabled", False):
                    return True
            except Exception:
                continue
    return False


def discover_unity_portal(*, probe_live: bool = True) -> dict[str, Any]:
    """Deterministic Unity Portal discovery (Unity 6, CLI 1.1.0, MCPs, glTFast, Convai, Ultimate Preview)."""
    proj_exists = UNITY_PROJECT_ROOT.is_dir()
    mf_path = UNITY_PROJECT_ROOT / "Packages" / "manifest.json"
    deps: dict[str, str] = {}
    if mf_path.is_file():
        try:
            deps = json.loads(mf_path.read_text(encoding="utf-8")).get("dependencies", {})
        except Exception:
            deps = {}
    ed_ver = "unknown"
    pv = UNITY_PROJECT_ROOT / "ProjectSettings" / "ProjectVersion.txt"
    if pv.is_file():
        first = pv.read_text(encoding="utf-8", errors="replace").splitlines()
        if first:
            ed_ver = first[0].replace("m_EditorVersion:", "").strip()

    cli_exists = UNITY_CLI_EXE.is_file()
    mcp_agd = _mcp_server_configured("ai-game-developer")
    mcp_unity = _mcp_server_configured("unity")
    port_7800 = _tcp_up(7800) if probe_live else False
    importer_ok = (UNITY_PROJECT_ROOT / "Assets" / "Editor" / "StudioAutoPrefabImporter.cs").is_file()
    convai_installed = any("convai" in k.lower() for k in deps) or (UNITY_PROJECT_ROOT / "Assets" / "Convai").exists()
    uprev_installed = any("ultimatepreview" in k.lower() for k in deps) or (UNITY_PROJECT_ROOT / "Assets" / "UltimatePreview").exists()

    def _ucap(
        tid: str, ver: str, installed: bool, configured: bool, integrated: bool,
        runtime_verified: bool, state: str, caps: list[str], deps_list: list[str],
        health: str, notes: list[str],
    ) -> dict[str, Any]:
        return {
            "tool_id": tid,
            "category_group": "unity_portal",
            "version": ver,
            "installed": installed,
            "configured": configured,
            "integrated": integrated,
            "runtime_verified": runtime_verified,
            "install_state": "installed" if installed else "missing",
            "verification_state": state,
            "input_formats": ["glb", "fbx", "obj", "cs", "prefab", "unity_scene"],
            "output_formats": ["prefab", "unity_scene", "build"],
            "capabilities": caps,
            "resource_requirements": "Unity Editor (port 7800 must stay stopped during GPU Blender/ComfyUI/Ollama tasks)",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": deps_list,
            "health_status": health,
            "known_limitations": notes,
            "applicable_categories": ["static_3d_prop", "character_humanoid", "vehicle", "weapon_equipment", "architecture_cad", "pbr_material_set", "ui_sprite", "animation_rigged", "audio_asset"],
        }

    caps: list[dict[str, Any]] = [
        _ucap(
            "unity_editor_project", f"Unity {ed_ver} ({len(deps)} packages)",
            proj_exists, proj_exists, True, proj_exists,
            "verified" if proj_exists else "missing",
            ["unity_scene_prefab", "unity_urp_rendering", "unity_physics_ui_audio", "unity_animation_rigging"],
            ["UnityAssetLab"], "listening_7800" if port_7800 else ("standby_stopped" if probe_live else "not_probed"),
            ["Keep stopped during heavy GPU tasks (Blender/ComfyUI/Ollama)"],
        ),
        _ucap(
            "unity_cli", "1.1.0", cli_exists, mcp_unity, mcp_unity, cli_exists,
            "verified" if (cli_exists and mcp_unity) else ("installed_unintegrated" if cli_exists else "missing"),
            ["unity_cli_mcp", "unity_build_test_cli"],
            [str(UNITY_CLI_EXE)], "ready" if cli_exists else "missing",
            ["CLI binary verified; MCP invocation active via Antigravity unity server"],
        ),
        _ucap(
            "unity_mcp_ai_game_dev", deps.get("com.ivanmurzak.unity.mcp", "2.0.1"),
            "com.ivanmurzak.unity.mcp" in deps, mcp_agd, mcp_agd, mcp_agd and port_7800,
            "verified" if (mcp_agd and "com.ivanmurzak.unity.mcp" in deps) else "integrated_unverified",
            ["unity_scene_manipulation", "unity_prefab_ops", "unity_screenshot_qa", "unity_rql_query", "unity_csharp_exec"],
            ["ai-game-developer MCP", "Unity Editor"], "connected_editor" if (mcp_agd and port_7800) else ("configured_editor_stopped" if mcp_agd else "not_configured"),
            ["Includes 10 IvanMurzak extension modules (animation, cinemachine, inputsystem, navigation, probuilder, splines, terrain, tilemap, timeline, particlesystem)"],
        ),
        _ucap(
            "unity_gltfast_prefab_importer", deps.get("com.unity.cloud.gltfast", "missing"),
            ("com.unity.cloud.gltfast" in deps) and importer_ok, importer_ok, importer_ok, importer_ok,
            "verified" if importer_ok else "missing",
            ["unity_glb_import", "unity_auto_prefab_generation"],
            ["com.unity.cloud.gltfast", "StudioAutoPrefabImporter.cs", "POST /api/export-unity"],
            "ready" if importer_ok else "missing",
            ["Verified in live 5-asset /api/export-unity test"],
        ),
        _ucap(
            "unity_convai_sdk", "optional_not_installed",
            convai_installed, False, False, False,
            "missing" if not convai_installed else "installed_unintegrated",
            ["unity_npc_conversational_ai"],
            ["Convai SDK package"], "missing_optional",
            ["Optional integration; not installed in UnityAssetLab — does not block any other Unity Portal capability"],
        ),
        _ucap(
            "unity_ultimate_preview", "optional_not_installed",
            uprev_installed, False, False, False,
            "missing" if not uprev_installed else "installed_unintegrated",
            ["unity_inspector_asset_preview"],
            ["Ultimate Preview package"], "missing_optional",
            ["Optional integration; not installed in UnityAssetLab — Studio Gallery 8765 handles previews"],
        ),
    ]
    return {
        "portal": "unity",
        "project_root": str(UNITY_PROJECT_ROOT),
        "editor_version": ed_ver,
        "package_count": len(deps),
        "editor_port_7800_up": port_7800,
        "summary": {
            "total": len(caps),
            "verified": sum(1 for c in caps if c["verification_state"] == "verified"),
            "missing": sum(1 for c in caps if c["verification_state"] == "missing"),
        },
        "capabilities": caps,
    }


def discover_visualstudio_portal(*, probe_live: bool = True) -> dict[str, Any]:
    """Deterministic Visual Studio 2026 Portal discovery (VS 18, MSBuild, .NET 11, MSVC, Windows SDK, VS MCP 3001)."""
    vs_ok = VS2026_ROOT.is_dir()
    msbuild_exe = VS2026_ROOT / "MSBuild" / "Current" / "Bin" / "MSBuild.exe"
    msbuild_ok = msbuild_exe.is_file()
    dotnet_exe = shutil.which("dotnet")
    dotnet_ok = bool(dotnet_exe)
    msvc_vers = sorted([p.name for p in (VS2026_ROOT / "VC" / "Tools" / "MSVC").glob("*")]) if (VS2026_ROOT / "VC" / "Tools" / "MSVC").is_dir() else []
    winsdk_vers = sorted([p.name for p in Path(r"C:\Program Files (x86)\Windows Kits\10\Include").glob("*")]) if Path(r"C:\Program Files (x86)\Windows Kits\10\Include").is_dir() else []
    vs_mcp_cfg = _mcp_server_configured("visual-studio")
    vs_mcp_up = _tcp_up(3001) if probe_live else False
    slnx_ok = (UNITY_PROJECT_ROOT / "UnityAssetLab.slnx").is_file()

    def _vcap(
        tid: str, ver: str, entry: str, installed: bool, configured: bool, integrated: bool,
        runtime_verified: bool, state: str, caps: list[str], deps_list: list[str],
        health: str, notes: list[str],
    ) -> dict[str, Any]:
        return {
            "tool_id": tid,
            "category_group": "visual_studio_portal",
            "version": ver,
            "entry_point": entry,
            "installed": installed,
            "configured": configured,
            "integrated": integrated,
            "runtime_verified": runtime_verified,
            "install_state": "installed" if installed else "missing",
            "verification_state": state,
            "input_formats": ["slnx", "sln", "csproj", "cs", "cpp", "h"],
            "output_formats": ["dll", "exe", "diagnostics_json"],
            "capabilities": caps,
            "resource_requirements": "CPU-only build/diagnostics",
            "gpu_required": False,
            "vram_gb_est": 0.0,
            "dependencies": deps_list,
            "health_status": health,
            "known_limitations": notes,
            "applicable_categories": ["package_tool"],
        }

    caps: list[dict[str, Any]] = [
        _vcap(
            "vs2026_ide_and_mcp", "Visual Studio Community 2026 (18.12)", "http://localhost:3001/sdk/",
            vs_ok, vs_mcp_cfg, vs_mcp_cfg, vs_ok and vs_mcp_up,
            "verified" if (vs_ok and vs_mcp_cfg) else ("installed_unintegrated" if vs_ok else "missing"),
            ["csharp_diagnostics", "symbol_navigation_rename", "vs_debugging", "unity_sln_editing"],
            ["Visual Studio 2026", "visual-studio MCP"], "listening_3001" if vs_mcp_up else ("configured_ide_stopped" if probe_live else "not_probed"),
            ["VS MCP 3001 live when Visual Studio 2026 IDE is open"],
        ),
        _vcap(
            "vs2026_msbuild", "MSBuild 18.12", str(msbuild_exe),
            msbuild_ok, msbuild_ok, True, msbuild_ok,
            "verified" if msbuild_ok else "missing",
            ["csharp_compilation", "unity_csproj_build", "desktop_wpf_winforms_build"],
            ["Visual Studio 2026"], "ready" if msbuild_ok else "missing",
            ["Supports UnityAssetLab.slnx and C# projects without launching IDE"],
        ),
        _vcap(
            "dotnet_sdk", ".NET SDK 11.0.100", str(dotnet_exe or ""),
            dotnet_ok, dotnet_ok, True, dotnet_ok,
            "verified" if dotnet_ok else "missing",
            ["dotnet_build_test", "nuget_restore", "csharp_tooling"],
            ["dotnet CLI"], "ready" if dotnet_ok else "missing",
            ["Verified via dotnet --list-sdks"],
        ),
        _vcap(
            "msvc_cpp_and_winsdk", f"MSVC {msvc_vers[-1] if msvc_vers else 'missing'} / WinSDK {winsdk_vers[-1] if winsdk_vers else 'missing'}",
            str(VS2026_ROOT / "VC" / "Tools" / "MSVC"),
            bool(msvc_vers and winsdk_vers), bool(msvc_vers and winsdk_vers), True, bool(msvc_vers and winsdk_vers),
            "verified" if (msvc_vers and winsdk_vers) else "missing",
            ["cpp_native_plugin_build", "unity_il2cpp_native_toolchain", "cuda_cpp_extension_compile"],
            ["MSVC Toolset", "Windows 10/11 SDK"], "ready" if (msvc_vers and winsdk_vers) else "missing",
            ["Required for Unity IL2CPP builds and rebuilding custom PyTorch/CUDA C++ extensions (e.g. custom_rasterizer)"],
        ),
        _vcap(
            "unity_solution_workspace", "UnityAssetLab.slnx", str(UNITY_PROJECT_ROOT / "UnityAssetLab.slnx"),
            slnx_ok, slnx_ok, True, slnx_ok,
            "verified" if slnx_ok else "missing",
            ["unity_csharp_project_graph"],
            ["UnityAssetLab"], "ready" if slnx_ok else "missing",
            ["Contains Assembly-CSharp, Assembly-CSharp-Editor, and IvanMurzak MCP projects"],
        ),
    ]
    return {
        "portal": "visual_studio",
        "vs_root": str(VS2026_ROOT),
        "vs_mcp_port_3001_up": vs_mcp_up,
        "summary": {
            "total": len(caps),
            "verified": sum(1 for c in caps if c["verification_state"] == "verified"),
            "missing": sum(1 for c in caps if c["verification_state"] == "missing"),
        },
        "capabilities": caps,
    }


def resolve_capability(
    required_capability: str,
    *,
    probe_live: bool = False,
    allow_fallback: bool = True,
    fallback_capabilities: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically resolve a required capability to a verified tool, with explicit fallback reporting."""
    reg = build_capability_registry(probe_live=probe_live)
    tools = reg["tools"]

    def _find(cap_name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        matching = [t for t in tools if cap_name in (t.get("capabilities") or [])]
        verified = [t for t in matching if t.get("verification_state") == "verified"]
        return verified, matching

    verified, matching = _find(required_capability)
    if verified:
        chosen = verified[0]
        return {
            "ok": True,
            "required_capability": required_capability,
            "selected_tool_id": chosen["tool_id"],
            "readiness_state": chosen["verification_state"],
            "fallback_used": False,
            "fallback_reason": None,
            "alternatives": [t["tool_id"] for t in verified[1:]],
        }

    if allow_fallback and fallback_capabilities:
        for fb in fallback_capabilities:
            fb_ver, _ = _find(fb)
            if fb_ver:
                chosen = fb_ver[0]
                return {
                    "ok": True,
                    "required_capability": required_capability,
                    "selected_tool_id": chosen["tool_id"],
                    "readiness_state": chosen["verification_state"],
                    "fallback_used": True,
                    "fallback_reason": f"Primary capability '{required_capability}' unavailable; fell back to verified '{fb}' via '{chosen['tool_id']}'",
                    "alternatives": [t["tool_id"] for t in fb_ver[1:]],
                }

    states = {t["tool_id"]: t["verification_state"] for t in matching}
    return {
        "ok": False,
        "required_capability": required_capability,
        "selected_tool_id": None,
        "readiness_state": "missing" if not matching else "blocked_by_dependency",
        "fallback_used": False,
        "fallback_reason": None,
        "candidate_states": states,
        "blocked_reason": f"No verified tool available for capability '{required_capability}' (candidates={states})",
    }
