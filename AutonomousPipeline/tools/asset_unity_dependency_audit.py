"""Bounded Unity GUID dependency audit. Read-only; never rewrites .meta or scene files."""
from __future__ import annotations
import os,re,hashlib
from collections import defaultdict,Counter
from pathlib import Path
from typing import Any
GUID=re.compile(r"^guid:\s*([0-9a-fA-F]{32})\s*$",re.M)
REF=re.compile(r"\bguid:\s*([0-9a-fA-F]{32})\b")
TEXT={".meta",".prefab",".unity",".mat",".asset",".controller",".overridecontroller"}
SKIP={".git",".archify","__pycache__","node_modules","library","temp","obj","_quarantine","_trash","_duplicates"}

def audit_unity_guids(root: str|Path, *, max_files:int=50000, max_file_bytes:int=8*1024*1024)->dict[str,Any]:
    base=Path(root).resolve(strict=True)
    defs:dict[str,list[str]]=defaultdict(list); refs:dict[str,list[dict[str,str]]]=defaultdict(list)
    scanned=0; truncated=False; errors=[]
    for cur,dirs,names in os.walk(base,followlinks=False):
        dirs[:]=[d for d in dirs if d.lower() not in SKIP and not (Path(cur)/d).is_symlink()]
        for name in names:
            p=Path(cur)/name
            if p.suffix.lower() not in TEXT or p.is_symlink() or not p.is_file(): continue
            if scanned>=max_files: truncated=True; break
            try:
                if p.stat().st_size>max_file_bytes: continue
                txt=p.read_text(encoding="utf-8-sig",errors="strict")
            except (OSError,UnicodeError) as exc:
                errors.append({"path":p.relative_to(base).as_posix(),"error":type(exc).__name__}); continue
            scanned+=1; rel=p.relative_to(base).as_posix()
            if p.suffix.lower()==".meta":
                m=GUID.search(txt)
                if m: defs[m.group(1).lower()].append(rel)
            if p.suffix.lower() != ".meta":
                for g in REF.findall(txt): refs[g.lower()].append({"source_path":rel,"source_type":p.suffix.lower()})
        if truncated: break
    collisions={g:paths for g,paths in defs.items() if len(paths)>1}
    collision_details=[]
    for guid,paths in collisions.items():
        hashes=[]
        for rel in paths:
            try: hashes.append(hashlib.sha256((base/rel).read_bytes()).hexdigest())
            except OSError: hashes.append(None)
        collision_details.append({"guid":guid,"paths":paths,"meta_files_identical":len(set(hashes))==1 and bool(hashes[0]),"classification":"identical_meta_copies" if len(set(hashes))==1 and bool(hashes[0]) else "conflicting_meta_definitions"})
    unresolved={g:items for g,items in refs.items() if g not in defs and g not in {"0"*32,"0000000000000000f000000000000000"}}
    # Unity package/project built-ins may legitimately be referenced without an Assets-local .meta.
    builtin_unresolved={g:items for g,items in unresolved.items() if g.startswith("0000000000000000") or g.startswith("0000000000000000f")}
    unresolved={g:items for g,items in unresolved.items() if g not in builtin_unresolved}
    ambiguous={g:items for g,items in refs.items() if len(defs.get(g,[]))>1}
    resolved={g:items for g,items in refs.items() if len(defs.get(g,[]))==1}
    resolved_edges=[]
    for guid,items in resolved.items():
        target=defs[guid][0]
        for source in items:
            resolved_edges.append({"guid":guid,"source_path":source["source_path"],"target_meta_path":target,"target_asset_path":target[:-5] if target.lower().endswith(".meta") else target,"evidence":"unity_serialized_guid_reference","confidence":1.0})
    return {"ok":True,"root":str(base),"scanned_files":scanned,"scan_limit":max_files,"scan_truncated":truncated,"meta_guid_count":len(defs),"unique_referenced_guid_count":len(refs),"resolved_unique_guid_count":len(resolved),"resolved_reference_edge_count":len(resolved_edges),"resolved_edges":resolved_edges[:5000],"unresolved_guid_count":len(unresolved),"builtin_or_external_guid_count":len(builtin_unresolved),"builtin_or_external_guid_references":[{"guid":g,"references":items[:20]} for g,items in list(builtin_unresolved.items())[:200]],"ambiguous_guid_reference_count":len(ambiguous),"duplicate_guid_count":len(collisions),"duplicate_guid_extra_definitions":sum(len(v)-1 for v in collisions.values()),"collisions":collision_details[:500],"collision_details_truncated":len(collision_details)>500,"collision_groups_classified":len(collision_details),"identical_meta_copy_groups":sum(1 for x in collision_details if x["classification"]=="identical_meta_copies"),"conflicting_meta_definition_groups":sum(1 for x in collision_details if x["classification"]=="conflicting_meta_definitions"),"unresolved":[{"guid":g,"references":items[:20]} for g,items in list(unresolved.items())[:500]],"ambiguous_references":[{"guid":g,"definitions":defs[g],"references":items[:20]} for g,items in list(ambiguous.items())[:500]],"errors":errors[:200],"read_only":True}
