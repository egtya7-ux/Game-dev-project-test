"""
Hybrid AI Gateway (Port 8788) — Phase 2 Unified AI Routing Layer
================================================================
verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Single OpenAI-compatible /v1 + /v1/route entry point unifying:
- Local Ollama (11434)
- Cloud providers (OpenRouter, NVIDIA NIM, plus Hermes CloudProviderPool from ai_router.py)
- Automatic provider failover with bounded timeout & retry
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

PROJECT_ROOT = Path(__file__).resolve().parent
PIPE_DIR = PROJECT_ROOT.parent / "Assets" / "_Pipeline"
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from tools.agent_model_runtime import parse_model_reference  # noqa: E402
from tools.routing_policy import (  # noqa: E402
    BudgetGuard,
    TASK_ROUTING_POLICY,
    classify_http_error,
    redact_secrets,
)

GPU_LOCK = PIPE_DIR / "gpu.lock"
AUDIT_LOG = PROJECT_ROOT / "logs" / "hybrid_gateway.jsonl"
PORT = 8788

_PROVIDER_PIN_MAP = {
    "localai": "localai_ram",
    "ollama": "ollama_local",
    "openrouter": "openrouter_cloud",
    "nvidia": "nvidia_cloud",
    "mistral": "mistral_cloud",
}
_CLOUD_UPSTREAM_NAMES = {"openrouter_cloud", "nvidia_cloud", "mistral_cloud"}


def _parse_gateway_model_pin(requested_model: str) -> dict[str, str] | None:
    """Parse explicit `provider::model_id` pins (local or cloud); return None for unqualified models."""
    val = str(requested_model or "").strip()
    if "::" not in val:
        return None
    prefix, model_id = val.split("::", 1)
    prefix_l = prefix.strip().lower()
    model_id = model_id.strip()
    if prefix_l not in _PROVIDER_PIN_MAP:
        raise ValueError(f"Unsupported provider prefix '{prefix_l}'. Supported: {', '.join(sorted(_PROVIDER_PIN_MAP))}")
    if not model_id:
        raise ValueError("Model ID cannot be empty after provider prefix.")
    if prefix_l in ("localai", "ollama"):
        # Delegate local-pin validation to the shared main361 parser (single source of truth).
        ref = parse_model_reference(val)
        assert ref is not None
        return {
            "provider": ref["provider"],
            "upstream_name": _PROVIDER_PIN_MAP[ref["provider"]],
            "model_id": ref["model_id"],
            "qualified_model": ref["qualified_model"],
        }
    return {
        "provider": prefix_l,
        "upstream_name": _PROVIDER_PIN_MAP[prefix_l],
        "model_id": model_id,
        "qualified_model": f"{prefix_l}::{model_id}",
    }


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
        max_cloud_requests: int = 200,
        max_cloud_tokens: int = 500_000,
        budget_window_seconds: float = 3600.0,
    ) -> None:
        self.cooldown_seconds = cooldown_seconds
        self.circuit_breaker_seconds = circuit_breaker_seconds
        self.dedup_ttl_seconds = dedup_ttl_seconds
        self.max_dedup_entries = max_dedup_entries
        self._lock = threading.Lock()
        self._last_used: dict[str, float] = {}
        self._cooldown_until: dict[str, float] = {}
        self._consec_failures: dict[str, int] = {}
        self._circuit_open_until: dict[str, float] = {}
        self._alerts: list[dict[str, Any]] = []
        self._dedup_cache: dict[str, tuple[float, int, bytes, str]] = {}
        self._inflight: dict[str, dict[str, Any]] = {}
        self.budget_guard = BudgetGuard(
            max_requests=max_cloud_requests,
            max_tokens=max_cloud_tokens,
            window_seconds=budget_window_seconds,
        )
        self._model_circuit_open_until: dict[str, float] = {}
        self._model_consec_failures: dict[str, int] = {}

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
                "cooldown": 0.0,
                "resource_class": os.getenv("LOCALAI_RESOURCE_CLASS", "gpu").strip().lower() or "gpu",
            },
            {
                "name": "ollama_local",
                "kind": "ollama_local",
                "base_url": "http://127.0.0.1:11434/v1",
                "api_key": "ollama",
                "supports_tools": True,
                "cooldown": 0.0,
                "resource_class": os.getenv("OLLAMA_RESOURCE_CLASS", "gpu").strip().lower() or "gpu",
            },
            {
                "name": "openrouter_cloud",
                "kind": "cloud",
                "base_url": os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
                "api_key": or_key,
                "supports_tools": True,
                "cooldown": cooldown_seconds,
            },
            {
                "name": "nvidia_cloud",
                "kind": "cloud",
                "base_url": os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
                "api_key": nv_key,
                "supports_tools": True,
                "cooldown": cooldown_seconds,
            },
            {
                "name": "mistral_cloud",
                "kind": "cloud",
                "base_url": os.getenv("MISTRAL_BASE_URL", "https://api.mistral.ai/v1"),
                "api_key": ms_key,
                "supports_tools": True,
                "cooldown": cooldown_seconds,
            },
        ]

    def is_circuit_open(self, name: str) -> bool:
        with self._lock:
            return time.time() < self._circuit_open_until.get(name, 0.0)

    def is_in_cooldown(self, name: str) -> bool:
        with self._lock:
            return time.time() < self._cooldown_until.get(name, 0.0)

    @property
    def budget(self) -> BudgetGuard:
        return self.budget_guard

    @budget.setter
    def budget(self, value: BudgetGuard) -> None:
        self.budget_guard = value

    @staticmethod
    def _model_key(upstream_name: str, model_id: str) -> str:
        return f"{upstream_name}::{model_id}"

    def is_model_circuit_open(self, upstream_name: str, model_id: str) -> bool:
        with self._lock:
            return time.time() < self._model_circuit_open_until.get(self._model_key(upstream_name, model_id), 0.0)

    def record_model_success(self, upstream_name: str, model_id: str) -> None:
        with self._lock:
            key = self._model_key(upstream_name, model_id)
            self._model_consec_failures.pop(key, None)
            self._model_circuit_open_until.pop(key, None)

    def record_model_failure(
        self,
        upstream_name: str,
        model_id: str,
        *,
        trip_immediately: bool = False,
        cooldown_seconds: float | None = None,
    ) -> None:
        with self._lock:
            now = time.time()
            key = self._model_key(upstream_name, model_id)
            cnt = self._model_consec_failures.get(key, 0) + 1
            self._model_consec_failures[key] = cnt
            if trip_immediately:
                self._model_circuit_open_until[key] = now + self.circuit_breaker_seconds
            elif cooldown_seconds is not None:
                dur = float(cooldown_seconds)
                if dur < 1.0:
                    dur = self.cooldown_seconds
                self._model_circuit_open_until[key] = now + dur
            elif cnt >= 2:
                self._model_circuit_open_until[key] = now + self.circuit_breaker_seconds

    def _add_alert(self, upstream: str, error_class: str, status_code: int, detail: str) -> None:
        self._alerts.append(
            {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "upstream": upstream,
                "error_class": error_class,
                "status": status_code,
                "detail": redact_secrets(detail, max_len=200),
            }
        )
        if len(self._alerts) > 50:
            self._alerts = self._alerts[-50:]

    def record_success(self, name: str) -> None:
        with self._lock:
            self._last_used[name] = time.time()
            self._consec_failures[name] = 0
            self._circuit_open_until.pop(name, None)
            self._cooldown_until.pop(name, None)

    def record_failure(
        self,
        name: str,
        *,
        trip_immediately: bool = False,
        status_code: int = 502,
        error_class: str = "transient",
    ) -> None:
        with self._lock:
            now = time.time()
            self._last_used[name] = now
            cnt = self._consec_failures.get(name, 0) + 1
            self._consec_failures[name] = cnt
            if trip_immediately or cnt >= 2:
                self._circuit_open_until[name] = now + self.circuit_breaker_seconds
            if trip_immediately:
                self._add_alert(name, error_class, status_code, f"Circuit opened immediately on HTTP {status_code}")

    def record_rate_limit(self, name: str, retry_after: float) -> None:
        with self._lock:
            now = time.time()
            self._last_used[name] = now
            self._cooldown_until[name] = max(self._cooldown_until.get(name, 0.0), now + float(retry_after))
            self._add_alert(name, "rate_limit", 429, f"Honoring Retry-After={round(retry_after, 2)}s")

    def pick_upstream(
        self,
        has_tools: bool = False,
        gpu_locked: bool | None = None,
        *,
        task: str = "",
        allow_cloud: bool = True,
    ) -> dict[str, Any] | None:
        cands = self.pick_candidates(has_tools=has_tools, gpu_locked=gpu_locked, task=task, allow_cloud=allow_cloud)
        return cands[0] if cands else None

    def pick_candidates(
        self,
        has_tools: bool = False,
        gpu_locked: bool | None = None,
        *,
        task: str = "",
        allow_cloud: bool = True,
    ) -> list[dict[str, Any]]:
        """Return deterministically ordered eligible upstreams (no blind cloud round-robin)."""
        if gpu_locked is None:
            gpu_locked = GPU_LOCK.exists()
        policy = TASK_ROUTING_POLICY.get(task.strip().lower(), {}) if task else {}
        effective_allow_cloud = bool(allow_cloud) and bool(policy.get("allow_cloud", True))
        preferred_order: list[str] = list(policy.get("preferred_upstreams") or [])
        max_remote = int(policy.get("max_remote_attempts", 2)) if policy else None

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
                if now < self._cooldown_until.get(name, 0.0):
                    continue

                if is_remote:
                    if not effective_allow_cloud:
                        continue
                    if (now - self._last_used.get(name, 0.0)) < upstream.get("cooldown", self.cooldown_seconds):
                        continue
                    remote.append(upstream)
                    continue

                if gpu_locked and str(upstream.get("resource_class", "gpu")).strip().lower() != "cpu":
                    continue
                local.append(upstream)

        if preferred_order:
            rank = {n: idx for idx, n in enumerate(preferred_order)}
            local.sort(key=lambda u: rank.get(u["name"], 999))
            remote.sort(key=lambda u: rank.get(u["name"], 999))
        if max_remote is not None:
            remote = remote[: max(0, max_remote)]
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

    def _apply_error_classification(
        self, upstream_name: str, cls: dict[str, Any], model_id: str = ""
    ) -> None:
        if cls["error_class"] == "rate_limit":
            retry_after = float(cls["retry_after"] or self.cooldown_seconds)
            self.record_rate_limit(upstream_name, retry_after)
            if model_id:
                self.record_model_failure(upstream_name, model_id, cooldown_seconds=retry_after)
        elif cls["record_failure"]:
            self.record_failure(
                upstream_name,
                trip_immediately=bool(cls["trip_circuit_immediately"]),
                status_code=int(cls["status_code"]),
                error_class=str(cls["error_class"]),
            )
            if model_id:
                self.record_model_failure(
                    upstream_name, model_id, trip_immediately=bool(cls["trip_circuit_immediately"])
                )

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
        task_name = str(payload.get("task", "") or "").strip().lower()
        privacy_mode = str(payload.get("privacy", "") or "").strip().lower()
        allow_cloud = privacy_mode != "local_only" and task_name != "local_only"

        try:
            pinned = _parse_gateway_model_pin(requested_model)
        except ValueError as exc:
            error = {"error": "INVALID_MODEL_ROUTE", "detail": str(exc)}
            return 400, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"

        forwarded_payload = {k: v for k, v in payload.items() if k not in ("task", "privacy")}
        if pinned:
            forwarded_payload["model"] = pinned["model_id"]
            required_upstream = pinned["upstream_name"]
            if not allow_cloud and required_upstream in _CLOUD_UPSTREAM_NAMES:
                error = {
                    "error": "LOCAL_ONLY_POLICY_BLOCKED",
                    "provider": pinned["provider"],
                    "detail": "Cloud provider blocked by local_only privacy policy.",
                }
                _log_route(required_upstream, requested_model, 403, 0, task=task_name, error_class="privacy_blocked")
                return 403, json.dumps(error, ensure_ascii=False).encode("utf-8"), "policy:local_only"

            if self.is_model_circuit_open(required_upstream, pinned["model_id"]):
                error = {
                    "error": "ALL_MODEL_CIRCUITS_OPEN",
                    "provider": pinned["provider"],
                    "model": pinned["model_id"],
                    "detail": "Per-model circuit is open for the pinned provider/model. No fallback attempted.",
                }
                return 503, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"

            eligible = self.pick_candidates(has_tools=bool(payload.get("tools")), task=task_name, allow_cloud=allow_cloud)
            candidates = [u for u in eligible if u.get("name") == required_upstream][:1]
            if not candidates:
                error = {
                    "error": "PINNED_PROVIDER_UNAVAILABLE",
                    "provider": pinned["provider"],
                    "model": pinned["model_id"],
                    "detail": "Pinned provider is unavailable, in cooldown, or circuit-open. No fallback attempted.",
                }
                return 503, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"
        else:
            candidates = self.pick_candidates(
                has_tools=bool(payload.get("tools")),
                task=task_name,
                allow_cloud=allow_cloud,
            )[: max(1, max_attempts)]

        _fwd_model = str(forwarded_payload.get("model", "") or "")
        if _fwd_model:
            candidates = [
                u for u in candidates if not self.is_model_circuit_open(str(u["name"]), _fwd_model)
            ]

        if not candidates:
            err_code = "LOCAL_ONLY_POLICY_BLOCKED" if not allow_cloud else "NO_ELIGIBLE_UPSTREAM"
            error = {"error": err_code, "detail": "All eligible providers are unavailable or blocked by policy."}
            return 503, json.dumps(error, ensure_ascii=False).encode("utf-8"), "none"

        raw_body = json.dumps(forwarded_payload, ensure_ascii=False).encode("utf-8")
        last_code = 502
        last_body = json.dumps({"error": "ALL_UPSTREAMS_FAILED"}).encode("utf-8")
        last_name = "none"

        for idx, upstream in enumerate(candidates):
            last_name = upstream["name"]
            fallback_used = idx > 0
            kind = str(upstream.get("kind", "local")).lower()
            is_remote = kind in {"cloud", "remote"} or upstream.get("resource_class") == "remote"

            if is_remote:
                est_tokens = int(forwarded_payload.get("max_tokens") or 0)
                budget_ok, budget_info = self.budget_guard.check_budget(est_tokens)
                if not budget_ok:
                    _log_route(
                        upstream["name"], requested_model, 429, 0,
                        task=task_name, error_class="budget_exceeded", fallback_used=fallback_used,
                    )
                    err_payload = {"error": "BUDGET_EXCEEDED", "upstream": upstream["name"], "budget": budget_info}
                    return 429, json.dumps(err_payload, ensure_ascii=False).encode("utf-8"), f"{upstream['name']}:budget"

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
            resp_headers: Any = None
            try:
                if request_fn is not None:
                    fn_res = request_fn(upstream, forwarded_payload, timeout_sec)
                    if len(fn_res) == 3:
                        code, resp_bytes, resp_headers = fn_res
                    else:
                        code, resp_bytes = fn_res
                else:
                    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                        resp_bytes = resp.read()
                        code = resp.status
                        resp_headers = resp.headers

                dur_ms = int((time.time() - t0) * 1000)
                if 200 <= code < 300:
                    tokens_used = 0
                    try:
                        parsed_resp = json.loads(resp_bytes.decode("utf-8"))
                        tokens_used = int((parsed_resp.get("usage") or {}).get("total_tokens") or 0)
                    except Exception:
                        pass
                    if is_remote:
                        self.budget_guard.record_usage(tokens_used)
                    self.record_success(upstream["name"])
                    _fwd = str(forwarded_payload.get("model", "") or "")
                    if _fwd:
                        self.record_model_success(upstream["name"], _fwd)
                    _log_route(
                        upstream["name"], requested_model, code, dur_ms,
                        task=task_name, error_class="ok", fallback_used=fallback_used, tokens_used=tokens_used,
                    )
                    if dedup_key:
                        self.store_cached_response(dedup_key, code, resp_bytes, upstream["name"])
                    return code, resp_bytes, upstream["name"]

                cls = classify_http_error(
                    code, headers=resp_headers,
                    default_cooldown=float(upstream.get("cooldown", self.cooldown_seconds) or self.cooldown_seconds),
                )
                self._apply_error_classification(upstream["name"], cls, str(forwarded_payload.get("model", "") or ""))
                _log_route(
                    upstream["name"], requested_model, code, dur_ms,
                    task=task_name, error_class=cls["error_class"],
                    retry_after=cls["retry_after"], fallback_used=fallback_used,
                )
                last_code, last_body = code, resp_bytes
                if not cls["allow_fallback"]:
                    break
            except urllib.error.HTTPError as err:
                dur_ms = int((time.time() - t0) * 1000)
                err_body = err.read()
                cls = classify_http_error(
                    err.code, headers=getattr(err, "headers", None),
                    default_cooldown=float(upstream.get("cooldown", self.cooldown_seconds) or self.cooldown_seconds),
                )
                self._apply_error_classification(upstream["name"], cls, str(forwarded_payload.get("model", "") or ""))
                _log_route(
                    upstream["name"], requested_model, err.code, dur_ms,
                    task=task_name, error_class=cls["error_class"],
                    retry_after=cls["retry_after"], fallback_used=fallback_used,
                )
                last_code, last_body = err.code, err_body
                if not cls["allow_fallback"]:
                    break
            except Exception as exc:
                dur_ms = int((time.time() - t0) * 1000)
                cls = classify_http_error(None, exc=exc)
                self._apply_error_classification(upstream["name"], cls, str(forwarded_payload.get("model", "") or ""))
                _log_route(
                    upstream["name"], requested_model, cls["status_code"], dur_ms,
                    task=task_name, error_class=cls["error_class"], fallback_used=fallback_used,
                )
                last_code = cls["status_code"]
                last_body = json.dumps({"error": redact_secrets(f"{upstream['name']}: {exc}")}).encode("utf-8")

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
                        "in_cooldown": now < self._cooldown_until.get(u["name"], 0.0),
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
                "budget": self.budget_guard.snapshot(),
                "alerts": list(self._alerts[-10:]),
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


def _log_route(
    upstream: str,
    model: str,
    status: int,
    duration_ms: int,
    *,
    task: str = "",
    error_class: str = "",
    retry_after: float | None = None,
    fallback_used: bool = False,
    tokens_used: int = 0,
) -> None:
    try:
        AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        rec: dict[str, Any] = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "upstream": redact_secrets(upstream, max_len=80),
            "model": redact_secrets(model, max_len=120),
            "task": task or "unspecified",
            "status": int(status),
            "error_class": error_class or ("ok" if 200 <= status < 300 else "error"),
            "duration_ms": int(duration_ms),
            "fallback_used": bool(fallback_used),
            "tokens_used": int(tokens_used),
        }
        if retry_after is not None:
            rec["retry_after"] = round(float(retry_after), 3)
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

        code, resp_bytes, src = CONTROLLER.execute_chat_completion(payload, timeout_sec=240.0)
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(resp_bytes)))
        self.send_header("X-Studio-Upstream", str(src))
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
