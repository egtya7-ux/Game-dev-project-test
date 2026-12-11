"""Concrete task handlers for subagents (Phase 8 full implementation)."""
from __future__ import annotations
from typing import Any, Callable, Dict

from tools.studio_contracts import normalize_job_record
from agents.orchestrator.task import TaskRecord

HANDLERS: Dict[str, Callable[[TaskRecord], Any]] = {}


def register(name: str):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco


@register("inbox_curator")
def inbox_curator(t: TaskRecord) -> dict:
    from tools.studio_tools import scan_inbox_status
    return {"status": scan_inbox_status()}


@register("asset_catalog_researcher")
def asset_catalog_researcher(t: TaskRecord) -> dict:
    from tools.unified_catalog.search import unified_search
    q = t.metadata.get("query", "")
    return unified_search(q, limit=t.metadata.get("limit", 20))


@register("gameplay_qa_engineer")
def gameplay_qa_engineer(t: TaskRecord) -> dict:
    from tools.studio_tools import get_studio_health
    return {"health": get_studio_health()}


@register("docs_maintainer")
def docs_maintainer(t: TaskRecord) -> dict:
    from tools.studio_tools import update_work_log
    return {"logged": update_work_log(t.metadata.get("message", "orchestrator task"))}


@register("unity_engine_integrator")
def unity_engine_integrator(t: TaskRecord) -> dict:
    from tools.engine_qa.adapters import run_unity_qa
    return run_unity_qa(t.metadata.get("asset_id", "unknown"), t.metadata.get("project_path", "")).to_dict()


@register("godot_engine_integrator")
def godot_engine_integrator(t: TaskRecord) -> dict:
    from tools.engine_qa.adapters import run_godot_qa
    return run_godot_qa(t.metadata.get("asset_id", "unknown"), t.metadata.get("project_path", "")).to_dict()


@register("unreal_engine_integrator")
def unreal_engine_integrator(t: TaskRecord) -> dict:
    from tools.engine_qa.adapters import run_unreal_qa
    return run_unreal_qa(t.metadata.get("asset_id", "unknown"), t.metadata.get("project_path", "")).to_dict()


def get_handler(name: str):
    return HANDLERS.get(name)
