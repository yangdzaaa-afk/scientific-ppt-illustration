# SPDX-License-Identifier: MIT
"""Six same-camera old-label A / coordinated B pairs, native costs and oracles."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
from crystal_annotations import prepare_annotations,emit_annotated_crystal,emit_reference_crystal
from crystal_annotation_cases import cases,final_xml_oracle,decode,N,metadata
from font_metrics import resolve_font
from pptx_primitives import Canvas
from pptx import Presentation
from audit_pptx import audit


def write(path,value):
    with path.open('x') as stream:json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def package(canvas,path,plan,strict):
    from lxml import etree
    canvas.save(path);report=audit(path,require_native=True)
    if report['errors'] or report['warnings'] or report['media_files']:raise AssertionError(report)
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        xml=archive.read('ppt/slides/slide1.xml');oracle=final_xml_oracle(xml,plan.crystal,overrides=plan.overrides,strict=strict)
    if strict and oracle['errors']:raise AssertionError(oracle['errors'])
    Presentation(path)
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,'oracle':oracle,
        'native_audit':{'errors':0,'warnings':0,'media':0},'ZIP_CRC':'pass','XML_parse':'pass','Python_readback':'pass',
        'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'}


def geometry_signature(xml):
    """Independent native geometry signature; excludes only label-bearing data."""
    from lxml import etree
    rows=[]
    for shape in etree.fromstring(xml).findall('.//p:sp',N):
        d=decode(shape);role=d['metadata'].get('role')
        if role not in ('cell_edge','miller_section','atom_point','slice_atom_mark','defect_mark','defect_cross'):continue
        rows.append((role,d['metadata'],d['frame'],d['width'],d['paths']))
    return rows


def negative_probes(canvas,plan):
    from lxml import etree
    results={};xml=canvas.slide._element.xml.encode()
    for kind in ('moved_text','wider_cell_edge','broken_source'):
        root=etree.fromstring(xml);shapes=root.findall('.//p:sp',N)
        label=next(s for s in shapes if metadata(s).get('role')=='scientific_label')
        if kind=='moved_text':
            off=label.find('p:spPr/a:xfrm/a:off',N);off.set('x',str(int(off.get('x'))+90*10160))
        elif kind=='wider_cell_edge':
            edge=next(s for s in shapes if metadata(s).get('role')=='cell_edge');edge.find('p:spPr/a:ln',N).set('w',str(90*10160))
        else:
            node=label.xpath('.//*[local-name()="metadata"]')[0];m=json.loads(node.text);m['annotation_source']='destroyed:source';node.text=json.dumps(m)
        oracle=final_xml_oracle(etree.tostring(root),plan.crystal,overrides=plan.overrides)
        if not oracle['errors']:raise AssertionError('oracle failed to detect '+kind)
        results[kind]={'detected':True,'errors':oracle['errors']}
    return results


def font_style_fixture(out):
    """Small real-face same-family Regular vs Bold Italic native probe."""
    from font_metrics import font_face,measure_text,TextRun
    from crystal_annotations import _text
    from edit_native import set_semantic_metadata
    from lxml import etree
    from zipfile import ZipFile
    regular=font_face('/System/Library/Fonts/Supplemental/Arial.ttf')
    styled=font_face('/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf')
    if regular.family!=styled.family or regular.style!='Regular' or styled.style!='Bold Italic':
        raise AssertionError('probe fonts must be the same family with real Regular and Bold Italic faces')
    sample=(TextRun('Miller plane (hkl), normal n'),TextRun('hkl',.7,.25))
    try:measure_text('∥',regular);parallel_double_line_glyph=True
    except ValueError:parallel_double_line_glyph=False
    canvas=Canvas(900,270);canvas.rect('Paper',0,0,900,270,'FFFFFF')
    reports=[]
    for label,face,frame in (('Arial Regular',regular,(55,125,425,200)),
                             ('Arial Bold Italic',styled,(475,125,845,200))):
        metrics=measure_text(sample,face,size=16,padding=(6,5,6,5))
        shape=_text(canvas,'Font sample '+label,sample,metrics,frame,'263F50')
        set_semantic_metadata(shape,{'role':'font_style_acceptance_sample','face_family':face.family,'face_style':face.style,
            'font_path':face.path,'face_index':face.index,'font_sha256':sha(Path(face.path))})
        text_runs=shape._element.xpath('.//a:r[a:t[normalize-space(.)]]')
        props=[item.find('a:rPr',N) for item in text_runs]
        if not props or any(item is None or item.find('a:latin',N) is None for item in props):raise AssertionError('probe lacks explicit Latin typeface')
        expected=(False,False) if label=='Arial Regular' else (True,True)
        if any((item.get('b')=='1',item.get('i')=='1')!=expected for item in props):raise AssertionError('native style flags do not match measured face')
        reports.append({'name':label,'font_face':asdict(face),'metrics':asdict(metrics),'frame':frame,
            'native_flags':[(item.get('b'),item.get('i')) for item in props],'shape_name':shape.name})
    path=out/'arial-regular-vs-bold-italic.pptx';canvas.save(path);audit_result=audit(path,require_native=True)
    if audit_result['errors'] or audit_result['warnings'] or audit_result['media_files']:raise AssertionError(audit_result)
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith(('.xml','.rels')):etree.fromstring(archive.read(name))
        xml=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
        samples=xml.xpath('.//p:sp[p:nvSpPr/p:cNvPr[contains(@name,"Font sample")]]',namespaces=N)
        if len(samples)!=2:raise AssertionError('styled font probe object count')
        readback=[]
        for shape in samples:
            metadata_value=metadata(shape);runs=shape.xpath('.//a:r[a:t[normalize-space(.)]]',namespaces=N)
            flags=[(r.find('a:rPr',N).get('b'),r.find('a:rPr',N).get('i')) for r in runs]
            readback.append({'name':shape.find('p:nvSpPr/p:cNvPr',N).get('name'),'family':metadata_value['face_family'],
                'style':metadata_value['face_style'],'font_sha256':metadata_value['font_sha256'],'flags':flags})
    Presentation(path)
    return {'file':path.name,'sha256':sha(path),'bytes':path.stat().st_size,
        'sample':'Miller plane (hkl), normal n_hkl (hkl uses a scaled baseline-shift run)',
        'parallel_double_line_glyph_available_in_regular_face':parallel_double_line_glyph,
        'faces':reports,'OOXML_readback':readback,
        'native_audit':{'errors':0,'warnings':0,'media':0},'ZIP_CRC':'pass','XML_parse':'pass','Python_readback':'pass',
        'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run',
        'main_check':'Compare same Arial family Regular and Bold Italic native runs in PowerPoint; inspect baseline/subscripts and save/reopen.'}


def preview(canvas,path):
    """Diagnostic native-XML render; never claims PowerPoint font calibration."""
    from PIL import Image,ImageDraw,ImageFont
    from lxml import etree
    width=round(canvas.presentation.slide_width/10160);height=round(canvas.presentation.slide_height/10160);scale=2
    image=Image.new('RGB',(width*scale,height*scale),'white')
    for shape in etree.fromstring(canvas.slide._element.xml.encode()).findall('.//p:sp',N):
        d=decode(shape);pen=ImageDraw.Draw(image);frame=d['frame'];coords=tuple(round(v*scale) for v in frame)
        fill=shape.find('p:spPr/a:solidFill/a:srgbClr',N);rgb=fill.get('val') if fill is not None else None
        alpha=fill.find('a:alpha',N) if fill is not None else None
        if rgb and alpha is not None:
            a=int(alpha.get('val'))/100000;rgb=''.join(f'{round(int(rgb[i:i+2],16)*a+255*(1-a)):02X}' for i in (0,2,4))
        line=shape.find('p:spPr/a:ln/a:solidFill/a:srgbClr',N);stroke='#'+line.get('val') if line is not None else None
        if d['paths']:
            for points in d['paths']:
                ps=tuple((round(x*scale),round(y*scale)) for x,y in points)
                if rgb and points[0]==points[-1]:pen.polygon(ps,fill='#'+rgb)
                if stroke:pen.line(ps,fill=stroke,width=max(1,round(d['width']*scale)))
        elif not d['text']:
            preset=shape.find('p:spPr/a:prstGeom',N)
            draw=pen.ellipse if preset is not None and preset.get('prst')=='ellipse' else pen.rectangle
            draw(coords,fill='#'+rgb if rgb else None,outline=stroke,width=max(1,round(d['width']*scale)))
        else:
            body=shape.find('p:txBody/a:bodyPr',N)
            x=frame[0]+int(body.get('lIns','91440'))/10160;y=frame[1]+int(body.get('tIns','45720'))/10160
            initial_x=x
            for paragraph in shape.findall('p:txBody/a:p',N):
                x=initial_x;maximum=0.
                for run in paragraph.findall('a:r',N):
                    text=run.find('a:t',N).text or '';props=run.find('a:rPr',N);size=int(props.get('sz','900'))/100
                    baseline=int(props.get('baseline','0'))/100000;maximum=max(maximum,size)
                    font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',round(size*1.25*scale))
                    ink=props.find('a:solidFill/a:srgbClr',N);color='#'+ink.get('val') if ink is not None else '#334C5C'
                    pen.text((round(x*scale),round((y-baseline*size*1.25)*scale)),text,font=font,fill=color)
                    x+=font.getlength(text)/scale
                y+=maximum*1.25*1.35
    image.resize((width,height),Image.Resampling.LANCZOS).save(path)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out-dir',type=Path,required=True)
    parser.add_argument('--preview',action='store_true');args=parser.parse_args(argv)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=False);font=resolve_font('Arial');records={}
    for case in cases():
        start=perf_counter();plan=prepare_annotations(case['crystal'],font,fixed=case['fixed'],overrides=case['overrides'],options=case['options'])
        seconds=perf_counter()-start
        if plan.unplaced:raise AssertionError((case['name'],plan.unplaced))
        packages={};xmls={};canvases={}
        for suffix,emit in (('A',emit_reference_crystal),('B',emit_annotated_crystal)):
            canvas=Canvas(*plan.options.canvas);canvas.rect('Paper',0,0,*plan.options.canvas,'FFFFFF')
            start=perf_counter();group=emit(canvas,'Crystal annotations',plan);emit_seconds=perf_counter()-start
            path=out/(case['name']+'-'+suffix+'.pptx');pkg=package(canvas,path,plan,suffix=='B');pkg['emit_seconds']=emit_seconds
            if suffix=='B':
                # Excludes the deliberate top-level paper rectangle.
                if pkg['oracle']['native_objects']-1!=plan.shape_count or pkg['oracle']['path_commands']!=plan.path_commands:raise AssertionError('actual native costs disagree')
            xmls[suffix]=canvas.slide._element.xml.encode();packages[suffix]=pkg;canvases[suffix]=canvas
            if args.preview:preview(canvas,out/(case['name']+'-'+suffix+'-diagnostic.png'))
        if geometry_signature(xmls['A'])!=geometry_signature(xmls['B']):raise AssertionError('scientific native geometry changed during annotation')
        before=packages['A']['oracle'];after=packages['B']['oracle']
        record={'family':case['family'],'variant':case['variant'],'scientific_relation':case['scientific_relation'],
            'publication_probe':case['publication_probe'],'prepare_seconds':seconds,'strategy':plan.strategy,'plan':plan.record(),
            'packages':packages,'same_native_scientific_geometry':True,
            'old_text_geometry_intersections':len(before['text_geometry_intersections']),
            'new_text_geometry_intersections':len(after['text_geometry_intersections']),
            'new_leader_text_intersections':len(after['leader_text_intersections']),
            'permitted_xray_leader_crossings':len(after['permitted_xray_leader_geometry_crossings']),
            'negative_probes':negative_probes(canvases['B'],plan),
            'edit_cost':{'scientific_labels':len(plan.requests),'leaders':len(plan.placements),'fixed_text_boxes':len(plan.fixed),
                'gradient_stops':0,'native_objects_including_roots':plan.shape_count,'path_commands':plan.path_commands},
            'PowerPoint_targets':{'file':case['name']+'-B.pptx','root':'Crystal annotations','geometry_root':'Crystal annotations / geometry',
                'text_leaf':'Crystal annotations / label '+plan.placements[0].identity,
                'leader_leaf':'Crystal annotations / leader '+plan.placements[0].identity,'parameter_text':'Crystal annotations / fixed parameters'}}
        write(out/(case['name']+'-evidence.json'),record);records[case['name']]=record
        print(case['name'],'A/B text-geometry',len(before['text_geometry_intersections']),len(after['text_geometry_intersections']),
            'labels',len(plan.requests),'objects',plan.shape_count,'commands',plan.path_commands,'seconds',round(seconds,3),flush=True)
    style_probe=font_style_fixture(out)
    files=[ROOT/'scripts/crystal_annotations.py',ROOT/'tests/test_crystal_annotations.py',Path(__file__),ROOT/'examples/crystal_annotation_cases.py',
        ROOT/'references/crystal-annotations.md',ROOT/'scripts/crystal_geometry.py',ROOT/'scripts/font_metrics.py',ROOT/'scripts/label_layout.py',
        ROOT/'scripts/route_paths.py',ROOT/'scripts/scene_curve_arrows.py']
    write(out/'benchmark-manifest.json',{'protocol':'crystal_annotations_benchmark_v1','cases':records,'font_style_probe':style_probe,
        'source_sha256':{str(p.relative_to(ROOT)):sha(p) for p in files},'font_path':font.path,'font_sha256':sha(Path(font.path)),
        'preview':'Diagnostic Pillow rendering of actual native XML, not PowerPoint render or glyph calibration',
        'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'})
    print('6 source-identical A/B pairs;12 native PPTX ->',out,flush=True)


if __name__=='__main__':main()
