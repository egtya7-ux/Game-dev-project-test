"""
Hybrid AI Gateway (Port 8788) — Phase 2 Unified AI Routing Layer
================================================================
verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Single OpenAI-compatible /v1 + /v1/route entry point unifying:
- LocalAI (8080) and Ollama (11434)
- Cloud providers (OpenRouter, NVIDIA NIM, plus Hermes CloudProviderPool from ai_router.py)
- Automatic provider failover for unqualified models
- Exact LocalAI/Ollama affinity for provider-qualified models (no cross-provider fallback)
- Per-provider cooldown (>= 15s for cloud providers) and 10-min circuit breaker
- Request deduplication cache (prevents redundant identical LLM calls)
- gpu.lock awareness and structured JSONL routing audit
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from tools.agent_model_runtime import parse_model_reference
from tools.routing_policy import classify_http_error, BudgetGuard

PROJECT_ROOT = Path(__file__).resolve().parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

GPU_LOCK = PIPE_DIR / "gpu.lock"
AUDIT_LOG = PROJECT_ROOT / "logs" / "hybrid_gateway.jsonl"
PORT = 8788


def _load_extra_cloud_keys() -> dict[str, str]:
    """Load cloud keys via ai_router.load_hermes_env_keys() when available (read-only)."""
    try:
        import ai_router  # type: ignore

        return ai_router.load_hermes_env_keys()
    except Exception:
        return {}


class HybridRouteController:
    """Manages provider rotation, cooldowns, circuit breakers, failover, and request deduplication."""

    def __init__(
        self,
        cooldown_seconds: float = 15.0,
        circuit_breaker_seconds: float = 600.0,
        dedup_ttl_seconds: float = 60.0,
        max_dedup_entries: int = 256,
    ) -> None:
        self.cooldown_seconds = cooldown_seconds
        self.circuit_breaker_seconds = circuit_breaker_seconds
        self.dedup_ttl_seconds = dedup_ttl_seconds
        self.max_dedup_entries = max_dedup_entries
        self._lock = threading.Lock()
        self._last_used: dict[str, float] = {}
        self._consec_failures: dict[str, int] = {}
        self._circuit_open_until: dict[str, float] = {}
        self._dedup_cache: dict[str, tuple[float, int, bytes, str]] = {}
        self._inflight: dict[str, dict[str, Any]] = {}
        self._rr_index = 0
        self._model_circuit_open_until: dict[tuple[str, str], float] = {}
        self._model_consec_failures: dict[tuple[str, str], int] = {}
        self.budget = BudgetGuard()

        keys = _load_extra_cloud_keys()
        or_key = os.getenv("OPENROUTER_API_KEY") or keys.get("OPENROUTER_API_KEY", "")
        nv_key = os.getenv("NVIDIA_API_KEY") or keys.get("NVIDIA_API_KEY") or keys.get("NVIDIA_NIM_API_KEY", "")
        ms_key = os.getenv("MISTRAL_API_KEY") or keys.get("MISTRAL_API_KEY", "")

        self.upstreams: list[dict[str, Any]] = [
            {
                "name": "localai_ram",
                "kind": "localai_ram",
                "base_url": "http://127.0.0.1:8080/v1",
                "api_key": "localai",
                "supports_tools": True,
                "resource_class": os.getenv("LOCALAI_RESOURCE_CLASS", "gpu").strip().lower(),
                "cooldown": 0.0,
            },
            {
                "name": "ollama_local",
                "kind": "ollama_local",
                "base_url": "http://127.0.0.1:11434/v1",
                "api_key": "ollama",
                "supports_tools": True,
                "resource_class": os.getenv("OLLAMA_RESOURCE_CLASS", "gpu").strip().lower(),
                "cooldown": 0.0,
            },
            {
                "name": "openrouter_cloud",
                "kind": "cloud",
                "base_url": os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
                "api_key": or_key,
                "supports_tools": True,
                "resource_class": "remote",
                "cooldown": cooldown_seconds,
            },
            {
                "name": "nvidia_cloud",
                "kind": "cloud",
                "base_url": os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
                "api_key": nv_key,
                "supports_tools": True,
                "resource_class": "remote",
                "cooldown": cooldown_seconds,
            },
            {
                "name": "mistral_cloud",
                "kind": "cloud",
                "base_url": os.getenv("MISTRAL_BASE_URL", "https://api.mistral.ai/v1"),
                "api_key": ms_key,
                "supports_tools": True,
                "resource_class": "remote",
                "cooldown": cooldown_seconds,
            },
        ]

    def is_circuit_open(self, name: str) -> bool:
        with self._lock:
            return time.time() < self._circuit_open_until.get(name, 0.0)

    def record_success(self, name: str) -> None:
        with self._lock:
            self._last_used[name] = time.time()
            self._consec_failures[name] = 0
            self._circuit_open_until.pop(name, None)

    def record_failure(self, name: str) -> None:
        with self._lock:
            self._last_used[name] = time.time()
            cnt = self._consec_failures.get(name, 0) + 1
            self._consec_failures[name] = cnt
            if cnt >= 2:
                self._circuit_open_until[name] = time.time() + self.circuit_breaker_seconds

    def is_model_circuit_open(self, upstream_name: str, model: str) -> bool:
        with self._lock:
            return time.time() < self._model_circuit_open_until.get((upstream_name, model), 0.0)

    def record_model_success(self, upstream_name: str, model: str) -> None:
        with self._lock:
            self._model_consec_failures[(upstream_name, model)] = 0
            self._model_circuit_open_until.pop((upstream_name, model), None)

    def record_model_failure(self, upstream_name: str, model: str, policy: dict[str, Any]) -> None:
        with self._lock:
            key = (upstream_name, model)
            if policy.get("trip_circuit_immediately"):
                self._model_circuit_open_until[key] = time.time() + self.circuit_breaker_seconds
            elif policy.get("retry_after") is not None:
                self._model_circuit_open_until[key] = time.time() + float(policy["retry_after"])
            else:
                cnt = self._model_consec_failures.get(key, 0) + 1
                self._model_consec_failures[key] = cnt
                if cnt >= 2:
                    self._model_circuit_open_until[key] = time.time() + self.circuit_breaker_seconds

    def pick_upstream(self, has_tools: bool = False, gpu_locked: bool | None = None) -> dict[str, Any] | None:
        """Return the first eligible upstream, or None when every route is blocked."""
        cands = self.pick_candidates(has_tools=has_tools, gpu_locked=gpu_locked)
        return cands[0] if cands else None

    def pick_candidates(self, has_tools: bool = False, gpu_locked: bool | None = None) -> list[dict[str, Any]]:
        """Return only eligible providers; never bypass GPU or tool-capability constraints."""
        if gpu_locked is None:
            gpu_locked = GPU_LOCK.exists()
        now = time.time()
        local: list[dict[str, Any]] = []
        remote: list[dict[str, Any]] = []

        with self._lock:
            for upstream in self.upstreams:
                name = upstream["name"]
                kind = str(upstream.get("kind", "local")).lower()
                is_remote = kind in {"cloud", "remote"} or upstream.get("resource_class") == "remote"

                if not upstream.get("api_key"):
                    continue
                if has_tools and not upstream.get("supports_tools", False):
                    continue
                if now < self._circuit_open_until.get(name, 0.0):
                    continue

                if is_remote:
                    if (now - self._last_used.get(name, 0.0)) < upstream.get("cooldown", self.cooldown_seconds):
                        continue
                    remote.append(upstream)
                    continue

                # Unknown/local providers are GPU-bound by default. A provider may
                # opt into GPU-lock concurrency only when explicitly configured CPU-only.
                resource_class = str(upstream.get("resource_class", "gpu")).strip().lower()
                if gpu_locked and resource_class != "cpu":
                    continue
                local.append(upstream)

            if remote:
                start = self._rr_index % len(remote)
                remote = remote[start:] + remote[:start]
                self._rr_index += 1

        # Prefer local providers when their resource requirements are safe;
        # retain cloud providers as fallback/parallel capacity.
        return local + remote

    def make_dedup_key(self, payload: dict[str, Any]) -> str:
        """Deterministic key for deduplicating identical non-streaming chat requests."""
        canon = json.dumps(
            {
                "model": payload.get("model", ""),
                "messages": payload.get("messages", []),
                "tools": payload.get("tools", None),
                "temperature": payload.get("temperature", 0.0),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(canon.encode("utf-8")).hexdigest()

    def get_cached_response(self, key: str) -> tuple[int, bytes, str] | None:
        if self.dedup_ttl_seconds <= 0:
            return None
        now = time.time()
        with self._lock:
            entry = self._dedup_cache.get(key)
            if entry is None:
                return None
            ts, code, body, upstream_name = entry
            if now - ts > self.dedup_ttl_seconds:
                self._dedup_cache.pop(key, None)
                return None
            return code, body, upstream_name

    def store_cached_response(self, key: str, code: int, body: bytes, upstream_name: str) -> None:
        if self.dedup_ttl_seconds <= 0 or code != 200:
            return
        with self._lock:
            if len(self._dedup_cache) >= self.max_dedup_entries:
                oldest = min(self._dedup_cache.items(), key=lambda kv: kv[1][0])[0]
                self._dedup_cache.pop(oldest, None)
            self._dedup_cache[key] = (time.time(), code, body, upstream_name)

    def _run_upstream_loop(
        self,
        payload: dict[str, Any],
        *,
        timeout_sec: float,
        max_attempts: int,
        dedup_key: str,
        request_fn: Any,
    ) -> tuple[int, bytes, str]:
        requested_model = str(payload.get("model", "") or "")
        try:
            pinned = parse_model_reference(requested_model)
        except ValueError as exc:
            error = {"error": "INVALID_MODEL_ROUTE", "detail": str(exc)}
            return 400, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"

        forwarded_payload = payload
        if pinned:
            # Provider-qualified requests are pinned to one exact upstream. The
            # prefix is gateway metadata and must not be sent to LocalAI/Ollama.
            forwarded_payload = dict(payload)
            forwarded_payload["model"] = pinned["model_id"]
            required_upstream = {
                "localai": "localai_ram",
                "ollama": "ollama_local",
            }[pinned["provider"]]
            eligible = self.pick_candidates(has_tools=bool(payload.get("tools")))
            candidates = [
                upstream for upstream in eligible
                if upstream.get("name") == required_upstream
            ]
            if not candidates:
                error = {
                    "error": "PINNED_PROVIDER_UNAVAILABLE",
                    "provider": pinned["provider"],
                    "model": pinned["model_id"],
                    "detail": (
                        "The selected provider is unavailable, in cooldown, or blocked "
                        "by the GPU resource lock. No cross-provider fallback was attempted."
                    ),
                }
                return 503, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"
            candidates = candidates[:1]
            candidate_model = pinned["model_id"]
        else:
            candidates = self.pick_candidates(has_tools=bool(payload.get("tools")))[: max(1, max_attempts)]
            candidate_model = requested_model

        # Budget gate: refuse cloud calls when the spending ceiling is reached so
        # local-only routing remains available instead of silently failing open.
        ok_budget, budget_snap = self.budget.check_budget()
        if not ok_budget:
            error = {
                "error": "BUDGET_EXCEEDED",
                "detail": "Cloud request/token ceiling reached; local-only routing remains available.",
                "budget": budget_snap,
            }
            return 429, json.dumps(error, ensure_ascii=False).encode("utf-8"), "budget"

        raw_body = json.dumps(forwarded_payload, ensure_ascii=False).encode("utf-8")
        if not candidates:
            error = {
                "error": "NO_ELIGIBLE_UPSTREAM",
                "detail": "All providers are unavailable or blocked by resource/tool constraints.",
            }
            return 503, json.dumps(error).encode("utf-8"), "none"

        last_code = 502
        last_body = json.dumps({"error": "ALL_UPSTREAMS_FAILED"}).encode("utf-8")
        last_name = "none"
        any_attempted = False

        for upstream in candidates:
            last_name = upstream["name"]
            if self.is_model_circuit_open(upstream["name"], candidate_model):
                # Per-model circuit open: skip this upstream without consuming it.
                continue
            any_attempted = True
            target_url = upstream["base_url"].rstrip("/") + "/chat/completions"
            req = urllib.request.Request(
                target_url,
                data=raw_body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {upstream.get('api_key') or 'ollama'}",
                },
            )
            t0 = time.time()
            status_code: int | None = None
            headers: Any = None
            exc: BaseException | None = None
            try:
                if request_fn is not None:
                    code, resp_bytes = request_fn(upstream, forwarded_payload, timeout_sec)
                else:
                    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                        resp_bytes = resp.read()
                        code = resp.status
                if 200 <= code < 300:
                    self.record_success(upstream["name"])
                    self.record_model_success(upstream["name"], candidate_model)
                    self.budget.record_usage()
                    _log_route(upstream["name"], requested_model, code, int((time.time() - t0) * 1000))
                    if dedup_key:
                        self.store_cached_response(dedup_key, code, resp_bytes, upstream["name"])
                    return code, resp_bytes, upstream["name"]
                status_code = code
                self.record_failure(upstream["name"])
                _log_route(upstream["name"], requested_model, code, int((time.time() - t0) * 1000))
                last_code, last_body = code, resp_bytes
            except urllib.error.HTTPError as err:
                status_code = err.code
                headers = err.headers
                exc = err
                err_body = err.read()
                self.record_failure(upstream["name"])
                _log_route(upstream["name"], requested_model, err.code, int((time.time() - t0) * 1000))
                last_code, last_body = err.code, err_body
            except Exception as exc_outer:
                exc = exc_outer
                self.record_failure(upstream["name"])
                _log_route(upstream["name"], requested_model, 502, int((time.time() - t0) * 1000))
                last_code = 502
                last_body = json.dumps({"error": f"{upstream['name']}: {exc}"}).encode("utf-8")

            # Classify the outcome and apply the per-model circuit policy.
            policy = classify_http_error(status_code, headers=headers, exc=exc, default_cooldown=self.cooldown_seconds)
            self.record_model_failure(upstream["name"], candidate_model, policy)
            if not policy.get("allow_fallback", False):
                break

        if not any_attempted:
            error = {
                "error": "ALL_MODEL_CIRCUITS_OPEN",
                "detail": "Every eligible upstream is per-model circuit-open for this model.",
            }
            return 503, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"

        return last_code, last_body, last_name

    def execute_chat_completion(
        self,
        payload: dict[str, Any],
        *,
        timeout_sec: float = 120.0,
        max_attempts: int = 3,
        use_dedup: bool = True,
        request_fn: Any = None,
    ) -> tuple[int, bytes, str]:
        """Execute chat completion with TTL dedup cache, in-flight singleflight coalescing, bounded timeout, and automatic failover."""
        is_stream = bool(payload.get("stream", False))
        dedup_key = self.make_dedup_key(payload) if (use_dedup and not is_stream) else ""

        if not dedup_key:
            return self._run_upstream_loop(
                payload, timeout_sec=timeout_sec, max_attempts=max_attempts, dedup_key="", request_fn=request_fn
            )

        # Singleflight coordination: acquire self._lock ONLY for dict lookup/insert (never during I/O or wait!)
        inflight_entry: dict[str, Any]
        is_leader = False
        now = time.time()
        with self._lock:
            cached = self._dedup_cache.get(dedup_key)
            if cached is not None:
                ts, c_code, c_body, c_src = cached
                if now - ts <= self.dedup_ttl_seconds:
                    _log_route(f"{c_src}:cache", str(payload.get("model", "")), c_code, 0)
                    return c_code, c_body, f"{c_src}:cache"
                self._dedup_cache.pop(dedup_key, None)

            existing = self._inflight.get(dedup_key)
            if existing is not None:
                inflight_entry = existing
                is_leader = False
            else:
                inflight_entry = {"event": threading.Event(), "result": None, "error": None}
                self._inflight[dedup_key] = inflight_entry
                is_leader = True

        if not is_leader:
            wait_budget = max(1.0, float(timeout_sec) + 2.0)
            finished = inflight_entry["event"].wait(timeout=wait_budget)
            if not finished:
                return 504, json.dumps({"error": "INFLIGHT_WAIT_TIMEOUT"}).encode("utf-8"), "singleflight:timeout"
            if inflight_entry["error"] is not None:
                err = inflight_entry["error"]
                return 502, json.dumps({"error": f"INFLIGHT_LEADER_ERROR: {err}"}).encode("utf-8"), "singleflight:error"
            res_code, res_body, res_src = inflight_entry["result"]
            return res_code, res_body, f"{res_src}:coalesced"

        try:
            result = self._run_upstream_loop(
                payload, timeout_sec=timeout_sec, max_attempts=max_attempts, dedup_key=dedup_key, request_fn=request_fn
            )
            inflight_entry["result"] = result
            return result
        except BaseException as exc:
            inflight_entry["error"] = exc
            raise
        finally:
            with self._lock:
                if self._inflight.get(dedup_key) is inflight_entry:
                    self._inflight.pop(dedup_key, None)
            inflight_entry["event"].set()

    @staticmethod
    def _tcp_reachable(host: str, port: int, timeout: float = 0.25) -> bool:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                return s.connect_ex((host, port)) == 0
        except Exception:
            return False

    def status_snapshot(self) -> dict[str, Any]:
        now = time.time()
        ollama_up = self._tcp_reachable("127.0.0.1", 11434)
        with self._lock:
            upstreams_out = []
            for u in self.upstreams:
                configured = bool(u["kind"] == "ollama_local" or u.get("api_key"))
                circuit_open = now < self._circuit_open_until.get(u["name"], 0.0)
                if u["kind"] == "ollama_local":
                    reachable: bool | None = ollama_up
                    available = bool(ollama_up and not circuit_open)
                    avail_mode = "tcp_probed"
                else:
                    reachable = None  # remote cloud not probed on /health to avoid billing/latency
                    available = bool(configured and not circuit_open)
                    avail_mode = "credential_and_circuit"
                upstreams_out.append(
                    {
                        "name": u["name"],
                        "kind": u["kind"],
                        "configured": configured,
                        "reachable": reachable,
                        "available": available,
                        "availability_mode": avail_mode,
                        "circuit_open": circuit_open,
                        "failures": self._consec_failures.get(u["name"], 0),
                    }
                )
            return {
                "pid": os.getpid(),
                "gpu_lock": GPU_LOCK.exists(),
                "cooldown_seconds": self.cooldown_seconds,
                "circuit_breaker_seconds": self.circuit_breaker_seconds,
                "dedup_cache_size": len(self._dedup_cache),
                "inflight_count": len(self._inflight),
                "budget": self.budget.snapshot(),
                "upstreams": upstreams_out,
            }


CONTROLLER = HybridRouteController()


def route_unified_ai(
    prompt: str,
    *,
    task: str = "general_chat",
    json_mode: bool = False,
    timeout_sec: int = 45,
) -> dict[str, Any]:
    """Unified Python entry point bridging HybridRouteController and ai_router.HybridAIRouter."""
    try:
        import ai_router  # type: ignore

        router = ai_router.HybridAIRouter()
        return router.route_and_call(task=task, prompt=prompt, json_mode=json_mode, use_cache=True, timeout_sec=timeout_sec)
    except Exception as exc:
        code, body, src = CONTROLLER.execute_chat_completion(
            {"model": "ministral-8b-16k:latest", "messages": [{"role": "user", "content": prompt}], "temperature": 0.1},
            timeout_sec=float(timeout_sec),
        )
        return {"ok": code == 200, "provider": src, "status": code, "raw": body.decode("utf-8", errors="replace")[:1000], "router_fallback_error": str(exc)}


def _log_route(upstream: str, model: str, status: int, duration_ms: int) -> None:
    try:
        AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "upstream": upstream,
            "model": model,
            "status": status,
            "duration_ms": duration_ms,
        }
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


class GatewayHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/health"):
            self._send_json({"ok": True, "service": "hybrid_gateway", "port": PORT, **CONTROLLER.status_snapshot()})
        elif path == "/v1/models":
            try:
                with urllib.request.urlopen("http://127.0.0.1:11434/v1/models", timeout=5) as r:
                    raw = r.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 502)
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON: {exc}"}, 400)
            return

        if path == "/v1/route":
            res = route_unified_ai(
                str(payload.get("prompt", "")),
                task=str(payload.get("task", "general_chat")),
                json_mode=bool(payload.get("json_mode", False)),
                timeout_sec=int(payload.get("timeout_sec", 45)),
            )
            self._send_json(res, 200 if res.get("ok") else 502)
            return

        if path != "/v1/chat/completions":
            self._send_json({"error": "Unsupported endpoint"}, 404)
            return

        code, resp_bytes, _src = CONTROLLER.execute_chat_completion(payload, timeout_sec=240.0)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.end_headers()
        self.wfile.write(resp_bytes)

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), GatewayHandler)
    print(f"Hybrid AI Gateway listening on http://127.0.0.1:{PORT}/v1", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
