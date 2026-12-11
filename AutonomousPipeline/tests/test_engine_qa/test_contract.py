"""Tests for unified engine QA contract."""
import sys
sys.path.insert(0, "AutonomousPipeline")
from tools.engine_qa.contract import QAResult, Engine, QAStatus
from tools.engine_qa.adapters import run_unity_qa, run_godot_qa, run_unreal_qa

def test_unity_qa_returns_result():
    r = run_unity_qa("a1", "/tmp/proj")
    assert r.engine == Engine.UNITY
    assert r.status in (QAStatus.PASS, QAStatus.SKIP, QAStatus.FAIL, QAStatus.BLOCKED)

def test_godot_qa_graceful():
    r = run_godot_qa("a1", "/tmp/proj")
    assert r.engine == Engine.GODOT
    # either PASS (if installed) or SKIP
    assert r.status in (QAStatus.PASS, QAStatus.SKIP)

def test_unreal_qa_graceful():
    r = run_unreal_qa("a1", "/tmp/proj")
    assert r.engine == Engine.UNREAL
    assert r.status in (QAStatus.PASS, QAStatus.SKIP)

def test_qa_result_serializes():
    r = run_unity_qa("a1", "/tmp/proj")
    d = r.to_dict()
    assert "engine" in d and "status" in d
