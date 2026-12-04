# SPDX-License-Identifier: MIT
"""Six native A/B pages, actual saved OOXML oracle, provenance and costs."""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from ball_stick_scene import prepare_ball_stick,emit_ball_stick,annotation_geometry
from ball_stick_cases import cases,final_xml_oracle,N
from molecules import MoleculeModel,Atom,Bond,draw_ball_stick
from pptx_primitives import Canvas
from audit_pptx import audit


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,record):
    with path.open('x',encoding='utf-8') as stream:json.dump(record,stream,ensure_ascii=False,indent=2,allow_nan=False)


def legacy(canvas,name,case):
    """Use old MoleculeModel drawer unchanged, then explicit page-y reflection.

    Reflection is a 2-D output transform, not a change to world coordinates.
    Legacy method draws every bond first and centre-sorted atoms afterwards.
    """
    camera=case['camera'];s=case['structure'];model=MoleculeModel(
        tuple(Atom(a.element,*a.position,a.index) for a in s.atoms),tuple(Bond(b.a,b.b,b.order) for b in s.bonds),s.name)
    old=tuple(canvas.slide.shapes)
    draw_ball_stick(canvas,model,name=name,origin=camera.origin,scale=camera.scale,
        azimuth=camera.azimuth,elevation=camera.elevation,atom_scale=2.6,bond_width=case['options'].bond_width*camera.scale)
    new=[sh for sh in canvas.slide.shapes if sh not in old];group=canvas.group(name,new)
    if camera.screen_y_sign==1:
        t=group._element.find('p:grpSpPr/a:xfrm',N);off=t.find('a:off',N);ext=t.find('a:ext',N)
        off.set('y',str(round(2*camera.origin[1]*10160)-int(off.get('y'))-int(ext.get('cy'))));t.set('flipV','1')
    return group


def labels(canvas,case,plan):
    """Fixed text panel outside actual model bounds, finite native leader."""
    from font_metrics import font_face,measure_text
    from shapely.geometry import box,LineString
    # Labels are a complete source/relationship panel. Atom identities and
    # anchor/contour exports remain available for caller-owned detailed layout.
    face=font_face('/System/Library/Fonts/Supplemental/Arial.ttf')
    rows=[('Coordinates',('RCSB CCD HOH ideal; CC0; angstrom' if case['family']=='water' else
        'Package-authored concept; angstrom')),
        ('Connectivity',f"{len(plan.structure.atoms)} explicit atoms; {len(plan.structure.bonds)} explicit bonds"),
        ('Display','Opaque spheres + finite planar ribbons; not cylinders'),
        ('Controls','Common scientific geometry/camera; B uses declared world light')]
    names=[];frames=[]
    for i,(head,text) in enumerate(rows):
        x,y,w,h=55,505+i*31,1090,29
        metrics=measure_text(head+': '+text,face,size=11,padding=(2,1,2,1))
        if metrics.box_size[0]>w or metrics.box_size[1]>h:raise AssertionError('parameter panel text exceeds declared frame')
        name=case['name']+' / label '+head;canvas.text(name,head+': '+text,x,y,w,h,11,'243A49');names.append(name);frames.append((x,y,x+w,y+h))
    if plan.bounds[3]>495 or plan.bounds[0]<610 or plan.bounds[2]>1150 or plan.bounds[1]<105:raise AssertionError('model overlaps protected fixed label panel')
    # One labelled atom/structure leader with a fixed outside text box. Since
    # this is an overview, source index is explicit, no inferred atom property.
    atom=max(plan.atoms,key=lambda a:a.projected[0]);x,y=atom.projected[:2]
    start=(x+atom.sphere.frame.radius+2,y)
    endpoint=(min(1150,max(start[0]+25,1100)),max(130,min(440,y-30)))
    points=(start,(endpoint[0],start[1]),endpoint)
    for frame in frames:
        if LineString(points).buffer(.7).intersects(box(*frame)):raise AssertionError('leader crosses protected parameter text')
    canvas.path(case['name']+' / anchor leader',[('M',*points[0]),('L',*points[1]),('L',*points[2])],None,'435D6B',1.)
    canvas.text(case['name']+' / atom identity label',f'Atom {atom.identity}',endpoint[0]-50,endpoint[1]-29,100,24,10,'243A49')
    return {'text_shapes':len(rows)+1,'leader_shapes':1,'leader_commands':3,'fixed_frames':frames,
        'anchor_atom_identity':atom.identity,'anchor_world':atom.world,'leader_points':points,
        'font_sha256':digest(Path(face.path)),'font_metrics':'FreeType estimate; not PowerPoint glyph calibration'}


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False);records=[]
    for case in cases():
        started=perf_counter();p=prepare_ball_stick(case['structure'],case['camera'],case['displays'],options=case['options'])
        prepare_seconds=perf_counter()-started;canvas=Canvas(1200,675);canvas.rect('Paper',0,0,1200,675,'F7F9FC')
        canvas.text('Title',case['name']+' | Explicit source and local opaque visibility',40,22,1120,38,23,'243A49')
        canvas.text('A title','A  Legacy bonds first / centre-sorted atoms',50,74,530,27,13,'526977')
        canvas.text('B title','B  Local depth / full finite-ribbon area',620,74,530,27,13,'526977')
        a_case=dict(case);a_case['camera']=replace(case['camera'],origin=(case['camera'].origin[0]-560,case['camera'].origin[1]))
        a_start=perf_counter();a_group=legacy(canvas,'A '+case['name'],a_case);a_seconds=perf_counter()-a_start
        b_start=perf_counter();b_group=emit_ball_stick(canvas,'B '+case['name'],p);b_seconds=perf_counter()-b_start
        def native_cost(group):
            nodes=tuple(group._element.iter())
            return {'shapes':sum(n.tag.rsplit('}',1)[-1] in ('sp','grpSp') for n in nodes),
                'commands':sum(len(n) for n in nodes if n.tag=='{'+N['a']+'}path' and n.get('w') is not None),
                'stops':sum(n.tag=='{'+N['a']+'}gs' for n in nodes)}
        a_cost,b_cost=native_cost(a_group),native_cost(b_group)
        if (b_cost['shapes'],b_cost['commands'],b_cost['stops'])!=p.cost[:3]:raise AssertionError('B actual emitted cost differs')
        text_cost=labels(canvas,case,p)
        path=out/(case['name']+'.pptx');canvas.save(path);native=audit(path,require_native=True)
        if native['errors'] or native['warnings'] or native['media_files']:raise AssertionError(native)
        from lxml import etree
        with ZipFile(path) as archive:
            if archive.testzip() is not None:raise AssertionError('ZIP CRC')
            for name in archive.namelist():
                if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
            xml=archive.read('ppt/slides/slide1.xml')
        oracle=final_xml_oracle(xml,p.structure,p.camera,p.displays,p.options)
        if oracle['errors']:raise AssertionError(oracle)
        record={'name':case['name'],'family':case['family'],'source':p.structure.record(),'camera':asdict(p.camera),
            'world_basis_right_down_view':p.camera.basis,'world_light':p.options.light,'display_options':asdict(p.options),
            'displays':[asdict(d) for d in p.displays],'B_plan_sha256':p.sha256,'B_cost_shapes_commands_stops_pairwork':p.cost,
            'A_actual_native_cost':a_cost,'B_actual_native_cost':b_cost,
            'annotation_geometry':annotation_geometry(p),'label_cost':text_cost,'oracle':oracle,
            'seconds':{'prepare':prepare_seconds,'A_emit':a_seconds,'B_emit':b_seconds,'complete':perf_counter()-started},
            'file':path.name,'bytes':path.stat().st_size,'sha256':digest(path),'native_audit':{'errors':0,'warnings':0,'media':0},
            'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run',
            'A_B_controls':'same scientific coordinates/topology, camera and display radii/width/order spacing; A uses fixed legacy colour-gradient/shadow lighting and is NOT equivalent to B declared world light / sphere_material; B also changes full finite-ribbon local depth',
            'publication_note':'Second view is another declared camera pose at the same drawing size; scaled publication-size layout is not separately calibrated'}
        write(out/(case['name']+'-record.json'),record);records.append(record)
        print(case['name'],p.cost,oracle['checked_samples'],'samples',oracle['wrong_samples'],'wrong',flush=True)
    files=[ROOT/'scripts'/name for name in ('structure_data.py','ball_stick_scene.py','scene_ball_stick.py')]
    files += [Path(__file__),ROOT/'examples/ball_stick_cases.py',ROOT/'tests/test_ball_stick_scene.py',ROOT/'references/ball-stick-scene.md']
    files += sorted((ROOT/'examples/data').glob('r11-*'))
    external=json.loads((ROOT/'examples/data/r11-water-source.json').read_text())
    external['retrieved_original_text_sha256']=sha256(external['original_text'].encode()).hexdigest()
    write(out/'benchmark-manifest.json',{'base':'acb4ada93034decdd0fdd3c681f3e5a237c379eb','cases':records,
        'source_sha256':{str(f.relative_to(ROOT)):digest(f) for f in files},
        'external_source_record':external,
        'actual_PowerPoint':'not run','limits':'Finite planar bond ribbons, nonintersecting opaque spheres; no cylinder volume/CSG/transparency/perspective; sampled independent oracle'})


if __name__=='__main__':main()
