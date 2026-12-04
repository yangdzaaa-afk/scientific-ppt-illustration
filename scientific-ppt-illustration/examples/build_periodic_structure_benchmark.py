# SPDX-License-Identifier: MIT
"""Six all-native periodic scientific diagrams with preserved import records."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from periodic_structure_cases import cases,source_oracle,saved_xml_oracle,N,metadata
from scene_periodic_structure import prepare_periodic_scene,emit_periodic_scene
from pptx_primitives import Canvas
from audit_pptx import audit


def digest(path):return sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with path.open('x',encoding='utf-8') as stream:json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)


def negative_probes(xml,case):
    from lxml import etree
    results={}
    for kind in ('moved_glyph','occupancy_changed','periodicity_changed'):
        root=etree.fromstring(xml)
        if kind=='periodicity_changed':
            node=root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[contains(@name,"Periodic")]]',namespaces=N)[0]
            m=node.xpath('./p:nvGrpSpPr/p:cNvPr//*[local-name()="metadata"]',namespaces=N)[0]
            record=json.loads(m.text);record['periodic_structure']['pbc'][0]=False;m.text=json.dumps(record)
        else:
            node=root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"atom_point")]]',namespaces=N)[0]
            if kind=='moved_glyph':
                off=node.find('p:spPr/a:xfrm/a:off',N);off.set('y',str(int(off.get('y'))+10*10160))
            else:
                m=node.xpath('.//*[local-name()="metadata"]')[0];record=json.loads(m.text)
                record['source_site']['occupancy']=.01;m.text=json.dumps(record)
        result=saved_xml_oracle(etree.tostring(root),case)
        if not result['errors']:raise AssertionError('oracle missed '+kind)
        results[kind]=result['errors']
    return results


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--records-dir',type=Path,required=True)
    parser.add_argument('--out-dir',type=Path,required=True);args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False);records=[]
    for case in cases(args.records_dir):
        started=perf_counter();structure=case['structure'];numeric=source_oracle(structure)
        if numeric['errors']:raise AssertionError(numeric)
        plan=prepare_periodic_scene(structure,case['colors'],case['supercell'],case['camera'],
            planes=case['planes'],slices=case['slices'],style=case['style'])
        prepare_seconds=perf_counter()-started;canvas=Canvas(1440,900);canvas.rect('Paper',0,0,1440,900,'F7F9FC')
        canvas.text('Title',case['name']+' | Periodic scientific source / native lattice',44,24,1340,42,24,'243A49')
        canvas.text('Scope','Cell vectors and fractional coordinates determine every site and Miller section',44,72,1330,30,13,'526977')
        emit_start=perf_counter();group=emit_periodic_scene(canvas,'Periodic '+case['name'],plan);emit_seconds=perf_counter()-emit_start
        source_label=('COD 1000041; Abrahams & Bernstein (1965); CC0' if case['family']=='cod-nacl' else
            'Package-authored model; no measured phase or occupancy inference')
        lines=[source_label,
            f'Canonical unit: angstrom | PBC: true,true,true | nominal volume {structure.volume:.6g} A^3',
            f'Source cell: {len(structure.sites)} sites | display cells {case["supercell"].counts} | half-open replicas {len(plan.crystal.atoms)}',
            'Occupancies: '+', '.join(s.identity+'='+f'{s.occupancy:g}' for s in structure.sites),
            ('Original F m -3 m (225); complete explicit-P1 encoding; original operation mapping retained' if case['family']=='cod-nacl' else
             'Selective flags refer to direct lattice axes; scalar uncertainty records are preserved'),
            'Point glyphs are site markers; X-ray plane overlay; no inferred bonds or phase identification',
            'Source SHA256: '+structure.source_sha256]
        panel_top=max(650,plan.bounds[3]+35)
        if panel_top+len(lines)*27>890 or plan.bounds[0]<5 or plan.bounds[1]<95 or plan.bounds[2]>1420:raise AssertionError('model/panel page extent exceeds finite composition')
        for i,line in enumerate(lines):canvas.text(case['name']+' / scientific panel '+str(i),line,44,panel_top+27*i,1345,25,11,'243A49')
        # Explicit scientific relation: fractional Miller equation, exported world
        # normal and exact half-open source replication shown on one page.
        p=case['planes'][0];normal=plan.crystal.sections[0].normal
        relation=f'h.f = {p.offset:g}; hkl={p.hkl}; world normal=('+', '.join(f'{v:.4g}' for v in normal)+')'
        canvas.text(case['name']+' / Miller relation',relation,58,190,900,27,11,'9A702F')
        canvas.rect(case['name']+' / record panel',905,220,480,330,'FFFFFF','D6E0E7')
        canvas.text(case['name']+' / record panel title','Imported scientific site records',925,235,435,30,16,'243A49')
        for i,site in enumerate(structure.sites):
            frac='('+', '.join(f'{v:.3g}' for v in site.fractional)+')'
            line=f'{site.identity} | {site.element} | f={frac} | occ={site.occupancy:g}'
            canvas.text(case['name']+' / site record '+site.identity,line,925,275+27*i,440,25,10,'385665')
        canvas.rect(case['name']+' / interpretation panel',905,570,480,65,'ECF1F5',None)
        canvas.text(case['name']+' / interpretation line 1','Source data stays fixed; supercell is a display selection.',920,578,450,23,10,'385665')
        canvas.text(case['name']+' / interpretation line 2','Occupancy / constraints / SU remain in native metadata.',920,603,450,23,10,'385665')
        path=out/(case['name']+'.pptx');canvas.save(path)
        report=audit(path,require_native=True)
        if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
        from lxml import etree
        with ZipFile(path) as z:
            if z.testzip() is not None:raise AssertionError('ZIP CRC')
            for name in z.namelist():
                if name.endswith(('.xml','.rels')):etree.fromstring(z.read(name))
            xml=z.read('ppt/slides/slide1.xml')
        saved=saved_xml_oracle(xml,case)
        if saved['errors']:raise AssertionError(saved)
        actual_group_shapes=len(group._element.xpath('.//p:sp | .//p:grpSp'))+1
        if actual_group_shapes!=plan.shape_count or saved['actual_path_commands']!=plan.path_commands:raise AssertionError('actual native cost differs')
        record={'name':case['name'],'periodic_structure':structure.record(),'source_numeric_oracle':numeric,
            'source_saved_xml_oracle':saved,'negative_probes':negative_probes(xml,case),'plan_sha256':plan.sha256,
            'representative_shifts':plan.representative_shifts,'camera':asdict(case['camera']),'display_supercell':asdict(case['supercell']),
            'cost':{'group_shapes_including_root':plan.shape_count,'path_commands':plan.path_commands,
                'point_glyphs':len(plan.crystal.atoms),'parameter_text_shapes':len(lines)+1,'total_file_shapes':len(etree.fromstring(xml).xpath('.//p:sp | .//p:grpSp',namespaces=N))},
            'seconds':{'prepare':prepare_seconds,'emit':emit_seconds,'complete':perf_counter()-started},
            'file':path.name,'bytes':path.stat().st_size,'sha256':digest(path),
            'native_audit':{'errors':0,'warnings':0,'media':0},'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'}
        write(out/(case['name']+'-record.json'),record);records.append(record)
        print(case['name'],plan.shape_count,plan.path_commands,saved['point_glyphs'],'sites',saved['max_point_displacement_px'],'px',flush=True)
    files=[ROOT/'scripts/periodic_structure.py',ROOT/'scripts/scene_periodic_structure.py',ROOT/'tests/test_periodic_structure.py',
        ROOT/'examples/periodic_structure_cases.py',Path(__file__),ROOT/'references/periodic-structures.md']
    files+=sorted((ROOT/'examples/data').glob('r12-*'))
    write(out/'benchmark-manifest.json',{'base':'bd5bee40e07134c3bf2b714db401ffc5ac54face','cases':records,
        'source_sha256':{str(f.relative_to(ROOT)):digest(f) for f in files},
        'external_source_provenance':json.loads((ROOT/'examples/data/r12-cod1000041-source.json').read_text()),
        'PowerPoint':'not run','limits':'P1 semantic CIF subset; positions-only POSCAR; point-glyph X-ray lattice, no bonds/phase/symmetry inference; nominal SU retained, no covariance propagation'})


if __name__=='__main__':main()
