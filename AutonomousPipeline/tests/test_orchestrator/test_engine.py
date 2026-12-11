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
