# Mandatory Skills & Subagent Creation Contract (`.agents/rules/mandatory-skills.md`)

When creating any new subagent (`AutonomousPipeline/agents/subagents.py` or `invoke_subagent`) or automation tool (`AutonomousPipeline/tools/`):

1. **`verification-before-completion` (Verbatim Injection Required):**
   - `NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE.`
   - Never report `OK`, `pass`, or `complete` without running the exact verification command in the current turn and observing exit code `0`.
2. **`agent-memory-systems`:**
   - Master state lives in `docs/memory/MAIN_AGENT_LOG.md`.
   - Per-subagent state lives in `docs/memory/subagents/<subagent_name>.md`.
   - Record `timestamp`, `status`, and `evidence` on every update.
3. **`using-superpowers` & `agy-customizations`:**
   - Load matching skills before planning or writing code; keep project rules in `.agents/rules/`.
4. **`agent-tool-builder` & `ai-agent-tool-routing`:**
   - Every tool function must have explicit Python type hints, a clear docstring, bounded `timeout` (<= 600s), and allowlist validation (`workflows.allowed_legacy_scripts`).
   - Do not expose duplicate/ambiguous tool names.
