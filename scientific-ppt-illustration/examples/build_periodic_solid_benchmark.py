# SPDX-License-Identifier: MIT
"""Freeze real periodic source, finite image selection and native saved evidence."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from periodic_solid_cases import (cases,prepare_case,independent_operator_oracle,
    pymatgen_reference,saved_science_oracle)
from periodic_solid import emit_periodic_solid
from cylinder_bond_cases import final_xml_oracle
from pptx_primitives import Canvas
from audit_pptx import audit


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,data):
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2,allow_nan=False)


def native_cost(group):
    nodes=tuple(group._element.iter())
    return (sum(n.tag.rsplit('}',1)[-1] in ('sp','grpSp') for n in nodes),
        sum(len(n) for n in nodes if n.tag.rsplit('}',1)[-1]=='path' and n.get('w') is not None),
        sum(n.tag.rsplit('}',1)[-1]=='gs' for n in nodes))


def verify(path,plan):
    from lxml import etree
    from pptx import Presentation
    report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(path) as z:
        if z.testzip():raise AssertionError('ZIP CRC failure')
        for name in z.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(z.read(name))
        xml=z.read('ppt/slides/slide1.xml')
    Presentation(path)
    science=saved_science_oracle(xml,plan)
    rays=final_xml_oracle(xml,plan.cylinders,step=2.5)
    if science['errors'] or rays['errors']:raise AssertionError((science,rays))
    return {'native_audit':{'errors':0,'warnings':0,'media':0},'science':science,'cylinder_rays':rays}


def build_page(case,out):
    from pptx import Presentation
    started=perf_counter();plan=prepare_case(case);c=Canvas(1100,675)
    c.rect('Paper',0,0,1100,675,case['background'])
    c.text('Title',case['family'].upper()+' | Original symmetry to periodic native solids',34,24,1030,36,23,'273D4F')
    c.text('Subtitle','Explicit source operations, periodic images and selected intersite vectors',34,67,1030,25,13,'566E7C')
    group=emit_periodic_solid(c,'Periodic crystal',plan)
    if native_cost(group)!=plan.cost:raise AssertionError('declared versus actual component native cost')
    c.text('Source heading','SCIENTIFIC SOURCE',718,110,330,24,13,'273D4F')
    number='225 | F m -3 m' if case['family']=='nacl' else '154 | P 32 2 1 S'
    table=[('COD','1000041 / Abrahams & Bernstein, 1965' if case['family']=='nacl' else '1011159 / Machatschki, 1936'),
        ('Original space group',number),('Asymmetric / expanded',f'{len(json.loads(plan.expanded.source_sites_json))} / {len(plan.expanded.periodic.sites)} sites'),
        ('Explicit operations',str(len(plan.expanded.operations))),('Finite atom images',str(len(plan.selection.finite.structure.atoms))),
        ('Selected vector rods',str(len(plan.selection.finite.structure.bonds))),('Boundary policy','include_endpoints'),
        ('Occupancy','1.0 at every retained source site')]
    for i,(label,value) in enumerate(table):
        c.text('Source row '+str(i),label+': '+value,718,143+25*i,344,25,10,'344F61')
    c.text('Coordinate table heading','Expanded source-site fractional coordinates',718,356,350,22,11,'273D4F')
    for i,s in enumerate(plan.expanded.periodic.sites):
        f=', '.join(f'{x:.5f}' for x in s.fractional)
        c.text('Site row '+str(i),f'{s.identity:<7}  ({f})',718,384+i*18,350,20,9,'344F61')
    c.text('Connection scope','Rods: explicit selected intersite vectors; the CIF contains no bond table.',34,562,1030,24,12,'344F61')
    c.text('Display scope','World coordinates unchanged. Sphere radii are illustrative. Cell / Miller lines are X-ray references.',34,591,1030,24,11,'566E7C')
    c.text('Qualification','Native structure and saved-coordinate evidence only; PowerPoint appearance and editing pending.',34,622,1030,23,10,'566E7C')
    path=out/(case['name']+'.pptx');c.save(path)
    checks=verify(path,plan)
    reopened=out/(case['name']+'-python-roundtrip.pptx');Presentation(path).save(reopened)
    reopened_checks=verify(reopened,plan)
    operator=independent_operator_oracle(plan.expanded);reference=pymatgen_reference(plan.expanded)
    if operator['errors'] or reference['errors']:raise AssertionError((operator,reference))
    record={'name':case['name'],'source':case['source'].name,'source_sha256':digest(case['source']),
        'plan_sha256':plan.sha256,'plan':plan.record(),'operator_oracle':operator,'independent_pymatgen':reference,
        'native_cost':plan.cost,'checks':checks,'python_roundtrip_checks':reopened_checks,
        'powerpoint':{'render':'not run','native_edit':'not run','save_reopen':'not run'},
        'targets':{'root':'Periodic crystal','atom_group':'Periodic crystal / solids / atom 1',
            'atom_base':'Periodic crystal / solids / atom 1 / base-00',
            'rod':'Periodic crystal / solids / bond 1 / cylinder 0','context':'Periodic crystal / context',
            'move_px':[10,-6],'recolor':'E3A964'},'seconds':perf_counter()-started}
    write(out/(case['name']+'.json'),record)
    print(case['name'],plan.cost,checks['cylinder_rays']['checked_samples'],'ray samples',flush=True)
    return {'name':case['name'],'file':path.name,'sha256':digest(path),'roundtrip':reopened.name,
        'roundtrip_sha256':digest(reopened),'parameters':case['name']+'.json','cost':plan.cost,
        'science':checks['science'],'rays':checks['cylinder_rays'],'targets':record['targets'],'seconds':record['seconds']}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args()
    out=args.out_dir
    if out.exists() or out.is_symlink():raise FileExistsError(out)
    out.mkdir(parents=True)
    started=perf_counter();artifacts=[build_page(case,out) for case in cases()]
    files=('scripts/periodic_symmetry.py','scripts/periodic_solid.py','scripts/periodic_structure.py',
        'examples/periodic_solid_cases.py','examples/build_periodic_solid_benchmark.py',
        'tests/test_periodic_solid.py','references/periodic-solids.md',
        'examples/data/r12-cod1000041-original.cif','examples/data/r13-cod1011159-original.cif',
        'examples/data/r13-cod1011159-source.json','assets/material-recipes-v1.json')
    imported=set()
    for module in tuple(sys.modules.values()):
        raw=getattr(module,'__file__',None)
        if raw:
            path=Path(raw).resolve()
            if path.suffix=='.py' and path.is_relative_to(ROOT/'scripts'):imported.add(str(path.relative_to(ROOT)))
    files=tuple(sorted(set(files)|imported))
    manifest={'schema':'periodic-solid-r13-benchmark-v1','base':'cb8f9bd3eec31ad1194143b977ed19fa65ce12f0',
        'python':sys.executable,'version':platform.python_version(),'source_hashes':{f:digest(ROOT/f) for f in files},
        'artifacts':artifacts,'seconds':perf_counter()-started,
        'limits':['Explicit source symmetry operations only; no group inference or coordinate repair',
            'Connections are caller-selected vectors, not inferred chemical bonds',
            'Opaque separated finite-cylinder/sphere domain and orthographic camera only',
            'Cell/Miller context is an X-ray layer, not jointly depth-clipped transparent material',
            'Saved-ray/color samples are measured evidence, not a global error certificate or Office pixels'],
        'powerpoint':{'render':'not run','native_edit':'not run','save_reopen':'not run'}}
    manifest['output_hashes']={p.name:digest(p) for p in out.iterdir() if p.is_file()}
    write(out/'benchmark-manifest.json',manifest)


if __name__=='__main__':main()
