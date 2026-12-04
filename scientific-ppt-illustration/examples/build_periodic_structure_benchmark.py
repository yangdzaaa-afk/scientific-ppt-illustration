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


def coordinated_periodic_example(canvas,case,plan,source_lines,panel_top):
    """Caller-controlled concise IDs; full scientific table/metadata retained.

    R10 whole-ink obstacle extraction and public measured local label layout
    are reused. Axis definitions occupy a caller-reserved left panel, existing
    plane statements retain their fixed upper-left panel, and site IDs stay
    near their glyphs. This is not R10's complete automatic leader solver.
    """
    from lxml import etree
    from crystal_annotations import FixedText,crystal_obstacles
    from font_metrics import font_face,measure_text
    from label_layout import LabelSpec,layout_labels
    from planar_geometry import PolygonRegion
    from shapely.geometry import box,Point,Polygon,MultiPolygon
    from pptx.util import Pt
    from pptx.enum.text import MSO_AUTO_SIZE
    from pptx.dml.color import RGBColor
    from edit_native import set_semantic_metadata
    fixed=(
        FixedText('header','Periodic scientific source / native lattice\nCell vectors and fractional coordinates determine every site and Miller section',(44,20,1384,103),size=12),
        FixedText('source','Complete source / occupancy / periodicity / byte provenance panel',(44,panel_top,1389,panel_top+len(source_lines)*27),size=10),
        FixedText('site_table','Imported scientific site records\n'+'\n'.join(s.identity+' '+s.element+' occ='+f'{s.occupancy:g}' for s in plan.structure.sites),(905,220,1385,550),size=11),
        FixedText('interpretation','Source data stays fixed; supercell is a display selection.\nOccupancy / constraints / SU remain in native metadata.',(905,570,1385,635),size=10),
        FixedText('miller_relation','Declared Miller relation and world normal',(905,135,1385,207),size=11),
        FixedText('axis_definitions','Direct lattice vectors in angstrom',(58,235,310,340),size=10),
        FixedText('plane_statements','Declared source plane and slice statements',(58,106,418,184),size=8))
    obstacles=tuple((o.identity,PolygonRegion.from_geometry(
        MultiPolygon([Polygon(shell,holes) for shell,holes in o.polygons])
        if len(o.polygons)>1 else Polygon(*o.polygons[0])))
        for o in crystal_obstacles(plan.crystal,fixed=fixed) if o.policy=='protect_ink')
    face=font_face('/System/Library/Fonts/Supplemental/Arial.ttf');specs=[]
    for primitive in plan.crystal.primitives:
        if primitive.role=='atom_label':
            atom=plan.crystal.atoms[int(primitive.key)];site=plan.structure.sites[atom.basis_index]
            metrics=measure_text(site.identity,face,size=9,padding=(1,1,1,1),layout_margin=1)
            key=primitive.role+':'+primitive.key
            specs.append(LabelSpec(key,key,metrics,atom.screen[:2],min_gap=7,max_candidates=64))
    result=layout_labels(tuple(specs),obstacles=obstacles,canvas=(1440,900),label_clearance=1.5,max_candidates=4096)
    if result.unplaced:raise ValueError('controlled local site IDs unplaced: '+repr(result.unplaced))
    name='Periodic '+case['name'];root=emit_periodic_scene(canvas,name,plan)
    root_metadata=metadata(root._element);signature={};after={};placements={p.label_id:p for p in result.placements};texts=[]
    maximum_distance=0.
    for shape in root.shapes:
        role,key=shape.name.rsplit('/ ',1)[-1].split(' ',1)
        if not shape.has_text_frame or not shape.text:
            signature[(role,key)]=etree.tostring(shape._element.find('p:spPr',N),method='c14n')
        m=metadata(shape._element)
        if role in ('atom_point','atom_label','slice_atom_mark'):
            atom=plan.crystal.atoms[int(key)]
            m.update({'crystal_key':key,'basis_index':atom.basis_index,'fractional':atom.fractional})
        if role=='atom_label':
            p=placements['atom_label:'+key];site=plan.structure.sites[plan.crystal.atoms[int(key)].basis_index]
            x,y,right,bottom=p.frame;shape.left=round(x*10160);shape.top=round(y*10160)
            shape.width=round((right-x)*10160);shape.height=round((bottom-y)*10160)
            shape.text=site.identity;tf=shape.text_frame;tf.word_wrap=False;tf.auto_size=MSO_AUTO_SIZE.NONE
            tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=Pt(.8)
            for run in tf.paragraphs[0].runs:
                run.font.name='Arial';run.font.size=Pt(9);run.font.color.rgb=RGBColor.from_string(case['colors'][site.element])
            distance=box(*p.frame).distance(Point(plan.crystal.atoms[int(key)].screen[:2]))
            maximum_distance=max(maximum_distance,distance)
            if distance>95:raise ValueError('local site ID too far from its source glyph')
            m.update({'label_text':site.identity,'label_policy':'source ID only; per-copy cell index retained in metadata',
                'layout_source':'controlled_local_candidates','source_anchor':plan.crystal.atoms[int(key)].screen[:2]})
            texts.append((role+':'+key,site.identity))
        elif role=='basis_axis_label':
            axis=int(key);v=plan.structure.lattice[axis];value=('a','b','c')[axis]+' = ('+', '.join(f'{x:.4g}' for x in v)+') A'
            shape.left=round(58*10160);shape.top=round((245+28*axis)*10160);shape.width=round(250*10160);shape.height=round(25*10160)
            shape.text=value
            for run in shape.text_frame.paragraphs[0].runs:run.font.name='Arial';run.font.size=Pt(10)
            m.update({'label_policy':'explicit fixed axis definition; scientific source vector unchanged','label_text':value})
            texts.append((role+':'+key,value))
        elif role=='plane_label':texts.append((role+':'+key,shape.text))
        set_semantic_metadata(shape,m)
        if not shape.has_text_frame or not shape.text:
            after[(role,key)]=etree.tostring(shape._element.find('p:spPr',N),method='c14n')
    if signature!=after:raise AssertionError('controlled labels changed scientific native geometry')
    root._element.recalculate_extents()
    shape_count=len(root._element.xpath('.//p:sp | .//p:grpSp'))+1
    commands=sum(len(path) for path in root._element.xpath('.//a:custGeom/a:pathLst/a:path'))
    set_semantic_metadata(root,{**root_metadata,'source_shape_count':plan.shape_count,'shape_count':shape_count,'path_commands':commands,
        'layout':'example-only controlled local source IDs and explicit fixed axis/plane statements; full scientific table retained',
        'layout_requests':len(specs),'layout_placements':len(result.placements),'layout_unplaced':[],
        'label_notation':'source-site ID repeated on each periodic copy; exact per-copy cell/fractional/occupancy preserved in native metadata',
        'fixed_frames':[{'identity':f.identity,'frame':f.frame} for f in fixed]})
    return root,tuple(texts),{'shape_count':shape_count,'path_commands':commands,'geometry_native_signature_equal':True,
        'requests':len(specs),'placed':len(result.placements),'unplaced':[],'fixed_scientific_statements':len(texts)-len(specs),
        'maximum_anchor_to_text_frame_distance_px':maximum_distance,'leader_shapes':0,
        'fixed_obstacle_frames':[(f.identity,f.frame) for f in fixed],
        'meaning':'all source labels have visible disposition: site ID at every glyph, axes and full plane statements in fixed zones; not full R10 automatic leader layout'}


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--records-dir',type=Path,required=True)
    parser.add_argument('--out-dir',type=Path,required=True);parser.add_argument('--case',dest='case_name')
    parser.add_argument('--coordinated-labels',action='store_true');args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False);records=[]
    for case in cases(args.records_dir):
        if args.case_name and case['name']!=args.case_name:continue
        started=perf_counter();structure=case['structure'];numeric=source_oracle(structure)
        if numeric['errors']:raise AssertionError(numeric)
        plan=prepare_periodic_scene(structure,case['colors'],case['supercell'],case['camera'],
            planes=case['planes'],slices=case['slices'],style=case['style'])
        prepare_seconds=perf_counter()-started;canvas=Canvas(1440,900);canvas.rect('Paper',0,0,1440,900,'F7F9FC')
        canvas.text('Title',case['name']+' | Periodic scientific source / native lattice',44,24,1340,42,24,'243A49')
        canvas.text('Scope','Cell vectors and fractional coordinates determine every site and Miller section',44,72,1330,30,13,'526977')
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
        emit_start=perf_counter();annotations=None;layout=None
        if args.coordinated_labels:group,annotations,layout=coordinated_periodic_example(canvas,case,plan,lines,panel_top)
        else:group=emit_periodic_scene(canvas,'Periodic '+case['name'],plan)
        emit_seconds=perf_counter()-emit_start
        for i,line in enumerate(lines):canvas.text(case['name']+' / scientific panel '+str(i),line,44,panel_top+27*i,1345,25,11,'243A49')
        # Explicit scientific relation: fractional Miller equation, exported world
        # normal and exact half-open source replication shown on one page.
        p=case['planes'][0];normal=plan.crystal.sections[0].normal
        relation=f'h.f = {p.offset:g}; hkl={p.hkl}; world normal=('+', '.join(f'{v:.4g}' for v in normal)+')'
        if args.coordinated_labels:
            canvas.text(case['name']+' / Miller relation',f'h.f = {p.offset:g}; hkl={p.hkl}',925,144,440,25,11,'9A702F')
            canvas.text(case['name']+' / Miller normal','world normal=('+', '.join(f'{v:.4g}' for v in normal)+')',925,174,440,25,11,'9A702F')
        else:canvas.text(case['name']+' / Miller relation',relation,58,190,900,27,11,'9A702F')
        canvas.rect(case['name']+' / record panel',905,220,480,330,'FFFFFF','D6E0E7')
        canvas.text(case['name']+' / record panel title','Imported scientific site records',925,235,435,30,16,'243A49')
        for i,site in enumerate(structure.sites):
            frac='('+', '.join(f'{v:.3g}' for v in site.fractional)+')'
            line=f'{site.identity} | {site.element} | f={frac} | occ={site.occupancy:g}'
            canvas.text(case['name']+' / site record '+site.identity,line,925,275+27*i,440,25,10,'385665')
        canvas.rect(case['name']+' / interpretation panel',905,570,480,65,'ECF1F5',None)
        canvas.text(case['name']+' / interpretation line 1','Source data stays fixed; supercell is a display selection.',920,578,450,23,10,'385665')
        canvas.text(case['name']+' / interpretation line 2',
            'Repeated IDs identify periodic copies; exact cell indices stay in metadata.' if args.coordinated_labels else
            'Occupancy / constraints / SU remain in native metadata.',920,603,450,23,10,'385665')
        if args.coordinated_labels:
            from edit_native import set_semantic_metadata
            for shape in canvas.slide.shapes:
                if shape.has_text_frame and shape.text:set_semantic_metadata(shape,{'role':'fixed_parameter_frame','annotation_source':shape.name})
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
        label_oracle=None
        if annotations is not None:
            from periodic_structure_cases import coordinated_xml_oracle
            label_oracle=coordinated_xml_oracle(xml,plan.crystal,annotations)
            if label_oracle['errors']:raise AssertionError(label_oracle)
        actual_group_shapes=len(group._element.xpath('.//p:sp | .//p:grpSp'))+1
        expected_shapes=layout['shape_count'] if layout else plan.shape_count
        expected_commands=layout['path_commands'] if layout else plan.path_commands
        if actual_group_shapes!=expected_shapes or saved['actual_path_commands']!=expected_commands:raise AssertionError('actual native cost differs')
        record={'name':case['name'],'periodic_structure':structure.record(),'source_numeric_oracle':numeric,
            'source_saved_xml_oracle':saved,'label_layout':layout,'label_saved_xml_oracle':label_oracle,
            'negative_probes':negative_probes(xml,case),'plan_sha256':plan.sha256,
            'representative_shifts':plan.representative_shifts,'camera':asdict(case['camera']),'display_supercell':asdict(case['supercell']),
            'cost':{'group_shapes_including_root':expected_shapes,'path_commands':expected_commands,
                'point_glyphs':len(plan.crystal.atoms),'parameter_text_shapes':len(lines)+(2 if args.coordinated_labels else 1),'total_file_shapes':len(etree.fromstring(xml).xpath('.//p:sp | .//p:grpSp',namespaces=N))},
            'seconds':{'prepare':prepare_seconds,'emit':emit_seconds,'complete':perf_counter()-started},
            'file':path.name,'bytes':path.stat().st_size,'sha256':digest(path),
            'native_audit':{'errors':0,'warnings':0,'media':0},'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'}
        write(out/(case['name']+'-record.json'),record);records.append(record)
        print(case['name'],plan.shape_count,plan.path_commands,saved['point_glyphs'],'sites',saved['max_point_displacement_px'],'px',flush=True)
    if not records:raise ValueError('no requested example case matched')
    files=[ROOT/'scripts/periodic_structure.py',ROOT/'scripts/scene_periodic_structure.py',ROOT/'tests/test_periodic_structure.py',
        ROOT/'examples/periodic_structure_cases.py',Path(__file__),ROOT/'references/periodic-structures.md']
    files+=sorted((ROOT/'examples/data').glob('r12-*'))
    write(out/'benchmark-manifest.json',{'base':'bd5bee40e07134c3bf2b714db401ffc5ac54face','cases':records,
        'source_sha256':{str(f.relative_to(ROOT)):digest(f) for f in files},
        'external_source_provenance':json.loads((ROOT/'examples/data/r12-cod1000041-source.json').read_text()),
        'PowerPoint':'not run','limits':'P1 semantic CIF subset; positions-only POSCAR; point-glyph X-ray lattice, no bonds/phase/symmetry inference; nominal SU retained, no covariance propagation'})


if __name__=='__main__':main()
