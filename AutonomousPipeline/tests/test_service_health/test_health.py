"""Tests for service health."""
import sys
sys.path.insert(0, "AutonomousPipeline")
from tools.service_health.health import probe_service, acquire_lock, release_lock, gpu_cpu_preflight

def test_probe_returns_status():
    h = probe_service("gallery", 8765)
    assert h.status.value in ("HEALTHY", "DOWN", "DEGRADED", "UNKNOWN")

def test_single_instance_lock():
    assert acquire_lock("test_svc_x") is True
    assert acquire_lock("test_svc_x") is False
    release_lock("test_svc_x")
    assert acquire_lock("test_svc_x") is True
    release_lock("test_svc_x")

def test_gpu_cpu_preflight():
    r = gpu_cpu_preflight()
    assert "ram_ok" in r
    assert "ok" in r
    assert r["gpu_jobs_cap"] >= 1
