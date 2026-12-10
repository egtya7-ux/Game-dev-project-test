"""Shared Production AI Routing Policy, HTTP Error Classifier, Budget Guard & Audit Redaction.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Used by both `AutonomousPipeline/hybrid_gateway.py` and `Assets/_Pipeline/ai_router.py` to enforce:
- Explicit HTTP error classification (429 Retry-After, 401/402/403 immediate circuit break,
  400/422 client error pass-through, 5xx/timeout bounded transient failover)
- Deterministic task-based primary + at most 1 equivalent secondary (no blind round-robin)
- Privacy gate (`local_only` never leaks to cloud)
- Request/token budget ceiling (`BUDGET_EXCEEDED`)
- Secret and raw-prompt redaction for JSONL audit logs
"""

from __future__ import annotations

import email.utils
import random
import re
import threading
import time
from typing import Any

# Explicit deterministic routing order per task (at most 1 primary + 1 equivalent fallback
# per remote tier; local remains preferred when eligible and GPU-safe).
TASK_ROUTING_POLICY: dict[str, dict[str, Any]] = {
    "general_chat": {
        "preferred_upstreams": ["ollama_local", "localai_ram", "openrouter_cloud", "nvidia_cloud"],
        "max_remote_attempts": 2,
        "allow_cloud": True,
    },
    "coding": {
        "preferred_upstreams": ["ollama_local", "localai_ram", "openrouter_cloud", "mistral_cloud"],
        "max_remote_attempts": 2,
        "allow_cloud": True,
    },
    "planning": {
        "preferred_upstreams": ["ollama_local", "localai_ram", "openrouter_cloud", "nvidia_cloud"],
        "max_remote_attempts": 2,
        "allow_cloud": True,
    },
    "vision": {
        "preferred_upstreams": ["ollama_local", "nvidia_cloud", "openrouter_cloud"],
        "max_remote_attempts": 2,
        "allow_cloud": True,
    },
    "classification": {
        "preferred_upstreams": ["ollama_local", "localai_ram", "nvidia_cloud", "openrouter_cloud"],
        "max_remote_attempts": 2,
        "allow_cloud": True,
    },
    "local_only": {
        "preferred_upstreams": ["ollama_local", "localai_ram"],
        "max_remote_attempts": 0,
        "allow_cloud": False,
    },
}

_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{8,}", re.I),
    re.compile(r"([?&]key=)[^&\s\"']+", re.I),
    re.compile(r"\b(sk-[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"\b(nvapi-[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"\b(AIza[A-Za-z0-9_\-]{16,})\b"),
    re.compile(r"\b(gsk_[A-Za-z0-9_\-]{12,})\b"),
]


def redact_secrets(text: Any, max_len: int = 300) -> str:
    """Strip API keys/tokens from error messages or audit fields."""
    raw = str(text or "")
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 1 and pat.pattern.startswith("("):
            raw = pat.sub(r"\1[REDACTED]", raw)
        else:
            raw = pat.sub("[REDACTED]", raw)
    if len(raw) > max_len:
        raw = raw[:max_len] + "..."
    return raw


def parse_retry_after(
    headers: Any = None,
    *,
    default_seconds: float = 15.0,
    min_seconds: float = 0.1,
    max_seconds: float = 3600.0,
    add_jitter: bool = False,
) -> float:
    """Parse HTTP Retry-After header (numeric seconds or RFC 7231 HTTP-date)."""
    raw_val: str | None = None
    if headers is not None:
        if isinstance(headers, dict):
            for k, v in headers.items():
                if str(k).lower() == "retry-after":
                    raw_val = str(v).strip()
                    break
        elif hasattr(headers, "get"):
            v = headers.get("Retry-After") or headers.get("retry-after")
            if v is not None:
                raw_val = str(v).strip()

    parsed: float | None = None
    if raw_val:
        try:
            parsed = float(raw_val)
        except ValueError:
            try:
                dt = email.utils.parsedate_to_datetime(raw_val)
                parsed = max(0.0, dt.timestamp() - time.time())
            except Exception:
                parsed = None

    delay = default_seconds if parsed is None else parsed
    if add_jitter:
        delay += random.uniform(0.05, 0.25)
    return max(min_seconds, min(max_seconds, delay))


def classify_http_error(
    status_code: int | None,
    *,
    headers: Any = None,
    exc: BaseException | None = None,
    default_cooldown: float = 15.0,
) -> dict[str, Any]:
    """Classify an upstream HTTP status or transport exception into an explicit routing action.

    Policy:
      - 401 / 402 / 403 -> auth_or_billing: trip circuit immediately, raise alert, DO NOT fallback/rotate.
      - 429             -> rate_limit: honor Retry-After cooldown, DO NOT rotate to bypass quota.
      - 400 / 404 / 422 -> client_error: return to caller, DO NOT penalize upstream or fallback.
      - 5xx             -> transient_server: record failure, bounded fallback allowed.
      - Timeout / Net   -> transient_network: record failure, bounded fallback allowed.
    """
    if status_code in (401, 402, 403):
        return {
            "error_class": "auth_or_billing",
            "status_code": status_code,
            "record_failure": True,
            "trip_circuit_immediately": True,
            "allow_fallback": False,
            "retry_after": None,
            "alert": True,
        }
    if status_code == 429:
        retry_after = parse_retry_after(headers, default_seconds=default_cooldown, add_jitter=False)
        return {
            "error_class": "rate_limit",
            "status_code": 429,
            "record_failure": False,
            "trip_circuit_immediately": False,
            "allow_fallback": False,
            "retry_after": retry_after,
            "alert": True,
        }
    if status_code is not None and 400 <= status_code < 500:
        return {
            "error_class": "client_error",
            "status_code": status_code,
            "record_failure": False,
            "trip_circuit_immediately": False,
            "allow_fallback": False,
            "retry_after": None,
            "alert": False,
        }
    if status_code is not None and 500 <= status_code < 600:
        return {
            "error_class": "transient_server",
            "status_code": status_code,
            "record_failure": True,
            "trip_circuit_immediately": False,
            "allow_fallback": True,
            "retry_after": None,
            "alert": False,
        }
    return {
        "error_class": "transient_network",
        "status_code": 504 if isinstance(exc, TimeoutError) else 502,
        "record_failure": True,
        "trip_circuit_immediately": False,
        "allow_fallback": True,
        "retry_after": None,
        "alert": False,
    }


class BudgetGuard:
    """Thread-safe sliding-window request and token ceiling for cloud providers."""

    def __init__(
        self,
        *,
        max_requests: int = 200,
        max_tokens: int = 500_000,
        window_seconds: float = 3600.0,
    ) -> None:
        self.max_requests = max_requests
        self.max_tokens = max_tokens
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._events: list[tuple[float, int]] = []

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        self._events = [(ts, tok) for ts, tok in self._events if ts >= cutoff]

    def check_budget(self, estimated_tokens: int = 0) -> tuple[bool, dict[str, Any]]:
        now = time.time()
        with self._lock:
            self._prune(now)
            used_reqs = len(self._events)
            used_tokens = sum(tok for _, tok in self._events)
            snapshot = {
                "used_requests": used_reqs,
                "max_requests": self.max_requests,
                "used_tokens": used_tokens,
                "max_tokens": self.max_tokens,
                "window_seconds": self.window_seconds,
            }
            if self.max_requests > 0 and used_reqs >= self.max_requests:
                return False, {**snapshot, "reason": "MAX_CLOUD_REQUESTS_EXCEEDED"}
            if self.max_tokens > 0 and (used_tokens + max(0, estimated_tokens)) > self.max_tokens:
                return False, {**snapshot, "reason": "MAX_CLOUD_TOKENS_EXCEEDED"}
            return True, snapshot

    def record_usage(self, tokens: int = 0) -> None:
        now = time.time()
        with self._lock:
            self._prune(now)
            self._events.append((now, max(0, int(tokens))))

    def snapshot(self) -> dict[str, Any]:
        _, snap = self.check_budget(0)
        return snap
