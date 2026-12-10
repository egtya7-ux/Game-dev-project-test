"""Read-only structural checks for common 3D asset formats."""
from __future__ import annotations
import json, os, struct, re
from pathlib import Path
from typing import Any
SUPPORTED={".glb",".gltf",".obj",".dae",".fbx"}
SKIP={".git","node_modules","library","temp","obj","__pycache__","_quarantine","_trash","_duplicates"}

def _validate_gltf_doc(d):
    """Validate common glTF cross-table indices without loading geometry payloads."""
    issues=[]; counts={k:len(d.get(k,[])) if isinstance(d.get(k,[]),list) else 0 for k in ('accessors','bufferViews','buffers','images','textures','materials','meshes','nodes','skins','animations','scenes')}
    def arr(key):
        value=d.get(key,[])
        if not isinstance(value,list): issues.append('invalid_'+key+'_array'); return []
        return value
    def idx(value,key,where):
        if not isinstance(value,int) or isinstance(value,bool) or value<0 or value>=counts.get(key,0): issues.append(f'invalid_reference:{where}:{key}:{value}')
    for i,x in enumerate(arr('bufferViews')):
        if isinstance(x,dict): idx(x.get('buffer'), 'buffers', f'bufferViews[{i}].buffer')
        else: issues.append(f'invalid_entry:bufferViews:{i}')
    for i,x in enumerate(arr('accessors')):
        if isinstance(x,dict) and 'bufferView' in x: idx(x['bufferView'],'bufferViews',f'accessors[{i}].bufferView')
        elif not isinstance(x,dict): issues.append(f'invalid_entry:accessors:{i}')
    for i,x in enumerate(arr('textures')):
        if isinstance(x,dict) and 'source' in x: idx(x['source'],'images',f'textures[{i}].source')
    for i,x in enumerate(arr('materials')):
        if not isinstance(x,dict): issues.append(f'invalid_entry:materials:{i}'); continue
        pbr=x.get('pbrMetallicRoughness',{})
        slots=[('baseColorTexture',pbr),('metallicRoughnessTexture',pbr),('normalTexture',x),('occlusionTexture',x),('emissiveTexture',x)]
        for slot,parent in slots:
            ref=parent.get(slot,{}) if isinstance(parent,dict) else {}
            if isinstance(ref,dict) and 'index' in ref: idx(ref['index'],'textures',f'materials[{i}].{slot}')
    nodes=arr('nodes')
    for i,x in enumerate(nodes):
        if not isinstance(x,dict): issues.append(f'invalid_entry:nodes:{i}'); continue
        if 'mesh' in x: idx(x['mesh'],'meshes',f'nodes[{i}].mesh')
        if 'skin' in x: idx(x['skin'],'skins',f'nodes[{i}].skin')
        for child in x.get('children',[]) if isinstance(x.get('children',[]),list) else []: idx(child,'nodes',f'nodes[{i}].children')
    for i,x in enumerate(arr('meshes')):
        if not isinstance(x,dict): issues.append(f'invalid_entry:meshes:{i}'); continue
        for j,prim in enumerate(x.get('primitives',[]) if isinstance(x.get('primitives',[]),list) else []):
            if not isinstance(prim,dict): issues.append(f'invalid_primitive:meshes[{i}]:{j}'); continue
            if 'indices' in prim: idx(prim['indices'],'accessors',f'meshes[{i}].primitives[{j}].indices')
            if 'material' in prim: idx(prim['material'],'materials',f'meshes[{i}].primitives[{j}].material')
            attrs=prim.get('attributes',{})
            if isinstance(attrs,dict):
                for semantic,accessor in attrs.items(): idx(accessor,'accessors',f'meshes[{i}].primitives[{j}].attributes.{semantic}')
    if 'scene' in d: idx(d['scene'],'scenes','scene')
    for i,x in enumerate(arr('scenes')):
        if isinstance(x,dict):
            for node in x.get('nodes',[]) if isinstance(x.get('nodes',[]),list) else []: idx(node,'nodes',f'scenes[{i}].nodes')
    for i,x in enumerate(arr('skins')):
        if isinstance(x,dict):
            if 'inverseBindMatrices' in x: idx(x['inverseBindMatrices'],'accessors',f'skins[{i}].inverseBindMatrices')
            for joint in x.get('joints',[]) if isinstance(x.get('joints',[]),list) else []: idx(joint,'nodes',f'skins[{i}].joints')
    for i,x in enumerate(arr('animations')):
        if not isinstance(x,dict): issues.append(f'invalid_entry:animations:{i}'); continue
        for j,sm in enumerate(x.get('samplers',[]) if isinstance(x.get('samplers',[]),list) else []):
            if isinstance(sm,dict):
                idx(sm.get('input'),'accessors',f'animations[{i}].samplers[{j}].input'); idx(sm.get('output'),'accessors',f'animations[{i}].samplers[{j}].output')
        samplers=x.get('samplers',[]) if isinstance(x.get('samplers',[]),list) else []
        for j,ch in enumerate(x.get('channels',[]) if isinstance(x.get('channels',[]),list) else []):
            if isinstance(ch,dict):
                sampler=ch.get('sampler')
                if not isinstance(sampler,int) or isinstance(sampler,bool) or sampler<0 or sampler>=len(samplers): issues.append(f'invalid_reference:animations[{i}].channels[{j}].sampler:{sampler}')
                target=ch.get('target',{})
                if isinstance(target,dict) and 'node' in target: idx(target['node'],'nodes',f'animations[{i}].channels[{j}].target.node')
    return counts, list(dict.fromkeys(issues))

def _glb(p):
 size=p.stat().st_size
 with p.open('rb') as f:
  h=f.read(12)
  if len(h)!=12:return {"status":"corrupt","issues":["truncated_glb_header"]}
  magic,ver,total=struct.unpack('<4sII',h)
  if magic!=b'glTF':return {"status":"corrupt","issues":["invalid_glb_magic"]}
  if ver!=2:return {"status":"unsupported","issues":[f"unsupported_glb_version:{ver}"]}
  if total!=size:return {"status":"corrupt","issues":[f"declared_length_mismatch:{total}:{size}"]}
  rem=size-12; chunks=[]; doc=None
  while rem:
   h=f.read(8)
   if len(h)!=8:return {"status":"corrupt","issues":["truncated_chunk_header"]}
   n,k=struct.unpack('<II',h); rem-=8
   if n>rem:return {"status":"corrupt","issues":["chunk_exceeds_file"]}
   b=f.read(n); rem-=n; chunks.append({"type":k,"length":n})
   if k==0x4e4f534a:
    try:doc=json.loads(b.decode('utf-8').rstrip(' \\x00'))
    except:return {"status":"corrupt","issues":["invalid_json_chunk"]}
  if not chunks or chunks[0]['type']!=0x4e4f534a or doc is None:return {"status":"corrupt","issues":["missing_json_chunk"]}
  counts,issues=_validate_gltf_doc(doc)
  return {"status":"valid_structure" if not issues else "needs_review","version":ver,"chunks":chunks,"issues":issues,**{k+"_count":v for k,v in counts.items()}}
def _gltf(p):
 try:d=json.loads(p.read_text(encoding='utf-8-sig'))
 except Exception as e:return {"status":"corrupt","issues":["invalid_gltf_json",type(e).__name__]}
 if not isinstance(d,dict) or not isinstance(d.get('asset'),dict):return {"status":"corrupt","issues":["missing_asset_object"]}
 counts,issues=_validate_gltf_doc(d)
 refs=[]
 for section in ('buffers','images'):
  entries=d.get(section,[])
  if not isinstance(entries,list):issues.append('invalid_'+section+'_array');continue
  for i,x in enumerate(entries):
   if not isinstance(x,dict):issues.append(f'invalid_{section}_entry:{i}');continue
   uri=x.get('uri')
   if not uri:continue
   if uri.startswith('data:'):state='embedded'
   elif re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',uri) or uri.startswith('//'):state='remote_or_scheme_uri'
   else:
    target=(p.parent/uri.replace('\\\\','/')).resolve()
    try:target.relative_to(p.parent.resolve()); state='present' if target.is_file() else 'missing'
    except ValueError:state='path_escape'
   refs.append({"section":section,"index":i,"uri":uri,"status":state})
   if state in ('missing','path_escape'):issues.append(f'{state}:{section}:{i}:{uri}')
 return {"status":"valid_structure" if not issues else "needs_review","asset_version":d['asset'].get('version'),"generator":d['asset'].get('generator'),"references":refs,"issues":issues,"mesh_count":len(d.get('meshes',[])),"node_count":len(d.get('nodes',[])),"skin_count":len(d.get('skins',[])),"animation_count":len(d.get('animations',[])),"material_count":len(d.get('materials',[])),"table_counts":counts}
def _safe_local_reference(base: Path, raw: str):
    """Resolve a local asset reference without permitting root escape or symlink traversal."""
    from urllib.parse import unquote, urlparse
    parsed=urlparse(raw)
    if parsed.scheme or parsed.netloc or raw.startswith('//'):
        return None, 'remote_or_scheme_uri'
    try:
        target=(base/unquote(parsed.path.replace('\\','/'))).resolve(strict=False)
        target.relative_to(base.resolve())
        probe=base
        for part in Path(unquote(parsed.path.replace('\\','/'))).parts:
            if part in ('', '.'): continue
            if part=='..': return None,'path_escape'
            probe=probe/part
            if probe.is_symlink(): return None,'symlink_reference'
        return target, 'present' if target.is_file() else 'missing'
    except (ValueError,OSError,RuntimeError): return None,'path_escape'

def _mtl(path):
    issues=[]; refs=[]; material_names=[]; current=None
    map_keys={'map_Kd','map_Bump','bump','map_Ks','map_d','disp','decal','norm','map_Ka','map_Ke'}
    try:
        with path.open(encoding='utf-8-sig',errors='replace') as f:
            for line_no,line in enumerate(f,1):
                t=line.strip()
                if not t or t.startswith('#'): continue
                parts=t.split()
                if parts[0]=='newmtl':
                    current=' '.join(parts[1:]); material_names.append(current)
                elif parts[0] in map_keys and len(parts)>1:
                    # MTL map options have variable arity; the last token is the conservative filename candidate.
                    raw=' '.join(parts[1:])
                    candidate=raw
                    tokens=parts[1:]; k=0
                    while k<len(tokens) and tokens[k].startswith('-'):
                        opt=tokens[k]; k+=1
                        arity={'-blendu':1,'-blendv':1,'-boost':1,'-mm':2,'-o':3,'-s':3,'-t':3,'-texres':1,'-clamp':1,'-bm':1,'-imfchan':1,'-type':1}.get(opt,1)
                        k+=arity
                    candidate=' '.join(tokens[k:]) if k<len(tokens) else tokens[-1]
                    target,state=_safe_local_reference(path.parent,candidate)
                    refs.append({'line':line_no,'material':current,'map_type':parts[0],'reference':candidate,'status':state,'path':str(target) if target else None})
                    if state in ('missing','path_escape','symlink_reference'): issues.append(f'{state}:mtl:{path.name}:{line_no}:{candidate}')
    except OSError: return {'status':'unreadable','issues':['mtl_read_error'],'references':[]}
    return {'status':'needs_review' if issues else 'valid_structure','material_count':len(material_names),'material_names':material_names,'references':refs,'issues':issues}

def _obj(p):
    v=uv=norm=face_count=0; issues=[]; refs=[]; libs=[]; groups=[]; objects=[]; materials=[]; face_details=[]
    try:
        with p.open(encoding='utf-8-sig',errors='replace') as h:
            for line_no,line in enumerate(h,1):
                t=line.strip()
                if not t or t.startswith('#'): continue
                parts=t.split(); op=parts[0]
                if op=='v': v+=1
                elif op=='vt': uv+=1
                elif op=='vn': norm+=1
                elif op=='mtllib': libs.extend(parts[1:])
                elif op=='usemtl': materials.append(' '.join(parts[1:]))
                elif op=='o': objects.append(' '.join(parts[1:]))
                elif op=='g': groups.append(' '.join(parts[1:]))
                elif op=='f':
                    face_count+=1; corners=parts[1:]
                    if len(corners)<3: issues.append(f'malformed_face:{line_no}:less_than_three_vertices'); continue
                    for token in corners:
                        fields=token.split('/')
                        if not fields[0]: issues.append(f'malformed_face_index:{line_no}:{token}'); continue
                        try: vi=int(fields[0]); resolved=vi-1 if vi>0 else v+vi
                        except ValueError: issues.append(f'malformed_vertex_index:{line_no}:{token}'); continue
                        if vi==0 or resolved<0 or resolved>=v: issues.append(f'vertex_index_out_of_range:{line_no}:{token}:{v}')
                        if len(fields)>1 and fields[1]:
                            try: ti=int(fields[1]); tr=ti-1 if ti>0 else uv+ti
                            except ValueError: issues.append(f'malformed_uv_index:{line_no}:{token}'); continue
                            if ti==0 or tr<0 or tr>=uv: issues.append(f'uv_index_out_of_range:{line_no}:{token}:{uv}')
                        if len(fields)>2 and fields[2]:
                            try: ni=int(fields[2]); nr=ni-1 if ni>0 else norm+ni
                            except ValueError: issues.append(f'malformed_normal_index:{line_no}:{token}'); continue
                            if ni==0 or nr<0 or nr>=norm: issues.append(f'normal_index_out_of_range:{line_no}:{token}:{norm}')
                    face_details.append({'line':line_no,'corner_count':len(corners)})
    except OSError:return {'status':'unreadable','issues':['obj_read_error']}
    for lib in libs:
        target,state=_safe_local_reference(p.parent,lib)
        refs.append({'kind':'mtllib','reference':lib,'status':state})
        if state!='present': issues.append(f'{state}:mtllib:{lib}')
        elif target:
            m=_mtl(target); refs.extend(m['references']); issues.extend(m['issues'])
    if not v or not face_count: issues.append('missing_vertices_or_faces')
    return {'status':'needs_review' if issues else 'valid_structure','vertices':v,'faces':face_count,'uv_coordinates':uv,'normals':norm,'objects':objects[:100],'groups':groups[:100],'used_materials':list(dict.fromkeys(materials))[:200],'mtllib':libs,'references':refs[:1000],'face_samples':face_details[:50],'issues':list(dict.fromkeys(issues))[:1000]}

def _dae(p):
 try:
  try: from defusedxml import ElementTree as ET
  except ImportError: import xml.etree.ElementTree as ET
  root=ET.parse(str(p)).getroot()
  if root.tag.split('}')[-1]!='COLLADA': return {'status':'corrupt','issues':['invalid_collada_root']}
  ns={'c':root.tag.split('}')[0][1:]} if '}' in root.tag else {}
  def alltag(tag): return root.findall('.//c:'+tag,ns) if ns else root.findall('.//'+tag)
  issues=[]; refs=[]; accessors={}
  for source in alltag('source'):
   sid=source.attrib.get('id'); arr=source.find('.//c:float_array',ns) if ns else source.find('.//float_array')
   values=len((arr.text or '').split()) if arr is not None else None
   acc=source.find('.//c:accessor',ns) if ns else source.find('.//accessor')
   if acc is not None:
    try: count=int(acc.attrib.get('count','0')); stride=int(acc.attrib.get('stride','1')); offset=int(acc.attrib.get('offset','0'))
    except ValueError: count=stride=offset=-1
    if count<0 or stride<1 or offset<0: issues.append('invalid_accessor:'+str(sid))
    elif values is not None and offset+count*stride>values: issues.append(f'accessor_exceeds_array:{sid}:{offset}:{count}:{stride}:{values}')
    accessors[sid]={'count':count,'stride':stride,'offset':offset,'array_values':values}
  for image in alltag('image'):
   init=image.find('.//c:init_from',ns) if ns else image.find('.//init_from')
   if init is None or not (init.text or '').strip(): issues.append('image_missing_init_from:'+image.attrib.get('id','')); continue
   raw=init.text.strip(); target,state=_safe_local_reference(p.parent,raw)
   refs.append({'kind':'image','reference':raw,'status':state,'path':str(target) if target else None})
   if state in ('missing','path_escape','symlink_reference'): issues.append(f'{state}:image:{raw}')
  source_ids={x.attrib.get('id') for x in alltag('source')}; vertex_ids={x.attrib.get('id') for x in alltag('vertices')}
  for tag in ('triangles','polylist','polygons','lines','linestrips','trifans','tristrips'):
   for prim in alltag(tag):
    inputs=prim.findall('c:input',ns) if ns else prim.findall('input')
    try: width=max([int(x.attrib.get('offset','0')) for x in inputs] or [0])+1
    except ValueError: width=1; issues.append('invalid_primitive_input_offset')
    for inp in inputs:
     ref=inp.attrib.get('source','').lstrip('#')
     if ref and ref not in source_ids and ref not in vertex_ids: issues.append('unresolved_primitive_source:'+ref)
    for pn in (prim.findall('c:p',ns) if ns else prim.findall('p')):
     try: nums=[int(x) for x in (pn.text or '').split()]
     except ValueError: issues.append('malformed_primitive_indices'); continue
     if width and len(nums)%width: issues.append('primitive_index_tuple_remainder')
     vn=prim.find('c:vcount',ns) if ns else prim.find('vcount')
     if vn is not None:
      try:
       if sum(int(x) for x in (vn.text or '').split())*width!=len(nums): issues.append('polylist_vcount_mismatch')
      except ValueError: issues.append('malformed_polylist_vcount')
  return {'status':'needs_review' if issues else 'valid_structure','version':root.attrib.get('version'),'geometry_count':len(alltag('geometry')),'controller_count':len(alltag('controller')),'animation_count':len(alltag('animation')),'image_count':len(alltag('image')),'source_count':len(alltag('source')),'accessor_metadata':accessors,'references':refs[:500],'issues':list(dict.fromkeys(issues))[:1000]}
 except Exception as e: return {'status':'corrupt','issues':['invalid_collada_xml',type(e).__name__]}

def _fbx(p):
 with p.open('rb') as f:h=f.read(32)
 if h.startswith(b'Kaydara FBX Binary  \x00\x1a\x00'):
  if len(h)<27:return {"status":"corrupt","issues":["truncated_fbx_header"]}
  return {"status":"recognized_binary","version":struct.unpack('<I',h[23:27])[0],"parser_support":"header_only","issues":["semantic_parse_not_available"]}
 try:
  with p.open(encoding='utf-8-sig',errors='replace') as f:t=f.read(4096)
  if 'FBXHeaderExtension' in t or '; FBX' in t:return {"status":"recognized_ascii","parser_support":"header_only","issues":["semantic_parse_not_available"]}
 except OSError:pass
 return {"status":"unknown_or_corrupt","issues":["unrecognized_fbx_header"]}
CHECKERS={'.glb':_glb,'.gltf':_gltf,'.obj':_obj,'.dae':_dae,'.fbx':_fbx}
def inspect_3d_file(path):
 p=Path(path)
 try:
  if p.is_symlink() or not p.is_file():return {"ok":False,"error":"NOT_REGULAR_FILE"}
  ext=p.suffix.lower()
  if ext not in CHECKERS:return {"ok":False,"error":"UNSUPPORTED_FORMAT"}
  r=CHECKERS[ext](p);r.update({"ok":True,"path":str(p),"format":ext,"size_bytes":p.stat().st_size});return r
 except Exception as e:return {"ok":False,"path":str(p),"format":p.suffix.lower(),"error":type(e).__name__}
def scan_3d_assets(root,*,max_files=300,max_file_bytes=100*1024*1024):
 base=Path(root).resolve(strict=True);rows=[];truncated=False;large=0
 for cur,dirs,names in os.walk(base,followlinks=False):
  dirs[:]=[d for d in dirs if d.lower() not in SKIP and not (Path(cur)/d).is_symlink()]
  for name in names:
   p=Path(cur)/name
   if p.suffix.lower() not in SUPPORTED or p.is_symlink() or not p.is_file():continue
   if len(rows)>=max(1,min(int(max_files),5000)):truncated=True;break
   try:
    if p.stat().st_size>max_file_bytes:large+=1;continue
   except OSError:continue
   r=inspect_3d_file(p);r['relative_path']=p.relative_to(base).as_posix();rows.append(r)
  if truncated:break
 counts={}
 for r in rows:
  k=r.get('status',r.get('error','error'));counts[k]=counts.get(k,0)+1
 return {"ok":True,"root":str(base),"scanned_files":len(rows),"status_counts":counts,"skipped_large_files":large,"scan_truncated":truncated,"read_only":True,"results":rows}
