"""Tests for orchestrator engine."""
import sys
sys.path.insert(0, "AutonomousPipeline")
from agents.orchestrator.engine import OrchestratorEngine
from agents.orchestrator.task import TaskRecord, TaskStatus, compute_input_hash

def test_run_task_success():
    e = OrchestratorEngine(max_workers=2)
    r = TaskRecord(task_id="t1", name="x", agent="docs_maintainer", input_hash=compute_input_hash({"a":1}))
    out = e.run_task(r, lambda t: "ok")
    assert out.status == TaskStatus.DONE

def test_duplicate_blocked():
    e = OrchestratorEngine(max_workers=2)
    r1 = TaskRecord(task_id="t2", name="x", agent="docs_maintainer", input_hash=compute_input_hash({"b":2}))
    e.run_task(r1, lambda t: "ok")
    r2 = TaskRecord(task_id="t2", name="x", agent="docs_maintainer", input_hash=compute_input_hash({"b":2}))
    out2 = e.run_task(r2, lambda t: "ok2")
    assert out2.status == TaskStatus.BLOCKED

def test_route():
    e = OrchestratorEngine()
    assert e.route("docs_maintainer") == "docs"
    assert e.route("unknown_agent") == "general"

def test_retry_on_failure():
    e = OrchestratorEngine(max_workers=2)
    r = TaskRecord(task_id="t3", name="x", agent="docs_maintainer", input_hash=compute_input_hash({"c":3}), max_attempts=2)
    calls = {"n": 0}
    def fail_then_ok(t):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("boom")
        return "ok"
    out = e.run_task(r, fail_then_ok)
    assert out.status == TaskStatus.DONE
    assert out.attempts == 2


def test_dispatch_uses_registered_handler_without_side_effects(monkeypatch):
    from agents.orchestrator import runners
    e = OrchestratorEngine()
    calls = []
    monkeypatch.setitem(runners.HANDLERS, "docs_maintainer", lambda task: calls.append(task.task_id) or {"ok": True})
    r = TaskRecord(task_id="dispatch-1", name="dispatch", agent="docs_maintainer", input_hash="dispatch-hash")
    out = e.dispatch_task(r)
    assert out.status == TaskStatus.DONE
    assert calls == ["dispatch-1"]


def test_dispatch_blocks_unknown_agent_and_unimplemented_route():
    e = OrchestratorEngine()
    unknown = TaskRecord(task_id="dispatch-unknown", name="x", agent="not_an_agent", input_hash="u")
    missing = TaskRecord(task_id="dispatch-missing", name="x", agent="game_design_lead", input_hash="m")
    assert e.dispatch_task(unknown).status == TaskStatus.BLOCKED
    assert "unknown agent route" in unknown.error
    assert e.dispatch_task(missing).status == TaskStatus.BLOCKED
    assert "no registered handler" in missing.error


def test_resource_budget_blocks_overcommit_and_releases_after_handler_failure():
    e = OrchestratorEngine(resource_cap_mb=100)
    too_large = TaskRecord(task_id="resource-large", name="x", agent="docs_maintainer", input_hash="large", metadata={"resource_mb": 101})
    assert e.run_task(too_large, lambda t: "must not run").status == TaskStatus.BLOCKED
    assert "exceeds cap" in too_large.error

    failing = TaskRecord(task_id="resource-fail", name="x", agent="docs_maintainer", input_hash="fail", max_attempts=1, metadata={"resource_mb": 80})
    assert e.run_task(failing, lambda t: (_ for _ in ()).throw(RuntimeError("expected"))).status == TaskStatus.FAILED
    succeeding = TaskRecord(task_id="resource-after", name="x", agent="docs_maintainer", input_hash="after", metadata={"resource_mb": 80})
    assert e.run_task(succeeding, lambda t: "ok").status == TaskStatus.DONE
    assert e._reserved_mb == 0


def test_resource_budget_rejects_invalid_declaration():
    e = OrchestratorEngine(resource_cap_mb=100)
    r = TaskRecord(task_id="resource-invalid", name="x", agent="docs_maintainer", input_hash="invalid", metadata={"resource_mb": "unknown"})
    assert e.run_task(r, lambda t: "must not run").status == TaskStatus.BLOCKED
    assert "invalid resource_mb" in r.error


def test_resource_reservation_released_when_initial_ledger_write_fails(monkeypatch):
    import pytest
    import agents.orchestrator.engine as engine_module
    e = OrchestratorEngine(resource_cap_mb=100)
    r = TaskRecord(task_id="resource-ledger-fail", name="x", agent="docs_maintainer", input_hash="ledger", metadata={"resource_mb": 75})
    monkeypatch.setattr(engine_module, "append_ledger", lambda record: (_ for _ in ()).throw(OSError("ledger unavailable")))
    with pytest.raises(OSError, match="ledger unavailable"):
        e.run_task(r, lambda t: "must not run")
    assert e._reserved_mb == 0
