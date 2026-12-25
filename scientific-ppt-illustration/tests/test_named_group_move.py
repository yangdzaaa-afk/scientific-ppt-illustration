# SPDX-License-Identifier: MIT
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as E
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.util import Mm, Pt
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from edit_native import N, patch_pptx, set_semantic_metadata
from office_output import EDITOR, username
from named_group_move import requested_move
from scientific_ppt import main, run_request, plan_request


def q(name='Cell', direction='右', amount='2', slide=1):
    return f'将第{slide}页的组“{name}”整体向{direction}移动 {amount} mm'


def part(path):
    with ZipFile(path) as z: return {k: z.read(k) for k in z.namelist()}


def group(root, name):
    return root.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr[@name=$n]]', namespaces=N, n=name)[0]


def canon(x):
    return E.tostring(x, method='c14n')


def assert_only_translation(src, dst, group_name, units):
    a, b = part(src), part(dst); assert set(a) == set(b)
    changes = {k for k in a if a[k] != b[k]}
    if 'docProps/core.xml' in changes:
        original, now = [E.fromstring(p['docProps/core.xml']) for p in (a,b)]
        previous, current = original.find(EDITOR), now.find(EDITOR)
        assert current.text == username()
        if previous is None: now.remove(current)
        else: current.text = previous.text
        assert canon(original) == canon(now)
        changes.remove('docProps/core.xml')
    assert changes == {'ppt/slides/slide1.xml'}
    original, now = [E.fromstring(p['ppt/slides/slide1.xml']) for p in (a,b)]
    old, new = [group(root, group_name).find('p:grpSpPr/a:xfrm/a:off', N) for root in (original,now)]
    for k, delta in zip(('x','y'), units):
        assert int(new.get(k)) == int(old.get(k)) + delta
        new.set(k, old.get(k))
    assert canon(original) == canon(now)
    assert Presentation(dst).slides[0].shapes


def diagram(path, mode='internal'):
    prs = Presentation(); s = prs.slides.add_slide(prs.slide_layouts[6])
    g = s.shapes.add_group_shape(); g.name='Cell'; set_semantic_metadata(g, {'id':'cell:2'})
    sub = g.shapes.add_group_shape(); sub.name='Electrodes'
    def obj(rows, name, x, y):
        a = rows.add_shape(MSO_SHAPE.OVAL,Mm(x),Mm(y),Mm(10),Mm(8)); a.name=name
        a.fill.solid(); a.fill.fore_color.rgb=RGBColor.from_string('18A478')
        a.text='Zn'; r=a.text_frame.paragraphs[0].runs[0]; r.font.size=Pt(13); r.font.italic=True
        return a
    a=obj(sub.shapes,'working',28,20); b=obj(g.shapes,'counter',53,39)
    far=obj(s.shapes,'outside',92,28)
    rows=s.shapes if mode in ('outside-child','outside-group') else g.shapes
    z=rows.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(38),Mm(24),Mm(53),Mm(43)); z.name='wire'
    z.begin_connect(g if mode=='outside-group' else a,0 if mode=='outside-group' else 3)
    z.end_connect(far if mode in ('outside-child','inside-outside','outside-group') else b,1)
    if mode=='duplicate': far.name='Cell'
    if mode=='collision':far.name='cell:2'
    if mode=='hidden': g._element.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
    if mode=='locked':
        ext = g._element.find('p:nvGrpSpPr/p:cNvGrpSpPr',N)
        E.SubElement(ext,'{'+N['a']+'}grpSpLocks',noMove='1')
    if mode=='bad endpoint':
        z._element.find('p:nvCxnSpPr/p:cNvCxnSpPr/a:stCxn',N).set('id','9990')
    if mode=='duplicate endpoint': far._element.find('p:nvSpPr/p:cNvPr',N).set('id',str(a.shape_id))
    if mode=='rotated parent': g.rotation=25
    if mode=='scaled parent': g.width=g.width*2
    if mode=='scaled parent':
        # The nested-group move would cross the wire to its sibling. Remove the
        # fixture-only connector to exercise parent scaling by itself.
        z._element.getparent().remove(z._element)
    prs.save(path); return path


@pytest.mark.parametrize('file, name, direction, delta',[('apparatus','tank','右',(72000,0)),('mechanism','hop','下',(0,72000))])
def test_existing_gallery_sources_match_explicit_move_and_leave_source_untouched(tmp_path, file,name,direction,delta):
    src=ROOT.parent/'docs'/'gallery'/(file+'.pptx'); orig=src.read_bytes(); query=q(name,direction)
    plan=plan_request(query,sources=[src]); bind=plan['source_binding']
    assert bind['state']=='bound_not_executed' and bind['target_count']==1
    assert bind['source_sha256']==sha256(orig).hexdigest() and bind['targets'][0]['name']==name
    assert bind['targets'][0]['descendant_count']>1
    out=tmp_path/'actual.pptx'; control=tmp_path/'control.pptx'
    assert run_request(query,sources=[src],destination=out)['status']=='succeeded'
    patch_pptx(src,control,[{'slide':1,'name':name,'move_mm':[v/36000 for v in delta]}])
    assert part(out)==part(control);assert_only_translation(src,out,name,delta)
    assert src.read_bytes()==orig


def test_brief_and_twice_saved_group_with_internal_connector_and_manual_child(tmp_path, capsys):
    src=diagram(tmp_path/'source.pptx'); query=q('cell:2'); old=src.read_bytes()
    main(['--brief','--request',query,'--source',str(src)])
    binding=json.loads(capsys.readouterr().out)['source_binding']
    assert binding['state']=='bound_not_executed' and set(tmp_path.iterdir())=={src}
    assert binding['targets'][0]['semantic_id']=='cell:2'
    for i in range(2):
        dest=tmp_path/f'saved-{i}.pptx'
        main(['--brief','--execute','--request',query,'--source',str(src),'--output',str(dest)])
        assert json.loads(capsys.readouterr().out)['status']=='succeeded'
        assert_only_translation(src,dest,'Cell',(72000,0))
        identifiers = E.fromstring(part(dest)['ppt/slides/slide1.xml']).xpath('.//a:stCxn/@id|.//a:endCxn/@id',namespaces=N)
        assert len(identifiers)==2
        src=dest
    assert (tmp_path/'source.pptx').read_bytes()==old


@pytest.mark.parametrize('mode,groupname',[
    ('outside-child','Cell'),('inside-outside','Cell'),('outside-group','Cell'),
    ('bad endpoint','Cell'),('duplicate endpoint','Cell'),('duplicate','Cell'),
    ('collision','cell:2'),('hidden','Cell'),('locked','Cell'),('internal','outside'),
    ('rotated parent','Electrodes'),('internal','absent')])
def test_refuses_ambiguous_unmovable_or_cross_boundary(tmp_path,mode,groupname):
    src=diagram(tmp_path/'orig.pptx',mode); dest=tmp_path/'out.pptx'; query=q(groupname)
    src_bytes=src.read_bytes()
    b=plan_request(query,sources=[src])['source_binding']
    assert b['state']=='invalid_supplied_input' and 'targets' not in b
    assert run_request(query,sources=[src],destination=dest)['status']!='succeeded'
    if mode in ('outside-child','inside-outside','outside-group','bad endpoint','duplicate endpoint'):
        with pytest.raises(ValueError,match='duplicate shape IDs' if mode=='duplicate endpoint' else 'connector'):
            patch_pptx(src,dest,[{'slide':1,'name':'Cell','move_mm':[2,0]}])
    assert not dest.exists() and src.read_bytes()==src_bytes


def test_nested_group_translation_uses_page_mm_not_raw_local_coordinates(tmp_path):
    src=diagram(tmp_path/'scaled.pptx','scaled parent'); out=tmp_path/'result.pptx'
    assert run_request(q('Electrodes'),sources=[src],destination=out)['status']=='succeeded'
    assert_only_translation(src,out,'Electrodes',(36000,0))


@pytest.mark.parametrize('query',[
    '将组“Cell”整体向上移动 4 mm','将第1页的组向右移动 2 mm',q(amount='0'),q(slide=2)])
def test_incomplete_scope_no_output(tmp_path,query):
    src=diagram(tmp_path/'orig.pptx');out=tmp_path/'no.pptx'
    assert not plan_request(query,sources=[src])['source_binding'].get('targets')
    assert run_request(query,sources=[src],destination=out)['status']!='succeeded' and not out.exists()


def test_conflicting_operation_and_existing_destination(tmp_path):
    src=diagram(tmp_path/'orig.pptx'); out=tmp_path/'out.pptx'
    result=run_request(q(),sources=[src],destination=out,operations=[{'slide':1,'name':'outside','rename':'changed'}])
    assert result['status']!='succeeded' and not out.exists()
    out.write_bytes(b'protect')
    result=run_request(q(),sources=[src],destination=out)
    assert result['status']!='succeeded' and out.read_bytes()==b'protect'


@pytest.mark.parametrize('query',[
    '请解释第1页的组“Cell”整体向右移动 2 mm 的含义',q()+'，顺便改箭头颜色',
    '把题注改为“将第1页的组“Cell”整体向右移动 2 mm”',
    '将第1页的组“Cell”和“Other”整体向右移动 2 mm',q().replace('mm','px'),
    '请先不动第1页的组“Cell”整体向右移动 2 mm'])
def test_full_single_action_only(query):
    assert requested_move(query) is None


def test_latest_manual_child_and_new_source_digest_are_preserved(tmp_path):
    src=diagram(tmp_path/'original.pptx')
    # Hand-edit a grandchild, not a scene recipe; re-open that exact file.
    p=Presentation(src);g=next(x for x in p.slides[0].shapes if x.name=='Cell')
    sub=next(x for x in g.shapes if x.name=='Electrodes')
    manual=next(x for x in sub.shapes if x.name=='working')
    manual.fill.fore_color.rgb=RGBColor.from_string('674695')
    run=manual.text_frame.paragraphs[0].runs[0];run.text='Cu';run.font.italic=False
    run.font.color.rgb=RGBColor.from_string('A7BC3F')
    latest=tmp_path/'manual.pptx';p.save(latest);out=tmp_path/'after.pptx'
    bound=plan_request(q(),sources=[latest])['source_binding']
    assert bound['source_sha256']==sha256(latest.read_bytes()).hexdigest()!=sha256(src.read_bytes()).hexdigest()
    assert run_request(q(),sources=[latest],destination=out)['status']=='succeeded'
    assert_only_translation(latest,out,'Cell',(72000,0))
    saved=group(E.fromstring(part(out)['ppt/slides/slide1.xml']),'Cell')
    assert 'Cu' in saved.xpath('.//a:t/text()',namespaces=N)
    colors=saved.xpath('.//a:srgbClr/@val',namespaces=N)
    assert '674695' in colors and 'A7BC3F' in colors


def test_incomplete_native_offset_yields_invalid_saved_input(tmp_path):
    src = diagram(tmp_path/'orig.pptx'); damaged=tmp_path/'bad.pptx'
    with ZipFile(src) as original, ZipFile(damaged,'w') as dest:
        for item in original.infolist():
            data=original.read(item)
            if item.filename=='ppt/slides/slide1.xml':
                xml=E.fromstring(data)
                del group(xml,'Cell').find('p:grpSpPr/a:xfrm/a:off',N).attrib['x']
                data=E.tostring(xml)
            dest.writestr(item,data)
    src_bytes=damaged.read_bytes()
    bind=plan_request(q(),sources=[damaged])['source_binding']
    assert bind['state']=='invalid_supplied_input' and 'targets' not in bind
    out=tmp_path/'out.pptx'
    assert run_request(q(),sources=[damaged],destination=out)['status']!='succeeded'
    assert not out.exists() and damaged.read_bytes()==src_bytes
