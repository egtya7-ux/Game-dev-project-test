# ROUTING-A-001 — Routing Hardening Integration Review (Agent A)

Updated: 2026-12-10T16:31Z
Assigned worktree (only writable deliverable location): `G:\Games-dev\.kilo\worktrees\aquamarine-creek` (base `1372466`)
Source (read-only): `G:\Games-dev-work-routing-hardening` (branch `work/routing-hardening-20261208` @ `1372466`, uncommitted)
Main (read-only, untouched): `G:\Games-dev` (branch `main` @ `361f72a`, dirty working tree preserved)
No commit/push/reset/clean/stash performed anywhere. No whole-file overwrite of main router/gateway.

## 1. Verdict: do NOT cherry-pick/merge — apply the function-level package in §7

Cherry-pick/merge is unsafe as-is:
- Routing branch has **zero commits** (HEAD still `1372466`); all work is dirty tree (`M ai_router.py`, `M hybrid_gateway.py`, 690 ins/146 del) plus 3 untracked files.
- Main is **dirty on the same two files** (`M Assets/_Pipeline/ai_router.py`, `M AutonomousPipeline/hybrid_gateway.py`) plus divergent tests.
- `AutonomousPipeline/tools/routing_policy.py` already exists **untracked in main dirty** and is content-identical to the routing copy after line-ending normalization (SHA256 prefix `f6b91bf6ff16dcbc` both; LF 8526B vs CRLF 8761B). Blind copy would create a needless conflict.
- Main committed `1372466..361f72a` already changed `hybrid_gateway.py` (+129), `config.json`, `requirements.txt` (+2) and added pin tests; routing gateway diverges from both main361 and main-dirty.

Pure routing candidate vs main-dirty tests: **4/14 passed** (7 FAIL + 3 ERROR) — routing alone regresses main-dirty expectations. A merged candidate was therefore built and verified in this worktree (§5, §8).

## 2. Overlap / function map

| File | Base | Main361 committed | Main dirty | Routing wt | Merged candidate (this wt) |
|---|---|---|---|---|---|
| `tools/routing_policy.py` | absent | absent | present, identical-normalized | present (LF) | = routing (skip on main, §7 step 2) |
| `tools/cloud_catalog_updater.py` | absent | absent | absent | new (~36kB) | = routing (new file) |
| `Assets/_Pipeline/ai_router.py` | — | untouched | `force_local` fail-closed, `cooldown_until` | circuit/cooldown, `catalog_freshness`, `_sanitize_error_text`, `_write_audit_event`, privacy+budget gates, env-key renames | routing + main-dirty force-local/cooldown/secret expectations ported |
| `AutonomousPipeline/hybrid_gateway.py` | local-only pins | `parse_model_reference` local pins, `resource_class`, per-model circuit (dirty) | per-model circuit + budget blocking all | cloud pins, per-upstream circuit/cooldown, `BudgetGuard` remote-only, alerts | union: local pins delegate to `parse_model_reference`, cloud pins retained, per-model circuit added, localai-first + `resource_class` restored |
| Tests | — | `test_agent_model_runtime`, `test_phase2_*`, etc. | `test_ai_router_http_policy`, `test_ai_router_route_policy`, `test_hybrid_gateway` (+48) | `test_phase11_routing_hardening` (10 tests) | all suites pass together (39/39, §8) with ADAPT-1/ADAPT-2 |

Routing policy core (`routing_policy.py`, both copies): 429 honors `Retry-After`; 401/402/403 trip circuit immediately; 400/404/422 pass-through without penalty; 5xx/timeout bounded failover (primary + ≤1 secondary, deterministic, no blind round-robin); `local_only` privacy gate; `BudgetGuard` → `BUDGET_EXCEEDED`; secret redaction.

## 3. Decisions needing coordinator sign-off

### D1 — Provider-pin scope (RESOLVED in candidate as ADAPT-2, needs sign-off)
- Main361: gateway pin only `localai::`/`ollama::`; `test_agent_model_runtime.TestPinnedGatewayRouting.test_unknown_provider_prefix_is_rejected_before_any_upstream_call` expects `openrouter::model-a` → `400 INVALID_MODEL_ROUTE`.
- Routing: gateway also accepts `openrouter::`/`nvidia::`/`mistral::` exact pins, no cross-provider fallback (phase11 tests 07/08 depend on this).
- Cannot both pass verbatim. **Candidate resolution:** supervisor-side `parse_model_reference` stays local-only (unchanged); gateway keeps cloud pins; the main361 test is adapted to a truly unknown prefix (`mysteryprovider::model-a`) — see `patch/adapted_test_agent_model_runtime_d1.patch`. **Coordinator must approve ADAPT-2 before applying it to main.** Alternative (reject cloud pins at gateway) deletes the routing feature and phase11 07/08.

### D3 / ADAPT-1 — Budget semantics (RESOLVED in candidate)
Main-dirty gateway budget blocks *all* upstreams incl. local; routing checks budget per remote iteration only. Candidate keeps **remote-only** budget plus a `budget` property alias to `budget_guard`. Main-dirty budget test adapted to a configured `openrouter_cloud` upstream (`patch/adapted_test_hybrid_gateway_vs_main_dirty.patch`), asserting no upstream call on `BUDGET_EXCEEDED`.

## 4. Merged-candidate changes (vs pure routing source)

`AutonomousPipeline/hybrid_gateway.py` (`patch/merged_vs_routing_hybrid_gateway.patch`, 10kB — the only delta a reviewer must eyeball):
- Import `parse_model_reference`; `_parse_gateway_model_pin` delegates `localai`/`ollama` validation to it; cloud prefixes keep routing map.
- Upstreams reordered localai-first (main-dirty expectation `picked[0].kind == "localai_ram"`), `resource_class` from `LOCALAI_RESOURCE_CLASS`/`OLLAMA_RESOURCE_CLASS` env (default `gpu`).
- Per-model circuit: `_model_circuit_open_until`/`_model_consec_failures`, `is_model_circuit_open`, `record_model_success/failure`; `_apply_error_classification(..., model_id)` records per-model only for rate-limit/record-failure classes (400 client errors never penalize — preserves phase11 test_03); pinned per-model-open returns `503 ALL_MODEL_CIRCUITS_OPEN` before `PINNED_PROVIDER_UNAVAILABLE`; unpinned candidates filtered per-model; success clears per-model state.
- `budget` property alias (get/set) → `budget_guard`.

`Assets/_Pipeline/ai_router.py` (`patch/merged_vs_routing_ai_router.patch`, 4.6kB):
- HTTP safe error now includes sanitized upstream text: `{pname}({model_id}):HTTP {code}: {err}` (secret test expects `REDACTED`).
- Auth/billing circuit trip also sets `cooldown_until = now + circuit_breaker_seconds` (600s default; main-dirty expects `> now+590`).
- `force_route="local"` fail-closed block ported from main-dirty, using `_write_audit_event`: GPU-lock/low-RAM/Ollama-offline gates → `FORCED_LOCAL_ROUTE_FAILED`; unregistered local model → `FORCED_LOCAL_MODEL_UNAVAILABLE`; local execution error → `FORCED_LOCAL_ROUTE_FAILED`. Cloud is never called in these paths.

Tests in candidate: `test_hybrid_gateway.py` ADAPT-1; `test_agent_model_runtime.py` ADAPT-2. Copied main361-only files (`tools/agent_model_runtime.py`, `tests/test_agent_model_runtime.py` base version) were validation scaffolding in this base worktree — **already on main361, exclude from patch application**.

## 5. Risks / incompatibilities to check at integration time

1. **Env-key renames (routing `ai_router.py`):** `mistral-vibe`: `MISTRAL_API_KEY` → `MISTRAL_VIBE_API_KEY`; `workers-ai`: `CLOUDFLARE_API_TOKEN` → `CLOUDFLARE_WORKERS_AI_API_TOKEN`. Confirm main `.env` keys before applying; otherwise those providers silently lose keys.
2. **NVIDIA/Gemini model naming** changed in routing pool (catalog `verified_models` compatibility unverified against live catalog). Verified only via mock HTTP (phase11 test_09/10).
3. **`cloud_catalog_updater.py`** hardcodes `MAIN_GEMINI_KEY_FILE = G:\Games-dev\Assets\_Pipeline\.gemini_key` and probes 7 external providers, writing `Assets/_Pipeline/hermes_cloud_catalog.json` atomically. **Do not run live without approval** (external HTTP + catalog write). Static secret scan of routing catalog: no `sk-`/`nvapi-`/`AIza`/account-id patterns found.
4. **Relative `PIPE_DIR`** in routing gateway (`PROJECT_ROOT.parent/Assets/_Pipeline`) replaces hardcoded `G:\Games-dev\...` — correct for worktrees, verify main layout assumption.
5. **`HybridAIRouter()` default cache** `PIPE/ai_cache.db` creates a DB in whatever worktree runs tests (observed; artifact removed from this worktree).
6. **Config/deps:** routing code is stdlib-only, no new dependency. Main committed `config.json` adds `vision_qa_provider: "ollama"`; main `requirements.txt` +2 committed (inferred `piexif`/`ImageHash`), dirty +`trimesh` — untouched by this package.
7. `StudioAICache(db_path=...)` already existed in main — compatible.

## 6. What was NOT touched
`knowledge.db`, assets, previews, `control_center.py`, ComfyUI, main worktree, routing worktree (read-only). Generated `studio_audit.jsonl`/`ai_cache.db` in this worktree were removed after testing.

## 7. Application guide (coordinator, on main — in order)

Prerequisite: main working tree must be clean first (coordinator commits or stashes main-dirty changes — out of scope here). Then, from `G:\Games-dev`:

1. `git apply patch/new_cloud_catalog_updater.patch patch/new_test_phase11_routing_hardening.patch`
2. `routing_policy.py`: if main-dirty copy was committed, **skip** (identical normalized). Else `git apply patch/new_routing_policy.patch`.
3. Gateway: `git apply patch/merged_vs_main_dirty_hybrid_gateway.patch` (or transplant only the §4 functions — never whole-file overwrite without diffing `merged_vs_main361_hybrid_gateway.patch`).
4. Router: `git apply patch/merged_vs_main_dirty_ai_router.patch` (same caution; `merged_vs_routing_ai_router.patch` shows the small merged delta).
5. Tests: `git apply patch/adapted_test_hybrid_gateway_vs_main_dirty.patch` and, **only after D1 sign-off**, `patch/adapted_test_agent_model_runtime_d1.patch`. Add `tests/test_ai_router_http_policy.py` + `tests/test_ai_router_route_policy.py` from main-dirty (already present there).
6. Verify env keys (§5.1) before restarting gateway/router services.
7. Run verification (§8 commands) on main; require exit `0` before claiming integration.

Base-reference diffs already in worktree root: `routing_ai_router_vs_base.patch`, `routing_hybrid_vs_base.patch`, `main361_hybrid_vs_base.patch`, `main_dirty_vs_361.patch`.

## 8. Verification evidence (fresh runs, project venv)

Venv: `G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe`, workdir = assigned worktree.

- Pure routing candidate, phase11 only: **10/10 passed** (earlier run).
- Pure routing vs main-dirty suites: **4/14 passed** (7 FAIL + 3 ERROR) — motivates merged candidate.
- **Merged candidate final run (2026-12-10T16:31Z):**
  `python -m unittest AutonomousPipeline.tests.test_phase11_routing_hardening AutonomousPipeline.tests.test_ai_router_http_policy AutonomousPipeline.tests.test_ai_router_route_policy AutonomousPipeline.tests.test_hybrid_gateway AutonomousPipeline.tests.test_agent_model_runtime.TestPinnedGatewayRouting AutonomousPipeline.tests.test_phase2_routing_and_worker`
  → **Ran 39 tests — OK, EXIT=0.**
- `test_agent_model_runtime.py` full file in this *base* worktree: 19/24 pass; 4 failures are pre-existing base-vs-361 gaps unrelated to routing (`run_3d_team.require_provider_runtime` and `supervisor.is_gateway_reachable` missing at base, provider-qualified builder diffs) and 1 was D1, fixed by ADAPT-2 (`TestPinnedGatewayRouting` 6/6). Full-file pass is expected only on main361 tree where those files exist.

Note: PowerShell wraps stderr as `NativeCommandError` in captured output; `$LASTEXITCODE=0` and unittest `OK` are the evidence.
