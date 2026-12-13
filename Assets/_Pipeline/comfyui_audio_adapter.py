"""Production-oriented local ComfyUI API client.

Provides health/queue/node discovery, graph validation, submission and reliable
history polling. It does not launch GPU work by itself; callers must use the
shared GPU guard before submit(). No database writes are performed here.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any

COMFY_URL = "http://127.0.0.1:8188"
_PROMPT_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class ComfyUIError(RuntimeError):
    """ComfyUI API request or workflow validation failed."""


class ComfyUIAudioAdapter:
    """Backwards-compatible adapter with full ComfyUI service discovery."""

    def __init__(self, base_url: str = COMFY_URL, comfy_root=None, request_timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.comfy_root = comfy_root
        self.request_timeout = float(request_timeout)

    def _request(self, path: str, *, payload: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        data = None if payload is None else json.dumps(payload, allow_nan=False).encode("utf-8")
        headers = {} if data is None else {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=data, headers=headers, method="GET" if data is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.request_timeout) as response:
                raw = response.read()
                if not raw:
                    return {"status": response.status}
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:4000]
            raise ComfyUIError(f"HTTP_{exc.code} {path}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ComfyUIError(f"COMFY_UNREACHABLE {path}: {exc}") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ComfyUIError(f"INVALID_JSON {path}: {exc}") from exc

    def health(self) -> dict[str, Any]:
        """Return live system, queue and node-registry readiness (not merely open TCP)."""
        try:
            system = self._request("/system_stats")
            queue = self._request("/queue")
            nodes = self._request("/object_info")
            system_info = system.get("system", {}) if isinstance(system, dict) else {}
            return {
                "ok": isinstance(system.get("system"), dict) and isinstance(nodes, dict),
                "status": 200,
                "base_url": self.base_url,
                "comfyui_version": system_info.get("comfyui_version"),
                "python_version": system_info.get("python_version"),
                "pytorch_version": system_info.get("pytorch_version"),
                "devices": system.get("devices", []),
                "node_count": len(nodes),
                "queue_running": len(queue.get("queue_running", [])),
                "queue_pending": len(queue.get("queue_pending", [])),
                "body": system,
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "base_url": self.base_url, "error": str(exc)}

    def queue(self) -> dict[str, Any]:
        data = self._request("/queue")
        return {
            "running": data.get("queue_running", []),
            "pending": data.get("queue_pending", []),
            "running_count": len(data.get("queue_running", [])),
            "pending_count": len(data.get("queue_pending", [])),
        }

    def object_info(self, node_type: str | None = None) -> dict[str, Any]:
        data = self._request("/object_info" if not node_type else f"/object_info/{node_type}")
        if not isinstance(data, dict):
            raise ComfyUIError("INVALID_OBJECT_INFO_RESPONSE")
        return data

    def validate_graph(self, graph: dict[str, Any], *, object_info: dict[str, Any] | None = None) -> dict[str, Any]:
        """Check graph shape and node class availability without enqueueing a job."""
        if not isinstance(graph, dict) or not graph:
            return {"ok": False, "errors": ["prompt graph must be a non-empty object"]}
        errors: list[str] = []
        for node_id, node in graph.items():
            if not isinstance(node, dict):
                errors.append(f"node {node_id}: definition must be an object")
                continue
            if not isinstance(node.get("class_type"), str) or not node.get("class_type"):
                errors.append(f"node {node_id}: missing class_type")
            if not isinstance(node.get("inputs", {}), dict):
                errors.append(f"node {node_id}: inputs must be an object")
        if errors:
            return {"ok": False, "errors": errors}
        info = object_info if object_info is not None else self.object_info()
        missing = sorted({n["class_type"] for n in graph.values()} - set(info))
        if missing:
            errors.append("unavailable node classes: " + ", ".join(missing))
        return {"ok": not errors, "node_count": len(graph), "missing_node_types": missing, "errors": errors}

    def submit(self, workflow_name: str, graph: dict[str, Any], *, validate: bool = False) -> dict[str, Any]:
        if validate:
            check = self.validate_graph(graph)
            if not check["ok"]:
                raise ComfyUIError("WORKFLOW_VALIDATION_FAILED: " + "; ".join(check["errors"]))
        body = self._request("/prompt", payload={"prompt": graph}, timeout=30)
        prompt_id = body.get("prompt_id") if isinstance(body, dict) else None
        if not prompt_id or not _PROMPT_ID.fullmatch(str(prompt_id)):
            raise ComfyUIError(f"COMFY_DID_NOT_RETURN_VALID_PROMPT_ID: {body!r}")
        return {"workflow": workflow_name, "prompt_id": prompt_id, "raw": body}

    def poll(self, prompt_id: str, timeout: float = 60.0, interval: float = 1.0) -> dict[str, Any]:
        if not _PROMPT_ID.fullmatch(str(prompt_id)):
            raise ValueError("invalid prompt_id")
        deadline = time.monotonic() + max(0.0, timeout)
        last_error = None
        while time.monotonic() < deadline:
            try:
                hist = self._request(f"/history/{prompt_id}")
                if prompt_id in hist:
                    entry = hist[prompt_id]
                    status = entry.get("status", {}) or {}
                    status_str = str(status.get("status_str", "")).lower()
                    if status_str in {"error", "failed", "failure"} or status.get("completed") is False and status_str:
                        return {"status": "error", "prompt_id": prompt_id, "detail": status, "outputs": entry.get("outputs", {})}
                    if status.get("completed") is True or status_str in {"success", "completed", "done"}:
                        return {"status": "done", "prompt_id": prompt_id, "outputs": entry.get("outputs", {}), "detail": status}
            except ComfyUIError as exc:
                last_error = str(exc)
            time.sleep(max(0.05, interval))
        return {"status": "timeout", "prompt_id": prompt_id, "last_error": last_error}

    def free(self) -> dict[str, Any]:
        return self._request("/free", payload={"unload_models": True, "free_memory": True}, timeout=20)


ComfyUIClient = ComfyUIAudioAdapter
