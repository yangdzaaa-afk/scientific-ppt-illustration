# SPDX-License-Identifier: MIT
"""Slide-bounded inspection in real presentation order; a short result never validates other slides."""
from hashlib import sha256
from pathlib import Path
from io import BytesIO
from PIL import Image
import json,sys
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N
from pptx_object_inventory import inspect,intent,requested
from scientific_ppt import main
from task_router import route

Q='请先清点这份 PPTX 第2页的原生图表和图片，不修改原文件。'
A='请先清点这份 PPTX 里的原生图表和图片，不修改原文件。'


@pytest.mark.parametrize('q,slide',[(Q,2),('请问这份演示文稿的第３页有哪些原生图表，哪些是图片？',3),
    ('List all native charts and pictures on slide 12 of the attached PPTX without editing it.',12),
    (A,None)])
def test_scope_is_part_of_whole_request(q,slide):
    planned=route(q)
    assert intent(q)=={'slide':slide} and 'pptx_object_inventory' in planned['matched_triggers']
    assert planned.get('parameters',{}).get('requested_slide')==slide


@pytest.mark.parametrize('s', ['第0页','第2至5页','第2页及第3页','第2页的每页的','第2页各页的'])
def test_no_implicit_range_or_contradictory_scope(s):
    assert not requested('清点这份 PPTX '+s+'原生图表')


@pytest.mark.parametrize('q', ['不要列出这份PPT第2页的图片','只清点PPT第2页的原生图表，然后换色',
    '把图注改成“清点PPT第2页的原生图表”','List native charts on slide 2 of my PPTX and export them'])
def test_inspection_is_not_an_implied_edit(q):assert not requested(q)


def fixture(path):
    prs=Presentation()
    for i in (1,2,3):
        sh=prs.slides.add_slide(prs.slide_layouts[6]).shapes
        for j in range(10):
            n=sh.add_shape(MSO_SHAPE.OVAL,1000+j*2500,1000,2000,2000);n.name=f'p{i}-circle-{j}'
        chartdata=ChartData();chartdata.categories=['A','B'];chartdata.add_series('synthetic', (2,1))
        sh.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,3000,4000,110000,110000,chartdata).name=f'p{i}-chart'
        image=BytesIO();Image.new('RGB',(4,3),'#355868').save(image,'PNG');image.seek(0)
        sh.add_picture(image,4500,3000,17000,14000).name=f'p{i}-picture'
    prs.save(path)
    return path


def write_parts(source,dest,edit):
    with ZipFile(source) as z:parts={n:z.read(n) for n in z.namelist()}
    edit(parts)
    with ZipFile(dest,'w') as z:
        for n,data in parts.items():z.writestr(n,data)
    return dest


def test_display_order_selected_only_and_full_digest(tmp_path,monkeypatch):
    def change(parts):
        p='ppt/presentation.xml';r=E.fromstring(parts[p]);ids=r.find('p:sldIdLst',N)
        ids.insert(0,ids[-1]);parts[p]=E.tostring(r)
        parts['ppt/slides/slide3.xml']=b'broken unselected slide data'
        p='ppt/slides/slide1.xml';r=E.fromstring(parts[p]);r.set('show','0')
        tree=r.find('.//p:spTree',N);E.SubElement(tree,'{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
        parts[p]=E.tostring(r)
    src=write_parts(fixture(tmp_path/'plain.pptx'),tmp_path/'reordered.pptx',change)
    reads=[];old=ZipFile.read
    def logged(z,name,*a,**kw):
        if isinstance(name,str) and name.startswith('ppt/slides/'):reads.append(name)
        return old(z,name,*a,**kw)
    monkeypatch.setattr(ZipFile,'read',logged)
    h=sha256(src.read_bytes()).hexdigest()
    report=inspect(src,h,slide=2);p,=report['slides']
    assert p['slide']==2 and p['part']=='ppt/slides/slide1.xml' and report['page_selection']['total_slides']==3
    assert p['object_structure']['slide_hidden'] and p['object_structure']['unresolved_alternate_shape_containers']==1
    assert p['object_structure']['chart_frame_examples']==[{'name':'p1-chart','shape_id':12}]
    assert reads==['ppt/slides/slide1.xml','ppt/slides/_rels/slide1.xml.rels']
    with pytest.raises(ValueError,match='freezing'):inspect(src,'0'*64,slide=2)
    with pytest.raises((ValueError,E.XMLSyntaxError)):inspect(src,h)  # never cached as a clean whole presentation
    for bad in (0,4,True,2.0):
        with pytest.raises(ValueError,match='outside'):inspect(src,h,slide=bad)


def test_one_real_cli_brief_with_full_selected_report_and_package_guards(tmp_path,capsys):
    src=fixture(tmp_path/'original.pptx');raw=src.read_bytes();out=tmp_path/'selected.json'
    main(['--source',str(src),'--request',Q,'--brief'])
    plan=json.loads(capsys.readouterr().out)
    assert (plan['entry'],plan['executor'],plan['parameters']['requested_slide'])==(
        'scripts/scientific_ppt.py','scripts/pptx_object_inventory.py',2)
    assert not plan['candidates']  # unrelated generic drawing tools are not alternate inventory entries
    args=['--source',str(src),'--request',Q,'--brief','--execute','--audit-json',str(out)]
    main(args);result=json.loads(capsys.readouterr().out);meta=result['result']['metadata'];r=meta['report'];page,=r['slides']
    assert not meta['host_started'] and meta['completion_claim']=='source_inventory_only' and not result['deliverable_ready']
    assert page['ellipse_count']==10 and page['ellipse_names_omitted']==4
    assert page['ellipses']==[f'p2-circle-{j}' for j in [0,1,2,7,8,9]]
    assert page['chart_frame_examples']==[{'name':'p2-chart','shape_id':12}] and page['chart_frames']==1
    full=json.loads(out.read_bytes());fpage,=full['slides']
    assert page['picture_examples']==[{'name':'p2-picture','shape_id':13}]
    assert len(fpage['shapes'])==12 and full['source_sha256']==sha256(raw).hexdigest()
    assert sha256(out.read_bytes()).hexdigest()==result['audit_json']['sha256'] and src.read_bytes()==raw
    assert r['editability_boundary']==full['editability_boundary']
    keep=out.read_bytes()
    with pytest.raises(SystemExit):main(args)
    assert out.read_bytes()==keep and src.read_bytes()==raw

def test_existing_ole_declarations_and_verified_package_rows_not_sampled():
    # Repository's existing demo package; no OLE server or external target opens.
    src=Path(__file__).resolve().parents[2]/'docs/gallery/output/xas/figure.pptx'
    digest=sha256(src.read_bytes()).hexdigest()
    full=inspect(src,digest);sel=inspect(src,digest,slide=1)
    f=full['slides'][0]['object_structure'];p=sel['slides'][0]['object_structure']
    assert p['declared_ole_frames']==f['declared_ole_frames'] and len(p['declared_ole_frames'])==4
    assert p['packaged_compound_objects']==f['packaged_compound_objects'] and all(
        v['host_edit_verified'] is False for v in p['packaged_compound_objects'])
    assert full['editability_boundary']==sel['editability_boundary']

@pytest.mark.parametrize('words',[
    'List the native charts and pictures in the attached PPTX on slide 2 without editing it.',
    'Please list all pictures and editable charts in my PowerPoint presentation on slide 2; read-only.',
    '请只读检查这份PPTX的第2页，分别列出原生图表和图片，不改文件。',
    '只读查看当前幻灯片第２页，列出图片与可编辑图表。'])
def test_deck_first_inventory_reuses_existing_scoped_public_readback(words,tmp_path,capsys):
    src=fixture(tmp_path/'source.pptx');old=src.read_bytes()
    probe=lambda q: main(['--source',str(src),'--request',q,'--brief','--execute'])
    probe(words);actual=json.loads(capsys.readouterr().out)
    probe(Q);control=json.loads(capsys.readouterr().out)
    assert actual==control and actual['status']=='succeeded'
    meta=actual['result']['metadata'];assert not meta['host_started'] and actual['result']['path'] is None
    p,=meta['report']['slides'];assert p['slide']==2
    assert p['chart_frame_examples']==[{'name':'p2-chart','shape_id':12}]
    assert p['picture_examples']==[{'name':'p2-picture','shape_id':13}]
    assert src.read_bytes()==old and list(tmp_path.iterdir())==[src]


@pytest.mark.parametrize('words',[
    'List native charts and pictures in my PPTX on slide without editing it.',
    'List native charts and pictures in my PPTX on slides 2 and 3.',
    'List native charts and pictures in my PPTX on slide 2, then export them.',
    'Do not list native charts and pictures in my PPTX on slide 2.',
    '只读检查这份PPTX，分别列出原生图表和图片，不改文件。',
    '只读检查这份PPTX的第2至4页，分别列出原生图表和图片。',
    '请只读检查这份PPTX的第2页和第3页，分别列出原生图表和图片。',
    '不要只读检查这份PPTX的第2页，分别列出原生图表和图片。',
    '请只读检查这份PPTX的第2页，分别列出原生图表和图片，然后合并图片。'])
def test_deck_first_inventory_does_not_invent_scope_or_drop_a_clause(words):
    assert intent(words) is None and 'pptx_object_inventory' not in route(words).get('matched_triggers',[])
