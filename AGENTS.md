# AGENTS.md — Mandatory Studio Constitution (`G:\Games-dev`)

Every AI coding agent, subagent, or automation tool operating in `G:\Games-dev` MUST obey this constitution.

## 1. Documentation Discipline & Authoritative 7-File Map (MANDATORY)
**Single Source of Truth Rule:** NEVER create ad-hoc, duplicate, or session-specific `.md` files in the root, `Assets/`, or `Assets/_Pipeline/`. When adding a tool, changing architecture, recording a milestone, or updating priorities, update ONLY the corresponding file from the **7 authoritative files** below:

| # | Authoritative File | Load When (Trigger Branch) |
| :-: | :--- | :--- |
| **1** | `G:\Games-dev\AGENTS.md` *(+ `.agents/rules/`)* | Always loaded — invariants, verification law, safety limits. |
| **2** | `G:\Games-dev\README.md` | Starting services, checking ports, or onboarding. |
| **3** | `G:\Games-dev\SYSTEM_TOOLS_INDEX.md` | Adding, modifying, or tracing any script, API endpoint, or external tool. |
| **4** | `G:\Games-dev\docs\ARCHITECTURE_AND_GOVERNANCE.md` | Changing Three-Track structure, Hybrid AI routing, RTX 5060 limits, security, or domain glossary. |
| **5** | `G:\Games-dev\docs\ROADMAP_AND_TEMPLATES.md` | Planning new tracks, creating SDK Station Agents, or logging Sandbox/quarantine items. |
| **6** | `G:\Games-dev\CHANGELOG.md` | Recording releases, migrations, or structural cleanups. |
| **7** | `G:\Games-dev\docs\memory\MAIN_AGENT_LOG.md` *(+ `docs\memory\subagents\`)* | Persisting verified run results (Semantic / Episodic / Procedural memory). |

*(Historical/archived docs live in `docs/_archive_docs/` and are read-only archive — never load them by default. Visual maps: `Assets\ARCHITECTURE_VISUAL.html`, `docs\PROJECT_ARCHITECTURE_EXPLAINER.html`.)*

## 2. Verification Before Completion (MANDATORY VERBATIM RULE)
Every agent, subagent, and generated automation script MUST enforce `verification-before-completion` verbatim:

```text
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

BEFORE claiming any status or expressing satisfaction:
1. IDENTIFY: What command proves this claim?
2. RUN: Execute the FULL command (fresh, complete)
3. READ: Full output, check exit code, count failures
4. VERIFY: Does output confirm the claim?
   - If NO: State actual status with evidence
   - If YES: State claim WITH evidence
5. ONLY THEN: Make the claim
Skip any step = lying, not verifying
```

## 3. Mandatory Skills When Creating Subagents or Automation Tools
Whenever creating, configuring, or launching a new subagent or automation tool, apply:
1. **`verification-before-completion`**: Embed the verbatim Iron Law and Gate Function above into system instructions and source checks (`compliance_gate.py`).
2. **`agent-memory-systems`**: Separate Semantic, Episodic, and Procedural records in `docs/memory/MAIN_AGENT_LOG.md` and `docs/memory/subagents/<name>.md` without deleting history.
3. **`using-superpowers` & `agy-customizations`**: Load relevant skills before acting; place custom rules/skills in `.agents/`.
4. **`agent-tool-builder`**: Define explicit type/JSON schemas, bounded timeouts, retry classification, and allowlisted routing.

## 4. Runtime, Safety Limits & Verification Gates
- **Services:** Gallery `http://127.0.0.1:8765/GALLERY.html` | Control Center `http://127.0.0.1:8787/` | Hybrid Gateway `http://127.0.0.1:8788/` | ComfyUI `http://127.0.0.1:8188/` | Ollama `11434`.
- **Environments:** SDK (`AutonomousPipeline\.venv\Scripts\python.exe`, Python 3.11, `google-antigravity>=0.1.24`, `protobuf>=7.35`); GPU AI (`Tools\ComfyUI\.venv\Scripts\python.exe`, PyTorch `2.7.1+cu128`).
- **Verification Commands (Exit Code `0` Required):**
  - Full test suite: `G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe -m unittest discover -s G:\Games-dev\AutonomousPipeline\tests -v`
  - Single supervisor cycle: `G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe G:\Games-dev\AutonomousPipeline\supervisor.py --once --no-llm`
- **Hardware & Data Invariants:**
  - **Single GPU Job (`RTX 5060 8GB`):** Never run Blender, ComfyUI GPU inference, and local Ollama GPU models concurrently (`Assets\_Pipeline\gpu.lock`); call `POST http://127.0.0.1:8188/free` after ComfyUI runs.
  - **Unity Isolation:** Keep `Unity Editor` (`7800`) stopped during Blender/GPU tasks.
  - **DB & File Safety:** Read `knowledge.db` with `?mode=ro`, write via `studio_core.get_db_connection()` (WAL). Never overwrite original `.fbx/.blend/.obj/.glb` source files, never touch `*.crdownload`, never modify `manual_user_locked=1`, and never paste raw API keys into docs/code.
  - **Visual QA & Materials:** Preserve valid embedded artist textures; never smear generic PBR packs onto untextured models; visually inspect rendered samples before claiming visual fixes.

## 5. Companion Rules
- [mandatory-skills.md](file:///G:/Games-dev/.agents/rules/mandatory-skills.md)
- [architecture-and-memory.md](file:///G:/Games-dev/.agents/rules/architecture-and-memory.md)
