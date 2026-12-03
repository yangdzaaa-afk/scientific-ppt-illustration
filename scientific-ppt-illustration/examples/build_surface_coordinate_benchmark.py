# SPDX-License-Identifier: MIT
"""Six native concept figures with independent final OOXML UV-anchor checks."""
import argparse
from dataclasses import asdict
import hashlib
import json
from math import sqrt
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'scripts'), str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from material_compiler import GeometryFrame, MaterialSpec, prepare_material, emit_material
from oblique_tube_surface import ObliqueTube, prepare_oblique_tube, emit_oblique_tube
from smooth_surface import prepare_surface, emit_surface
from surface_shading import SurfaceStyle
from pptx_primitives import Canvas
from surface_coordinate_cases import cases, oracle_point, oracle_normal, oracle_project

NS = {'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
EMU = 10160.


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)


def distance(a, b):
    return sqrt(sum((x-y)**2 for x,y in zip(a,b)))


def native_origin(shape):
    transform = shape.find('p:spPr/a:xfrm', NS)
    off, ext = transform.find('a:off', NS), transform.find('a:ext', NS)
    return tuple(float(off.get(k))/EMU for k in ('x','y')), tuple(float(ext.get(k))/EMU for k in ('cx','cy'))


def native_center(shape):
    off, ext = native_origin(shape)
    return tuple(x+w/2 for x,w in zip(off,ext))


def native_path_start(shape):
    off, ext = native_origin(shape)
    path = shape.find('p:spPr/a:custGeom/a:pathLst/a:path', NS)
    point = path.find('a:moveTo/a:pt', NS)
    return tuple(off[k]+float(point.get(axis))/float(path.get(size))*ext[k]
                 for k,(axis,size) in enumerate((('x','w'),('y','h'))))


def project_point(mapping, world):
    return world[:2] if mapping.camera is None else mapping.camera.project(world)[:2]


def draw(case):
    canvas = Canvas(1200,675)
    canvas.rect('Page background',0,0,1200,675,'F8FAFB')
    canvas.text('Title',case['title'],50,24,1100,48,27,'253C4A')
    canvas.text('Subtitle',case['subtitle'],54,82,1090,52,13,'55717E')
    mappings = {}
    for name,mapping,color in case['components']:
        mappings[name] = mapping
        geometry = mapping.geometry
        if type(geometry) is GeometryFrame:
            material = 'metal' if name == 'Catalyst surface' else 'matte-polymer'
            emit_material(canvas,name,prepare_material(geometry, MaterialSpec(material,color,contact_strength=0)))
        elif type(geometry) is ObliqueTube:
            emit_oblique_tube(canvas,name,prepare_oblique_tube(geometry,mapping.camera,style=SurfaceStyle(base=color)))
        else:
            emit_surface(canvas,name,prepare_surface(geometry,mapping.camera,style=SurfaceStyle(base=color)))
    anchors = []
    for index,(name,u,v,label,(lx,ly)) in enumerate(case['sites'],1):
        mapping = mappings[name]
        s = mapping.evaluate(u,v)
        if s.facing != 'front':
            raise AssertionError('case selected a back-facing or tangent anchor')
        radius = 4.
        marker = canvas.ellipse(f'site-{index:02}',s.projected[0]-radius,s.projected[1]-radius,2*radius,2*radius,'E3A558','FFFFFF',.8)
        marker._element.find('p:nvSpPr/p:cNvPr',NS).set('descr',json.dumps(dict(source=name,u=u,v=v,world=s.world,normal=s.normal)))
        offset = 18. if type(mapping.geometry) is GeometryFrame else .3
        tip = tuple(x+offset*n for x,n in zip(s.world,s.normal))
        projected_tip = project_point(mapping,tip)
        canvas.path(f'binding-{index:02}',(('M',*s.projected),('L',*projected_tip)),None,'9D6545',1.6)
        canvas.ellipse(f'adsorbate-{index:02}',projected_tip[0]-5,projected_tip[1]-5,10,10,'B66B58','FFFFFF',.7)
        endpoint = (lx+88,ly+32) if ly < 300 else (lx+88,ly)
        canvas.path(f'label-leader-{index:02}',(('M',*s.projected),('L',*endpoint)),None,'738C99',.85)
        canvas.text(f'functional-label-{index:02}',label,lx,ly,235,30,13,'365161')
        canvas.text(f'uv-label-{index:02}',f'(u,v) = ({u:.2f}, {v:.2f})',lx,ly+27,230,24,10,'718B96')
        # An independent finite difference supplies the final-world oracle.
        point, normal = oracle_point(mapping.geometry,u,v), oracle_normal(mapping.geometry,u,v)
        expected = oracle_project(mapping,point)
        expected_tip = oracle_project(mapping,tuple(x+offset*n for x,n in zip(point,normal)))
        if distance(s.world,point)>1e-9 or distance(s.normal,normal)>1e-7:
            raise AssertionError('source/world/frame oracle mismatch')
        inverse = mapping.inverse_world(point)
        anchors.append(dict(index=index,source=name,u=u,v=v,world=list(point),normal=list(normal),expected_projected=expected,
                            expected_tip=expected_tip,frame_u=s.frame_u,frame_v=s.frame_v,facing=s.facing,
                            inverse=asdict(inverse),forward=s.record(),offset_world=offset,label=label))
    canvas.text('Mapping note','Orange: mapped surface point   /   Rust: offset functional marker   /   Lines: explicit surface-anchored labels',55,594,1100,25,12,'5A7483')
    canvas.text('Boundary note',case['footer'],55,625,1100,27,11,'71838C')
    return canvas,anchors


def inspect_native(path, anchors):
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise AssertionError('ZIP CRC')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):
                etree.fromstring(archive.read(name))
        slide = etree.fromstring(archive.read('ppt/slides/slide1.xml'))
    shapes = {}
    for shape in slide.findall('.//p:sp',NS):
        name = shape.find('p:nvSpPr/p:cNvPr',NS).get('name')
        if name in shapes:
            raise AssertionError(f'duplicate shape name {name}')
        shapes[name] = shape
    errors = []
    for anchor in anchors:
        index = anchor['index']
        source = native_center(shapes[f'site-{index:02}'])
        tip = native_center(shapes[f'adsorbate-{index:02}'])
        start = native_path_start(shapes[f'label-leader-{index:02}'])
        binding_start = native_path_start(shapes[f'binding-{index:02}'])
        evidence = dict(index=index,site_center=source,tip_center=tip,label_leader_start=start,binding_start=binding_start,
                        site_error_px=distance(source,anchor['expected_projected']),
                        tip_error_px=distance(tip,anchor['expected_tip']),
                        leader_error_px=distance(start,anchor['expected_projected']),
                        binding_start_error_px=distance(binding_start,anchor['expected_projected']))
        if max(evidence[k] for k in ('site_error_px','tip_error_px'))>1e-4 or max(evidence[k] for k in ('leader_error_px','binding_start_error_px'))>1e-3:
            raise AssertionError(evidence)
        description = json.loads(shapes[f'site-{index:02}'].find('p:nvSpPr/p:cNvPr',NS).get('descr'))
        if description['source'] != anchor['source'] or description['u'] != anchor['u'] or description['v'] != anchor['v']:
            raise AssertionError('surface provenance changed')
        errors.append(evidence)
    report = audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:
        raise AssertionError(report)
    readback = Presentation(path)
    if len(readback.slides)!=1:
        raise AssertionError('slide count')
    # Save/reload is python-pptx, explicitly separate from PowerPoint evidence.
    return dict(anchors=errors,shapes=len(shapes),groups=len(slide.findall('.//p:grpSp',NS)),
                commands=len(slide.findall('.//a:path/*',NS)),native_audit=dict(errors=0,warnings=0,media=0),
                ZIP_CRC='pass',XML_parse='pass',Python_readback='pass')


def build(out_dir):
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True,exist_ok=False)
    start = perf_counter()
    artifacts,targets = [],[]
    for case in cases():
        canvas,anchors = draw(case)
        pptx = out_dir/(case['id']+'.pptx')
        canvas.save(pptx)
        native = inspect_native(pptx,anchors)
        reopened = Presentation(pptx)
        roundtrip = out_dir/(case['id']+'-python-reopened.pptx')
        reopened.save(roundtrip)
        roundtrip_native = inspect_native(roundtrip,anchors)
        if roundtrip_native != native:
            raise AssertionError('serialized anchor evidence changed after Python save/reopen')
        evidence = dict(case=case['id'],kind=case['kind'],anchors=anchors,native=native,
                        sources=[dict(name=name,geometry_type=type(mapping.geometry).__name__,geometry=asdict(mapping.geometry),
                                      camera=asdict(mapping.camera) if mapping.camera else None,pose=asdict(mapping.pose))
                                 for name,mapping,_ in case['components']],
                        Python_save_reopen='same native anchor evidence',PowerPoint_render='not run',PowerPoint_edit='not run')
        write(out_dir/(case['id']+'-evidence.json'),evidence)
        artifact = dict(file=pptx.name,sha256=sha(pptx),bytes=pptx.stat().st_size,native_audit=native['native_audit'],
                        anchor_count=len(anchors),shapes=native['shapes'],groups=native['groups'],path_commands=native['commands'],
                        python_reopened_file=roundtrip.name,python_reopened_sha256=sha(roundtrip),
                        maximum_marker_error_px=max(a[k] for a in native['anchors'] for k in ('site_error_px','tip_error_px')),
                        maximum_path_anchor_error_px=max(a[k] for a in native['anchors'] for k in ('leader_error_px','binding_start_error_px')),
                        maximum_anchor_error_px=max(a[k] for a in native['anchors'] for k in ('site_error_px','tip_error_px','leader_error_px','binding_start_error_px')))
        artifacts.append(artifact)
        targets.append(dict(file=str(pptx),root=case['sites'][0][0],site='site-01',offset_marker='adsorbate-01',label='functional-label-01',
                            checks=['Check mapped motifs against the visible surface and fixed camera.','Move root in a NEW COPY; attached annotations are static until regenerated.',
                                    'Move/recolor site-01 separately, save a new file and reopen; confirm native editability.'],
                            PowerPoint_render='not run',PowerPoint_native_edit='not run',PowerPoint_save_reopen='not run'))
    sources = ('scripts/surface_coordinates.py','tests/test_surface_coordinates.py','examples/surface_coordinate_cases.py',
               'examples/build_surface_coordinate_benchmark.py','references/surface-coordinates.md')
    report = dict(schema=1,kind='surface-coordinate-benchmark',anchor_count=sum(a['anchor_count'] for a in artifacts),artifacts=artifacts,
                  maximum_native_anchor_error_px=max(a['maximum_anchor_error_px'] for a in artifacts),
                  maximum_native_marker_error_px=max(a['maximum_marker_error_px'] for a in artifacts),
                  maximum_native_path_anchor_error_px=max(a['maximum_path_anchor_error_px'] for a in artifacts),
                  source_sha256={p:sha(ROOT/p) for p in sources if (ROOT/p).is_file()},
                  elapsed_seconds=perf_counter()-start,PowerPoint_render='not run',PowerPoint_native_edit='not run',PowerPoint_save_reopen='not run',
                  scope='Six conceptual figures; exact mapped coordinates with measured EMU/path serialization error, not an Office pixel or visibility guarantee.')
    write(out_dir/'powerpoint-targets.json',targets)
    write(out_dir/'benchmark-manifest.json',report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',required=True,type=Path)
    args = parser.parse_args()
    report = build(args.out_dir)
    print(json.dumps(dict(figures=len(report['artifacts']),anchors=report['anchor_count'],maximum_native_anchor_error_px=report['maximum_native_anchor_error_px'],out_dir=str(args.out_dir)),ensure_ascii=False))
