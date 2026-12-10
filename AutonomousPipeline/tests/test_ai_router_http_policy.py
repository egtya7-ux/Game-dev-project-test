from __future__ import annotations
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT / "Assets" / "_Pipeline", ROOT / "AutonomousPipeline"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
import ai_router


class TestCloudHTTPPolicy(unittest.TestCase):
    def _pool(self):
        pool = ai_router.CloudProviderPool()
        providers = [
            {"name": "provider_a", "key": "secret-a", "url": "https://a.invalid", "models": ["model-a"]},
            {"name": "provider_b", "key": "secret-b", "url": "https://b.invalid", "models": ["model-b"]},
        ]
        pool.available_providers = lambda: providers
        return pool

    def _http_error(self, code, headers=None, body=b"upstream failed"):
        return urllib.error.HTTPError("https://provider.invalid", code, "failure", headers or {}, None)

    def test_429_honors_retry_after_and_does_not_rotate(self):
        pool = self._pool()
        err = self._http_error(429, {"Retry-After": "37"})
        with mock.patch.object(ai_router.urllib.request, "urlopen", side_effect=err) as request:
            result = pool.call_cloud("hello")
        self.assertFalse(result["ok"])
        self.assertEqual(request.call_count, 1)
        self.assertGreaterEqual(pool.cooldown_until["provider_a"] - __import__("time").time(), 36)

    def test_auth_or_billing_error_does_not_rotate_and_opens_cooldown(self):
        pool = self._pool()
        err = self._http_error(403)
        with mock.patch.object(ai_router.urllib.request, "urlopen", side_effect=err) as request:
            result = pool.call_cloud("hello")
        self.assertFalse(result["ok"])
        self.assertEqual(request.call_count, 1)
        self.assertGreater(pool.cooldown_until["provider_a"], __import__("time").time() + 590)

    def test_5xx_allows_bounded_fallback_to_next_provider(self):
        pool = self._pool()
        ok = mock.MagicMock()
        ok.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"recovered"}}]}'
        ok.__enter__.return_value.__exit__.return_value = False
        with mock.patch.object(ai_router.urllib.request, "urlopen", side_effect=[self._http_error(503), ok]) as request:
            result = pool.call_cloud("hello")
        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "provider_b")
        self.assertEqual(request.call_count, 2)

    def test_secret_in_http_error_is_redacted(self):
        token = "sk-abcdefghijklmnopqrstuvwxyz123456"
        pool = self._pool()
        err = self._http_error(401)
        err.msg = "Unauthorized Bearer " + token
        with mock.patch.object(ai_router.urllib.request, "urlopen", side_effect=err):
            result = pool.call_cloud("hello")
        self.assertNotIn(token, result["error"])
        self.assertIn("REDACTED", result["error"])


if __name__ == "__main__":
    unittest.main()
