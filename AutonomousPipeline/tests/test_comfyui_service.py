import json
from pathlib import Path

from tools import comfyui_service as svc


def test_health_check_requires_all_three_api_surfaces(monkeypatch):
    payloads = {
        "/system_stats": {"devices": []},
        "/object_info": {"KSampler": {}, "LoadImage": {}},
        "/queue": {"queue_running": [[1]], "queue_pending": []},
    }
    monkeypatch.setattr(svc, "_get_json", lambda path, timeout=3.0: payloads[path])
    result = svc.health_check()
    assert result["ok"] is True
    assert result["node_count"] == 2
    assert result["queue_running"] == 1
    assert result["queue_pending"] == 0


def test_health_check_fails_closed_on_missing_api(monkeypatch):
    def fail(path, timeout=3.0):
        raise OSError("server offline")
    monkeypatch.setattr(svc, "_get_json", fail)
    result = svc.health_check()
    assert result["ok"] is False
    assert "server offline" in result["error"]


def test_build_service_env_overrides_legacy_model_cache_paths():
    env = svc._build_service_env({
        "HF_HOME": r"G:\Games-dev\AI\Models\HuggingFace",
        "HF_HUB_CACHE": r"C:\Users\mrfad\.cache\huggingface\hub",
        "HUGGINGFACE_HUB_CACHE": r"C:\Users\mrfad\.cache\huggingface\hub",
        "TRANSFORMERS_CACHE": r"C:\Users\mrfad\.cache\transformers",
        "TORCH_HOME": r"C:\Users\mrfad\.cache\torch",
    })
    assert env["HF_HOME"] == str(svc.AI_MODELS_ROOT / "HuggingFace")
    assert env["HF_HUB_CACHE"] == str(svc.AI_MODELS_ROOT / "HuggingFace" / "hub")
    assert env["HUGGINGFACE_HUB_CACHE"] == env["HF_HUB_CACHE"]
    assert env["TRANSFORMERS_CACHE"] == str(svc.AI_MODELS_ROOT / "HuggingFace" / "transformers")
    assert env["TORCH_HOME"] == str(svc.AI_MODELS_ROOT / "Torch")


def test_start_does_not_spawn_duplicate_when_healthy(monkeypatch):
    monkeypatch.setattr(svc, "health_check", lambda: {"ok": True, "node_count": 10})
    monkeypatch.setattr(svc.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("duplicate start")))
    result = svc.start()
    assert result["ok"] is True
    assert result["already_running"] is True


def test_start_refuses_incomplete_install(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "health_check", lambda: {"ok": False})
    monkeypatch.setattr(svc, "COMFY_MAIN", tmp_path / "missing-main.py")
    monkeypatch.setattr(svc, "COMFY_PYTHON", tmp_path / "missing-python.exe")
    result = svc.start(timeout_sec=1)
    assert result["ok"] is False
    assert result["error"] == "COMFYUI_INSTALL_OR_VENV_MISSING"


def test_stop_refuses_to_interrupt_active_or_pending_queue(monkeypatch, tmp_path):
    state = {"pid": 1234, "cwd": str(svc.COMFY_ROOT)}
    monkeypatch.setattr(svc, "_read_state", lambda: state)
    monkeypatch.setattr(svc, "health_check", lambda: {"ok": True, "queue_running": 1, "queue_pending": 2})
    monkeypatch.setattr(svc, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(svc.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not kill queued server")))
    result = svc.stop()
    assert result["ok"] is False
    assert result["error"] == "QUEUE_NOT_EMPTY"


def test_stop_refuses_pid_ownership_mismatch(monkeypatch):
    monkeypatch.setattr(svc, "_read_state", lambda: {"pid": 1234, "cwd": str(svc.COMFY_ROOT / "other")})
    monkeypatch.setattr(svc, "health_check", lambda: {"ok": False})
    monkeypatch.setattr(svc, "_pid_alive", lambda pid: True)
    result = svc.stop()
    assert result["ok"] is False
    assert result["error"] == "OWNERSHIP_MISMATCH_REFUSING_TO_STOP"


def test_pid_alive_uses_windows_tasklist(monkeypatch):
    import subprocess
    monkeypatch.setattr(svc.os, "name", "nt")
    monkeypatch.setattr(svc.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, '"python.exe","4321","Console","1","12 K"', ''))
    assert svc._pid_alive(4321) is True
    assert svc._pid_alive(9999) is False


def test_status_recovers_actual_python_pid_from_stale_launcher_record(monkeypatch, tmp_path):
    state_file = tmp_path / "service.json"
    state_file.write_text(json.dumps({"pid": 1111, "launcher_pid": 1111, "cwd": str(svc.COMFY_ROOT)}), encoding="utf-8")
    monkeypatch.setattr(svc, "PID_FILE", state_file)
    monkeypatch.setattr(svc, "health_check", lambda: {"ok": True, "node_count": 10})
    monkeypatch.setattr(svc, "_pid_alive", lambda pid: pid == 5678)
    monkeypatch.setattr(svc, "_find_managed_pid", lambda: 5678)
    result = svc.status()
    assert result["managed_pid"] == 5678
    assert result["managed_process_alive"] is True
    assert json.loads(state_file.read_text(encoding="utf-8"))["pid"] == 5678


def test_find_parent_pid_builds_valid_powershell_script(monkeypatch):
    import subprocess

    monkeypatch.setattr(svc.os, "name", "nt")
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args[-1])
        return subprocess.CompletedProcess(args[0], 0, "9876", "")

    monkeypatch.setattr(svc.subprocess, "run", fake_run)
    assert svc._find_parent_pid(4321) == 9876
    assert "ProcessId = 4321" in calls[0]
    assert "if($p){[Console]::Write($p)}" in calls[0]
