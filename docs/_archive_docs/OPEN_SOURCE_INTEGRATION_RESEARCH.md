# Open Source Integration Research
## Evaluation of 5 Target Repositories for Unified Platform

**Date**: 2026-12-10  
**Researcher**: Kilo AI Assistant  
**Objective**: Evaluate Modelibr, OpenAssetIO, ComfyUI-Manager, AssetHub, open-game-forge for integration into AutonomousPipeline

---

## 1. Modelibr (Papyszoo/Modelibr) — Corrected source review

### 1.1 Verified overview
- **Repository**: `https://github.com/Papyszoo/Modelibr`
- **License**: **Business Source License 1.1 (BSL-1.1)** — not Apache-2.0. Review the exact grant, change date and additional-use restrictions before any code reuse or redistribution.
- **Architecture/stack**: self-hosted web application; current repository describes a WebApi, React/browser UI, asset processor and PostgreSQL. Native installers bundle local services; Docker deployment is also documented. It is not a Godot/GDScript desktop application.
- **Current README features**: model/texture-set/environment-map/sprite/sound library; projects and packs; model version history; browser previews; texture-set workflows; WebDAV access; optional Blender CLI; recycle bin and deduplication; optional Asset Store imports.
- **Not verified from the current README**: CLIP/BLIP auto-tagging, Godot/Assimp-based preview rendering, or auto-generated orbiting thumbnail videos. Do not rely on the old feature claims below.
- **Source**: https://github.com/Papyszoo/Modelibr (README and LICENSE; checked 2026-12-10).

### 1.2 Relevance to AutonomousPipeline
| Capability | Current source evidence | Relevance |
|-----------|-------------------------|-----------|
| Multi-type asset library | Models, texture sets, environment maps, sprites and sounds | High — useful product/UX reference |
| Projects and reusable packs | Explicit README feature | Medium — compare with existing asset identity and project model |
| Model version history | Explicit README feature | High — compare with current audit/history model |
| Texture set workflows | Explicit README feature | High — useful PBR organization reference |
| WebDAV access | Explicit README feature | Medium — future collaboration option |
| Browser previews | Explicit README feature | Medium — compare with Studio Gallery |
| Local deployment | Self-hosted installers and Docker | Medium — but adds another service/data plane |
| AI tagging / animated thumbnails | Not confirmed in current README | Unverified — do not plan on these features |

### 1.3 Integration assessment
| Dimension | Score (1-5) | Notes |
|-----------|-------------|-------|
| **License compatibility** | 2 | BSL-1.1 is not a permissive Apache/MIT grant; legal/use review required |
| **Language/service bridge** | 3 | Web API boundary is plausible; API contract and auth still need inspection |
| **Data model alignment** | 2 | PostgreSQL-backed application differs from the existing SQLite source of truth |
| **Feature reference value** | 4 | Useful workflows for versions, texture sets, packs and previews |
| **Operational burden** | 2 | Adds a separate application, database, worker and update lifecycle |

### 1.4 Recommended approach
**Do not embed, fork, port or redistribute Modelibr code at this stage.** Its BSL-1.1 license and separate PostgreSQL-backed architecture invalidate the previous recommendation for an embedded Godot subprocess.

Use it as a product/workflow reference only while we:
1. Compare its model-version, texture-set, project/pack and WebDAV workflows with our existing schema.
2. Prototype equivalent UX against our existing Gallery and central asset service, without a second source of truth.
3. Revisit API-level interoperability only after reviewing the current API, authentication, data ownership and BSL terms.

No Modelibr source code has been cloned, installed or integrated into AutonomousPipeline.

---

## 2. OpenAssetIO (OpenAssetIO/OpenAssetIO)

### 2.1 Overview
- **Repository**: `https://github.com/OpenAssetIO/OpenAssetIO`
- **License**: Apache-2.0
- **Language**: C++ core, Python bindings (official), Java, C#
- **Standard**: OpenAssetIO API specification (v1.2+)
- **Adopters**: Animal Logic, DNEG, Industrial Light & Magic, Foundry, SideFX

### 2.2 Core Concepts — accurate integration boundary
| Concept | Official meaning | Platform implication |
|---------|------------------|----------------------|
| **Entity reference** | Opaque identifier string interpreted by a Manager | Map a stable platform asset/version identity; do not assume a UUID+hash wire format |
| **Traits / TraitsData** | Typed property specifications and values requested by a host | Define only traits required by selected host workflows; do not assume project-specific names such as `texturable` are standard traits |
| **Manager** | A plugin implementing the ManagerInterface for an asset-management system | Adapter over the existing central asset service and DB, never a replacement database |
| **Host** | An application that embeds OpenAssetIO and implements HostInterface | Each DCC/engine must be verified as a compatible host or supplied with its own integration |
| **Context / state** | Carries context across related operations; state may need persistence | Map project/user context only after defining security and lifecycle semantics |

### 2.3 Implementation requirements
The official Manager guidance requires more than mapping a few database columns:
- Implement a Manager plugin and the required ManagerInterface methods.
- Define manager identity, entity-reference parsing, management policy, capability declarations, resolution and trait population.
- Respect batch-first and thread-safe/reentrant expectations.
- Use the official manager test harness as part of CI.
- Decide explicitly whether publishing is unsupported in the first version; a resolution-only Manager can decline write/publish access.
- A host must itself integrate OpenAssetIO. Do not assume Blender, Maya, Houdini, Unreal or Unity can browse this Manager automatically.

### 2.4 Integration assessment
| Dimension | Score (1-5) | Notes |
|-----------|-------------|-------|
| **License compatibility** | 5 | Apache-2.0; confirm transitive build/runtime dependencies |
| **Python bridge** | 4 | Official Python APIs exist; packaging/runtime compatibility still needs a local proof |
| **Data-model alignment** | 3 | Stable IDs and metadata can be mapped, but there is no 1:1 Pydantic contract |
| **Host coverage** | 2 | Only verified hosts/adapters count; no blanket engine support |
| **Implementation effort** | 2 | Manager plugin, test harness, host context and packaging are real work |

### 2.5 Recommended integration approach
**Start with a resolution-only feasibility spike**, not a full publishing Manager:
1. Create a disposable fixture Manager and pass the official Manager test harness.
2. Define a stable entity-reference format mapped to the existing asset identity and version policy.
3. Resolve a minimal set of required properties for one confirmed compatible host.
4. Keep write/publish capabilities disabled in v0.
5. Add a second host only after the first host has a repeatable integration and tests.

**Do not promise** automatic support for all DCCs/engines. The Manager API is an interoperability contract; it does not install host-side support by itself.

---

## 3. ComfyUI-Manager (ltdrdata/ComfyUI-Manager)

### 3.1 Overview
- **Repository**: `https://github.com/ltdrdata/ComfyUI-Manager`
- **License**: GPL-3.0
- **Status**: **Already integrated** as custom node in `Tools\ComfyUI\custom_nodes\ComfyUI-Manager`
- **Purpose**: Model management, custom node installation, updates, model downloads

### 3.2 Current Integration State
| Component | Status | Notes |
|-----------|--------|-------|
| Custom Node | ✅ Installed | In ComfyUI custom_nodes |
| Model Registry | ✅ Used | `model_registry.py` tracks Hunyuan3D, MVAdapter models |
| Auto-Update | ⚠️ Manual | No automated update schedule |
| Model Download | ✅ Working | Used for Hunyuan3D 2.1 weights |

### 3.3 Integration Assessment

| Dimension | Score (1-5) | Notes |
|-----------|-------------|-------|
| **License Compatibility** | 2 | GPL-3.0 — viral, may affect distribution |
| **Current Integration** | 5 | Already present, functional |
| **Feature Gap Coverage** | 3 | Model management only, no workflow orchestration |
| **Maintenance Burden** | 2 | GPL compliance tracking needed |

### 3.4 Recommended Action
**Maintain Current Integration** — No changes needed. ComfyUI-Manager serves its purpose for model/node management within ComfyUI. For workflow orchestration, use our `blender_factory_worker.py` + `game_asset_prep_worker.py` which already submit ComfyUI workflows via REST API.

**GPL-3.0 Note**: Since ComfyUI-Manager runs as a separate process (ComfyUI custom node) and we only communicate via REST API, this is likely "mere aggregation" not derivative work. Document this boundary in `SYSTEM_TOOLS_INDEX.md`.

---

## 4. AssetHub (Multiple Related Projects)

### 4.1 InFaNsO/AssetHub (Local-First 3D Generation Pipeline)
- **Repository**: `https://github.com/InFaNsO/AssetHub`
- **License**: MIT
- **Stack**: Electron + React (frontend), Python/ComfyUI (backend), Node.js (orchestration)
- **Key Features**:
  - Kanban + Graph views for 3D production pipeline
  - ComfyUI native integration (dynamic parameters, chaining)
  - Asset library with version tracking (Images, Meshes, Workflows)
  - External API support (REST/GraphQL)
  - Local-first storage (Git-syncable)
  - Mesh Editor (texturing, basic modeling)

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | MIT ✓ |
| Architecture Match | 4 | ComfyUI-native, local-first, visual pipeline |
| Feature Overlap | 3 | Kanban/Graph UI overlaps Control Center + Gallery |
| Integration Path | 3 | Electron app — separate process, IPC needed |

**Verdict**: **Reference architecture only**. Excellent UI/UX patterns for pipeline visualization (Kanban → Graph), but full integration would duplicate our Control Center. Adopt *design patterns* (visual node graph for asset relationships, Kanban for reprocess queue) rather than code.

---

### 4.2 AssetHub-inc/assethub-cli (Commercial Service CLI/SDK)
- **Repository**: `https://github.com/AssetHub-inc/assethub-cli`
- **License**: Proprietary (commercial service)
- **Purpose**: CLI + TypeScript SDK for AssetHub.io cloud service
- **Features**: Character assembly (V5), mesh generation, production agents, canvas/graph runs

**Integration Assessment**: **Not suitable** — commercial SaaS, not open source. API could be wrapped as external provider in `hybrid_gateway.py` if team subscribes, but not a core integration target.

---

### 4.3 FFloriani/assethub (MCP Server for 3D Asset Search)
- **Repository**: `https://github.com/FFloriani/assethub`
- **License**: MIT
- **Stack**: TypeScript/Node.js, MCP (Model Context Protocol); requires Node >=22.13.
- **Status**: Experimental 0.1.0; connector behavior may change as provider sites change. Not a production dependency yet.
- **Purpose**: Searches 9 3D asset sites simultaneously with license/cost info
- **Sites**: Sketchfab, Poly Haven, ambientCG, Poly Pizza, Kenney, Quaternius, Gazebo Fuel, NASA 3D Resources, Tripo Studio
- **Tools**: `assethub_buscar` (search), `assethub_ver` (details), `assethub_baixar` (download + LICENSE.txt), `assethub_fontes` (source status), `assethub_historico`, `assethub_galeria`, `assethub_gastos`

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | MIT ✓ |
| Protocol | 5 | MCP — native support in our agent runtime |
| Feature Gap Coverage | 5 | External asset discovery + license compliance |
| Language Bridge | 4 | MCP stdio/HTTP — works with `agent_model_runtime.py` |
| Maintenance | 4 | Active, single-file MCP server |

**Recommended Integration**: **High Priority — Add as MCP Server**
```json
// config.json mcp_servers addition
{
  "name": "assethub-search",
  "command": "npx",
  "args": ["-y", "github:FFloriani/assethub"],
  "capabilities": ["search", "download", "license-check"],
  "privacy_tier": "PUBLIC"
}
```

**Use Cases**:
- Agent-driven asset sourcing: "Find me a CC0 medieval sword under 10k tris"
- License compliance: Auto-filter commercial vs CC0 vs CC-BY
- Cost awareness: Show Tripo Studio credits before download
- Gap filling: Supplement local library with external assets

---

## 5. open-game-forge (Multiple Related Projects)

### 5.1 0x0funky/agent-game-forge (Local-First 2D Game IDE)
- **Repository**: `https://github.com/0x0funky/agent-game-forge`
- **License**: Apache-2.0
- **Stack**: Node.js/TypeScript (daemon + web UI), Codex CLI / Claude Code agents
- **Architecture**: Daemon (port 7621) + Web UI (port 7620) + Agent Adapters
- **Key Features**:
  - Bring-your-own-agent (Codex CLI, Claude Code)
  - Sprite pipeline via agent-sprite-forge (chroma-key, animation, parallax)
  - Visual scene editor (drag-drop platforms, hazards, pickups)
  - Multi-engine roadmap: Web (Canvas) → Godot 4 → Unity
  - Cost-transparent settings panel
  - Local-first, daemon + web on localhost

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | Apache-2.0 ✓ |
| Architecture Match | 3 | 2D-focused, agent-driven IDE vs our 3D asset pipeline |
| Feature Overlap | 2 | Sprite pipeline not relevant; agent adapter pattern relevant |
| Integration Path | 2 | Separate Node.js stack, different domain |

**Verdict**: **Reference for Agent Adapter Pattern** — The `AgentAdapter` dispatcher (Codex/Claude Code) in `apps/daemon/src/agents.ts` is a clean pattern for our Phase 8 Agent Team. The cost-tracking panel is a good UX pattern for Control Center.

---

### 5.2 joshbarros/open-game-forge (ComfyUI Pipeline for Game Assets)
- **Repository**: `https://github.com/joshbarros/open-game-forge`
- **License**: MIT
- **Stack**: Python, ComfyUI, RunPod (cloud GPU)
- **Purpose**: Reproducible game asset generation (concept art, pickups, FPS views, animated clips, spritesheets)
- **Models**: FLUX, Wan, LTX-Video, Hunyuan3D on ComfyUI

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | MIT ✓ |
| Architecture Match | 5 | ComfyUI-native, game asset focused |
| Feature Overlap | 4 | Workflows overlap our Hunyuan3D + MVAdapter |
| Integration Path | 4 | Python workflows, portable to our ComfyUI |

**Verdict**: **High Value — Import Workflows**. Their ComfyUI workflows for concept→sprite→animated clip are directly portable to our `workflows/` directory. RunPod integration patterns useful for cloud GPU burst.

---

### 5.3 valera7623/GameForge (AI Game Dev Toolkit - 14 Tools)
- **Repository**: `https://github.com/valera7623/GameForge`
- **License**: Not specified (likely MIT/Apache)
- **Stack**: Caddy HTTPS, MinIO/S3, Celery workers, ProxyAPI/OpenAI
- **Tools**: Level Designer, Quest Generator, Texture Upscaler, Character Creator, Sound Designer, Playtester, Localization, Game Balancer, Level Analyzer, etc.
- **Export**: ZIP → Unity, Unreal, Godot

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 3 | Unclear |
| Architecture Match | 3 | Full-stack SaaS vs our local pipeline |
| Feature Overlap | 2 | Different abstraction level |
| Integration Path | 1 | Not designed for embedding |

**Verdict**: **Monitor only** — Different product category (end-user SaaS vs developer platform).

---

### 5.4 openaigames/OpenAIGamesDesigner (16 Skill Directories and Broad Tooling)
- **Repository**: `https://github.com/openaigames/OpenAIGamesDesigner`
- **License**: MIT (verify bundled third-party assets/tools independently)
- **Stack**: Python toolkit with a packaged runtime, multiple skill directories, templates, schemas and engine-specific workflows.
- **Verified scope**: project preproduction records, task/evidence tracking, asset preparation/iteration/library/version/handoff, asset quality checks, engine execution helpers for Godot/Unity/Unreal and web engines, runtime components and maintenance/package-integrity tooling.
- **Architecture**: broad agent-oriented game-development toolkit, not merely a YAML/JSON skill-definition format.

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | MIT source license; still review bundled dependencies/content |
| Architecture Match | 4 | Strong production evidence, asset handoff and engine workflow patterns |
| Feature Overlap | 4 | Significant overlap with current asset/jobs/workbench plans |
| Integration Path | 3 | Prefer narrow Python/MCP adapters; avoid adopting its full runtime and project conventions |

**Verdict**: **High reference value; selective capability adoption only**. Evaluate its asset quality/evidence, asset version/handoff and engine workflow contracts individually. Do not claim a generic YAML/JSON skill format or direct drop-in engine adapters without a source-level interface review. Keep our existing asset identity, project records and job state authoritative.

---

### 5.5 coconutpurpleJIN/OpenGame (Agentic Framework, GameCoder-27B)
- **Repository**: `https://github.com/coconutpurpleJIN/OpenGame`
- **License**: Apache-2.0
- **Stack**: Node.js, GameCoder-27B (specialized LLM), Template Skill + Debug Skill
- **Concept**: End-to-end web game from prompt, headless CLI

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | Apache-2.0 ✓ |
| Architecture Match | 2 | Web game focus, specialized LLM |
| Feature Overlap | 1 | Not relevant to 3D asset pipeline |
| Integration Path | 1 | Different domain |

**Verdict**: **Monitor** — GameCoder-27B could be added to `hybrid_gateway.py` model registry if available on OpenRouter/Ollama.

---

### 5.6 opengamehq/opengame (CLI/SDK for Browser Games)
- **Repository**: `https://github.com/opengamehq/opengame`
- **License**: Apache-2.0
- **Stack**: TypeScript, CLI, SDK, agent skills
- **Purpose**: Publish/play browser games, leaderboards, achievements

**Verdict**: **Not relevant** — Runtime SDK for browser games, not asset pipeline.

---

### 5.7 AlbusChen/GameForge-Harness (Agent Verification Harness)
- **Repository**: `https://github.com/AlbusChen/GameForge-Harness`
- **License**: Apache-2.0
- **Stack**: Python, Unity, Godot, evaluation framework
- **Purpose**: Independent verification of game-dev agents (build, launch, replay, record)

**Integration Assessment**:
| Dimension | Score | Notes |
|-----------|-------|-------|
| License | 5 | Apache-2.0 ✓ |
| Architecture Match | 4 | Verification/evidence aligns with our audit trail |
| Feature Overlap | 3 | Different scope (game build verification vs asset audit) |
| Integration Path | 3 | Python, Unity/Godot — portable patterns |

**Verdict**: **Reference for Verification Patterns** — The "freedom-verification separation" (solver builds, invisible evaluator verifies) maps to our `asset_audit` + `reprocess_queue`. The receipt/evidence model (build logs, screenshots, video) enhances our audit history.

---

## 6. Synthesis & Prioritization

### 6.1 Integration Priority Matrix

| Target | Priority | Effort | Impact | License Risk | Recommendation |
|--------|----------|--------|--------|--------------|----------------|
| **OpenAssetIO Manager** | 🟡 Feasibility | 1-2 weeks | High if a compatible host is confirmed | Apache-2.0 | **Resolution-only spike + official harness** |
| **FFloriani/assethub (MCP)** | 🟡 Sandbox | 1 week | Medium (external asset discovery) | MIT source; providers/assets separate | **Isolated PoC; no auto-download** |
| **Modelibr (Asset Library UI)** | 🔵 Reference | 0-1 week | Medium (workflow/UX patterns) | BSL-1.1; separate PostgreSQL app | **No code reuse; reproduce selected UX in existing Gallery** |
| **OpenAIGamesDesigner (Toolkit)** | 🔵 Reference | 1-2 weeks | High (asset quality/evidence and handoff patterns) | MIT source; runtime fit unverified | **Adapt narrow contracts after review** |
| **joshbarros/open-game-forge (Workflows)** | 🔵 Experimental | 1 week | Medium (workflow patterns) | MIT source; model/node terms separate | **Review and adapt selectively** |
| **GameForge-Harness (Verification)** | 🟢 Medium | 1 week | 🟢 Medium (audit enhancement) | None (Apache-2.0) | **Adopt evidence patterns** |
| **InFaNsO/AssetHub (UI Patterns)** | 🔵 Low | 0 weeks | 🟢 Medium (design reference) | None (MIT) | **Adopt Kanban/Graph patterns** |
| **agent-game-forge (Agent Adapter)** | 🔵 Low | 0 weeks | 🟢 Medium (agent pattern reference) | None (Apache-2.0) | **Reference for Phase 8** |
| **ComfyUI-Manager** | ✅ Done | 0 | 🟢 Medium | GPL-3.0 (contained) | **Maintain current** |
| **AssetHub-inc (SaaS)** | ❌ Skip | N/A | N/A | Proprietary | **Not applicable** |
| **valera7623/GameForge** | ❌ Skip | N/A | N/A | Unclear | **Not applicable** |
| **coconutpurpleJIN/OpenGame** | ❌ Skip | N/A | N/A | Apache-2.0 | **Monitor only** |
| **opengamehq/opengame** | ❌ Skip | N/A | N/A | Apache-2.0 | **Not applicable** |

### 6.2 Immediate Next Steps (Week 1-2)

1. **Sandbox FFloriani/assethub** with Node >=22.13, no auto-download, explicit credential and license/cost approval.
2. **Run an OpenAssetIO resolution-only feasibility spike** with the official Manager test harness and one confirmed host.
3. **Inspect joshbarros workflows** and adapt only individually reviewed, reproducible components.
4. **Review OpenAIGamesDesigner capabilities** and adopt only narrow interfaces that fit existing project/job contracts.

### 6.3 License Compliance Summary

| Repo | License | Compatibility | Action |
|------|---------|---------------|--------|
| Modelibr | BSL-1.1 | ⚠️ Review | Workflow reference only; no code reuse until terms are reviewed |
| OpenAssetIO | Apache-2.0 | ✅ License; implementation conditional | Resolution-only feasibility spike |
| ComfyUI-Manager | GPL-3.0 | ⚠️ Verify distribution boundary | Verify install and compliance separately |
| InFaNsO/AssetHub | MIT | ✅ License; verify repo scope | UI/workflow reference |
| AssetHub-inc | Proprietary | ❌ No | Skip |
| FFloriani/assethub | MIT | ✅ Source license; providers/assets separate | Experimental sandbox PoC |
| agent-game-forge | Apache-2.0 | ✅ License; inspect maintenance | Reference patterns |
| joshbarros/open-game-forge | MIT | ✅ Source license; model/node terms separate | Selective workflow adaptation |
| valera7623/GameForge | Unclear | ❓ Unknown | Skip |
| OpenAIGamesDesigner | MIT | ✅ License; verify runtime fit | Selective capability review |
| OpenGame (coconutpurpleJIN) | Apache-2.0 | ✅ Full | Monitor |
| opengamehq/opengame | Apache-2.0 | ✅ Full | Skip |
| GameForge-Harness | Apache-2.0 | ✅ Full | Adopt patterns |

---

## 7. Conclusion

The open-source landscape provides **four high-value integrations** that directly advance the Unified Platform vision:

1. **OpenAssetIO** — a potential interoperability contract for selected compatible hosts, subject to a Manager/host implementation.
2. **FFloriani/assethub MCP** — an experimental external asset discovery connector; require explicit credentials, cost/license checks and user approval before download.
3. **Modelibr** — workflow and UX reference only until BSL-1.1 terms and API interoperability are reviewed.
4. **OpenAIGamesDesigner skills + joshbarros workflows** — candidate patterns for selective, license-reviewed adapters, not a drop-in production foundation.

License obligations are repository-specific: Modelibr is BSL-1.1, OpenAssetIO is Apache-2.0, AssetHub variants have different licenses, and model weights/third-party nodes may have separate terms. No blanket “zero license risk” conclusion is valid. ComfyUI-Manager's presence and process boundary must be verified independently from license compatibility.

**Recommended Phase 5+6 Focus**: a resolution-only OpenAssetIO feasibility spike, a narrow asset-library UX slice built on existing services, and a reviewed skills/workflow adapter. Modelibr remains a BSL-1.1 workflow reference unless its terms and API are approved.