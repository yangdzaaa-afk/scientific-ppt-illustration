# SPDX-License-Identifier: MIT
"""Fine-register reviewed, axis-aligned plain strokes using multiple source cross-sections.

No OCR, label reflow, endpoint search, arrow inference or scientific data extraction.
A named group such as a level ladder is a compact selector, not a guess at identity.
"""
from copy import deepcopy
from math import ceil, floor, isfinite
import re
from PIL import Image


def _num(x):return type(x) in (int,float) and isfinite(x)


def targets(scene, selectors):
    if (not isinstance(selectors,list) or not 1<=len(selectors)<=64
            or not all(isinstance(k,str) and k for k in selectors) or len(set(selectors))!=len(selectors)):
        raise ValueError('line_profiles requires a short unique list of reviewed stroke or group IDs')
    if scene.get('connections') or not all(_num(scene['page'].get(k)) and 90<=scene['page'][k]<=5040 for k in ('width','height')):
        raise ValueError('Line profiles require a literal page, without attached scene connectors')
    selected=set(selectors);found=set();rows=[];groups=set();ignored=0;nodes=0
    def visit(items,active,style,blocked,depth):
        nonlocal ignored,nodes
        if depth>16:raise ValueError('Line profile nesting budget exceeded')
        for node in items:
            nodes+=1
            if nodes>2000:raise ValueError('Line profile scene object budget exceeded')
            ident=node['id'];chosen=ident in selected
            if chosen and (active or ident in found):raise ValueError('Overlapping or ambiguous line profile selectors')
            if chosen:found.add(ident)
            take=ident if chosen else active
            inherited={**style,**node.get('style',{})}
            uncertain=blocked or any(node.get(k) for k in ('transform','layout','native3d'))
            if node['type']=='group':
                if chosen:groups.add(ident)
                visit(node['children'],take,inherited,uncertain,depth+1)
                continue
            if not take:continue
            geom=node.get('geometry',{});cmd=geom.get('commands');width=inherited.get('line_width',1)
            rgb=inherited.get('stroke')
            if (node['type']!='path' or set(geom)!={'commands'} or not isinstance(cmd,list) or len(cmd)!=2 or
                    not all(isinstance(v,list) and len(v)==3 and v[0]==('M' if i==0 else 'L') and all(_num(x) for x in v[1:]) for i,v in enumerate(cmd))
                    or ((cmd[0][1]==cmd[1][1])==(cmd[0][2]==cmd[1][2]))
                    or inherited.get('fill','A8BBC6') is not None or not isinstance(rgb,str) or not re.fullmatch('#?[a-fA-F0-9]{6}',rgb)
                    or not _num(width) or not 0<width<=100):
                if chosen:raise ValueError('Explicit stroke must be one plain, unmarked horizontal/vertical M/L segment')
                ignored+=1;continue
            if uncertain:raise ValueError('Line profiles do not relocate transformed, layout-bound or 3D marks')
            if any(not 0<=v[1]<=scene['page']['width'] or not 0<=v[2]<=scene['page']['height'] for v in cmd):
                raise ValueError('A selected line is outside the declared page')
            rows.append((node,cmd,rgb.lstrip('#'),width,take))
            if len(rows)>256:raise ValueError('Line profile stroke budget exceeded')
    visit(scene['objects'],None,scene.get('style',{}),False,0)
    if found!=selected or groups-{r[-1] for r in rows} or not rows:raise ValueError('Each line profile selector must bind at least one reviewed eligible stroke')
    return rows,ignored


def declaration(spec,policy):
    if (spec['delivery_mode']!='Native' or policy['mode']!='preserve' or
            policy['source_look'] not in ('line_art','flat') or 'face_paint' in spec or spec.get('portable_spheres')):
        raise ValueError('line_profiles requires a reviewed flat or line-art native plan; not a combined effect')
    rows,ignored=targets(spec['scene_ir'],spec['line_profiles'])
    return {'selected_ids':spec['line_profiles'],'eligible_strokes':len(rows),'excluded_group_leaves':ignored,
            'boundary':'Only the transverse center and thickness of a supported plain rule; text, spans and arrows are not refitted.'}


def resolve(source,scene,region,selectors):
    try:import numpy as np
    except ImportError as error:raise ValueError('Source line profile measurement requires NumPy') from error
    resolved=deepcopy(scene);rows,ignored=targets(resolved,selectors)
    l,t,w,h=region;sx=w/scene['page']['width'];sy=h/scene['page']['height']
    with Image.open(source)as im:
        if im.width*im.height>16_777_216:raise ValueError('Line profiles exceed original source-pixel budget')
        rgba=im.convert('RGBA');a=np.asarray(Image.alpha_composite(Image.new('RGBA',im.size,'white'),rgba).convert('RGB'))
    audit=[]
    for node,cmd,rgb,width,selector in rows:
        horizontal=cmd[0][2]==cmd[1][2];axis=2 if horizontal else 1
        view=a if horizontal else a.transpose(1,0,2)
        perp=sy if horizontal else sx;offset=t if horizontal else l;extent=h if horizontal else w
        par=sx if horizontal else sy;origin=l if horizontal else t
        center=offset+cmd[0][axis]*perp
        start,end=sorted(origin+v[3-axis]*par for v in cmd)
        weight=width*perp
        row={'id':node['id'],'selector':selector,'decision':'kept'};audit.append(row)
        if end-start<18 or not .65<=weight<=12:
            row['reason']='too_short_or_outside_evidence_width';continue
        radius=ceil(weight/2+4)
        ii=np.arange(floor(center-radius),ceil(center+radius));ic=ii+.5
        if ii[0]<0 or ii[0]<offset or ii[-1]>=view.shape[0] or ii[-1]+1>offset+extent:
            row['reason']='insufficient_background_on_both_sides';continue
        samples=np.unique(np.linspace(start+.08*(end-start),end-.08*(end-start),49).astype(int))
        if min(samples)<0 or max(samples)>=view.shape[1]:raise ValueError('Invalid line profile sample range')
        color=np.array([int(rgb[i:i+2],16) for i in (0,2,4)])
        measured=[]
        for u in samples:
            values=view[ii,u].astype(float);ends=values[[0,1,-2,-1]];bg=np.median(ends,axis=0)
            if np.max(np.abs(ends-bg))>12:continue
            v=color-bg;den=v@v
            if den<32**2:continue
            alpha=(values-bg)@v/den
            if (alpha.min()<-.06 or not .93<=alpha.max()<=1.08
                    or np.max(np.abs(values-bg-alpha[:,None]*v))>12):continue
            alpha=np.clip(alpha,0,1)
            ink=np.flatnonzero(alpha>.06)
            if (not len(ink) or ink[0]<2 or ink[-1]>=len(ii)-2 or ink[-1]-ink[0]+1!=len(ink)
                    or (len(ink)>2 and alpha[ink[1:-1]].min()<.86)):continue
            # First moment of pixel coverage, not a binarized run count.
            thick=alpha.sum();mid=ic@alpha/thick
            if abs(mid-center)<=2.5 and .6*weight<=thick<=1.5*weight:measured.append((u,mid,thick))
        row['tested_sections']=len(samples)
        if len(measured)<.65*len(samples):
            row.update(reason='insufficient_unambiguous_sections',usable_sections=len(measured));continue
        ms=np.asarray(measured);mid,thick=np.median(ms[:,1:],axis=0)
        ok=(abs(ms[:,1]-mid)<.4)&(abs(ms[:,2]-thick)<.5);accepted=ms[ok,0]
        if (len(accepted)<.65*len(samples) or accepted.min()>start+.33*(end-start)
                or accepted.max()<end-.33*(end-start)):
            row.update(reason='sections_disagree_or_do_not_span_stroke',usable_sections=len(accepted));continue
        row.update(usable_sections=len(accepted),source_center_px=round(float(mid),5),source_width_px=round(float(thick),5))
        if abs(mid-center)<.03 and abs(thick-weight)<.03:
            row['reason']='already_matches';continue
        for v in cmd:v[axis]=round(float((mid-offset)/perp),7)
        node.setdefault('style',{})['line_width']=round(float(thick/perp),7);row['decision']='measured'
    return resolved,{'scope':'Source-image coverage on agreed perpendicular slices; no endpoint search, OCR, semantic correspondence or print-host validation.',
                     'excluded_group_leaves':ignored,'strokes':audit}
