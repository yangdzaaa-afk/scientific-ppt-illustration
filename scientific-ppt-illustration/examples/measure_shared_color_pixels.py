# SPDX-License-Identifier: MIT
"""Measure actual PowerPoint seam profiles at saved native partition boundaries.

Paired page geometry must be identical. This is a finite rendered regression
measurement, not an inference about Office's gradient interpolation model.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
import sys
import re
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from build_curve_scene_benchmark import native_path,native_text_box


def inspect(path):
    from lxml import etree
    from shapely.geometry import LineString,Polygon,box
    from shapely.ops import unary_union
    ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
        'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
    with ZipFile(path) as archive:
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        presentation=etree.fromstring(archive.read('ppt/presentation.xml'))
    size=presentation.find('p:sldSz',ns)
    width,height=float(size.get('cx'))/10160,float(size.get('cy'))/10160
    edges=[];outlines=[];exclusions=[];roles=[];domains=[];unchanged=[]
    def outer(rows):
        points=[];current=None
        for row in rows:
            if row[0]=='M':
                if points:break
                current=row[1];points.append(current)
            elif row[0]=='L':current=row[1];points.append(current)
            elif row[0]=='C':
                c=(current,*row[1:])
                for i in range(1,129):
                    t=i/128;q=1-t
                    points.append(tuple(q**3*c[0][k]+3*q*q*t*c[1][k]+3*q*t*t*c[2][k]+t**3*c[3][k] for k in (0,1)))
                current=row[-1]
            elif row[0]=='Z':break
        return Polygon(points)
    for shape in root.findall('.//p:sp',ns):
        name=shape.find('p:nvSpPr/p:cNvPr',ns).get('name')
        if ' / lateral-underlay ' in name:
            outlines.append(outer(native_path(shape)[0]));continue
        if ' / lateral-gradient-' in name or ' / shared-field-' in name:
            roles.append(name);rows,_=native_path(shape);domain=outer(rows)
            if not domain.is_valid or domain.area<=0:raise ValueError('unsupported sampled field domain')
            domains.append(domain);first=current=None
            for row in rows:
                if row[0]=='M':first=current=row[1]
                elif row[0]=='L':
                    if hypot(*(a-b for a,b in zip(current,row[1])))>5:edges.append((current,row[1],name.split(' / ')[0]))
                    current=row[1]
                elif row[0]=='C':current=row[-1]
                elif row[0]=='Z':
                    if hypot(*(a-b for a,b in zip(current,first)))>5:edges.append((current,first,name.split(' / ')[0]))
                    break  # Later subpaths are explicit seam covers, not partition edges.
            continue
        # The comparison changes only the lateral paint representation. Keep
        # cap geometry, annotations, frames, background and style fixed. Native
        # numeric ids and the cap's generated layer-count suffix are incidental.
        stable_name=re.sub(r'( / near-end-face) \d+$',r'\1',name)
        body=deepcopy(shape.find('p:txBody',ns))
        if name=='A/B mode' and body is not None:
            text_nodes=body.findall('.//a:t',ns)
            if len(text_nodes)!=1 or text_nodes[0].text not in ('A / frozen legacy','B / shared encoded field'):
                raise ValueError('unsupported A/B caption')
            text_nodes[0].text='A/B lateral color representation'
        canonical=lambda node:etree.tostring(node,method='c14n') if node is not None else None
        unchanged.append((stable_name,canonical(shape.find('p:spPr',ns)),canonical(body),native_text_box(shape)))
        try:frame=native_text_box(shape)
        except (AttributeError,TypeError):continue
        if (frame[2]-frame[0])*(frame[3]-frame[1])>.75*width*height:continue
        exclusions.append(box(*frame))
    internal=[]
    for i,(a,b,owner) in enumerate(edges):
        dx,dy=b[0]-a[0],b[1]-a[1];length=hypot(dx,dy);ux,uy=dx/length,dy/length
        for c,d,other_owner in edges[i+1:]:
            if owner!=other_owner:continue
            ex,ey=d[0]-c[0],d[1]-c[1];other_length=hypot(ex,ey)
            # Intersect the projected collinear intervals instead of requiring
            # complete endpoint equality: one side can have a T junction.
            if (dx*ex+dy*ey)>=0 or abs(dx*ey-dy*ex)/(length*other_length)>1e-5:continue
            if max(abs((p[0]-a[0])*uy-(p[1]-a[1])*ux) for p in (c,d))>.015:continue
            projected=[(p[0]-a[0])*ux+(p[1]-a[1])*uy for p in (c,d)]
            start,stop=max(0,min(projected)),min(length,max(projected))
            if stop-start>5:
                internal.append(((a[0]+start*ux,a[1]+start*uy),(a[0]+stop*ux,a[1]+stop*uy)))
    # Dissolve exact duplicates and split intersecting segments into explicit
    # boundaries. The finite .015px native-rounding admission remains separate
    # from the raster residual and is not a continuous topology guarantee.
    if internal:
        lines=unary_union([LineString(edge) for edge in internal])
        pieces=[lines] if lines.geom_type=='LineString' else list(lines.geoms)
        internal=[(tuple(line.coords[0]),tuple(line.coords[-1])) for line in pieces if line.length>5]
    return {'width':width,'height':height,'edges':internal,'outlines':outlines,'exclusions':exclusions,
            'domains':domains,'unchanged':unchanged,
            'cost':{'shapes_including_groups':len(root.findall('.//p:sp',ns))+len(root.findall('.//p:grpSp',ns)),
                    'path_commands':len(root.findall('.//a:path/*',ns)),
                    'gradient_stops':len(root.findall('.//a:gradFill/a:gsLst/a:gs',ns)),
                    'gradient_regions':len(roles)}}


def compare(a_pptx,b_pptx,a_png,b_png):
    import numpy as np
    from PIL import Image
    from shapely.geometry import Point
    from shapely.ops import unary_union
    a,b=inspect(a_pptx),inspect(b_pptx)
    if (a['width'],a['height'])!=(b['width'],b['height']):raise ValueError('A/B page sizes differ')
    images=[np.asarray(Image.open(p).convert('RGB'),dtype=float) for p in (a_png,b_png)]
    if images[0].shape!=images[1].shape:raise ValueError('A/B raster sizes differ')
    ph,pw=images[0].shape[:2];sx,sy=pw/a['width'],ph/a['height']
    if abs(sx/sy-1)>.005:raise ValueError('unexpected nonuniform page raster scale')
    a_body,b_body=unary_union(a['outlines']),unary_union(b['outlines'])
    outline_difference=a_body.hausdorff_distance(b_body)
    if outline_difference>.02:raise ValueError('A/B outer geometry differs by more than .02 logical px')
    if a['unchanged']!=b['unchanged']:raise ValueError('A/B non-target geometry, text, frames or styles differ')
    domains=[unary_union(arm['domains']) for arm in (a,b)]
    domain_checks=[]
    for domain,underlay in zip(domains,(a_body,b_body)):
        area=domain.symmetric_difference(underlay).area
        allowance=.02*underlay.length+.001
        outside=domain.difference(underlay.buffer(.02)).area
        missing=underlay.difference(domain.buffer(.02)).area
        # Narrow native micro-gaps can create long interior boundaries. Check
        # actual set coverage with a .02px dilation, not GEOS's boundary-vertex
        # Hausdorff distance, which treats such holes as a large displacement.
        if max(outside,missing)>1e-6 or area>allowance:raise ValueError('actual field coverage differs from the native body')
        domain_checks.append({'outside_area_after_002px_dilation':outside,'missing_area_after_002px_dilation':missing,
                              'symmetric_difference_area_px2':area,'area_allowance_px2':allowance})
    if max(domains[0].difference(domains[1].buffer(.02)).area,
           domains[1].difference(domains[0].buffer(.02)).area)>1e-6:raise ValueError('A/B actual field coverage differs')
    body=a_body.intersection(b_body)
    # The complete +/-6px profile plus bilinear support must avoid overlays.
    masks=unary_union(a['exclusions']+b['exclusions']).buffer(8/sx)
    edges=[]
    for edge in a['edges']+b['edges']:
        p,q=edge
        if any(min(max(hypot(p[0]-r[0],p[1]-r[1]),hypot(q[0]-s[0],q[1]-s[1])),
                   max(hypot(p[0]-s[0],p[1]-s[1]),hypot(q[0]-r[0],q[1]-r[1])))<.02 for r,s in edges):continue
        edges.append(edge)
    def pixel(im,p):
        x,y=p[0]*sx-.5,p[1]*sy-.5
        x0,y0=int(np.floor(x)),int(np.floor(y));fx,fy=x-x0,y-y0
        if not 0<=x0<pw-1 or not 0<=y0<ph-1:raise ValueError('sample leaves image')
        return ((1-fx)*(1-fy)*im[y0,x0]+fx*(1-fy)*im[y0,x0+1]
                +(1-fx)*fy*im[y0+1,x0]+fx*fy*im[y0+1,x0+1])
    outside=np.array([-6.,-4.,-3.,3.,4.,6.]);inside=np.array([-1.,-.5,0.,.5,1.])
    rows=[];isolated=[]
    from shapely.geometry import LineString
    for index,(p,q) in enumerate(edges):
        dx,dy=q[0]-p[0],q[1]-p[1];length=hypot(dx,dy)
        normal=(-dy/length,dx/length)
        for fraction in np.linspace(.12,.88,17):
            center=(p[0]+fraction*dx,p[1]+fraction*dy);point=Point(center)
            if not body.covers(point) or point.distance(body.boundary)<9/sx or masks.covers(point):continue
            def at(t):return center[0]+normal[0]*t/sx,center[1]+normal[1]*t/sy
            scores=[]
            for image in images:
                # Fit only the surrounding natural color trend; the central
                # +/-1 pixel band is held out to reveal a dark seam or jump.
                surrounding=np.array([pixel(image,at(t)) for t in outside])
                coefficients=np.polynomial.polynomial.polyfit(outside,surrounding,2)
                trend=np.array([np.polynomial.polynomial.polyval(t,coefficients) for t in inside])
                actual=np.array([pixel(image,at(t)) for t in inside])
                scores.append(float(np.max(np.sqrt(np.mean((actual-trend)**2,axis=1)))))
            rows.append({'edge':index,'page_point':center,'A':scores[0],'B':scores[1]})
            # The trend window must avoid every nonparallel neighbor boundary.
            # Corresponding A/B edges may differ by native rounding; nearby
            # parallel copies are the same seam rather than a second crossing.
            crosses=False
            for other_start,other_end in edges:
                odx,ody=other_end[0]-other_start[0],other_end[1]-other_start[1]
                other=LineString((other_start,other_end));gap=point.distance(other)
                parallel=abs(dx*ody-dy*odx)/(length*hypot(odx,ody))<1e-5
                if parallel and gap<.02:continue
                if LineString((at(-7),at(7))).intersects(other) or gap<1/sx:
                    crosses=True;break
            if not crosses:isolated.append(rows[-1])
    if not rows:raise ValueError('no unmasked paired seam samples')
    result={}
    for arm in ('A','B'):
        values=np.array([r[arm] for r in rows])
        result[arm]={'median':float(np.median(values)),'p95':float(np.percentile(values,95)),
                     'maximum':float(values.max()),'native_cost':a['cost'] if arm=='A' else b['cost']}
    result['p95_reduction_fraction']=1-result['B']['p95']/result['A']['p95'] if result['A']['p95'] else None
    result['outer_native_outline_hausdorff_px']=outline_difference
    result['outer_native_symmetric_difference_area_px2']=a_body.symmetric_difference(b_body).area
    result['admission']={'actual_field_coverage':domain_checks,'non_target_geometry_text_frames_styles':'exact native XML and decoded global-frame equality; only two declared A/B captions and cap-count suffix normalized',
        'straight_partition_boundaries':'all reverse-oriented collinear overlaps longer than 5 logical px, including T junctions; .015px line-distance window',
        'scope':'finite 128-point-per-cubic coverage admission, not an analytic continuous topology proof'}
    result['isolated_sample_count']=len(isolated)
    result['isolated_profiles']={}
    for arm in ('A','B'):
        values=np.array([r[arm] for r in isolated])
        result['isolated_profiles'][arm]=({'median':float(np.median(values)),
            'p95':float(np.percentile(values,95)),'maximum':float(values.max())} if len(values) else None)
    ia,ib=(result['isolated_profiles'][arm] for arm in ('A','B'))
    result['isolated_p95_reduction_fraction']=1-ib['p95']/ia['p95'] if ia and ia['p95'] else None
    result['sample_count']=len(rows);result['partition_edges_A']=len(a['edges']);result['partition_edges_B']=len(b['edges'])
    result['method']='Paired union of decoded native straight internal boundaries, excluding text/other-object boxes by 8 raster px and outer contour by 9px; quadratic RGB trend from +/-3,4,6 raster px; central +/-1px held-out RMS color residual. Overall neighborhood residual and a separately filtered subset with no other partition crossing the +/-7px profile are reported.'
    result['units']='RGB levels / 255; finite actual raster regression measurement, not global or interpolator calibration'
    result['samples']=rows
    result['inputs']={k:{'name':Path(p).name,'sha256':sha256(Path(p).read_bytes()).hexdigest()}
                      for k,p in [('A_pptx',a_pptx),('B_pptx',b_pptx),('A_png',a_png),('B_png',b_png)]}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('a-pptx','b-pptx','a-png','b-png','out'):parser.add_argument('--'+key,type=Path,required=True)
    args=parser.parse_args();result=compare(args.a_pptx,args.b_pptx,args.a_png,args.b_png)
    with args.out.open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k not in ('samples','inputs','method','units')}))


if __name__=='__main__':main()
