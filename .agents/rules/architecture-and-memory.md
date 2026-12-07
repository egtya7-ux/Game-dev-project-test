# Architecture & Three-Track Rules (`.agents/rules/architecture-and-memory.md`)

1. **Documentation Discipline (7 Authoritative Files Only):**
   - NEVER create ad-hoc `.md` files. Update only the 7 authoritative files listed in `AGENTS.md` (`AGENTS.md`, `README.md`, `SYSTEM_TOOLS_INDEX.md`, `docs/ARCHITECTURE_AND_GOVERNANCE.md`, `docs/ROADMAP_AND_TEMPLATES.md`, `CHANGELOG.md`, `docs/memory/MAIN_AGENT_LOG.md`).
2. **Sandbox & R&D (`G:\Games-dev\Sandbox\`):**
   - All experiments MUST use triple-naming: `[ExperimentOrFeature][TargetProject][CategoryOrStage]`.
   - Log new ideas in `G:\Games-dev\docs\ROADMAP_AND_TEMPLATES.md`.
3. **Master Template & Lifecycle Gates (`docs/ARCHITECTURE_AND_GOVERNANCE.md` + `docs/ROADMAP_AND_TEMPLATES.md`):**
   - New modules organize into `scripts/`, `tools/`, `tests/`, `config/` with zero root-level clutter.
   - `L0_Sandbox` -> `L1_Validated` -> `L2_Integrated` -> `L3_Production`.
   - `tests/test_arch_audit.py` MUST pass (`0` cycles, `0` unimported stubs/duplicates, `0` intrusive daemon imports) before promotion.
