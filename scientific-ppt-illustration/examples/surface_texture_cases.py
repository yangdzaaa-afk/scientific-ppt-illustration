# SPDX-License-Identifier: MIT
"""Authored material concepts and an independent source/OOXML area oracle."""
from dataclasses import asdict
from math import acos, atan2, cos, hypot, pi, radians, sin, sqrt

from oblique_tube_surface import ObliqueTube
from spatial_geometry import Camera
from surface_shading import SurfaceStyle
from surface_texture import UVMark

NS = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}


def cases():
    result = []
    for family in ('brushed-electrode','patterned-membrane','functional-fiber'):
        for variant in (1,2):
            if family == 'brushed-electrode':
                title='Axial finishing on a tubular electrode'; base='7993A3'
                radii=(.85,.85) if variant==1 else (.72,1.02)
                marks=tuple(UVMark(f'groove-{i:02}',family,
                    ((.04,v),(.96,v),(.96,v+.009),(.04,v+.009)),opacity=27)
                    for i,v in enumerate([-.03+.06*j for j in range(18)]))
            elif family == 'patterned-membrane':
                title='Finite-width bands on a membrane sleeve'; base='4E8F8A'
                radii=(.77,1.02) if variant==1 else (1.02,.77)
                slope=.23 if variant==1 else -.23
                marks=tuple(UVMark(f'band-{i:02}',family,
                    ((.04,v),(.96,v+slope),(.96,v+slope+.018),(.04,v+.018)),
                    color='E2F2E9',opacity=32) for i,v in enumerate([-.3+.14*j for j in range(11)]))
            else:
                title='Declared functional domains on a ceramic fiber'; base='B59473'; radii=(.83,.83)
                marks=[]
                for i,(u,v) in enumerate(((.12,.08),(.34,.07),(.62,.08),(.83,.08),(.14,.31),(.78,.31))):
                    marks.append(UVMark(f'domain-{i:02}',family,
                        ((u-.04,v-.026),(u+.04,v-.026),(u+.04,v+.026),(u-.04,v+.026)),
                        color='694D43',opacity=32))
                marks.append(UVMark('annular-domain',family,
                    ((.39,.27),(.65,.27),(.65,.39),(.39,.39)),
                    holes=(((.45,.30),(.45,.36),(.59,.36),(.59,.30)),),color='694D43',opacity=32))
                marks=tuple(marks)
            camera=Camera(azimuth=34 if variant==1 else -39,elevation=24 if variant==1 else 32,
                          origin=(600,335),scale=68)
            result.append({'name':f'{family}-{variant}','family':family,'variant':variant,'title':title,
                'tube':ObliqueTube(7.8,*radii),'camera':camera,
                'style':SurfaceStyle(base=base,light=(-.3,.65,1),specular=.22,shininess=32),
                'marks':marks,'scientific_scope':'authored conceptual surface marks; no measured microstructure or material property'})
    return tuple(result)


def source_record(case):
    return {k:asdict(v) if k in ('tube','camera','style') else [asdict(m) for m in v] if k=='marks' else v
            for k,v in case.items()}


def analytic(tube,camera,u,v):
    """Independent trig expansion; never SurfaceMap/tube.point/project."""
    r=tube.radius_start+u*(tube.radius_end-tube.radius_start); theta=2*pi*v
    x=tube.center[0]+tube.length*(u-.5); y=tube.center[1]+r*cos(theta); z=tube.center[2]+r*sin(theta)
    a,e=radians(camera.azimuth),radians(camera.elevation); scale=camera.scale
    point=(camera.origin[0]+scale*(x*cos(a)-z*sin(a)),
           camera.origin[1]+scale*(x*sin(a)*sin(e)+z*cos(a)*sin(e)-y*cos(e)))
    dr=tube.radius_end-tube.radius_start; slope=dr/tube.length
    normal=(-slope/sqrt(1+slope*slope),cos(theta)/sqrt(1+slope*slope),sin(theta)/sqrt(1+slope*slope))
    view=(sin(a)*cos(e),sin(e),cos(a)*cos(e))
    du=(scale*(tube.length*cos(a)-dr*sin(theta)*sin(a)),
        scale*(tube.length*sin(a)*sin(e)+dr*sin(theta)*cos(a)*sin(e)-dr*cos(theta)*cos(e)))
    dv=(-scale*2*pi*r*cos(theta)*sin(a),
        scale*2*pi*r*(cos(theta)*cos(a)*sin(e)+sin(theta)*cos(e)))
    return point,normal,du,dv,sum(x*y for x,y in zip(normal,view))


def decode_path(shape):
    """Decode saved integer path + EMU mapping and every ancestor group."""
    tr=shape.find('p:spPr/a:xfrm',NS); off,ext=tr.find('a:off',NS),tr.find('a:ext',NS)
    path=shape.find('p:spPr/a:custGeom/a:pathLst/a:path',NS)
    commands=[]
    for row in path:
        points=[]
        for point in row:
            x=(int(off.get('x'))+int(point.get('x'))*int(ext.get('cx'))/int(path.get('w')))/10160
            y=(int(off.get('y'))+int(point.get('y'))*int(ext.get('cy'))/int(path.get('h')))/10160
            for group in shape.iterancestors('{'+NS['p']+'}grpSp'):
                g=group.find('p:grpSpPr/a:xfrm',NS); o,e,co,ce=(g.find('a:'+tag,NS) for tag in ('off','ext','chOff','chExt'))
                if g.get('rot') or g.get('flipH') or g.get('flipV'):
                    raise AssertionError('benchmark oracle only accepts untranslated/uniform group axes')
                x=int(o.get('x'))/10160+(x-int(co.get('x'))/10160)*int(e.get('cx'))/int(ce.get('cx'))
                y=int(o.get('y'))/10160+(y-int(co.get('y'))/10160)*int(e.get('cy'))/int(ce.get('cy'))
            points.extend((x,y))
        commands.append(({'moveTo':'M','lnTo':'L','cubicBezTo':'C','close':'Z'}[row.tag.rsplit('}',1)[-1]],*points))
    return tuple(commands)


def _segment_distance(p,a,b):
    delta=(b[0]-a[0],b[1]-a[1]); d=delta[0]**2+delta[1]**2
    s=max(0,min(1,((p[0]-a[0])*delta[0]+(p[1]-a[1])*delta[1])/d)) if d else 0
    return hypot(p[0]-a[0]-s*delta[0],p[1]-a[1]-s*delta[1])


def inspect_mapping(xml,plan,*,dense=33):
    """Independent dense source formulas versus actual serialized native ink.

    Source clipped polygons and sampled UV edge attribution come from the plan;
    an independent Shapely intersection against original marks additionally
    checks that attribution, periodic copies, holes, back rejection and density.
    Samples are probes, not a floating point interval proof.
    """
    import json
    from lxml import etree
    from shapely.geometry import Polygon,MultiPolygon,box
    from shapely.affinity import translate
    tree=etree.fromstring(xml); shapes={s.find('p:nvSpPr/p:cNvPr',NS).get('name'):s for s in tree.findall('.//p:sp',NS)}
    vx=sin(radians(plan.camera.azimuth))*cos(radians(plan.camera.elevation))
    vy=sin(radians(plan.camera.elevation)); vz=cos(radians(plan.camera.azimuth))*cos(radians(plan.camera.elevation))
    radial=hypot(vy,vz); slope=(plan.tube.radius_end-plan.tube.radius_start)/plan.tube.length
    mid=atan2(vz,vy); half=acos((slope*vx+plan.options.min_facing*sqrt(1+slope*slope))/radial)
    domain=box(plan.options.axial_inset,(mid-half)/(2*pi),1-plan.options.axial_inset,(mid+half)/(2*pi))
    max_error=max_vertex_error=0.; native_geoms=[]; expected_piece_count=0; expected_holes=0
    for mark in plan.marks:
        original=Polygon(mark.outer,mark.holes)
        for turn in (-2,-1,0,1,2):
            clipped=translate(original,yoff=turn).intersection(domain)
            if clipped.is_empty:continue
            expected_piece_count+=1
            matching=[p for p in plan.pieces if p.mark_id==mark.mark_id and p.turn_shift==turn]
            if len(matching)!=1:raise AssertionError('missing or duplicate periodic clip piece')
            p=matching[0]
            actual=MultiPolygon([Polygon(s,hs) for s,hs in p.uv_polygons])
            if clipped.symmetric_difference(actual).area>1e-12:raise AssertionError('source UV clip mismatch')
            expected_holes+=sum(len(poly.interiors) for poly in (clipped.geoms if hasattr(clipped,'geoms') else (clipped,)))
    if expected_piece_count!=len(plan.pieces):raise AssertionError('extra clipped piece')
    for index,piece in enumerate(plan.pieces):
        name=f'Specimen / texture:{piece.mark_id}:{index}'; shape=shapes[name]
        meta=json.loads(shape.xpath('.//*[local-name()="metadata"]')[0].text)
        if meta['source_digest']!=plan.source_digest or meta['source_id']!=piece.source_id:raise AssertionError('lost provenance')
        commands=decode_path(shape); actual_rings=[]; current=[]
        for row in commands:
            if row[0]=='Z':actual_rings.append(tuple(current));current=[]
            else:current.append(row[1:])
        uv_rings=[r for s,hs in piece.sampled_uv_polygons for r in (s,*hs)]
        if len(actual_rings)!=len(uv_rings):raise AssertionError('hole/ring count differs')
        if len(commands)!=len(piece.commands):raise AssertionError('command count differs')
        for uv_ring,ring in zip(uv_rings,actual_rings):
            if len(uv_ring)!=len(ring):raise AssertionError('edge attribution count differs')
            for i,(a,b) in enumerate(zip(uv_ring,uv_ring[1:]+uv_ring[:1])):
                p0,p1=ring[i],ring[(i+1)%len(ring)]
                expected=analytic(plan.tube,plan.camera,*a)[0]
                max_vertex_error=max(max_vertex_error,hypot(expected[0]-p0[0],expected[1]-p0[1]))
                for j in range(dense):
                    s=j/(dense-1); uv=(a[0]+s*(b[0]-a[0]),a[1]+s*(b[1]-a[1]))
                    point,_,_,_,facing=analytic(plan.tube,plan.camera,*uv)
                    if facing+1e-12<plan.options.min_facing or not domain.buffer(1e-12).covers(__import__('shapely').Point(uv)):
                        raise AssertionError('back/silhouette/end guard failure')
                    max_error=max(max_error,_segment_distance(point,p0,p1))
        cursor=0
        for shell,holes in piece.sampled_uv_polygons:
            count=1+len(holes); native_geoms.append(Polygon(actual_rings[cursor],actual_rings[cursor+1:cursor+count]));cursor+=count
    if max_error>plan.options.tolerance_px+plan.options.quantization_px+1e-8:raise AssertionError('native geometric error')
    if max_vertex_error>plan.options.quantization_px+1e-8:raise AssertionError('native vertex quantization error')
    combined=MultiPolygon(native_geoms)
    if not combined.is_valid:raise AssertionError('actual native marks touch/overlap')
    pigment_area=sum(g.area for g in native_geoms)
    if abs(pigment_area-sum(p.native_screen_area for p in plan.pieces))>1e-6:raise AssertionError('native density differs')
    if expected_holes!=sum(len(g.interiors) for g in native_geoms):raise AssertionError('lost source holes')
    # Independent midpoint quadrature of the analytic projected determinant,
    # not the producer's closed-form guarded-area denominator.
    u0,v0,u1,v1=domain.bounds; area_integral=0.;nu,nv=32,1024
    for i in range(nu):
        for j in range(nv):
            _,_,du,dv,_=analytic(plan.tube,plan.camera,u0+(u1-u0)*(i+.5)/nu,v0+(v1-v0)*(j+.5)/nv)
            area_integral+=abs(du[0]*dv[1]-du[1]*dv[0])*(u1-u0)*(v1-v0)/(nu*nv)
    producer_area=dict(plan.evidence)['guarded_screen_area_px2']
    if abs(area_integral/producer_area-1)>2e-6:raise AssertionError('analytic screen density denominator differs')
    return {'edge_dense_samples':dense,'max_native_edge_error_px':max_error,'max_native_vertex_error_px':max_vertex_error,
            'pieces':len(native_geoms),'holes':expected_holes,'native_pigment_area_px2':pigment_area,
            'native_pigment_coverage':pigment_area/area_integral,'independent_guarded_area_quadrature_px2':area_integral,
            'scope':'independent source trig + UV intersection + final OOXML; finite probes, no PowerPoint pixels'}


def inspect_integrated(xml,plan,site_uv):
    """Reconstruct source body, native text frames and full C1 arrow ink."""
    from lxml import etree
    from shapely.geometry import Polygon,LineString,box
    from shapely.ops import unary_union
    tree=etree.fromstring(xml)
    named={s.find('p:nvSpPr/p:cNvPr',NS).get('name'):s for s in tree.findall('.//p:sp',NS)}
    def native_box(shape):
        t=shape.find('p:spPr/a:xfrm',NS);o,e=t.find('a:off',NS),t.find('a:ext',NS)
        x,y=int(o.get('x'))/10160,int(o.get('y'))/10160
        w,h=int(e.get('cx'))/10160,int(e.get('cy'))/10160
        return x,y,x+w,y+h
    a,e=map(radians,(plan.camera.azimuth,plan.camera.elevation))
    vx,vy,vz=sin(a)*cos(e),sin(e),cos(a)*cos(e)
    slope=(plan.tube.radius_end-plan.tube.radius_start)/plan.tube.length
    mid=atan2(vz,vy); half=acos(slope*vx/hypot(vy,vz));lo,hi=mid-half,mid+half
    lateral=Polygon([analytic(plan.tube,plan.camera,0,(lo+(hi-lo)*i/2048)/(2*pi))[0] for i in range(2049)]+
                    [analytic(plan.tube,plan.camera,1,(hi-(hi-lo)*i/2048)/(2*pi))[0] for i in range(2049)])
    cap=Polygon([analytic(plan.tube,plan.camera,1 if vx>0 else 0,i/2048)[0] for i in range(2048)])
    body=unary_union([lateral,cap])
    texts={n:box(*native_box(s)) for n,s in named.items() if s.findall('p:txBody//a:t',NS)}
    labels={n:g for n,g in texts.items() if n.startswith('annotations/labels/label:')}
    if len(labels)!=2:raise AssertionError('integrated native labels missing')
    for name,frame in labels.items():
        if frame.intersection(body).area>1e-8:raise AssertionError('native label overlaps source body: '+name)
        for other,second in texts.items():
            if name!=other and frame.intersection(second).area>1e-8:raise AssertionError('native text frames overlap: '+name+' / '+other)
    shaft=next((s for n,s in named.items() if n.endswith('concept-link/shaft')),None)
    head=next((s for n,s in named.items() if n.endswith('concept-link/head')),None)
    if shaft is None or head is None:raise AssertionError('integrated C1 arrow missing')
    points=[];current=None
    for row in decode_path(shaft):
        if row[0]=='M':current=row[1:];points.append(current)
        elif row[0]=='C':
            controls=(current,row[1:3],row[3:5],row[5:7])
            for i in range(1,257):
                t=i/256;q=1-t
                points.append(tuple(q**3*controls[0][k]+3*q*q*t*controls[1][k]+3*q*t*t*controls[2][k]+t**3*controls[3][k] for k in (0,1)))
            current=row[-2:]
        else:raise AssertionError('C1 shaft is not native cubic')
    width=int(shaft.find('p:spPr/a:ln',NS).get('w'))/10160
    ink=LineString(points).buffer(width/2+.003,quad_segs=64)
    head_ink=Polygon([r[1:] for r in decode_path(head) if r[0] in ('M','L')]).buffer(.003)
    full=unary_union([ink,head_ink])
    if full.intersection(body).area>1e-6:raise AssertionError('actual arrow ink intersects analytic body')
    for name,frame in texts.items():
        if full.intersection(frame).area>1e-6:raise AssertionError('actual arrow ink intersects native text: '+name)
    expected=analytic(plan.tube,plan.camera,*site_uv)[0]
    x0,y0,x1,y1=native_box(named['site-A']);site_error=hypot((x0+x1)/2-expected[0],(y0+y1)/2-expected[1])
    if site_error>.0001:raise AssertionError('site differs from shared source')
    return {'native_labels':len(labels),'site_error_px':site_error,'arrow_body_clearance_px':full.distance(body),
            'arrow_text_clearance_px':min(full.distance(frame) for frame in texts.values()),
            'arrow_cubic_segments':sum(r[0]=='C' for r in decode_path(shaft)),
            'oracle_scope':'independent dense analytic body, final native frames, 256 samples per native cubic plus complete head/stroke; no PowerPoint'}
