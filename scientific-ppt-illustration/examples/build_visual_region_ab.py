# SPDX-License-Identifier: MIT
"""Strict paired native A/B: same region, texture, light, background and size.

A is the prior simple solid-plus-existing-texture baseline. B adds coordinated
plane shading/highlights and a true interior edge band. No Office is operated.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from audit_pptx import audit
from pptx import Presentation
from pptx_primitives import Canvas
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_visual import register_visual_scene
from visual_region import emit_visual_region
from procedural_texture import emit_texture
from grain_texture import GrainSpec,emit_grain
from visual_region_cases import geometry,native_domain,assert_native_visual


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False);stream.write('\n')


def pair_scene(kind,scale):
    geom,fill,_=geometry(kind)
    # Sparse, readable surface marks. Both arms use exactly these same values;
    # comparison never changes seed, pitch, width, light or geometry for B.
    pass_=geom['textures'][0]
    pass_['spacing']=38 if kind=='alloy' else 42 if kind=='composite' else 90
    pass_['width']=1.7 if kind!='ceramic' else 1.9
    if kind=='alloy':pass_['angle_degrees']=4;pass_['jitter']=.3
    if kind=='composite':pass_['fiber_length']=30;pass_['fiber_gap']=18
    geom['finish']=dict(coordinated=True,edge_width=1.5,edge_strength=.42,
        publication_scale=1,min_texture_width=.45,min_texture_pitch=4,max_texture_coverage=.14)
    geom['material'].update(specular_strength=.58 if kind=='alloy' else .20 if kind=='composite' else .34,
                            highlight_width=.20 if kind=='alloy' else .52 if kind=='composite' else .32)
    color='F7F9FA' if scale==1 else 'C7DBE6'
    return dict(schema_version=1,page=dict(width=900*scale,height=500*scale),
        parameters=dict(w=480,h=175,hole_x=185,pitch=38),objects=[
            dict(id='paper',type='rect',geometry=dict(x=0,y=0,width=900*scale,height=500*scale),style=dict(fill=color,stroke=None)),
            dict(id='title',type='text',geometry=dict(x=30*scale,y=24*scale,width=840*scale,height=46*scale,
                text=f'{kind} / solid + texture versus coordinated finish'),style=dict(font_size=20*scale,text_color='294654')),
            dict(id='surface',type='visual_region',geometry=geom,transform=dict(translate=[140*scale,180*scale],scale=1.1*scale),
                 style=dict(fill=fill,stroke=None)),
            dict(id='note',type='text',geometry=dict(x=35*scale,y=425*scale,width=830*scale,height=35*scale,
                text='Concept geometry; same texture, light, background and size. A: solid base. B: material and inner edge.'),
                style=dict(font_size=12*scale,text_color='456373'))])


def _baseline_emit(canvas,name,plan,style):
    # Only source-domain solid + the very same old native texture emitters.
    parts=[canvas.path(name+' / simple/base',plan.domain.commands,
                       (plan.material.base_rgb,plan.material.opacity))]
    for item in plan.passes:
        emitter=emit_grain if type(item.request.spec) is GrainSpec else emit_texture
        parts.append(emitter(canvas,name+' / texture/'+item.request.identity,item.plan))
    return canvas.group(name,parts)


def compile_arm(source,baseline=False):
    reference=register_visual_scene(default_registry(),PreparedGeometry).get('visual_region')
    registry=default_registry()
    if baseline:
        def prepare(geometry,context):
            p=reference.prepare(geometry,context).payload
            return PreparedGeometry(p,p.bounds,len(p.domain.commands)+sum(t.plan.path_commands for t in p.passes),
                2+sum(t.plan.shape_count for t in p.passes))
        registry.register('visual_region',prepare,_baseline_emit)
    else:registry.register('visual_region',reference.prepare,reference.emit)
    compiler=SceneCompiler(registry);prepared=compiler.prepare(source)[3]
    p=next(n.geometry.payload for n in prepared if n.identity=='surface')
    return compiler.compile(source),p


def _signature(group):
    """Canonical actual path/fill/xfrm bytes for every texture group/leaf."""
    from lxml import etree
    result=[]
    for child in group.shapes:
        if not hasattr(child,'shapes'):continue
        result.append(etree.tostring(child._element.grpSpPr))
        for shape in child.shapes:
            result.append(etree.tostring(shape._element.spPr))
    return tuple(result)


def build_pair(kind,scale,out):
    from shapely.geometry import Polygon
    from lxml import etree
    name=kind+('-full-white' if scale==1 else '-half-color')
    source=pair_scene(kind,scale)
    a,pa=compile_arm(source,True);b,pb=compile_arm(source,False)
    assert pa==pb  # Includes geometry, actual bounds, spec, light, frame, finish.
    ga,gb=a.objects['surface'],b.objects['surface']
    assert _signature(ga)==_signature(gb)
    assert etree.tostring(ga._element.grpSpPr)==etree.tostring(gb._element.grpSpPr)
    for identity in ('paper','title','note'):
        sa,sb=a.objects[identity],b.objects[identity]
        assert etree.tostring(sa._element.spPr)==etree.tostring(sb._element.spPr)
        assert getattr(sa,'text',None)==getattr(sb,'text',None)
    basea=native_domain(ga.shapes[0]);baseb=native_domain(gb.shapes[0])
    assert basea.equals_exact(baseb,0)
    independent=pb.region.as_polygon_region().to_geometry()
    assert_native_visual(gb,pb,independent)
    # Independent geometric definition of the finite edge band and its holes.
    expected=independent.difference(independent.buffer(-pb.finish.edge_width,join_style='mitre',mitre_limit=2))
    edge=next(s for s in gb.shapes if s.name.endswith('finish/inner-edge'))
    actual=native_domain(edge);allowance=max(.03,expected.length*.0015)
    error=actual.symmetric_difference(expected).area
    assert error<=allowance
    assert actual.difference(independent).area<=allowance
    reports=[]
    for arm,compiled,group in [('A',a,ga),('B',b,gb)]:
        target=out/(name+'-'+arm+'.pptx');compiled.canvas.save(target)
        restored=Presentation(target);rg=next(s for s in restored.slides[0].shapes if s.name=='surface')
        assert _signature(rg)==_signature(group)
        report=audit(target,require_native=True)
        assert not report['errors'] and not report['warnings'] and not report['media_files']
        with ZipFile(target) as archive:
            assert archive.testzip() is None
            for n in archive.namelist():
                if n.endswith(('.xml','.rels')):etree.fromstring(archive.read(n))
        roles=[s.name for s in group.shapes]
        costs=dict(shapes=1+len(group._element.xpath('.//p:sp | .//p:grpSp')),
            commands=len(group._element.xpath('.//a:path/*')),
            gradient_stops=len(group._element.xpath('.//a:gradFill/a:gsLst/a:gs')),
            material_layers=1 if arm=='A' else len(pb.material_plan.layers),
            finish_layers=0 if arm=='A' else int(pb.edge is not None),
            texture_pieces=sum(len(t.plan.pieces) for t in pb.passes),edit_roles=roles)
        reports.append(dict(arm=arm,file=target.name,sha256=digest(target),cost=costs,
            audit=dict(errors=0,warnings=0,media=0),review=dict(root='surface',
                material='surface / simple/base' if arm=='A' else 'surface / material/specular',
                inner_edge=None if arm=='A' else 'surface / finish/inner-edge',
                texture_group='surface / texture/'+pb.passes[0].request.identity)))
    source_path=out/(name+'-shared-source.json');write(source_path,source)
    evidence=dict(name=name,publication_page_scale=scale,paired_source=source_path.name,
        paired_source_sha256=digest(source_path),camera='same 2D orthographic page basis',
        comparison='A solid+native texture; B coordinated material+same texture+true inner edge',
        invariant_plan='exact dataclass equality; same region, coordinates, bounds, texture specs/seed/geometry, light and output dimensions',
        texture_native_spPr_sha256=hashlib.sha256(b''.join(_signature(ga))).hexdigest(),
        page=source['page'],background=source['objects'][0]['style']['fill'],
        material=asdict(pb.material),finish=asdict(pb.finish),bounds=pb.bounds,
        readability=[asdict(r) for r in pb.texture_report],total_texture_coverage=pb.total_texture_coverage,
        edge_oracle=dict(area_error=error,allowance=allowance,native_area=actual.area,expected_area=expected.area),
        coordinated_edit_roles=pb.edit_roles,arms=reports,
        powerpoint_render='not run',powerpoint_visual_comparison='not run',powerpoint_edit_save_reopen='not run')
    write(out/(name+'-comparison.json'),evidence)
    return evidence


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    args=parser.parse_args(argv);out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    started=perf_counter();records=[build_pair(k,s,out) for k in ('alloy','composite','ceramic') for s in (1.,.5)]
    sources=('scripts/visual_region.py','scripts/scene_visual.py','tests/test_visual_region.py',
             'examples/visual_region_cases.py','examples/build_visual_region_ab.py','references/visual-region.md')
    manifest=dict(schema='visual-region-strict-ab-v1',pairs=records,seconds=perf_counter()-started,
        source_sha256={n:digest(ROOT/n) for n in sources},
        totals=dict(pairs=len(records),pptx=len(records)*2,audit_errors=0,audit_warnings=0,media=0),
        limits='Encoded A/B invariants, not rendered appearance; PowerPoint comparison not run. Plane cues are not PBR.')
    write(out/'ab-manifest.json',manifest);print(json.dumps(manifest['totals']))
    return 0


if __name__=='__main__':raise SystemExit(main())
