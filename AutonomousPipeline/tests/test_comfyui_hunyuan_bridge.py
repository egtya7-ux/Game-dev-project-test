import json
from pathlib import Path
from tools import comfyui_hunyuan_paint as bridge


class _Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def read(self):
        return self.payload


def _mock_comfy_api(monkeypatch):
    info = {name: {} for name in (bridge.NATIVE_HUNYUAN_NODES | bridge.PAINT_HUNYUAN_NODES)}
    system = {"system": {"comfyui_version": "test", "pytorch_version": "test"}}
    responses = iter((_Response(system), _Response(info)))
    monkeypatch.setattr(bridge.urllib.request, "urlopen", lambda *a, **k: next(responses))


def test_native_hunyuan_ready_does_not_require_optional_paint_weights(monkeypatch, tmp_path):
    model = tmp_path / "native.safetensors"
    workflow = tmp_path / "native.json"
    model.write_bytes(b"model")
    workflow.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bridge, "MODEL_CHECKPOINT", model)
    monkeypatch.setattr(bridge, "STUDIO_WF", workflow)
    monkeypatch.setattr(bridge, "HF_HUB_CACHE", tmp_path / "hf")
    _mock_comfy_api(monkeypatch)

    result = bridge.check_comfyui_hunyuan()
    assert result["ok"] is True
    assert result["native_ready"] is True
    assert result["paint_extension_ready"] is True
    assert result["paint_ready"] is False
    assert result["paint_warning"] == "PAINT_MODEL_WEIGHTS_MISSING"


def test_paint_ready_requires_all_pbr_weights_dino_and_dependencies(monkeypatch, tmp_path):
    model = tmp_path / "native.safetensors"
    workflow = tmp_path / "native.json"
    model.write_bytes(b"model")
    workflow.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bridge, "MODEL_CHECKPOINT", model)
    monkeypatch.setattr(bridge, "STUDIO_WF", workflow)
    cache = tmp_path / "hf"
    monkeypatch.setattr(bridge, "HF_HUB_CACHE", cache)
    for rel in bridge.PAINT_REQUIRED_FILES:
        f = cache / "models--tencent--Hunyuan3D-2.1" / "snapshots" / "abc" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"weights")
    dino = cache / "models--facebook--dinov2-giant" / "snapshots" / "def" / "model.safetensors"
    dino.parent.mkdir(parents=True, exist_ok=True)
    dino.write_bytes(b"weights")
    _mock_comfy_api(monkeypatch)
    monkeypatch.setattr(bridge, "_probe_comfy_dependencies", lambda: ([], False, None))

    result = bridge.check_comfyui_hunyuan()
    assert result["ok"] is True
    assert result["paint_ready"] is True
    assert result["paint_warning"] is None
    assert result["dinov2_model_present"] is True


def test_hf_snapshot_file_check_is_false_when_cache_is_absent(monkeypatch, tmp_path):
    monkeypatch.setattr(bridge, "HF_HUB_CACHE", tmp_path / "empty")
    assert bridge._hf_snapshot_file_present("tencent/Hunyuan3D-2.1", "model_index.json") is False


def test_license_acceptance_receipt_is_bound_to_both_current_files(monkeypatch, tmp_path):
    import hashlib

    license_file = tmp_path / "LICENSE"
    notice_file = tmp_path / "Notice.txt"
    receipt_file = tmp_path / "acceptance.json"
    license_file.write_bytes(b"current-license")
    notice_file.write_bytes(b"current-notice")
    receipt_file.write_text(json.dumps({
        "license": "Tencent Hunyuan 3D 2.1 Community License Agreement",
        "accepted": True,
        "accepted_by": "Project owner",
        "license_sha256": hashlib.sha256(license_file.read_bytes()).hexdigest(),
        "notice_sha256": hashlib.sha256(notice_file.read_bytes()).hexdigest(),
        "accepted_at": "2026-12-12",
    }), encoding="utf-8")
    monkeypatch.setattr(bridge, "LICENSE_FILE", license_file)
    monkeypatch.setattr(bridge, "NOTICE_FILE", notice_file)
    monkeypatch.setattr(bridge, "LICENSE_ACCEPTANCE_FILE", receipt_file)

    assert bridge.license_acceptance_status()["accepted"] is True
    notice_file.write_bytes(b"changed-notice")
    status = bridge.license_acceptance_status()
    assert status["accepted"] is False
    assert status["reason"] == "HUNYUAN_ACCEPTANCE_HASH_MISMATCH"


def test_pbr_paint_job_requires_low_vram_confirmation_before_start(monkeypatch):
    from tools import studio_job_runner

    monkeypatch.setattr(bridge, "license_acceptance_status", lambda: {"accepted": True})
    monkeypatch.setattr(bridge, "check_comfyui_hunyuan", lambda: {"paint_ready": True})
    result = studio_job_runner.start_pbr_paint_job(asset_id="unit-test-asset")
    assert result["ok"] is False
    assert result["error"] == "LOW_VRAM_TEST_APPROVAL_REQUIRED"


def test_incomplete_license_receipt_is_rejected(monkeypatch, tmp_path):
    import hashlib

    license_file = tmp_path / "LICENSE"
    notice_file = tmp_path / "Notice.txt"
    receipt_file = tmp_path / "acceptance.json"
    license_file.write_bytes(b"current-license")
    notice_file.write_bytes(b"current-notice")
    receipt_file.write_text(json.dumps({
        "accepted": True,
        "license_sha256": hashlib.sha256(license_file.read_bytes()).hexdigest(),
        "notice_sha256": hashlib.sha256(notice_file.read_bytes()).hexdigest(),
        "accepted_at": "2026-12-12",
    }), encoding="utf-8")
    monkeypatch.setattr(bridge, "LICENSE_FILE", license_file)
    monkeypatch.setattr(bridge, "NOTICE_FILE", notice_file)
    monkeypatch.setattr(bridge, "LICENSE_ACCEPTANCE_FILE", receipt_file)

    status = bridge.license_acceptance_status()
    assert status["accepted"] is False
    assert status["reason"] == "HUNYUAN_ACCEPTANCE_RECORD_INCOMPLETE"


def test_accept_license_flag_cannot_bypass_hash_bound_receipt(monkeypatch):
    monkeypatch.setattr(bridge, "license_acceptance_status", lambda: {"accepted": False})
    result = bridge.submit_paint_job(
        "unused.glb",
        "unused.png",
        "receipt_bypass_test",
        accept_license=True,
        confirm_low_vram=True,
    )
    assert result["ok"] is False
    assert result["error"] == "HUNYUAN_LICENSE_ACCEPTANCE_REQUIRED"
