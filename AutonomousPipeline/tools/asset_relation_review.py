"""Human review ledger for discovered asset relationships; never writes canonical DB."""
from __future__ import annotations
import hashlib, json, os, tempfile, threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PATH = Path(__file__).resolve().parents[2] / "Assets" / "_Pipeline" / "asset_relation_reviews.json"
_LOCK = threading.RLock()
_ALLOWED = {"approved_for_manual_use", "rejected"}

def _now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def _read():
    if not _PATH.exists(): return {"schema_version": 1, "records": []}
    try:
        d=json.loads(_PATH.read_text(encoding="utf-8"))
        if not isinstance(d,dict) or not isinstance(d.get("records"),list): raise ValueError("invalid ledger")
        return {"schema_version":1,"records":d["records"][-20000:]}
    except Exception as exc: raise RuntimeError(f"RELATION_LEDGER_UNREADABLE:{exc}") from exc
def _write(d):
    _PATH.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".asset_relation_reviews_",suffix=".tmp",dir=str(_PATH.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as f:
            json.dump(d,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,_PATH)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def relation_candidates(result: dict[str,Any]) -> list[dict[str,Any]]:
    out=[]; aid=str(result.get("asset_id") or "")
    for group in result.get("groups",[]):
      for model in group.get("models",[]):
        src=model.get("path","")
        buckets=[("explicit",model.get("explicit_dependencies",[])),("texture",model.get("texture_candidates",[])),("lod",[{"path":p,"confidence":0.9,"evidence":"lod_filename_pattern"} for p in model.get("lod_family",[])]),("rig",[{"path":p,"confidence":0.7,"evidence":"normalized_rig_filename_family"} for p in model.get("rig_candidates",[])]),("animation",[{"path":p,"confidence":0.7,"evidence":"normalized_animation_filename_family"} for p in model.get("animation_candidates",[])])]
        for relation,items in buckets:
          for item in items:
            target=str(item.get("path") or "")
            if not target: continue
            evidence=str(item.get("evidence") or "")
            raw="|".join((aid,src,relation,target,evidence))
            rid=hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
            out.append({"relation_id":rid,"asset_id":aid,"source_path":src,"target_path":target,"relation_type":relation,"confidence":item.get("confidence"),"evidence":evidence,"review_required":True,"review":{"decision":"pending","reviewed_at":None,"note":""}})
    return out

def list_reviews(asset_id="",limit=500):
    with _LOCK: records=_read()["records"]
    aid=str(asset_id or "").strip()
    if aid: records=[r for r in records if r.get("asset_id")==aid]
    return {"ok":True,"count":len(records),"records":records[-max(1,min(int(limit),2000)):],"canonical_metadata_updated":False}

def review_relation(relation: dict[str,Any], decision: str, note: str=""):
    choice=str(decision or "").strip().lower()
    if choice not in _ALLOWED or not isinstance(relation,dict) or not relation.get("relation_id"):
        return {"ok":False,"error":"INVALID_RELATION_REVIEW"}
    rid=str(relation["relation_id"])
    with _LOCK:
        data=_read(); existing=next((r for r in data["records"] if r.get("relation_id")==rid),None)
        if existing:
            prev=(existing.get("review") or {}).get("decision","pending")
            if prev!="pending": return {"ok":False,"error":"RELATION_ALREADY_REVIEWED","decision":prev}
            record=existing
        else:
            record={k:relation.get(k) for k in ("relation_id","asset_id","source_path","target_path","relation_type","confidence","evidence","review_required")}
            record["created_at"]=_now(); data["records"].append(record)
        record["review"]={"decision":choice,"reviewed_at":_now(),"note":str(note or "")[:500]}
        record.setdefault("history",[]).append({"event":choice,"at":record["review"]["reviewed_at"]})
        _write(data)
        return {"ok":True,"record":record,"canonical_metadata_updated":False,"filesystem_changed":False}
