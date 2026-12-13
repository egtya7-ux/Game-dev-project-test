"""
Studio Gallery Local API & Static Server (127.0.0.1:8765)
=========================================================
verification-before-completion
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE

Serves G:\\Games-dev\\Assets (including GALLERY.html) and provides local JSON endpoints for:
  - POST /api/flag            : Persist 🚩 user_flagged state in knowledge.db
  - GET  /api/browse?asset_id : Browse an asset's disk folder & available images
  - POST /api/save-manual-edit: Save cropped/adjusted/selected image with manual_user_locked=1
  - POST /api/reset-lock      : Explicitly unlock manual_user_locked=0
"""

import base64
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PIPE = Path(r"G:\Games-dev\Assets\_Pipeline")
ROOT = PIPE.parent
AUTONOMOUS_ROOT = ROOT.parent / "AutonomousPipeline"
for _p in (str(PIPE), str(AUTONOMOUS_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import studio_core
import studio_image_agent as agent
import studio_learnings as learnings
import unified_search as usearch
from integrations import fileorganizer_tools as ft
from tools.gpu_guard import GpuBusyError, GpuUnhealthyError, INHERIT_ENV, gpu_job
from tools.asset_dependency_mapper import analyze_asset_dependencies
from tools.asset_unity_dependency_audit import audit_unity_guids
from tools.asset_format_health import scan_3d_assets
from tools.description_provenance import record_suggestion, list_suggestions, review_suggestion
from tools.asset_relation_review import relation_candidates, list_reviews as list_relation_reviews, review_relation

TAGS_FILE = PIPE / "studio_tags.json"


def _load_tags() -> dict[str, list[str]]:
    if TAGS_FILE.exists():
        try:
            return json.loads(TAGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_tags(data: dict[str, list[str]]) -> None:
    TAGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class StudioGalleryHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        if self.path.split("?", 1)[0].lower().endswith(".html"):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        super().end_headers()

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/preview-review-queue":
            qs = parse_qs(parsed.query)
            try:
                result = agent.list_preview_review_queue(
                    limit=int((qs.get("limit") or [40])[0]),
                    scan_limit=int((qs.get("scan_limit") or [120])[0]),
                    image_check_limit=int((qs.get("image_check_limit") or [32])[0]),
                    audit_limit=int((qs.get("audit_limit") or [160])[0]),
                    audit_offset=int((qs.get("audit_offset") or [0])[0]),
                )
                self._send_json(200 if result.get("ok") else 400, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/browse":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0]
            try:
                scan_limit = int((qs.get("scan_limit") or [160])[0])
                image_check_limit = int((qs.get("image_check_limit") or [48])[0])
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "INVALID_SCAN_LIMIT"})
                return
            res = agent.browse_asset_folder(asset_id, scan_limit=scan_limit, image_check_limit=image_check_limit)
            if res.get("ok"):
                from tools.studio_contracts import build_asset_context
                res["asset_context"] = build_asset_context(
                    asset_id, name=res.get("name", ""), source_page="asset_library",
                    operation="browse_and_preview", dry_run=True,
                    correlation_id=(qs.get("correlation_id") or [None])[0],
                )
            self._send_json(200 if res.get("ok") else 404, res)
            return
        if parsed.path == "/api/description-suggestions":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            try:
                result = list_suggestions(asset_id=asset_id, limit=100)
                self._send_json(200, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/asset-dependency-reviews":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            try:
                self._send_json(200, list_relation_reviews(asset_id=asset_id, limit=500))
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/unity-guid-audit":
            qs = parse_qs(parsed.query)
            try:
                limit = max(100, min(int((qs.get("max_files") or [10000])[0]), 50000))
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "INVALID_SCAN_LIMIT"})
                return
            try:
                result = audit_unity_guids(ROOT, max_files=limit)
                qs_asset = (qs.get("asset_id") or [""])[0].strip()
                if qs_asset:
                    with studio_core.get_db_connection() as conn:
                        asset_row = conn.execute("SELECT asset_id, path FROM assets WHERE asset_id = ?", (qs_asset,)).fetchone()
                    if not asset_row:
                        self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                        return
                    asset_root = Path(asset_row["path"]).resolve(strict=True)
                    if asset_root.is_file(): asset_root = asset_root.parent
                    try:
                        rel_root = asset_root.relative_to(ROOT.resolve(strict=True)).as_posix().rstrip("/")
                    except ValueError:
                        self._send_json(400, {"ok": False, "error": "ASSET_PATH_OUTSIDE_LIBRARY"})
                        return
                    def within_asset(path): return path == rel_root or path.startswith(rel_root + "/")
                    result["asset_id"] = qs_asset
                    result["resolved_edges"] = [edge for edge in result.get("resolved_edges", []) if within_asset(edge["source_path"]) or within_asset(edge["target_asset_path"])]
                    result["unresolved"] = [item for item in result.get("unresolved", []) if any(within_asset(ref["source_path"]) for ref in item.get("references", []))]
                    result["collisions"] = [item for item in result.get("collisions", []) if any(within_asset(path) for path in item.get("paths", []))]
                self._send_json(200, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/asset-format-health":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            try:
                limit = max(1, min(int((qs.get("max_files") or [300])[0]), 1000))
                max_bytes = max(1024 * 1024, min(int((qs.get("max_file_bytes") or [100 * 1024 * 1024])[0]), 512 * 1024 * 1024))
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "INVALID_SCAN_LIMIT"})
                return
            try:
                scan_root = ROOT
                if asset_id:
                    with studio_core.get_db_connection() as conn:
                        asset_row = conn.execute("SELECT asset_id, path FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
                    if not asset_row:
                        self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                        return
                    scan_root = Path(asset_row["path"]).resolve(strict=True)
                    if scan_root.is_file(): scan_root = scan_root.parent
                    try: scan_root.relative_to(ROOT.resolve(strict=True))
                    except ValueError:
                        self._send_json(400, {"ok": False, "error": "ASSET_PATH_OUTSIDE_LIBRARY"})
                        return
                result = scan_3d_assets(scan_root, max_files=limit, max_file_bytes=max_bytes)
                result["asset_id"] = asset_id or None
                self._send_json(200, result)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return
        if parsed.path == "/api/asset-dependencies":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            if not asset_id:
                self._send_json(400, {"ok": False, "error": "MISSING_ASSET_ID"})
                return
            with studio_core.get_db_connection() as conn:
                row = conn.execute(
                    "SELECT asset_id, name, path FROM assets WHERE asset_id = ?",
                    (asset_id,),
                ).fetchone()
            if not row:
                self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                return
            try:
                max_files = max(500, min(int((qs.get("max_files") or [5000])[0]), 20000))
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "INVALID_SCAN_LIMIT"})
                return
            result = analyze_asset_dependencies(row["path"], max_files=max_files)
            if result.get("ok"):
                result["asset_id"] = row["asset_id"]
                result["asset_name"] = row["name"]
                result["relation_candidates"] = relation_candidates(result)
                result["relation_review_ledger"] = list_relation_reviews(asset_id=row["asset_id"], limit=500)
            self._send_json(200 if result.get("ok") else 400, result)
            return
        if parsed.path == "/api/model-file":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            with studio_core.get_db_connection() as conn:
                row = conn.execute("SELECT path, name FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
            if not row:
                self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                return
            p = Path(row["path"])
            if not p.is_absolute():
                p = ROOT / p
            folder = p.parent if p.is_file() else p
            web_exts = {".glb": 1, ".gltf": 2, ".obj": 3, ".fbx": 4, ".stl": 5, ".ply": 6}
            found: list[Path] = []
            if p.is_file() and p.suffix.lower() in web_exts:
                found.append(p)
            if folder.is_dir():
                for f in folder.rglob("*"):
                    if f.is_file() and f.suffix.lower() in web_exts:
                        found.append(f)
                        if len(found) >= 60:
                            break
            if not found:
                self._send_json(200, {"ok": False, "error": "NO_WEB_3D_MODEL"})
                return
            found.sort(key=lambda f: (0 if f.stem.lower().endswith("_game_ready") else web_exts[f.suffix.lower()], -f.stat().st_size))
            best = found[0]
            try:
                rel = best.resolve().relative_to(ROOT.resolve()).as_posix()
            except Exception:
                self._send_json(200, {"ok": False, "error": "OUTSIDE_ASSETS_ROOT"})
                return
            self._send_json(200, {"ok": True, "rel_url": rel, "filename": best.name, "ext": best.suffix.lower()})
            return
        if parsed.path == "/api/health":
            self._send_json(200, {"ok": True, "root": str(ROOT)})
            return
        if parsed.path == "/api/agent-report":
            self._send_json(200, agent.get_agent_live_report())
            return
        if parsed.path == "/api/search":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            mode = (qs.get("mode") or ["hybrid"])[0].strip()
            limit = int((qs.get("limit") or ["40"])[0] or 40)
            track = (qs.get("track") or [""])[0].strip()
            category = (qs.get("category") or [""])[0].strip()
            min_score_raw = (qs.get("min_score") or [""])[0].strip()
            min_score = int(min_score_raw) if min_score_raw.isdigit() else None
            qa_only = (qs.get("qa_only") or [""])[0].strip().lower() in ("1", "true", "yes")
            res = usearch.unified_search(
                q, mode=mode, limit=limit, track=track, category=category,
                min_score=min_score, qa_only=qa_only,
            )
            self._send_json(200, res)
            return
        if parsed.path == "/api/search-semantic":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            limit = int((qs.get("limit") or ["40"])[0] or 40)
            res = usearch.unified_search(q, mode="semantic", limit=limit)
            self._send_json(200, res)
            return
        if parsed.path == "/api/search-fts5":
            qs = parse_qs(parsed.query)
            q = (qs.get("q") or [""])[0].strip()
            limit = int((qs.get("limit") or ["60"])[0] or 60)
            if not q:
                self._send_json(200, {"ok": True, "ids": [], "count": 0})
                return
            res = ft.search_fts5(q, limit=limit)
            paths = [r["path"] for r in res.get("results", [])]
            ids: list[str] = []
            if paths:
                placeholders = ",".join("?" for _ in paths)
                with studio_core.get_db_connection() as conn:
                    rows = conn.execute(
                        f"SELECT asset_id, path FROM assets WHERE path IN ({placeholders})",
                        tuple(paths),
                    ).fetchall()
                    by_path = {r["path"]: r["asset_id"] for r in rows}
                    ids = [by_path[p] for p in paths if p in by_path]
            self._send_json(200, {"ok": True, "query": q, "count": len(ids), "ids": ids})
            return
        if parsed.path == "/api/similar-visual":
            qs = parse_qs(parsed.query)
            asset_id = (qs.get("asset_id") or [""])[0].strip()
            limit = int((qs.get("limit") or ["12"])[0] or 12)
            with studio_core.get_db_connection() as conn:
                row = conn.execute(
                    "SELECT asset_id, name, preview_rel FROM assets WHERE asset_id = ?",
                    (asset_id,),
                ).fetchone()
            if not row or not row["preview_rel"]:
                self._send_json(404, {"ok": False, "error": "NO_PREVIEW_FOR_ASSET"})
                return
            img_path = ROOT / row["preview_rel"]
            if not img_path.exists():
                self._send_json(404, {"ok": False, "error": "PREVIEW_FILE_MISSING"})
                return
            clip_res = ft.run_clip_index(query_image=img_path, limit=limit)
            matched_ids: list[str] = []
            if clip_res.get("ok"):
                rels = []
                for item in clip_res.get("items", []):
                    p = item.get("path") or ""
                    try:
                        rels.append(str(Path(p).relative_to(ROOT)).replace("\\", "/"))
                    except Exception:
                        pass
                if rels:
                    with studio_core.get_db_connection() as conn:
                        rows = conn.execute("SELECT asset_id, preview_rel FROM assets WHERE preview_rel IS NOT NULL").fetchall()
                        by_rel = {r["preview_rel"].replace("\\", "/"): r["asset_id"] for r in rows}
                        matched_ids = [by_rel[r] for r in rels if r in by_rel]
            self._send_json(200, {"ok": True, "source_asset": asset_id, "name": row["name"], "count": len(matched_ids), "ids": matched_ids})
            return
        if parsed.path == "/api/library-health":
            audit_summary = {}
            audit_file = PIPE / "folder_audit_report.json"
            if audit_file.exists():
                try:
                    audit_summary = json.loads(audit_file.read_text(encoding="utf-8")).get("summary", {})
                except Exception:
                    pass
            watch = ft.get_watch_status().get("data", {})
            with studio_core.get_db_connection() as conn:
                db_total = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
            self._send_json(200, {
                "ok": True,
                "db_total": db_total,
                "audit": audit_summary,
                "watch_configured": bool(watch.get("configured")),
                "fts5_db_exists": (PIPE / "studio_fts5_search.db").exists(),
                "clip_db_exists": (PIPE / "clip_visual_index.db").exists(),
            })
            return
        if parsed.path == "/api/history":
            audit_file = PIPE / "studio_audit.jsonl"
            events: list[dict] = []
            if audit_file.exists():
                lines = audit_file.read_text(encoding="utf-8", errors="replace").splitlines()
                for ln in reversed(lines[-40:]):
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        events.append(json.loads(ln))
                    except Exception:
                        pass
            plans_dir = PIPE / "reorg_plans"
            plans = sorted([p.name for p in plans_dir.glob("*.json")], reverse=True)[:10] if plans_dir.exists() else []
            self._send_json(200, {"ok": True, "events": events[:25], "plans": plans})
            return
        if parsed.path == "/api/tags":
            self._send_json(200, {"ok": True, "tags": _load_tags()})
            return
        if parsed.path == "/api/learnings":
            self._send_json(200, {"ok": True, "data": learnings.get_learnings_summary()})
            return
        if parsed.path == "/api/analyze-logs":
            with studio_core.get_db_connection() as conn:
                flagged = conn.execute("SELECT COUNT(*) FROM assets WHERE user_flagged = 1").fetchone()[0]
                near4 = conn.execute("SELECT COUNT(*) FROM assets WHERE score = 4").fetchone()[0]
                needs = conn.execute("SELECT COUNT(*) FROM assets WHERE score <= 3").fetchone()[0]
                defects = conn.execute(
                    "SELECT vision_qa_status, COUNT(*) AS cnt FROM assets WHERE vision_qa_status NOT IN ('UNCHECKED', 'PASS') GROUP BY vision_qa_status ORDER BY cnt DESC LIMIT 6"
                ).fetchall()
            ds_path = PIPE / "daemon_status.json"
            ds = json.loads(ds_path.read_text(encoding="utf-8")) if ds_path.exists() else {}
            self._send_json(200, {
                "ok": True,
                "daemon": {"pid": ds.get("pid"), "cycle": ds.get("cycle")},
                "backlog": {"user_flagged": flagged, "near4": near4, "needs": needs},
                "top_defects": [{"status": r["vision_qa_status"], "count": r["cnt"]} for r in defects],
            })
            return
        if parsed.path == "/api/corrupt-audit":
            audit_path = Path(r"G:\Games-dev\AutonomousPipeline\logs\corrupt_3d_audit.json")
            if audit_path.is_file():
                try:
                    data = json.loads(audit_path.read_text(encoding="utf-8"))
                    self._send_json(200, {"ok": True, "count": data.get("count", 0), "updated_at": data.get("updated_at"), "items": list(data.get("items", {}).values())[:80]})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
            else:
                self._send_json(200, {"ok": True, "count": 0, "items": []})
            return
        if parsed.path == "/api/reorg-plans":
            plans_dir = PIPE / "reorg_plans"
            latest = sorted(plans_dir.glob("*.json"), reverse=True)[:1] if plans_dir.exists() else []
            if not latest:
                self._send_json(200, {"ok": True, "plan": None})
                return
            data = json.loads(latest[0].read_text(encoding="utf-8"))
            self._send_json(200, {"ok": True, "file": latest[0].name, "operations": data.get("operations", [])[:30]})
            return
        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"ok": False, "error": f"INVALID_JSON:{e}"})
            return

        if parsed.path == "/api/describe-suggest":
            res = agent.suggest_asset_description(
                str(body.get("asset_id", "")), str(body.get("image_rel", ""))
            )
            if res.get("ok"):
                try:
                    record = record_suggestion(res)
                    res["suggestion_id"] = record["suggestion_id"]
                    res["suggestion_state"] = record["suggestion_state"]
                    res["persisted"] = True
                    res["canonical_metadata_updated"] = False
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": f"PROVENANCE_RECORD_FAILED:{exc}"})
                    return
            self._send_json(200 if res.get("ok") else 503, res)
            return

        if parsed.path == "/api/preview-review-decision":
            result = agent.record_preview_review_decision(
                asset_id=str(body.get("asset_id", "")),
                candidate_rel=str(body.get("candidate_rel", "")),
                decision=str(body.get("decision", "")),
                note=str(body.get("note", "")),
            )
            self._send_json(200 if result.get("ok") else 400, result)
            return

        if parsed.path == "/api/description-suggestion-review":
            result = review_suggestion(
                str(body.get("suggestion_id", "")),
                str(body.get("decision", "")),
                str(body.get("note", "")),
            )
            self._send_json(200 if result.get("ok") else 400, result)
            return

        if parsed.path == "/api/asset-dependency-review":
            submitted = body.get("relation") if isinstance(body.get("relation"), dict) else {}
            asset_id = str(submitted.get("asset_id") or "").strip()
            if not asset_id:
                self._send_json(400, {"ok": False, "error": "MISSING_RELATION_ASSET_ID"})
                return
            with studio_core.get_db_connection() as conn:
                asset_row = conn.execute("SELECT asset_id, path FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
            if not asset_row:
                self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                return
            verified_scan = analyze_asset_dependencies(asset_row["path"], max_files=20000)
            verified = next((item for item in relation_candidates({**verified_scan, "asset_id": asset_id}) if item.get("relation_id") == submitted.get("relation_id")), None) if verified_scan.get("ok") else None
            if not verified:
                self._send_json(409, {"ok": False, "error": "RELATION_CANDIDATE_STALE_OR_INVALID"})
                return
            result = review_relation(verified, str(body.get("decision", "")), str(body.get("note", "")))
            self._send_json(200 if result.get("ok") else 400, result)
            return

        if parsed.path == "/api/flag":
            res = agent.set_user_flag(
                str(body.get("asset_id", "")),
                bool(body.get("flagged", True)),
                str(body.get("reason", "")),
            )
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if parsed.path == "/api/tags":
            aid = str(body.get("asset_id", "")).strip()
            tag = str(body.get("tag", "")).strip()
            if not aid or not tag:
                self._send_json(400, {"ok": False, "error": "MISSING_ASSET_OR_TAG"})
                return
            data = _load_tags()
            cur = set(data.get(aid, []))
            if tag in cur:
                cur.remove(tag)
            else:
                cur.add(tag)
            if cur:
                data[aid] = sorted(cur)
            else:
                data.pop(aid, None)
            _save_tags(data)
            self._send_json(200, {"ok": True, "asset_id": aid, "tags": data.get(aid, [])})
            return

        if parsed.path == "/api/toggle-plan-op":
            plan_name = str(body.get("plan_file", "")).strip()
            op_id = str(body.get("op_id", "")).strip()
            plan_path = PIPE / "reorg_plans" / plan_name
            if not plan_path.exists():
                self._send_json(404, {"ok": False, "error": "PLAN_NOT_FOUND"})
                return
            pdata = json.loads(plan_path.read_text(encoding="utf-8"))
            toggled = None
            for op in pdata.get("operations", []):
                if op.get("id") == op_id:
                    op["enabled"] = not bool(op.get("enabled", True))
                    toggled = op["enabled"]
                    break
            plan_path.write_text(json.dumps(pdata, indent=2, ensure_ascii=False), encoding="utf-8")
            self._send_json(200, {"ok": True, "op_id": op_id, "enabled": toggled})
            return

        if parsed.path == "/api/reset-lock":
            res = agent.reset_manual_lock(str(body.get("asset_id", "")))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if parsed.path == "/api/open-folder":
            res = agent.open_asset_folder_in_explorer(str(body.get("asset_id", "")))
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if parsed.path == "/api/reclassify":
            import subprocess
            aid = str(body.get("asset_id", "")).strip()
            if not aid:
                self._send_json(400, {"ok": False, "error": "MISSING_ASSET_ID"})
                return
            py_exe = Path(r"G:\Games-dev\Tools\ComfyUI\.venv\Scripts\python.exe")
            script = Path(r"G:\Games-dev\AutonomousPipeline\tools\semantic_classifier.py")
            if not py_exe.is_file() or not script.is_file():
                self._send_json(500, {"ok": False, "error": "CLASSIFIER_ENV_MISSING"})
                return
            try:
                with gpu_job(owner=f"gallery_reclassify:{aid}", uses_comfyui=False):
                    env = os.environ.copy()
                    env[INHERIT_ENV] = str(os.getpid())
                    proc = subprocess.run(
                        [str(py_exe), str(script), "--fix-asset", aid],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=90,
                        env=env,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                    )
                out = proc.stdout.strip()
                s_idx = out.find("{")
                res = json.loads(out[s_idx:]) if s_idx != -1 else {"ok": False, "error": proc.stderr[-200:]}
                self._send_json(200 if res.get("ok") else 500, res)
            except GpuBusyError as exc:
                self._send_json(423, {"ok": False, "error": f"GPU_BUSY:{exc}"})
            except GpuUnhealthyError as exc:
                self._send_json(503, {"ok": False, "error": f"GPU_UNHEALTHY:{exc}"})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/export-unity":
            import shutil
            from tools.studio_job_runner import JOBS_DIR
            from tools.unity_lod_bundle import find_latest_approved_lod_bundle, copy_approved_lod_bundle

            ids = body.get("asset_ids") or []
            if not isinstance(ids, list) or not ids:
                self._send_json(400, {"ok": False, "error": "EMPTY_CART"})
                return
            unity_import = Path(r"G:\Games-dev\UnityAssetLab\Assets\StudioImport")
            unity_import.mkdir(parents=True, exist_ok=True)
            exported, failed = [], []
            with studio_core.get_db_connection() as conn:
                for aid in ids[:50]:
                    row = conn.execute("SELECT asset_id, name, track, path FROM assets WHERE asset_id = ?", (str(aid),)).fetchone()
                    if not row:
                        failed.append({"asset_id": aid, "error": "NOT_FOUND"})
                        continue
                    src = Path(row["path"])
                    if not src.is_absolute():
                        src = ROOT / src
                    if not src.exists():
                        failed.append({"asset_id": aid, "name": row["name"], "error": "MISSING_ON_DISK"})
                        continue
                    safe_name = "".join(c if c.isalnum() or c in ("_", "-", " ") else "_" for c in row["name"])[:48].strip() or str(aid)[:12]
                    dst_dir = unity_import / safe_name
                    unity_root_resolved = unity_import.resolve()
                    if dst_dir.exists() and dst_dir.resolve().parent != unity_root_resolved:
                        failed.append({"asset_id": row["asset_id"], "name": row["name"], "error": "UNITY_IMPORT_PATH_ESCAPE"})
                        continue
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    if dst_dir.resolve().parent != unity_root_resolved:
                        failed.append({"asset_id": row["asset_id"], "name": row["name"], "error": "UNITY_IMPORT_PATH_ESCAPE"})
                        continue

                    # Prefer the newest explicitly approved multi-file LOD bundle. Never
                    # copy unapproved job output or overwrite a different imported file.
                    bundle = find_latest_approved_lod_bundle(JOBS_DIR, str(row["asset_id"]))
                    if bundle:
                        try:
                            copied_files = copy_approved_lod_bundle(bundle, dst_dir)
                        except (OSError, ValueError) as exc:
                            failed.append({
                                "asset_id": row["asset_id"],
                                "name": row["name"],
                                "error": "UNITY_LOD_BUNDLE_CONFLICT",
                                "detail": str(exc)[:500],
                                "job_id": bundle.get("job_id"),
                            })
                            continue
                        exported.append({
                            "asset_id": row["asset_id"],
                            "name": row["name"],
                            "dst": str(dst_dir),
                            "files": len(copied_files),
                            "file_names": copied_files,
                            "bundle_type": "approved_mesh_optimize_lod",
                            "job_id": bundle.get("job_id"),
                        })
                        continue

                    folder = src.parent if src.is_file() else src
                    # Legacy fallback: prefer *_game_ready.glb; otherwise copy known game formats.
                    glbs = sorted(folder.rglob("*_game_ready.glb")) if folder.is_dir() else []
                    copied_files = []
                    if glbs:
                        shutil.copy2(glbs[0], dst_dir / glbs[0].name)
                        copied_files.append(glbs[0].name)
                    elif src.is_file():
                        shutil.copy2(src, dst_dir / src.name)
                        copied_files.append(src.name)
                    else:
                        game_exts = {".glb", ".gltf", ".fbx", ".obj", ".mtl", ".png", ".jpg", ".jpeg", ".webp", ".tga", ".wav", ".ogg", ".mp3", ".flac"}
                        for f in folder.rglob("*"):
                            if f.is_file() and f.suffix.lower() in game_exts and not f.stem.lower().endswith("_textured"):
                                shutil.copy2(f, dst_dir / f.name)
                                copied_files.append(f.name)
                                if len(copied_files) >= 40:
                                    break
                    exported.append({
                        "asset_id": row["asset_id"],
                        "name": row["name"],
                        "dst": str(dst_dir),
                        "files": len(copied_files),
                        "bundle_type": "legacy_single_asset_fallback",
                    })
            self._send_json(200, {"ok": True, "exported_count": len(exported), "failed_count": len(failed), "unity_dir": str(unity_import), "exported": exported, "failed": failed})
            return

        if parsed.path == "/api/hunyuan-paint":
            import shutil, subprocess
            aid = str(body.get("asset_id", "")).strip()
            if not aid:
                self._send_json(400, {"ok": False, "error": "MISSING_ASSET_ID"})
                return
            with studio_core.get_db_connection() as conn:
                row = conn.execute("SELECT asset_id, name, path, preview_rel FROM assets WHERE asset_id = ?", (aid,)).fetchone()
            if not row:
                self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                return
            src = Path(row["path"])
            if not src.is_absolute():
                src = ROOT / src
            folder = src.parent if src.is_file() else src
            mesh_file = None
            if src.is_file() and src.suffix.lower() in (".glb", ".obj"):
                mesh_file = src
            elif folder.is_dir():
                cands = sorted(folder.rglob("*_game_ready.glb")) + sorted(folder.rglob("*.glb")) + sorted(folder.rglob("*.obj"))
                mesh_file = cands[0] if cands else None
            ref_img = (ROOT / row["preview_rel"]) if row["preview_rel"] else None
            if not mesh_file or not mesh_file.is_file():
                self._send_json(400, {"ok": False, "error": "NO_GLB_OR_OBJ_MESH_FOUND"})
                return
            if not ref_img or not ref_img.is_file():
                self._send_json(400, {"ok": False, "error": "NO_REFERENCE_PREVIEW_IMAGE"})
                return
            safe_out = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in row["name"])[:32] + "_hy3d"
            py_exe = Path(r"G:\Games-dev\AutonomousPipeline\.venv\Scripts\python.exe")
            script = Path(r"G:\Games-dev\AutonomousPipeline\tools\comfyui_hunyuan_paint.py")
            try:
                with gpu_job(owner=f"gallery_hunyuan_paint:{aid}", uses_comfyui=True):
                    env = os.environ.copy()
                    env[INHERIT_ENV] = str(os.getpid())
                    proc = subprocess.run(
                        [str(py_exe), str(script), "--paint", str(mesh_file), "--ref", str(ref_img), "--out-name", safe_out, "--view-size", "512", "--steps", "10", "--texture-size", "1024"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=900,
                        env=env,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                    )
                out = proc.stdout.strip()
                s_idx = out.find("{")
                res = json.loads(out[s_idx:]) if s_idx != -1 else {"ok": False, "error": proc.stderr[-220:]}
                if res.get("ok") and res.get("output_glbs"):
                    painted_src = Path(res["output_glbs"][0])
                    if painted_src.is_file() and folder.is_dir():
                        dst_glb = folder / f"{mesh_file.stem}_hy3d_painted.glb"
                        shutil.copy2(painted_src, dst_glb)
                        res["saved_to_asset_dir"] = str(dst_glb)
                self._send_json(200 if res.get("ok") else 500, res)
            except GpuBusyError as exc:
                self._send_json(423, {"ok": False, "error": f"GPU_BUSY:{exc}"})
            except GpuUnhealthyError as exc:
                self._send_json(503, {"ok": False, "error": f"GPU_UNHEALTHY:{exc}"})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/remesh-uv":
            import subprocess
            aid = str(body.get("asset_id", "")).strip()
            if not aid:
                self._send_json(400, {"ok": False, "error": "MISSING_ASSET_ID"})
                return
            with studio_core.get_db_connection() as conn:
                row = conn.execute("SELECT asset_id, name, path FROM assets WHERE asset_id = ?", (aid,)).fetchone()
            if not row:
                self._send_json(404, {"ok": False, "error": "ASSET_NOT_FOUND"})
                return
            src = Path(row["path"])
            if not src.is_absolute():
                src = ROOT / src
            folder = src.parent if src.is_file() else src
            mesh_file = src if (src.is_file() and src.suffix.lower() in (".glb", ".obj")) else None
            if not mesh_file and folder.is_dir():
                cands = sorted(folder.rglob("*_game_ready.glb")) + sorted(folder.rglob("*.glb")) + sorted(folder.rglob("*.obj"))
                mesh_file = cands[0] if cands else None
            if not mesh_file:
                self._send_json(400, {"ok": False, "error": "NO_GLB_OR_OBJ_MESH_FOUND"})
                return
            py_exe = Path(r"G:\Games-dev\Tools\ComfyUI\.venv\Scripts\python.exe")
            script = Path(r"G:\Games-dev\AutonomousPipeline\tools\mesh_optimizer.py")
            try:
                proc = subprocess.run(
                    [str(py_exe), str(script), "--optimize", str(mesh_file), "--max-faces", str(int(body.get("max_faces", 50000)))],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                )
                out = proc.stdout.strip()
                s_idx = out.find("{")
                res = json.loads(out[s_idx:]) if s_idx != -1 else {"ok": False, "error": proc.stderr[-220:]}
                self._send_json(200 if res.get("ok") else 500, res)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/open-tool":
            import subprocess
            tool = str(body.get("tool", "")).strip().lower()
            if tool == "gam":
                bat = Path(r"G:\Games-dev\Tools\Game-Asset-Manager\START_GAME_ASSET_MANAGER.bat")
                if bat.is_file():
                    subprocess.Popen(["cmd", "/c", str(bat)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
                    self._send_json(200, {"ok": True, "launched": "Game-Asset-Manager"})
                    return
            elif tool == "material_maker":
                mm_dir = Path(r"G:\Games-dev\Tools\material-maker")
                if mm_dir.is_dir():
                    subprocess.Popen(["explorer", str(mm_dir)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
                    self._send_json(200, {"ok": True, "launched": "material-maker"})
                    return
            self._send_json(400, {"ok": False, "error": f"UNKNOWN_OR_MISSING_TOOL:{tool}"})
            return

        if parsed.path == "/api/save-manual-edit":
            img_b64 = body.get("image_base64", "")
            img_bytes = None
            if img_b64:
                if "," in img_b64:
                    img_b64 = img_b64.split(",", 1)[1]
                img_bytes = base64.b64decode(img_b64)
            res = agent.apply_manual_image_edit(
                asset_id=str(body.get("asset_id", "")),
                image_bytes=img_bytes,
                source_rel=str(body.get("source_rel", "")),
                crop_box=body.get("crop_box"),
                brightness=float(body.get("brightness", 1.0)),
                contrast=float(body.get("contrast", 1.0)),
                saturation=float(body.get("saturation", 1.0)),
                profile=str(body.get("profile", "gallery")),
            )
            self._send_json(200 if res.get("ok") else 400, res)
            return

        self._send_json(404, {"ok": False, "error": "UNKNOWN_ENDPOINT"})


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 8765), StudioGalleryHandler)
    print("Studio Gallery Server listening on http://127.0.0.1:8765/GALLERY.html", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
