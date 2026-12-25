# SPDX-License-Identifier: MIT
"""A logical anchor is a source-side label relationship, not a native connector."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import json,sys
from lxml import etree as E
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Mm
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from edit_native import N,set_semantic_metadata
from reference_reconstruction import build
import reference_anchor_move as anchor
from scientific_ppt import main,run_request,plan_request
Q='在第1页把标签“note”向右移动 2 毫米，保留原源图关系（逻辑锚点）'
H=lambda p:sha256(p.read_bytes()).hexdigest()

@pytest.fixture(scope='module')
def sources(tmp_path_factory):
    d=tmp_path_factory.mktemp('anchor');im=d/'crop.png';Image.new('RGB',(510,250),'white').save(im)
    spec={'source':im.name,'sha256':H(im),'region_px':[20,20,400,200],'width_mm':100,'visual_review':False,
          'delivery_mode':'Native','objects':[{'kind':'ellipse','id':'seed','box_px':[150,105,45,45],'fill':'778844'},
              {'kind':'label','id':'note','anchor_id':'seed','text':'P_{1}','size_pt':9},
              {'kind':'rect','id':'hold','box_px':[310,90,40,30],'fill':'224466'}]}
    cfg=d/'source.json';cfg.write_text(json.dumps(spec));out=d/'saved';build(cfg,out)
    return out/'figure.pptx',out/'reconstruction.json',im


def test_highlevel_reviewed_bundle_twice_with_and_without_original(sources,tmp_path,monkeypatch,capsys):
    ppt,rep,im=sources;original=[H(p)for p in sources];fingerprints=[]
    for i in range(2):
        files=[im,rep,ppt] if i==0 else [rep,ppt];srcopts=[t for p in files for t in ('--source',str(p))]
        before=set(tmp_path.rglob('*'))
        with monkeypatch.context() as guard:
            import reference_update
            guard.setattr(reference_update,'refresh',lambda *a:pytest.fail('brief called the writer'))
            main(['--request',Q,'--brief',*srcopts])
        b=json.loads(capsys.readouterr().out);r=b['source_binding']
        assert set(tmp_path.rglob('*'))==before and r['state']=='bound_not_executed'
        assert r['source_sha256']==H(ppt) and r['report_sha256']==H(rep) and r['reference_sha256']==H(im)
        assert r['original_raster_checked']==(i==0) and r['targets'][0]['previously_auto_placed_in_report']==(i==0)
        assert r['targets'][0]['anchor_id']=='seed' and r['parameters']['delta_source_px']==[8,0]
        srcbytes=ppt.read_bytes();rr=rep.read_bytes();dest=tmp_path/str(i)
        main(['--request',Q,'--brief','--execute','--output',str(dest),*srcopts]);assert json.loads(capsys.readouterr().out)['status']=='succeeded'
        assert ppt.read_bytes()==srcbytes and rep.read_bytes()==rr
        pnew,rnew=dest/'figure.pptx',dest/'reconstruction.json';out=json.loads(rnew.read_text());old=json.loads(rr)
        assert out['figure_sha256']==H(pnew) and out['scene']['anchors']==old['scene']['anchors']=={'note':'seed'}
        assert out['refresh']['changed']==['note'] and out['refresh']['routed']==[] and out['refresh']['pinned_labels']==['note']
        assert [x for x in out['objects'] if x['annotation']['id']!='note']==[x for x in old['objects'] if x['annotation']['id']!='note']
        with ZipFile(ppt) as a,ZipFile(pnew) as z:
            assert a.namelist()==z.namelist() and {n for n in a.namelist() if a.read(n)!=z.read(n)}=={'ppt/slides/slide1.xml'}
        fingerprints.append(H(pnew));ppt,rep=pnew,rnew
    assert len(set(fingerprints))==2 and [H(p) for p in sources]==original


@pytest.mark.parametrize('case',['wrong report sha','wrong source sha','wrong raster','missing report','missing ppt','two ppts','extra json',
    'bad scale','bad crop','record box','old anchor','duplicate id','sidecar edge','chart report','native wire','manual shift',
    'manual lock','input connector instead','outside','bad page','no label','revised deck old report','bad json','extra source'])
def test_wrong_or_unprovable_logical_bindings_refuse(tmp_path,sources,case):
    p,r,img=sources;rep=json.loads(r.read_text());n=rep['scene']['anchors'];q=Q
    dest=tmp_path/'no-output';extra=None;rows=rep['objects']
    if case=='wrong report sha':rep['figure_sha256']='1'*64
    if case=='wrong source sha':rep['sha256']='0'*64
    if case=='wrong raster':img=tmp_path/'different.png';Image.new('RGB',(510,250),'beige').save(img)
    if case=='bad scale':rep['width_mm']*=1.1
    if case=='bad crop':rep['region_px'][0]+=1
    if case=='record box':rows[1]['source_box_px'][1]+=4
    if case=='old anchor':n['note']='hold'
    if case=='duplicate id':rows[-1]['annotation']['id']='note'
    if case=='sidecar edge':rep['scene']['relations']=[{'id':'e','source':'note','target':'hold'}]
    if case=='chart report':rep['backend']='native_chart_figure'
    if case in ('native wire','manual shift','manual lock'):
        ppt=Presentation(p);s=ppt.slides[0];label=s.shapes[1]
        if case=='native wire':
            ln=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Mm(10),Mm(5),Mm(40),Mm(20));ln.end_connect(label,0)
        if case=='manual shift':label.left+=Mm(2)
        if case=='manual lock':E.SubElement(label._element.find('p:nvSpPr/p:cNvSpPr',N),'{'+N['a']+'}spLocks',noMove='1')
        p=tmp_path/'modified.pptx';ppt.save(p);rep['figure_sha256']=H(p)
    if case=='revised deck old report':
        out=tmp_path/'once';assert run_request(Q,sources=sources,destination=out)['status']=='succeeded';p=out/'figure.pptx'
    if case=='outside':q=q.replace('2 毫米','1000 毫米')
    if case=='bad page':q=q.replace('第1页','第2页')
    if case=='no label':q=q.replace('“note”','“not-found”')
    if case=='input connector instead':q=q.replace('“note”','“seed”')
    rp=tmp_path/'report.json';rp.write_text('{' if case=='bad json' else json.dumps(rep))
    opts=[p,rp,img]
    if case=='missing report':opts.remove(rp)
    if case=='missing ppt':opts.remove(p)
    if case=='extra json':extra=tmp_path/'another.json';extra.write_bytes(rp.read_bytes())
    if case=='two ppts':extra=tmp_path/'another.pptx';extra.write_bytes(p.read_bytes())
    if case=='extra source':extra=tmp_path/'word.docx';extra.write_bytes(b'x')
    if extra:opts.append(extra)
    h=[H(f)for f in opts];bind=plan_request(q,sources=opts)['source_binding']
    assert bind['state'] in ('invalid_supplied_input','needs_input') and not bind.get('targets')
    assert run_request(q,sources=opts,destination=dest)['status']!='succeeded'
    assert not dest.exists() and [H(f)for f in opts]==h


@pytest.mark.parametrize('q',[Q+'，并同步引线',Q.replace('“note”','“note”和“seed”'),'不要'+Q,
    Q.replace('原源图关系（逻辑锚点）','原图风格'),Q.replace('向右移动 2 毫米','移动一点'),Q.replace('毫米','px'),
    '把第1页标签“note”向右移动 2 毫米，并让相连的引线同步'])
def test_no_approximate_scope(q):assert anchor.requested(q) is None


def test_guard_existing_dir_and_conflicting_native_action(sources,tmp_path):
    dest=tmp_path/'kept';dest.mkdir();m=dest/'mark';m.write_text('keep')
    for name,opts in [('fresh',{'operations':[{'slide':1,'name':'note','move_mm':[1,0]}]}),('kept',{})]:
        p=tmp_path/name;rr=run_request(Q,sources=sources,destination=p,**opts)
        assert rr['status']!='succeeded' and (not p.exists() or p==dest) and m.read_text()=='keep'


def test_unexpected_refresh_side_effect_not_published(sources,tmp_path,monkeypatch):
    import reference_update
    real=reference_update.refresh
    def mutate(*args):
        v=real(*args);v['refresh']['routed']=['unrelated'];(args[-1]/'reconstruction.json').write_text(json.dumps(v));return v
    monkeypatch.setattr(reference_update,'refresh',mutate)
    f={p:H(p) for p in sources};ed=anchor.requested(Q);info=anchor.bind(sources,ed,f)[0];out=tmp_path/'no'
    with pytest.raises(ValueError,match='more than'):anchor.execute(sources,ed,f,out,expected_binding=info)
    assert not out.exists()

def test_lightweight_parser_and_long_output_receipt(sources,tmp_path,capsys):
    import subprocess
    code="import sys;sys.path.insert(0,sys.argv[1]);from reference_anchor_move import requested;assert requested(sys.argv[2])['label']=='note'"
    subprocess.run([sys.executable,'-I','-S','-c',code,str(ROOT/'scripts'),Q],check=True)
    out=tmp_path/('r'*110)/('m'*110)/('v'*80)
    main(['--brief','--execute','--request',Q,'--output',str(out),'--source',str(sources[0]),'--source',str(sources[1])])
    report=json.loads(capsys.readouterr().out)['result']['metadata']['report']
    assert report['updated_pptx']==str(out/'figure.pptx') and report['updated_report']==str(out/'reconstruction.json')
    assert not report['original_raster_checked']
