"""Live Cloud Provider Catalog Prober & Filter (`AutonomousPipeline/tools/cloud_catalog_updater.py`).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Probes the 6 free cloud providers (`nvidia`, `openrouter`, `workers-ai`, `mistral-vibe`,
`ollama-cloud`, `opencode-free`) plus allowed Google AI Studio models (`gemini`) via real
HTTP calls, filters out EOL/404/402/403/paid/non-chat entries, masks all credentials and
Cloudflare account IDs, and atomically writes the filtered catalog to the worktree's
`Assets/_Pipeline/hermes_cloud_catalog.json`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any, Callable
import urllib.error
import urllib.request

_AUTO_ROOT = Path(__file__).resolve().parent.parent
if str(_AUTO_ROOT) not in sys.path:
    sys.path.insert(0, str(_AUTO_ROOT))

from tools.routing_policy import classify_http_error, redact_secrets

WORKTREE_ROOT = _AUTO_ROOT.parent
DEFAULT_CATALOG_PATH = WORKTREE_ROOT / "Assets" / "_Pipeline" / "hermes_cloud_catalog.json"
MAIN_GEMINI_KEY_FILE = Path(os.environ.get("GAMES_DEV_GEMINI_KEY_FILE", WORKTREE_ROOT / "Assets" / "_Pipeline" / ".gemini_key")).expanduser()
HERMES_ENV = Path.home() / ".hermes" / ".env"
HERMES_APP_ENV = Path(os.environ.get("HERMES_APP_ENV", Path.home() / "AppData" / "Local" / "hermes" / ".env")).expanduser()

HTTP_USER_AGENT = "hermes-cli/1.0"
MISTRAL_USER_AGENT = "hermes-cli/1.0"

PROVIDER_ORDER: tuple[str, ...] = (
    "nvidia",
    "openrouter",
    "workers-ai",
    "mistral-vibe",
    "ollama-cloud",
    "opencode-free",
    "gemini",
)

NVIDIA_NON_CHAT_RE = re.compile(
    r"(?i)(embed|nvclip|gliner|nemoguard|safety-guard|content-safety|bolt-e4b|rerank|bge-|e5-)"
)

NVIDIA_PRIORITY_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "z-ai/glm-5.3",
    "z-ai/glm-5.2",
    "moonshotai/kimi-k2.6",
    "minimaxai/minimax-m3",
    "minimaxai/minimax-m3.1-flash",
    "mistralai/mistral-large-4-1t-a52b",
    "nvidia/cosmos-reason2-8b",
)

OPENROUTER_PRIORITY_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
)

WORKERS_AI_FREE_MODELS: tuple[str, ...] = (
    "@cf/openai/gpt-oss-120b",
    "@cf/openai/gpt-oss-20b",
    "@cf/zai-org/glm-4.7-flash",
    "@cf/qwen/qwen3.8-27b",
    "@cf/qwen/qwen2.5-coder-32b-instruct",
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/google/gemma-4-26b-a4b-it",
    "@cf/nvidia/nemotron-3-120b-a12b",
    "@cf/qwen/qwen3-30b-a3b-fp8",
    "@cf/ibm-granite/granite-4.0-h-micro",
    "@cf/meta/llama-3.2-3b-instruct",
    "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
    "@cf/qwen/qwq-32b",
)

MISTRAL_PRIORITY_MODELS: tuple[str, ...] = (
    "codestral-latest",
    "mistral-vibe-cli-latest",
    "mistral-small-latest",
    "mistral-medium-latest",
    "ministral-8b-latest",
    "ministral-14b-latest",
)

OLLAMA_CLOUD_PRIORITY_MODELS: tuple[str, ...] = (
    "gpt-oss:20b",
    "gpt-oss:120b",
    "glm-5.3-flash",
    "minimax-m3",
    "kimi-k2.6",
    "gemma4:31b",
)

OPENCODE_EXCLUDED_MODELS: frozenset[str] = frozenset(
    {"ox-alpha-free", "deepseek-v4-flash-free", "x-preview-f-free"}
)

GEMINI_ALLOWED_MODELS: tuple[str, ...] = (
    "gemini-flash-latest",
    "gemini-pro-latest",
    "gemini-3.5-flash-lite",
)

_ENV_OVERRIDE_KEYS: tuple[str, ...] = (
    "OPENROUTER_API_KEY",
    "NVIDIA_API_KEY",
    "NVIDIA_NIM_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "MISTRAL_API_KEY",
    "MISTRAL_VIBE_API_KEY",
    "OLLAMA_API_KEY",
    "CLOUDFLARE_WORKERS_AI_API_TOKEN",
    "CLOUDFLARE_WORKERS_AI_BASE_URL",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "OPENCODE_API_KEY",
)

HttpGetFn = Callable[[str, dict[str, str], float], tuple[int, dict[str, str], Any]]
HttpPostFn = Callable[[str, dict[str, str], dict[str, Any], float], tuple[int, dict[str, str], Any]]


def load_provider_keys(worktree_root: Path | None = None) -> dict[str, str]:
    """Load provider API keys using the same precedence as ai_router.load_hermes_env_keys()."""
    keys: dict[str, str] = {}
    for env_path in (HERMES_APP_ENV, HERMES_ENV):
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                k, v = stripped.split("=", 1)
                keys[k.strip()] = v.strip().strip('"').strip("'")

    root = worktree_root or WORKTREE_ROOT
    wt_gemini_file = root / "Assets" / "_Pipeline" / ".gemini_key"
    key_file = wt_gemini_file if wt_gemini_file.exists() else (
        MAIN_GEMINI_KEY_FILE if MAIN_GEMINI_KEY_FILE.exists() else None
    )
    if key_file is not None:
        gkey = key_file.read_text(encoding="utf-8").strip()
        if gkey:
            keys["GOOGLE_API_KEY"] = gkey

    for env_k in _ENV_OVERRIDE_KEYS:
        val = os.environ.get(env_k)
        if val:
            keys[env_k] = val
    return keys


def sanitize_note(text: Any, keys: dict[str, str] | None = None, max_len: int = 240) -> str:
    """Redact API keys, tokens, and Cloudflare 32-hex account IDs from strings."""
    raw = str(text or "")
    if keys:
        for k, v in keys.items():
            if not v or len(v) < 8 or "URL" in k.upper():
                continue
            raw = raw.replace(v, "[REDACTED]")
    raw = re.sub(r"/accounts/[A-Za-z0-9_-]{8,}/", "/accounts/<ACCOUNT_ID>/", raw)
    raw = re.sub(r"(for account\s+')[^']+(')", r"\1<ACCOUNT_ID>\2", raw, flags=re.I)
    raw = re.sub(r"\b[0-9a-f]{32}\b", "<ACCOUNT_ID>", raw, flags=re.I)
    return redact_secrets(raw, max_len=max_len)


def _decode_response_body(raw_bytes: bytes) -> Any:
    """Decode JSON body when valid, otherwise return sanitized UTF-8 text."""
    txt = raw_bytes.decode("utf-8", errors="replace").strip()
    if not txt:
        return {}
    try:
        return json.loads(txt)
    except Exception:
        return txt


def _default_http_get(url: str, headers: dict[str, str], timeout_sec: float) -> tuple[int, dict[str, str], Any]:
    """Execute an HTTP GET request returning (status, headers, parsed_body)."""
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            hdrs = {k: v for k, v in resp.headers.items()} if resp.headers else {}
            return int(resp.status), hdrs, _decode_response_body(resp.read())
    except urllib.error.HTTPError as err:
        hdrs = {k: v for k, v in err.headers.items()} if err.headers else {}
        body = _decode_response_body(err.read()) if hasattr(err, "read") else str(err)
        return int(err.code), hdrs, body
    except TimeoutError:
        return 504, {}, "timeout"
    except Exception as exc:
        return 502, {}, str(exc)


def _default_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_sec: float,
) -> tuple[int, dict[str, str], Any]:
    """Execute an HTTP POST JSON request returning (status, headers, parsed_body)."""
    body_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            hdrs = {k: v for k, v in resp.headers.items()} if resp.headers else {}
            return int(resp.status), hdrs, _decode_response_body(resp.read())
    except urllib.error.HTTPError as err:
        hdrs = {k: v for k, v in err.headers.items()} if err.headers else {}
        body = _decode_response_body(err.read()) if hasattr(err, "read") else str(err)
        return int(err.code), hdrs, body
    except TimeoutError:
        return 504, {}, "timeout"
    except Exception as exc:
        return 502, {}, str(exc)


def _prioritize(candidates: list[str], priority: tuple[str, ...], limit: int) -> list[str]:
    """Order candidate IDs with priority items first while preserving uniqueness."""
    cand_set = set(candidates)
    ordered = [m for m in priority if m in cand_set]
    seen = set(ordered)
    for m in candidates:
        if m not in seen:
            ordered.append(m)
            seen.add(m)
    return ordered[: max(1, limit)]


def _extract_error_detail(body: Any, keys: dict[str, str]) -> str:
    """Extract compact sanitized error detail from JSON or text HTTP error payload."""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code") or err.get("type") or json.dumps(err)
            return sanitize_note(msg, keys=keys, max_len=140)
        if err:
            return sanitize_note(err, keys=keys, max_len=140)
        msg = body.get("message") or body.get("detail") or body.get("errors")
        if msg:
            return sanitize_note(msg, keys=keys, max_len=140)
    return sanitize_note(body, keys=keys, max_len=140)


def _probe_openai_models(
    *,
    provider: str,
    chat_url: str,
    api_key: str,
    candidates: list[str],
    http_post: HttpPostFn,
    timeout_sec: float,
    delay_sec: float,
    user_agent: str,
    keys: dict[str, str],
    retry_on_429: bool = False,
) -> tuple[list[str], dict[str, str]]:
    """Probe OpenAI-compatible chat/completions endpoints and return (ok_models, failed_notes)."""
    ok_models: list[str] = []
    failed: dict[str, str] = {}
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": user_agent,
        "Authorization": f"Bearer {api_key}",
    }
    for idx, model_id in enumerate(candidates):
        if idx > 0 and delay_sec > 0:
            time.sleep(delay_sec)
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": "Reply with ok."}],
            "max_tokens": 8,
            "temperature": 0.0,
        }
        status, hdrs, body = http_post(chat_url, headers, payload, timeout_sec)
        if status == 429 and retry_on_429:
            cls = classify_http_error(429, headers=hdrs, default_cooldown=1.5)
            wait_s = min(max(float(cls.get("retry_after") or 1.5), 1.2), 3.0)
            time.sleep(wait_s)
            status, hdrs, body = http_post(chat_url, headers, payload, timeout_sec)
        if status == 200 and isinstance(body, dict) and body.get("choices"):
            ok_models.append(model_id)
        else:
            detail = _extract_error_detail(body, keys)
            failed[model_id] = sanitize_note(f"HTTP {status}: {detail}" if detail else f"HTTP {status}", keys=keys)
    return ok_models, failed


def _probe_nvidia(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and live-probe NVIDIA NIM chat models."""
    url = "https://integrate.api.nvidia.com/v1/chat/completions"
    api_key = keys.get("NVIDIA_API_KEY") or keys.get("NVIDIA_NIM_API_KEY") or ""
    if not api_key:
        return {"url": url, "models": [], "verified_models": [], "model_count": 0, "status": "unavailable", "note": "missing NVIDIA_API_KEY"}

    hdrs = {"Accept": "application/json", "User-Agent": HTTP_USER_AGENT, "Authorization": f"Bearer {api_key}"}
    status, _, body = http_get("https://integrate.api.nvidia.com/v1/models", hdrs, timeout_sec)
    if status != 200 or not isinstance(body, dict):
        return {
            "url": url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    raw_ids = [str(m.get("id", "")).strip() for m in body.get("data", []) if isinstance(m, dict) and m.get("id")]
    chat_ids = [mid for mid in raw_ids if not NVIDIA_NON_CHAT_RE.search(mid)]
    candidates = _prioritize(chat_ids, NVIDIA_PRIORITY_MODELS, max_probes)
    if not probe_chat:
        return {
            "url": url,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok" if candidates else "unavailable",
            "note": f"discovered={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="nvidia",
        chat_url=url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=0.15,
        user_agent=HTTP_USER_AGENT,
        keys=keys,
    )
    return {
        "url": url,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": "ok" if ok_models else "unavailable",
        "note": f"verified={len(ok_models)}/{len(candidates)} via live chat probe",
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _is_openrouter_free_model(item: dict[str, Any]) -> bool:
    """Return True if an OpenRouter `/models` entry is `:free` with zero pricing."""
    if not isinstance(item, dict):
        return False
    mid = str(item.get("id", "")).strip()
    if not mid or mid.startswith("~") or not mid.endswith(":free"):
        return False
    pricing = item.get("pricing")
    if isinstance(pricing, dict):
        raw_in = pricing.get("prompt", "0")
        raw_out = pricing.get("completion", "0")
        if isinstance(raw_in, bool) or isinstance(raw_out, bool):
            return False
        p_in = "0" if raw_in is None else str(raw_in).strip()
        p_out = "0" if raw_out is None else str(raw_out).strip()
        if p_in == "":
            p_in = "0"
        if p_out == "":
            p_out = "0"
        try:
            if float(p_in) != 0.0 or float(p_out) != 0.0:
                return False
        except (ValueError, TypeError):
            return False
    return True


def _probe_openrouter(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and live-probe strictly free (`:free`) OpenRouter models."""
    url = "https://openrouter.ai/api/v1/chat/completions"
    api_key = keys.get("OPENROUTER_API_KEY") or ""
    if not api_key:
        return {"url": url, "models": [], "verified_models": [], "model_count": 0, "status": "unavailable", "note": "missing OPENROUTER_API_KEY"}

    hdrs = {"Accept": "application/json", "User-Agent": HTTP_USER_AGENT, "Authorization": f"Bearer {api_key}"}
    status, _, body = http_get("https://openrouter.ai/api/v1/models", hdrs, timeout_sec)
    if status != 200 or not isinstance(body, dict):
        return {
            "url": url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    free_ids: list[str] = [
        str(item.get("id", "")).strip()
        for item in body.get("data", [])
        if _is_openrouter_free_model(item)
    ]

    candidates = _prioritize(free_ids, OPENROUTER_PRIORITY_MODELS, max_probes)
    if not probe_chat:
        return {
            "url": url,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok" if candidates else "unavailable",
            "note": f"discovered_free={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="openrouter",
        chat_url=url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=0.25,
        user_agent=HTTP_USER_AGENT,
        keys=keys,
    )
    return {
        "url": url,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": "ok" if ok_models else "unavailable",
        "note": f"verified={len(ok_models)}/{len(candidates)} :free models via live chat probe",
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _probe_workers_ai(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Probe curated Cloudflare Workers AI free-plan `@cf/...` models directly via POST."""
    sanitized_tpl = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1/chat/completions"
    api_key = keys.get("CLOUDFLARE_WORKERS_AI_API_TOKEN") or keys.get("CLOUDFLARE_API_TOKEN") or ""
    base_url = (keys.get("CLOUDFLARE_WORKERS_AI_BASE_URL") or "").strip().rstrip("/")
    acct = (keys.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()

    if base_url:
        live_url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    elif acct:
        live_url = sanitized_tpl.format(account_id=acct)
    else:
        live_url = ""

    if not api_key or not live_url:
        return {
            "url": sanitized_tpl,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": "missing CLOUDFLARE_WORKERS_AI_API_TOKEN or CLOUDFLARE_WORKERS_AI_BASE_URL",
        }

    candidates = list(WORKERS_AI_FREE_MODELS[: max(1, max_probes)])
    if not probe_chat:
        return {
            "url": sanitized_tpl,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok",
            "note": f"curated_free={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="workers-ai",
        chat_url=live_url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=0.2,
        user_agent=HTTP_USER_AGENT,
        keys=keys,
    )
    return {
        "url": sanitized_tpl,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": "ok" if ok_models else "unavailable",
        "note": f"verified={len(ok_models)}/{len(candidates)} curated @cf free models via live chat probe",
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _probe_mistral_vibe(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and rate-limit-safely probe Mistral Vibe chat models."""
    url = "https://api.mistral.ai/v1/chat/completions"
    api_key = keys.get("MISTRAL_VIBE_API_KEY") or keys.get("MISTRAL_API_KEY") or ""
    if not api_key:
        return {"url": url, "models": [], "verified_models": [], "model_count": 0, "status": "unavailable", "note": "missing MISTRAL_VIBE_API_KEY"}

    hdrs = {"Accept": "application/json", "User-Agent": MISTRAL_USER_AGENT, "Authorization": f"Bearer {api_key}"}
    status, _, body = http_get("https://api.mistral.ai/v1/models", hdrs, timeout_sec)
    if status != 200 or not isinstance(body, dict):
        return {
            "url": url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    chat_ids: list[str] = []
    for item in body.get("data", []):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        caps = item.get("capabilities")
        if isinstance(caps, dict) and caps.get("completion_chat") is False:
            continue
        chat_ids.append(str(item["id"]).strip())

    candidates = _prioritize(chat_ids, MISTRAL_PRIORITY_MODELS, min(max_probes, 6))
    if not probe_chat:
        return {
            "url": url,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok" if candidates else "unavailable",
            "note": f"discovered_chat={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="mistral-vibe",
        chat_url=url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=1.15,
        user_agent=MISTRAL_USER_AGENT,
        keys=keys,
        retry_on_429=True,
    )
    return {
        "url": url,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": "ok" if ok_models else "unavailable",
        "note": f"verified={len(ok_models)}/{len(candidates)} via live chat probe (1.15s paced)",
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _probe_ollama_cloud(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and probe Ollama Cloud models, marking unavailable if credits/retired fail."""
    url = "https://ollama.com/v1/chat/completions"
    api_key = keys.get("OLLAMA_API_KEY") or ""
    if not api_key:
        return {"url": url, "models": [], "verified_models": [], "model_count": 0, "status": "unavailable", "note": "missing OLLAMA_API_KEY"}

    hdrs = {"Accept": "application/json", "User-Agent": HTTP_USER_AGENT, "Authorization": f"Bearer {api_key}"}
    status, _, body = http_get("https://ollama.com/v1/models", hdrs, timeout_sec)
    if status != 200 or not isinstance(body, dict):
        return {
            "url": url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    raw_ids = [str(m.get("id", "")).strip() for m in body.get("data", []) if isinstance(m, dict) and m.get("id")]
    candidates = _prioritize(raw_ids, OLLAMA_CLOUD_PRIORITY_MODELS, min(max_probes, 6))
    if not probe_chat:
        return {
            "url": url,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok" if candidates else "unavailable",
            "note": f"discovered={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="ollama-cloud",
        chat_url=url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=0.2,
        user_agent=HTTP_USER_AGENT,
        keys=keys,
    )
    if ok_models:
        note = f"verified={len(ok_models)}/{len(candidates)} via live chat probe"
        st = "ok"
    else:
        sample_err = next(iter(failed.values()), "all probes failed")
        note = sanitize_note(f"unavailable (0/{len(candidates)} live): {sample_err}", keys=keys)
        st = "unavailable"
    return {
        "url": url,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": st,
        "note": note,
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _probe_opencode_free(
    keys: dict[str, str],
    probe_chat: bool,
    max_probes: int,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and probe OpenCode Zen free models, flagging FreeUsageLimitError/FreeTierError."""
    url = "https://opencode.ai/zen/v1/chat/completions"
    api_key = keys.get("OPENCODE_API_KEY") or "public"
    hdrs = {"Accept": "application/json", "User-Agent": HTTP_USER_AGENT}
    if api_key and api_key != "public":
        hdrs["Authorization"] = f"Bearer {api_key}"

    status, _, body = http_get("https://opencode.ai/zen/v1/models", hdrs, timeout_sec)
    if status != 200 or not isinstance(body, dict):
        return {
            "url": url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    free_ids = [
        str(m.get("id", "")).strip()
        for m in body.get("data", [])
        if isinstance(m, dict)
        and m.get("id")
        and str(m["id"]).strip() not in OPENCODE_EXCLUDED_MODELS
        and (str(m["id"]).strip() == "big-pickle" or str(m["id"]).strip().endswith("-free"))
    ]
    candidates = _prioritize(free_ids, ("big-pickle",), min(max_probes, 4))
    if not probe_chat:
        return {
            "url": url,
            "models": candidates,
            "verified_models": [],
            "model_count": len(candidates),
            "status": "ok" if candidates else "unavailable",
            "note": f"discovered_free={len(candidates)} (chat probe skipped)",
        }

    ok_models, failed = _probe_openai_models(
        provider="opencode-free",
        chat_url=url,
        api_key=api_key,
        candidates=candidates,
        http_post=http_post,
        timeout_sec=timeout_sec,
        delay_sec=0.25,
        user_agent=HTTP_USER_AGENT,
        keys=keys,
    )
    if ok_models:
        note = f"verified={len(ok_models)}/{len(candidates)} via live chat probe"
        st = "ok"
    else:
        sample_err = next(iter(failed.values()), "all probes failed")
        note = sanitize_note(f"unavailable (0/{len(candidates)} live): {sample_err}", keys=keys)
        st = "unavailable"
    return {
        "url": url,
        "models": ok_models,
        "verified_models": list(ok_models),
        "model_count": len(ok_models),
        "status": st,
        "note": note,
        "probe_details": {"ok": ok_models, "failed": failed},
    }


def _probe_gemini(
    keys: dict[str, str],
    probe_chat: bool,
    timeout_sec: float,
    http_get: HttpGetFn,
    http_post: HttpPostFn,
) -> dict[str, Any]:
    """Discover and probe strictly allowlisted Google AI Studio models using x-goog-api-key."""
    tpl_url = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    api_key = keys.get("GOOGLE_API_KEY") or keys.get("GEMINI_API_KEY") or ""
    if not api_key:
        return {
            "url": tpl_url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": "missing GOOGLE_API_KEY/GEMINI_API_KEY",
        }

    get_hdrs = {
        "Accept": "application/json",
        "User-Agent": HTTP_USER_AGENT,
        "x-goog-api-key": api_key,
    }
    status, _, body = http_get("https://generativelanguage.googleapis.com/v1beta/models", get_hdrs, max(timeout_sec, 12.0))
    if status != 200 or not isinstance(body, dict):
        return {
            "url": tpl_url,
            "models": [],
            "verified_models": [],
            "model_count": 0,
            "status": "unavailable",
            "note": sanitize_note(f"models HTTP {status}: {_extract_error_detail(body, keys)}", keys=keys),
        }

    discovered = {
        str(item.get("name", "")).removeprefix("models/").strip()
        for item in body.get("models", [])
        if isinstance(item, dict) and item.get("name")
    }
    allowed_present = [m for m in GEMINI_ALLOWED_MODELS if m in discovered]
    if not probe_chat:
        return {
            "url": tpl_url,
            "models": allowed_present,
            "verified_models": [],
            "model_count": len(allowed_present),
            "status": "ok" if allowed_present else "unavailable",
            "note": f"allowlist_present={len(allowed_present)}/{len(GEMINI_ALLOWED_MODELS)} (chat probe skipped)",
        }

    verified: list[str] = []
    failed: dict[str, str] = {}
    hard_auth_or_billing = False
    post_hdrs = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": HTTP_USER_AGENT,
        "x-goog-api-key": api_key,
    }
    g_timeout = max(timeout_sec, 15.0)
    kept_models: list[str] = []

    for model_id in allowed_present:
        post_url = tpl_url.format(model=model_id)
        payload = {
            "contents": [{"parts": [{"text": "Reply with ok."}]}],
            "generationConfig": {"maxOutputTokens": 8, "temperature": 0.0},
        }
        p_status, _, p_body = http_post(post_url, post_hdrs, payload, g_timeout)
        if p_status == 503:
            time.sleep(1.5)
            p_status, _, p_body = http_post(post_url, post_hdrs, payload, g_timeout)
        if p_status == 200 and isinstance(p_body, dict) and p_body.get("candidates"):
            verified.append(model_id)
            kept_models.append(model_id)
        else:
            detail = _extract_error_detail(p_body, keys)
            failed[model_id] = sanitize_note(f"HTTP {p_status}: {detail}" if detail else f"HTTP {p_status}", keys=keys)
            if p_status in (401, 402, 403):
                hard_auth_or_billing = True
            elif p_status in (429, 503, 504, 502):
                # Transient rate limit / high demand / timeout: keep /v1beta/models-verified allowlisted ID
                kept_models.append(model_id)

    if hard_auth_or_billing and not verified:
        kept_models = []
        st = "unavailable"
    else:
        kept_models = verified + [m for m in kept_models if m not in verified]
        st = "ok" if kept_models else "unavailable"

    note = f"verified={len(verified)}/{len(allowed_present)} allowed models"
    if failed:
        note = sanitize_note(f"{note}; transient_or_err={failed}", keys=keys)

    return {
        "url": tpl_url,
        "models": kept_models,
        "verified_models": verified,
        "model_count": len(kept_models),
        "status": st,
        "note": note,
        "probe_details": {"ok": verified, "failed": failed},
    }


def build_filtered_catalog(
    *,
    keys: dict[str, str] | None = None,
    probe_chat: bool = True,
    max_probes_per_provider: int = 8,
    timeout_sec: float = 10.0,
    providers_filter: list[str] | None = None,
    http_get_fn: HttpGetFn | None = None,
    http_post_fn: HttpPostFn | None = None,
) -> dict[str, Any]:
    """Build the filtered, verified cloud catalog dictionary across configured providers."""
    resolved_keys = keys if keys is not None else load_provider_keys()
    http_get = http_get_fn or _default_http_get
    http_post = http_post_fn or _default_http_post
    selected = list(PROVIDER_ORDER) if not providers_filter else [p for p in PROVIDER_ORDER if p in providers_filter]

    providers_out: dict[str, Any] = {}
    for pname in selected:
        if pname == "nvidia":
            providers_out[pname] = _probe_nvidia(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_get, http_post)
        elif pname == "openrouter":
            providers_out[pname] = _probe_openrouter(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_get, http_post)
        elif pname == "workers-ai":
            providers_out[pname] = _probe_workers_ai(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_post)
        elif pname == "mistral-vibe":
            providers_out[pname] = _probe_mistral_vibe(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_get, http_post)
        elif pname == "ollama-cloud":
            providers_out[pname] = _probe_ollama_cloud(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_get, http_post)
        elif pname == "opencode-free":
            providers_out[pname] = _probe_opencode_free(resolved_keys, probe_chat, max_probes_per_provider, timeout_sec, http_get, http_post)
        elif pname == "gemini":
            providers_out[pname] = _probe_gemini(resolved_keys, probe_chat, timeout_sec, http_get, http_post)

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": 2,
        "providers": providers_out,
    }


def write_catalog(catalog: dict[str, Any], output_path: Path | None = None) -> Path:
    """Atomically write catalog JSON to worktree `Assets/_Pipeline/hermes_cloud_catalog.json`."""
    target = Path(output_path or DEFAULT_CATALOG_PATH).resolve()
    try:
        target.relative_to(WORKTREE_ROOT.resolve())
    except ValueError as exc:
        raise RuntimeError(f"Refusing to write catalog outside active repository/worktree: {target}") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".catalog_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target


def update_cloud_catalog(
    *,
    output_path: Path | None = None,
    probe_chat: bool = True,
    max_probes_per_provider: int = 8,
    timeout_sec: float = 10.0,
    providers_filter: list[str] | None = None,
) -> dict[str, Any]:
    """Run live provider discovery/probing and atomically persist the filtered catalog."""
    catalog = build_filtered_catalog(
        probe_chat=probe_chat,
        max_probes_per_provider=max_probes_per_provider,
        timeout_sec=timeout_sec,
        providers_filter=providers_filter,
    )
    write_catalog(catalog, output_path=output_path)
    return catalog


def summarize_catalog(catalog: dict[str, Any]) -> dict[str, Any]:
    """Return a secret-free summary of provider statuses and model counts."""
    summary: dict[str, Any] = {
        "generated_at": catalog.get("generated_at"),
        "providers": {},
    }
    for pname, pinfo in (catalog.get("providers") or {}).items():
        summary["providers"][pname] = {
            "status": pinfo.get("status"),
            "model_count": pinfo.get("model_count", 0),
            "verified_count": len(pinfo.get("verified_models") or []),
            "models": pinfo.get("models") or [],
            "note": pinfo.get("note", ""),
        }
    return summary


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for refreshing `hermes_cloud_catalog.json`."""
    parser = argparse.ArgumentParser(description="Live-probe and filter Hermes cloud provider catalog.")
    parser.add_argument("--output", type=Path, default=None, help="Output JSON path (defaults to worktree catalog)")
    parser.add_argument("--providers", type=str, default="", help="Comma-separated provider IDs to probe")
    parser.add_argument("--max-probes", type=int, default=8, help="Max chat probes per provider")
    parser.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout per request in seconds")
    parser.add_argument("--no-chat-probe", action="store_true", help="Skip live chat completion probes")
    parser.add_argument("--dry-run", action="store_true", help="Print sanitized summary without writing file")
    args = parser.parse_args(argv)

    pfilter = [p.strip() for p in args.providers.split(",") if p.strip()] if args.providers else None
    catalog = build_filtered_catalog(
        probe_chat=not args.no_chat_probe,
        max_probes_per_provider=max(1, args.max_probes),
        timeout_sec=max(1.0, args.timeout),
        providers_filter=pfilter,
    )
    if not args.dry_run:
        written = write_catalog(catalog, output_path=args.output)
        print(f"Wrote filtered catalog to: {written}")

    print(json.dumps(summarize_catalog(catalog), indent=2, ensure_ascii=False))
    free_ok = any(
        (catalog["providers"].get(p) or {}).get("status") == "ok"
        and bool((catalog["providers"].get(p) or {}).get("models"))
        for p in ("nvidia", "openrouter", "workers-ai", "mistral-vibe", "ollama-cloud", "opencode-free")
    )
    return 0 if free_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
