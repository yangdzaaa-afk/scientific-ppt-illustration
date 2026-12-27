# SPDX-License-Identifier: MIT
"""Only native semantic equivalence in each reviewed owner can pass the XY release gate."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from tabular_slide import APPROVE
from scientific_ppt import run_request
from pptx_primitives import Canvas
from test_tabular_native_slide import sources

ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
    'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
    'c':'http://schemas.openxmlformats.org/drawingml/2006/chart'}

@pytest.mark.parametrize('case',['native','split-identical','drop-script','reverse-script','wrong-height','plain-id-lifted',
                                 'nearby-unit','wrong-owner','swapped-copy','extra-box','axis-flatten','axis-typo','font',
                                 'symbol-normalization','extra-break','changed-marker','braced'])
def test_published_only_for_approved_glyph_style_and_role(case,tmp_path,monkeypatch):
    csv,plan,info=sources(tmp_path)
    info.update(title='TiO₂ response ①',text='Set R2: TiO₂ at 1 mm²/s; µm is not μm.',axes=['Time (s)','Transport (mm²/s)'])
    if case=='braced':info['text']='Set A_{2}, unchanged.'
    plan.write_text(json.dumps({'native_xy_slide':info},ensure_ascii=False))
    original=csv.read_bytes(),plan.read_bytes()
    # Inject deliberate corruption only into a copy of the genuine saved staging file.
    # This tests the publication gate; it is not an observed Office malfunction.
    save=Canvas.save
    def mutate(self,path,*args,**kw):
        saved=save(self,path,*args,**kw)
        if case in ('native','braced'):return saved
        with ZipFile(path)as z:parts={n:z.read(n)for n in z.namelist()}
        slide='ppt/slides/slide1.xml';chart='ppt/charts/chart1.xml'
        part=chart if case.startswith('axis') or case=='changed-marker' else slide
        root=etree.fromstring(parts[part])
        def find(obj,x):return obj.xpath(x,namespaces=ns)
        if part==slide:
            title,copy=find(root,'./p:cSld/p:spTree/p:sp/p:txBody')
            first=find(copy,'./a:p/a:r')[0];text=find(first,'./a:t')[0]
            rp=find(copy,'.//a:rPr[@baseline="30000"]')[0]
            if case=='drop-script':del rp.attrib['baseline']
            elif case=='reverse-script':rp.set('baseline','-25000')
            elif case=='wrong-height':rp.set('baseline','20000')
            elif case=='plain-id-lifted':find(first,'a:rPr')[0].set('baseline','30000')
            elif case=='nearby-unit':
                t=next(e for e in find(copy,'.//a:t') if 'mm' in e.text);t.text=t.text.replace('mm','cm')
            elif case=='wrong-owner':copy.getparent().find('p:nvSpPr/p:cNvPr',ns).set('name','Title')
            elif case=='swapped-copy':
                t=title.getparent();c=copy.getparent();t.replace(title,deepcopy(copy));c.replace(copy,deepcopy(title))
            elif case=='extra-box':copy.getparent().addnext(deepcopy(copy.getparent()))
            elif case=='font':find(first,'a:rPr')[0].set('i','1')
            elif case=='symbol-normalization':
                t=next(e for e in find(copy,'.//a:t') if 'µm' in e.text);t.text=t.text.replace('µm','μm')
            elif case=='extra-break':first.addnext(etree.Element('{'+ns['a']+'}br'))
            elif case=='split-identical':
                tail=deepcopy(first);original_text=text.text;text.text=original_text[:2]
                find(tail,'a:t')[0].text=original_text[2:];first.addnext(tail)
        elif case=='axis-flatten':del find(root,'//c:valAx/c:title//a:rPr[@baseline]')[0].attrib['baseline']
        elif case=='axis-typo':
            node=find(root,'//c:valAx/c:title//a:t')[0];node.text+='s'
        elif case=='changed-marker':find(root,'//c:ser/c:marker/c:size')[0].set('val','12')
        parts[part]=etree.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
        with ZipFile(path,'w')as z:
            for n,d in parts.items():z.writestr(n,d)
        return saved
    monkeypatch.setattr(Canvas,'save',mutate)
    out=tmp_path/'new.pptx';result=run_request(APPROVE,sources=[csv,plan],destination=out)
    success=case in ('native','split-identical')
    assert (result['status']=='succeeded')==success and out.exists()==success
    assert original==(csv.read_bytes(),plan.read_bytes())
