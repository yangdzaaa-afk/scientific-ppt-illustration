# SPDX-License-Identifier: MIT
"""Ordinal requests over registered measured families, not generic left-to-right shape discovery."""
from copy import deepcopy
from pathlib import Path
import json
from zipfile import ZipFile
import pytest
from lxml import etree as E
from test_reference_ruled_plane import weave_fixture,propose,run_request,N
from ruled_ordinal_fill import REG,requested

ASK='只把第1页织物区域内从左往右数第三根条带改成 #14917E，其余不变。'
REBUILD='根据这张参考图原样重建可编辑的原生 PPT，保留交织网。'

@pytest.fixture(scope='module')
def decks(tmp_path_factory):
    t=tmp_path_factory.mktemp('weave');src,d,_=weave_fixture(t)
    declared=t/'d.json';declared.write_text(json.dumps(d))
    propose(src,declared,t/'m',whole_page=True);base=json.loads((t/'m/candidate-plan.json').read_text())
    out={}
    for mode in ('one','extra','old','diagonal'):
        p=deepcopy(base);p['source']=src.name
        g=p['scene_ir']['objects'][0];u=g['children'][1]
        if mode=='extra':
            copy=deepcopy(u)
            copy['id']='Other-u'
            for j,n in enumerate(copy['children'],1):n['id']=f'Other-u-{j:02d}'
            p['scene_ir']['objects'].append(copy)
        elif mode=='diagonal':
            def spin(obj):
                for cmd in obj.get('geometry',{}).get('commands',[]):
                    if len(cmd)==3:
                        x,y=cmd[1]-122,cmd[2]-94;cmd[1:]=[122+.4*(x-y),94+.4*(x+y)]
                for child in obj.get('children',[]):spin(child)
            spin(g)
        elif mode=='old':
            for f in g['children'][1:]:del f['metadata'][REG]
        file=t/(mode+'.json');file.write_text(json.dumps(p))
        r=run_request(REBUILD,sources=[src,file],destination=t/mode)
        assert r['status']=='succeeded';out[mode]=t/mode/'figure.pptx'
    return out


def rewrite(source,out,change):
    with ZipFile(source) as z,ZipFile(out,'w') as w:
        for item in z.infolist():
            data=z.read(item)
            if item.filename=='ppt/slides/slide1.xml':
                tree=E.fromstring(data);change(tree);data=E.tostring(tree)
            w.writestr(item,data)


def colors(source):
    with ZipFile(source) as z:
        t=E.fromstring(z.read('ppt/slides/slide1.xml'))
        return {n.find('p:nvSpPr/p:cNvPr',N).get('name'):n.find('p:spPr/a:solidFill/a:srgbClr',N).get('val')
                for n in t.xpath('.//p:sp',namespaces=N)}


@pytest.mark.parametrize('query,target',[(ASK,'Interlace-u-03'),
    (ASK.replace('从左往右数','从左数'),'Interlace-u-03'),(ASK.replace('左往右','右到左'),'Interlace-u-02'),(ASK.replace('左往右','下往上'),'Interlace-v-01'),
    (ASK.replace('左往右','上到下'),'Interlace-v-03'),
    ('请把条带组“Interlace-u”中从右往左数第2根条带的填充色设为 #14917E。','Interlace-u-03')])
def test_real_saved_edit_uses_slide_direction_not_xml_order(decks,tmp_path,query,target):
    src=decks['one'];out=tmp_path/'edited.pptx';before=colors(src)
    r=run_request(query,sources=[src],destination=out);assert r['status']=='succeeded'
    assert colors(out)=={**before,target:'14917E'}
    with ZipFile(src) as a,ZipFile(out) as b:assert {n for n in a.namelist() if a.read(n)!=b.read(n)}=={'ppt/slides/slide1.xml'}


def test_current_geometry_beats_old_number_and_xml_order(decks,tmp_path):
    def swap(t):
        q=t.xpath('.//p:sp[p:nvSpPr/p:cNvPr/@name="Interlace-u-01" or p:nvSpPr/p:cNvPr/@name="Interlace-u-03"]/p:spPr/a:xfrm/a:off',namespaces=N)
        a,b=q[0].get('x'),q[1].get('x');q[0].set('x',b);q[1].set('x',a)
    shuffled=tmp_path/'repositioned.pptx';rewrite(decks['one'],shuffled,swap)
    out=tmp_path/'edited.pptx';r=run_request(ASK,sources=[shuffled],destination=out)
    assert r['status']=='succeeded' and colors(out)=={**colors(shuffled),'Interlace-u-01':'14917E'}


@pytest.mark.parametrize('mode,query',[('one',ASK.replace('第三根','第九根')),('one',ASK.replace('左往右','左往上')),
    ('one',ASK.replace('从左往右数','')),('one',ASK.replace('其余不变','再移动标签')),
    ('extra',ASK),('diagonal',ASK),('old',ASK),('one',ASK.replace('第1页','第2页')),('one',ASK.replace('织物区域','矩形试样'))])
def test_ambiguous_missing_or_compound_requests_never_write(decks,tmp_path,mode,query):
    out=tmp_path/'blocked.pptx';r=run_request(query,sources=[decks[mode]],destination=out)
    assert r['status']!='succeeded' and not out.exists()


def test_named_family_disambiguates_without_ever_needing_leaf_id(decks,tmp_path):
    src=decks['extra'];out=tmp_path/'edited.pptx'
    r=run_request(ASK.replace('织物区域','条带组“Other-u”'),sources=[src],destination=out)
    assert r['status']=='succeeded' and colors(out)=={**colors(src),'Other-u-03':'14917E'}


@pytest.mark.parametrize('fault',['overlap','hidden','missing','flipped','off-slide','outline','other-op'])
def test_unverified_current_peer_or_external_operation_blocks(decks,tmp_path,fault):
    def mutate(t):
        g=t.xpath('.//p:grpSp[p:nvGrpSpPr/p:cNvPr/@name="Interlace-u"]',namespaces=N)[0]
        first,second=g.findall('p:sp',N)[:2]
        if fault=='overlap':second.find('p:spPr/a:xfrm/a:off',N).set('x',first.find('p:spPr/a:xfrm/a:off',N).get('x'))
        if fault=='off-slide':g.find('p:grpSpPr/a:xfrm/a:off',N).set('x','-1780000')
        if fault=='outline':first.find('p:spPr/a:ln/a:noFill',N).tag='{'+N['a']+'}solidFill'
        if fault=='hidden':first.find('p:nvSpPr/p:cNvPr',N).set('hidden','1')
        if fault=='missing':g.remove(first)
        if fault=='flipped':g.find('p:grpSpPr/a:xfrm',N).set('flipH','1')
    src=tmp_path/'altered.pptx';rewrite(decks['one'],src,mutate);out=tmp_path/'blocked.pptx'
    ops=[{'slide':1,'name':'Interlace-v-02','fill_rgb':'14917E'}] if fault=='other-op' else None
    r=run_request(ASK,sources=[src],destination=out,operations=ops)
    assert r['status']!='succeeded' and not out.exists()


def test_no_ordinal_inside_caption_and_one_digit_not_whole_slide():
    assert requested('图注中提到：“'+ASK+'”') is None
    assert requested('把第三根改蓝') is None


def test_single_slide_default_not_a_guess_at_current_slide(decks,tmp_path):
    from pptx import Presentation
    p=Presentation(decks['one']);p.slides.add_slide(p.slide_layouts[6]);src=tmp_path/'two.pptx';p.save(src)
    out=tmp_path/'unknown.pptx';r=run_request(ASK.replace('第1页',''),sources=[src],destination=out)
    assert r['status']=='needs_input' and not out.exists()
    assert run_request(ASK,sources=[src],destination=out)['status']=='succeeded'
