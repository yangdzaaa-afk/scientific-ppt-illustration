# SPDX-License-Identifier: MIT
"""Native fixed-source curved-field probes and six A/B pages. No Office calls."""
import argparse
from dataclasses import asdict,replace
import hashlib
import json
from pathlib import Path
import os
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from lxml import etree
from pptx import Presentation
from audit_pptx import audit
from pptx_primitives import Canvas
from curved_sweep import prepare_curved_sweep,emit_curved_sweep
from curved_color_field import (CurvedFieldOptions,prepare_curved_color_field,emit_curved_color_field)
from curved_field_cases import cases,probe_cases
from build_curved_sweep_benchmark import decode_path,decode_color,source_surface,_text

N={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
   'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
SOURCES=('scripts/curved_sweep.py','scripts/curved_color_field.py','scripts/scene_curved_sweep.py',
         'examples/curved_field_cases.py','examples/build_curved_field_benchmark.py',
         'examples/curved_sweep_cases.py','examples/build_curved_sweep_benchmark.py',
         'scripts/native_color_field.py','scripts/path_geometry.py','scripts/pptx_primitives.py','scripts/audit_pptx.py')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):
    with Path(path).open('x',encoding='utf-8') as stream:json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n')


def _metadata(shape):
    return json.loads(shape.find('p:nvSpPr/p:cNvPr',N).get('descr'))


def _polygon(commands):
    from shapely.geometry import Polygon
    from path_geometry import flatten_path
    flat=flatten_path(commands,tolerance=.001,max_points=20000,max_subdivisions=20000)
    return Polygon(flat.subpaths[0].points)


def saved_oracle(path,records,*,protect_diagram=False):
    with ZipFile(path) as archive:
        if archive.testzip() is not None:raise AssertionError('CRC failure')
        for member in archive.namelist():
            if member.endswith('.xml'):etree.fromstring(archive.read(member))
        root=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        if any(m.startswith('ppt/media/') for m in archive.namelist()):raise AssertionError('media acquired')
    results=[]
    for name,plan in records:
        baseline=getattr(plan,'baseline',plan)
        groups=[g for g in root.findall('.//p:grpSp',N) if g.find('p:nvGrpSpPr/p:cNvPr',N).get('name')==name]
        if len(groups)!=1:raise AssertionError('component identity missing')
        shapes=groups[0].findall('p:sp',N)
        if len(shapes)+1!=plan.cost.shapes:raise AssertionError('shape billing mismatch')
        counts={'commands':0,'stops':0};covers=[];gradients=[]
        contour=decode_path(shapes[0]);expected=baseline.contour
        quant=lambda commands:tuple((row[0],*(round(v*1016) for v in row[1:])) for row in commands)
        if quant(contour)!=quant(expected):raise AssertionError('actual outer side contour changed')
        outer=None;clearances=[];field_error=0.
        for shape,layer in zip(shapes,plan.layers):
            path_rows=decode_path(shape);counts['commands']+=len(path_rows)
            if quant(path_rows)!=quant(layer.commands):raise AssertionError('native path diverges from frozen lattice')
            fill=shape.find('p:spPr/a:gradFill',N)
            if fill is not None:counts['stops']+=len(fill.find('a:gsLst',N))
            if layer.role=='field-interface-undercoat':
                if outer is None:outer=_polygon(contour)
                area=_polygon(path_rows)
                if not outer.covers(area):raise AssertionError('saved cover expands actual native contour')
                clearance=area.distance(outer.boundary);clearances.append(clearance)
                if clearance<plan.options.guard_px-.003:raise AssertionError('saved native cover guard lost')
                owner=next(l for l in baseline.layers if l.role=='side-gradient' and l.interval==layer.interval)
                for p in list(area.exterior.coords)[::max(1,len(area.exterior.coords)//9)]:
                    # Recompile preserves the same source affine scalar/ramp;
                    # actual native color tested against owner encoded model.
                    field_error=max(field_error,max(abs(a-b) for a,b in zip(decode_color(shape,p),owner.fill.color(p))))
                covers.append(layer)
            elif layer.role=='side-gradient':gradients.append((shape,layer))
        old=[l for l in baseline.layers if l.role=='side-gradient']
        if len(gradients)!=len(old) or any(l.commands!=o.commands or l.fill!=o.fill for (_,l),o in zip(gradients,old)):
            raise AssertionError('original gradient tessellation or fields changed')
        if counts['commands']!=plan.cost.commands or counts['stops']!=plan.cost.stops:raise AssertionError('command/stop billing mismatch')
        results.append({'name':name,'actual_cost':{'shapes':len(shapes)+1,**counts},
            'original_native_outer_contour_equal':True,'source_patch_count_unchanged':len(old),
            'cover_count':len(covers),'min_saved_cover_clearance_px':min(clearances) if clearances else None,
            'max_saved_cover_vs_owner_RGB':field_error,'PowerPoint':'not run',
            'scope':'native containment and encoded-RGB comparison; no pixel seamless conclusion'})
    protected=0
    if protect_diagram:
        # Final text rectangles and complete flow-arrow paths, not only their
        # centerlines, are separated from the subject's control hull.
        def box(shape):
            transform=shape.find('p:spPr/a:xfrm',N);off=transform.find('a:off',N);ext=transform.find('a:ext',N)
            x,y=int(off.get('x'))/10160,int(off.get('y'))/10160
            return x,y,x+int(ext.get('cx'))/10160,y+int(ext.get('cy'))/10160
        for shape in root.findall('./p:cSld/p:spTree/p:sp',N):
            name=shape.find('p:nvSpPr/p:cNvPr',N).get('name')
            text=shape.findall('p:txBody//a:t',N)
            arrow=name.endswith('-shaft') or name.endswith('-head')
            if not text and not arrow:continue
            x0,y0,x1,y1=box(shape)
            margin=1.5 if arrow else .002
            for _,plan in records:
                a,b,c,d=plan.bounds
                if x1+margin>a and x0-margin<c and y1+margin>b and y0-margin<d:
                    raise AssertionError('saved text or arrow box intersects sweep subject')
            protected+=1
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(('audit failed',report))
    Presentation(path)
    return {'native_audit':{'errors':0,'warnings':0,'media':0},'objects':results,
            'saved_text_and_complete_arrow_regions_checked':protected}


def _diagnosis(plan):
    patches=[l for l in plan.layers if l.role=='side-gradient'];rows=[]
    from math import pi
    for left,right in zip(patches,patches[1:]):
        i,_,t=left.interval
        values=[]
        for k in (-1,0,1):
            _,_,point,_=source_surface(plan.sweep,plan.camera,i,t,k*pi/2)
            a,b=left.fill.color(point),right.fill.color(point)
            base=tuple(int(plan.appearance.base_rgb[j:j+2],16) for j in (0,2,4))
            values.append({'phi_pi_fraction':k/2,'neighbor_RGB_Linf':max(abs(x-y) for x,y in zip(a,b)),
                           'flat_base_minus_mean_RGB':tuple(x-(y+z)/2 for x,y,z in zip(base,a,b))})
        rows.append({'interval':left.interval,'samples':values})
    return {'interfaces':rows,'source':'independent source_surface + existing encoded fields; no Office pixel model',
        'coverage_hypothesis':'Two independently 50%-covered adjacent paths under source-over can leave 25% backdrop contribution. This is illustrative algebra, not a calibrated PowerPoint AA claim.'}


def build(out_dir,*,probes=False,mode='interior-cover'):
    output=Path(out_dir).expanduser().absolute()
    if output.exists() or output.is_symlink():raise FileExistsError('new output directory required')
    output=output.resolve();output.parent.mkdir(parents=True,exist_ok=True)
    before={f:sha(ROOT/f) for f in SOURCES};artifacts=[];started=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='curved-field-',dir=output.parent) as temporary:
        stage=Path(temporary)
        for case in (probe_cases() if probes else cases()):
            scale=1. if probes else case['page_scale'];canvas=Canvas(1200*scale,675*scale)
            canvas.rect('background',0,0,1200*scale,675*scale,case['background'])
            _text(canvas,'title',case['title']+' / curved field coverage',30*scale,18*scale,1140*scale,35*scale,22*scale)
            _text(canvas,'scope','Same source, camera orientation, light, base and partition count; bounded opaque native undercoats',30*scale,60*scale,1140*scale,22*scale,11*scale)
            records=[];params=[]
            variants=(('A / R11 flat base','baseline',165),('B / ambient underlay only','ambient-underlay',335),('C / ambient + guarded field cover','interior-cover',505)) if probes else (
                ('A / R11 independent fields','baseline',300),('B / opt-in '+mode,mode,300))
            for col,(title,variant,y) in enumerate(variants):
                x=600 if probes else (330 if col==0 else 870)
                camera=replace(case['camera'],origin=(x*scale,y*scale))
                start=time.perf_counter()
                if variant=='baseline':
                    plan=prepare_curved_sweep(case['sweep'],camera,appearance=case['appearance'])
                    emit=emit_curved_sweep
                else:
                    plan=prepare_curved_color_field(case['sweep'],camera,appearance=case['appearance'],options=CurvedFieldOptions(mode=variant))
                    emit=emit_curved_color_field
                prepare_time=time.perf_counter()-start;name=case['id']+'-'+variant
                start=time.perf_counter();group=emit(canvas,name,plan);emit_time=time.perf_counter()-start
                records.append((name,plan));baseline=getattr(plan,'baseline',plan)
                label_y=y-65 if probes else 130
                _text(canvas,name+'-heading',title,(30 if probes else x-245)*scale,label_y*scale,(1140 if probes else 500)*scale,25*scale,(13 if probes else 15)*scale)
                params.append({'name':name,'variant':variant,'plan_sha256':plan.sha256,'plan':plan.record(),
                    'cost':asdict(plan.cost),'prepare_seconds':prepare_time,'emit_replay_seconds':emit_time,
                    'diagnosis':_diagnosis(baseline),'edit_group':name,'edit_leaf':group.shapes[1].name})
            if not probes:
                for prefix,x in (('A',330),('B',870)):
                    _text(canvas,prefix+'-input','Input / prescribed bend',(x-210)*scale,445*scale,210*scale,22*scale,11*scale)
                    _text(canvas,prefix+'-output','Output / same cross section',(x+20)*scale,445*scale,220*scale,22*scale,11*scale)
                    canvas.path(prefix+'-shaft',(('M',(x-150)*scale,495*scale),('C',(x-50)*scale,495*scale,(x+30)*scale,495*scale,(x+145)*scale,495*scale)),None,'986A45',2*scale)
                    canvas.path(prefix+'-head',(('M',(x+150)*scale,495*scale),('L',(x+139)*scale,489*scale),('L',(x+139)*scale,501*scale),('Z',)),'986A45')
                    _text(canvas,prefix+'-relation','Chosen transport / loading direction',(x-145)*scale,520*scale,330*scale,22*scale,11*scale)
                _text(canvas,'parameters',f'r = {case["sweep"].radius:.3f} model units | world light = (-0.4,0.7,1) | conceptual geometry',30*scale,576*scale,1140*scale,24*scale,11*scale)
                if max(r[1].bounds[3] for r in records)>=430*scale:raise AssertionError('subject approaches protected label/arrow region')
            _text(canvas,'limit','No outline expansion, new surface strips or strokes. Pixel seam quality requires actual PowerPoint inspection.',30*scale,628*scale,1140*scale,22*scale,10*scale)
            path=stage/(case['id']+('-probe' if probes else '-ab')+'.pptx');canvas.save(path)
            oracle=saved_oracle(path,records,protect_diagram=not probes)
            data={'case':{k:asdict(v) if k in ('sweep','camera','appearance') else v for k,v in case.items()},'objects':params,'saved_oracle':oracle}
            record_path=stage/(path.stem+'-record.json');write(record_path,data)
            artifacts.append({'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,
                'record':record_path.name,'record_sha256':sha(record_path),'objects':[{k:v for k,v in row.items() if k not in ('plan','diagnosis')} for row in params],
                'saved_oracle':oracle,'PowerPoint':'not run'})
        if before!={f:sha(ROOT/f) for f in SOURCES}:raise RuntimeError('source changed before publication')
        manifest={'schema_version':1,'kind':'curved-field-probes' if probes else 'curved-field-six-paired-pages',
            'source_sha256':before,'artifacts':artifacts,'mode':mode,'elapsed_seconds':time.perf_counter()-started,
            'PowerPoint':'not run','qualification':'native audit/containment only; actual PNG must choose/qualify visual candidate'}
        write(stage/'manifest.json',manifest)
        output.mkdir(exist_ok=False);published={};identity=output.stat()
        try:
            for path in stage.iterdir():os.link(path,output/path.name);published[path.name]=path.stat()
        except BaseException:
            if output.exists() and output.stat().st_ino==identity.st_ino:
                for name,stat in published.items():
                    target=output/name
                    if target.exists() and target.stat().st_ino==stat.st_ino:target.unlink()
                try:output.rmdir()
                except OSError:pass
            raise
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',required=True)
    parser.add_argument('--probes-only',action='store_true');parser.add_argument('--mode',choices=('ambient-underlay','interior-cover'),default='interior-cover')
    args=parser.parse_args();m=build(args.out_dir,probes=args.probes_only,mode=args.mode)
    print(json.dumps({'output':str(Path(args.out_dir).absolute()),'pages':len(m['artifacts']),'PowerPoint':'not run'}))
