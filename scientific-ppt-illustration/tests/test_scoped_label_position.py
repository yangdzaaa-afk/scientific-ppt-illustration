# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Mm
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from edit_native import N,set_semantic_metadata
from named_label_edit import requested_edit,bind_saved_label
from scientific_ppt import plan_request,run_request

ASK='把第1页组“Outer”里的标签“Note”向右移动2毫米，其余对象不动。'
def deck(path,variant=''):
    p=Presentation();s=p.slides.add_slide(p.slide_layouts[6]);sh=s.shapes
    outer=sh.add_group_shape();outer.name='Outer';inner=outer.shapes.add_group_shape();inner.name='Inner'
    def box(g,typ,x,y,w,h,name):
        t=(g.add_shape(MSO_SHAPE.RECTANGLE,Mm(x),Mm(y),Mm(w),Mm(h)) if typ=='shape' else
           g.add_textbox(Mm(x),Mm(y),Mm(w),Mm(h)));t.name=name;return t
    # Two differently scaled and shifted parent frames and local offsets outside the slide.
    box(inner.shapes,'shape',900,700,64,64,'inner field')
    t=box(inner.shapes,'text',910,712,12,8,'Note');t.text='R3'
    if variant=='duplicate member':box(inner.shapes,'text',930,720,7,5,'Note').text='other'
    box(outer.shapes,'shape',400,300,80,80,'outer field')
    inner.left=Mm(412);inner.top=Mm(320);inner.width=Mm(32);inner.height=Mm(48)
    # python-pptx recalc is not our coordinate oracle: explicitly set author's full parent window last.
    xf=outer._element.find('p:grpSpPr/a:xfrm',N)
    for tag,vals in [('off',(20,40)),('ext',(120,80)),('chOff',(400,300)),('chExt',(80,80))]:
        n=xf.find('a:'+tag,N);keys=('x','y') if tag.endswith(('ff','Off')) else ('cx','cy')
        for k,v in zip(keys,vals):n.set(k,str(int(Mm(v))))
    ctl=sh.add_group_shape();ctl.name='Outer' if variant=='duplicate owner' else 'Other'
    box(ctl.shapes,'text',25,150,12,8,'Note').text='control'
    gt=outer._element;ti=t._element;fx=gt.find('p:grpSpPr/a:xfrm',N)
    if variant=='rot':outer.rotation=20
    if variant=='flip':fx.set('flipV','true')
    if variant=='bad scale':fx.find('a:chExt',N).set('cx','0')
    if variant=='hidden':gt.find('p:nvGrpSpPr/p:cNvPr',N).set('hidden','1')
    if variant=='locked':E.SubElement(gt.find('p:nvGrpSpPr/p:cNvGrpSpPr',N),'{'+N['a']+'}grpSpLocks',noMove='true')
    if variant=='source owner':set_semantic_metadata(outer,{'role':'site_set','xy':True})
    if variant=='inherited scene':E.SubElement(gt.find('p:grpSpPr',N),'{'+N['a']+'}scene3d')
    if variant=='unknown extension':
        li=E.SubElement(gt.find('p:nvGrpSpPr/p:cNvPr',N),'{'+N['a']+'}extLst');E.SubElement(li,'{'+N['a']+'}ext',uri='unknown')
    if variant in ('attached note','attached owner'):
        c=sh.add_connector(1,Mm(20),Mm(50),Mm(28),Mm(62));c.begin_connect(t if variant=='attached note' else outer,0)
        c._element.find('.//a:stCxn',N).set('id',f"{t.shape_id if variant=='attached note' else outer.shape_id:04d}")
    if variant=='animated owner':
        tim=E.SubElement(s._element,'{'+N['p']+'}timing');build=E.SubElement(tim,'{'+N['p']+'}bldLst');E.SubElement(build,'{'+N['p']+'}bldP',spid=str(outer.shape_id),grpId='0')
    if variant=='off slide':fx.find('a:off',N).set('x',str(-int(Mm(200))))
    if variant=='outside frame':t.left=Mm(962)
    if variant=='root lock':
        n=s._element.find('p:cSld/p:spTree/p:nvGrpSpPr/p:cNvGrpSpPr',N);E.SubElement(n,'{'+N['a']+'}grpSpLocks',noSelect='1')
    if variant=='nonidentity slide':
        tree=s._element.find('p:cSld/p:spTree/p:grpSpPr',N);new=E.SubElement(tree,'{'+N['a']+'}xfrm')
        for c in fx:new.append(E.fromstring(E.tostring(c)))
    p.save(path)
    return path


def test_live_nested_frame_brief_and_two_serialized_edits(tmp_path):
    f=deck(tmp_path/'source.pptx');orig=f.read_bytes();group='Outer'
    for idx,(q,xy) in enumerate([(ASK,[45.5,69,9,6]),(ASK.replace('向右移动2毫米','向上移动0.10英寸'),[47.5,69,9,6])]):
        b=plan_request(q,sources=f)['source_binding'];assert b['state']=='bound_not_executed'
        target=b['targets'][0];assert target['before_bounds_emu']==[int(Mm(v)) for v in xy]
        after=list(target['before_bounds_emu'])
        if idx:after[1]-=91440
        else:after[0]+=72000
        assert target['after_bounds_emu']==after and target['scope']['descendant_depth']==2
        out=tmp_path/f'edit{idx}.pptx';assert run_request(q,sources=f,destination=out)['status']=='succeeded'
        with ZipFile(f) as z,ZipFile(out) as w:
            assert {k for k in z.namelist() if z.read(k)!=w.read(k)}<={'ppt/slides/slide1.xml','docProps/core.xml'}
            base,candidate=[E.fromstring(pkg.read('ppt/slides/slide1.xml')) for pkg in (z,w)]
            def get(root):return root.xpath('.//p:sp[p:nvSpPr/p:cNvPr[@id=$i]]/p:spPr/a:xfrm/a:off',namespaces=N,i=str(target['shape_id']))[0]
            before,changed=get(base),get(candidate);assert dict(before.attrib)!=dict(changed.attrib)
            changed.attrib.update(before.attrib);assert E.tostring(base,method='c14n')==E.tostring(candidate,method='c14n')
        f=out
    assert (tmp_path/'source.pptx').read_bytes()==orig


@pytest.mark.parametrize('variant',['duplicate member','duplicate owner','rot','flip','bad scale','hidden','locked','source owner','inherited scene','unknown extension','attached note','attached owner','animated owner','off slide','outside frame','root lock','nonidentity slide'])
def test_ineligible_or_ambiguous_group_member_refuses(tmp_path,variant):
    f=deck(tmp_path/'source.pptx',variant);data=f.read_bytes()
    with pytest.raises(ValueError):bind_saved_label(f,requested_edit(ASK))
    assert f.read_bytes()==data


@pytest.mark.parametrize('q',['在第一步结果里，'+ASK,ASK+'再移动邻组',ASK.replace('2毫米','2像素'),ASK.replace('向右','向右并向上'), '不要'+ASK])
def test_single_clause_or_no_authority(tmp_path,q):
    f=deck(tmp_path/'source.pptx');out=tmp_path/'no.pptx'
    assert run_request(q,sources=f,destination=out)['status']!='succeeded' and not out.exists()


def test_no_undeclared_group_or_replacement_ops(tmp_path):
    f=deck(tmp_path/'source.pptx');out=tmp_path/'no.pptx'
    for q,args in [(ASK.replace('组“Outer”里的',''),{}),(ASK,{'operations':[{'slide':1,'shape_id':3,'move_mm':[20,0]}]}),(ASK,{'assemble':True})]:
        assert run_request(q,sources=f,destination=out,**args)['status']!='succeeded' and not out.exists()
    assert run_request(ASK,sources=[f,f],destination=out)['status']!='succeeded' and not out.exists()

@pytest.mark.parametrize('stale',['offset','identity','preview'])
def test_rebind_real_group_and_slide_delta_before_write(tmp_path,monkeypatch,stale):
    import scientific_ppt
    f=deck(tmp_path/'source.pptx');out=tmp_path/'no.pptx';data=f.read_bytes()
    execute=scientific_ppt.execute_plan
    def changed(plan,*args,**kwargs):
        step=next(n for n in plan['workflow']['nodes'] if n['action'].startswith('route:'))
        run=step['metadata']['execution']
        if stale=='offset':run['operations'][0]['move_mm']=[3,0]
        elif stale=='identity':run['operations'][0]['shape_id']=2
        else:run['native_label_binding']['targets'][0]['before_bounds_emu'][0]+=10
        return execute(plan,*args,**kwargs)
    monkeypatch.setattr(scientific_ppt,'execute_plan',changed)
    result=run_request(ASK,sources=f,destination=out)
    assert result['status']=='failed' and not out.exists() and f.read_bytes()==data
