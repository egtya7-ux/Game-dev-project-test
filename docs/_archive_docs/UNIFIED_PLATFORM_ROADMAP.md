# Unified Platform Roadmap
## AI-Assisted Game Asset Development Platform

**Date**: 2026-12-10  
**Version**: 1.0  
**Basis**: MASTER_ARCHITECTURE_AUDIT.md + OPEN_SOURCE_INTEGRATION_RESEARCH.md  
**Horizon**: 12 months (4 quarters)  
**Philosophy**: Three-track architecture (Sandbox → Standardized → Lifecycle) with immutable invariants

---

## 1. Vision Statement

Transform AutonomousPipeline from a **local asset processing pipeline** into a **unified AI-assisted Game Asset Development Platform** that:

- **Interoperates** with individually verified OpenAssetIO-enabled hosts; engine support is proven host-by-host
- **Discovers** external 3D assets from 9+ sources with license/cost awareness via MCP
- **Manages** assets through the existing Gallery and canonical asset service; selected version/pack UX is evaluated without Modelibr code reuse or assumed WebDAV sync
- **Orchestrates** multi-agent workflows for end-to-end asset production (concept → game-ready)
- **Verifies** every asset with evidence-based audit trail (build logs, renders, metrics)

---

## 2. Platform Capabilities Matrix

| Capability | Current State | Target State | Gap |
|------------|---------------|--------------|-----|
| **Asset Ingestion** | Read-only scanner + review API | Approved import only after separate gate | Intake workflow + existing FileOrganizer |
| **Asset Library** | Existing Gallery + central DB | Incremental review/version UX | Native Gallery enhancements; Modelibr reference only |
| **External Discovery** | None | 9-site search + license filter | FFloriani/assethub MCP |
| **3D Generation** | Hunyuan3D + MVAdapter (ComfyUI) | + FLUX, Wan, LTX-Video, Tripo | Workflow imports |
| **PBR/Texture** | Blender worker + ComfyUI | Automated UV, retopo, baking | GameForge-Harness patterns |
| **Cross-Engine Export** | Unity only | Unity + Godot 4 + Unreal 5 | OpenAIGamesDesigner adapters |
| **Semantic Search** | FTS5 + txtai + scene_bm25 | + OpenAssetIO trait queries | Trait indexing |
| **Agent Orchestration** | Single supervisor | Multi-agent team (Phase 8) | Skill framework + adapters |
| **Verification** | Audit trail + reprocess queue | Evidence-based (logs, video, metrics) | GameForge-Harness patterns |
| **Team Collaboration** | Local workflows | Evaluate explicit collaboration model | No Modelibr WebDAV dependency |
| **Observability** | Control Center basics | Distributed tracing + SLOs | Gate 6 |

---

## 3. Quarterly Roadmap

### Q1 2027 (Months 1-3): Foundation & Interoperability
**Theme**: "Connect Everything" — OpenAssetIO + MCP + Core Skills

| Week | Milestone | Deliverable | Owner | Verification |
|------|-----------|-------------|-------|--------------|
| 1-2 | **OpenAssetIO Host Feasibility** | Confirm a compatible host and a read-only Manager prototype | Core | Official harness passes against a disposable fixture |
| 2-3 | **FFloriani/assethub Sandbox** | Search-only isolated proof; no production config or auto-download | Core | Provider, token, license and cost checks are repeatable |
| 3-4 | **Toolkit Capability Review** | Map one reviewed OpenAIGamesDesigner tool to existing worker contracts | Agents | Selected capability passes isolated tests |
| 4-5 | **Engine Adapter Audit** | Inventory current engine exporters; no stub counted as support | Engines | Only implemented exporters pass fixture tests |
| 5-6 | **Identity/Metadata Mapping** | Map existing canonical fields to a minimal resolution trait subset | Search | Mapping verified against live schema and fixtures |
| 6-8 | **Workflow Import** | Port joshbarros/open-game-forge ComfyUI workflows to `workflows/` | 3D Gen | `blender_factory_worker` runs concept→sprite→animated |
| 8-10 | **Gate 5: Asset Quality & Relink** | Dry-run relink processing, audit enhancements | Quality | `supervisor.py --once` passes new relink checks |
| 10-12 | **Integration Testing** | End-to-end: ingest → OpenAssetIO publish → Blender import → Unity export | QA | 10 asset round-trip, zero data loss |

**Q1 Exit Criteria**:
- [ ] OpenAssetIO resolution-only prototype passes the official harness with one confirmed compatible host
- [ ] MCP asset search operational in agent workflows
- [ ] Skill framework executes template→debug cycle
- [ ] Three-engine export validated (Unity, Godot, Unreal)
- [ ] All 487+ tests passing (new tests added)

---

### Q2 2027 (Months 4-6): Gallery UX & Agent Team
**Theme**: "Edit & Orchestrate" — Existing Gallery Workflows + Multi-Agent Workflows

| Week | Milestone | Deliverable | Owner | Verification |
|------|-----------|-------------|-------|--------------|
| 13-14 | **Asset Library UX Decision** | Reproduce selected version/texture-set/pack workflows in existing Gallery; no Modelibr code reuse | UI/UX | Version/texture-set workflow PoC uses existing asset identity |
| 14-16 | **Gallery Asset Workflow v0.5** | Add approved editing/version workflow against existing central services | UI/UX | Gallery edit flow preserves existing asset IDs and audit history |
| 16-18 | **Preview Workflow** | Preserve existing preview contract; improve integrity, provenance and review UX | 3D Gen | Existing previews remain stable; no unsupported animated-preview dependency |
| 18-20 | **Collaboration Feasibility** | Evaluate a storage-neutral sync protocol without adding a second asset DB | Collab | Conflict and identity policy demonstrated on disposable fixtures |
| 20-22 | **Agent Team Framework** | `agent_team_orchestrator.py` — multi-agent DAG execution | Agents | 3-agent pipeline: concept → model → texture → review |
| 22-24 | **Skill Library v1** | 10+ skills: concept_art, hunyuan3d_shape, hunyuan3d_paint, uv_unwrap, pbr_bake, lod_gen, ucx_gen, unity_export, godot_export, unreal_export | Agents | Each skill runs independently + in pipeline |
| 24-26 | **Human-in-the-Loop** | Approval gates in agent DAG (pause for review, accept/reject) | Agents | Pipeline pauses at "texture review", resumes on accept |
| 26-28 | **Cost Tracking** | Per-asset GPU time, API calls, estimated $ in Control Center | Ops | Dashboard shows $/asset, daily budget alerts |
| 28-30 | **Gate 6: Service Reliability** | Circuit breakers, health checks, SLO dashboards | Reliability | 99.9% uptime over 7 days, auto-failover demo |
| 30-32 | **Integration Testing** | Full agent team produces game-ready asset set (10 assets) | QA | All 10 pass audit, export to 3 engines |

**Q2 Exit Criteria**:
- [ ] Existing Gallery supports approved asset edits/version history without a second database
- [ ] Collaboration protocol evaluated with identity and conflict rules; no sync writes until approved
- [ ] Agent team executes 5+ skill DAG with human gates
- [ ] Cost tracking visible in Control Center
- [ ] Service reliability SLOs defined and met

---

### Q3 2027 (Months 7-9): Intelligence & Automation
**Theme**: "Intelligent Automation" — ML-enhanced pipeline + Advanced Verification

| Week | Milestone | Deliverable | Owner | Verification |
|------|-----------|-------------|-------|--------------|
| 33-34 | **ML Category Classifier** | Replace rule-based `categories.py` with CLIP/BLIP fine-tune | ML | 95%+ accuracy on 1k test assets |
| 34-36 | **Auto-Retopology** | Integrate QuadRemesher/Instant Meshes via Blender worker | 3D Gen | High-poly → game-ready (<10k tris) auto |
| 36-38 | **UV Auto-Layout** | xatlas/Blender smart UV packing, seam minimization | 3D Gen | Zero overlapping UVs, <5% stretch |
| 38-40 | **Texture Synthesis** | ComfyUI workflows for PBR from single albedo (normal/rough/metal) | 3D Gen | Single albedo → full PBR set, artist approval |
| 40-42 | **Evidence-Based Verification** | GameForge-Harness patterns: build logs, renders, video per asset | QA | Audit record includes video + metrics |
| 42-44 | **Drift Detection** | Nightly audit compares DB vs filesystem, flags divergence | Lifecycle | Drift detected < 1 hour, auto-reprocess queued |
| 44-46 | **Predictive QA** | ML model predicts audit failure from asset features | ML | 80%+ precision on failure prediction |
| 46-48 | **Gate 7: UI/UX Polish** | Control Center redesign, Gallery enhancements, dark mode | UI/UX | User testing: 90% task success rate |
| 48-50 | **Documentation & SDK** | Public API docs, Python/TypeScript SDKs, plugin templates | DX | External dev builds OpenAssetIO manager in 1 hour |

**Q3 Exit Criteria**:
- [ ] ML classifier replaces rules with higher accuracy
- [ ] Auto-retopo + UV + texture synthesis pipeline operational
- [ ] Verification includes video evidence + metrics
- [ ] Drift detection catches 100% of manual DB edits
- [ ] Predictive QA reduces failed audits by 50%

---

### Q4 2027 (Months 10-12): Scale & Ecosystem
**Theme**: "Production Ready" — Multi-project, Team Features, Ecosystem

| Week | Milestone | Deliverable | Owner | Verification |
|------|-----------|-------------|-------|--------------|
| 49-50 | **Multi-Project Support** | Project isolation in DB, per-project config, shared asset pool | Core | 3 projects, independent + shared assets |
| 50-52 | **Team RBAC** | Roles (admin, artist, reviewer, viewer), asset-level permissions | Auth | Permission matrix enforced in API + UI |
| 52-54 | **Asset Marketplace Bridge** | Export/import standard bundles (OpenAssetIO + glTF + metadata) | Ecosystem | Bundle imports in Blender/Unity/Unreal |
| 54-56 | **CI/CD Integration** | GitHub Actions/GitLab CI for asset pipeline (test → audit → publish) | DevOps | PR builds asset, runs audit, publishes on merge |
| 56-58 | **Remote GPU Burst** | RunPod/AWS spot integration for ComfyUI overflow | Ops | Local GPU full → auto-burst to cloud, results sync |
| 58-60 | **Analytics Dashboard** | Asset velocity, quality trends, team productivity, cost/alloc | Analytics | Weekly report auto-generated, actionable |
| 60-62 | **Gate 8: Agent Team GA** | Full agent team production-ready, documented, supported | Agents | 30-day production run, zero critical bugs |
| 62-64 | **Release Hardening** | Migration scripts, rollback procedures, disaster recovery | Release | DR test: restore from backup < 30 min |
| 64-66 | **v1.0 Release** | Tagged release, changelog, migration guide, examples | All | All exit criteria met, docs complete |

**Q4 Exit Criteria**:
- [ ] Multi-project + RBAC operational
- [ ] Asset bundles interoperate with external DCCs
- [ ] CI/CD pipeline for assets validated
- [ ] Remote GPU burst tested under load
- [ ] v1.0 released with full documentation

---

## 4. Resource Allocation

| Role | Q1 | Q2 | Q3 | Q4 | Notes |
|------|----|----|----|----|-------|
| Core Platform Engineer | 1.0 | 1.0 | 1.0 | 1.0 | OpenAssetIO, MCP, DB, API |
| 3D Pipeline Engineer | 0.5 | 1.0 | 1.0 | 0.5 | Blender, ComfyUI, export |
| ML Engineer | 0.0 | 0.5 | 1.0 | 0.5 | Classifier, predictive QA |
| Agent/AI Engineer | 0.5 | 1.0 | 0.5 | 1.0 | Skills, orchestration, gateway |
| UI/UX Engineer | 0.0 | 1.0 | 1.0 | 0.5 | Gallery, Control Center, intake review UX |
| QA/Verification Engineer | 0.5 | 0.5 | 1.0 | 1.0 | Testing, evidence, drift |
| DevOps/Release Engineer | 0.0 | 0.0 | 0.5 | 1.0 | CI/CD, remote GPU, DR |
| **Total FTE** | **2.5** | **5.0** | **6.0** | **5.0** | Peak Q3 |

---

## 5. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| OpenAssetIO Manager complexity underestimated | Medium | High | Spike in Week 1, fallback to trait subset |
| Modelibr BSL-1.1 and separate PostgreSQL stack | Medium | High | Treat as workflow reference; legal/API review before any code or service reuse |
| GPL-3.0 ComfyUI-Manager compliance issue | Low | High | Legal review, document process boundary |
| Single RTX 5060 bottleneck at scale | High | Medium | Remote GPU burst (Q4), job prioritization |
| Agent team non-determinism | Medium | High | Deterministic seeds, evidence-based verification |
| DB migration complexity (3,131 assets) | Medium | High | Phased migration, dry-run, rollback tested |
| External API changes (OpenRouter, asset sites) | Medium | Low | Adapter pattern, circuit breakers, mock mode |

---

## 6. Success Metrics (KPIs)

| Metric | Baseline (Dec 2026) | Target (Dec 2027) |
|--------|---------------------|-------------------|
| **Asset Ingestion Rate** | Manual / batch | 100 assets/hour automated |
| **Audit Pass Rate** | ~85% | >98% (predictive QA) |
| **Cross-Engine Export Success** | Unity only | Unity + Godot + Unreal = 100% |
| **External Asset Discovery** | 0 | 50+ assets/month via reviewed MCP connector |
| **Agent Team Autonomy** | 0% | 80% of assets agent-produced |
| **Mean Time to Game-Ready** | ~4 hours | <30 minutes (auto-pipeline) |
| **GPU Utilization** | ~40% | >80% (burst + scheduling) |
| **Team Collaboration** | Single user | 5+ concurrent via WebDAV |
| **System Uptime** | N/A | 99.9% (SLO) |
| **Documentation Coverage** | Internal only | Public API + SDK + tutorials |

---

## 7. Dependencies & Prerequisites

### 7.1 Technical Prerequisites
- [ ] OpenAssetIO Python bindings stable (`pip install openassetio`)
- [ ] ComfyUI custom nodes updated (Hunyuan3D 2.1, MVAdapter latest)
- [ ] Ollama models: Llama3.1, Qwen2.5, CodeLlama (local privacy tier)
- [ ] RunPod/AWS account for remote GPU burst (Q4)

### 7.2 Organizational Prerequisites
- [ ] Team of 5+ engineers allocated (see Resource Allocation)
- [ ] Budget for cloud GPU burst (est. $200-500/month at scale)
- [ ] Legal review of GPL-3.0 ComfyUI-Manager boundary
- [ ] Stakeholder sign-off on 12-month roadmap

### 7.3 Infrastructure Prerequisites
- [ ] Dedicated build/CI machine (GitHub Actions self-hosted or GitLab Runner)
- [ ] Artifact storage for asset bundles (MinIO/S3, 500GB+)
- [ ] Monitoring stack (Prometheus + Grafana) for SLOs
- [ ] Backup/DR tested (weekly automated, monthly restore test)

---

## 8. Decision Log

| Date | Decision | Rationale | Alternatives Considered |
|------|----------|-----------|------------------------|
| 2026-12-10 | OpenAssetIO resolution-only feasibility spike | Establishes whether selected compatible DCC hosts can resolve central asset identities | Direct engine-specific adapters; no automatic all-host support assumed |
| 2026-12-10 | Modelibr as workflow reference only | Current repo is BSL-1.1 and PostgreSQL-backed; no embedded Godot integration approved | Feature parity in existing Gallery after license and architecture review |
| 2026-12-10 | FFloriani/assethub as MCP server | Native agent integration, license compliance | Custom scraper — reinventing wheel |
| 2026-12-10 | OpenAIGamesDesigner skill format | Aligns with Phase 8, MCP-native | Custom skill format — fragmentation |
| 2026-12-10 | GameForge-Harness verification patterns | Evidence-based audit, solver/evaluator separation | Extend existing audit — less rigorous |

---

## 9. Appendix: Phase Mapping to Legacy Plan

| Legacy Phase | New Quarter | Status |
|--------------|-------------|--------|
| Phase 1: Baseline & Compliance | Q1 (Weeks 1-2) | ✅ Done |
| Phase 2: Fixture Refresh + Tests | Q1 (Weeks 1-2) | ✅ Done |
| Phase 3: Unity LOD/UCX | Q1 (Weeks 1-2) | ✅ Done |
| Phase 4: Routing Hardening | Q1 (Weeks 1-2) | ✅ Done |
| Phase 5: Asset Quality/Relink | Q1 (Weeks 8-10) | 🔄 Gate 5 |
| Phase 6: Service Reliability | Q2 (Weeks 28-30) | 🔄 Gate 6 |
| Phase 7: UI/UX | Q2 (Weeks 13-20) + Q3 (Weeks 46-48) | 🔄 Gates 2/7 |
| Phase 8: Agent Team | Q2 (Weeks 20-26) + Q4 (Weeks 60-62) | 🔄 Gate 8 |

---

## 10. Next Actions (This Week)

1. [ ] **Sprint 0 Kickoff** — Assign owners, set up project board, define Done criteria
2. [ ] **OpenAssetIO Spike** — 2 days: implement minimal Manager, test with Blender addon
3. [ ] **MCP Integration** — Add FFloriani/assethub to `config.json`, test agent search
4. [ ] **Skill Framework Scaffold** — Extend `agent_model_runtime.py` with skill loader
5. [ ] **Gallery UX PoC** ? implement a selected version/texture-set workflow using existing asset identity; Modelibr remains reference-only.
6. [ ] **Workflow Audit** — Inventory joshbarros workflows, map to our `workflows/` structure
7. [ ] **Test Infrastructure** — Add OpenAssetIO compliance tests to CI pipeline

---

*This roadmap is a living document. Review and adjust at each quarter boundary based on velocity, learning, and stakeholder feedback.*
