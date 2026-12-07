# Unified Studio Production Architecture (`G:\Games-dev`)
**Version:** `1.0.0` | **Date:** 2026-12-06

## 1. 11-Stage Controlled Production Lifecycle

```mermaid
flowchart TD
    S1["1. User Request & Requirements"] --> S2["2. Capability Discovery<br/>(UNIFIED_CAPABILITY_REGISTRY)"]
    S2 --> S3["3. Workflow Planning<br/>(Pure Planning — No Execution)"]
    S3 --> S4["4. Tool Readiness Assessment<br/>(ready / waiting_for_tool / optional_tool_unavailable / blocked)"]
    S4 -->|ready| S5["5. Explicit Tool Selection<br/>(Canonical Primary — No Silent Fallback)"]
    S4 -->|waiting_for_tool| W["Pause & Ask User to Open Required Portal"]
    S5 --> S6["6. Controlled Execution<br/>(gpu_guard + Assets/_Pipeline/gpu.lock + Bounded Timeouts)"]
    S6 --> S7["7. Deterministic Validation<br/>(MSBuild / Prefab YAML / Mesh / LOD / compliance_gate)"]
    S7 -->|PASS| S8["8. Visual Quality Assessment<br/>(qwen35-08b-vision /api/chat think=False, keep_alive=0)"]
    S8 --> S9["9. Human Approval Gate<br/>(Explicit Promotion: needs_manual_review -> GAME_READY)"]
    S9 --> S10["10. Production Integration<br/>(Unity StudioImport -> glTFast -> Prefab / Addressables)"]
    S10 --> S11["11. Provenance & Reporting<br/>(SQLite WAL + JSONL Audit Logs)"]
```

## 2. Non-Negotiable Routing & Readiness Invariants

1. **Planning Separated from Execution:** The Workflow Planner resolves the required capability DAG, license checks, and VRAM budget *before* invoking any portal or spawning any process.
2. **Never Auto-Launch Heavy Apps:** The studio must never require all 4 portals open simultaneously and must never auto-launch Unity Editor or Blender GUI behind the user's back.
3. **Explicit Readiness States:**
   - `ready`: Required canonical portal/tool is reachable and GPU lock is free.
   - `waiting_for_tool`: Required portal (e.g., Unity `7801`, Blender `9876`, ComfyUI `8188`, Ollama `11434`) is stopped — pause and ask the user to start it.
   - `optional_tool_unavailable`: Optional enhancement (e.g., Convai cloud SDK, upscaler) is unavailable — record and continue without blocking core workflow.
   - `blocked`: Deterministic prerequisite failed (e.g., C# compile error `CS*` blocks Unity import; missing weights block generation).
   - `needs_manual_review`: Human sign-off required (e.g., Visual QA flag or commercial license review).
4. **No Silent Lower-Quality Fallbacks:** Never silently replace artist textures with generic PBR packs, never run `xatlas` on rigged meshes (destroys skin weights), and never treat valid Vision QA JSON as automatic `GAME_READY` approval.
5. **RTX 5060 `8 GB` Mutual Exclusion:** All GPU workloads acquire `Assets\_Pipeline\gpu.lock` via `gpu_guard.gpu_job()`. ComfyUI workloads always call `POST http://127.0.0.1:8188/free` upon exit; Ollama Vision always passes `keep_alive=0`.

## 3. Licensing & Commercial Safety Policy (Phase 4)

| Tool / Model | Tool License | Model / Output Rights | Commercial Shipping Policy |
| :--- | :--- | :--- | :--- |
| **Blender 5.3 + `Rigify` + `Node Wrangler` + `Cell Fracture`** | GPLv3 | Exported `.glb`/`.fbx`/textures are **100% commercially yours** | **APPROVED** (do not redistribute Blender binaries as proprietary software) |
| **Unity 6 + Official Packages (`Animation Rigging`, `VFX Graph`, `Behavior`, `Terrain Tools`, `Addressables`, `glTFast`)** | Unity Companion / Apache 2.0 | Full commercial game shipping under Unity license | **APPROVED** |
| **`UniRig`, `AutoTPose`, `AutoRemesher`, `material-maker`, `xatlas`, `Ink`, `uLipSync`** | **MIT** | Unrestricted commercial use | **APPROVED (Preferred Tier)** |
| **`ComfyUI-MVAdapter` / `facebook/dinov2-giant`** | **Apache 2.0** | Unrestricted commercial use | **APPROVED (Preferred Tier)** |
| **`ComfyUI-Hunyuan3d-2-1` (`hunyuan3d-paintpbr-v2-1`)** | Tencent Hunyuan 3D 2.1 Community | **Commercial & regional restrictions apply (EU/UK/KR/revenue caps)** | **`NEEDS_MANUAL_REVIEW` — Do NOT ship commercially without legal clearance** |
| **`stable-fast-3d`** | Stability AI Community | Revenue-capped (`<$1M` annual revenue) | **`NEEDS_MANUAL_REVIEW`** |
