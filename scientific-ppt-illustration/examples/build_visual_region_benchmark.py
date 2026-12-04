# SPDX-License-Identifier: MIT
"""Build seven native Scene IR figures and independent final-XML evidence."""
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
from scene_compiler import SceneCompiler,PreparedGeometry,default_registry
from scene_visual import register_visual_scene
from visual_region_cases import cases,independent_domains,assert_native_visual

SOURCES=('scripts/visual_region.py','scripts/scene_visual.py','tests/test_visual_region.py',
         'examples/visual_region_cases.py','examples/build_visual_region_benchmark.py','references/visual-region.md')


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path,value):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.write('\n')


def build(case,out):
    from lxml import etree
    source=case['scene']
    c=SceneCompiler(register_visual_scene(default_registry(),PreparedGeometry))
    # Source as well as all derived plans are explicit; no retained mutable
    # preparation state is needed by the second full compile.
    nodes=c.prepare(source)[3]
    compiled=c.compile(source)
    domains=independent_domains(source)
    pptx=out/(case['name']+'.pptx')
    compiled.canvas.save(pptx)
    reopened=Presentation(pptx)
    evidence=[];reviews=[]
    for node in nodes:
        if node.kind!='visual_region':continue
        plan=node.geometry.payload
        group=compiled.objects[node.identity]
        before=assert_native_visual(group,plan,domains[node.identity])
        restored=next(s for s in reopened.slides[0].shapes if s.name==node.identity)
        if before!=assert_native_visual(restored,plan,domains[node.identity]):
            raise AssertionError('serialized native readback evidence changed')
        evidence.append(dict(id=node.identity,source_digest=plan.source_digest,
            region=asdict(plan.region),material_frame=asdict(plan.material_plan.frame),
            material=asdict(plan.material),texture_requests=[dict(id=p.identity,spec=asdict(p.spec)) for p in plan.textures],
            finish=asdict(plan.finish),texture_readability=[asdict(r) for r in plan.texture_report],
            total_texture_coverage=plan.total_texture_coverage,edit_roles=plan.edit_roles,
            cost=asdict(plan.cost),bounds=plan.bounds,native=before))
        leaves=[shape for item in group.shapes if hasattr(item,'shapes') for shape in item.shapes]
        reviews.append(dict(file=pptx.name,root=node.identity,material_leaf=node.identity+' / material/specular',
            texture_leaf=leaves[len(leaves)//2].name if leaves else None,
            actions='Render; move complete root 12/-6 px; independently recolor material/texture leaf in a copy; save and reopen',
            check='True holes, empty island gaps, clipped width, same paint field, material/texture/labels and root anchors',
            static_edit_limit='PowerPoint edits do not recalculate the source; attached ordinary labels move only on recompilation'))
    report=audit(pptx,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(pptx) as archive:
        if archive.testzip() is not None:raise AssertionError('PPTX CRC failure')
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
    source_path=out/(case['name']+'.source.json');write_new(source_path,source)
    scene=out/(case['name']+'.scene.json');write_new(scene,compiled.record())
    proof=out/(case['name']+'-evidence.json')
    write_new(proof,dict(schema='visual-region-case-v1',source=source_path.name,regions=evidence,
        powerpoint_render='not run',powerpoint_native_edit='not run',powerpoint_save_reopen='not run'))
    total_shapes=len(compiled.canvas.slide._element.xpath('.//p:sp | .//p:grpSp | .//p:cxnSp'))
    total_commands=len(compiled.canvas.slide._element.xpath('.//a:path/*'))
    return dict(name=case['name'],pptx=pptx.name,pptx_sha256=digest(pptx),
        source=source_path.name,source_sha256=digest(source_path),scene=scene.name,scene_sha256=digest(scene),
        evidence=proof.name,evidence_sha256=digest(proof),visual_nodes=len(evidence),
        visual_costs={r['id']:r['cost'] for r in evidence},
        total_slide_shapes=total_shapes,total_slide_commands=total_commands,
        audit=dict(errors=0,warnings=0,media=0),powerpoint_review=reviews)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False)
    started=perf_counter();records=[build(case,out) for case in cases()]
    manifest=dict(schema='visual-region-benchmark-v1',
        source_sha256={name:digest(ROOT/name) for name in SOURCES},cases=records,
        generation_seconds=perf_counter()-started,
        totals=dict(figures=len(records),visual_nodes=sum(r['visual_nodes'] for r in records),
            native_shapes=sum(r['total_slide_shapes'] for r in records),
            native_path_commands=sum(r['total_slide_commands'] for r in records),
            visual_shapes=sum(c['shapes'] for r in records for c in r['visual_costs'].values()),
            visual_path_commands=sum(c['path_commands'] for r in records for c in r['visual_costs'].values()),
            gradient_stops=sum(c['gradient_stops'] for r in records for c in r['visual_costs'].values()),
            clip_work_vertices=sum(c['clip_work_vertices'] for r in records for c in r['visual_costs'].values()),
            grain_sites=sum(c['grain_sites'] for r in records for c in r['visual_costs'].values()),
            grain_pairs=sum(c['grain_pairs'] for r in records for c in r['visual_costs'].values()),
            grain_bisector_checks=sum(c['grain_bisector_checks'] for r in records for c in r['visual_costs'].values()),
            audit_errors=0,audit_warnings=0,media=0),
        claims=dict(science='Synthetic author-declared shapes and concept material/texture controls; not measured microstructure or PBR',
            paint='Same serialized native frame and fills as the unclipped bbox plane; no calibrated pixel/SVG equivalence',
            powerpoint_render='not run',powerpoint_native_edit='not run',powerpoint_save_reopen='not run'))
    write_new(out/'benchmark-manifest.json',manifest)
    write_new(out/'powerpoint-targets.json',[target for record in records for target in record['powerpoint_review']])
    print(json.dumps(manifest['totals'],ensure_ascii=False,sort_keys=True))
    return 0


if __name__=='__main__':raise SystemExit(main())
