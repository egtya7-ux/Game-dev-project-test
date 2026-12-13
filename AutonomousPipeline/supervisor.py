"""
AutonomousPipeline Supervisor
=============================
Built on google-antigravity (0.1.24) + LocalOpenAIAgentConfig (Ollama) / Gemini.
Supports:
  --once    Run a single supervisor health/orchestration cycle and exit.
  --daemon  Run 24/7 loop with PID lock, rotating logs, and structured JSONL audit.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google.antigravity import Agent, LocalOpenAIAgentConfig, types
from google.antigravity.hooks import policy

from agents.subagents import build_subagents
from tools.compliance_gate import GATE_FUNCTION_TEXT, audit_all_agents_and_quarantine
from tools.agent_model_runtime import (
    is_gateway_reachable,
    resolve_configured_agent_routing,
    unavailable_model_labels,
)
from tools.inbox_policy import inbox_auto_processing_enabled
from tools.external_asset_catalog import search_external_asset_catalog
from tools.studio_tools import (
    get_studio_health,
    run_legacy_pipeline_step,
    run_studio_maintenance_cycle,
    scan_inbox_status,
    update_work_log,
)

PROJECT_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = PROJECT_ROOT / "config.json"


def load_config() -> dict[str, Any]:
    load_dotenv(PROJECT_ROOT / ".env")
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    if os.getenv("OLLAMA_BASE_URL"):
        cfg["models"]["base_url"] = os.environ["OLLAMA_BASE_URL"]
    if os.getenv("SUPERVISOR_MODEL"):
        cfg["models"]["supervisor_model"] = os.environ["SUPERVISOR_MODEL"]
    if os.getenv("SUPERVISOR_PROVIDER"):
        cfg["models"]["supervisor_provider"] = os.environ["SUPERVISOR_PROVIDER"]
    if os.getenv("CYCLE_INTERVAL_SECONDS"):
        cfg["runtime"]["cycle_interval_seconds"] = int(os.environ["CYCLE_INTERVAL_SECONDS"])
    return cfg


def setup_logging(cfg: dict[str, Any]) -> logging.Logger:
    log_file = PROJECT_ROOT / cfg["runtime"]["log_file"]
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("AutonomousPipeline")
    logger.setLevel(getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO))
    logger.handlers.clear()

    fmt = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")

    file_handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    if sys.stdout is not None:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(fmt)
        logger.addHandler(stream_handler)

    return logger


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_pid_lock(lock_path: Path) -> bool:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if _pid_is_alive(old_pid):
                return False
        except Exception:
            pass
    lock_path.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_pid_lock(lock_path: Path) -> None:
    try:
        if lock_path.exists() and lock_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            lock_path.unlink()
    except Exception:
        pass


def write_status_and_audit(cfg: dict[str, Any], cycle_result: dict[str, Any]) -> None:
    audit_path = PROJECT_ROOT / cfg["runtime"]["audit_file"]
    status_path = PROJECT_ROOT / cfg["runtime"]["status_file"]
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    with open(audit_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(cycle_result, ensure_ascii=False, default=str) + "\n")

    status_path.write_text(
        json.dumps(cycle_result, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def _json_for_prompt(payload: Any) -> str:
    """Serialize tool snapshots containing pathlib values into model-safe JSON."""
    return json.dumps(payload, ensure_ascii=False, default=str)


async def _chat_response_summary(chat_resp: Any) -> str:
    """Drain the SDK's async text accessor and cap the stored summary."""
    return (await chat_resp.text())[:1000]


def build_supervisor_agent(cfg: dict[str, Any]) -> Agent:
    routing = resolve_configured_agent_routing(cfg)
    if routing["requires_gateway"] and not is_gateway_reachable():
        raise RuntimeError(
            "Provider-qualified Supervisor/Subagent models require Hybrid Gateway at "
            "http://127.0.0.1:8788/v1; refusing an unpinned direct-provider fallback."
        )
    subagents = build_subagents(cfg)
    model_cfg = cfg["models"]
    paths = cfg["paths"]

    system_instructions = (
        "You are the AutonomousPipeline Supervisor for G:\\Games-dev.\n"
        "Coordinate asset studio health, inbox curation, and decoupled workflows safely.\n"
        "NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE\n"
        f"{GATE_FUNCTION_TEXT}\n"
        "Mandatory Skills: verification-before-completion, agent-memory-systems, "
        "using-superpowers, agy-customizations, agent-tool-builder, ai-agent-tool-routing.\n"
        "Rules:\n"
        "1. Always inspect get_studio_health() and scan_inbox_status() before taking action.\n"
        "2. Never run GPU-heavy scripts if gpu_lock_present is True.\n"
        "3. Never process or reorganize inbox contents unless workflows.auto_run_inbox_on_new_items is explicitly true.\n"
        "4. Use search_external_asset_catalog(query, kind, engine) for external CC0 discovery; this is metadata-only and never downloads or imports assets.\n"
        "5. Log meaningful actions with update_work_log().\n"
    )

    agent_config = LocalOpenAIAgentConfig(
        model=routing["supervisor_model"],
        base_url=routing["base_url"],
        system_instructions=system_instructions,
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            # Explicit allowlist: the previous legacy keyword arguments were
            # ignored by this SDK version, leaving powerful default tools active.
            # Supervisor needs delegation and turn completion only; project
            # access is through the audited custom tools registered below.
            enabled_tools=[
                types.BuiltinTools.INVOKE_SUBAGENT,
                types.BuiltinTools.FINISH,
            ],
        ),
        tools=[
            get_studio_health,
            scan_inbox_status,
            search_external_asset_catalog,
            run_studio_maintenance_cycle,
            run_legacy_pipeline_step,
            update_work_log,
        ],
        subagents=subagents,
        policies=[policy.allow_all()],
        workspaces=[paths["assets_root"], str(PROJECT_ROOT)],
    )
    return Agent(agent_config)


def _supervisor_llm_eligibility(
    cfg: dict[str, Any],
    health: dict[str, Any],
    *,
    use_llm: bool,
) -> tuple[bool, str | None]:
    """Use live provider/model readiness for pinned routes; preserve legacy Ollama gating."""
    if not use_llm:
        return False, "disabled_by_flag"
    try:
        routing = resolve_configured_agent_routing(cfg)
    except ValueError as exc:
        return False, "invalid_model_configuration:" + str(exc)
    if not routing["requires_gateway"]:
        if health.get("ollama_alive"):
            return True, None
        return False, "legacy_configured_provider_not_ready"

    if not is_gateway_reachable():
        return False, "hybrid_gateway_unavailable"
    missing = unavailable_model_labels(routing["selections"])
    if missing:
        return False, "configured_models_not_available:" + ",".join(missing)
    return True, None


async def run_supervisor_cycle(cfg: dict[str, Any], logger: logging.Logger, use_llm: bool = True) -> dict[str, Any]:
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    health = get_studio_health()
    inbox = scan_inbox_status()
    llm_allowed, llm_skip_reason = _supervisor_llm_eligibility(cfg, health, use_llm=use_llm)

    try:
        routing_snapshot = resolve_configured_agent_routing(cfg)
        route_label = "provider_pinned" if routing_snapshot["requires_gateway"] else "legacy"
    except ValueError as exc:
        routing_snapshot = None
        route_label = "invalid_model_configuration"

    result: dict[str, Any] = {
        "started_at": started_at,
        "finished_at": None,
        "status": "OK",
        "health": health,
        "inbox_count": inbox.get("count", 0),
        "agent_summary": None,
        "llm_route": route_label,
    }
    if routing_snapshot and routing_snapshot["requires_gateway"]:
        result["selected_models"] = [
            item["qualified_model"] for item in routing_snapshot["selections"]
        ]

    if llm_allowed:
        try:
            agent = build_supervisor_agent(cfg)
            async with agent:
                inbox_auto_enabled = inbox_auto_processing_enabled(cfg)
                inbox_directive = (
                    "Inbox automation is explicitly enabled in config; process only through approved tools and respect all safety gates. "
                    if inbox_auto_enabled
                    else "Inbox automation is DISABLED. Do not call fast_pipeline.py, master_pipeline.py, or any inbox-mutating workflow. Report detected items and wait for human approval. "
                )
                prompt = (
                    f"Studio health snapshot: {_json_for_prompt(health)}. "
                    f"Inbox snapshot: {_json_for_prompt(inbox)}. "
                    f"{inbox_directive}"
                    "Summarize status concisely."
                )
                chat_resp = await agent.chat(prompt)
                await asyncio.wait_for(
                    chat_resp.resolve(),
                    timeout=cfg["models"].get("timeout_seconds", 120),
                )
                result["agent_summary"] = await _chat_response_summary(chat_resp)
        except Exception as exc:
            logger.warning("Supervisor LLM turn skipped/fallback (%s); deterministic checks completed.", exc)
            result["agent_summary"] = f"LLM_FALLBACK: {exc}"
    else:
        if llm_skip_reason:
            result["llm_skip_reason"] = llm_skip_reason
        maint = run_studio_maintenance_cycle()
        result["maintenance_cycle"] = maint
        result["agent_summary"] = f"Deterministic maintenance cycle completed (status={maint.get('status')})."

    result["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    write_status_and_audit(cfg, result)
    logger.info(
        "Cycle finished | status=%s | llm_route=%s | llm_skip=%s | ollama=%s | gallery=%s | inbox=%d",
        result["status"],
        result["llm_route"],
        result.get("llm_skip_reason"),
        health.get("ollama_alive"),
        health.get("gallery_alive"),
        result["inbox_count"],
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Games-dev AutonomousPipeline Supervisor")
    parser.add_argument("--once", action="store_true", help="Run a single cycle and exit")
    parser.add_argument("--no-llm", action="store_true", help="Run deterministic checks without LLM call")
    parser.add_argument("--daemon", action="store_true", help="Run continuously 24/7")
    args = parser.parse_args()

    cfg = load_config()
    logger = setup_logging(cfg)

    gate = audit_all_agents_and_quarantine(PROJECT_ROOT)
    if not gate["passed"]:
        logger.error("Admission Gate FAILED; refusing to start: %s", gate["violations"])
        return 1

    lock_path = PROJECT_ROOT / cfg["runtime"]["single_instance_lock"]

    if not acquire_pid_lock(lock_path):
        logger.warning("Another AutonomousPipeline Supervisor instance is already running. Exiting.")
        return 0

    stop_requested = False

    def _handle_stop(signum, frame):
        nonlocal stop_requested
        stop_requested = True
        logger.info("Shutdown signal (%s) received. Finishing current cycle...", signum)

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    logger.info("AutonomousPipeline Supervisor started (PID=%d).", os.getpid())
    consecutive_errors = 0
    interval = int(cfg["runtime"]["cycle_interval_seconds"])

    try:
        while not stop_requested:
            try:
                asyncio.run(run_supervisor_cycle(cfg, logger, use_llm=not args.no_llm))
                consecutive_errors = 0
            except Exception as exc:
                consecutive_errors += 1
                logger.exception("Cycle error (%d): %s", consecutive_errors, exc)
                if consecutive_errors >= int(cfg["runtime"]["max_consecutive_errors"]):
                    logger.error("Max consecutive errors reached. Pausing for backoff.")
                    time.sleep(int(cfg["runtime"]["error_backoff_seconds"]))
                    consecutive_errors = 0

            if args.once or not args.daemon:
                break

            for _ in range(interval):
                if stop_requested:
                    break
                time.sleep(1)
    finally:
        release_pid_lock(lock_path)
        logger.info("AutonomousPipeline Supervisor stopped cleanly.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
