# SPDX-License-Identifier: MIT
"""Source-bound appearance controls. No subject recognition or automatic beautification."""
from __future__ import annotations

from math import atan2, cos, degrees, hypot, pi, sin
from statistics import median
from zipfile import ZipFile

from lxml import etree
from PIL import Image, ImageChops, ImageFilter

LOOKS={'unreviewed','line_art','flat','light_shading','shaded','mixed'}
EFFECTS={'gradFill','scene3d','sp3d','outerShdw','innerShdw','prstShdw','glow','reflection','softEdge'}


def contract(value=None):
    if value is None:value={}
    if not isinstance(value,dict) or set(value)-{'mode','source_look','requested_change'}:
        raise ValueError('style_policy needs mode, optional source_look, and requested_change only for explicit enhancement')
    mode=value.get('mode','preserve');look=value.get('source_look','unreviewed')
    if not isinstance(mode,str) or mode not in ('preserve','enhance') or not isinstance(look,str) or look not in LOOKS:
        raise ValueError('Use style_policy.mode preserve or enhance and a supported source_look')
    if mode=='enhance':
        instruction=value.get('requested_change')
        if not isinstance(instruction,str) or not instruction.strip() or len(instruction)>800:
            raise ValueError('Explicit enhancement requires the requested style change; never infer it from subject/role')
        return {'mode':mode,'source_look':look,'requested_change':instruction.strip()}
    if 'requested_change' in value:raise ValueError('requested_change is only valid in explicit enhancement mode')
    return {'mode':mode,'source_look':look}


def _thin_edge_blends(im, unresolved, palette):
    """Check short antialiased strokes whose centres never reach full ink."""
    # Bound work on photos. A missed pixel must still touch solid paint and
    # blend towards a second nearby, independently established solid colour.
    if unresolved.histogram()[255] > 512:
        return False
    pixels = im.load()
    columns, rows = unresolved.getprojection()
    for y, active in enumerate(rows):
        if not active:
            continue
        for x, active_column in enumerate(columns):
            if not active_column or not unresolved.getpixel((x, y)):
                continue
            base = palette.intersection(
                pixels[i, j]
                for j in range(max(0, y-2), min(im.height, y+3))
                for i in range(max(0, x-2), min(im.width, x+3))
            )
            if not any(_is_blend(pixels[x, y], a, b) and
                       _connected_ink(im, x, y, a, b) for a in base for b in palette-base):
                return False
    return True


def _connected_ink(im, x, y, base, ink):
    # A detached miniature gradient close to a solid patch is not its edge.
    frontier = seen = {(x, y)}
    pixels = im.load()
    for _ in range(8):
        step = set()
        for u, v in frontier:
            for i in range(max(0, u-1), min(im.width, u+2)):
                for j in range(max(0, v-1), min(im.height, v+2)):
                    if (i, j) in seen:
                        continue
                    if pixels[i, j] == ink:
                        return True
                    if _is_blend(pixels[i, j], base, ink):
                        step.add((i, j))
        if not step:
            break
        seen = seen | step
        frontier = step
    return False


def _is_blend(pixel, a, b):
    # Allow integer channel rounding, but require a single coverage fraction.
    axis = max(range(3), key=lambda k: abs(a[k] - b[k]))
    t = (pixel[axis] - a[axis]) / (b[axis] - a[axis])
    return 0 < t < 1 and all(abs(p - u - t*(v-u)) <= 1 for p,u,v in zip(pixel,a,b))


def _edge_only_palette(im):
    """Detect ordinary antialiasing only when *every* other pixel is edge-bound.

    Dominant-colour percentages alone would misclassify a small real shaded
    object on a white page. Larger or ambiguous images simply remain unknown.
    """
    if im.width*im.height>1_000_000:return False
    histogram=im.getcolors(maxcolors=2048)
    if not histogram:return False
    core=[]
    palette=set()
    def mask_for(c):
        diff=ImageChops.difference(im,Image.new('RGB',im.size,c))
        r,g,b=diff.split()
        return ImageChops.lighter(ImageChops.lighter(r,g),b).point([255]+[0]*255)
    for _,c in sorted(histogram,reverse=True)[:12]:
        m=mask_for(c)
        if m.filter(ImageFilter.MinFilter(3)).getbbox():
            core.append(m)
            palette.add(c)
            if len(core)>8:return False
    if len(core)<2:return False
    direct=Image.new('L',im.size);seen=direct.copy();two=direct.copy()
    for m in core:
        direct=ImageChops.lighter(direct,m)
        near=m.filter(ImageFilter.MaxFilter(5))
        two=ImageChops.lighter(two,ImageChops.darker(seen,near))
        seen=ImageChops.lighter(seen,near)
    # Non-palette pixels must lie near at least two distinct solid colours.
    unresolved = ImageChops.invert(ImageChops.lighter(direct,two))
    return not unresolved.getbbox() or _thin_edge_blends(im, unresolved, palette)


def source_style(source,policy=None):
    from reference_scene import _rgb
    pol=contract(policy)
    with Image.open(source) as im:
        # Whole-image exact check, not thumbnail/majority voting: a small
        # genuinely shaded item on a mostly white page must not be erased.
        pixels=_rgb(im);colors=pixels.getcolors(maxcolors=8)
        aa=colors is None and _edge_only_palette(pixels)
    count=len(colors) if colors is not None else None
    # A blank coordinate sheet provides no evidence for unrequested lighting.
    plain=pol['source_look'] in ('line_art','flat') or (count is not None and 1<=count<=8) or aa
    return {**pol,'exact_palette_size_if_at_most_8':count,'antialias_only_palette':aa,'plain_native_guard':pol['mode']=='preserve' and plain,
            'note':'A small exact palette can still contain drawn highlights; retain such visible patches as editable flat geometry. No chemical or material identity is inferred.'}


def inspect_native_paint(deck,policy):
    """Read actual painted shapes, not theme/master defaults or unused recipes."""
    count={}
    with ZipFile(deck) as z:
        for key in z.namelist():
            if not(key.startswith('ppt/slides/slide') and key.endswith('.xml') and '/' not in key[len('ppt/slides/'):]):continue
            root=etree.fromstring(z.read(key),etree.XMLParser(resolve_entities=False,no_network=True))
            # Primitive geometry, group effects, shape/line fills; do not
            # count theme defaults unrelated to the slide's drawing.
            for el in root.iter():
                if not isinstance(el.tag,str) or not el.tag.startswith('{http://schemas.openxmlformats.org/drawingml/2006/main}'):continue
                name=etree.QName(el).localname
                if name in EFFECTS:count[name]=count.get(name,0)+1
    if policy['plain_native_guard'] and count:
        raise ValueError('Preserve reference style: flat/line art has no continuous material effects; use solid native paths/fills instead of '+', '.join(sorted(count))+' (enhance only on explicit request)')
    if (policy['mode']=='preserve' and policy['source_look']=='light_shading'
            and (set(count)-{'gradFill'})):
        raise ValueError('Preserve reference style: gentle shading does not authorize shadow, reflection, glow or native 3D')
    from hashlib import sha256
    from pathlib import Path
    return {'checked_figure_sha256':sha256(Path(deck).read_bytes()).hexdigest(),'native_paint_counts':count,'plain_guard_applied':policy['plain_native_guard'],
            'result':'checked_native_paint_not_visual_acceptance'}


def _hex(rgb):return ''.join(f'{max(0,min(255,round(v))):02X}' for v in rgb)


def measured_sphere(item,image,style,mm_per_pixel):
    """Use a reviewed source box only. Flat/outline/linear paints, never a cast shadow."""
    from figure_reconstruction import _box
    x,y,w,h=_box(item['box_px'],[0,0,*image.size])
    cx=x+w/2;cy=y+h/2
    def sample(u,v):
        xx=max(0,min(image.width-1,round(cx+u*w/2)));yy=max(0,min(image.height-1,round(cy+v*h/2)))
        return image.getpixel((xx,yy))
    core=[(i/10,j/10,sample(i/10,j/10)) for i in range(-7,8) for j in range(-7,8) if i*i+j*j<=49]
    samples=[c for _,_,c in core];base=tuple(median(t) for t in zip(*samples))
    chans=[sorted(t) for t in zip(*samples)];n=len(samples)
    span=max(t[round(.95*(n-1))]-t[round(.05*(n-1))] for t in chans)
    receipt={'id':item['id'],'role':item.get('role',''),'source_core_channel_span':int(span)}
    # A bounded uniform-width ring is not glossy. Test independent spokes
    # against both the interior and each local outside sample; mixed line
    # work or an overlapping neighbour is not a measured uniform outline.
    ring=[]
    for j in range(24):
        u,v=cos(2*pi*j/24),sin(2*pi*j/24)
        back=sample(1.12*u,1.12*v);width=min(w,h)/2
        if width<5:continue
        runs=[(q,sample((1-q/width)*u,(1-q/width)*v)) for q in range(0,min(16,max(2,round(.33*width))))]
        valid=[(q,c) for q,c in runs if max(abs(k-b) for k,b in zip(c,base))>28 and max(abs(k-b) for k,b in zip(c,back))>28]
        if len(valid)>=1 and valid[0][0]<=1 and [q for q,_ in valid]==list(range(valid[0][0],valid[-1][0]+1)):
            ring.append((len(valid),tuple(median(col) for col in zip(*(c for _,c in valid)))))
    box={'id':item['id'],'kind':'ellipse','box_px':item['box_px'],'role':item.get('role','sphere')}
    if span<=3 and len(ring)>=19:
        width_px=median(a for a,c in ring);stroke=tuple(median(col) for col in zip(*(c for a,c in ring)))
        if (sum(abs(a-width_px)<=1 and max(abs(t-v) for t,v in zip(c,stroke))<=15 for a,c in ring)>=19
                and mm_per_pixel>0):
            # PPT strokes straddle their path. The reference annotation gives
            # its outer box, so put the stroke centre half a width inside.
            q=width_px/2;box['box_px']=[x+q,y+q,w-2*q,h-2*q]
            box.update(fill=_hex(base),stroke=_hex(stroke),width_pt=width_px*mm_per_pixel*72/25.4)
            return box,{**receipt,'appearance':'source_outline','measured_stroke_px':width_px}
    if span<=3 or style['plain_native_guard']:
        outside=[sample(1.13*cos(j*pi/12),1.13*sin(j*pi/12)) for j in range(24)]
        visible=sum(max(abs(a-b) for a,b in zip(c,base))>12 for c in outside)>=18
        box['fill']=_hex(base) if visible and span<=3 else item['fill']
        return box,{**receipt,'appearance':'flat','basis':'flat paint; no reflected light or shadow'}
    # Fit the local RGB plane on a rotationally symmetric disk. Only accept
    # coherent, near-linear ramps: chromatic boundaries, text or texture are
    # not evidence for optical highlight placement.
    coord=sum(u*u for u,v,c in core)
    dx=[sum(u*c[k] for u,v,c in core)/coord for k in range(3)]
    dy=[sum(v*c[k] for u,v,c in core)/coord for k in range(3)]
    mean=[sum(c[k] for c in samples)/n for k in range(3)]
    strongest=max(range(3),key=lambda k:hypot(dx[k],dy[k]))
    ax,ay=dx[strongest],dy[strongest];length=hypot(ax,ay)
    if length>1:
        ax/=length;ay/=length
        # DrawingML's shape-local linear gradient spans the bounding box,
        # not just the circular core used for the fit.
        physical=hypot(ax/w,ay/h);ux,uy=ax/w/physical,ay/h/physical
        reach=(abs(ux)*w+abs(uy)*h)*physical
        slopes=[ex*ax+ey*ay for ex,ey in zip(dx,dy)]
        err=sum(abs(c[k]-(mean[k]+slopes[k]*(u*ax+v*ay))) for u,v,c in core for k in range(3))/(3*n)
        if err<=max(2.5,min(6.,span*.06)):
            box['fill']={'stops':[[0,_hex([c-reach*m for c,m in zip(mean,slopes)]),100],
                                   [100,_hex([c+reach*m for c,m in zip(mean,slopes)]),100]],
                         'angle':round(degrees(atan2(uy,ux))%360,3)}
            return box,{**receipt,'appearance':'source_linear_shading','fit_mean_error':round(err,3)}
    raise ValueError(f"{item['id']}: source shading is not a simple uniform/linear paint. Review this object's visible light, shape and existing shadows, then specify an explicit matching material or native scene; do not enhance automatically.")


def resolve_objects(spec,source,size):
    """Resolve finish at the original reference positions before optional relayout."""
    from reference_scene import _rgb, select_material
    from figure_reconstruction import _box
    from edit_native import _rgb as validate_rgb
    style=source_style(source,spec.get('style_policy'))
    objects=[];decisions=[]
    raw=spec['objects'];plain=style['plain_native_guard']
    with Image.open(source) as im:
        image=_rgb(im)
        for original in raw:
            item=dict(original);kind=item.get('kind');auto=item.get('appearance') in (None,'auto')
            if kind not in ('sphere','surface'):
                objects.append(item);continue
            if not auto:
                if plain and item['appearance']!='flat':
                    raise ValueError('Preserve reference style: a polished/shaded recipe does not match flat/line art')
                if style['mode']=='preserve' and style['source_look']=='light_shading' and item['appearance']!='flat':
                    raise ValueError('Preserve reference style: use measured gentle paint instead of a material finish')
                objects.append(item);continue
            if style['mode']=='enhance':
                if item.get('appearance')=='auto':
                    dec=select_material(item,image);item['appearance']=dec['appearance'];decisions.append(dec)
            elif kind=='surface':
                # Neighbouring colours and gaps do not demonstrate shading
                # *within* individual sites. Keep the authored colour series.
                if not plain:
                    from figure_reconstruction import _surface
                    if style['source_look'] in ('light_shading','shaded'):
                        raise ValueError(f"{item['id']}: source has reviewed shading. Choose the matching per-site paint or explicit material; do not flatten an already shaded surface")
                    # The surface box spans multiple colours; inspect local
                    # interiors of *all* authored sites, never its global
                    # contrast or a few favourable samples. Occlusion/texture
                    # can make this inconclusive, so require review, not gloss.
                    for idx,site in enumerate(_surface(item)):
                        if idx>=1400:raise ValueError('Large unreviewed surface: specify a reviewed matching appearance')
                        x,y,w,h=_box(site['box_px'],[0,0,*size])
                        samples=[image.getpixel((max(0,min(image.width-1,round(x+w*u))),
                                                  max(0,min(image.height-1,round(y+h*v)))))
                                 for u,v in ((.50,.50),(.28,.5),(.72,.5),(.5,.28),(.5,.72),(.35,.35),(.65,.65))]
                        if any(max(c)-min(c)>5 for c in zip(*samples)):
                            raise ValueError(f"{item['id']}: nonuniform paint within site {site['id']}. Review its existing shading or occlusion; do not automatically flatten or polish the array")
                item['appearance']='flat'
                decisions.append({'id':item['id'],'appearance':'flat','basis':'plain source or uniform visible site interiors; colours between sites do not imply optical shading'})
            else:
                if set(item)-{'id','kind','role','box_px','fill','appearance'}:
                    raise ValueError('Invalid automatic reference sphere fields')
                validate_rgb(item.get('fill'),'sphere')
                x,y,w,h=_box(item['box_px'],[0,0,*size])
                if abs(w-h)>1e-7:raise ValueError('Use a square box for a sphere')
                width=spec.get('width_mm',0);region=spec.get('region_px',[0,0,*size])
                item,dec=measured_sphere(item,image,style,width/region[2] if type(width) in (int,float) and width>0 else 0)
                decisions.append(dec)
            objects.append(item)
    resolved=dict(spec,objects=objects)
    if style['mode']=='preserve' and 'particle_fields' in spec:
        fields=spec['particle_fields']
        if not isinstance(fields,list) or not all(isinstance(f,dict) for f in fields):raise ValueError('Invalid particle_fields')
        resolved['particle_fields']=[{**f,'appearance':('flat' if f.get('appearance') in (None,'auto') else f['appearance'])} for f in fields]
        if plain and any(f['appearance']!='flat' for f in resolved['particle_fields']):
            raise ValueError('Preserve reference style: particle fields in flat/line art require flat fills')
    return resolved,{'materials':decisions,'style_policy':style}

def bind_enhancement_request(policy,request):
    """The manifest must not smuggle an old enhancement instruction into a preserve request."""
    from reference_finish_intent import check_bound
    check_bound(contract(policy),request)


def check_reviewed_scene_look(node,policy):
    """Early guidance for known effects. Emitted XML is checked independently."""
    if policy['mode']!='preserve':return
    authored=node.get('metadata',{})
    if not isinstance(authored,dict):raise ValueError('Scene node metadata must be a map')
    look=authored.get('reference_look',policy['source_look'])
    if not isinstance(look,str) or look not in LOOKS:
        raise ValueError('Node metadata.reference_look must be a supported source_look')
    flat=policy['plain_native_guard'] or look in ('flat','line_art')
    if not flat and look!='light_shading' and policy['source_look']!='light_shading':return
    kind=node['type']
    geometry=node.get('geometry') or {}
    if flat and kind=='optical_vessel' and (not isinstance(geometry,dict) or not isinstance(geometry.get('flat_window'),dict)):
        raise ValueError('Preserve the flat local pane: use a reviewed flat_window or plain native paths, not optical highlights and a contact shadow')
    if flat and kind=='oblique_tube' and (not isinstance(geometry,dict) or not isinstance(geometry.get('appearance'),dict) or geometry['appearance'].get('mode')!='flat'):
        raise ValueError('Preserve reference style: flat frustum requires explicit flat appearance; do not add shaded strips')
    if (flat and kind=='mesh_scene' and isinstance(geometry,dict) and 'porous_shell' in geometry
            and (type(geometry.get('ambient')) not in (int,float) or geometry['ambient']!=1)):
        raise ValueError('Preserve reference style: flat profiled shells require literal ambient=1 (no facet shading)')
    flat_sites=False
    if kind=='projected_surface':
        from scene_projected_surface import flat_site_mode
        flat_sites=flat_site_mode(geometry)
    if (node.get('native3d') or kind in ('sphere_material','planar_shadows','shadow_feather') or (kind=='projected_surface' and not flat_sites)
            or (flat and isinstance((node.get('style') or {}).get('fill'),dict))):
        raise ValueError(f"Preserve reference style: node {node['id']} asks for a material effect not present in the declared plain/gentle treatment; use matching native paths and fills")


def reviewed_enhancement_candidate(request):
    """Discovery hint only: a quoted, affirmative *new* finish still needs a reviewed plan."""
    from reference_finish_intent import changes
    return "；".join(changes(request)) or None
