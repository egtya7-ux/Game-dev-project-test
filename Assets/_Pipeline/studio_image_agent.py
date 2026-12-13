"""
Studio Image Agent / Client (Reinforcement Memory, Flag Priority, F3D & Manual Lock)
====================================================================================
Unified visual QA, promo/ad purger, F3D renderer, manual asset-folder editor backend,
active confidence-scored reinforcement memory, and aspect-safe sizing client.

Priority Order:
  0. P0_FLAGGED_USER : User-flagged (🚩) assets (skipping manual_user_locked=1).
  1. P0_CRITICAL     : Purge misleading promo/ad images (COUPON*.png, etc.) safely.
  2. P1_HIGH         : NEEDS_REAL_PREVIEW + F3D rendering + qwen35-08b-vision:latest QA.
  3. P2_DEFERRED     : Non-critical cosmetic work deferred when free RAM < 3.5 GB.
"""

import argparse
import base64
from contextlib import closing
import json
import os
import re
import subprocess
import sys
import time
import warnings
import urllib.request
from pathlib import Path
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
ROOT = PIPE.parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import studio_core

BLUEPRINT_PATH = PIPE / "studio_agent_blueprint.json"
F3D_EXE = Path(r"C:\Program Files\F3D\bin\f3d.exe")
VISION_PAIRS_PATH = Path(r"C:\Users\mrfad\AppData\Local\hermes\models\vision_pairs.json")
NV_QA_RESULTS = PIPE / "nvidia_vision_qa_results.json"
REPROCESS_QUEUE_PATH = PIPE / "gate2_reprocess_queue.json"
MEMORY_PATH = PIPE / "studio_image_memory.json"
PREVIEW_REVIEW_DECISIONS_PATH = PIPE / "preview_review_decisions.jsonl"
THUMBS_DIR = ROOT / "_Thumbnails"

TARGET_PROFILES = {
    "gallery": (512, 384),
    "square_512": (512, 512),
    "square_1024": (1024, 1024),
    "wide_720": (1280, 720),
}
STUDIO_BG_RGB = (105, 123, 152)
STUDIO_BG_HEX = "#697b98"

F3D_SUPPORTED_EXTS = (".glb", ".gltf", ".obj", ".fbx", ".dae", ".stl", ".ply")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga"}
BAD_TEX_NAME_PAT = re.compile(
    r"(normal|nrm|_n\.|rough|metal|spec|bump|height|disp|_ao\.|uv_map|screen_lck|signcontent)",
    re.I,
)
from qa_contracts import PROMO_AD_PAT, _RAW_TEXTURE_PAT
NON_3D_TRACKS = {"PBR_TEXTURE", "ANIMATION", "AUDIO", "2D_ASSET"}
MAX_RETRIES = 1
MIN_FREE_RAM_GB = 3.5

SCORE_MIN = 0.0
SCORE_MAX = 10.0
SCORE_INIT = 1.0
SCORE_PASS_DELTA = 1.5
SCORE_FAIL_DELTA = -2.0
FAST_TRACK_THRESHOLD = 3
DEMOTION_SCORE_THRESHOLD = 1.5


def load_blueprint() -> dict:
    """Load reusable studio agent blueprint for inherited thresholds and choices."""
    if BLUEPRINT_PATH.exists():
        try:
            return json.loads(BLUEPRINT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


# ---------------------------------------------------------------------------
# Part 1: Active Reinforcement Memory & Confidence Scoring (StudioMemoryStore)
# ---------------------------------------------------------------------------
class StudioMemoryStore:
    """Active confidence-scored reinforcement memory with auto-migration & fast-track promotion."""

    def __init__(self, path: Path = MEMORY_PATH, namespace: str = "studio_image_agent"):
        self.path = path
        self.namespace = namespace
        self.data = self._load()

    @staticmethod
    def make_signature(track: str, defect: str, root_cause: str = "default") -> str:
        t = (track or "ALL").strip().upper()
        d = (defect or "NONE").strip().upper()
        r = (root_cause or "default").strip().lower()
        return f"{t}|{d}|{r}"

    def _migrate_procedural_record(self, rec: dict) -> dict:
        """Auto-migrate older procedural records on load for backward compatibility."""
        track = rec.get("track", "ALL")
        defect = rec.get("defect", "FRAMING_TOO_SMALL" if "framing" in rec.get("id", "") else "GENERAL")
        root_cause = rec.get("root_cause", "default")
        sig = rec.get("signature") or self.make_signature(track, defect, root_cause)
        score = float(rec.get("score", SCORE_INIT))
        score = max(SCORE_MIN, min(SCORE_MAX, score))
        succ = int(rec.get("success_count", 0))
        fail = int(rec.get("fail_count", 0))
        consec = int(rec.get("consecutive_exact_passes", 0))
        status = rec.get("status")
        if status not in ("CANDIDATE", "CONFIRMED_FAST_TRACK"):
            status = "CONFIRMED_FAST_TRACK" if consec >= FAST_TRACK_THRESHOLD else "CANDIDATE"
        return {
            "id": rec.get("id", f"proc_{abs(hash(sig)) % 100000}"),
            "signature": sig,
            "track": track,
            "defect": defect,
            "root_cause": root_cause,
            "recipe": rec.get("recipe", ""),
            "action_params": rec.get("action_params", {"profile": "gallery"}),
            "score": round(score, 2),
            "success_count": succ,
            "fail_count": fail,
            "consecutive_exact_passes": consec,
            "status": status,
            "updated_at": rec.get("updated_at", time.strftime("%Y-%m-%d %H:%M:%S")),
        }

    def _default_data(self) -> dict:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        return {
            "namespace": self.namespace,
            "version": 2,
            "semantic": [
                {
                    "id": "sem_vlm_params",
                    "rule": "qwen35-08b-vision:latest requires think=false and num_ctx=2048 for fast JSON QA (~1.7s/img).",
                    "evidence": "gate2_qwen35_08b_benchmark.json",
                    "updated_at": now,
                },
                {
                    "id": "sem_f3d_flags",
                    "rule": "F3D requires --no-config --background-color=#697b98 --resolution W,H --verbose quiet.",
                    "evidence": "f3d_clean.png verification",
                    "updated_at": now,
                },
            ],
            "procedural": [
                self._migrate_procedural_record({
                    "id": "proc_promo_purge",
                    "signature": "ALL|PROMO_OR_BANNER|default",
                    "track": "ALL",
                    "defect": "PROMO_OR_BANNER",
                    "root_cause": "default",
                    "recipe": "Delete verified COUPON/promo image files only -> clear preview_rel -> select real 2D image or render 3D via F3D.",
                    "action_params": {"profile": "gallery"},
                    "score": 4.0,
                    "success_count": 1,
                    "consecutive_exact_passes": 1,
                    "status": "CANDIDATE",
                }),
                self._migrate_procedural_record({
                    "id": "proc_3d_framing_zoom",
                    "signature": "3D_ASSET|FRAMING_TOO_SMALL|camera_distance",
                    "track": "3D_ASSET",
                    "defect": "FRAMING_TOO_SMALL",
                    "root_cause": "camera_distance",
                    "recipe": "Re-render 3D model in F3D with zoom_factor=1.6 and 3/4 studio camera.",
                    "action_params": {"zoom_factor": 1.6, "elevation": 20, "azimuth": 35, "profile": "gallery"},
                    "score": 1.0,
                    "status": "CANDIDATE",
                }),
            ],
            "episodic": [],
        }

    def _load(self) -> dict:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                raw["version"] = 2
                raw["procedural"] = [self._migrate_procedural_record(r) for r in raw.get("procedural", [])]
                return raw
            except Exception:
                pass
        return self._default_data()

    def retrieve(self, track: str = "", defect: str = "", root_cause: str = "default", limit: int = 5) -> dict:
        """Retrieve recipes ordered by CONFIRMED_FAST_TRACK first, exact signature match, then score DESC."""
        exact_sig = self.make_signature(track, defect, root_cause)
        procs = list(self.data.get("procedural", []))
        relevant = [
            p for p in procs
            if (not track or p.get("track") in ("ALL", track))
            and (not defect or p.get("defect") in ("GENERAL", defect))
        ]
        relevant.sort(
            key=lambda p: (
                1 if p.get("status") == "CONFIRMED_FAST_TRACK" else 0,
                1 if p.get("signature") == exact_sig else 0,
                float(p.get("score", 0.0)),
            ),
            reverse=True,
        )
        eps = [
            e for e in reversed(self.data.get("episodic", []))
            if (not track or e.get("track") == track) and (not defect or e.get("defect") == defect)
        ][:limit]
        return {
            "semantic": self.data.get("semantic", [])[:limit],
            "procedural": relevant[:limit],
            "episodic": eps,
        }

    def update_procedure_score(
        self,
        track: str,
        defect: str,
        root_cause: str,
        action_params: dict,
        passed: bool,
        fixed_issue: bool = True,
        recipe_desc: str = "",
    ) -> dict:
        """
        Reinforcement update:
        - Exact signature + verified PASS + fixed_issue: +1.5 score (clamped 10.0), consecutive_exact_passes += 1;
          promotes to CONFIRMED_FAST_TRACK once consecutive_exact_passes >= 3.
        - Failed or unfixed result: -2.0 score (clamped 0.0), fail_count += 1, consecutive_exact_passes = 0;
          demotes CONFIRMED_FAST_TRACK -> CANDIDATE if score < 1.5 or not fixed_issue.
        """
        sig = self.make_signature(track, defect, root_cause)
        procs = self.data.setdefault("procedural", [])
        rec = next((p for p in procs if p.get("signature") == sig), None)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        if rec is None:
            rec = self._migrate_procedural_record({
                "id": f"proc_{abs(hash(sig)) % 100000}",
                "signature": sig,
                "track": (track or "ALL").upper(),
                "defect": (defect or "NONE").upper(),
                "root_cause": (root_cause or "default").lower(),
                "recipe": recipe_desc or f"Auto-learned recipe for {sig}",
                "action_params": action_params,
                "score": SCORE_INIT,
                "updated_at": now,
            })
            procs.append(rec)

        if passed and fixed_issue:
            rec["success_count"] = int(rec.get("success_count", 0)) + 1
            rec["consecutive_exact_passes"] = int(rec.get("consecutive_exact_passes", 0)) + 1
            rec["score"] = round(min(SCORE_MAX, float(rec.get("score", SCORE_INIT)) + SCORE_PASS_DELTA), 2)
            rec["action_params"] = action_params
            if rec["consecutive_exact_passes"] >= FAST_TRACK_THRESHOLD:
                rec["status"] = "CONFIRMED_FAST_TRACK"
        else:
            rec["fail_count"] = int(rec.get("fail_count", 0)) + 1
            rec["consecutive_exact_passes"] = 0
            rec["score"] = round(max(SCORE_MIN, float(rec.get("score", SCORE_INIT)) + SCORE_FAIL_DELTA), 2)
            if rec["score"] < DEMOTION_SCORE_THRESHOLD or not fixed_issue:
                rec["status"] = "CANDIDATE"

        rec["updated_at"] = now
        return rec

    def record_episode(self, uid: str, track: str, defect: str, action: str, outcome: str, root_cause: str) -> None:
        episodes = self.data.setdefault("episodic", [])
        episodes.append({
            "id": f"ep_{int(time.time())}_{uid[:8]}",
            "uid": uid,
            "track": track,
            "defect": defect,
            "action": action,
            "outcome": outcome,
            "root_cause": root_cause,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        if len(episodes) > 500:
            self.data["episodic"] = episodes[-500:]

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# Pre-Flight, Resource Guards, Cache-Busting & Aspect-Ratio-Safe Sizing
# ---------------------------------------------------------------------------
def get_free_ram_gb() -> float:
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory"],
            text=True,
            timeout=5,
        ).strip()
        return round(int(out) / (1024 * 1024), 2)
    except Exception:
        return 8.0


def preflight_check(require_f3d: bool = False) -> tuple[bool, dict]:
    """Preparation before any batch: locks, F3D binary, Ollama health, RAM guard, and VLM params."""
    free_ram = get_free_ram_gb()
    f3d_ok = F3D_EXE.exists()
    ollama_ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            ollama_ok = r.status == 200
    except Exception:
        ollama_ok = False

    info = {
        "free_ram_gb": free_ram,
        "ram_ok": free_ram >= MIN_FREE_RAM_GB,
        "f3d_exists": f3d_ok,
        "ollama_alive": ollama_ok,
        "daemon_lock_exists": studio_core.DAEMON_LOCK.exists(),
        "gpu_lock_exists": studio_core.GPU_LOCK.exists(),
        "vlm_params": {"model": "qwen35-08b-vision:latest", "think": False, "num_ctx": 2048, "timeout_sec": 45},
    }
    ok = info["ram_ok"] and ollama_ok and (f3d_ok if require_f3d else True)
    return ok, info


def delete_superseded_thumb(old_rel: str, new_rel: str) -> bool:
    """Safely delete old superseded thumbnail inside _Thumbnails/ after replacement is verified."""
    if not old_rel or old_rel == new_rel or not old_rel.startswith("_Thumbnails/"):
        return False
    old_p = ROOT / old_rel
    if old_p.exists() and old_p.is_file() and old_p.suffix.lower() in IMAGE_EXTS:
        try:
            old_p.unlink()
            return True
        except Exception:
            return False
    return False


def ensure_target_profile(img_path: Path, profile: str = "gallery", out_path: Path | None = None) -> tuple[bool, str]:
    """Resize/pad image to target_profile WITHOUT stretching aspect ratio."""
    target_size = TARGET_PROFILES.get(profile, TARGET_PROFILES["gallery"])
    try:
        with Image.open(img_path) as im:
            dest = out_path or img_path
            if im.size == target_size and dest == img_path:
                return True, f"ALREADY_{target_size[0]}x{target_size[1]}"
            rgb = im.convert("RGB")
            fitted = ImageOps.pad(rgb, target_size, method=Image.Resampling.LANCZOS, color=STUDIO_BG_RGB)
            dest.parent.mkdir(parents=True, exist_ok=True)
            fitted.save(dest, format="PNG", optimize=True)
            return True, f"PADDED_TO_{target_size[0]}x{target_size[1]}"
    except Exception as e:
        return False, f"RESIZE_FAILED:{e}"


# ---------------------------------------------------------------------------
# Fast PIL Pre-Check & Multi-Image Selection
# ---------------------------------------------------------------------------
def fast_precheck(img_path: Path | None, track: str = "3D_ASSET", rel_str: str = "") -> tuple[str, str]:
    """0ms PIL/filesystem pre-check before any VLM call."""
    if img_path is None or not str(img_path).strip() or not img_path.exists():
        return "REJECT", "NO_PREVIEW_AT_ALL"
    try:
        sz = img_path.stat().st_size
    except Exception:
        return "REJECT", "CORRUPT_ASSET"
    if sz < 1800:
        return "REJECT", "BLANK_OR_TINY"
    if PROMO_AD_PAT.search(img_path.name):
        return "REJECT", "PROMO_OR_BANNER"

    is_3d = track not in NON_3D_TRACKS
    if is_3d and not rel_str.startswith("_Thumbnails/") and BAD_TEX_NAME_PAT.search(img_path.name):
        return "REJECT", "RAW_TEX_NAME"

    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            st = ImageStat.Stat(rgb)
            if (sum(st.stddev) / 3.0) < 7.5:
                return "REJECT", "BLANK"

            if is_3d:
                small = rgb.resize((64, 48))
                px = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())
                fg_indices = []
                for idx, p in enumerate(px):
                    is_studio_bg = 85 <= p[0] <= 125 and 105 <= p[1] <= 145 and 130 <= p[2] <= 175
                    is_dark_bg = p[0] < 35 and p[1] < 45 and p[2] < 65
                    if not is_studio_bg and not is_dark_bg:
                        fg_indices.append((idx % 64, idx // 64, p))

                fg_ratio = len(fg_indices) / len(px)
                if len(fg_indices) > 20:
                    avg_r = sum(x[2][0] for x in fg_indices) / len(fg_indices)
                    avg_g = sum(x[2][1] for x in fg_indices) / len(fg_indices)
                    avg_b = sum(x[2][2] for x in fg_indices) / len(fg_indices)
                    if avg_b > 175 and (avg_b - avg_r) > 45 and (avg_b - avg_g) > 45:
                        return "REJECT", "PURPLE_NORMAL"

                if rel_str.startswith(("_Thumbnails/mst3d_", "_Thumbnails/origrelink_", "_Thumbnails/f3d_")):
                    if fg_indices:
                        xs = [x[0] for x in fg_indices]
                        ys = [x[1] for x in fg_indices]
                        bbox_area = ((max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1)) / len(px)
                        if fg_ratio < 0.035 or bbox_area < 0.08:
                            return "REJECT", "FRAMING_TOO_SMALL"
                    else:
                        return "REJECT", "BLANK"
    except Exception:
        return "REJECT", "CORRUPT_ASSET"

    return "OK", "PRECHECK_PASS"


# _RAW_TEXTURE_PAT imported from qa_contracts


def _score_preview_sharpness_and_framing(img: Image.Image) -> float:
    """Compute fast 0-100 quality score from edge sharpness & center foreground contrast."""
    try:
        small = img.convert("RGB").resize((192, 144), Image.Resampling.BILINEAR)
        edges = small.filter(ImageFilter.FIND_EDGES)
        edge_std = sum(ImageStat.Stat(edges).stddev) / 3.0
        # Center 60% crop vs full frame: ensures subject isn't missing from center
        cw, ch = small.size
        center = small.crop((int(cw * 0.2), int(ch * 0.2), int(cw * 0.8), int(ch * 0.8)))
        center_std = sum(ImageStat.Stat(center).stddev) / 3.0
        mean_luma = sum(ImageStat.Stat(center).mean) / 3.0
        luma_penalty = 20.0 if (mean_luma < 15 or mean_luma > 245) else 0.0
        return max(0.0, min(100.0, edge_std * 1.1 + center_std * 0.6 - luma_penalty))
    except Exception:
        return 0.0


def select_best_preview(candidates: list[Path], track: str = "3D_ASSET", current_preview_rel: str | None = None) -> tuple[Path | None, str]:
    """MULTI_IMAGE_SELECTION: pick clearest valid non-ad, non-texture hero preview.

    Never returns the current preview itself as a recommendation. If no valid
    alternative exists (all candidates are texture maps, ads, corrupt, or same
    as current), returns (None, "NO_VALID_CANDIDATE") so callers can show an
    honest "no alternative" state instead of a wrong/blank image.
    """
    current_stem = Path(current_preview_rel).stem.lower() if current_preview_rel else ""
    current_name = Path(current_preview_rel).name.lower() if current_preview_rel else ""
    scored = []
    is_3d_track = track in ("3D_CHARACTER", "3D_ASSET")
    for p in candidates:
        if p.name.lower() == current_name or p.stem.lower() == current_stem:
            continue
        if PROMO_AD_PAT.search(p.name):
            continue
        if is_3d_track and _RAW_TEXTURE_PAT.search(p.name):
            continue
        status, _ = fast_precheck(p, track=track, rel_str=p.name)
        if status != "OK":
            continue
        try:
            with Image.open(p) as im:
                w, h = im.size
                quality_score = _score_preview_sharpness_and_framing(im)
            if quality_score < 12.0 or w < 96 or h < 96:
                continue
            area_score = min(w * h, 1920 * 1080) / 10000.0
            aspect_penalty = abs((w / max(h, 1)) - (4 / 3)) * 25.0
            lname = p.name.lower()
            hero_bonus = 35.0 if any(k in lname for k in ("render", "turntable", "f3d", "preview", "thumb", "front", "hero")) else 0.0
            animation_bonus = 0.0
            animation_penalty = 0.0
            if not is_3d_track:
                if any(k in lname for k in ("idle", "default", "stand")):
                    animation_bonus = 210.0
                elif any(k in lname for k in ("walk", "run", "character")):
                    animation_bonus = 90.0
                if any(k in lname for k in ("attack", "hurt", "death", "dead", "hit", "protect", "fall")):
                    animation_penalty = 55.0
            sheet_penalty = -25.0 if any(k in lname for k in ("sheet", "collage", "grid", "atlas")) else 0.0
            total = quality_score + area_score + hero_bonus + animation_bonus - animation_penalty + sheet_penalty - aspect_penalty
            scored.append((total, p))
        except Exception:
            continue
    if not scored:
        return None, "NO_VALID_CANDIDATE"
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1], "SELECTED_BEST_SHARP"


# ---------------------------------------------------------------------------
# Part 2: User Flags (🚩), Manual Asset Browser, Crop/Local Editor & Bot Lock
# ---------------------------------------------------------------------------
def set_user_flag(asset_id: str, flagged: bool, reason: str = "") -> dict:
    """Persist user flag (🚩) and defect reason in knowledge.db for specialized agent routing."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    with closing(studio_core.get_db_connection()) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(assets)").fetchall()}
        if "user_flag_reason" not in cols:
            conn.execute("ALTER TABLE assets ADD COLUMN user_flag_reason TEXT DEFAULT ''")
        row = conn.execute("SELECT asset_id, manual_user_locked FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "ASSET_NOT_FOUND"}
        clean_reason = (reason or "").strip() if flagged else ""
        conn.execute(
            "UPDATE assets SET user_flagged = ?, user_flag_reason = ? WHERE asset_id = ?",
            (1 if flagged else 0, clean_reason, asset_id),
        )
        conn.commit()
    studio_core.record_audit_event("user_flag_update", started_at, "OK", f"asset={asset_id}, flagged={flagged}, reason={clean_reason}", True)
    return {"ok": True, "asset_id": asset_id, "user_flagged": int(flagged), "reason": clean_reason}


def reset_manual_lock(asset_id: str) -> dict:
    """Explicitly unlock manual_user_locked so the bot may process this card again."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute("SELECT asset_id, track FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "ASSET_NOT_FOUND"}
        conn.execute("UPDATE assets SET manual_user_locked = 0 WHERE asset_id = ?", (asset_id,))
        conn.commit()
    studio_core.record_audit_event("manual_lock_reset", started_at, "OK", f"asset={asset_id}", True)
    return {"ok": True, "asset_id": asset_id, "manual_user_locked": 0}


def open_asset_folder_in_explorer(asset_id: str) -> dict:
    """Open the asset's actual disk path visibly in Windows Explorer via ShellExecuteW."""
    import ctypes
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute("SELECT asset_id, path FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "ASSET_NOT_FOUND"}
    p = Path(row["path"])
    if not p.is_absolute():
        p = ROOT / p
    p = p.resolve()
    if not p.exists():
        p = p.parent.resolve()
    if not p.exists():
        return {"ok": False, "error": f"PATH_NOT_FOUND:{row['path']}"}
    norm = os.path.normpath(str(p))
    folder_norm = os.path.normpath(str(p.parent if p.is_file() else p))
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1  # SW_SHOWNORMAL — override inherited SW_HIDE from background server
    try:
        if p.is_file():
            subprocess.Popen(["explorer.exe", f'/select,{norm}'], startupinfo=si)
        else:
            subprocess.Popen(["explorer.exe", folder_norm], startupinfo=si)
        return {"ok": True, "asset_id": asset_id, "opened_path": folder_norm}
    except Exception as exc:
        return {"ok": False, "error": f"EXPLORER_OPEN_FAILED:{exc}", "opened_path": folder_norm}


def get_agent_live_report() -> dict:
    """Return live status, DB QA breakdown, reinforcement recipes, and recent audit events."""
    daemon_file = PIPE / "daemon_status.json"
    daemon_status = {}
    if daemon_file.exists():
        try:
            daemon_status = json.loads(daemon_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    daemon_pid = int(daemon_status.get("pid", 0) or 0)
    daemon_alive = bool(daemon_pid and studio_core._pid_is_alive(daemon_pid))

    with closing(studio_core.get_db_connection()) as conn:
        qa_rows = conn.execute("SELECT vision_qa_status, COUNT(*) AS cnt FROM assets GROUP BY vision_qa_status").fetchall()
        flagged_cnt = conn.execute("SELECT COUNT(*) FROM assets WHERE user_flagged = 1").fetchone()[0]
        locked_cnt = conn.execute("SELECT COUNT(*) FROM assets WHERE manual_user_locked = 1").fetchone()[0]

    mem = StudioMemoryStore()
    audit_events = []
    if studio_core.AUDIT_LOG.exists():
        lines = studio_core.AUDIT_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()
        for ln in lines[-15:]:
            try:
                audit_events.append(json.loads(ln))
            except Exception:
                pass
    audit_events.reverse()

    return {
        "ok": True,
        "daemon_alive": daemon_alive,
        "daemon_pid": daemon_pid,
        "daemon_cycle": daemon_status.get("cycle", 0),
        "daemon_updated_at": daemon_status.get("updated_at", ""),
        "ollama_alive": daemon_status.get("ollama_alive", False),
        "user_flagged_count": flagged_cnt,
        "manual_locked_count": locked_cnt,
        "qa_breakdown": {r["vision_qa_status"]: r["cnt"] for r in qa_rows},
        "procedural_recipes": mem.data.get("procedural", []),
        "recent_episodes": list(reversed(mem.data.get("episodic", [])[-10:])),
        "recent_audit": audit_events,
    }


def _validate_preview_candidate(
    path: Path,
    track: str,
    rel: str,
    library_root: Path,
) -> tuple[str, str, int, int]:
    """Strict, bounded image validation shared by folder candidates and saved previews."""
    try:
        root = library_root.resolve()
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
        if path.is_symlink() or not resolved.is_file():
            return "REJECT", "NOT_A_REGULAR_LIBRARY_FILE", 0, 0
        if resolved.suffix.lower() not in IMAGE_EXTS:
            return "REJECT", "UNSUPPORTED_IMAGE_FORMAT", 0, 0
        if resolved.stat().st_size < 1800:
            return "REJECT", "BLANK_OR_TINY", 0, 0
        role = _preview_image_role(resolved, track)
        if role == "promo_or_ad":
            return "REJECT", "PROMO_OR_BANNER", 0, 0
        if role == "texture_or_data_map" and track not in NON_3D_TRACKS:
            return "REJECT", "RAW_TEXTURE_ROLE", 0, 0
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(resolved) as im:
                width, height = im.size
                if width < 2 or height < 2:
                    return "REJECT", "EMPTY_DIMENSIONS", width, height
                if width * height > 48_000_000:
                    return "REJECT", "OVERSIZED_IMAGE", width, height
                im.verify()
        status, reason = fast_precheck(resolved, track=track, rel_str=rel)
        return status, reason, width, height
    except Image.DecompressionBombError:
        return "REJECT", "IMAGE_DECOMPRESSION_BOMB", 0, 0
    except Image.DecompressionBombWarning:
        return "REJECT", "IMAGE_DECOMPRESSION_BOMB_WARNING", 0, 0
    except (OSError, ValueError, RuntimeError):
        return "REJECT", "CORRUPT_OR_UNSAFE_IMAGE", 0, 0
    except Exception:
        return "REJECT", "IMAGE_VALIDATION_ERROR", 0, 0


def _find_near_duplicate_image_groups(
    images: list[dict], library_root: Path, max_images: int = 32, max_distance: int = 4
) -> list[dict]:
    """Report near-duplicate images without hiding, deleting, or merging any file."""
    try:
        import imagehash
    except Exception:
        return []
    hashed = []
    for item in images[:max_images]:
        try:
            with Image.open(library_root / item["rel"]) as im:
                h = imagehash.phash(im.convert("RGB").resize((256, 256)))
            hashed.append((item, h))
        except Exception:
            continue
    parent = list(range(len(hashed)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(hashed)):
        for j in range(i + 1, len(hashed)):
            # Different semantic roles are not treated as duplicate candidates.
            if hashed[i][0].get("role") != hashed[j][0].get("role"):
                continue
            if hashed[i][1] - hashed[j][1] <= max_distance:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
    buckets: dict[int, list[dict]] = {}
    for i, (item, _hash) in enumerate(hashed):
        buckets.setdefault(find(i), []).append(item)
    groups = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        group_id = f"near-dup-{len(groups) + 1:02d}"
        for item in members:
            item["near_duplicate_group"] = group_id
        groups.append({"group_id": group_id, "role": members[0].get("role", "image_candidate"),
                       "count": len(members), "items": [{"name": x["name"], "rel": x["rel"]} for x in members],
                       "action": "review_only_no_files_changed"})
    return groups


def _preview_image_role(path: Path, track: str) -> str:
    """Conservative role hint; never treats a texture map as a beauty preview."""
    name = path.name.lower()
    if PROMO_AD_PAT.search(name):
        return "promo_or_ad"
    if _RAW_TEXTURE_PAT.search(name) or BAD_TEX_NAME_PAT.search(name):
        return "texture_or_data_map"
    if any(k in name for k in ("atlas", "spritesheet", "sprite_sheet", "contact", "collage", "grid")):
        return "sprite_sheet_or_contact_sheet"
    if any(k in name for k in ("render", "turntable", "preview", "hero", "front", "beauty")):
        return "presentation_candidate"
    return "image_candidate"


def _preview_scan_priority(path: Path, track: str, asset_path: Path, folder: Path) -> tuple:
    """Stable bounded-scan order: model-matched hero images, presentation views, then ordinary art."""
    role = _preview_image_role(path, track)
    role_rank = {
        "presentation_candidate": 0,
        "image_candidate": 1,
        "sprite_sheet_or_contact_sheet": 3,
        "texture_or_data_map": 6,
        "promo_or_ad": 7,
    }.get(role, 5)
    stem = asset_path.stem.lower() if asset_path.is_file() else ""
    image_stem = path.stem.lower()
    same_model = bool(stem and (image_stem == stem or image_stem.startswith(stem + "_") or stem.startswith(image_stem + "_")))
    depth = len(path.relative_to(folder).parts)
    name = path.name.lower()
    token_rank = 0 if any(k in name for k in ("preview", "hero", "beauty", "render", "turntable", "thumbnail", "thumb")) else 1
    return (0 if same_model and role_rank < 6 else role_rank, token_rank, depth, name)


def _scan_directory_priority(name: str, model_stem: str) -> tuple:
    lowered = name.lower()
    if any(k in lowered for k in ("preview", "render", "thumbnail", "turntable", "beauty")):
        rank = 0
    elif model_stem and model_stem in lowered:
        rank = 1
    elif any(k in lowered for k in ("texture", "material", "maps", "source", "raw")):
        rank = 5
    elif any(k in lowered for k in ("sample", "demo", "example")):
        rank = 4
    else:
        rank = 2
    return rank, lowered


def _image_group_key(rel: str, folder_rel: str) -> tuple[str, str]:
    """Keep collection subfolders separate; never promote a child sprite into a collection hero."""
    rel_parts = Path(rel).parts
    folder_parts = Path(folder_rel).parts
    try:
        relative_parts = rel_parts[len(folder_parts):]
    except Exception:
        relative_parts = ()
    if len(relative_parts) > 1:
        return relative_parts[0], relative_parts[0]
    return "_root", ""


def _build_grouped_preview_recommendations(
    images: list[dict], folder: Path, root: Path, track: str, current_preview_rel: str | None = None
) -> tuple[list[dict], str, str]:
    """Select one preview per immediate child group, and a global hero only if unambiguous."""
    folder_rel = folder.resolve().relative_to(root.resolve()).as_posix()
    grouped: dict[str, list[dict]] = {}
    for item in images:
        key, label = _image_group_key(item["rel"], folder_rel)
        item["group_key"] = key
        item["group_rel"] = label
        grouped.setdefault(key, []).append(item)

    group_results = []
    for key, members in sorted(grouped.items()):
        selected, reason = select_best_preview(
            [root / item["rel"] for item in members], track=track, current_preview_rel=current_preview_rel
        )
        selected_rel = selected.resolve().relative_to(root.resolve()).as_posix() if selected else ""
        for item in members:
            item["recommended_in_group"] = bool(selected_rel and item["rel"] == selected_rel)
        group_results.append({
            "group_key": key,
            "label": key if key != "_root" else folder.name,
            "count": len(members),
            "recommended_preview": selected_rel,
            "recommendation_reason": reason,
        })

    if len(group_results) == 1:
        selected_rel = group_results[0]["recommended_preview"]
        return group_results, selected_rel, group_results[0]["recommendation_reason"]
    if len(group_results) > 1:
        return group_results, "", "MULTIPLE_ASSET_GROUPS_REVIEW_REQUIRED"
    return [], "", "NO_VALID_CANDIDATE"


def _normalize_browse_scan_limits(scan_limit: int, image_check_limit: int) -> tuple[int, int]:
    """Clamp editor scan work to safe, predictable upper bounds."""
    return max(40, min(int(scan_limit), 1200)), max(16, min(int(image_check_limit), 256))


def browse_asset_folder(asset_id: str, scan_limit: int = 160, image_check_limit: int = 48) -> dict:
    """Return safe, validated image candidates and diagnostics for one asset folder.

    Invalid images are deliberately separated from selectable previews so clients
    cannot accidentally render empty/corrupt files as thumbnails.
    """
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute(
            "SELECT asset_id, name, track, path, preview_rel, user_flagged, manual_user_locked FROM assets WHERE asset_id = ?",
            (asset_id,),
        ).fetchone()
    if not row:
        return {"ok": False, "error": "ASSET_NOT_FOUND"}

    asset_path = Path(row["path"]).resolve()
    root_resolved = ROOT.resolve()
    folder = (asset_path if asset_path.is_dir() else asset_path.parent).resolve()
    try:
        folder.relative_to(root_resolved)
    except ValueError:
        return {"ok": False, "error": "ASSET_PATH_OUTSIDE_LIBRARY"}

    # Caller-controlled expansion is bounded to keep the editor responsive.
    scan_limit, image_check_limit = _normalize_browse_scan_limits(scan_limit, image_check_limit)
    images, rejected_images, files = [], [], []
    scanned = 0
    truncated = False
    image_checks = 0
    if folder.exists() and folder.is_dir():
        import os
        model_stem = asset_path.stem.lower() if asset_path.is_file() else ""
        for current, dirnames, filenames in os.walk(folder, followlinks=False):
            current_path = Path(current)
            dirnames[:] = sorted(
                [d for d in dirnames if not (current_path / d).is_symlink()],
                key=lambda d: _scan_directory_priority(d, model_stem),
            )
            ordered_files = sorted(
                (current_path / name for name in filenames),
                key=lambda item: _preview_scan_priority(item, row["track"] or "", asset_path, folder),
            )
            for p in ordered_files:
                if scanned >= scan_limit:
                    truncated = True
                    break
                scanned += 1
                try:
                    if p.is_symlink() or not p.is_file():
                        continue
                    resolved = p.resolve()
                    resolved.relative_to(root_resolved)
                    rel = resolved.relative_to(root_resolved).as_posix()
                    stat = p.stat()
                    entry = {"name": p.name, "rel": rel, "size_kb": round(stat.st_size / 1024, 1)}
                    if p.suffix.lower() in IMAGE_EXTS:
                        if image_checks >= image_check_limit:
                            truncated = True
                            continue
                        image_checks += 1
                        role = _preview_image_role(p, row["track"] or "")
                        status, reason, width, height = _validate_preview_candidate(
                            p, row["track"] or "3D_ASSET", rel, root_resolved
                        )
                        entry.update({"role": role, "valid": status == "OK", "validation": reason,
                                      "width": width, "height": height})
                        if status == "OK":
                            images.append(entry)
                        else:
                            rejected_images.append(entry)
                    else:
                        files.append(entry)
                except (OSError, ValueError):
                    continue
            if scanned >= scan_limit:
                if dirnames:
                    truncated = True
                break

    current_preview_valid = False
    current_preview_reason = "NO_CURRENT_PREVIEW"
    current_preview_rel = (row["preview_rel"] or "").replace("\\", "/")
    if current_preview_rel:
        try:
            current_path = (root_resolved / current_preview_rel).resolve()
            current_path.relative_to(root_resolved)
            if current_path.is_file():
                current_status, current_preview_reason, current_width, current_height = _validate_preview_candidate(
                    current_path, row["track"] or "3D_ASSET", current_preview_rel, root_resolved
                )
                current_preview_valid = current_status == "OK"
            else:
                current_preview_reason = "CURRENT_PREVIEW_MISSING"
        except Exception:
            current_preview_valid = False
            current_preview_reason = "CURRENT_PREVIEW_INVALID_OR_OUTSIDE_LIBRARY"

    # The selector expects absolute paths; retain library-relative identity in output.
    # Quality ranking is deliberately bounded to the first 16 verified candidates.
    if current_preview_valid:
        # Honest contract: a valid current preview needs no alternative.
        # Never propose a replacement (even a sharper sibling) because that
        # makes correct previews look broken and invites wrong approvals.
        image_groups, selected_rel, selected_reason = [], "", "CURRENT_PREVIEW_VALID"
        rec_status = "CURRENT_VALID"
    else:
        image_groups, selected_rel, selected_reason = _build_grouped_preview_recommendations(
            images, folder, root_resolved, row["track"] or "3D_ASSET", current_preview_rel
        ) if images else ([], "", "NO_VALID_CANDIDATE")
        if selected_rel:
            rec_status = "HAS_CANDIDATE"
        elif selected_reason == "MULTIPLE_ASSET_GROUPS_REVIEW_REQUIRED":
            rec_status = "MULTIPLE_GROUPS"
        else:
            rec_status = "NO_CANDIDATE_FOUND"
    for item in images:
        item["recommended"] = bool(selected_rel and item["rel"] == selected_rel)
    near_duplicate_groups = _find_near_duplicate_image_groups(images, root_resolved)

    return {
        "ok": True,
        "asset_id": row["asset_id"],
        "name": row["name"],
        "track": row["track"],
        "folder": str(folder),
        "current_preview": current_preview_rel,
        "current_preview_valid": current_preview_valid,
        "current_preview_reason": current_preview_reason,
        "recommended_preview": selected_rel,
        "recommendation_reason": selected_reason,
        "recommendation_status": rec_status,
        "image_groups": image_groups,
        "near_duplicate_groups": near_duplicate_groups,
        "similarity_scan": {"method": "ImageHash.pHash", "max_images": 32,
                            "hamming_distance_threshold": 4, "groups": len(near_duplicate_groups),
                            "action": "review_only_no_files_changed"},
        "user_flagged": int(row["user_flagged"]),
        "manual_user_locked": int(row["manual_user_locked"]),
        "scan": {"entries_scanned": scanned, "image_checks": image_checks, "truncated": truncated,
                 "scan_limit": scan_limit, "image_check_limit": image_check_limit,
                 "next_scan_limit": min(scan_limit * 2, 1200) if truncated and scan_limit < 1200 else None,
                 "next_image_check_limit": min(image_check_limit * 2, 256) if truncated and image_check_limit < 256 else None,
                 "ordering": "model_sibling_and_presentation_first_then_shallow_folder_priority",
                 "valid_images": len(images), "rejected_images": len(rejected_images),
                 "other_files": len(files)},
        "images": images[:120],
        "rejected_images": rejected_images[:80],
        "other_files": files[:80],
        "preview_policy": "valid_images_only; texture_maps_and_promos_excluded_from_3d_hero",
    }


def build_preview_review_item(asset: dict, browse: dict) -> dict:
    """Create a read-only review record from an asset row and its bounded folder scan."""
    current_valid = bool(browse.get("current_preview_valid"))
    recommended = str(browse.get("recommended_preview") or "")
    current = str(browse.get("current_preview") or "")
    status = str(asset.get("vision_qa_status") or "UNCHECKED")
    rejected = browse.get("rejected_images") or []
    if not current:
        reason = "NO_CURRENT_PREVIEW"
    elif not current_valid:
        reason = str(browse.get("current_preview_reason") or "CURRENT_PREVIEW_INVALID")
    elif status.startswith("REJECT"):
        reason = status
    elif status == "NEEDS_REAL_PREVIEW":
        reason = status
    elif not int(asset.get("has_preview") or 0):
        reason = "PREVIEW_FLAG_MISSING"
    else:
        reason = "REVIEW_CANDIDATE"
    rec_reason = str(browse.get("recommendation_reason") or "")
    if current_valid:
        # A valid current preview must never carry an alternative:
        # proposing one made correct previews look broken (user report).
        rec_status = "CURRENT_VALID"
        recommended = ""
    elif recommended:
        rec_status = "HAS_CANDIDATE"
    elif rec_reason == "MULTIPLE_ASSET_GROUPS_REVIEW_REQUIRED":
        rec_status = "MULTIPLE_GROUPS"
    elif rec_reason in ("NO_VALID_CANDIDATE", ""):
        rec_status = "NO_CANDIDATE_FOUND"
    else:
        rec_status = "NO_CANDIDATE_FOUND"
    return {
        "asset_id": str(asset.get("asset_id") or ""),
        "name": str(asset.get("name") or ""),
        "track": str(asset.get("track") or ""),
        "qa_status": status,
        "current_preview": current,
        "current_preview_valid": current_valid,
        "current_preview_reason": browse.get("current_preview_reason") or "",
       "recommended_preview": recommended,
       "recommendation_reason": browse.get("recommendation_reason") or "",
        "recommendation_status": rec_status,
       "reason": reason,
        "rejected_candidates": rejected[:12],
        "valid_candidates": (browse.get("images") or [])[:12],
        "near_duplicate_groups": browse.get("near_duplicate_groups") or [],
        "scan": browse.get("scan") or {},
        "action": "review_only_no_files_changed",
    }





def validate_current_preview_reference(asset: dict) -> tuple[str, str]:
    """Validate a saved preview link without trusting its stored QA status."""
    rel = str(asset.get("preview_rel") or "").replace("\\\\", "/")
    try:
        candidate = (ROOT / rel).resolve()
        candidate.relative_to(ROOT.resolve())
        if not candidate.is_file():
            return "REJECT", "CURRENT_PREVIEW_MISSING"
        status, reason, _, _ = _validate_preview_candidate(
            candidate, asset.get("track") or "3D_ASSET", rel, ROOT.resolve()
        )
        return status, reason
    except (OSError, ValueError):
        return "REJECT", "CURRENT_PREVIEW_INVALID_OR_OUTSIDE_LIBRARY"

def list_preview_review_queue(limit: int = 40, scan_limit: int = 120, image_check_limit: int = 32, audit_limit: int = 160, audit_offset: int = 0) -> dict:
    """List assets needing human preview review; never changes files or canonical metadata."""
    try:
        limit = max(1, min(int(limit), 100))
        scan_limit, image_check_limit = _normalize_browse_scan_limits(scan_limit, image_check_limit)
        audit_limit = max(40, min(int(audit_limit), 400))
        audit_offset = max(0, int(audit_offset))
    except (TypeError, ValueError):
        return {"ok": False, "error": "INVALID_QUEUE_LIMIT"}
    with closing(studio_core.get_db_connection()) as conn:
        flagged_rows = conn.execute(
            """
            SELECT asset_id, name, track, has_preview, preview_rel, vision_qa_status, qa_verified
            FROM assets
            WHERE COALESCE(vision_qa_status, '') = 'NEEDS_REAL_PREVIEW'
               OR COALESCE(vision_qa_status, '') LIKE 'REJECT:%'
               OR COALESCE(has_preview, 0) = 0
               OR COALESCE(preview_rel, '') = ''
            ORDER BY
              CASE WHEN COALESCE(vision_qa_status, '') LIKE 'REJECT:%' THEN 0
                   WHEN COALESCE(vision_qa_status, '') = 'NEEDS_REAL_PREVIEW' THEN 1
                   ELSE 2 END,
              COALESCE(qa_verified, 0) ASC, name COLLATE NOCASE ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        # Audit the actual current preview links across the library, not only records
        # that already carry a warning status. This catches stale PASS/UNCHECKED flags.
        all_preview_rows = conn.execute(
            """
            SELECT asset_id, name, track, has_preview, preview_rel, vision_qa_status, qa_verified
            FROM assets
            WHERE COALESCE(preview_rel, '') <> ''
            ORDER BY
              CASE
                WHEN track IN ('3D_ASSET', '3D_CHARACTER', '2D_ASSET') THEN 0
                WHEN track = 'ANIMATION' THEN 1
                WHEN track = 'AUDIO' THEN 2
                WHEN track = 'PBR_TEXTURE' THEN 3
                ELSE 4
              END,
              name COLLATE NOCASE ASC
            LIMIT ? OFFSET ?
            """,
            (audit_limit, audit_offset),
        ).fetchall()
    selected = {str(row["asset_id"]): dict(row) for row in flagged_rows}
    checked_current = 0
    invalid_current = 0
    invalid_reason_counts = {}
    for row in all_preview_rows:
        asset = dict(row)
        if asset["asset_id"] in selected:
            continue
        checked_current += 1
        status, reason = validate_current_preview_reference(asset)
        if status != "OK":
            invalid_current += 1
            invalid_reason_counts[reason] = invalid_reason_counts.get(reason, 0) + 1
            if str(asset.get("track") or "").upper() == "PBR_TEXTURE" and BAD_TEX_NAME_PAT.search(str(asset.get("preview_rel") or "")):
                reason = "TEXTURE_MAP_NOT_PRESENTATION_PREVIEW"
            asset["_queue_validation_reason"] = reason
            selected[str(asset["asset_id"])] = asset
            if len(selected) >= limit:
                break
    ordered_assets = list(selected.values())[:limit]
    items = []
    errors = []
    for asset in ordered_assets:
        result = browse_asset_folder(asset["asset_id"], scan_limit=scan_limit, image_check_limit=image_check_limit)
        if not result.get("ok"):
            errors.append({"asset_id": asset["asset_id"], "error": result.get("error", "BROWSE_FAILED")})
            continue
        item = build_preview_review_item(asset, result)
        if asset.get("_queue_validation_reason") and item.get("current_preview_valid"):
            item["current_preview_valid"] = False
            item["current_preview_reason"] = asset["_queue_validation_reason"]
            item["reason"] = asset["_queue_validation_reason"]
        if item["reason"] != "REVIEW_CANDIDATE" or item["rejected_candidates"] or item["recommended_preview"]:
            items.append(item)
    return {
        "ok": True,
        "mode": "read_only_review",
        "items": items,
        "errors": errors,
        "summary": {
            "returned": len(items),
            "scanned_assets": len(ordered_assets),
            "browse_errors": len(errors),
            "checked_current_previews": checked_current,
            "invalid_current_previews_found": invalid_current,
            "invalid_current_preview_reasons": invalid_reason_counts,
            "current_preview_audit_offset": audit_offset,
            "current_preview_audit_limit": audit_limit,
            "current_preview_audit_has_more": len(all_preview_rows) == audit_limit,
            "with_recommendation": sum(bool(x["recommended_preview"]) for x in items),
            "with_rejected_candidates": sum(bool(x["rejected_candidates"]) for x in items),
            "with_valid_current_preview": sum(bool(x["current_preview_valid"]) for x in items),
        },
        "limits": {"assets": limit, "scan": scan_limit, "image_checks": image_check_limit,
                   "audit_limit": audit_limit, "audit_offset": audit_offset},
        "safety": "read_only_no_db_writes_no_file_changes",
    }



def record_preview_review_decision(
    asset_id: str, candidate_rel: str, decision: str, note: str = ""
) -> dict:
    """Append a human preview-review decision without changing assets or database links."""
    allowed = {"APPROVE_CANDIDATE", "REJECT_CANDIDATE", "DEFER"}
    decision = str(decision or "").strip().upper()
    asset_id = str(asset_id or "").strip()
    candidate_rel = str(candidate_rel or "").replace("\\\\", "/").strip()
    if not asset_id or decision not in allowed:
        return {"ok": False, "error": "INVALID_REVIEW_DECISION"}
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute(
            "SELECT asset_id, track FROM assets WHERE asset_id = ?", (asset_id,)
        ).fetchone()
    if not row:
        return {"ok": False, "error": "ASSET_NOT_FOUND"}
    if decision == "APPROVE_CANDIDATE":
        if not candidate_rel:
            return {"ok": False, "error": "APPROVAL_REQUIRES_CANDIDATE"}
        try:
            candidate = (ROOT / candidate_rel).resolve()
            candidate.relative_to(ROOT.resolve())
            if not candidate.is_file():
                return {"ok": False, "error": "CANDIDATE_NOT_FOUND"}
            status, reason, width, height = _validate_preview_candidate(
                candidate, row["track"] or "3D_ASSET", candidate_rel, ROOT.resolve()
            )
            if status != "OK":
                return {"ok": False, "error": "CANDIDATE_FAILED_VALIDATION", "reason": reason}
        except (OSError, ValueError):
            return {"ok": False, "error": "CANDIDATE_PATH_OUTSIDE_LIBRARY"}
    elif candidate_rel:
        try:
            candidate = (ROOT / candidate_rel).resolve()
            candidate.relative_to(ROOT.resolve())
        except (OSError, ValueError):
            return {"ok": False, "error": "CANDIDATE_PATH_OUTSIDE_LIBRARY"}
    event = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "asset_id": asset_id,
        "candidate_rel": candidate_rel,
        "decision": decision,
        "note": str(note or "")[:1000],
        "source": "gallery_preview_review_queue",
        "effect": "decision_only_no_asset_or_database_changes",
    }
    PREVIEW_REVIEW_DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with PREVIEW_REVIEW_DECISIONS_PATH.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    return {"ok": True, "decision": decision, "asset_id": asset_id,
            "candidate_rel": candidate_rel, "effect": event["effect"]}

def apply_manual_image_edit(
    asset_id: str,
    image_bytes: bytes | None = None,
    source_rel: str = "",
    crop_box: tuple[int, int, int, int] | None = None,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    profile: str = "gallery",
) -> dict:
    """
    Save user's manually selected/cropped/adjusted image with cache-busting filename,
    set manual_user_locked=1 (bot-only lock), clear user_flagged=0, and delete old thumb.
    """
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute(
            "SELECT asset_id, name, track, preview_rel FROM assets WHERE asset_id = ?",
            (asset_id,),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "ASSET_NOT_FOUND"}
        old_rel = row["preview_rel"] or ""

    ts = int(time.time())
    out_name = f"manual_{asset_id[:14]}_{ts}.png"
    out_path = THUMBS_DIR / out_name
    out_rel = f"_Thumbnails/{out_name}"
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        if image_bytes:
            from io import BytesIO
            im = Image.open(BytesIO(image_bytes)).convert("RGB")
        elif source_rel:
            src = Path(source_rel) if Path(source_rel).is_absolute() else (ROOT / source_rel)
            if not src.exists():
                return {"ok": False, "error": "SOURCE_IMAGE_NOT_FOUND"}
            im = Image.open(src).convert("RGB")
        else:
            return {"ok": False, "error": "NO_IMAGE_INPUT"}

        if crop_box and len(crop_box) == 4:
            x1, y1, x2, y2 = [int(v) for v in crop_box]
            if x2 > x1 and y2 > y1:
                im = im.crop((max(0, x1), max(0, y1), min(im.width, x2), min(im.height, y2)))

        if abs(brightness - 1.0) > 0.01:
            im = ImageEnhance.Brightness(im).enhance(brightness)
        if abs(contrast - 1.0) > 0.01:
            im = ImageEnhance.Contrast(im).enhance(contrast)
        if abs(saturation - 1.0) > 0.01:
            im = ImageEnhance.Color(im).enhance(saturation)

        target_size = TARGET_PROFILES.get(profile, TARGET_PROFILES["gallery"])
        fitted = ImageOps.pad(im, target_size, method=Image.Resampling.LANCZOS, color=STUDIO_BG_RGB)
        fitted.save(out_path, format="PNG", optimize=True)
    except Exception as e:
        return {"ok": False, "error": f"IMAGE_PROCESS_ERROR:{e}"}

    if not out_path.exists() or out_path.stat().st_size < 1800:
        return {"ok": False, "error": "SAVED_IMAGE_INVALID"}

    with closing(studio_core.get_db_connection()) as conn:
        conn.execute(
            """
            UPDATE assets
            SET has_preview = 1,
                preview_rel = ?,
                vision_qa_status = 'PASS',
                user_flagged = 0,
                manual_user_locked = 1
            WHERE asset_id = ?
            """,
            (out_rel, asset_id),
        )
        conn.commit()

    deleted_old = delete_superseded_thumb(old_rel, out_rel)
    mem = StudioMemoryStore()
    mem.record_episode(asset_id, row["track"], "MANUAL_USER_EDIT", "manual_editor", "PASS", "locked_by_user")
    mem.save()
    studio_core.record_audit_event(
        "manual_image_edit",
        started_at,
        "OK",
        f"asset={asset_id}, manual_user_locked=1, old_deleted={deleted_old}",
        True,
        {"preview_rel": out_rel},
    )
    return {
        "ok": True,
        "asset_id": asset_id,
        "preview_rel": out_rel,
        "manual_user_locked": 1,
        "deleted_old": deleted_old,
    }


# ---------------------------------------------------------------------------
# Priority 0: Permanent Promo / Ad Image Purge
# ---------------------------------------------------------------------------
def is_safe_deletable_promo_image(p: Path) -> bool:
    """Strictly verify file is an image AND matches promo/ad pattern — NEVER delete 3D/.crdownload."""
    if not p.exists() or not p.is_file():
        return False
    if p.name.lower().endswith(".crdownload") or p.suffix.lower() not in IMAGE_EXTS:
        return False
    return bool(PROMO_AD_PAT.search(p.name))


def purge_promo_ads(memory: StudioMemoryStore | None = None) -> dict:
    """
    P0_CRITICAL: Permanently delete promo/ad images (COUPON*.png, etc.) from disk,
    clear old preview links in knowledge.db, and recover real 2D previews.
    """
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    deleted_files, failed_deletes = [], []
    recovered_2d, needs_render = 0, 0

    with closing(studio_core.get_db_connection()) as conn:
        rows = conn.execute(
            "SELECT asset_id, name, track, path, preview_rel, vision_qa_status, manual_user_locked FROM assets"
        ).fetchall()

        for r in rows:
            if int(r["manual_user_locked"] or 0) == 1:
                continue
            prel = r["preview_rel"] or ""
            if not prel:
                continue
            p = ROOT / prel
            is_explicit_ad = bool(PROMO_AD_PAT.search(prel)) or "PROMO_OR_BANNER" in str(r["vision_qa_status"])
            if not is_explicit_ad:
                continue

            if is_safe_deletable_promo_image(p):
                try:
                    p.unlink()
                    deleted_files.append(str(p))
                except Exception as e:
                    failed_deletes.append({"path": str(p), "error": str(e)})
                    continue

            conn.execute(
                "UPDATE assets SET has_preview = 0, preview_rel = '', vision_qa_status = 'NEEDS_REAL_PREVIEW' WHERE asset_id = ?",
                (r["asset_id"],),
            )

            src_path = Path(r["path"])
            if r["track"] in NON_3D_TRACKS and src_path.exists() and src_path.is_dir():
                cands = [f for f in src_path.rglob("*") if f.is_file() and f.suffix.lower() in IMAGE_EXTS]
                best, _ = select_best_preview(cands, track=r["track"])
                if best is not None:
                    ts = int(time.time())
                    out_thumb = THUMBS_DIR / f"clean_{r['asset_id'][:14]}_{ts}.png"
                    ok, _ = ensure_target_profile(best, profile="gallery", out_path=out_thumb)
                    if ok and out_thumb.exists():
                        rel_thumb = f"_Thumbnails/{out_thumb.name}"
                        conn.execute(
                            "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = 'UNCHECKED' WHERE asset_id = ?",
                            (rel_thumb, r["asset_id"]),
                        )
                        recovered_2d += 1
                        continue
            needs_render += 1
        conn.commit()

    if memory is not None:
        memory.update_procedure_score(
            "ALL", "PROMO_OR_BANNER", "default", {"profile": "gallery"},
            passed=not failed_deletes, fixed_issue=len(failed_deletes) == 0,
        )
        memory.record_episode(
            "purge_ads", "ALL", "PROMO_OR_BANNER", "purge_promo_ads",
            "OK" if not failed_deletes else "PARTIAL",
            f"deleted={len(deleted_files)}, recovered_2d={recovered_2d}, needs_render={needs_render}",
        )
        memory.save()

    studio_core.record_audit_event(
        "purge_promo_ads", started_at, "OK",
        reason=f"deleted={len(deleted_files)}, recovered_2d={recovered_2d}, needs_render={needs_render}",
        changed=len(deleted_files) > 0 or recovered_2d > 0,
        details={"deleted_count": len(deleted_files), "recovered_2d": recovered_2d, "failed_deletes": failed_deletes},
    )
    return {
        "deleted_count": len(deleted_files),
        "recovered_2d": recovered_2d,
        "needs_render": needs_render,
        "failed_deletes": failed_deletes,
    }


# ---------------------------------------------------------------------------
# Priority 1: F3D Rendering + Resilient Ollama VLM + Verification Gate
# ---------------------------------------------------------------------------
def extract_json_payload(raw_text: str) -> dict:
    """Safely parse raw JSON, Markdown ```json ... ``` fences, or embedded JSON objects."""
    txt = (raw_text or "").strip()
    if not txt:
        raise ValueError("Empty VLM response")
    try:
        return json.loads(txt)
    except Exception:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, re.DOTALL | re.I)
    if fence:
        return json.loads(fence.group(1))
    brace = re.search(r"\{.*\}", txt, re.DOTALL)
    if brace:
        return json.loads(brace.group(0))
    raise ValueError(f"No valid JSON object found in: {txt[:120]}")


def find_primary_3d_file(asset_path: Path) -> Path | None:
    if not asset_path.exists():
        return None
    if asset_path.is_file():
        return asset_path if asset_path.suffix.lower() in F3D_SUPPORTED_EXTS else None
    for ext in F3D_SUPPORTED_EXTS:
        hits = sorted(asset_path.rglob(f"*{ext}"), key=lambda x: x.stat().st_size, reverse=True)
        if hits:
            return hits[0]
    return None


def render_with_f3d(
    model_file: Path,
    out_png: Path,
    profile: str = "gallery",
    zoom_factor: float = 0.0,
    azimuth: int = 35,
    elevation: int = 20,
    timeout_sec: int = 35,
) -> tuple[bool, str, float]:
    """Render a 3D model using F3D under gpu.lock and verify output file exists on disk."""
    if not F3D_EXE.exists():
        return False, "F3D_BINARY_MISSING", 0.0
    if not model_file.exists():
        return False, "MISSING_SOURCE_FILE", 0.0

    w, h = TARGET_PROFILES.get(profile, TARGET_PROFILES["gallery"])
    acquired, lock_msg = studio_core.acquire_lock(studio_core.GPU_LOCK, "studio_image_agent_f3d")
    if not acquired:
        return False, f"GPU_LOCK_BUSY:{lock_msg}", 0.0

    t0 = time.perf_counter()
    try:
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(F3D_EXE),
            str(model_file),
            "--no-config",
            "--output", str(out_png),
            "--resolution", f"{w},{h}",
            f"--background-color={STUDIO_BG_HEX}",
            f"--camera-azimuth-angle={azimuth}",
            f"--camera-elevation-angle={elevation}",
            "--verbose", "quiet",
        ]
        if zoom_factor > 0:
            cmd.append(f"--camera-zoom-factor={zoom_factor}")

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        elapsed = round(time.perf_counter() - t0, 3)
        if proc.returncode != 0:
            return False, f"F3D_EXIT_{proc.returncode}", elapsed
        if not out_png.exists() or out_png.stat().st_size < 1800:
            return False, "RENDER_EMPTY_OR_MISSING", elapsed
        return True, "F3D_OK", elapsed
    except subprocess.TimeoutExpired:
        return False, "F3D_TIMEOUT", round(time.perf_counter() - t0, 3)
    except Exception as e:
        return False, f"F3D_ERROR:{e}", round(time.perf_counter() - t0, 3)
    finally:
        studio_core.release_lock(studio_core.GPU_LOCK)


def query_ollama_vision(
    img_path: Path,
    asset_name: str,
    track: str,
    model_name: str = "qwen35-08b-vision:latest",
    endpoint: str = "http://127.0.0.1:11434/api/chat",
    timeout_sec: int = 45,
) -> dict:
    """Call local Ollama vision endpoint with think=false and resilient JSON extraction."""
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    if track in NON_3D_TRACKS:
        prompt = (
            f"You are a game asset QA inspector for track '{track}', asset '{asset_name}'. "
            "Return ONLY JSON with keys: "
            '"verdict" ("PASS" or "REJECT"), '
            '"defect" ("NONE", "PROMO_OR_BANNER", "MISMATCHED_MEDIA", or "BLANK"), '
            'and "reason" (short English phrase).'
        )
    else:
        prompt = (
            f"You are a 3D game asset thumbnail QA inspector. Asset name: '{asset_name}'. "
            "Inspect this thumbnail and return ONLY JSON with keys: "
            '"verdict" ("PASS" or "REJECT"), '
            '"defect" ("NONE", "STILL_WHITE", "BAD_UV_GLARE", "PURPLE_NORMAL", "FRAMING_TOO_SMALL", "PROMO_OR_BANNER", or "MISMATCHED_MEDIA"), '
            'and "reason" (short English phrase). '
            "Reject if solid white/clay, scrambled/glaring UV texture, tiny/distant in frame, promo banner, or mismatched."
        )
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt, "images": [b64]}],
        "stream": False,
        "think": False,
        "format": "json",
        "keep_alive": "10m",
        "options": {"temperature": 0.1, "num_predict": 120, "num_ctx": 2048},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    latency = round(time.perf_counter() - t0, 3)
    parsed = extract_json_payload(raw.get("message", {}).get("content", ""))

    defect = str(parsed.get("defect", "NONE")).upper().strip() or "NONE"
    verdict = str(parsed.get("verdict", "")).upper().strip()
    if verdict not in {"PASS", "REJECT"}:
        verdict = "PASS" if defect == "NONE" else "REJECT"
    if defect != "NONE" and verdict == "PASS":
        verdict = "REJECT"

    return {
        "verdict": verdict,
        "defect": defect,
        "reason": str(parsed.get("reason", ""))[:180],
        "model": model_name,
        "latency_sec": latency,
    }


def suggest_asset_description(asset_id: str, image_rel: str) -> dict:
    """Generate a local-only, evidence-backed description suggestion without changing DB metadata."""
    aid = str(asset_id or "").strip()
    rel = str(image_rel or "").replace("\\", "/").strip()
    rel_path = Path(rel)
    if not aid or not rel or rel.startswith("/") or rel_path.is_absolute() or rel_path.drive or ".." in rel_path.parts:
        return {"ok": False, "error": "INVALID_ASSET_OR_IMAGE_PATH"}
    with closing(studio_core.get_db_connection()) as conn:
        row = conn.execute(
            "SELECT asset_id, name, track, path FROM assets WHERE asset_id = ?", (aid,)
        ).fetchone()
    if not row:
        return {"ok": False, "error": "ASSET_NOT_FOUND"}
    root = ROOT.resolve()
    try:
        source = Path(row["path"]).resolve()
        folder = source if source.is_dir() else source.parent
        image_path = (root / rel).resolve(strict=True)
        image_path.relative_to(root)
        image_path.relative_to(folder)
        if (root / rel).is_symlink() or not image_path.is_file():
            return {"ok": False, "error": "IMAGE_NOT_A_REGULAR_LIBRARY_FILE"}
    except (OSError, ValueError):
        return {"ok": False, "error": "IMAGE_OUTSIDE_ASSET_FOLDER_OR_MISSING"}
    status, reason, width, height = _validate_preview_candidate(
        image_path, row["track"] or "3D_ASSET", rel, root
    )
    if status != "OK":
        return {"ok": False, "error": "IMAGE_NOT_VALID_FOR_DESCRIPTION", "validation": reason}
    try:
        from ai_router import HybridAIRouter
        prompt = (
            "You describe one game-art image for a searchable asset library. Inspect only visible pixels, not filenames. "
            "Return JSON only with keys: description (one factual sentence, <=24 words), "
            "asset_type (character_sprite|environment|prop|texture|ui|icon|other), subject, "
            "style (pixel_art|hand_drawn|low_poly|realistic|stylized|other), "
            "animation_state (idle|walk|run|attack|hurt|death|static|unknown), "
            "visible_details (3-5 distinct observations), confidence (0 to 1). "
            "Do not infer lore, game title, scale, unseen parts, or file properties. Avoid repeated generic words."
        )
        result = HybridAIRouter().route_and_call(
            task="vision_ocr", prompt=prompt, images=[image_path],
            json_mode=True, force_route="local", use_cache=False, timeout_sec=120,
        )
        if not result.get("ok") or result.get("route_used") != "local" or result.get("provider") != "ollama":
            return {
                "ok": False, "error": result.get("error", "LOCAL_VISION_UNAVAILABLE"),
                "route_reason": result.get("route_reason", ""), "model": result.get("model", ""),
            }
        suggestion = result.get("parsed_json")
        if not isinstance(suggestion, dict) or not str(suggestion.get("description") or "").strip():
            return {"ok": False, "error": "LOCAL_VISION_RETURNED_NO_STRUCTURED_DESCRIPTION", "model": result.get("model", "")}
        details = suggestion.get("visible_details")
        if not isinstance(details, list):
            suggestion["visible_details"] = []
        suggestion["visible_details"] = [str(x)[:120] for x in suggestion["visible_details"][:5]]
        try:
            confidence = float(suggestion.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0.0
        suggestion["confidence"] = max(0.0, min(1.0, confidence))
        return {
            "ok": True, "asset_id": aid, "image_rel": rel,
            "asset_name": row["name"], "track": row["track"],
            "image_dimensions": {"width": width, "height": height},
            "suggestion": suggestion, "suggestion_state": "suggested_not_verified",
            "evidence_modality": "actual_image_pixels", "provider": "ollama",
            "model": result.get("model", ""), "latency_sec": result.get("latency_sec"),
            "persisted": False,
        }
    except Exception as exc:
        return {"ok": False, "error": f"LOCAL_DESCRIPTION_FAILED:{exc}"}


def get_clip_visual_neighbors(img_path: Path, limit: int = 5) -> list[dict]:
    """Query FileOrganizer's CLIP index (2,417+ embeddings) for visual matches."""
    try:
        from integrations.fileorganizer_tools import run_clip_index
        res = run_clip_index(query_image=img_path, limit=limit)
        return res.get("items", []) if res.get("ok") else []
    except Exception:
        return []


def clip_defect_precheck(img_path: Path, conn=None) -> tuple[bool, str]:
    """Fast CLIP-backed check against known REJECT:* thumbnails in clip_visual_index.db."""
    clip_db = PIPE / "clip_visual_index.db"
    if not clip_db.exists():
        return False, "NO_CLIP_DB"
    # Check if this exact thumbnail path or a near-identical sibling in clip_files is already marked REJECT
    neighbors = get_clip_visual_neighbors(img_path, limit=3)
    if not neighbors:
        return False, "NO_MATCH"
    top = neighbors[0]
    sim = float(top.get("similarity") or top.get("score") or 0.0)
    if sim < 0.94:
        return False, "BELOW_THRESHOLD"
    match_path = str(top.get("path") or "")
    try:
        rel = str(Path(match_path).relative_to(ROOT)).replace("\\", "/")
    except Exception:
        return False, "OUTSIDE_ROOT"
    close_conn = False
    if conn is None:
        conn = studio_core.get_db_connection()
        close_conn = True
    try:
        row = conn.execute("SELECT vision_qa_status FROM assets WHERE preview_rel = ? LIMIT 1", (rel,)).fetchone()
        if row and str(row["vision_qa_status"] or "").startswith("REJECT:"):
            return True, str(row["vision_qa_status"])
    finally:
        if close_conn:
            conn.close()
    return False, "CLEAN_NEIGHBORS"


def rescue_from_sibling_pack(conn, uid: str, name: str, track: str, path_str: str) -> Path | None:
    """Cross-Pack Preview Rescue: borrow a verified PASS preview from a sibling asset in the same pack/sub_cat."""
    p = Path(path_str)
    parent_name = p.parent.name if p.parent else ""
    stem_token = re.split(r"[\s_\-.]+", name.strip())[0] if name else ""
    row = conn.execute(
        """
        SELECT preview_rel FROM assets
        WHERE asset_id != ?
          AND track = ?
          AND vision_qa_status = 'PASS'
          AND preview_rel IS NOT NULL AND preview_rel != ''
          AND (path LIKE ? OR (length(?) >= 4 AND name LIKE ?))
        LIMIT 1
        """,
        (uid, track, f"%{parent_name}%" if parent_name else "%__NONE__%", stem_token, f"%{stem_token}%"),
    ).fetchone()
    if not row:
        return None
    cand = ROOT / row["preview_rel"]
    return cand if cand.exists() and cand.is_file() else None


def verify_before_completion(
    uid: str,
    name: str,
    track: str,
    img_path: Path,
    rel_str: str,
    profile: str = "gallery",
) -> tuple[bool, dict]:
    """Mandatory verification-before-completion gate before marking any preview PASS."""
    if not img_path.exists() or img_path.stat().st_size < 1800:
        return False, {"verdict": "REJECT", "defect": "NO_PREVIEW_AT_ALL", "root_cause": "file_missing_or_tiny"}

    expected_size = TARGET_PROFILES.get(profile, TARGET_PROFILES["gallery"])
    try:
        with Image.open(img_path) as im:
            if im.size != expected_size:
                ok_pad, pad_msg = ensure_target_profile(img_path, profile=profile)
                if not ok_pad:
                    return False, {"verdict": "REJECT", "defect": "SIZE_MISMATCH", "root_cause": pad_msg}
    except Exception as e:
        return False, {"verdict": "REJECT", "defect": "CORRUPT_ASSET", "root_cause": str(e)}

    pre_status, pre_defect = fast_precheck(img_path, track=track, rel_str=rel_str)
    if pre_status != "OK":
        return False, {"verdict": "REJECT", "defect": pre_defect, "root_cause": f"pil_precheck:{pre_defect}"}

    if get_free_ram_gb() < MIN_FREE_RAM_GB:
        return False, {"verdict": "SKIPPED", "defect": "RESOURCE_PRESSURE", "root_cause": "low_free_ram"}

    try:
        res = query_ollama_vision(img_path, name, track, model_name="qwen35-08b-vision:latest", timeout_sec=45)
        if res.get("verdict") == "REJECT" and res.get("defect") in {"BAD_UV_GLARE", "PURPLE_NORMAL", "MISMATCHED_MEDIA"}:
            try:
                res2 = query_ollama_vision(img_path, name, track, model_name="qwen3vl-8b-vision:latest", timeout_sec=60)
                if res2.get("verdict") == "PASS":
                    res = res2
                    res["escalated_rescue"] = True
            except Exception:
                pass
        res["root_cause"] = "verified_pass" if res["verdict"] == "PASS" else f"vlm_rejected:{res['defect']}"
        return res["verdict"] == "PASS", res
    except Exception as e1:
        try:
            res = query_ollama_vision(img_path, name, track, model_name="gemma4-e4b-vision:latest", timeout_sec=90)
            res["fallback_used"] = True
            res["root_cause"] = "verified_pass_fallback" if res["verdict"] == "PASS" else f"vlm_fallback_rejected:{res['defect']}"
            return res["verdict"] == "PASS", res
        except Exception as e2:
            return False, {"verdict": "NEEDS_REVIEW", "defect": "MODEL_FAILURE", "root_cause": f"{e1} | {e2}"}


def f3d_reprocess_batch(limit: int = 15, profile: str = "gallery") -> dict:
    """
    Process priority queue:
      1) P0_FLAGGED_USER: user_flagged = 1 (skipping manual_user_locked = 1)
      2) P1_HIGH (DB): vision_qa_status = 'NEEDS_REAL_PREVIEW' AND track NOT IN NON_3D_TRACKS
      3) P1_HIGH (Queue): gate2_reprocess_queue.json items (skipping manual_user_locked = 1)
    Uses active reinforcement memory (CONFIRMED_FAST_TRACK first, score DESC),
    cache-busting filenames, and deletes superseded thumbnails on verified PASS.
    """
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    memory = StudioMemoryStore()
    ok_pre, pre_info = preflight_check(require_f3d=True)
    if not ok_pre:
        studio_core.record_audit_event("f3d_reprocess_batch", started_at, "SKIPPED", str(pre_info), False, pre_info)
        return {"status": "SKIPPED", "preflight": pre_info}

    queue = json.loads(REPROCESS_QUEUE_PATH.read_text(encoding="utf-8")) if REPROCESS_QUEUE_PATH.exists() else {}
    candidates: list[tuple[dict, dict, str]] = []
    seen_ids: set[str] = set()

    with closing(studio_core.get_db_connection()) as conn:
        # 1) P0_FLAGGED_USER first
        flagged_rows = conn.execute(
            "SELECT asset_id, name, track, path, preview_rel, vision_qa_status FROM assets "
            "WHERE user_flagged = 1 AND manual_user_locked = 0 "
            "AND COALESCE(vision_qa_status, '') NOT LIKE '%FAILED_AFTER_RETRY%' LIMIT ?",
            (limit,),
        ).fetchall()
        for r in flagged_rows:
            uid = r["asset_id"]
            seen_ids.add(uid)
            qitem = queue.get(uid, {"uid": uid, "defect": "USER_FLAGGED", "retries": 0})
            candidates.append((dict(r), qitem, "P0_FLAGGED_USER"))

        # 2) Bridge NEEDS_REAL_PREVIEW from DB
        if len(candidates) < limit:
            needs_rows = conn.execute(
                "SELECT asset_id, name, track, path, preview_rel, vision_qa_status FROM assets "
                "WHERE vision_qa_status = 'NEEDS_REAL_PREVIEW' AND manual_user_locked = 0 "
                "AND track NOT IN ('PBR_TEXTURE', 'ANIMATION', 'AUDIO', '2D_ASSET') LIMIT ?",
                (limit - len(candidates),),
            ).fetchall()
            for r in needs_rows:
                uid = r["asset_id"]
                if uid in seen_ids:
                    continue
                seen_ids.add(uid)
                qitem = queue.get(uid, {"uid": uid, "defect": "NEEDS_REAL_PREVIEW", "retries": 0})
                candidates.append((dict(r), qitem, "P1_NEEDS_REAL_PREVIEW"))

        # 3) Remaining items from gate2_reprocess_queue.json (respecting manual_user_locked)
        if len(candidates) < limit:
            for uid, item in queue.items():
                if uid in seen_ids or int(item.get("retries", 0)) >= MAX_RETRIES:
                    continue
                row = conn.execute(
                    "SELECT asset_id, name, track, path, preview_rel, vision_qa_status, manual_user_locked "
                    "FROM assets WHERE asset_id = ?",
                    (uid,),
                ).fetchone()
                if row and int(row["manual_user_locked"] or 0) == 0:
                    seen_ids.add(uid)
                    candidates.append((dict(row), item, "P1_REPROCESS_QUEUE"))
                if len(candidates) >= limit:
                    break

        stats = {
            "processed": 0,
            "flagged_user_processed": 0,
            "verified_pass": 0,
            "failed_after_retry": 0,
            "unsupported_or_missing": 0,
        }
        results = []

        for row, qitem, priority_tier in candidates:
            uid = row["asset_id"]
            old_rel = row["preview_rel"] or ""
            defect_in = qitem.get("defect", "GENERAL")
            root_cause_hint = "camera_distance" if defect_in == "FRAMING_TOO_SMALL" else "default"

            # Active retrieval from reinforcement memory (CONFIRMED_FAST_TRACK first, score DESC)
            mem_ctx = memory.retrieve(track=row["track"], defect=defect_in, root_cause=root_cause_hint)
            best_proc = mem_ctx["procedural"][0] if mem_ctx["procedural"] else None
            action_params = dict(best_proc.get("action_params", {})) if best_proc else {"profile": profile}
            zoom = float(action_params.get("zoom_factor", 1.6 if defect_in == "FRAMING_TOO_SMALL" else 0.0))
            az = int(action_params.get("azimuth", 35))
            el = int(action_params.get("elevation", 20))

            if priority_tier == "P0_FLAGGED_USER":
                stats["flagged_user_processed"] += 1

            src_model = find_primary_3d_file(Path(row["path"]))
            if src_model is None:
                asset_p = Path(row["path"])
                # Smart Fallback 1: 2D / PBR / Audio / Multi-image folder -> select_best_preview + auto_trim
                cand_imgs = [
                    p for p in (asset_p.rglob("*") if asset_p.is_dir() else [asset_p])
                    if p.is_file() and p.suffix.lower() in IMAGE_EXTS
                ][:40]
                best_img, _ = select_best_preview(cand_imgs, track=row["track"])
                if best_img is not None:
                    ts = int(time.time())
                    out_png = THUMBS_DIR / f"curated_{uid[:14]}_{ts}.png"
                    rel_str = f"_Thumbnails/{out_png.name}"
                    try:
                        from studio_vision_curator import auto_trim_preview
                        auto_trim_preview(best_img, out_png)
                    except Exception:
                        ensure_target_profile(best_img, profile=profile, out_path=out_png)
                    verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
                    if verified:
                        conn.execute(
                            "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = 'PASS', user_flagged = 0 WHERE asset_id = ?",
                            (rel_str, uid),
                        )
                        delete_superseded_thumb(old_rel, rel_str)
                        stats["verified_pass"] += 1
                        results.append({"uid": uid, "tier": priority_tier, "status": "PASS_2D_FALLBACK", "prev": rel_str})
                        continue

                # Smart Fallback 2: Cross-Pack Sibling Rescue from verified PASS assets in knowledge.db
                sibling_img = rescue_from_sibling_pack(conn, uid, row["name"], row["track"], row["path"])
                if sibling_img is not None:
                    ts = int(time.time())
                    out_png = THUMBS_DIR / f"sibling_{uid[:14]}_{ts}.png"
                    rel_str = f"_Thumbnails/{out_png.name}"
                    ensure_target_profile(sibling_img, profile=profile, out_path=out_png)
                    verified, _ = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
                    if verified:
                        conn.execute(
                            "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = 'PASS', user_flagged = 0 WHERE asset_id = ?",
                            (rel_str, uid),
                        )
                        delete_superseded_thumb(old_rel, rel_str)
                        stats["verified_pass"] += 1
                        results.append({"uid": uid, "tier": priority_tier, "status": "PASS_SIBLING_RESCUE", "prev": rel_str})
                        continue

                # Smart Fallback 3: .blend asset -> tag NEEDS_BLENDER_RENDER instead of UNSUPPORTED_FORMAT
                has_blend = (asset_p.suffix.lower() == ".blend") or (asset_p.is_dir() and any(asset_p.rglob("*.blend")))
                qa_tag = "NEEDS_BLENDER_RENDER" if has_blend else "REJECT:UNSUPPORTED_FORMAT:FAILED_AFTER_RETRY"
                conn.execute("UPDATE assets SET vision_qa_status = ? WHERE asset_id = ?", (qa_tag, uid))
                qitem["retries"] = int(qitem.get("retries", 0)) + 1
                qitem["status"] = qa_tag
                stats["unsupported_or_missing"] += 1
                memory.record_episode(uid, row["track"], defect_in, "f3d_lookup", "FAILED", qa_tag)
                continue

            retry_num = int(qitem.get("retries", 0)) + 1
            ts = int(time.time())
            out_png = THUMBS_DIR / f"f3d_{uid[:14]}_r{retry_num}_{ts}.png"
            rel_str = f"_Thumbnails/{out_png.name}"

            rendered_ok, render_msg, r_sec = render_with_f3d(
                src_model, out_png, profile=profile, zoom_factor=zoom, azimuth=az, elevation=el
            )
            stats["processed"] += 1

            if not rendered_ok:
                qitem["retries"] = retry_num
                qitem["status"] = "FAILED_AFTER_RETRY"
                conn.execute(
                    "UPDATE assets SET vision_qa_status = ? WHERE asset_id = ?",
                    (f"REJECT:{render_msg}:FAILED_AFTER_RETRY", uid),
                )
                stats["failed_after_retry"] += 1
                memory.update_procedure_score(
                    row["track"], defect_in, root_cause_hint, action_params, passed=False, fixed_issue=False
                )
                memory.record_episode(uid, row["track"], defect_in, "f3d_render", "FAILED", render_msg)
                results.append({"uid": uid, "tier": priority_tier, "status": "FAILED", "reason": render_msg, "render_sec": r_sec})
                continue

            verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
            qitem["retries"] = retry_num
            fixed_issue = verified and (vres.get("defect", "NONE") == "NONE")

            memory.update_procedure_score(
                row["track"], defect_in, root_cause_hint, action_params, passed=verified, fixed_issue=fixed_issue
            )

            if verified:
                qitem["status"] = "VERIFIED_PASS"
                conn.execute(
                    "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = 'PASS', user_flagged = 0 "
                    "WHERE asset_id = ?",
                    (rel_str, uid),
                )
                delete_superseded_thumb(old_rel, rel_str)
                stats["verified_pass"] += 1
                memory.record_episode(uid, row["track"], defect_in, "f3d_render+vlm", "PASS", "verified_pass")
                results.append({"uid": uid, "tier": priority_tier, "status": "PASS", "render_sec": r_sec, "prev": rel_str})
            else:
                defect_out = vres.get("defect", "UNKNOWN")
                qitem["status"] = "FAILED_AFTER_RETRY"
                conn.execute(
                    "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = ? WHERE asset_id = ?",
                    (rel_str, f"REJECT:{defect_out}:FAILED_AFTER_RETRY", uid),
                )
                delete_superseded_thumb(old_rel, rel_str)
                stats["failed_after_retry"] += 1
                memory.record_episode(uid, row["track"], defect_out, "f3d_render+vlm", "FAILED_AFTER_RETRY", vres.get("root_cause", ""))
                results.append({"uid": uid, "tier": priority_tier, "status": "FAILED_AFTER_RETRY", "defect": defect_out, "render_sec": r_sec})

            queue[uid] = qitem

        conn.commit()

    REPROCESS_QUEUE_PATH.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
    memory.save()

    studio_core.record_audit_event(
        "f3d_reprocess_batch",
        started_at,
        "OK",
        reason=f"processed={stats['processed']}, flagged={stats['flagged_user_processed']}, verified_pass={stats['verified_pass']}, failed={stats['failed_after_retry']}",
        changed=stats["verified_pass"] > 0,
        details=stats,
    )
    return {"preflight": pre_info, "stats": stats, "results": results}


def audit_unchecked_slice(limit: int = 15) -> dict:
    """Local Ollama replacement for run_nvidia_vision_qa_slice, respecting manual_user_locked and user_flagged."""
    started_at = time.strftime("%Y-%m-%d %H:%M:%S")
    ok_pre, pre_info = preflight_check(require_f3d=False)
    if not ok_pre:
        studio_core.record_audit_event("local_vision_qa_slice", started_at, "SKIPPED", str(pre_info), False, pre_info)
        return {"checked": 0, "rejected": 0, "skipped_reason": pre_info}

    checked, rejected = 0, 0
    with closing(studio_core.get_db_connection()) as conn:
        rows = conn.execute(
            """
            SELECT asset_id, name, track, path, preview_rel, user_flagged
            FROM assets
            WHERE manual_user_locked = 0
              AND (user_flagged = 1 OR (track IN ('3D_CHARACTER', '3D_ASSET') AND vision_qa_status = 'UNCHECKED'))
            ORDER BY user_flagged DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        for r in rows:
            img_p = ROOT / r["preview_rel"] if r["preview_rel"] else Path("")
            verified, vres = verify_before_completion(r["asset_id"], r["name"], r["track"], img_p, r["preview_rel"] or "")
            if vres.get("verdict") == "SKIPPED":
                break
            qa_status = "PASS" if verified else f"REJECT:{vres.get('defect', 'UNKNOWN')}"
            conn.execute("UPDATE assets SET vision_qa_status = ? WHERE asset_id = ?", (qa_status, r["asset_id"]))
            checked += 1
            if not verified:
                rejected += 1
        conn.commit()

    studio_core.record_audit_event(
        "local_vision_qa_slice",
        started_at,
        "OK" if checked > 0 else "SKIPPED",
        reason=f"checked={checked}, rejected={rejected}",
        changed=checked > 0,
    )
    return {"checked": checked, "rejected": rejected}


def auto_repair_previews(limit: int = 0, profile: str = "gallery", watch: bool = False, watch_interval: int = 60) -> dict:
    """Continuous auto-repair: scan assets for bad/missing/wrong previews, regenerate, verify, update DB."""
    import time as _time

    def _repair_pass() -> dict:
        started_at = _time.strftime("%Y-%m-%d %H:%M:%S")
        ok_pre, pre_info = preflight_check(require_f3d=True)
        if not ok_pre:
            studio_core.record_audit_event("auto_repair_previews", started_at, "SKIPPED", str(pre_info), False, pre_info)
            return {"status": "SKIPPED", "preflight": pre_info}

        memory = StudioMemoryStore()
        queue = json.loads(REPROCESS_QUEUE_PATH.read_text(encoding="utf-8")) if REPROCESS_QUEUE_PATH.exists() else {}
        stats = {"total_candidates": 0, "processed": 0, "flagged_user_processed": 0, "verified_pass": 0, "failed_after_retry": 0, "unsupported_or_missing": 0}
        results = []

        with closing(studio_core.get_db_connection()) as conn:
            candidates = []
            seen_ids = set()

            # P0_FLAGGED_USER
            flagged_rows = conn.execute(
                "SELECT asset_id, name, track, path, preview_rel, vision_qa_status, user_flagged FROM assets "
                "WHERE manual_user_locked = 0 AND user_flagged = 1 "
                "AND COALESCE(vision_qa_status, '') NOT LIKE '%FAILED_AFTER_RETRY%'",
            ).fetchall()
            for r in flagged_rows:
                uid = r["asset_id"]
                if uid in seen_ids: continue
                seen_ids.add(uid)
                qitem = queue.get(uid, {"uid": uid, "defect": "USER_FLAGGED", "retries": 0})
                candidates.append((dict(r), qitem, "P0_FLAGGED_USER"))

            # P1: NEEDS_REAL_PREVIEW
            needs_rows = conn.execute(
                "SELECT asset_id, name, track, path, preview_rel, vision_qa_status, user_flagged FROM assets "
                "WHERE manual_user_locked = 0 AND vision_qa_status = 'NEEDS_REAL_PREVIEW' "
                "AND track NOT IN ('PBR_TEXTURE', 'ANIMATION', 'AUDIO', '2D_ASSET')",
            ).fetchall()
            for r in needs_rows:
                uid = r["asset_id"]
                if uid in seen_ids: continue
                seen_ids.add(uid)
                qitem = queue.get(uid, {"uid": uid, "defect": "NEEDS_REAL_PREVIEW", "retries": 0})
                candidates.append((dict(r), qitem, "P1_NEEDS_REAL_PREVIEW"))

            # P1: missing preview
            missing_rows = conn.execute(
                "SELECT asset_id, name, track, path, preview_rel, vision_qa_status, user_flagged FROM assets "
                "WHERE manual_user_locked = 0 AND (has_preview = 0 OR preview_rel IS NULL OR preview_rel = '')",
            ).fetchall()
            for r in missing_rows:
                uid = r["asset_id"]
                if uid in seen_ids: continue
                seen_ids.add(uid)
                qitem = queue.get(uid, {"uid": uid, "defect": "MISSING_PREVIEW", "retries": 0})
                candidates.append((dict(r), qitem, "P1_MISSING_PREVIEW"))

            if limit and limit > 0:
                candidates = candidates[:limit]
            stats["total_candidates"] = len(candidates)

            for row, qitem, priority_tier in candidates:
                uid = row["asset_id"]
                old_rel = row["preview_rel"] or ""
                defect_in = qitem.get("defect", "GENERAL")
                root_cause_hint = "camera_distance" if defect_in == "FRAMING_TOO_SMALL" else "default"

                mem_ctx = memory.retrieve(track=row["track"], defect=defect_in, root_cause=root_cause_hint)
                best_proc = mem_ctx["procedural"][0] if mem_ctx["procedural"] else None
                action_params = dict(best_proc.get("action_params", {})) if best_proc else {"profile": profile}
                zoom = float(action_params.get("zoom_factor", 1.6 if defect_in == "FRAMING_TOO_SMALL" else 0.0))
                az = int(action_params.get("azimuth", 35))
                el = int(action_params.get("elevation", 20))

                if priority_tier == "P0_FLAGGED_USER":
                    stats["flagged_user_processed"] += 1

                verified = False
                vres = {}
                rel_str = ""

                src_model = find_primary_3d_file(Path(row["path"]))
                if src_model is not None:
                    retry_num = int(qitem.get("retries", 0)) + 1
                    ts = int(_time.time())
                    out_png = THUMBS_DIR / f"f3d_auto_{uid[:14]}_r{retry_num}_{ts}.png"
                    rel_str = f"_Thumbnails/{out_png.name}"
                    rendered_ok, render_msg, r_sec = render_with_f3d(
                        src_model, out_png, profile=profile, zoom_factor=zoom, azimuth=az, elevation=el
                    )
                    stats["processed"] += 1
                    if not rendered_ok:
                        qitem["retries"] = retry_num
                        qitem["status"] = "FAILED_AFTER_RETRY"
                        conn.execute(
                            "UPDATE assets SET vision_qa_status = ? WHERE asset_id = ?",
                            (f"REJECT:{render_msg}:FAILED_AFTER_RETRY", uid),
                        )
                        stats["failed_after_retry"] += 1
                        memory.update_procedure_score(row["track"], defect_in, root_cause_hint, action_params, passed=False, fixed_issue=False)
                        memory.record_episode(uid, row["track"], defect_in, "f3d_render", "FAILED", render_msg)
                        results.append({"uid": uid, "tier": priority_tier, "status": "FAILED", "reason": render_msg, "render_sec": r_sec})
                        queue[uid] = qitem
                        continue
                    verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
                    qitem["retries"] = retry_num
                    fixed_issue = verified and (vres.get("defect", "NONE") == "NONE")
                    memory.update_procedure_score(row["track"], defect_in, root_cause_hint, action_params, passed=verified, fixed_issue=fixed_issue)
                else:
                    asset_p = Path(row["path"])
                    cand_imgs = [
                        p for p in (asset_p.rglob("*") if asset_p.is_dir() else [asset_p])
                        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
                    ][:40]
                    best_img, _ = select_best_preview(cand_imgs, track=row["track"])
                    if best_img is not None:
                        ts = int(_time.time())
                        out_png = THUMBS_DIR / f"curated_auto_{uid[:14]}_{ts}.png"
                        rel_str = f"_Thumbnails/{out_png.name}"
                        try:
                            from studio_vision_curator import auto_trim_preview
                            auto_trim_preview(best_img, out_png)
                        except Exception:
                            ensure_target_profile(best_img, profile=profile, out_path=out_png)
                        verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
                        if not verified:
                            sibling_img = rescue_from_sibling_pack(conn, uid, row["name"], row["track"], row["path"])
                            if sibling_img is not None:
                                ts = int(_time.time())
                                out_png = THUMBS_DIR / f"sibling_auto_{uid[:14]}_{ts}.png"
                                rel_str = f"_Thumbnails/{out_png.name}"
                                ensure_target_profile(sibling_img, profile=profile, out_path=out_png)
                                verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)
                    else:
                        sibling_img = rescue_from_sibling_pack(conn, uid, row["name"], row["track"], row["path"])
                        if sibling_img is not None:
                            ts = int(_time.time())
                            out_png = THUMBS_DIR / f"sibling_auto_{uid[:14]}_{ts}.png"
                            rel_str = f"_Thumbnails/{out_png.name}"
                            ensure_target_profile(sibling_img, profile=profile, out_path=out_png)
                            verified, vres = verify_before_completion(uid, row["name"], row["track"], out_png, rel_str, profile=profile)

                    if not verified and rel_str == "":
                        has_blend = (asset_p.suffix.lower() == ".blend") or (asset_p.is_dir() and any(asset_p.rglob("*.blend")))
                        qa_tag = "NEEDS_BLENDER_RENDER" if has_blend else "REJECT:UNSUPPORTED_FORMAT:FAILED_AFTER_RETRY"
                        conn.execute("UPDATE assets SET vision_qa_status = ? WHERE asset_id = ?", (qa_tag, uid))
                        qitem["retries"] = int(qitem.get("retries", 0)) + 1
                        qitem["status"] = qa_tag
                        stats["unsupported_or_missing"] += 1
                        memory.record_episode(uid, row["track"], defect_in, "f3d_lookup", "FAILED", qa_tag)
                        results.append({"uid": uid, "tier": priority_tier, "status": "UNSUPPORTED", "tag": qa_tag})
                        queue[uid] = qitem
                        continue

                if verified:
                    conn.execute(
                        "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = 'PASS', user_flagged = 0 WHERE asset_id = ?",
                        (rel_str, uid),
                    )
                    delete_superseded_thumb(old_rel, rel_str)
                    stats["verified_pass"] += 1
                    memory.record_episode(uid, row["track"], defect_in, "auto_repair+vlm", "PASS", "verified_pass")
                    results.append({"uid": uid, "tier": priority_tier, "status": "PASS", "prev": rel_str})
                else:
                    defect_out = vres.get("defect", "UNKNOWN")
                    qitem["status"] = "FAILED_AFTER_RETRY"
                    conn.execute(
                        "UPDATE assets SET has_preview = 1, preview_rel = ?, vision_qa_status = ? WHERE asset_id = ?",
                        (rel_str, f"REJECT:{defect_out}:FAILED_AFTER_RETRY", uid),
                    )
                    delete_superseded_thumb(old_rel, rel_str)
                    stats["failed_after_retry"] += 1
                    memory.record_episode(uid, row["track"], defect_out, "auto_repair+vlm", "FAILED_AFTER_RETRY", vres.get("root_cause", ""))
                    results.append({"uid": uid, "tier": priority_tier, "status": "FAILED_AFTER_RETRY", "defect": defect_out})

                queue[uid] = qitem

            conn.commit()

        REPROCESS_QUEUE_PATH.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
        memory.save()

        studio_core.record_audit_event(
            "auto_repair_previews",
            started_at,
            "OK",
            reason=f"processed={stats['processed']}, verified_pass={stats['verified_pass']}, failed={stats['failed_after_retry']}, unsupported={stats['unsupported_or_missing']}",
            changed=stats["verified_pass"] > 0,
            details=stats,
        )
        return {"preflight": pre_info, "stats": stats, "results": results}

    if not watch:
        return _repair_pass()

    while True:
        try:
            _repair_pass()
        except KeyboardInterrupt:
            break
        _time.sleep(watch_interval)
    return {"status": "WATCH_STOPPED", "stats": stats}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Studio Image Agent (Reinforcement Memory + F3D + Manual Lock)")
    ap.add_argument("--purge-ads", action="store_true", help="P0: Permanently delete promo/ad images and clear DB links")
    ap.add_argument("--f3d-reprocess", action="store_true", help="P0 Flagged + P1 F3D render & verification batch")
    ap.add_argument("--audit-slice", type=int, default=0, help="Audit N unchecked/flagged 3D assets")
    ap.add_argument("--auto-repair", action="store_true", help="Run continuous auto-repair previews pass")
    ap.add_argument("--watch", action="store_true", help="Watch mode: loop auto-repair every N seconds")
    ap.add_argument("--watch-interval", type=int, default=60, help="Watch loop interval seconds (default 60)")
    ap.add_argument("--limit", type=int, default=15, help="Batch limit")
    ap.add_argument("--profile", type=str, default="gallery", choices=list(TARGET_PROFILES.keys()), help="Target size profile")
    args = ap.parse_args()

    if args.purge_ads:
        print(json.dumps(purge_promo_ads(StudioMemoryStore()), indent=2, ensure_ascii=False))
    elif args.f3d_reprocess:
        print(json.dumps(f3d_reprocess_batch(limit=args.limit, profile=args.profile), indent=2, ensure_ascii=False))
    elif args.audit_slice > 0:
        print(json.dumps(audit_unchecked_slice(limit=args.audit_slice), indent=2, ensure_ascii=False))
    elif args.auto_repair:
        print(json.dumps(auto_repair_previews(limit=args.limit, profile=args.profile, watch=args.watch, watch_interval=args.watch_interval), indent=2, ensure_ascii=False))
    else:
        ok, info = preflight_check(require_f3d=True)
        print(json.dumps({"preflight_ok": ok, "info": info, "blueprint_loaded": BLUEPRINT_PATH.exists()}, indent=2, ensure_ascii=False))
