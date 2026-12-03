# SPDX-License-Identifier: MIT
"""Deterministic conceptual surfaces and strict index/reference comparison.

These are analytic construction workloads, never measured scientific data.
Only /statistics/execution may differ between the two execution strategies.
"""
from dataclasses import asdict
import hashlib
import json

from spatial_geometry import Camera,Mesh,MeshLayer

EXCLUDED_PATHS=('/statistics/execution',)


def patches(rectangles):
    vertices=[];faces=[]
    for x0,y0,x1,y1,z in rectangles:
        start=len(vertices)
        vertices.extend((x,y,z(x,y) if callable(z) else z) for x,y in
                        ((x0,y0),(x1,y0),(x1,y1),(x0,y1)))
        faces.append(tuple(range(start,start+4)))
    return Mesh(tuple(vertices),tuple(faces))


def cases():
    result=[]
    for columns,rows in ((8,6),(12,8)):
        mesh=patches((2*c-columns,2*r-rows,2*c-columns+.8,2*r-rows+.8,.02*(r%3))
                     for r in range(rows) for c in range(columns))
        result.append((f'sparse-{columns*rows}',(MeshLayer('Separated patches',mesh,'719CAC'),),
            Camera(azimuth=0,elevation=0,origin=(600,315),scale=25),{},
            'Separated convex patches in one embedded layer; many source edges and triangle pairs.'))
    for count in (3,6):
        centers=tuple((i-(count-1)/2)*1.05 for i in range(count))
        horizontal=patches((-4.5,y-.19,4.5,y+.19,lambda x,y:.24*x) for y in centers)
        vertical=patches((x-.19,-4.5,x+.19,4.5,lambda x,y:-.27*y+.13) for x in centers)
        result.append((f'ribbons-{count}x{count}',(MeshLayer('Rising ribbons',horizontal,'719CAC'),
            MeshLayer('Falling ribbons',vertical,'BC7964')),
            Camera(azimuth=0,elevation=0,origin=(600,315),scale=48),{},
            'Intersecting slanted sheets with local depth reversals; density varies deterministically.'))
    for dense in (False,True):
        rear=MeshLayer('Rear panel',patches(((-4,-3,4,3,-1),)),'A4B5BE')
        bars=MeshLayer('Front dividers',patches(((x-.18,-3.2,x+.18,3.2,.8) for x in (-1.4,1.4))),'719CAC')
        holes=MeshLayer('Occluding squares',patches(((x-.42,y-.42,x+.42,y+.42,1.5)
            for x in (-2.7,0,2.7) for y in (-1.15,1.15))),'BC7964')
        hidden=MeshLayer('Hidden stack',patches(((-4,-3,4,3,-2+.055*i) for i in range(14 if dense else 1))),'B4C2C8')
        slab=MeshLayer('Slab clipped ribbon',patches(((-4.5,2.3,4.5,2.65,lambda x,y:x),)),'8E9C77')
        result.append(('apertures-dense' if dense else 'apertures-open',(rear,bars,holes,hidden,slab),
            Camera(azimuth=0,elevation=0,origin=(600,315),scale=61),{'depth_clip':(-2.1,1.8)},
            'Three rear islands with two holes each, a clipped sheet and fully hidden surfaces; '
            +('dense overlapping projected bounds.' if dense else 'one hidden source face.')))
    return tuple(result)


def comparable_payload(prepared):
    data=asdict(prepared)
    data['statistics']=tuple((key,value) for key,value in data['statistics'] if key!='execution')
    return data


def comparable_record(prepared):
    data=prepared.record();data['statistics']=dict(data['statistics']);data['statistics'].pop('execution',None)
    return data


def stable_hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def assert_equivalent(indexed,reference):
    if comparable_payload(indexed)!=comparable_payload(reference):
        raise AssertionError('complete dataclass payload differs outside '+str(EXCLUDED_PATHS))
    if comparable_record(indexed)!=comparable_record(reference):
        raise AssertionError('complete record differs outside '+str(EXCLUDED_PATHS))
    return {'excluded_paths':EXCLUDED_PATHS,'normalization':'none',
            'payload_sha256':stable_hash(comparable_payload(indexed)),
            'record_sha256':stable_hash(comparable_record(indexed)),
            'payload_equal':True,'record_equal':True}


def execution(prepared):return dict(dict(prepared.statistics)['execution'])


def native_xml(prepared):
    from pptx_primitives import Canvas
    from mesh_visibility import emit_opaque_scene
    canvas=Canvas(1200,675);group=emit_opaque_scene(canvas,'Indexed visibility',prepared)
    return canvas,group,canvas.slide._element.xml
