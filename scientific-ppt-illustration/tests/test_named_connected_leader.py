# SPDX-License-Identifier: MIT
"""Following a documented native site is not permission to make or repair a line."""
from copy import deepcopy
from hashlib import sha256
import json
from zipfile import ZipFile
from lxml import etree as E
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Mm
import pytest

from test_named_label_move import native,parts,question
from edit_native import N,set_semantic_metadata
from scientific_ppt import main,plan_request,run_request
from named_label_edit import requested_edit

Q=question()+'，并让相连的引线同步'

def make(tmp,case):
    base=native(tmp,'native');p=Presentation(base);s=p.slides[0];label,far,line=list(s.shapes)
    body=line._element.find('p:nvCxnSpPr/p:cNvCxnSpPr',N);a,b=[body.find('a:'+k,N) for k in ('stCxn','endCxn')]
    if case=='swap':
        for v in ('id','idx'):first=a.get(v);a.set(v,b.get(v));b.set(v,first)
        xf=line._element.find('p:spPr/a:xfrm',N)
        for k in ('flipH','flipV'):xf.set(k,'0' if xf.get(k) in ('1','true') else '1')
    if case=='free end':body.remove(b)
    if case=='no line':line._element.getparent().remove(line._element)
    if case=='second line':
        l=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(1),Mm(2),Mm(8),Mm(9));l.end_connect(label,1)
    if case=='stale fixed endpoint':far.top+=Mm(1)
    if case=='stale moving endpoint':label.left+=Mm(1)
    if case=='wrong far site':b.set('idx','7')
    if case=='dangling':b.set('id','999')
    if case=='elbow':line._element.find('p:spPr/a:prstGeom',N).set('prst','bentConnector3')
    if case=='hidden line':line._element.find('p:nvCxnSpPr/p:cNvPr',N).set('hidden','1')
    if case=='hidden far':far._element.find('p:nvSpPr/p:cNvPr',N).set('hidden','1')
    if case=='locked line':E.SubElement(body,'{'+N['a']+'}cxnSpLocks',noMove='1')
    if case=='pinned line':set_semantic_metadata(line,{'id':'route','role':'leader','anchor_id':'other'})
    if case=='known line metadata':set_semantic_metadata(line,{'id':'route','role':'leader'})
    if case=='inbound':set_semantic_metadata(far,{'id':'mi','anchor_shape_id':line.shape_id})
    if case=='animated line':
        time=E.SubElement(s._element,'{'+N['p']+'}timing');bl=E.SubElement(time,'{'+N['p']+'}bldLst')
        E.SubElement(bl,'{'+N['p']+'}bldP',spid='00'+str(line.shape_id),grpId='0')
    if case=='pinned label':set_semantic_metadata(label,{'id':'mark:A','anchor_id':'sensor','source_sha256':'d'*64})
    if case=='unknown extension':E.SubElement(line._element.find('p:nvCxnSpPr/p:cNvPr',N),'{'+N['a']+'}extLst').append(E.Element('{'+N['a']+'}ext',uri='unknown'))
    out=tmp/'source-edit.pptx';p.save(out);return out


@pytest.mark.parametrize('case,end',[('normal','start'),('swap','end'),('known line metadata','start')])
def test_saved_cli_preflight_receipt_and_repeat_only_requested_endpoint(tmp_path,capsys,case,end):
    src=make(tmp_path,case)
    for i in range(2):
        before=src.read_bytes();files=set(tmp_path.iterdir())
        main(['--brief','--request',Q,'--source',str(src)]);r=json.loads(capsys.readouterr().out)['source_binding']
        assert set(tmp_path.iterdir())==files and r['state']=='bound_not_executed' and r['source_sha256']==sha256(before).hexdigest()
        [target]=r['targets'];line=target['connector'];assert line['moving_end']==end
        for a,b,att in zip(line['before_emu'],line['after_emu'],line['attachments']):
            moving=att['shape_id']==target['shape_id'];assert att['name']==('Panel A' if moving else 'Panel B')
            assert b==[a[0]+(72000 if moving else 0),a[1]]
        out=tmp_path/f'output{i}.pptx';main(['--brief','--execute','--request',Q,'--source',str(src),'--output',str(out)])
        assert json.loads(capsys.readouterr().out)['status']=='succeeded' and src.read_bytes()==before
        orig,after=parts(src),parts(out);assert set(orig)==set(after)
        assert {n for n in orig if orig[n]!=after[n]}<={'ppt/slides/slide1.xml','docProps/core.xml'}
        old,new=[E.fromstring(z['ppt/slides/slide1.xml']) for z in (orig,after)]
        for path in ('.//p:sp[p:nvSpPr/p:cNvPr[@name="Panel A"]]/p:spPr/a:xfrm/a:off','.//p:cxnSp/p:spPr/a:xfrm'):
            a,b=[r.find(path,N) if path.startswith('.//p:cxnSp') else r.xpath(path,namespaces=N)[0] for r in (old,new)]
            b.getparent().replace(b,deepcopy(a))
        assert E.tostring(old,method='c14n')==E.tostring(new,method='c14n')
        src=out


@pytest.mark.parametrize('case',['free end','no line','second line','stale fixed endpoint','stale moving endpoint',
    'wrong far site','dangling','elbow','hidden line','hidden far','locked line','pinned line','inbound',
    'animated line','pinned label','unknown extension'])
def test_source_native_or_semantic_conflicts_do_not_publish(tmp_path,case):
    src=make(tmp_path,case);before=src.read_bytes();out=tmp_path/'no.pptx'
    r=plan_request(Q,sources=src)['source_binding']
    assert r['state']=='invalid_supplied_input' and not r.get('targets')
    if case=='pinned label':assert 'reference_reconstruction.py refresh' in r['input_issue']
    assert run_request(Q,sources=src,destination=out)['status']!='succeeded' and not out.exists()
    assert src.read_bytes()==before


def test_unrequested_implicit_sync_and_conflicting_explicit_op_do_not_apply(tmp_path):
    src=make(tmp_path,'normal');before=src.read_bytes();dst=tmp_path/'no.pptx'
    for q,ops in [(question(),None),(Q,[{'slide':1,'semantic_id':'mark:A','move_mm':[2,0]}])]:
        assert run_request(q,sources=src,destination=dst,operations=ops)['status']!='succeeded'
        assert not dst.exists() and src.read_bytes()==before

@pytest.mark.parametrize('text',[Q+'，并移动另一根线','不要'+Q,Q.replace('并让相连的引线同步','不要让相连的引线同步'),
                                 Q.replace('相连的','附近的'),Q.replace('2 毫米','若干毫米')])
def test_no_guessed_scope_or_compound(text):assert requested_edit(text) is None
