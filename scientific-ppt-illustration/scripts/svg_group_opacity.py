# SPDX-License-Identifier: MIT
"""Exact authored solid-paint isolation on the current viewport; outside substrates stay live."""
from math import isfinite
import re

BOUNDARY=('Only the visible member paints inside this isolated SVG group were resolved. Group opacity '
          'is applied once; outside substrates remain editable and visible. For member movement or to reveal '
          'a hidden source region, regenerate from the original SVG. Device-edge antialiasing can differ.')

def _solid(node):
    fill=node['style'].get('fill')
    if isinstance(fill,str):rgb,alpha=fill,1.
    elif isinstance(fill,(list,tuple)) and len(fill)==2 and type(fill[1]) in (float,int):rgb,alpha=fill[0],fill[1]/100
    else:raise ValueError('SVG object/group opacity needs a single explicit solid RGB fill, not a gradient or inferred background')
    if (not isinstance(rgb,str) or not re.fullmatch('[0-9A-Fa-f]{6}',rgb) or not 0<alpha<=1 or
            node['style'].get('stroke') is not None):
        raise ValueError('SVG compositing needs a visible solid fill without a simultaneous stroke')
    return rgb,alpha

def _apply_alpha(node,amount,alpha):
    rgb,_=_solid(node);a=alpha*amount;encoded=round(a*100000)
    if not isfinite(a) or not 0<encoded<100000:raise ValueError('Transparent SVG paint collapses to invisible/opaque at native alpha precision')
    node['style']['fill']=[rgb,encoded/1000]
    return encoded

def closed(commands):
    live=False;draw=0;nr=0
    for op,*xy in commands:
        if op=='M' and not live:live=True;draw=0
        elif op in ('L','Q','C') and live:draw+=1
        elif op=='Z' and live and draw:live=False;nr+=1
        else:return False
    return bool(nr) and not live

def single(node,amount,context,active_clip):
    if active_clip or not closed(context['commands']):
        raise ValueError('SVG object opacity on this path needs an explicit closed, unclipped fill')
    _,a=_solid(node);encoded=_apply_alpha(node,amount,a)
    node['metadata']['svg_object_opacity']={'declared':amount,'source_paint_opacity':a,'native_alpha':encoded}

def group(node,amount,contexts,ledger,*,active_clip=False):
    """Remove only opaque internal occluders; never clip against translucent paint or the external world."""
    from svg_clip import bounds
    from path_regions import prepare_native
    parts=node['children']
    if active_clip or not 1<=len(parts)<=32:raise ValueError('SVG isolated opacity supports 1..32 unclipped direct filled paths')
    boxes=[];alphas=[];contexts_=[]
    for p in parts:
        c=contexts[p['id']]
        if (p['type'] not in ('path','svg_path') or c.get('clip') or c.get('affine_stroke') or not closed(c['commands'])):
            raise ValueError('SVG isolated group needs direct, closed, unclipped native fill paths')
        _,alpha=_solid(p)
        if 'svg_object_opacity' in p['metadata']:
            obj=p['metadata']['svg_object_opacity'];alpha=obj['source_paint_opacity']*obj['declared']
        alphas.append(alpha);contexts_.append(c)
        b=bounds(c['commands'],c['matrix'])
        if not b or min(b[2]-b[0],b[3]-b[1])<.1:raise ValueError('Degenerate isolated SVG paint extent')
        boxes.append(b)
    def separated(a,b):
        return a[2]+.002<b[0] or b[2]+.002<a[0] or a[3]+.002<b[1] or b[3]+.002<a[1]
    pairs=[(i,j) for i in range(len(parts)) for j in range(i+1,len(parts)) if not separated(boxes[i],boxes[j])]
    # Do not flatten or subtract non-intersecting curved paints simply
    # because their page-axis bounds overlap. Preserve actual cubic commands.
    from svg_paint_separation import paint_envelope,disjoint
    envelopes={}; pending=[];certified=0
    curved={k for k in {k for pair in pairs for k in pair}
            if any(r[0] in ('C','Q') for r in contexts_[k]['commands'])}
    for i,j in pairs:
        if i in curved or j in curved:
            for k in (i,j):
                if k not in envelopes:envelopes[k]=paint_envelope(parts[k],contexts_[k],ledger)
            a,b=boxes[i],boxes[j]
            delta=((b[0]+b[2]-a[0]-a[2])/2,(b[1]+b[3]-a[1]-a[3])/2)
            if disjoint(envelopes[i],envelopes[j],delta,ledger):
                certified+=1
                continue
        pending.append((i,j))
    pairs=pending
    blockers={i:[] for i in range(len(parts))};regions={};polys={}
    if pairs:
        # Bounding boxes do not establish intersection. Do not replace a curve by a guessed straight outline.
        try:
            for i in sorted({k for pair in pairs for k in pair}):
                c=contexts_[i];cmd=c['commands']
                if len(cmd)>128 or sum(row[0]=='M' for row in cmd)!=1 or any(row[0] not in ('M','L','Z') for row in cmd):
                    raise ValueError('Overlapping SVG opacity bounds need one simple straight-sided closed ring per member')
                r=ledger.fill(cmd,c['matrix'],c['rule']);regions[i]=r;polys[i]=r.as_polygon_region().to_geometry()
            for i,j in pairs:
                ledger.charge('boolean_operations',1,ledger.options.max_boolean_operations)
                ledger.charge('work_vertices',regions[i].vertex_count+regions[j].vertex_count,ledger.options.max_work_vertices)
                if polys[i].relate_pattern(polys[j],'T********'):
                    if alphas[j]!=1:raise ValueError('An internally translucent upper paint overlaps another member: cannot distribute isolated group opacity without baking colors')
                    blockers[i].append(j)
        except ImportError as exc:raise ValueError('Overlapping SVG group opacity needs the existing optional planar geometry backend') from exc
    visible=[];omissions=[];clipped=0
    for i,p in enumerate(parts):
        if blockers[i]:
            reg=regions[i]
            for j in blockers[i]:
                reg=ledger.boolean('difference',reg,regions[j])
                if reg.is_empty:break
            if reg.is_empty:
                omissions.append({'scene_id':p['id'],'source_id':p['metadata'].get('source_id')});continue
            native=prepare_native(reg,min_feature=ledger.options.min_feature,max_path_commands=ledger.options.max_output_commands,budget=ledger.budget())
            ledger.charge('output_commands',len(native.commands),ledger.options.max_output_commands)
            p.update(type='path',geometry={'commands':[list(row) for row in native.commands]});clipped+=1
        ledger.charge('paint_entities',1,ledger.options.max_paint_entities)
        # alpha may already include a single child's own explicitly declared object opacity.
        encoded=_apply_alpha(p,amount,alphas[i])
        if 'svg_object_opacity' in p['metadata']:
            p['metadata']['svg_object_opacity'].update(native_alpha=encoded,composited_in_group=node['id'])
        p['metadata']['svg_isolated_paint']={'group_scene_id':node['id'],'group_source_id':node['metadata'].get('source_id'),
                'group_opacity':amount,'internal_paint_opacity':alphas[i],'native_alpha':encoded,
                'opaque_members_in_front':[parts[j]['id'] for j in blockers[i]]}
        visible.append(p)
    if not visible:raise ValueError('SVG group opacity produced no qualified visible paints')
    node['children']=visible
    record={'group_scene_id':node['id'],'group_source_id':node['metadata'].get('source_id'),'opacity':amount,
            'source_members':len(parts),'visible_members':len(visible),'clipped_visible_members':clipped,'fully_hidden_members':omissions}
    if certified:record['disjoint_curved_pairs_verified']=certified
    node['metadata']['svg_isolated_group']=record
    return record

def edit_examples(scene):
    """Use the same svg: namespaced identities as the saved native inventory; repeated use instances are ambiguous."""
    from collections import Counter
    count=Counter();candidates=[]
    def visit(node):
        meta=node.get('metadata',{});s=meta.get('source_id')
        if isinstance(s,str) and s:
            count[s]+=1
            if meta.get('svg_isolated_paint') or meta.get('svg_object_opacity'):candidates.append(s)
        for child in node.get('children',[]):visit(child)
    for n in scene['objects']:visit(n)
    return ['svg:'+s for s in candidates if count[s]==1][:3]

def verify_saved(candidate,scene):
    """Read the staged package before publishing; verify actual native paints, IDs and group membership."""
    from lxml import etree as E
    from zipfile import ZipFile
    from edit_native import N,_identity,_metadata,_local
    groups={};leaves={}
    def visit(n,anc):
        meta=n.get('metadata',{})
        if 'svg_isolated_group' in meta:groups[n['id']]=meta['svg_isolated_group']
        evidence=meta.get('svg_isolated_paint') or meta.get('svg_object_opacity')
        if evidence:leaves[n['id']]=(meta.get('source_id'),n['style']['fill'][0],evidence['native_alpha'],anc)
        for c in n.get('children',[]):visit(c,(*anc,n['id']))
    for n in scene['objects']:visit(n,())
    if not leaves:raise ValueError('No saved editable SVG opacity paint was bound')
    seen=set();seen_groups=set()
    with ZipFile(candidate) as z:
        root=E.fromstring(z.read('ppt/slides/slide1.xml'))
        for n in root.xpath('.//p:sp|.//p:grpSp',namespaces=N):
            ident=_metadata(_identity(n));key=ident.get('scene_id');meta=ident.get('metadata',{})
            if key in groups:
                if key in seen_groups or _local(n)!='grpSp' or meta.get('svg_isolated_group')!=groups[key]:raise ValueError('Saved isolated SVG group identity changed')
                seen_groups.add(key)
            if key not in leaves:continue
            source,rgb,a,anc=leaves[key];cl=n.findall('p:spPr/a:solidFill/a:srgbClr',N)
            parents=tuple(_metadata(_identity(g)).get('scene_id') for g in n.iterancestors() if g.tag=='{'+N['p']+'}grpSp')[::-1]
            if (key in seen or _local(n)!='sp' or meta.get('source_id')!=source or parents!=anc or not n.findall('p:spPr/a:custGeom/a:pathLst/a:path',N)
                    or len(cl)!=1 or cl[0].get('val')!=rgb or len(cl[0])!=1 or cl[0][0].tag!='{'+N['a']+'}alpha' or cl[0][0].get('val')!=str(a)):
                raise ValueError('Saved native SVG opacity, pigment, path or source ownership differs: '+str(key))
            seen.add(key)
    if seen!=set(leaves) or seen_groups!=set(groups):raise ValueError('Saved SVG opacity members are missing')
    return {'saved_native_alpha_verified':len(seen),'saved_isolated_groups_verified':len(seen_groups)}
