# SPDX-License-Identifier: MIT
"""Build three fully native labelled lattice pages and six standalone probes."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from crystal_geometry import prepare_crystal,emit_crystal
from crystal_geometry_cases import cases,native_oracle
from pptx_primitives import Canvas
from audit_pptx import audit
from pptx import Presentation


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,payload):
    with path.open('x') as stream:json.dump(payload,stream,indent=2,ensure_ascii=False,allow_nan=False)


def options(case):
    return {key:value for key,value in case.items() if key not in ('name','family','variant')}


def text(canvas,name,value,x,y,w,h,size=13,color='334C5C'):
    return canvas.text(name,value,x,y,w,h,size,hex_color=color)


def panel(canvas,case):
    left=45 if case['variant']==1 else 635
    caption='Miller section + declared note' if case['variant']==1 else 'Slice boundaries + declared vacancy symbol'
    text(canvas,case['name']+' caption',caption,left,118,510,30,17)
    p=prepare_crystal(**options(case));emit_crystal(canvas,case['name'],p)
    convention='with 2*pi' if p.reciprocal_two_pi else 'without 2*pi'
    text(canvas,case['name']+' convention','Reciprocal vectors '+convention+'; hkl is not reduced.',left,470,525,26,11)
    text(canvas,case['name']+' cells',f'Half-open replicas: start {p.supercell.start}, counts {p.supercell.counts}',left,499,520,24,11)
    text(canvas,case['name']+' counts',f'{len(p.atoms)} point glyphs / {p.shape_count} native objects / {p.path_commands} path commands',left,526,525,26,11)
    text(canvas,case['name']+' camera',f'Orthographic: azimuth {p.camera.azimuth:g}, elevation {p.camera.elevation:g}, scale {p.camera.scale:g}',left,550,525,24,11)
    return p


def page_title(canvas,family):
    canvas.rect('Paper',0,0,1200,675,'FFFFFF')
    text(canvas,'Title','Explicit lattice geometry / '+family+' metric',40,24,1120,45,27,'253F50')
    text(canvas,'Input provenance','Synthetic author-supplied vectors and Si/O basis. No phase, space group or chemical bonds are inferred.',43,78,1115,28,12)
    canvas.path('Panel divider',(('M',600,117),('L',600,590)),None,'D9E3E8',.8)
    text(canvas,'Equation contract','Direct vectors a,b,c: world = origin + a*f0 + b*f1 + c*f2. Miller convention: h*f0 + k*f1 + l*f2 = offset.',43,604,1112,26,11)
    text(canvas,'Display contract','X-ray diagram: point radii are page glyph sizes; slice rings indicate membership. A vacancy symbol does not remove or move a site.',43,635,1112,24,10,'607C8B')


def package(canvas,path,case_list):
    from lxml import etree
    canvas.save(path)
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    oracles=[]
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        slide_count=len(canvas.presentation.slides)
        shape_count=0;commands=0
        for index,group in enumerate(case_list,1):
            xml=archive.read(f'ppt/slides/slide{index}.xml');root=etree.fromstring(xml)
            for c in group:oracles.append({'case':c['name'],**native_oracle(xml,c)})
            shape_count+=len(root.findall('.//p:sp',{'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}))
            shape_count+=len(root.findall('.//p:grpSp',{'p':'http://schemas.openxmlformats.org/presentationml/2006/main'}))
            commands+=sum(len(p) for p in root.findall('.//a:custGeom/a:pathLst/a:path',{'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}))
    reread=Presentation(path);assert len(reread.slides)==slide_count
    return {'file':path.name,'sha256':digest(path),'bytes':path.stat().st_size,'slides':slide_count,
        'native_objects_including_groups':shape_count,'path_commands':commands,'oracles':oracles,
        'native_audit':{'errors':0,'warnings':0,'media':0},'ZIP_CRC':'pass','all_XML_parse':'pass','Python_readback':'pass',
        'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'}


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args(argv)
    args.out_dir.mkdir(parents=True,exist_ok=False);started=perf_counter();all_cases=cases();files=[];plans=[]
    for c in all_cases:
        canvas=Canvas();page_title(canvas,c['family']);p=panel(canvas,c)
        files.append(package(canvas,args.out_dir/(c['name']+'.pptx'),((c,),)))
        write(args.out_dir/(c['name']+'.plan.json'),asdict(p));plans.append(p)
    combined=Canvas();groups=[]
    for i in range(3):
        if i:combined.slide=combined.presentation.slides.add_slide(combined.presentation.slide_layouts[6])
        pair=all_cases[2*i:2*i+2];page_title(combined,pair[0]['family'])
        for c in pair:panel(combined,c)
        groups.append(pair)
        lattice=pair[0]['lattice']
        text(combined,'Direct vector values',f'a={lattice.a}; b={lattice.b}; c={lattice.c} [{lattice.unit}]',45,579,1110,23,10)
    files.append(package(combined,args.out_dir/'crystal-geometry-science.pptx',groups))
    source_files=('scripts/crystal_geometry.py','tests/test_crystal_geometry.py','examples/crystal_geometry_cases.py',
                  'examples/build_crystal_geometry_benchmark.py','references/crystal-geometry.md')
    source_hashes={name:digest(ROOT/name) for name in source_files}
    source={'inputs':[{'name':c['name'],**asdict(p)} for c,p in zip(all_cases,plans)],'source_sha256':source_hashes}
    write(args.out_dir/'source-and-plans.json',source)
    calibration={'PowerPoint_render':'not run','PowerPoint_native_edit':'not run','PowerPoint_save_reopen':'not run',
        'combined':str((args.out_dir/'crystal-geometry-science.pptx').resolve()),
        'targets':[{'file':str((args.out_dir/(c['name']+'.pptx')).resolve()),'root':c['name'],
            'move_root_px':[12,-6],'editable_atom':c['name']+' / atom_point 0',
            'editable_text':c['name']+' / atom_label 0','editable_plane':c['name']+' / miller_section 0',
            'editable_marker':c['name']+' / defect_mark 0','recolor_probe':'E3A964',
            'checks':['labels preserve element/site identity','section plane and unit-grid incidence',
                      'rings denote slice membership','native group/leaf edit in a new copy','save and reopen new copy'],
            'note':'Manual edits do not recompute the lattice or section.'} for c in all_cases]}
    write(args.out_dir/'powerpoint-calibration.json',calibration)
    manifest={'protocol':'crystal_geometry_v1','input_provenance':'Explicit synthetic example-author inputs; no measured phase is asserted.',
        'files':files,'source_sha256':source_hashes,'elapsed_seconds':perf_counter()-started,
        'prepared_costs':[{'case':c['name'],'atoms':len(p.atoms),'sections':len(p.sections),'shapes':p.shape_count,
            'path_commands':p.path_commands,'collapsed_edges':list(p.collapsed_edges),'signed_volume':p.lattice.signed_volume}
            for c,p in zip(all_cases,plans)],
        'limits':['Orthographic x-ray layer order, no global atom/plane visibility calculation.',
                  'Miller offset and reciprocal convention are explicit; no symmetry, CIF, bonding or occupancy inference.',
                  'Slice markers are two planar sections plus membership rings; not a clipped or solid slab.',
                  'Defect symbols do not alter basis coordinates or remove sites.',
                  'Native displacement checks are measured for these examples, not a universal error certificate.',
                  'PowerPoint rendering, native edit and save/reopen remain not run.']}
    manifest['artifacts_sha256']={p.name:digest(p) for p in sorted(args.out_dir.iterdir()) if p.is_file()}
    write(args.out_dir/'benchmark-manifest.json',manifest)
    print(json.dumps({'output':str(args.out_dir.resolve()),'PPTX_files':len(files),'slides':sum(f['slides'] for f in files),
                     'native_audit':'0 errors / 0 warnings / 0 media','seconds':manifest['elapsed_seconds']},ensure_ascii=False))


if __name__=='__main__':main()
