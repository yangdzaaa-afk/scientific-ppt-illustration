# SPDX-License-Identifier: MIT
"""One authored world/camera, several editable members: solve visibility before grouping the faces."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json,re

def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def checksum(x):return sha256(canonical(x).encode()).hexdigest()

def inherited(node,level,prior):
    style=node.get('style',{})
    if not isinstance(style,dict) or set(style)-{'fill','stroke'} or style.get('stroke') is not None:
        raise ValueError('Shared meshes support only literal solid RGB fill inheritance and no visible stroke')
    if 'fill' not in style:return prior
    fill=style['fill']
    if fill is None:return None,level
    if not isinstance(fill,str) or not re.fullmatch('#?[0-9A-Fa-f]{6}',fill):
        raise ValueError('Do not flatten a gradient, theme or alpha to a shared opaque mesh color')
    return fill,level

def sources(spec):
    choice=spec['shared_opaque_depth'];scene=spec['scene_ir']
    if (not isinstance(choice,dict) or set(choice)!={'group','output'} or choice['output']!='editable_visible_faces'
            or not isinstance(choice['group'],str) or not choice['group'].strip() or spec['delivery_mode']!='Native'
            or any(k in spec for k in ('face_paint','line_profiles')) or spec.get('portable_spheres')):
        raise ValueError('Name one reviewed Native group and explicitly choose editable_visible_faces, not another paint/replay policy')
    root=[n for n in scene['objects'] if n.get('id')==choice['group']]
    if len(root)!=1 or root[0].get('type')!='group' or set(root[0])-{'id','type','children','metadata','style'}:
        raise ValueError('Choose a root mesh-only group in an unchanged page frame (no group transform or layout)')
    grp=root[0];parts=grp.get('children')
    if not isinstance(parts,list) or not 2<=len(parts)<=16:raise ValueError('Shared depth needs 2..16 authored mesh members')
    # Independent native page art remains untouched; dynamic constraints on these changing visible boundaries are not justified.
    if scene.get('connections') or any('layout' in n for n in scene['objects']):
        raise ValueError('Shared visible-face reconstruction requires explicit fixed frames and literal per-layer pigments; no connector anchors or dynamic layout after clipping')
    group_pigment=inherited(grp,'group',inherited(scene,'scene',(None,None)))
    common=None;layers=[];mapping={};face_names=set();member_ids=set();total_faces=0
    for mi,part in enumerate(parts):
        if not isinstance(part,dict) or part.get('type')!='mesh_scene' or set(part)-{'id','type','geometry','metadata','style'}:
            raise ValueError('Use independent explicit mesh_scene members without transforms or unbound geometry overrides')
        mid=part.get('id');member_pigment=inherited(part,'member',group_pigment)
        if not isinstance(mid,str) or not mid.strip() or mid in member_ids:raise ValueError('Expected distinct authored mesh member IDs')
        from spatial_geometry import _scene_name
        _scene_name(mid,'mesh member ID')
        if len(mid)>128 or any(ord(c)<32 for c in mid):raise ValueError('Mesh member IDs must be single-line native names')
        member_ids.add(mid);geo=part.get('geometry')
        permitted={'layers','camera','light','ambient','cull_backfaces','seam_width','opaque_visibility',
                   'max_layers','max_vertices','max_faces','max_shapes','max_path_commands'}
        if not isinstance(geo,dict) or set(geo)-permitted or 'layers' not in geo:raise ValueError('Each member needs explicit pre-reviewed mesh layers')
        cam=geo.get('camera');vis=geo.get('opaque_visibility')
        if (not isinstance(cam,dict) or cam.get('projection','orthographic')!='orthographic'
                or not isinstance(vis,dict) or vis.get('mode')!='local_depth' or vis.get('edge_mode')!='none'
                or set(vis)-{'mode','edge_mode','budget'} or geo.get('seam_width',0)!=0):
            raise ValueError('Use a common orthographic camera, explicit local depth with no edges, no seams and no depth clip')
        opts={k:v for k,v in geo.items() if k!='layers'}
        if common is None:common=opts
        elif canonical(common)!=canonical(opts):raise ValueError('All members must declare matching camera, light, visibility and budgets; do not align or relight differently authored worlds')
        local=set();items=geo['layers']
        if not isinstance(items,list) or not items or len(items)+len(layers)>32:raise ValueError('Combined source layer budget is 32')
        for li,layer in enumerate(items):
            if (not isinstance(layer,dict) or set(layer) not in ({'name','vertices','faces','fill'},{'name','vertices','faces'})
                    or not isinstance(layer['name'],str) or not layer['name'].strip() or layer['name'] in local
                    or not isinstance(layer['faces'],list) or not layer['faces']):
                raise ValueError('Each layer needs a unique local name, explicit opaque RGB and unprocessed vertices/faces')
            rgb,source=(layer['fill'],'layer') if 'fill' in layer else member_pigment
            if not isinstance(rgb,str) or not re.fullmatch('#?[0-9A-Fa-f]{6}',rgb):raise ValueError('Each visible layer needs a declared or inherited opaque RGB, not a guessed default')
            rgb=rgb.lstrip('#').upper()
            lname=layer['name'];_scene_name(lname,'mesh layer name')
            if any(ord(c)<32 for c in lname):raise ValueError('Mesh layer name must fit a single-line native face identity')
            local.add(lname);total_faces+=len(layer['faces'])
            if total_faces>512:raise ValueError('Combined source exceeds the 512-face visibility budget')
            for i in range(len(layer['faces'])):
                nm=f'{mid} / {lname} / face {i}'
                if len(nm)>128 or nm in face_names:raise ValueError('Qualified visible face IDs must be unique and fit the native Scene identity budget')
                face_names.add(nm)
            alias=f'm{mi+1}:l{li+1}';mapping[alias]=(mid,lname,len(layer['faces']),rgb,source);layers.append({**layer,'name':alias,'fill':rgb})
    return grp,{**common,'layers':layers},mapping

def declaration(spec):
    group,_,mapping=sources(spec)
    return {'group':group['id'],'member_ids':[m['id'] for m in group['children']],'source_layers':len(mapping),
            'output':'editable_visible_faces','scope':'Explicit common orthographic world only; no inferred depths, translucency or hidden-face editing'}

def resolve(spec):
    from scene_compiler import Parameters,PreparationContext
    from scene_mesh import prepare_scene_mesh,PreparedOpaqueMeshScene
    grp,geo,lookup=sources(spec);before=spec['scene_ir']
    ctx=PreparationContext(Parameters(before.get('parameters',{})),(0,0),1,{'fill':None})
    prepared=prepare_scene_mesh(geo,ctx)
    if not isinstance(prepared,PreparedOpaqueMeshScene) or prepared.edges or prepared.generated_boundaries:
        raise ValueError('Shared depth requires a verified edge-free opaque visible-region result')
    by_member={m['id']:[] for m in grp['children']};rows=[];seen=set()
    for v in prepared.visible_regions:
        alias,fi=v.source;mid,lname,n,_,_=lookup[alias];nm=f'{mid} / {lname} / face {fi}'
        if not 0<=fi<n or nm in seen:raise ValueError('Unexpected source correspondence in opaque visibility result')
        seen.add(nm);info={'member':mid,'layer':lname,'face':fi}
        by_member[mid].append({'id':nm,'type':'path','geometry':{'commands':[list(c) for c in v.commands]},
                             'style':{'fill':v.fill,'stroke':None},'metadata':{'shared_opaque_source':info}})
        rows.append({**info,'name':nm,'native_rgb':v.fill,'visible_area_px2':v.native_area_px2})
    children=[{'id':m['id'],'type':'group','children':by_member[m['id']],**({'metadata':deepcopy(m['metadata'])} if 'metadata' in m else {})}
              for m in grp['children'] if by_member[m['id']]]
    if not children:raise ValueError('No visible mesh member remains in this camera')
    resolved=deepcopy(before);next(n for n in resolved['objects'] if n['id']==grp['id'])['children']=children
    record={'group':grp['id'],'camera':geo['camera'],'source_scene_sha256':checksum(before),'visible_scene_sha256':checksum(resolved),
            'source_layers':[{'member':m,'layer':l,'source_faces':n,'base_rgb':rgb,'pigment_source':source} for m,l,n,rgb,source in lookup.values()],
            'visible_members':[n['id'] for n in children],'fully_hidden_members':[m for m,faces in by_member.items() if not faces],
            'visible_faces':rows,'depth_relations':dict(Counter(a.relation for a in prepared.depth_evidence)),
            'visibility_statistics':dict(prepared.statistics),'limits':'Only opaque visible pieces are saved as editable native paths. Rebuild from the reviewed mesh plan after changing geometry, object placement or camera.'}
    return resolved,record

def verify_saved(rows,record):
    # Do not infer from colors alone; check stable original face names, member ancestry and explicit saved source record.
    names={}
    for r in rows:names.setdefault(r['name'],[]).append(r)
    for f in record['visible_faces']:
        matches=names.get(f['name'],[])
        if len(matches)!=1:raise ValueError('Saved shared-depth face is missing or ambiguous: '+f['name'])
        r=matches[0];identity=(r.get('metadata') or {}).get('metadata',{}).get('shared_opaque_source')
        if (r['type']!='sp' or r['fill'].get('rgb')!=f['native_rgb'] or [a['name'] for a in r['parent_path']]!=[record['group'],f['member']]
              or identity!={k:f[k] for k in ('member','layer','face')}):
            raise ValueError('Saved face pigment, group or source binding changed: '+f['name'])
