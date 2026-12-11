"""Phase 11 Real-HTTP End-to-End Integration Tests — AI Routing Hardening.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Uses REAL local ThreadingHTTPServer mock upstreams + REAL HybridGateway HTTP server
+ REAL CloudProviderPool HTTP calls over localhost (zero GPU, zero paid cloud spend,
zero string-matching stub tests).
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

WORKTREE_AUTO = Path(__file__).resolve().parent.parent
WORKTREE_PIPE = WORKTREE_AUTO.parent / "Assets" / "_Pipeline"
for _p in (str(WORKTREE_AUTO), str(WORKTREE_PIPE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ai_router  # noqa: E402
import hybrid_gateway  # noqa: E402
from tools import routing_policy  # noqa: E402


class _MockUpstreamServer:
    """Real local HTTP server simulating an OpenAI-compatible or Gemini upstream."""

    def __init__(self, handler_fn: Any) -> None:
        self.hits: list[dict[str, Any]] = []
        self._handler_fn = handler_fn
        parent = self

        class _H(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    body = {}
                parent.hits.append({"path": self.path, "body": body, "auth": self.headers.get("Authorization", "")})
                status, resp_obj, extra_headers = parent._handler_fn(self.path, body, len(parent.hits))
                payload = json.dumps(resp_obj).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                for hk, hv in (extra_headers or {}).items():
                    self.send_header(hk, str(hv))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _H)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _LiveGatewayHarness:
    """Runs the real hybrid_gateway.GatewayHandler on an ephemeral port with isolated audit log."""

    def __init__(self, controller: hybrid_gateway.HybridRouteController, audit_log_path: Path) -> None:
        self._orig_ctrl = hybrid_gateway.CONTROLLER
        self._orig_log = hybrid_gateway.AUDIT_LOG
        hybrid_gateway.CONTROLLER = controller
        hybrid_gateway.AUDIT_LOG = audit_log_path
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), hybrid_gateway.GatewayHandler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()

    def post_chat(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any], dict[str, str]]:
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8")), dict(resp.headers.items())
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = {"raw": raw}
            return err.code, parsed, dict(err.headers.items())

    def get_health(self) -> dict[str, Any]:
        with urllib.request.urlopen(f"{self.base_url}/health", timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        hybrid_gateway.CONTROLLER = self._orig_ctrl
        hybrid_gateway.AUDIT_LOG = self._orig_log


class TestPhase11RoutingHardeningRealHTTP(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="phase11_routing_")
        self.audit_log = Path(self._tmp.name) / "hybrid_gateway.jsonl"
        self._servers: list[Any] = []

    def tearDown(self) -> None:
        for srv in reversed(self._servers):
            srv.close()
        self._tmp.cleanup()

    def _spawn_mock(self, fn: Any) -> _MockUpstreamServer:
        srv = _MockUpstreamServer(fn)
        self._servers.append(srv)
        return srv

    def _spawn_gateway(self, ctrl: hybrid_gateway.HybridRouteController) -> _LiveGatewayHarness:
        gw = _LiveGatewayHarness(ctrl, self.audit_log)
        self._servers.append(gw)
        return gw

    def _read_audit_rows(self) -> list[dict[str, Any]]:
        if not self.audit_log.is_file():
            return []
        return [json.loads(line) for line in self.audit_log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def test_01_real_http_429_honors_retry_after_and_blocks_blind_rotation(self) -> None:
        primary = self._spawn_mock(lambda p, b, n: (429, {"error": "rate_limited"}, {"Retry-After": "3"}))
        secondary = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "should_not_be_called"}}]}, {}))

        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0, circuit_breaker_seconds=60.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": primary.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
            {"name": "nvidia_cloud", "kind": "cloud", "base_url": secondary.base_url, "api_key": "k2", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        code, _body, _hdrs = gw.post_chat({"model": "auto", "messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(code, 429)
        self.assertEqual(len(primary.hits), 1)
        self.assertEqual(len(secondary.hits), 0, "429 must NOT blindly rotate to secondary to bypass quota")
        self.assertTrue(ctrl.is_in_cooldown("openrouter_cloud"))
        rows = self._read_audit_rows()
        self.assertTrue(any(r["error_class"] == "rate_limit" and r.get("retry_after") == 3.0 for r in rows))

    def test_02_real_http_401_402_403_trips_circuit_immediately_and_alerts(self) -> None:
        for err_code in (401, 402, 403):
            with self.subTest(http_status=err_code):
                primary = self._spawn_mock(lambda p, b, n, c=err_code: (c, {"error": f"status_{c}"}, {}))
                secondary = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "nope"}}]}, {}))
                ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0, circuit_breaker_seconds=60.0)
                ctrl.upstreams = [
                    {"name": "openrouter_cloud", "kind": "cloud", "base_url": primary.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
                    {"name": "nvidia_cloud", "kind": "cloud", "base_url": secondary.base_url, "api_key": "k2", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
                ]
                gw = self._spawn_gateway(ctrl)

                code, _body, _hdrs = gw.post_chat({"model": "auto", "messages": [{"role": "user", "content": f"test {err_code}"}]})
                self.assertEqual(code, err_code)
                self.assertEqual(len(secondary.hits), 0)
                self.assertTrue(ctrl.is_circuit_open("openrouter_cloud"), f"HTTP {err_code} must trip breaker immediately on first failure")
                health = gw.get_health()
                self.assertTrue(any(a["error_class"] == "auth_or_billing" and a["status"] == err_code for a in health["alerts"]))

    def test_03_real_http_400_returns_directly_without_tripping_breaker(self) -> None:
        primary = self._spawn_mock(lambda p, b, n: (400, {"error": "bad_request"}, {}))
        secondary = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "nope"}}]}, {}))
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0, circuit_breaker_seconds=60.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": primary.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
            {"name": "nvidia_cloud", "kind": "cloud", "base_url": secondary.base_url, "api_key": "k2", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        for i in range(3):
            code, _body, _hdrs = gw.post_chat({"model": "auto", "messages": [{"role": "user", "content": f"bad {i}"}]})
            self.assertEqual(code, 400)
        self.assertEqual(len(secondary.hits), 0)
        self.assertFalse(ctrl.is_circuit_open("openrouter_cloud"))

    def test_04_real_http_503_bounded_failover_with_explicit_fallback_audit(self) -> None:
        primary = self._spawn_mock(lambda p, b, n: (503, {"error": "overloaded"}, {}))
        secondary = self._spawn_mock(
            lambda p, b, n: (
                200,
                {"choices": [{"message": {"content": "OK_SECONDARY"}}], "usage": {"total_tokens": 123}},
                {},
            )
        )
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0, circuit_breaker_seconds=60.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": primary.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
            {"name": "nvidia_cloud", "kind": "cloud", "base_url": secondary.base_url, "api_key": "k2", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        code, body, hdrs = gw.post_chat({"model": "auto", "task": "planning", "messages": [{"role": "user", "content": "plan"}]})
        self.assertEqual(code, 200)
        self.assertEqual(body["choices"][0]["message"]["content"], "OK_SECONDARY")
        self.assertEqual(hdrs.get("X-Studio-Upstream"), "nvidia_cloud")
        self.assertEqual(ctrl.budget_guard.snapshot()["used_tokens"], 123)
        rows = self._read_audit_rows()
        self.assertTrue(any(r["upstream"] == "nvidia_cloud" and r["fallback_used"] is True and r["tokens_used"] == 123 for r in rows))

    def test_05_privacy_local_only_strictly_blocks_cloud_dispatch(self) -> None:
        cloud = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "leaked"}}]}, {}))
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": cloud.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        code1, body1, _ = gw.post_chat({"model": "auto", "privacy": "local_only", "messages": [{"role": "user", "content": "secret"}]})
        self.assertEqual(code1, 503)
        self.assertEqual(body1["error"], "LOCAL_ONLY_POLICY_BLOCKED")

        code2, body2, _ = gw.post_chat({"model": "openrouter::qwen3", "privacy": "local_only", "messages": [{"role": "user", "content": "secret2"}]})
        self.assertEqual(code2, 403)
        self.assertEqual(body2["error"], "LOCAL_ONLY_POLICY_BLOCKED")
        self.assertEqual(len(cloud.hits), 0)

    def test_06_budget_ceiling_blocks_overspend_on_requests_and_tokens(self) -> None:
        cloud = self._spawn_mock(
            lambda p, b, n: (200, {"choices": [{"message": {"content": f"ok_{n}"}}], "usage": {"total_tokens": 80}}, {})
        )
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0, max_cloud_requests=1, max_cloud_tokens=100)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": cloud.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        c1, _, _ = gw.post_chat({"model": "auto", "messages": [{"role": "user", "content": "req1"}]})
        c2, b2, _ = gw.post_chat({"model": "auto", "messages": [{"role": "user", "content": "req2"}]})
        self.assertEqual(c1, 200)
        self.assertEqual(c2, 429)
        self.assertEqual(b2["error"], "BUDGET_EXCEEDED")
        self.assertEqual(len(cloud.hits), 1)

    def test_07_explicit_cloud_pinning_strips_prefix_and_blocks_cross_fallback(self) -> None:
        or_srv = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "or_ok"}}]}, {}))
        nv_srv = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "nv_ok"}}]}, {}))
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": or_srv.base_url, "api_key": "k1", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
            {"name": "nvidia_cloud", "kind": "cloud", "base_url": nv_srv.base_url, "api_key": "k2", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        c1, _, _ = gw.post_chat({"model": "openrouter::qwen/qwen3-8b", "messages": [{"role": "user", "content": "pinned"}]})
        self.assertEqual(c1, 200)
        self.assertEqual(or_srv.hits[0]["body"]["model"], "qwen/qwen3-8b")
        self.assertEqual(len(nv_srv.hits), 0)

        ctrl.record_failure("openrouter_cloud", trip_immediately=True, status_code=401, error_class="auth_or_billing")
        c2, b2, _ = gw.post_chat({"model": "openrouter::qwen/qwen3-8b", "messages": [{"role": "user", "content": "pinned2"}]})
        self.assertEqual(c2, 503)
        self.assertEqual(b2["error"], "PINNED_PROVIDER_UNAVAILABLE")
        self.assertEqual(len(nv_srv.hits), 0)

    def test_08_audit_log_redacts_secrets_and_never_logs_raw_prompts(self) -> None:
        secret_prompt = "TOP_SECRET_PROMPT_VALUE sk-live-secret1234567890"
        cloud = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "done"}}]}, {}))
        ctrl = hybrid_gateway.HybridRouteController(cooldown_seconds=0.0)
        ctrl.upstreams = [
            {"name": "openrouter_cloud", "kind": "cloud", "base_url": cloud.base_url, "api_key": "sk-super-secret-key-9999999", "supports_tools": True, "resource_class": "remote", "cooldown": 0.0},
        ]
        gw = self._spawn_gateway(ctrl)

        code, _, _ = gw.post_chat({"model": "openrouter::qwen3", "messages": [{"role": "user", "content": secret_prompt}]})
        self.assertEqual(code, 200)
        raw_log = self.audit_log.read_text(encoding="utf-8")
        self.assertNotIn("TOP_SECRET_PROMPT_VALUE", raw_log)
        self.assertNotIn("sk-live-secret1234567890", raw_log)
        self.assertNotIn("sk-super-secret-key-9999999", raw_log)
        redacted = routing_policy.redact_secrets("Bearer nvapi-abcdef1234567890 https://x?key=AIzaSySecretKey1234567890123456")
        self.assertNotIn("nvapi-abcdef1234567890", redacted)
        self.assertNotIn("AIzaSySecretKey1234567890123456", redacted)

    def test_09_ai_router_gemini_task_selection_and_error_classification_real_http(self) -> None:
        mode = {"status": 200, "headers": {}}

        def gemini_handler(path: str, body: dict, n: int):
            if mode["status"] == 200:
                return 200, {
                    "candidates": [{"content": {"parts": [{"text": "GEMINI_PRO_OK"}]}}],
                    "usageMetadata": {"totalTokenCount": 77},
                }, {}
            return mode["status"], {"error": "simulated"}, mode["headers"]

        gem_srv = self._spawn_mock(gemini_handler)
        sec_srv = self._spawn_mock(lambda p, b, n: (200, {"choices": [{"message": {"content": "SEC_OK"}}]}, {}))

        pool = ai_router.CloudProviderPool(circuit_breaker_seconds=60.0)
        pool.keys = {"GEMINI_API_KEY": "AIzaSyFakeTestKey1234567890123456", "OPENROUTER_API_KEY": "sk-or-test-1234567890"}
        pool.catalog = {
            "generated_at": "2026-11-30T00:00:00Z",
            "providers": {
                "gemini": {
                    "url": f"http://127.0.0.1:{gem_srv.port}/v1beta/models/{{model}}:generateContent",
                    "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
                },
                "openrouter": {
                    "url": f"{sec_srv.base_url}/chat/completions",
                    "models": ["qwen/qwen3:free"],
                },
            },
        }

        # 1) Coding task must select gemini-2.5-pro (NOT hardcoded gemini-2.5-flash!)
        res_ok = pool.call_cloud("write code", task="coding", preferred_provider="gemini")
        self.assertTrue(res_ok["ok"], msg=res_ok)
        self.assertEqual(res_ok["model"], "gemini-2.5-pro")
        self.assertIn("/models/gemini-2.5-pro:generateContent", gem_srv.hits[0]["path"])
        self.assertEqual(res_ok["tokens_used"], 77)

        # Reset last_used for immediate next test call
        pool.last_used.clear()
        mode["status"] = 429
        mode["headers"] = {"Retry-After": "5"}
        res_429 = pool.call_cloud("rate limit test", task="coding", preferred_provider="gemini")
        self.assertFalse(res_429["ok"])
        self.assertEqual(res_429["error_class"], "rate_limit")
        self.assertEqual(res_429["retry_after"], 5.0)
        self.assertEqual(len(sec_srv.hits), 0, "CloudProviderPool must NOT rotate on 429")
        self.assertTrue(pool.is_in_cooldown("gemini"))
        self.assertNotIn("AIzaSyFakeTestKey1234567890123456", res_429["error"])

        # Reset cooldown and test 401 -> immediate circuit break
        pool.last_used.clear()
        pool.cooldown_until.clear()
        mode["status"] = 401
        mode["headers"] = {}
        res_401 = pool.call_cloud("auth fail test", task="coding", preferred_provider="gemini")
        self.assertFalse(res_401["ok"])
        self.assertEqual(res_401["error_class"], "auth_or_billing")
        self.assertTrue(pool.is_circuit_open("gemini"))
        self.assertEqual(len(sec_srv.hits), 0)

    def test_10_ai_router_privacy_gate_and_catalog_freshness(self) -> None:
        pool = ai_router.CloudProviderPool()
        pool.catalog = {"generated_at": "2026-11-30T00:00:00Z", "providers": {}}
        fresh = pool.catalog_freshness(max_age_days=7)
        self.assertTrue(fresh["catalog_stale"])

        res = pool.call_cloud("private prompt", task="general_chat", privacy="local_only")
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "CLOUD_BLOCKED_BY_PRIVACY_POLICY")


if __name__ == "__main__":
    unittest.main()
