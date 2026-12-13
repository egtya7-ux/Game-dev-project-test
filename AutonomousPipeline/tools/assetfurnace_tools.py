"""Read-only local HTTP tools for the isolated AssetFurnace worker.

All requests are GET-only. This module never starts the studio, launches subprocesses,
uploads files, installs backends, downloads models, changes metadata, or deletes assets.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_ROOT = Path(r"G:\Games-dev\Tools\AssetFurnace")
ROOT = Path(os.environ.get("ASSETFURNACE_ROOT", str(DEFAULT_ROOT)))
BASE_URL = os.environ.get("ASSETFURNACE_URL", "http://127.0.0.1:8777").rstrip("/")
AGENT_HEADER = {"X-AssetFurnace-Client": "agent"}


def _token() -> str | None:
    chosen = (os.environ.get("I3D_STUDIO_TOKEN") or "").strip()
    if chosen:
        return chosen
    try:
        return (ROOT / "output" / ".studio-token").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _get_json(path: str) -> dict[str, Any]:
    headers = dict(AGENT_HEADER)
    if token := _token():
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"{BASE_URL}/{path.lstrip('/')}", headers=headers, method="GET")
    try:
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return payload if isinstance(payload, dict) else {"error": "Unexpected AssetFurnace response."}
    except HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            message = body.get("error") if isinstance(body, dict) else None
        except Exception:
            message = None
        return {"error": message or f"AssetFurnace HTTP {exc.code}.", "http_status": exc.code}
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "error": "ASSETFURNACE_STUDIO_NOT_RUNNING",
            "note": "Open AssetFurnace manually from its desktop launcher; this observer will not start it.",
            "detail": type(exc).__name__,
        }


def _asset_summary(asset: dict[str, Any]) -> dict[str, Any]:
    files = {
        key: f"output/{asset[key]}"
        for key in ("picture", "back", "model", "finished", "rigged")
        if asset.get(key)
    }
    updated = asset.get("updated")
    try:
        updated_text = datetime.fromtimestamp(float(updated)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError):
        updated_text = None
    return {
        "id": asset.get("id"),
        "name": asset.get("name"),
        "kind": asset.get("kind"),
        "stage": asset.get("stage"),
        "family": asset.get("family") or asset.get("id"),
        "version": asset.get("version") or 1,
        "updated": updated_text,
        "files": files,
        "moves": [clip.get("name") for clip in (asset.get("clips") or []) if clip.get("name")],
        "props": [prop.get("name") for prop in (asset.get("props") or []) if prop.get("name")] or None,
        "prompt": asset.get("prompt"),
        "main": bool(asset.get("main")),
        "hidden": bool(asset.get("hidden")),
    }


def assetfurnace_status() -> dict[str, Any]:
    """Read service readiness and currently ready engines; never starts the local studio."""
    catalog = _get_json("api/catalog")
    if catalog.get("error"):
        return {"available": False, "read_only": True, **catalog}
    backends = catalog.get("backends", [])
    chains = _get_json("api/chains")
    running = chains.get("running") if not chains.get("error") else None
    return {
        "available": True,
        "read_only": True,
        "version": catalog.get("version"),
        "machine": (catalog.get("host") or {}).get("label"),
        "ready_engines": [
            backend.get("id")
            for backend in backends
            if backend.get("kind") == "3d" and backend.get("state") == "ready"
        ],
        "picture_engines": [
            engine.get("id")
            for engine in catalog.get("picture_engines", [])
            if engine.get("installed")
        ],
        "front_and_back_ready": bool((catalog.get("front_back") or {}).get("ready")),
        "running_job": (
            {key: running.get(key) for key in ("id", "title", "status", "current", "percent")}
            if isinstance(running, dict)
            else None
        ),
        "models_folder": os.environ.get("ASSETFURNACE_MODELS", r"G:\AI\Models\AssetFurnace"),
        "note": "Observer is GET-only; generation and setup actions are unavailable.",
    }


def assetfurnace_list_engines() -> dict[str, Any]:
    """List installed and available engines without downloading or installing anything."""
    catalog = _get_json("api/catalog")
    if catalog.get("error"):
        return {"available": False, "read_only": True, **catalog}
    engines = []
    for backend in sorted(
        catalog.get("backends", []),
        key=lambda item: (item.get("kind") != "3d", item.get("rank", 99)),
    ):
        engines.append(
            {
                "id": backend.get("id"),
                "label": backend.get("label"),
                "kind": backend.get("kind"),
                "state": backend.get("state"),
                "license": ((backend.get("license") or {}).get("name") if isinstance(backend.get("license"), dict) else backend.get("license")),
                "download_size": backend.get("human_expected"),
                "supported_here": backend.get("supported_here"),
                "caveat": backend.get("caveat"),
            }
        )
    return {"available": True, "read_only": True, "engines": engines}


def assetfurnace_list_assets(search: str = "", kind: str | None = None, limit: int = 20) -> dict[str, Any]:
    """List existing library assets. This tool does not create, hide, rename or delete entries."""
    payload = _get_json("api/assets")
    if payload.get("error"):
        return {"available": False, "read_only": True, **payload}
    assets = [asset for asset in payload.get("assets", []) if not asset.get("hidden")]
    if kind:
        assets = [asset for asset in assets if asset.get("kind") == kind]
    if search:
        words = search.lower().split()
        assets = [
            asset for asset in assets
            if all(word in f"{asset.get('name', '')} {asset.get('prompt') or ''}".lower() for word in words)
        ]
    cap = max(1, min(int(limit), 100))
    assets.sort(key=lambda asset: asset.get("updated", 0), reverse=True)
    return {"available": True, "read_only": True, "total": len(assets), "assets": [_asset_summary(a) for a in assets[:cap]]}


def assetfurnace_list_versions(asset_id: str) -> dict[str, Any]:
    """Inspect every existing version of one asset family without changing the main version."""
    payload = _get_json("api/assets")
    if payload.get("error"):
        return {"available": False, "read_only": True, **payload}
    assets = payload.get("assets", [])
    asset = next((item for item in assets if item.get("id") == asset_id), None)
    if asset is None:
        return {"error": f"No AssetFurnace asset with id {asset_id!r}.", "read_only": True}
    family = asset.get("family") or asset.get("id")
    members = sorted(
        (item for item in assets if (item.get("family") or item.get("id")) == family),
        key=lambda item: item.get("version") or 1,
    )
    return {
        "available": True,
        "read_only": True,
        "family": family,
        "versions": [_asset_summary(item) for item in members],
    }
