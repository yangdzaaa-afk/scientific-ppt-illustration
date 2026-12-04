# SPDX-License-Identifier: MIT
"""Frozen legacy/shared native A/B figures; workers never operate PowerPoint."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'examples')]
import build_oblique_tube_benchmark as old_benchmark
from oblique_tube_surface import prepare_oblique_tube,SharedTubeOptions
from shared_color_cases import cases,xml_oracle


def write(path,data):
    with path.open('x') as stream:json.dump(data,stream,indent=2,ensure_ascii=False,allow_nan=False)


def publication_layout_oracle(original_xml,publication_xml,scale):
    """Independent XML check of explicit fonts and geometric publication map.

    It reads both serialized trees, rather than a font-scaling helper report.
    Local text boxes/intrinsic groups must remain identical; only the outer
    publication group maps geometry, while all explicit font sizes map once.
    """
    from copy import deepcopy
    from lxml import etree
    ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main'}
    trees=[etree.fromstring(value.encode() if isinstance(value,str) else value,etree.XMLParser(remove_blank_text=True)) for value in (original_xml,publication_xml)]
    def objects(root):
        result={}
        for node in root.xpath('.//p:sp | .//p:grpSp',namespaces=ns):
            kind=etree.QName(node).localname
            identity=node.find('p:nvSpPr/p:cNvPr' if kind=='sp' else 'p:nvGrpSpPr/p:cNvPr',ns)
            name=identity.get('name')
            if name=='Publication plate':continue
            assert name not in result,('duplicate drawing identity',name)
            result[name]=node
        return result
    before,after=map(objects,trees);assert set(before)==set(after)
    counts={'rPr':0,'defRPr':0,'endParaRPr':0};text_boxes=0
    canonical=lambda node:etree.tostring(node,method='c14n') if node is not None else None
    for name,source in before.items():
        target=after[name];kind=etree.QName(source).localname
        xpath='p:spPr/a:xfrm' if kind=='sp' else 'p:grpSpPr/a:xfrm'
        assert canonical(source.find(xpath,ns))==canonical(target.find(xpath,ns)),('local box/group changed',name)
        body0,body1=source.find('p:txBody',ns),target.find('p:txBody',ns)
        assert (body0 is None)==(body1 is None)
        if body0 is None:continue
        props=lambda body:body.xpath('.//a:rPr[@sz] | .//a:defRPr[@sz] | .//a:endParaRPr[@sz]',namespaces=ns)
        a,b=props(body0),props(body1);assert len(a)==len(b)
        if body0.findall('.//a:t',ns):assert a,('explicit visible text-size coverage',name);text_boxes+=1
        for p,q in zip(a,b):
            assert p.tag==q.tag and int(q.get('sz'))==round(int(p.get('sz'))*scale),('font size did not scale once',name,p.get('sz'),q.get('sz'))
            counts[etree.QName(p).localname]+=1
        # All other body properties, text and formatting must be retained.
        clones=[deepcopy(body) for body in (body0,body1)]
        for body in clones:
            for prop in props(body):prop.attrib.pop('sz')
        assert canonical(clones[0])==canonical(clones[1]),('non-size text data changed',name)
    outer=trees[1].find('p:cSld/p:spTree/p:grpSp',ns)
    assert outer is not None and outer.find('p:nvGrpSpPr/p:cNvPr',ns).get('name')=='Publication plate'
    assert len(trees[1].find('p:cSld/p:spTree',ns).findall('p:grpSp',ns))==1
    tr=outer.find('p:grpSpPr/a:xfrm',ns);off,ch_off=tr.find('a:off',ns),tr.find('a:chOff',ns)
    ext,ch_ext=tr.find('a:ext',ns),tr.find('a:chExt',ns)
    assert all(int(off.get(k))==int(ch_off.get(k))==0 for k in ('x','y'))
    for dim in ('cx','cy'):assert int(ext.get(dim))==round(int(ch_ext.get(dim))*scale),('publication group ratio',dim)
    return {'protocol':'publication-font-box-group-v1','scale':scale,'text_boxes':text_boxes,
        'explicit_size_counts':counts,'all_explicit_font_sizes':'source size * scale, rounded to 1/100pt exactly once',
        'local_shape_and_intrinsic_group_transforms':'exact retained bytes','text_and_other_body_properties':'unchanged',
        'outer_group_off_chOff':[0,0],'outer_group_extent_EMU':[int(ext.get(d)) for d in ('cx','cy')],
        'outer_group_child_extent_EMU':[int(ch_ext.get(d)) for d in ('cx','cy')],
        'scope':'native XML layout contract; PowerPoint text appearance still requires root rendering'}


def draw(case,mode,*,scale=1.,background='FFFFFF',geometry_mode='independent'):
    def prepare(*args,**kwargs):return prepare_oblique_tube(*args,**kwargs,color_mode=mode,
        **({'shared_options':SharedTubeOptions(geometry_mode=geometry_mode)} if mode=='shared' else {}))
    if case['kind']=='diagnostic':
        from pptx_primitives import Canvas
        from oblique_tube_surface import emit_oblique_tube
        canvas=Canvas();canvas.rect('Background',0,0,1200,675,'FFFFFF')
        canvas.text('Title',case['title'],58,27,1080,48,29,hex_color='263F4D')
        canvas.text('Subtitle',case['subtitle'],61,80,1080,29,15,hex_color='607C8B')
        components=[]
        for name,tube,camera,style in case['tubes']:
            plan=prepare(tube,camera,style=style);group=emit_oblique_tube(canvas,name,plan);components.append((name,plan,group))
        canvas.text('Contract','Same analytic geometry and shader. Native RGB model is uncalibrated to PowerPoint pixels.',61,575,1080,30,15,hex_color='607C8B')
    else:
        with patch.object(old_benchmark,'prepare_oblique_tube',prepare):
            canvas,components=old_benchmark.draw(case)
        # Repair annotations identically in every new A/B partner. Source
        # geometry/camera/light and old generated files remain unchanged.
        for index,(_,text_pos,target,color) in enumerate(case['labels'],1):
            label=next(s for s in canvas.slide.shapes if s.name==f'Label {index}')
            x,y,w,h=(v/10160 for v in (label.left,label.top,label.width,label.height));cx,cy=x+w/2,y+h/2
            dx,dy=target[0]-cx,target[1]-cy
            candidates=[((w/2+5)/abs(dx)) if dx else float('inf'),((h/2+5)/abs(dy)) if dy else float('inf')]
            f=min(candidates);start=(cx+f*dx,cy+f*dy)
            old=next(s for s in canvas.slide.shapes if s.name==f'Leader {index}');old._element.getparent().remove(old._element)
            old_benchmark.line(canvas,f'Leader {index}',start,target,color,1.1)
        if case['kind']=='flow':
            note=next(s for s in canvas.slide.shapes if s.name=='Flow note')
            x,y,w,h=(v/10160 for v in (note.left,note.top,note.width,note.height))
            badge=canvas.rect('Flow label contrast panel',x,y,w,h,'243F50')
            tree=canvas.slide.shapes._spTree;tree.insert(tree.index(note._element),badge._element)
    canvas.text('A/B mode',('A / frozen legacy' if mode=='legacy' else 'B / shared encoded field'),
                60,640,900,24,12,hex_color='334C5C')
    from pptx.dml.color import RGBColor
    canvas.slide.shapes[0].fill.fore_color.rgb=RGBColor.from_string(background)
    if scale!=1:
        group=canvas.group('Publication plate',list(canvas.slide.shapes));tr=group._element.grpSpPr.xfrm
        # PowerPoint retains text point sizes when only a group's ext shrinks.
        # Scale every explicit run/default/end-paragraph size exactly once;
        # the outer group continues to supply the geometric box transform.
        for properties in group._element.xpath('.//a:rPr[@sz] | .//a:defRPr[@sz] | .//a:endParaRPr[@sz]'):
            size=round(int(properties.get('sz'))*scale)
            if size<=0:raise ValueError('publication font size collapses')
            properties.set('sz',str(size))
        tr.ext.set('cx',str(round(int(tr.ext.get('cx'))*scale)));tr.ext.set('cy',str(round(int(tr.ext.get('cy'))*scale)))
        canvas.presentation.slide_width=round(canvas.presentation.slide_width*scale)
        canvas.presentation.slide_height=round(canvas.presentation.slide_height*scale)
    return canvas,components


def main(argv=None):
    parser=argparse.ArgumentParser();parser.add_argument('--out-dir',required=True,type=Path)
    parser.add_argument('--minimal',action='store_true')
    parser.add_argument('--geometry-mode',choices=('independent','common-frame','shared-grid','shared-grid-cover'),default='independent')
    args=parser.parse_args(argv)
    args.out_dir.mkdir(parents=True,exist_ok=False);records=[];original_xml={}
    variants=((1.,'FFFFFF','original-white'),) if args.minimal else (
        (1.,'FFFFFF','original-white'),(1.,'DCE7EF','original-color'),(.45,'FFFFFF','publication-white'),(.45,'DCE7EF','publication-color'))
    for case in cases()[:1] if args.minimal else cases():
      for scale,background,variant in variants:
        pair=[]
        for mode in ('legacy','shared'):
            canvas,components=draw(case,mode,scale=scale,background=background,geometry_mode=args.geometry_mode)
            target=args.out_dir/(case['name']+'-'+variant+'-'+mode+'.pptx')
            package=old_benchmark.package(canvas,target)
            with ZipFile(target) as archive:
                slide_xml=archive.read('ppt/slides/slide1.xml')
                oracle=xml_oracle(slide_xml,case['tubes'],scale=scale,dense=65)
            key=(case['name'],background,mode)
            if scale==1:original_xml[key]=slide_xml;layout=None
            else:
                layout=publication_layout_oracle(original_xml[key],slide_xml,scale)
                assert canvas.presentation.slide_width==round(1200*10160*scale)
                assert canvas.presentation.slide_height==round(675*10160*scale)
            write(target.with_suffix('.plan.json'),[{'name':name,'plan':plan.record()} for name,plan,_ in components])
            row={'case':case['name'],'variant':variant,'scale':scale,'background':background,'mode':mode,
                'file':target.name,'geometry_mode':args.geometry_mode if mode=='shared' else 'legacy','package':package,'independent_XML_oracle':oracle,
                'publication_layout_XML_oracle':layout,
                'components':[{'name':name,'shapes_including_group':len(plan.layers)+1,
                    'path_commands':plan.path_commands,'stops':sum(len(l.fill.stops) for l in plan.layers),
                    'evidence':dict(plan.evidence),'root_move_target':name,
                    'leaf_target':next(s.name for s in group.shapes if 'shared-field' in s.name or 'lateral-gradient' in s.name)}
                    for name,plan,group in components]}
            records.append(row);pair.append(row)
        for a,b in zip(pair[0]['independent_XML_oracle'],pair[1]['independent_XML_oracle']):
            if case in cases()[:3]:assert b['costs']['shapes_including_group']<=a['costs']['shapes_including_group']+2
        # Underlay/cap are the same encoded outer paths in A and B. No
        # silhouette padding, seam overlap or raster coverage is added.
        from lxml import etree
        outer=[]
        for row in pair:
            with ZipFile(args.out_dir/row['file']) as archive:tree=etree.fromstring(archive.read('ppt/slides/slide1.xml'))
            outer.append([etree.tostring(s.find('{http://schemas.openxmlformats.org/presentationml/2006/main}spPr'))
                for s in tree.findall('.//{http://schemas.openxmlformats.org/presentationml/2006/main}sp')
                if any(role in s.find('{http://schemas.openxmlformats.org/presentationml/2006/main}nvSpPr/{http://schemas.openxmlformats.org/presentationml/2006/main}cNvPr').get('name','')
                       for role in (' / lateral-underlay ',' / near-end-face '))])
        if args.geometry_mode=='independent':assert outer[0]==outer[1]
        else:assert outer[0][1::2]==outer[1][1::2]  # near cap stays exact; shared side has one coherent grid
    write(args.out_dir/'benchmark-manifest.json',{'protocol':'shared_color_AB_v1','cases':records,
        'PowerPoint_render':'not run','PowerPoint_pixels':'not calibrated','native_edit':'not run','save_reopen':'not run',
        'source_sha256':{str(p.relative_to(ROOT)):sha256(p.read_bytes()).hexdigest() for p in
            (ROOT/'scripts/native_color_field.py',ROOT/'scripts/oblique_tube_surface.py',ROOT/'examples/shared_color_cases.py',Path(__file__))},
        'outer_native_paths_AB':'underlay/cap exact in independent mode; other modes preserve exact cap and certify side partition/analytic error separately',
        'geometry_mode':args.geometry_mode,'annotations':'A/B identical text-box-external leader start and dark FLOW label panel',
        'note':'Encoded RGB model evidence is separate from PowerPoint appearance.'})
    print(json.dumps({'out_dir':str(args.out_dir.resolve()),'PPTX':len(records),
                      'native_audit':'0 errors / 0 warnings / 0 media'},ensure_ascii=False))


if __name__=='__main__':main()
