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
    files=[ROOT/'scripts/crystal_annotations.py',ROOT/'tests/test_crystal_annotations.py',Path(__file__),ROOT/'examples/crystal_annotation_cases.py',
        ROOT/'references/crystal-annotations.md',ROOT/'scripts/crystal_geometry.py',ROOT/'scripts/font_metrics.py',ROOT/'scripts/label_layout.py',
        ROOT/'scripts/route_paths.py',ROOT/'scripts/scene_curve_arrows.py']
    write(out/'benchmark-manifest.json',{'protocol':'crystal_annotations_benchmark_v1','cases':records,
        'source_sha256':{str(p.relative_to(ROOT)):sha(p) for p in files},'font_path':font.path,'font_sha256':sha(Path(font.path)),
        'preview':'Diagnostic Pillow rendering of actual native XML, not PowerPoint render or glyph calibration',
        'PowerPoint_render':'not run','PowerPoint_edit':'not run','PowerPoint_save_reopen':'not run'})
    print('6 source-identical A/B pairs;12 native PPTX ->',out,flush=True)


if __name__=='__main__':main()
