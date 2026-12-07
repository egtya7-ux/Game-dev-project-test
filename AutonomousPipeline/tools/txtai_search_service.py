"""Persistent In-Memory txtai Semantic Search Service (Port 8789 — CPU-only, Zero VRAM).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Eliminates the 25-45s PyTorch/Transformers subprocess cold-start per HTTP request by
loading the persistent FAISS index ONCE into RAM (with CUDA disabled so it NEVER
contends with RTX 5060 VRAM used by Blender, ComfyUI, or Ollama).

Endpoints:
    GET  /health            -> {"ok": true, "loaded": true, "port": 8789, "model": ...}
    GET  /search?q=...&limit=40 -> {"ok": true, "query": ..., "count": N, "ids": [...], "scores": {...}}
    POST /reload            -> Reload index from disk after txtai_search_engine.py --build

Usage (run with G:\\Games-dev\\Tools\\ComfyUI\\.venv\\Scripts\\python.exe):
    python txtai_search_service.py [--port 8789]
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

# Force CPU-only so persistent semantic search NEVER contends for RTX 5060 VRAM
os.environ["CUDA_VISIBLE_DEVICES"] = ""

INDEX_DIR = Path(r"G:\Games-dev\Assets\_Pipeline\txtai_index")
EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
PORT = 8789


class PersistentTxtaiEngine:
    """Thread-safe in-memory wrapper around txtai Embeddings."""

    def __init__(self, index_dir: Path = INDEX_DIR, model: str = EMBED_MODEL) -> None:
        self.index_dir = Path(index_dir)
        self.model = model
        self._lock = threading.Lock()
        self._emb: Any = None
        self._loaded_at: float | None = None
        self._last_error: str = ""

    def load(self) -> dict[str, Any]:
        with self._lock:
            if not (self.index_dir / "config").exists() and not (self.index_dir / "config.json").exists():
                self._emb = None
                self._last_error = f"INDEX_NOT_BUILT:{self.index_dir}"
                return {"ok": False, "error": self._last_error}
            try:
                from txtai import Embeddings

                emb = Embeddings({"path": self.model, "content": False, "gpu": False})
                emb.load(str(self.index_dir))
                try:
                    emb.search("warmup", 1)
                except Exception:
                    pass
                self._emb = emb
                self._loaded_at = time.time()
                self._last_error = ""
                return {"ok": True, "loaded": True, "model": self.model, "index_dir": str(self.index_dir)}
            except Exception as exc:
                self._emb = None
                self._last_error = str(exc)
                return {"ok": False, "error": self._last_error}

    def search(self, query: str, limit: int = 40) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"ok": True, "query": q, "count": 0, "ids": [], "scores": {}}
        with self._lock:
            if self._emb is None:
                return {"ok": False, "error": self._last_error or "INDEX_NOT_LOADED", "ids": []}
            t0 = time.time()
            hits = self._emb.search(q, max(1, min(int(limit or 40), 120)))
            ids = [str(h[0]) for h in hits if h and h[1] > 0.20]
            scores = {str(h[0]): round(float(h[1]), 4) for h in hits if h and h[1] > 0.20}
            return {
                "ok": True,
                "query": q,
                "count": len(ids),
                "ids": ids,
                "scores": scores,
                "elapsed_ms": round((time.time() - t0) * 1000, 1),
            }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": self._emb is not None,
                "loaded": self._emb is not None,
                "device": "cpu",
                "model": self.model,
                "index_dir": str(self.index_dir),
                "loaded_at": self._loaded_at,
                "error": self._last_error,
            }


ENGINE = PersistentTxtaiEngine()


class TxtaiHandler(BaseHTTPRequestHandler):
    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/health"):
            st = ENGINE.status()
            self._send_json({"service": "txtai_search_service", "port": PORT, **st}, 200 if st["loaded"] else 503)
            return
        if parsed.path == "/search":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            limit = int((qs.get("limit") or ["40"])[0] or 40)
            res = ENGINE.search(q, limit=limit)
            self._send_json(res, 200 if res.get("ok") else 503)
            return
        self._send_json({"ok": False, "error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/reload":
            res = ENGINE.load()
            self._send_json(res, 200 if res.get("ok") else 500)
            return
        self._send_json({"ok": False, "error": "Not found"}, 404)

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> int:
    parser = argparse.ArgumentParser(description="Persistent In-Memory txtai Search Service (CPU-only)")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    load_res = ENGINE.load()
    print(f"txtai_search_service load={load_res}", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), TxtaiHandler)
    print(f"txtai Search Service listening on http://127.0.0.1:{args.port}/health", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
