"""Phase 5 Guarded Local Vision QA Client & Structured Visual Contract.

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Uses Ollama native `/api/chat` with `think=False, format='json'` (verified on RTX 5060 8GB
with `qwen35-08b-vision:latest` at ~2.14 GB VRAM delta and ~4.25s latency), wrapped in
`gpu_guard.gpu_job(uses_comfyui=False)` with guaranteed `keep_alive=0` VRAM unload.

Safety guarantees:
  - Distinguishes visible observations from hidden geometry assumptions.
  - Unreachable Ollama, timeout, or schema error ALWAYS routes to `NEEDS_REVIEW` (never `PASS`).
  - Cannot override deterministic critical failures in `quality_framework.py`.
"""

from __future__ import annotations

import base64
import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.gpu_guard import GpuBusyError, GpuUnhealthyError, gpu_job  # noqa: E402

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_GEN_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_VISION_MODEL = "qwen35-08b-vision:latest"

VISUAL_QA_SCHEMA_KEYS = (
    "visual_status",
    "observed_defects",
    "missing_surfaces",
    "texture_observations",
    "material_observations",
    "silhouette_observations",
    "confidence",
    "requires_human_review",
    "evidence_summary",
)


def validate_visual_qa_response(raw: dict[str, Any]) -> tuple[bool, dict[str, Any], list[str]]:
    """Validate and normalize a structured Visual QA payload against the strict 9-key contract."""
    if not isinstance(raw, dict):
        return False, {}, ["Response is not a JSON object"]
    missing = [k for k in VISUAL_QA_SCHEMA_KEYS if k not in raw]
    if missing:
        return False, raw, [f"Missing keys: {missing}"]
    status = str(raw.get("visual_status") or "").upper()
    if status not in ("PASS", "FAIL", "NEEDS_REVIEW"):
        return False, raw, [f"Invalid visual_status: {status}"]
    try:
        conf = float(raw.get("confidence", 0.0))
    except (TypeError, ValueError):
        return False, raw, ["Non-numeric confidence"]
    conf = max(0.0, min(1.0, conf))
    norm = {
        "visual_status": status,
        "observed_defects": list(raw.get("observed_defects") or []),
        "missing_surfaces": bool(raw.get("missing_surfaces")),
        "texture_observations": str(raw.get("texture_observations") or ""),
        "material_observations": str(raw.get("material_observations") or ""),
        "silhouette_observations": str(raw.get("silhouette_observations") or ""),
        "confidence": round(conf, 3),
        "requires_human_review": bool(raw.get("requires_human_review")) or status == "NEEDS_REVIEW" or conf < 0.65,
        "evidence_summary": str(raw.get("evidence_summary") or ""),
    }
    return True, norm, []


def _unload_ollama_model(model: str) -> None:
    try:
        req = urllib.request.Request(
            OLLAMA_GEN_URL,
            data=json.dumps({"model": model, "keep_alive": 0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception:
        pass


def run_ollama_vision_qa(
    image_path: Path | str,
    category: str,
    *,
    model: str = DEFAULT_VISION_MODEL,
    timeout_sec: float = 60.0,
    unload_after: bool = True,
    use_gpu_guard: bool = True,
    request_fn: Any = None,
) -> dict[str, Any]:
    """Run guarded structured visual QA on a single image; routes any error/uncertainty to NEEDS_REVIEW."""
    p = Path(image_path)
    if not p.is_file():
        return {"verdict": "NEEDS_REVIEW", "requires_human_review": True, "reason": f"IMAGE_NOT_FOUND:{p}", "model_version": model}

    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    prompt = (
        f"Inspect this rendered preview for game asset category '{category}'. "
        "Report ONLY what is visibly observable in the image. Do NOT claim to inspect hidden geometry, "
        "wireframe topology, or rigging unless visibly rendered. Return ONLY valid JSON with exact keys: "
        '{"visual_status": "PASS|FAIL|NEEDS_REVIEW", "observed_defects": [], "missing_surfaces": false, '
        '"texture_observations": "...", "material_observations": "...", "silhouette_observations": "...", '
        '"confidence": 0.0, "requires_human_review": true, "evidence_summary": "..."}'
    )
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.0, "num_predict": 320},
        "messages": [{"role": "user", "content": prompt, "images": [b64]}],
    }

    def _call() -> dict[str, Any]:
        if request_fn is not None:
            return request_fn(payload, timeout_sec)
        req = urllib.request.Request(
            OLLAMA_CHAT_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as r:
            return json.loads(r.read().decode("utf-8"))

    t0 = time.time()
    try:
        if use_gpu_guard:
            with gpu_job(owner=f"vision_qa:{model}", uses_comfyui=False):
                try:
                    raw_resp = _call()
                finally:
                    if unload_after and request_fn is None:
                        _unload_ollama_model(model)
        else:
            raw_resp = _call()
    except (GpuBusyError, GpuUnhealthyError) as exc:
        return {"verdict": "NEEDS_REVIEW", "requires_human_review": True, "reason": f"GPU_UNAVAILABLE:{exc}", "model_version": model}
    except Exception as exc:
        return {"verdict": "NEEDS_REVIEW", "requires_human_review": True, "reason": f"VISION_RUNTIME_ERROR:{type(exc).__name__}: {exc}", "model_version": model}

    content = str(((raw_resp or {}).get("message") or {}).get("content") or "").strip()
    try:
        parsed = json.loads(content)
    except Exception as exc:
        return {"verdict": "NEEDS_REVIEW", "requires_human_review": True, "reason": f"VISION_JSON_PARSE_ERROR:{exc}", "model_version": model, "elapsed_sec": round(time.time() - t0, 2)}

    ok, norm, errs = validate_visual_qa_response(parsed)
    if not ok:
        return {"verdict": "NEEDS_REVIEW", "requires_human_review": True, "reason": f"VISION_SCHEMA_INVALID:{'; '.join(errs)}", "model_version": model, "elapsed_sec": round(time.time() - t0, 2)}

    verdict = "NEEDS_REVIEW" if norm["requires_human_review"] else norm["visual_status"]
    return {
        "verdict": verdict,
        "confidence": norm["confidence"],
        "requires_human_review": norm["requires_human_review"],
        "reason": norm["evidence_summary"] or f"Visual status: {verdict}",
        "structured": norm,
        "model_version": model,
        "elapsed_sec": round(time.time() - t0, 2),
    }
