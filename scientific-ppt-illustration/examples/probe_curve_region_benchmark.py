# SPDX-License-Identifier: MIT
"""Independent dense-source geometry probe (does not call flatten_path)."""
import argparse
import hashlib
import json
from math import comb
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(ROOT/'examples'))
from lxml import etree
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union
from curve_region_cases import build_cases
import planar_geometry as planar

NS={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}


def _bezier(controls,t):
    degree=len(controls)-1
    return tuple(sum(comb(degree,index)*(1-t)**(degree-index)*t**index*point[axis]
                     for index,point in enumerate(controls)) for axis in (0,1))


def _sample(commands,segments):
    """Independent fixed-parameter Bernstein sampler for M/L/Q/C/Z fixtures."""
    result=[];points=[];current=start=None
    def finish(closed):
        nonlocal points
        if points:result.append((tuple(points),closed))
        points=[]
    for row in commands:
        op=row[0]
        if op=='M':
            finish(False);current=start=tuple(row[1:]);points=[current]
        elif op=='L':
            current=tuple(row[1:]);points.append(current)
        elif op in ('Q','C'):
            degree=2 if op=='Q' else 3
            pairs=tuple(zip(row[1::2],row[2::2]))
            controls=(current,*pairs)
            for step in range(1,segments+1):
                points.append(_bezier(controls,step/segments))
            current=pairs[-1]
        elif op=='Z':
            if current!=start:points.append(start)
            current=start;finish(True)
    finish(False)
    return tuple(result)


def _polygon(commands,n):
    runs=_sample(commands,n)
    if len(runs)!=1 or not runs[0][1]:
        raise ValueError('probe expected exactly one explicitly closed contour')
    polygon=Polygon(runs[0][0])
    if not polygon.is_valid or polygon.area<=0:
        raise ValueError('independent dense sample is not a valid polygon')
    return polygon


def _reference(spec,n):
    kind=spec['kind']
    if kind=='channel':
        center=_sample(spec['commands'],n)
        if len(center)!=1 or center[0][1]:raise ValueError('channel probe expected one open centerline')
        boundary=LineString(center[0][0]).buffer(spec['width']/2,quad_segs=32,
            cap_style='flat',join_style='round',mitre_limit=5)
        x0,y0,x1,y1=spec['bounds']
        return box(x0,y0,x1,y1).difference(boundary)
    if kind=='membrane_electrode':
        film=Polygon(_polygon(spec['film_commands'],n).exterior.coords,
                     [_polygon(spec['hole_commands'],n).exterior.coords])
        electrode=Polygon(_polygon(spec['electrode_outer_commands'],n).exterior.coords,
                          [_polygon(spec['electrode_inner_commands'],n).exterior.coords])
        return film.union(electrode)
    if kind=='multi_clip':
        base=unary_union([box(x,y,x+w,y+h) for x,y,w,h in spec['island_rectangles']])
        mask=_polygon(spec['mask_commands'],n)
        clipped=base.intersection(mask)
        cutters=[]
        for commands in spec['slot_paths']:
            runs=_sample(commands,n)
            if len(runs)!=1 or runs[0][1]:raise ValueError('slot probe expected one open centerline')
            cutters.append(LineString(runs[0][0]).buffer(spec['slot_width']/2,quad_segs=32,
                cap_style='round',join_style='round'))
        return clipped.difference(unary_union(cutters))
    raise ValueError('unknown geometry probe fixture')


def _topology(geometry):
    if geometry.is_empty:return {'islands':0,'holes':0,'components':[]}
    polygons=(geometry,) if geometry.geom_type=='Polygon' else tuple(geometry.geoms)
    if any(p.geom_type!='Polygon' for p in polygons):
        raise ValueError('independent result contains lower-dimensional geometry')
    return {'islands':len(polygons),'holes':sum(len(p.interiors) for p in polygons),
            'components':[{'area':p.area,'holes':len(p.interiors)} for p in polygons]}


def probe(manifest_path):
    manifest_path=Path(manifest_path).resolve()
    manifest=json.loads(manifest_path.read_text())
    deck=manifest_path.parent/'curve-region-benchmark.pptx'
    with ZipFile(deck) as package:
        names=package.namelist()
        slides=sorted((name for name in names if name.startswith('ppt/slides/slide') and name.endswith('.xml')),
                      key=lambda value:int(value.rsplit('slide',1)[1][:-4]))
        if len(slides)!=3:
            raise ValueError('expected exactly three benchmark slides')
        objects=[]
        for name in slides:
            root=etree.fromstring(package.read(name))
            objects.append({'slide':name,'shape_objects':len(root.xpath('//p:sp',namespaces=NS)),
                            'path_objects':len(root.xpath('//a:custGeom',namespaces=NS)),
                            'pictures':len(root.xpath('//p:pic',namespaces=NS))})
    cases=build_cases();results=[]
    for case,case_manifest in zip(cases,manifest['metrics']):
        for variant,expected in zip(case['variants'],case_manifest['variants']):
            api=planar._geometry(variant['result'].as_polygon_region())
            coarse=_reference(variant['reference_geometry'],2048)
            fine=_reference(variant['reference_geometry'],8192)
            difference=api.symmetric_difference(fine).area
            refinement=coarse.symmetric_difference(fine).area
            relative=difference/max(fine.area,1e-12)
            allowed={
                'channel':.04,
                'membrane_electrode':.015,
                'multi_clip':.055,
            }[variant['reference_geometry']['kind']]
            if not fine.is_valid or relative>allowed:
                raise ValueError(f'independent geometry mismatch for {case["name"]}/{variant["label"]}: {relative:.6g}')
            if refinement/max(fine.area,1e-12)>.002:
                raise ValueError('dense independent sample is not stable under refinement')
            results.append({'case':case['name'],'variant':variant['label'],
                'reference_kind':variant['reference_geometry']['kind'],
                'dense_samples_per_curve':8192,'reference_area':fine.area,'api_area':api.area,
                'symmetric_difference_area':difference,'relative_symmetric_difference':relative,
                'coarse_to_fine_symmetric_difference':refinement,
                'api_topology':_topology(api),'independent_topology':_topology(fine),
                'status':'pass'})
    if any(row['pictures'] for row in objects):
        raise ValueError('benchmark unexpectedly contains picture objects')
    return {'schema_version':1,'probe':'independent Bernstein samples + direct Shapely polygons/buffers',
        'probe_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'benchmark_pptx_sha256':manifest['pptx_sha256'],'slides':objects,'results':results,
        'powerpoint_verified':False,
        'limits':['Dense parameter sampling is independent of adaptive flatten_path but remains a numerical reference.',
                  'GEOS polygon overlay is finite precision; no exact-curve topology certificate is inferred.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('manifest',type=Path);args=parser.parse_args()
    result=probe(args.manifest);target=args.manifest.parent/'independent-probe.json'
    target.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    manifest=json.loads(args.manifest.read_text())
    manifest['independent_probe']={'status':'pass','path':target.name,
        'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'results':result['results']}
    args.manifest.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
    print(f'Independent dense geometric probe -> {target}')
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__=='__main__':main()
