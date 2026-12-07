"""Runtime model catalogue and explicit provider/model selection.

Only models returned by the provider's own OpenAI-compatible /v1/models endpoint
are advertised as selectable. The registry never invents model IDs or guesses
provider availability.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

PROVIDERS = ("localai", "ollama")


def extract_model_ids(payload: Any) -> list[str]:
    """Extract unique, non-empty model IDs from an OpenAI-compatible models response."""
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, list):
        return []

    seen: set[str] = set()
    model_ids: list[str] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        if not isinstance(model_id, str):
            continue
        model_id = model_id.strip()
        if model_id and model_id not in seen:
            seen.add(model_id)
            model_ids.append(model_id)
    return sorted(model_ids, key=str.casefold)


def build_llm_catalog(
    localai_models: Iterable[str],
    ollama_models: Iterable[str],
) -> list[dict[str, Any]]:
    """Build selectable entries from discovered provider model IDs, without fake metrics."""
    entries: list[dict[str, Any]] = []
    sources = (
        (
            "localai",
            "LocalAI",
            localai_models,
            "مرّر عبر LocalAI؛ قد يكون محلياً أو سحابياً بحسب تعريف النموذج فيه",
            "LocalAI (8080)",
        ),
        (
            "ollama",
            "Ollama",
            ollama_models,
            "موارد النموذج وإعداداته لدى Ollama",
            "Ollama (11434)",
        ),
    )
    for provider, label, models, resource_text, app in sources:
        clean_models = sorted(
            {m.strip() for m in models if isinstance(m, str) and m.strip()},
            key=str.casefold,
        )
        for model_name in clean_models:
            entries.append(
                {
                    "id": f"{provider}::{model_name}",
                    "name_ar": f"{label} · {model_name}",
                    "accuracy_ar": "غير مقاسة",
                    "est_time_ar": "حسب النموذج والمزود",
                    "resource_req_ar": resource_text,
                    "requires_app": app,
                    "provider": provider,
                    "provider_model_id": model_name,
                    "discovered": True,
                }
            )
    return entries


def resolve_model_selection(
    selection: str,
    localai_models: Iterable[str],
    ollama_models: Iterable[str],
) -> dict[str, str]:
    """Resolve an explicit catalogue ID to one provider and exact model ID.

    The legacy 'localai_qwen' alias is accepted only when exactly one LocalAI model
    is available. It is rejected when ambiguous to avoid silently using the wrong
    model after additional models have been installed.
    """
    localai = {m.strip() for m in localai_models if isinstance(m, str) and m.strip()}
    ollama = {m.strip() for m in ollama_models if isinstance(m, str) and m.strip()}
    requested = selection.strip() if isinstance(selection, str) else ""
    if not requested:
        raise ValueError("لم يتم اختيار نموذج. حدّث قائمة النماذج واختر نموذجاً متاحاً.")

    if requested == "localai_qwen":
        if len(localai) == 1:
            return {"provider": "localai", "model": next(iter(localai))}
        if not localai:
            raise ValueError("لا توجد نماذج ظاهرة في LocalAI. شغّل الخدمة أو أضف نموذجاً أولاً.")
        raise ValueError(
            "المعرّف القديم localai_qwen أصبح ملتبساً لأن LocalAI يعرض عدة نماذج؛ "
            "حدّث قائمة النماذج واختر النموذج المطلوب بالاسم."
        )

    if "::" not in requested:
        raise ValueError("معرّف النموذج غير صالح. اختر نموذجاً من الكتالوج المحدّث.")

    provider, model_name = requested.split("::", 1)
    if provider not in PROVIDERS or not model_name:
        raise ValueError("مزود أو معرّف نموذج غير مدعوم.")
    available = localai if provider == "localai" else ollama
    if model_name not in available:
        raise ValueError(
            f"النموذج '{model_name}' لم يعد متاحاً لدى {provider}. "
            "حدّث الكتالوج واختر نموذجاً متاحاً."
        )
    return {"provider": provider, "model": model_name}
