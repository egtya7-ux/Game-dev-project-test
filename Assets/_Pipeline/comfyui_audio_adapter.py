"""Thin adapter for ComfyUI audio/image workflows using existing job contracts.

Submits/monitors jobs through existing orchestration; no second DB or hard-coded paths.
Live ComfyUI is optional; tests use mocked endpoints.
"""
from __future__ import annotations
import json, urllib.request, time
from pathlib import Path
from typing import Any

COMFY_URL = "http://127.0.0.1:8188"

class ComfyUIAudioAdapter:
    def __init__(self, base_url: str = COMFY_URL, comfy_root: Path | None = None):
        self.base_url = base_url.rstrip("/")
        self.comfy_root = comfy_root

    def health(self) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(f"{self.base_url}/system_stats", timeout=5) as r:
                return {"ok": True, "status": r.status, "body": json.loads(r.read())}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def submit(self, workflow_name: str, graph: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(f"{self.base_url}/prompt", data=json.dumps({"prompt": graph}).encode(), headers={"Content-Type":"application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
        return {"workflow": workflow_name, "prompt_id": body.get("prompt_id"), "raw": body}

    def poll(self, prompt_id: str, timeout: float = 60.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{self.base_url}/history/{prompt_id}", timeout=10) as r:
                    hist = json.loads(r.read())
                if prompt_id in hist:
                    entry = hist[prompt_id]
                    status = entry.get("status", {})
                    if status.get("status_str") == "error":
                        return {"status": "error", "detail": status}
                    return {"status": "done", "outputs": entry.get("outputs", {})}
            except Exception:
                pass
            time.sleep(1)
        return {"status": "timeout"}
