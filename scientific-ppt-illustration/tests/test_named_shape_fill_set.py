# SPDX-License-Identifier: MIT
"""A single requested pigment, an explicit list, no inferred group or per-target partial output."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
from lxml import etree as E
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N,patch_pptx,set_semantic_metadata
from named_shape_fill import bind_saved_fill,requested_fill
from scientific_ppt import main,plan_request,run_request


def q(*names):
    return '只把第2页形状'+'、'.join('“'+n+'”' for n in names)+'的填充色统一改为 #A86350，保留原透明度'


def fixture(path,mode='normal'):
    p=Presentation()
    for i in (1,2):
        sh=p.slides.add_slide(p.slide_layouts[6]).shapes
        a=sh.add_shape(MSO_SHAPE.RECTANGLE,Mm(10),Mm(10),Mm(20),Mm(30));a.name='front'
        a.fill.solid();a.fill.fore_color.rgb=RGBColor.from_string('3B9861');set_semantic_metadata(a,{'id':'front-id'})
        g=sh.add_group_shape();g.name='authored group'
        b=g.shapes.add_shape(MSO_SHAPE.OVAL,Mm(35),Mm(12),Mm(15),Mm(18));b.name='back,原稿'
        b.fill.solid();b.fill.fore_color.rgb=RGBColor.from_string('4F6578');set_semantic_metadata(b,{'id':'back-id'})
        color=b._element.find('p:spPr/a:solidFill/a:srgbClr',N)
        E.SubElement(color,'{'+N['a']+'}alpha',val='43750')
        neighbor=sh.add_shape(MSO_SHAPE.OVAL,Mm(65),Mm(12),Mm(8),Mm(10))
        neighbor.name='unselected twin';neighbor.fill.solid();neighbor.fill.fore_color.rgb=RGBColor.from_string('3B9861')
        t=sh.add_textbox(Mm(90),Mm(15),Mm(22),Mm(8));t.name='caption';t.text='sample'
        if i==2:
            if mode=='alias collision':neighbor.name='back-id'
            elif mode=='same ID':b._element.find('p:nvSpPr/p:cNvPr',N).set('id',str(a.shape_id))
            elif mode=='hidden':g._element.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
            elif mode=='lock':
                c=g._element.find('p:nvGrpSpPr/p:cNvGrpSpPr',N);E.SubElement(c,'{'+N['a']+'}grpSpLocks',noSelect='1')
            elif mode=='theme':color.tag='{'+N['a']+'}schemeClr';color.set('val','accent2')
            elif mode=='no paint':b.fill.background()
    p.save(path);return path


def test_full_cli_named_set_inspects_once_and_inverts_only_two_rgb(tmp_path,capsys,monkeypatch):
    import edit_native
    orig=fixture(tmp_path/'source.pptx');digest=sha256(orig.read_bytes()).hexdigest();req=q('front-id','back,原稿')
    with monkeypatch.context() as m:
        m.setattr(edit_native,'patch_pptx',lambda *a,**kw:pytest.fail('discovery wrote a file'))
        main(['--request',req,'--source',str(orig),'--brief'])
    b=json.loads(capsys.readouterr().out)['source_binding']
    assert b['target_count']==2 and b['source_sha256']==digest and b['state']=='bound_not_executed'
    assert [row['opacity_percent'] for row in b['targets']]==[100,43.75]
    dst=tmp_path/'selected.pptx';main(['--request',req,'--source',str(orig),'--brief','--execute','--output',str(dst)])
    r=json.loads(capsys.readouterr().out);assert r['status']=='succeeded' and not r['deliverable_ready']
    with ZipFile(orig) as old,ZipFile(dst) as new:
        assert old.namelist()==new.namelist();part='ppt/slides/slide2.xml'
        for n in old.namelist():
            if n not in (part,'docProps/core.xml'):assert old.read(n)==new.read(n)
        x,y=[E.fromstring(z.read(part)) for z in (old,new)]
        for row in b['targets']:
            c,=y.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@name=$n]]/p:spPr/a:solidFill/a:srgbClr',namespaces=N,n=row['name'])
            assert c.get('val')=='A86350';c.set('val',row['previous_rgb'])
        assert E.tostring(x,method='c14n')==E.tostring(y,method='c14n')
    assert sha256(orig.read_bytes()).hexdigest()==digest


@pytest.mark.parametrize('names,mode',[(('front','missing'),'normal'),(('front','front-id'),'normal'),
    (('front','front'),'normal'),(('front','caption'),'normal'),(('front','authored group'),'normal'),
    *((('front','back-id'),m) for m in ('alias collision','same ID','hidden','lock','theme','no paint'))])
def test_bad_last_target_cancels_everything(tmp_path,names,mode):
    src=fixture(tmp_path/'input.pptx',mode);before=src.read_bytes();dst=tmp_path/'no.pptx'
    receipt=plan_request(q(*names),sources=src)['source_binding']
    assert receipt['state']=='invalid_supplied_input' and receipt['input_issue'] and 'targets' not in receipt
    if mode in ('hidden','lock','theme','no paint'):assert names[-1] in receipt['input_issue']
    assert run_request(q(*names),sources=src,destination=dst)['status']!='succeeded'
    assert not dst.exists() and src.read_bytes()==before


@pytest.mark.parametrize('s',['只把第2页的所有蓝色形状的填充色改为 #A86350','把图注改成：'+q('a','b'),
    '只检查第2页形状“a”和“b”的填充色，不修改。',q('a','b')+'；再移动“c”',
    '把第2页形状“a”和第3页形状“b”的填充色改成 #A86350','把第2页形状“a”和“b”的填充色分别改为 #A86350 和 #B67700',
    '把第2页形状“a”和未命名的“b”的填充色改为 #A86350',q(*map(str,range(25)))])
def test_no_broad_or_composite_permission(s):assert requested_fill(s) is None


def test_distinct_matched_selectors_only_for_explicit_ops_and_stale_source(tmp_path):
    src=fixture(tmp_path/'source.pptx');req=q('front','back-id')
    permitted=[{'slide':2,'semantic_id':'back-id','fill_rgb':'#a86350'},{'slide':2,'name':'front','fill_rgb':'a86350'}]
    assert run_request(req,sources=src,destination=tmp_path/'ok.pptx',operations=permitted)['status']=='succeeded'
    for ops in ([permitted[0]], [permitted[1],permitted[1]], [permitted[0],{**permitted[1],'opacity':0}],
                [permitted[0],{**permitted[1],'name':'unselected twin'}], [permitted[0],{**permitted[1],'fill_rgb':'000000'}]):
        dst=tmp_path/'no.pptx';r=run_request(req,sources=src,destination=dst,operations=ops)
        assert r['status']!='succeeded' and not dst.exists()
    bound=bind_saved_fill(src,requested_fill(req));pr=Presentation(src);pr.slides[0].shapes[0].name='changed since binding';pr.save(src)
    with pytest.raises(ValueError,match='SHA256'):patch_pptx(src,tmp_path/'stale.pptx',bound['operations'],expected_sha256=bound['source_sha256'])
    assert not (tmp_path/'stale.pptx').exists()

def test_24_named_shapes_large_brief_keeps_native_ids_and_scientific_warning(tmp_path,capsys):
    src=tmp_path/'large.pptx';pr=Presentation();pr.slides.add_slide(pr.slide_layouts[6])
    p=pr.slides.add_slide(pr.slide_layouts[6]);names=[f'patch-{i:02}' for i in range(24)]
    for i,n in enumerate(names):
        z=p.shapes.add_shape(MSO_SHAPE.RECTANGLE,Mm(5+i*3),Mm(20),Mm(2),Mm(8));z.name=n
        z.fill.solid();z.fill.fore_color.rgb=RGBColor.from_string('427F68')
    p.shapes.add_textbox(Mm(10),Mm(44),Mm(40),Mm(10)).text='CO₂';pr.save(src)
    main(['--request',q(*names),'--source',str(src),'--brief','--execute','--output',str(tmp_path/'new.pptx')])
    r=json.loads(capsys.readouterr().out);assert r['status']=='succeeded';report=r['result']['metadata']['report']
    assert [v['name'] for v in report['changes']]==names and len({v['shape_id'] for v in report['changes']})==24
    assert any('Unicode script characters' in w for w in report['validation']['warnings'])
    assert report['validation']['powerpoint']=='not performed' and report['source_sha256']==sha256(src.read_bytes()).hexdigest()
