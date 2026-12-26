# SPDX-License-Identifier: MIT
"""Bind a named saved optical vessel to RGB-only, hash-guarded local edits.

These are displayed colours, not evidence of chemical identity. A generic
PowerPoint ForeColor call can erase stop alpha; do not use it or regenerate.
"""
import math
import re



def requested_edit(text):
    # A complete, single-purpose instruction. Do not interpret requests to
    # inspect, redraw or also change level/geometry as permission to recolor.
    known = r'(?:玻璃(?:的)?透明度|玻璃|电极(?:顺序)?|其他对象|其它对象)'
    protect = r'(?:[，,]\s*(?:保留|保持)'+known+r'(?:(?:和|与|、)'+known+r')*(?:均)?不变)?'
    seen=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)第([1-9]\d{0,3})页[“"]([^”"\n]{1,128})[”"](?:里|中|内)(?:的)?无遮挡(?:电解液|液体)(?:的)?可见色从\s*#([0-9A-Fa-f]{6})\s*(?:改成|改为|换成)\s*#([0-9A-Fa-f]{6})'+protect+r'[。.]?\s*',text)
    if seen:return {'slide':int(seen[1]),'vessel':seen[2],'visible_from_rgb':seen[3].upper(),'rgb':seen[4].upper()}
    m=re.fullmatch(r'\s*(?:请)?(?:只)?(?:把|将)?\s*(?:第([1-9]\d{0,3})页(?:的)?)?\s*'
                   r'(?:[“"]([^”"\n]{1,128})[”"](?:里|中|内)(?:的)?)?\s*'
                   r'(?:电解液|液体)(?:的?(?:颜色|色调))?\s*(?:改成|改为|设为|换成)\s*#([0-9a-fA-F]{6})\s*'
                   +protect+r'[。.]?\s*',text)
    if m:return {'slide':int(m[1]) if m[1] else None,'vessel':m[2],'rgb':m[3].upper()}
    return None


def bind_saved_liquid(source,edit):
    """Recognize the two authored optical plan formats, never arbitrary drawings."""
    from edit_native import read_inventory
    from optical_layers import liquid_palette
    inv=read_inventory(source,slide=edit['slide'])
    if not edit['vessel'] or len(inv['slides'])!=1:
        raise ValueError('Specify one slide and one quoted optical vessel name or semantic ID; no deck was changed')
    slide=inv['slides'][0];rows=slide['shapes']
    groups=[r for r in rows if r['group'] and
            (r['name']==edit['vessel'] or edit['vessel'] in r.get('semantic_ids',[]))]
    if len(groups)!=1:raise ValueError('Optical vessel is absent or ambiguous; no shape was selected by appearance')
    group=groups[0];meta=group['metadata'].get('metadata',{})
    keys=('optical_source_sha256','optical_plan_sha256')
    if (not isinstance(meta,dict) or any(not isinstance(meta.get(k),str) or not re.fullmatch('[0-9a-f]{64}',meta[k]) for k in keys)):
        raise ValueError('Vessel lacks an authored optical layer plan; use a reviewed local edit')
    layers={}
    for row in rows:
        parent=row['parent_path']
        if not parent or parent[-1]['shape_id']!=group['shape_id']:continue
        leaf=row['metadata'].get('metadata',{})
        if (not isinstance(leaf,dict) or row['type']!='sp' or any(leaf.get(k)!=meta[k] for k in keys)
                or not isinstance(leaf.get('optical_role'),str) or leaf['optical_role'] in layers):
            raise ValueError('Mixed, duplicate or unregistered optical layers; keep the saved file unchanged')
        layers[leaf['optical_role']]=row
    def need(role):
        if role not in layers:raise ValueError('Missing optical layer: '+role)
        return layers[role]
    def stations(role,positions):
        fill=need(role)['fill'];st=fill.get('stops',[])
        if (fill['type']!='gradFill' or [s['position'] for s in st]!=positions
                or any(s['opacity'] is None or not s['rgb'] for s in st)):
            raise ValueError('Unrecognized native optical gradient or transforms: '+role)
        return st
    if any(r.startswith('liquid_') and r not in ('liquid_bulk','liquid_surface','liquid_front') for r in layers):
        raise ValueError('Unknown liquid component; refusing partial recolor')
    evidence=meta.get('evidence')
    if not isinstance(evidence,dict):raise ValueError('Optical recipe evidence missing')
    if evidence.get('appearance')=='source_flat_window':
        from optical_flat_window import change
        page=slide['slide'];ops,roles=change(layers,meta,evidence,edit,page)
        return _binding(inv,edit,page,group,layers,roles,ops)
    if 'visible_from_rgb' in edit:
        raise ValueError('The gradient optical recipe has no single unobstructed visible colour; do not substitute its base RGB')
    top_alpha,bottom_alpha=[evidence.get('liquid_'+k+'_alpha') for k in ('top','bottom')]
    if any(type(a) not in (int,float) or not math.isfinite(a) or not 0<=a<=1 for a in (top_alpha,bottom_alpha)):
        raise ValueError('Optical recipe opacity evidence missing')
    projection=evidence.get('projection')
    cylinder=(projection=='front orthographic cylinder with elliptical caps')
    if (not cylinder and projection!='front orthographic flat window') or (('liquid_surface' in layers)!=cylinder):
        raise ValueError('Only intact cylinders and flat observation windows with liquid are supported')
    anchors=meta.get('anchors',{})
    try:
        top,base,surface=[anchors[k][1] for k in ('mouth','bottom','surface')]
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in (top,base,surface)) or base<=top:
            raise ValueError
        if 'source_liquid_level' in meta:
            level=meta['source_liquid_level']
            if type(level) not in (int,float) or not math.isfinite(level) or not 0<level<=1:raise ValueError
            # Check original level against the independently stored page anchors;
            # this is a floating-point envelope, never an opacity/colour tolerance.
            ulp=max(math.ulp(float(v)) for v in (top,base,surface,base-top))
            if abs((base-level*(base-top))-surface)>8*ulp:raise ValueError
        else:level=round((base-surface)/(base-top),12)
        if not 0<level<=1:raise ValueError
    except (TypeError,KeyError,IndexError,ValueError) as e:raise ValueError('Invalid original liquid level anchors') from e
    # Only display colour is geometry-dependent here; never rewrite positions,
    # transparency, scientific levels, electrodes or original plan provenance.
    shadow=stations('contact_shadow',[0,50000,100000])
    if len({s['rgb'] for s in shadow})!=1:raise ValueError('Original optical edge pigment is ambiguous')
    edge=shadow[0]['rgb']
    bulk=stations('liquid_bulk',[0,55000,100000])
    before=liquid_palette(bulk[0]['rgb'],level,edge);after=liquid_palette(edit['rgb'],level,edge)
    recipes={'liquid_bulk':([0,55000,100000],('base','base','depth')),
             'liquid_front':([0,100000],('base','depth'))}
    if cylinder:recipes['liquid_surface']=([0,55000,100000],('light','base','depth'))
    authored_alpha={'liquid_bulk':(top_alpha,(top_alpha+bottom_alpha)/2,bottom_alpha),
                    'liquid_front':(top_alpha*.18,min(.25,bottom_alpha*.28)),
                    'liquid_surface':(.40,.24,.42)}
    ops=[]; page=slide['slide']
    for role,(positions,keys_) in recipes.items():
        stops=stations(role,positions)
        if [s['rgb'] for s in stops]!=[before[k] for k in keys_]:
            raise ValueError('Liquid colours differ from the native recipe; preserve manual changes and inspect individual stops')
        # Keep custom translucent stops. A fully opaque station where the
        # recipe promises translucency may already have lost its explicit
        # alpha in Office: do not silently certify or invent a replacement.
        if any(s['opacity']==100 and round(expected*100000)<100000 for s,expected in zip(stops,authored_alpha[role])):
            raise ValueError('Liquid has an opaque or missing alpha station; confirm its intended opacity separately')
        ops.append({'slide':page,'shape_id':need(role)['shape_id'],
                    'gradient_stops':[{'index':s['index'],'rgb':after[k]} for s,k in zip(stops,keys_)]})
    meniscus=need('meniscus')
    if (meniscus.get('line') or {}).get('rgb')!=before['meniscus']:
        raise ValueError('Liquid meniscus colour differs from the native recipe; preserve manual changes')
    ops.append({'slide':page,'shape_id':meniscus['shape_id'],'line_rgb':after['meniscus']})
    roles=[*recipes,'meniscus']
    return _binding(inv,edit,page,group,layers,roles,ops)


def _binding(inv,edit,page,group,layers,roles,ops):
    targets=[{'shape_id':layers[role]['shape_id'],'role':role,'semantic_id':layers[role].get('semantic_id'),
              'name':layers[role]['name']} for role in roles]
    return {'operations':ops,'source_sha256':inv['source_sha256'],'parameters':{**edit,'slide':page},
            'group':{'shape_id':group['shape_id'],'name':group['name'],'semantic_id':group.get('semantic_id')},
            'targets':targets,'target_count':len(targets)}


def operations_for(source,edit):
    """RGB-only edit list and source digest; binding also powers read-only discovery."""
    b=bind_saved_liquid(source,edit)
    return b['operations'],b['source_sha256']
