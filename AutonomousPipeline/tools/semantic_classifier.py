"""Zero-shot Semantic Asset Classifier using SigLIP 2 (3D/2D Images) & CLAP (Audio).

verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Phase 2 Hardening:
  - Module-level model caching (`_MODEL_CACHE`) avoids reloading weights repeatedly.
  - Explicit VRAM cleanup (`unload_models()` + `torch.cuda.empty_cache()`).
  - Shared GPU isolation via `gpu_guard.gpu_job()` (`Assets/_Pipeline/gpu.lock`).
  - Graceful Unified AI Gateway fallback (`http://127.0.0.1:8788/v1/chat/completions`)
    or deterministic keyword fallback when local torch/transformers models are unavailable.
  - Strictly `?mode=ro` reads and `studio_core.get_db_connection()` transactional writes
    (never mutating `manual_user_locked=1`).
"""

from __future__ import annotations

import argparse
import gc
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PIPE_DIR = Path(r"G:\Games-dev\Assets\_Pipeline")
ASSETS_ROOT = PIPE_DIR.parent
for _p in (str(PROJECT_ROOT), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core  # noqa: E402
from tools.gpu_guard import gpu_job  # noqa: E402

KNOWLEDGE_DB = studio_core.DB_PATH
GATEWAY_CHAT_URL = "http://127.0.0.1:8788/v1/chat/completions"

# SigLIP 2 performs materially better with concrete visual descriptions than short category names.
# These are mutually exclusive candidate descriptions; softmax below is relative to this candidate set,
# not a calibrated probability that a prediction is objectively correct.
THEME_LABELS = [
    "A modern military soldier wearing tactical combat armor and military equipment.",
    "A futuristic science fiction or cyberpunk character, robot, or technology.",
    "A medieval fantasy warrior, archer, knight, castle, or magical creature.",
    "A modern urban or industrial environment, building, or street scene.",
    "An animal, natural environment, forest, or organic creature.",
    "A horror monster, undead creature, zombie, or post-apocalyptic scene.",
    "A stylized cartoon, pixel art, or low-poly game character or prop.",
]

THEME_CANONICAL = {
    THEME_LABELS[0]: "Military/Tactical",
    THEME_LABELS[1]: "Sci-Fi",
    THEME_LABELS[2]: "Fantasy/Medieval",
    THEME_LABELS[3]: "Urban/Modern",
    THEME_LABELS[4]: "Nature/Organic",
    THEME_LABELS[5]: "Horror/Post-Apocalyptic",
    THEME_LABELS[6]: "Stylized/Cartoon",
}

ROLE_LABELS = [
    "A modern military soldier or tactical character wearing combat armor and equipment.",
    "A firearm such as a rifle, pistol, machine gun, or other ranged weapon.",
    "A melee weapon such as a sword, axe, dagger, or hammer.",
    "A fantasy character such as an archer, knight, mage, or monster.",
    "A science fiction robot, mech, android, or futuristic character.",
    "A vehicle such as a car, truck, aircraft, or spacecraft.",
    "A building, architecture, or large environment structure.",
    "A small game prop, furniture item, container, or handheld tool.",
]

ROLE_CANONICAL = {
    ROLE_LABELS[0]: "military/tactical character",
    ROLE_LABELS[1]: "firearm/ranged weapon",
    ROLE_LABELS[2]: "melee weapon",
    ROLE_LABELS[3]: "fantasy character",
    ROLE_LABELS[4]: "sci-fi character/mech",
    ROLE_LABELS[5]: "vehicle",
    ROLE_LABELS[6]: "building/environment",
    ROLE_LABELS[7]: "prop/furniture/tool",
}

AUDIO_LABELS = [
    "the sound of a gunshot or explosion",
    "the sound of footsteps walking or running",
    "the sound of a hard impact, hit, or punch",
    "the sound of a user interface button click",
    "the sound of metallic objects clanging or striking together",
    "the sound of a monster growling, snarling, or roaring",
    "the sound of wind, rain, or nature ambience",
    "the sound of orchestral or electronic game music",
    "the sound of a human speaking or shouting",
    "the sound of a mechanical engine or machine",
]

AUDIO_CANONICAL = {
    AUDIO_LABELS[0]: "gunshot/explosion",
    AUDIO_LABELS[1]: "footsteps",
    AUDIO_LABELS[2]: "impact/foley",
    AUDIO_LABELS[3]: "UI sound",
    AUDIO_LABELS[4]: "metallic impact/clanging",
    AUDIO_LABELS[5]: "monster/growl",
    AUDIO_LABELS[6]: "nature ambience",
    AUDIO_LABELS[7]: "game music",
    AUDIO_LABELS[8]: "human voice/dialogue",
    AUDIO_LABELS[9]: "mechanical engine",
}

_MODEL_CACHE: dict[str, Any] = {}


def _open_ro(db_path: Path = KNOWLEDGE_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _get_siglip2(model_id: str) -> tuple[Any, Any, str]:
    """Load SigLIP 2 processor+model ONCE per process and cache in _MODEL_CACHE."""
    key = f"siglip2:{model_id}"
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    import torch
    from transformers import AutoModel, AutoProcessor

    device = "cuda" if torch.cuda.is_available() else "cpu"
    processor = AutoProcessor.from_pretrained(model_id)
    model = AutoModel.from_pretrained(model_id).to(device).eval()
    _MODEL_CACHE[key] = (processor, model, device)
    return _MODEL_CACHE[key]


def _get_clap(model_id: str) -> tuple[Any, str]:
    """Load CLAP pipeline ONCE per process and cache in _MODEL_CACHE."""
    key = f"clap:{model_id}"
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    import torch
    from transformers import pipeline

    dev_idx = 0 if torch.cuda.is_available() else -1
    clf = pipeline(task="zero-shot-audio-classification", model=model_id, device=dev_idx)
    _MODEL_CACHE[key] = (clf, "cuda" if dev_idx == 0 else "cpu")
    return _MODEL_CACHE[key]


def unload_models() -> None:
    """Release cached PyTorch models and reclaim CUDA VRAM safely."""
    _MODEL_CACHE.clear()
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and getattr(torch, "cuda", None) is not None:
        try:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def _gateway_text_fallback(name_hint: str, kind: str = "3d") -> dict[str, Any]:
    """Fallback classifier via Unified AI Gateway (8788), with deterministic keyword fallback."""
    prompt = (
        f"Classify this game {kind} asset name into one theme from {list(THEME_CANONICAL.values())} "
        f"and one short role. Return ONLY JSON: {{\"top_theme\": \"...\", \"top_role\": \"...\"}}.\n"
        f"Asset: {name_hint}"
    )
    try:
        payload = json.dumps({
            "model": "ministral-8b-16k:latest",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }).encode("utf-8")
        req = urllib.request.Request(
            GATEWAY_CHAT_URL, data=payload,
            headers={"Content-Type": "application/json", "Authorization": "Bearer ollama"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = str(data["choices"][0]["message"]["content"])
        s_idx = content.find("{")
        parsed = json.loads(content[s_idx:content.rfind("}") + 1]) if s_idx != -1 else {}
        theme = str(parsed.get("top_theme") or "Urban/Modern")
        if theme not in THEME_CANONICAL.values():
            theme = "Urban/Modern"
        role = str(parsed.get("top_role") or "small prop, furniture, container, or tool")[:64]
        return {
            "ok": True, "fallback_used": True, "provider": "hybrid_gateway_8788",
            "classification_basis": "filename_text_only", "visual_evidence": False,
            "top_theme": theme, "top_theme_confidence": 0.5,
            "top_role": role, "top_role_confidence": 0.5,
            "all_themes": [(theme, 0.5)],
        }
    except Exception as exc:
        low = name_hint.lower()
        if any(k in low for k in ("gun", "rifle", "pistol", "magnum", "tactical", "soldier", "helmet", "military")):
            theme, role = "Military/Tactical", "modern firearm, gun, pistol, or rifle"
        elif any(k in low for k in ("sword", "knight", "castle", "medieval", "dragon", "elf")):
            theme, role = "Fantasy/Medieval", "melee weapon such as axe, sword, or dagger"
        elif any(k in low for k in ("cyber", "scifi", "sci-fi", "mech", "laser", "space")):
            theme, role = "Sci-Fi", "vehicle, car, aircraft, or mech"
        elif any(k in low for k in ("zombie", "horror", "skull", "monster")):
            theme, role = "Horror/Post-Apocalyptic", "3D humanoid character or creature"
        else:
            theme, role = "Urban/Modern", "small prop, furniture, container, or tool"
        return {
            "ok": True, "fallback_used": True, "provider": "deterministic_keyword_fallback",
            "classification_basis": "filename_text_only", "visual_evidence": False,
            "gateway_error": str(exc)[:120],
            "top_theme": theme, "top_theme_confidence": 0.35,
            "top_role": role, "top_role_confidence": 0.35,
            "all_themes": [(theme, 0.35)],
        }


def classify_image_siglip2(
    image_path: str,
    model_id: str = "google/siglip2-base-patch16-224",
    *,
    allow_fallback: bool = True,
    use_gpu_guard: bool = True,
) -> dict[str, Any]:
    """Zero-shot classify a 3D render or 2D image using cached SigLIP 2 (with gateway fallback)."""
    p = Path(image_path)
    if not p.is_file():
        return {"ok": False, "error": f"IMAGE_NOT_FOUND:{image_path}"}

    def _run() -> dict[str, Any]:
        import torch
        from PIL import Image

        processor, model, device = _get_siglip2(model_id)
        img = Image.open(p).convert("RGB")

        def _score(labels: list[str]) -> list[tuple[str, float, float]]:
            inputs = processor(text=labels, images=img, padding="max_length", max_length=64, return_tensors="pt").to(device)
            with torch.no_grad():
                logits = model(**inputs).logits_per_image[0].float()
                relative = torch.softmax(logits, dim=0).detach().cpu().tolist()
                raw_sigmoid = torch.sigmoid(logits).detach().cpu().tolist()
            return sorted(
                [(label, float(rel), float(raw)) for label, rel, raw in zip(labels, relative, raw_sigmoid)],
                key=lambda item: -item[1],
            )

        theme_scores = _score(THEME_LABELS)
        role_scores = _score(ROLE_LABELS)
        top_theme_raw, top_theme_conf, top_theme_raw_score = theme_scores[0]
        top_role_raw, top_role_conf, top_role_raw_score = role_scores[0]
        return {
            "ok": True,
            "fallback_used": False,
            "provider": "siglip2",
            "model": model_id,
            "device": device,
            "image": str(p),
            "classification_basis": "actual_image_pixels",
            "visual_evidence": True,
            "classification_state": "suggested_not_verified",
            "requires_human_review": True,
            "confidence_kind": "relative_candidate_probability",
            "top_theme": THEME_CANONICAL[top_theme_raw],
            "top_theme_confidence": round(top_theme_conf, 4),
            "top_theme_raw_sigmoid_score": round(top_theme_raw_score, 6),
            "top_role": ROLE_CANONICAL[top_role_raw],
            "top_role_confidence": round(top_role_conf, 4),
            "top_role_raw_sigmoid_score": round(top_role_raw_score, 6),
            "all_themes": [(THEME_CANONICAL[k], round(v, 4)) for k, v, _raw in theme_scores[:3]],
        }

    try:
        if use_gpu_guard:
            with gpu_job(owner="semantic_classifier:siglip2", uses_comfyui=False):
                return _run()
        return _run()
    except Exception as exc:
        if not allow_fallback:
            return {"ok": False, "error": str(exc)}
        fb = _gateway_text_fallback(p.stem, kind="3d")
        fb["local_model_error"] = str(exc)[:160]
        return fb


def classify_audio_clap(
    audio_path: str,
    model_id: str = "laion/clap-htsat-unfused",
    *,
    allow_fallback: bool = True,
    use_gpu_guard: bool = True,
) -> dict[str, Any]:
    """Zero-shot classify an audio clip using cached CLAP (with gateway fallback)."""
    p = Path(audio_path)
    if not p.is_file():
        return {"ok": False, "error": f"AUDIO_NOT_FOUND:{audio_path}"}

    def _run() -> dict[str, Any]:
        import librosa

        clf, device = _get_clap(model_id)
        wav, _sr = librosa.load(str(p), sr=48000, mono=True, duration=8.0)
        res = clf(wav, candidate_labels=AUDIO_LABELS)
        return {
            "ok": True,
            "fallback_used": False,
            "model": model_id,
            "device": device,
            "audio": str(p),
            "classification_basis": "actual_audio_waveform",
            "classification_state": "suggested_not_verified",
            "requires_human_review": True,
            "top_label": res[0]["label"],
            "top_category": AUDIO_CANONICAL.get(res[0]["label"], "unmapped_audio"),
            "confidence": round(float(res[0]["score"]), 4),
            "top_3": [
                {"category": AUDIO_CANONICAL.get(r["label"], "unmapped_audio"),
                 "description": r["label"], "score": round(float(r["score"]), 4)}
                for r in res[:3]
            ],
        }

    try:
        if use_gpu_guard:
            with gpu_job(owner="semantic_classifier:clap", uses_comfyui=False):
                return _run()
        return _run()
    except Exception as exc:
        if not allow_fallback:
            return {"ok": False, "error": str(exc)}
        fb = _gateway_text_fallback(p.stem, kind="audio")
        fb["local_model_error"] = str(exc)[:160]
        fb["top_label"] = fb["top_role"]
        return fb


def fix_asset_tags_in_db(asset_id: str, *, approved: bool = False, db_path: Path = KNOWLEDGE_DB) -> dict[str, Any]:
    """Re-classify an asset's preview with SigLIP 2 and update its themes_json via studio_core."""
    ro = _open_ro(db_path)
    try:
        row = ro.execute(
            "SELECT asset_id, name, preview_rel, COALESCE(manual_user_locked,0) AS locked FROM assets WHERE asset_id = ?",
            (asset_id,),
        ).fetchone()
    finally:
        ro.close()

    if not row or not row["preview_rel"]:
        return {"ok": False, "error": "ASSET_OR_PREVIEW_NOT_FOUND"}
    if row["locked"]:
        return {"ok": False, "error": "ASSET_MANUAL_USER_LOCKED"}

    img_path = ASSETS_ROOT / row["preview_rel"]
    res = classify_image_siglip2(str(img_path))
    if not res.get("ok"):
        return res
    if res.get("fallback_used") or res.get("visual_evidence") is False:
        return {
            "ok": False,
            "error": "NON_VISUAL_FALLBACK_NOT_PERSISTED",
            "classification_basis": res.get("classification_basis", "filename_text_only"),
            "classification": res,
        }
    if not approved:
        return {
            "ok": True,
            "state": "REVIEW_REQUIRED",
            "persisted": False,
            "reason": "HUMAN_APPROVAL_REQUIRED",
            "asset_id": asset_id,
            "name": row["name"],
            "suggestion": res,
        }
    themes = [t for t, _score in res["all_themes"][:2]] or [res["top_theme"]]

    conn = studio_core.get_db_connection(db_path)
    try:
        conn.execute(
            "UPDATE assets SET themes_json = ?, role = ? WHERE asset_id = ? AND COALESCE(manual_user_locked,0) = 0",
            (json.dumps(themes, ensure_ascii=False), res["top_role"][:64], asset_id),
        )
        conn.commit()
        return {"ok": True, "asset_id": asset_id, "name": row["name"], "updated_themes": themes, "classification": res}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def batch_retag_3d_siglip2(
    limit: int = 100,
    model_id: str = "google/siglip2-base-patch16-224",
    *,
    apply: bool = False,
    db_path: Path = KNOWLEDGE_DB,
) -> dict[str, Any]:
    """Classify up to N non-locked 3D assets; database writes require apply=True."""
    ro = _open_ro(db_path)
    try:
        rows = [
            dict(r)
            for r in ro.execute(
                """
                SELECT asset_id, name, preview_rel, themes_json
                FROM assets
                WHERE track IN ('3D_ASSET', '3D_CHARACTER')
                  AND COALESCE(preview_rel, '') != ''
                  AND COALESCE(manual_user_locked, 0) = 0
                ORDER BY CASE WHEN themes_json IS NULL OR themes_json = '[]' OR themes_json = '' THEN 0 ELSE 1 END,
                         asset_id
                LIMIT ?
                """,
                (max(1, min(int(limit), 2500)),),
            ).fetchall()
        ]
    finally:
        ro.close()

    updated = 0
    missing_file = 0
    failed = 0
    failure_samples: list[dict[str, str]] = []
    samples: list[dict[str, Any]] = []
    device = "cpu"
    with gpu_job(owner="semantic_classifier:batch_3d", uses_comfyui=False):
        try:
            import torch
            from PIL import Image

            processor, model, device = _get_siglip2(model_id)
            updates: list[tuple[str, str, str]] = []
            for r in rows:
                img_path = ASSETS_ROOT / r["preview_rel"]
                if not img_path.is_file():
                    missing_file += 1
                    if len(failure_samples) < 12:
                        failure_samples.append({"asset_id": r["asset_id"], "reason": "PREVIEW_FILE_MISSING"})
                    continue
                try:
                    img = Image.open(img_path).convert("RGB")
                    t_in = processor(text=THEME_LABELS, images=img, padding="max_length", max_length=64, return_tensors="pt").to(device)
                    r_in = processor(text=ROLE_LABELS, images=img, padding="max_length", max_length=64, return_tensors="pt").to(device)
                    with torch.no_grad():
                        t_logits = model(**t_in).logits_per_image[0].float()
                        r_logits = model(**r_in).logits_per_image[0].float()
                        t_probs = torch.softmax(t_logits, dim=0).detach().cpu().tolist()
                        r_probs = torch.softmax(r_logits, dim=0).detach().cpu().tolist()
                    t_ranked = sorted(zip(THEME_LABELS, t_probs), key=lambda x: -x[1])
                    r_ranked = sorted(zip(ROLE_LABELS, r_probs), key=lambda x: -x[1])
                    themes = [THEME_CANONICAL[k] for k, _v in t_ranked[:2]]
                    top_role = ROLE_CANONICAL[r_ranked[0][0]]
                    updates.append((json.dumps(themes, ensure_ascii=False), top_role, r["asset_id"]))
                    updated += 1
                    if len(samples) < 8:
                        samples.append({"name": r["name"], "themes": themes, "role": top_role})
                except Exception as exc:
                    failed += 1
                    if len(failure_samples) < 12:
                        failure_samples.append({"asset_id": r["asset_id"], "reason": f"{type(exc).__name__}: {str(exc)[:180]}"})
                    continue

            if updates and apply:
                conn = studio_core.get_db_connection(db_path)
                try:
                    conn.execute("BEGIN")
                    conn.executemany(
                        "UPDATE assets SET themes_json = ?, role = ? WHERE asset_id = ? AND COALESCE(manual_user_locked,0) = 0",
                        updates,
                    )
                    conn.execute("COMMIT")
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
        finally:
            unload_models()
    return {
        "ok": True, "complete": failed == 0 and missing_file == 0,
        "state": "APPLIED" if apply else "REVIEW_REQUIRED",
        "persisted": bool(apply and updated),
        "apply_requested": bool(apply),
        "device": device, "attempted": len(rows), "processed": updated,
        "missing_file": missing_file, "failed": failed,
        "failure_samples": failure_samples, "samples": samples,
    }


def batch_retag_audio_clap(
    limit: int = 30,
    model_id: str = "laion/clap-htsat-unfused",
    *,
    apply: bool = False,
    db_path: Path = KNOWLEDGE_DB,
) -> dict[str, Any]:
    """Classify up to N non-locked audio assets; database writes require apply=True."""
    ro = _open_ro(db_path)
    try:
        rows = [
            dict(r)
            for r in ro.execute(
                """
                SELECT asset_id, name, audio_sample_rel, role
                FROM assets
                WHERE track = 'AUDIO'
                  AND COALESCE(audio_sample_rel, '') != ''
                  AND COALESCE(manual_user_locked, 0) = 0
                LIMIT ?
                """,
                (max(1, min(int(limit), 600)),),
            ).fetchall()
        ]
    finally:
        ro.close()

    updated = 0
    missing_file = 0
    failed = 0
    skipped_short_audio = 0
    failure_samples: list[dict[str, str]] = []
    samples: list[dict[str, Any]] = []
    device = "cpu"
    with gpu_job(owner="semantic_classifier:batch_audio", uses_comfyui=False):
        try:
            import librosa

            clf, device = _get_clap(model_id)
            updates: list[tuple[str, str]] = []
            for r in rows:
                ap = ASSETS_ROOT / r["audio_sample_rel"]
                if not ap.is_file():
                    missing_file += 1
                    if len(failure_samples) < 12:
                        failure_samples.append({"asset_id": r["asset_id"], "reason": "AUDIO_SAMPLE_FILE_MISSING"})
                    continue
                try:
                    wav, _sr = librosa.load(str(ap), sr=48000, mono=True, duration=8.0)
                    if wav.size < 1600:
                        skipped_short_audio += 1
                        continue
                    res = clf(wav, candidate_labels=AUDIO_LABELS)
                    top_role = AUDIO_CANONICAL.get(res[0]["label"], "unmapped_audio")[:64]
                    updates.append((top_role, r["asset_id"]))
                    updated += 1
                    if len(samples) < 6:
                        samples.append({"name": r["name"], "role": top_role, "conf": round(float(res[0]["score"]), 3)})
                except Exception as exc:
                    failed += 1
                    if len(failure_samples) < 12:
                        failure_samples.append({"asset_id": r["asset_id"], "reason": f"{type(exc).__name__}: {str(exc)[:180]}"})
                    continue

            if updates and apply:
                conn = studio_core.get_db_connection(db_path)
                try:
                    conn.execute("BEGIN")
                    conn.executemany(
                        "UPDATE assets SET role = ? WHERE asset_id = ? AND COALESCE(manual_user_locked,0) = 0",
                        updates,
                    )
                    conn.execute("COMMIT")
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
        finally:
            unload_models()
    return {
        "ok": True, "complete": failed == 0 and missing_file == 0 and skipped_short_audio == 0,
        "state": "APPLIED" if apply else "REVIEW_REQUIRED",
        "persisted": bool(apply and updated),
        "apply_requested": bool(apply),
        "device": device, "attempted": len(rows), "processed": updated,
        "missing_file": missing_file, "failed": failed,
        "skipped_short_audio": skipped_short_audio,
        "failure_samples": failure_samples, "samples": samples,
    }



def _run_orchestrated_batch(workload_id: str, batch_fn: Any, *, limit: int, model_id: str, apply: bool = False) -> dict[str, Any]:
    """Run semantic inference through Resource Orchestrator while the batch owns gpu_guard."""
    from tools.resource_orchestrator import run_orchestrated_job

    execution_context = {
        "classifier": workload_id,
        "model_id": model_id,
        "batch_limit": int(limit),
        "apply_requested": bool(apply),
        "evidence_basis": "direct_local_model_inference",
        "gpu_guard_owner": "semantic_classifier_batch",
    }
    outcome = run_orchestrated_job(
        workload_id,
        lambda: batch_fn(limit=limit, model_id=model_id, apply=apply),
        result_is_success=lambda result: bool(result.get("ok") and result.get("complete", True)),
        manage_gpu_guard=False,
        execution_context=execution_context,
    )
    if "result" not in outcome:
        return {
            "ok": False,
            "state": outcome.get("state", "ORCHESTRATION_BLOCKED"),
            "error": outcome.get("reason", "SEMANTIC_BATCH_NOT_STARTED"),
            "preflight": outcome,
            "execution_context": execution_context,
        }
    result = dict(outcome["result"])
    result["ok"] = bool(outcome.get("ok"))
    result["orchestrator_state"] = outcome.get("state")
    result["telemetry"] = outcome.get("telemetry")
    result["execution_context"] = execution_context
    return result

def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-shot SigLIP 2 & CLAP Semantic Classifier")
    parser.add_argument("--image", help="Classify a single image with SigLIP 2")
    parser.add_argument("--audio", help="Classify a single audio file with CLAP")
    parser.add_argument("--fix-asset", help="Fix themes/role in knowledge.db for one asset_id")
    parser.add_argument("--batch-3d", type=int, default=0, help="Re-tag N 3D assets with SigLIP 2")
    parser.add_argument("--batch-audio", type=int, default=0, help="Classify N audio assets with CLAP (review-only by default)")
    parser.add_argument("--apply", action="store_true", help="Persist classifier suggestions to the database; requires explicit operator approval")
    args = parser.parse_args()

    if args.image:
        print(json.dumps(classify_image_siglip2(args.image), indent=2, ensure_ascii=False))
        return 0
    if args.audio:
        print(json.dumps(classify_audio_clap(args.audio), indent=2, ensure_ascii=False))
        return 0
    if args.fix_asset:
        print(json.dumps(fix_asset_tags_in_db(args.fix_asset, approved=args.apply), indent=2, ensure_ascii=False))
        return 0
    if args.batch_3d > 0:
        print(json.dumps(_run_orchestrated_batch(
            "semantic_siglip2", batch_retag_3d_siglip2,
            limit=args.batch_3d, model_id="google/siglip2-base-patch16-224", apply=args.apply,
        ), indent=2, ensure_ascii=False))
        return 0
    if args.batch_audio > 0:
        print(json.dumps(_run_orchestrated_batch(
            "semantic_clap", batch_retag_audio_clap,
            limit=args.batch_audio, model_id="laion/clap-htsat-unfused", apply=args.apply,
        ), indent=2, ensure_ascii=False))
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
