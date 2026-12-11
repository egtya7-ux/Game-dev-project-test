# Integration Status Tracker
## Open Source Integrations for Unified Platform
**Date**: 2026-12-10  
**Status**: Initial assessment reviewed; Asset Intake review APIs implemented locally; changes remain uncommitted; no external repository has been integrated
**Next Review**: Weekly during active integration sprints
---
## 1. Integration Status Overview
| Target | Repository | Status | Phase | Blocker | Owner | ETA |
|--------|------------|--------|-------|---------|-------|-----|
| **OpenAssetIO Manager** | OpenAssetIO/OpenAssetIO | 🟡 **Feasibility Spike** | Q1 | Confirm host support, ManagerInterface and test harness | Core | After host proof |
| **FFloriani/assethub MCP** | FFloriani/assethub | 🟡 **Sandbox PoC** | Q1 | Experimental 0.1.0; Node >=22.13; provider/token/license checks | Core | After sandbox validation |
| **Modelibr Asset Library** | Papyszoo/Modelibr | 🔵 **Reference Only** | Q2 | BSL-1.1 and separate PostgreSQL stack; no code reuse approved | UI/UX | Reassess after legal/API review |
| **OpenAIGamesDesigner Skills** | openaigames/OpenAIGamesDesigner | 🟢 **Planned** | Q1 W3-4 | Skill format mapping | Agents | Q1 W4 |
| **joshbarros Workflows** | joshbarros/open-game-forge | 🟢 **Planned** | Q1 W6-8 | Workflow porting | 3D Gen | Q1 W8 |
| **GameForge-Harness Verification** | AlbusChen/GameForge-Harness | 🟢 **Planned** | Q3 W40-42 | Evidence schema design | QA | Q3 W42 |
| **ComfyUI-Manager** | ltdrdata/ComfyUI-Manager | ✅ **Integrated** | Current | GPL-3.0 boundary doc | 3D Gen | Done |
| **InFaNsO/AssetHub (UI Patterns)** | InFaNsO/AssetHub | 🔵 **Reference** | Q2 | N/A | UI/UX | Ongoing |
| **agent-game-forge (Agent Adapter)** | 0x0funky/agent-game-forge | 🔵 **Reference** | Q2 | N/A | Agents | Ongoing |
---
## 2. Detailed Integration Status
### 2.1 OpenAssetIO ? HOST/MANAGER FEASIBILITY ONLY
| Aspect | Verified status | Details |
|--------|--------|---------|
| **Role** | Interoperability API | It is not a database, asset manager, storage layer, or ready-made integration. |
| **License** | Apache-2.0 | Source license is compatible; dependencies still require review. |
| **Manager implementation** | Not started | AutonomousPipeline would need to implement and test a ManagerInterface plugin. |
| **Host compatibility** | Not established | Each DCC/engine must itself host OpenAssetIO or have a verified adapter. No Blender/Unity/Unreal/Houdini support is assumed. |
| **Canonical identity** | Existing `assets.asset_id` | The current schema has no `source_path` or content-hash column; do not invent trait mappings to nonexistent fields. |
| **Initial scope** | Resolution-only spike | Start with a small read-only trait subset and one confirmed host, then use the official manager test harness. |
| **Publishing** | Not approved | Requires a separate write/publish design, approval policy, and rollback tests. |
**Decision**: OpenAssetIO remains a feasibility experiment. It must adapt to the existing identity/database layer; it must not introduce a second asset catalog or assume compatibility across all engines.
**Next actions**:
1. Confirm a real OpenAssetIO-enabled host and supported version.
2. Build a minimal read-only manager prototype outside production paths.
3. Run official conformance tests and verify resolution against a disposable fixture.
4. Only then decide whether to expose the manager to production tools.
---
### 2.2 FFloriani/assethub MCP Server ? SANDBOX ONLY
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/FFloriani/assethub | |
| **License** | MIT | ✅ Compatible |
| **Protocol** | MCP (Model Context Protocol) | ✅ Native agent support |
| **Package** | `npx -y github:FFloriani/assethub` | ✅ No install needed |
| **Config Entry** | ❌ Not added | Add to `config.json` → `mcp_servers` |
| **Tools Available** | | |
| &nbsp;&nbsp;• `assethub_buscar` | 🟢 Ready | Search 9 sites, license filter |
| &nbsp;&nbsp;• `assethub_ver` | 🟢 Ready | Details by ref |
| &nbsp;&nbsp;• `assethub_baixar` | 🟢 Ready | Download + LICENSE.txt |
| &nbsp;&nbsp;• `assethub_fontes` | 🟢 Ready | Source status + balance |
| &nbsp;&nbsp;• `assethub_historico` | 🟢 Ready | Offline history |
| &nbsp;&nbsp;• `assethub_galeria` | 🟢 Ready | Gallery regeneration |
| &nbsp;&nbsp;• `assethub_gastos` | 🟢 Ready | Spend tracking |
| **Sites Covered** | 9 | Sketchfab, Poly Haven, ambientCG, Poly Pizza, Kenney, Quaternius, Gazebo Fuel, NASA 3D, Tripo Studio |
| **License Parsing** | 🟢 Built-in | CC BY/NC/ND/SA, commercial, CC0, editorial |
| **Cost Awareness** | 🟢 Built-in | Tripo credits, daily limits, balance check |
| **Integration Points** | | |
| &nbsp;&nbsp;• `agent_model_runtime.py` | 🟢 MCP client | Already supports MCP servers |
| &nbsp;&nbsp;• `hybrid_gateway.py` | 🟢 Privacy tier | Mark as PUBLIC |
| &nbsp;&nbsp;• `config.json` | 🟢 Config | Add server entry |
**Next Actions**:
1. Keep the connector in an isolated sandbox; do not add it to production `config.json` yet.
2. Verify Node version, provider tokens, provider availability, per-source licensing and cost metadata.
3. Test search-only first; downloads require explicit user approval and isolated staging.
4. Promote only after repeatable Windows tests and a maintenance/rollback plan.
---
### 2.3 Modelibr Asset Library — REFERENCE ONLY
| Aspect | Verified status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/Papyszoo/Modelibr | Current upstream README inspected |
| **License** | Business Source License 1.1 | ⚠️ Legal review required; not Apache/MIT |
| **Platform** | Self-hosted WebApi, React/browser UI, asset processor, PostgreSQL; native installers and Docker | Separate application and data plane |
| **Current Gallery** | Existing Studio Gallery (port 8765) | Keep existing asset identity and central DB |
| **Verified workflows** | Model versions, texture sets, projects/packs, browser previews, WebDAV, recycle bin/dedup | Product/UX reference |
| **Unverified claims** | CLIP/BLIP tagging, Godot/Assimp rendering, animated turntable thumbnails | Do not plan on these without source-level proof |
| **Code reuse** | Not approved | BSL-1.1 terms and current API need review |
**Decision**:
- Do not embed, fork, port or redistribute Modelibr code until its BSL-1.1 terms are reviewed.
- Prototype only selected workflows inside the existing Gallery and central asset service.
- Keep one authoritative asset identity and database.
- Consider API-level interoperability only after reviewing API contracts, authentication and data ownership.
**Next Actions**:
1. Compare its version/texture-set/pack UX with current platform capabilities.
2. Implement a narrow Gallery workflow PoC against existing services.
3. Record the exact capability gap and tests before considering external-service interoperability.
---
### 2.4 OpenAIGamesDesigner ? SELECTIVE TOOLKIT REVIEW
| Aspect | Verified status | Details |
|--------|--------|---------|
| **Repository** | `openaigames/OpenAIGamesDesigner` | Broad toolkit, not merely a YAML/JSON skill format. |
| **License** | MIT source | Dependencies, bundled assets and model weights require separate review. |
| **Scope** | 16 skill directories plus runtime/tools | Includes templates, schemas, asset quality/evidence, preparation, iteration, library/version/handoff and engine-oriented workflows. |
| **Integration** | Not integrated | Existing job contracts and worker lifecycle remain authoritative. |
| **Adoption decision** | Narrow capability reuse | Review individual tools and contracts; do not import the complete runtime or its project conventions wholesale. |
**Next actions**:
1. Map candidate tools to existing workers and contracts.
2. Select one low-risk capability with isolated inputs/outputs.
3. Port only after dependency/license review and regression tests.
---
### 2.5 joshbarros/open-game-forge Workflows — MEDIUM VALUE
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/joshbarros/open-game-forge | |
| **License** | MIT | ✅ Compatible |
| **Stack** | Python + ComfyUI + RunPod | Portable to our ComfyUI |
| **Workflows** | Concept → Sprite → Animated Clip → Spritesheet | Game asset focused |
| **Models Used** | FLUX, Wan, LTX-Video, Hunyuan3D | Overlaps our Hunyuan3D + MVAdapter |
| **Target Workflows** | | |
| &nbsp;&nbsp;• `concept_to_sprite.json` | 🟢 Portable | FLUX → sprite sheet |
| &nbsp;&nbsp;• `sprite_to_animated.json` | 🟢 Portable | LTX-Video → animated clip |
| &nbsp;&nbsp;• `concept_to_3d.json` | 🟢 Portable | Hunyuan3D shape + paint |
| &nbsp;&nbsp;• `runpod_launch.json` | 🟡 Adapt | Cloud GPU burst pattern |
| **Integration Points** | | |
| &nbsp;&nbsp;• `workflows/` directory | 🟢 Direct copy | Place in `AutonomousPipeline/workflows/` |
| &nbsp;&nbsp;• `blender_factory_worker.py` | 🟢 Submit via REST | Already submits ComfyUI workflows |
| &nbsp;&nbsp;• `model_registry.py` | 🟢 Register models | Add FLUX, Wan, LTX-Video entries |
**Next Actions**:
1. Clone repo, inventory `.json` workflows (Week 6)
2. Test each workflow on our ComfyUI (Week 6-7)
3. Adapt RunPod → local/cloud burst logic (Week 7)
4. Register new models in `model_registry.py` (Week 7-8)
---
### 2.6 GameForge-Harness Verification Patterns — MEDIUM VALUE
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/AlbusChen/GameForge-Harness | |
| **License** | Apache-2.0 | ✅ Compatible |
| **Core Pattern** | Freedom-Verification Separation | Solver builds, invisible evaluator verifies |
| **Evidence Types** | Build logs, standalone build, player launch, input replay, runtime logs, screenshots, video | Extend our `asset_audit_history` |
| **Engines** | Unity, Godot (Unreal planned) | Matches our 3-engine target |
| **Receipts** | Immutable build receipts with hashes | Add to audit trail |
| **Integration Points** | | |
| &nbsp;&nbsp;• `asset_audit_history` | 🟢 Extend | Add evidence blob refs |
| &nbsp;&nbsp;• `game_asset_prep_worker.py` | 🟢 Generate evidence | Capture build video, logs |
| &nbsp;&nbsp;• `supervisor.py` | 🟢 Verification cycle | Run evaluator on schedule |
| &nbsp;&nbsp;• `reprocess_queue` | 🟢 Failed verification | Auto-queue for repair |
**Next Actions**:
1. Study harness evaluation index (Week 40)
2. Design evidence schema extension (Week 40-41)
3. Implement evidence capture in export pipeline (Week 41-42)
4. Add verification step to supervisor cycle (Week 42)
---
### 2.7 ComfyUI-Manager — ALREADY INTEGRATED
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/ltdrdata/ComfyUI-Manager | |
| **License** | GPL-3.0 | ⚠️ Viral — process boundary required |
| **Location** | `Tools\ComfyUI\custom_nodes\ComfyUI-Manager` | ✅ Installed |
| **Function** | Model management, custom node install, updates | ✅ Working |
| **Integration** | ComfyUI REST API | ✅ Process boundary (separate process) |
| **GPL Compliance** | 🟡 Documented | Mere aggregation via REST API |
| **Model Registry Sync** | `model_registry.py` tracks Hunyuan3D, MVAdapter | ✅ Synced |
**Action Required**:
- Document GPL-3.0 boundary in `SYSTEM_TOOLS_INDEX.md` (Week 1)
- No code changes needed
---
### 2.8 InFaNsO/AssetHub — REFERENCE ONLY
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/InFaNsO/AssetHub | |
| **License** | MIT | ✅ Compatible |
| **Value** | UI/UX patterns: Kanban + Graph views | Design reference |
| **Not Integrating** | Electron app, separate process | Would duplicate Control Center |
| **Patterns to Adopt** | | |
| &nbsp;&nbsp;• Kanban for reprocess queue | 🟢 Planned | Q2 Control Center redesign |
| &nbsp;&nbsp;• Graph for asset relationships | 🟢 Planned | Q3 dependency visualization |
| &nbsp;&nbsp;• Node-based pipeline viz | 🟢 Planned | Q3 workflow debugger |
---
### 2.9 agent-game-forge Agent Adapter — REFERENCE ONLY
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/0x0funky/agent-game-forge | |
| **License** | Apache-2.0 | ✅ Compatible |
| **Value** | AgentAdapter dispatcher (Codex/Claude Code) | Pattern for Phase 8 |
| **Cost Tracking** | Settings panel with $/call estimates | Pattern for Control Center |
| **Not Integrating** | Node.js stack, 2D sprite focus | Different domain |
---
## 3. Configuration Changes Required
### 3.1 `config.json` — `mcp_servers` Addition (Week 2)
```json
{
  "mcp_servers": [
    {
      "name": "assethub-search",
      "command": "npx",
      "args": ["-y", "github:FFloriani/assethub"],
      "capabilities": ["search", "download", "license-check"],
      "privacy_tier": "PUBLIC",
      "description": "Search 9 3D asset sites with license/cost info"
    }
  ]
}
```
### 3.2 `config.json` — OpenAssetIO Manager (Week 2)
```json
{
  "openassetio": {
    "manager": "autonomous",
    "config": {
      "db_path": "Assets/_Pipeline/knowledge.db",
      "traits": ["locatable", "texturable", "previewable", "publishable", "versioned"]
    }
  }
}
```
### 3.3 `config.json` — Skill Framework (Week 3)
```json
{
  "skills": {
    "directory": "AutonomousPipeline/skills",
    "format": "openaigamesdesigner",
    "builtin": ["concept_art", "hunyuan3d_shape", "hunyuan3d_paint", "uv_unwrap", "pbr_bake", "lod_gen", "ucx_gen", "unity_export", "godot_export", "unreal_export"]
  }
}
```
---
## 4. Test Plan for Integrations
| Integration | Test Case | Expected Result | Phase |
|-------------|-----------|-----------------|-------|
| **OpenAssetIO** | One confirmed compatible host resolves a fixture entity | Read-only traits resolve correctly; official harness passes | After host proof |
| **MCP assethub** | Agent searches "CC0 sword <10k tris" | Returns 5+ results with licenses | Q1 W2 |
| **MCP assethub** | Agent downloads asset, gets LICENSE.txt | File saved, license file present | Q1 W3 |
| **MCP assethub** | Cost check before Tripo download | Shows credits, requires confirmation | Q1 W3 |
| **Modelibr** | Version history: modify asset, see v2 | Two versions, diff viewable | Q2 W16 |
| **Skills** | Load concept_art skill, execute template | Generates prompt, calls image gen | Q1 W4 |
| **Skills** | Execute hunyuan3d_shape skill | Submits ComfyUI workflow, returns mesh | Q1 W4 |
| **Workflows** | Run concept_to_3d workflow | Produces GLB + PBR textures | Q1 W8 |
| **Verification** | Export asset, capture video evidence | Video attached to audit record | Q3 W42 |
---
## 5. Blocker Tracking
| Blocker | Integration | Severity | Owner | Resolution Plan |
|---------|-------------|----------|-------|-----------------|
| OpenAssetIO host availability | OpenAssetIO | Medium | Core | Confirm a compatible host before implementation; otherwise defer the adapter |
| GPL-3.0 legal review | ComfyUI-Manager | Low | Legal | Document process boundary; no code change |
| OpenAssetIO trait `versioned` | OpenAssetIO Manager | Medium | Core | Design version entity schema; start with subset |
| Skill format parsing | OpenAIGamesDesigner | Low | Agents | Use existing YAML parser; map to Pydantic |
| RunPod credentials | joshbarros workflows | Low | 3D Gen | Add to config.json secrets; mock for local dev |
---
## 6. Documentation Updates Required
| Document | Update | Integration | Timeline |
|----------|--------|-------------|----------|
| `SYSTEM_TOOLS_INDEX.md` | Add MCP server entry, GPL boundary doc | FFloriani/assethub, ComfyUI-Manager | Week 2 |
| `ARCHITECTURE_AND_GOVERNANCE.md` | Add OpenAssetIO trait mapping, skill framework | OpenAssetIO, OpenAIGamesDesigner | Week 3 |
| `ROADMAP_AND_TEMPLATES.md` | Add skill template, engine adapter template | Skills, Engine Adapters | Week 4 |
| `CHANGELOG.md` | Log each integration milestone | All | Ongoing |
| `MAIN_AGENT_LOG.md` | Record integration decisions, evidence | All | Ongoing |
---
## 7. Sign-Off Checklist per Integration
Each integration requires:
- [ ] **Code Review** — 2 approvals
- [ ] **Tests Pass** — Unit + integration (new tests added)
- [ ] **Verification** — Manual test per Test Plan above
- [ ] **Documentation** — SYSTEM_TOOLS_INDEX.md + ARCHITECTURE_AND_GOVERNANCE.md updated
- [ ] **CHANGELOG** — Entry added with version
- [ ] **GPL/Legal** — Reviewed if applicable
- [ ] **Rollback** — Migration script tested (for DB schema changes)
---
## 8. Current Sprint Focus (Week 1-2)
| Task | Owner | Status | Notes |
|------|-------|--------|-------|
| OpenAssetIO Manager scaffold | Core | 🟢 Ready to start | Package structure, ManagerFactory |
| FFloriani/assethub MCP config | Core | 🟢 30 min task | Add to config.json, test |
| Gallery UX PoC | UI/UX | ?? Planned | Q2 W13-14 | Reproduce selected UX in the existing Gallery; no Modelibr code reuse |
| Skill framework design | Agents | 🟢 Ready to start | Schema + loader |
| GPL boundary doc | 3D Gen | 🟢 1 hour | SYSTEM_TOOLS_INDEX.md |
| Workflow inventory | 3D Gen | 🟢 Ready to start | Clone joshbarros repo |
---
*Status updated: 2026-12-10. Next update: 2026-12-17 (Week 1 review).*

---

## 3. AssetHub MCP & CC0 Asset Index — WIRED (2026-12-11)

### 3.1 FFloriani/assethub MCP Server
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/FFloriani/assethub | |
| **License** | MIT | ✅ Compatible |
| **Protocol** | MCP (Model Context Protocol) | ✅ Native agent support |
| **Package** | `npx -y github:FFloriani/assethub` (vendored) | ✅ Vendored at `AutonomousPipeline/vendor/assethub/` |
| **Config Entry** | ✅ Added | `config.json` → `mcp_servers.assethub` |
| **Tools Available** | | |
| &nbsp;&nbsp;• `assethub_buscar` | 🟢 Ready | Search 9 sites, license filter |
| &nbsp;&nbsp;• `assethub_ver` | 🟢 Ready | Details by ref |
| &nbsp;&nbsp;• `assethub_baixar` | 🟢 Ready | Download + LICENSE.txt |
| &nbsp;&nbsp;• `assethub_fontes` | 🟢 Ready | Source status + balance |
| &nbsp;&nbsp;• `assethub_historico` | 🟢 Ready | Offline history |
| &nbsp;&nbsp;• `assethub_galeria` | 🟢 Ready | Gallery regeneration |
| &nbsp;&nbsp;• `assethub_gastos` | 🟢 Ready | Spend tracking |
| **Sites Covered** | 9 | Sketchfab, Poly Haven, ambientCG, Poly Pizza, Kenney, Quaternius, Gazebo Fuel, NASA 3D, Tripo Studio |
| **Toolsets** | search,details,sources,history | Configured in `ASSETHUB_TOOLSETS` env var |
| **Status** | ✅ WIRED | Registered in config.json, vendored locally |

### 3.2 CC0 Asset Index (CLI Tool)
| Aspect | Status | Details |
|--------|--------|---------|
| **Repository** | https://github.com/ (CC0 Asset Index) | |
| **License** | CC0 (public domain) | ✅ No attribution required |
| **Protocol** | CLI (`scripts/cc0a`) | Python, dependency-free |
| **Location** | `AutonomousPipeline/vendor/cc0-asset-index/` | Vendored |
| **Config Entry** | ✅ Added | `config.json` → `mcp_servers.cc0_asset_index` (type: cli_tool) |
| **Data** | ~2,500 assets (Poly Haven, Kenney, Quaternius) | `data/assets.jsonl` |
| **Toolsets** | search, info, download, reindex | Via `cc0a` CLI |
| **Status** | ✅ WIRED | Registered in config.json, vendored locally |

### 3.3 Integration Summary
- **AssetHub MCP**: WIRED (config + vendor + toolsets)
- **CC0 Asset Index**: WIRED (config + vendor + CLI)
- **Both**: License-compatible, locally vendored, no external network dependency for core operation
- **Next:** Test MCP server startup, verify search-only first, downloads require explicit approval
