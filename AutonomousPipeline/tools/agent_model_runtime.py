"""Provider-aware routing for Supervisor and its core subagents.

Provider-qualified model refs use the shared catalogue format:
    localai::<exact-model-id>
    ollama::<exact-model-id>

Unqualified model names retain the legacy direct-base-URL behavior unless any
role opts into provider affinity. Once affinity is enabled, every configured
role model is pinned to an explicit provider and validated against /v1/models.
"""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

PROVIDER_BASE_URLS = {
    "localai": "http://127.0.0.1:8080/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}
GATEWAY_BASE_URL = "http://127.0.0.1:8788/v1"


def parse_model_reference(model: Any, provider: Any = None) -> dict[str, str] | None:
    """Parse a provider-pinned model, or return None for a legacy unqualified name."""
    value = str(model or "").strip()
    selected_provider = str(provider or "").strip().lower()

    if not value:
        if selected_provider:
            raise ValueError("تم تحديد مزود دون تحديد model id.")
        return None

    if "::" in value:
        embedded_provider, model_id = value.split("::", 1)
        embedded_provider = embedded_provider.strip().lower()
        model_id = model_id.strip()
        if selected_provider and selected_provider != embedded_provider:
            raise ValueError(
                f"تعارض مزود النموذج: المعرّف يحدد {embedded_provider} بينما الإعداد يحدد {selected_provider}."
            )
        selected_provider = embedded_provider
    else:
        model_id = value

    if not selected_provider:
        return None
    if selected_provider not in PROVIDER_BASE_URLS:
        raise ValueError(
            f"المزود '{selected_provider}' غير مدعوم للتوجيه المباشر؛ المتاح: localai أو ollama."
        )
    if not model_id:
        raise ValueError("معرّف النموذج فارغ.")
    return {
        "provider": selected_provider,
        "model_id": model_id,
        "qualified_model": f"{selected_provider}::{model_id}",
    }


def infer_provider_from_base_url(base_url: Any) -> str | None:
    """Infer only the two explicit local provider endpoints; never guess other URLs."""
    try:
        port = urlparse(str(base_url or "").strip()).port
    except ValueError:
        return None
    return {8080: "localai", 11434: "ollama"}.get(port)


def resolve_configured_agent_routing(config: dict[str, Any]) -> dict[str, Any]:
    """Resolve Supervisor/core-subagent models while preserving legacy configs."""
    models_cfg = config.get("models") or {}
    supervisor_model = str(models_cfg.get("supervisor_model") or "").strip()
    if not supervisor_model:
        raise ValueError("models.supervisor_model must be configured.")

    supervisor_provider = models_cfg.get("supervisor_provider")
    parent_ref = parse_model_reference(supervisor_model, supervisor_provider)

    enabled_subagents = [
        item for item in (config.get("subagents") or [])
        if isinstance(item, dict) and item.get("enabled", True)
    ]
    explicit_child_refs: dict[str, dict[str, str] | None] = {}
    for item in enabled_subagents:
        name = str(item.get("name") or "").strip()
        if not name:
            raise ValueError("Every enabled subagent must have a non-empty name.")
        if name in explicit_child_refs:
            raise ValueError(f"Duplicate enabled subagent name: {name}")
        explicit_child_refs[name] = parse_model_reference(item.get("model"), item.get("provider"))

    provider_mode = bool(parent_ref) or any(ref is not None for ref in explicit_child_refs.values())
    if not provider_mode:
        return {
            "requires_gateway": False,
            "supervisor_model": supervisor_model,
            "base_url": str(models_cfg.get("base_url") or ""),
            "subagent_models": {
                str(item["name"]): (str(item.get("model") or "").strip() or None)
                for item in enabled_subagents
            },
            "selections": [],
        }

    default_provider = (
        (parent_ref or {}).get("provider")
        or str(supervisor_provider or "").strip().lower()
        or infer_provider_from_base_url(models_cfg.get("base_url"))
    )
    if not default_provider:
        raise ValueError(
            "Provider affinity is enabled, but the Supervisor provider cannot be inferred. "
            "Set models.supervisor_provider to 'localai' or 'ollama'."
        )

    if parent_ref is None:
        parent_ref = parse_model_reference(supervisor_model, default_provider)
    assert parent_ref is not None

    child_models: dict[str, str | None] = {}
    selections = [parent_ref]
    for item in enabled_subagents:
        name = str(item["name"])
        raw_model = str(item.get("model") or "").strip()
        if not raw_model:
            child_models[name] = None
            continue
        child_provider = item.get("provider")
        if not child_provider and "::" not in raw_model:
            child_provider = default_provider
        child_ref = parse_model_reference(raw_model, child_provider)
        assert child_ref is not None
        child_models[name] = child_ref["qualified_model"]
        selections.append(child_ref)

    return {
        "requires_gateway": True,
        "supervisor_model": parent_ref["qualified_model"],
        "base_url": GATEWAY_BASE_URL,
        "subagent_models": child_models,
        "selections": selections,
    }


def resolve_3d_team_routing(config: dict[str, Any]) -> dict[str, Any]:
    """Resolve the 3D coordinator and four station models through the shared provider policy."""
    models_cfg = config.get("models") or {}
    team_cfg = [
        item for item in (config.get("team_3d_subagents") or [])
        if isinstance(item, dict) and item.get("enabled", True)
    ]
    seen_names: set[str] = set()
    explicit_refs: dict[str, dict[str, str] | None] = {}
    for item in team_cfg:
        name = str(item.get("name") or "").strip()
        if not name:
            raise ValueError("Every enabled 3D station must have a non-empty name.")
        if name in seen_names:
            raise ValueError(f"Duplicate enabled 3D station name: {name}")
        seen_names.add(name)
        explicit_refs[name] = parse_model_reference(item.get("model"), item.get("provider"))

    coordinator_model = str(models_cfg.get("supervisor_model") or "").strip()
    if not coordinator_model:
        raise ValueError("models.supervisor_model must be configured for the 3D coordinator.")
    coordinator_ref = parse_model_reference(
        coordinator_model, models_cfg.get("supervisor_provider")
    )
    provider_mode = bool(coordinator_ref) or any(ref is not None for ref in explicit_refs.values())

    if not provider_mode:
        station_models = {
            str(item["name"]): (
                str(item.get("model") or "").strip() or coordinator_model
            )
            for item in team_cfg
        }
        return {
            "requires_gateway": False,
            "coordinator_model": coordinator_model,
            "base_url": str(models_cfg.get("base_url") or ""),
            "station_models": station_models,
            "selections": [],
        }

    default_provider = (
        (coordinator_ref or {}).get("provider")
        or str(models_cfg.get("supervisor_provider") or "").strip().lower()
        or infer_provider_from_base_url(models_cfg.get("base_url"))
    )
    if not default_provider:
        raise ValueError(
            "3D provider affinity is enabled, but the coordinator provider cannot be inferred. "
            "Set models.supervisor_provider to 'localai' or 'ollama'."
        )
    if coordinator_ref is None:
        coordinator_ref = parse_model_reference(coordinator_model, default_provider)
    assert coordinator_ref is not None

    station_models: dict[str, str] = {}
    selections = [coordinator_ref]
    for item in team_cfg:
        name = str(item["name"])
        raw_model = str(item.get("model") or "").strip() or coordinator_model
        station_provider = item.get("provider")
        if not station_provider and "::" not in raw_model:
            station_provider = default_provider
        station_ref = parse_model_reference(raw_model, station_provider)
        assert station_ref is not None
        station_models[name] = station_ref["qualified_model"]
        selections.append(station_ref)

    return {
        "requires_gateway": True,
        "coordinator_model": coordinator_ref["qualified_model"],
        "base_url": GATEWAY_BASE_URL,
        "station_models": station_models,
        "selections": selections,
    }


def resolve_3d_station_model(
    station_name: str, config: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    """Return the exact configured model for one station, with coordinator fallback."""
    routing = resolve_3d_team_routing(config)
    selected = routing["station_models"].get(station_name)
    if selected:
        return selected, routing
    # Preserve the previous 3D runner contract: an omitted station model inherits
    # the coordinator model. Explicitly disabled station entries remain unavailable.
    disabled = any(
        isinstance(item, dict)
        and str(item.get("name") or "").strip() == station_name
        and not item.get("enabled", True)
        for item in (config.get("team_3d_subagents") or [])
    )
    if disabled:
        raise ValueError(f"3D station '{station_name}' is disabled in configuration.")
    return routing["coordinator_model"], routing


def build_3d_execution_context(
    config: dict[str, Any],
    *,
    station: str | None = None,
    vision_route: dict[str, str] | None = None,
    vision_active: bool = True,
) -> dict[str, Any]:
    """Describe active 3D workflow models, roles, providers and routing without guessing VRAM.

    The deterministic Blender worker has no model-specific VRAM requirement. Model
    names and routing are recorded separately so resource limits can be added only
    when the exact runtime/model requirements are documented.
    """
    models_cfg = config.get("models") or {}
    routing = resolve_3d_team_routing(config)
    default_provider = (
        (routing.get("selections") or [{}])[0].get("provider")
        if routing.get("requires_gateway")
        else infer_provider_from_base_url(models_cfg.get("base_url"))
    )

    def _entry(
        role: str,
        raw_model: Any,
        *,
        provider_hint: str | None,
        route: str,
        required: bool,
    ) -> dict[str, Any]:
        raw = str(raw_model or "").strip()
        ref = parse_model_reference(raw)
        if ref is None and provider_hint:
            ref = parse_model_reference(raw, provider_hint)
        return {
            "role": role,
            "model_id": ref["model_id"] if ref else raw,
            "provider": ref["provider"] if ref else None,
            "provider_inferred": bool(ref and "::" not in raw),
            "provider_pinned": bool("::" in raw or routing.get("requires_gateway") or route == "provider_direct"),
            "route": route,
            "required_for_selected_path": bool(required),
        }

    if routing.get("requires_gateway"):
        agent_route = "hybrid_gateway_provider_pinned"
    elif infer_provider_from_base_url(models_cfg.get("base_url")):
        agent_route = "legacy_base_url_provider_unpinned"
    else:
        agent_route = "legacy_custom_base_url_unpinned"

    models: list[dict[str, Any]] = []
    # The optional PBR Art Director currently calls Ollama /api/generate directly.
    # Keep that distinct from the coordinator/station route rather than pretending
    # it follows the provider-affinity Gateway path.
    planner_model = str(models_cfg.get("supervisor_model") or "").strip()
    planner_ref = parse_model_reference(planner_model)
    if planner_ref and planner_ref["provider"] != "ollama":
        # _select_smart_pbr_with_llm currently sends the raw configured value
        # to Ollama /api/generate. Do not pretend a LocalAI-qualified model is
        # valid at the Ollama endpoint; the implementation will take its fallback.
        models.append({
            "role": "pbr_art_director_optional",
            "model_id": planner_model,
            "provider": None,
            "provider_inferred": False,
            "provider_pinned": False,
            "route": "ollama_generate_alias_incompatible",
            "required_for_selected_path": False,
        })
    else:
        models.append(_entry(
            "pbr_art_director_optional",
            planner_model,
            provider_hint="ollama",
            route="ollama_api_generate",
            required=False,
        ))

    if station:
        selected_model = routing["station_models"].get(station)
        if selected_model is None:
            disabled = any(
                isinstance(item, dict)
                and str(item.get("name") or "").strip() == station
                and not item.get("enabled", True)
                for item in (config.get("team_3d_subagents") or [])
            )
            if disabled:
                raise ValueError(f"3D station '{station}' is disabled in configuration.")
            selected_model = routing["coordinator_model"]
        models.append(_entry(
            f"station:{station}",
            selected_model,
            provider_hint=default_provider,
            route=agent_route,
            required=True,
        ))

    if vision_active:
        vision = vision_route or {}
        models.append(_entry(
            "vision_qa",
            vision.get("qualified_model") or vision.get("model_id"),
            provider_hint=vision.get("provider"),
            route="hybrid_gateway_provider_pinned",
            required=True,
        ))

    return {
        "workload": "three_d_team_factory",
        "routing_mode": "provider_affinity" if routing.get("requires_gateway") else "legacy_unqualified",
        "agent_route": agent_route,
        "coordinator_model_configured": str(routing.get("coordinator_model") or ""),
        "models": models,
        "resource_policy": {
            "min_free_ram_mb": 4096,
            "min_vram_mb": None,
            "min_vram_reason": "No exact model-specific VRAM profile is configured; do not infer it from model names.",
        },
        "license_policy": {
            "commercial_cleared": False,
            "reason": "Exact model builds/terms are not registered as commercially cleared in project configuration.",
            "non_commercial_opt_in_supported": True,
        },
    }


def require_provider_runtime(
    routing: dict[str, Any],
    *,
    selections: list[dict[str, str]] | None = None,
) -> None:
    """Fail closed when an explicitly pinned provider, gateway, or model is unavailable."""
    if not routing.get("requires_gateway"):
        return
    if not is_gateway_reachable():
        raise RuntimeError(
            "Provider-qualified agent models require Hybrid Gateway at "
            "http://127.0.0.1:8788/v1; refusing a direct-provider fallback."
        )
    missing = unavailable_model_labels(selections or routing.get("selections", []))
    if missing:
        raise RuntimeError(
            "Configured provider/model IDs are unavailable: " + ", ".join(missing)
        )


def is_gateway_reachable(timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 8788), timeout=timeout):
            return True
    except OSError:
        return False


def is_model_available(
    selection: dict[str, str],
    *,
    timeout: float = 3.0,
    opener: Any = None,
) -> bool:
    """Confirm the exact model id is currently advertised by its selected provider."""
    provider = selection["provider"]
    model_id = selection["model_id"]
    request = urllib.request.Request(
        PROVIDER_BASE_URLS[provider].rstrip("/") + "/models",
        headers={"Accept": "application/json"},
        method="GET",
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError, TimeoutError):
        return False

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        return False
    return any(
        isinstance(item, dict) and item.get("id") == model_id
        for item in data
    )


def unavailable_model_labels(
    selections: list[dict[str, str]],
    *,
    checker: Any = None,
) -> list[str]:
    """Return exact provider/model refs missing from live provider catalogues."""
    check = checker or is_model_available
    missing: list[str] = []
    seen: set[tuple[str, str]] = set()
    for selection in selections:
        key = (selection["provider"], selection["model_id"])
        if key in seen:
            continue
        seen.add(key)
        if not check(selection):
            missing.append(f"{key[0]}::{key[1]}")
    return missing
