# SPDX-License-Identifier: MIT
"""Only the named document/series/frame may use a supplied raster; a companion stays read-only."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import sys
from lxml import etree as E
from PIL import Image
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request, plan_request
from word_figure_image import intent,apply_bound,bind
from native_scripts import W
from office_pictures import locate
from test_word_figure_image_entry import field

Q='把 SI 中的 Figure S2 换成这张新图，保留图注和交叉引用'
H=lambda p:sha256(p.read_bytes()).hexdigest()

def make(tmp,name='SI.docx',mode='plain'):
    doc=Document();doc.add_heading('Methods in '+name,1)
    for f,c in [('old','navy'),('new','orange')]:
        p=tmp/(f+'.png')
        if not p.exists():Image.new('RGB',(90,45),c).save(p)
    for n in ('2','S2'):
        p=doc.add_paragraph('Read ');doc.add_picture(str(tmp/'old.png'))._inline.docPr.set('name','Shared display name')
        p=doc.add_paragraph(style='Caption');p.add_run('Figure ')
        if n=='2':p.add_run('2. Main-series control.');continue
        if mode=='styled-s':
            r=p.add_run('S');r.font.hidden=True
        else:p.add_run('S')
        a=OxmlElement('w:bookmarkStart');a.set(W+'name','N');a.set(W+'id','3');p._p.append(a)
        if mode in ('plain','panel'):p.add_run('2')
        else:field(p,r' SEQ Figure \r 2 ','2',complex=mode=='complex',dirty=mode=='dirty-seq')
        a=OxmlElement('w:bookmarkEnd');a.set(W+'id','3');p._p.append(a)
        p.add_run('(a). Trace.' if mode=='panel' else '. Supplementary trace.')
        p=doc.add_paragraph('See Fig. ' if mode=='wrong-series' else 'See Fig. S')
        field(p,r' REF N \h ','7' if mode=='stale' else '2',dirty=mode=='dirty-ref')
    src=tmp/name;doc.save(src);return src,tmp/'new.png'

@pytest.mark.parametrize('mode',['plain','simple','complex'])
def test_genuine_s_series_not_the_shared_main_series_frame(tmp_path,mode):
    src,im=make(tmp_path,mode=mode);dst=tmp_path/'out.docx';old=H(src)
    p=plan_request(Q,sources=[im,src]);assert p['source_binding']['state']=='bound_not_executed'
    r=run_request(Q,sources=[im,src],destination=dst);assert r['status']=='succeeded'
    info=r['artifacts']['result_1']['metadata']['report'];assert (info['figure'],info['drawing_id'],info['target_document'])==('S2',2,'SI.docx')
    with ZipFile(src) as a,ZipFile(dst) as b:
        take={'name':'Shared display name','drawing_id':2};stay=dict(take,drawing_id=1)
        _,ar,oldrel,oldpart=locate(a,take);_,br,newrel,newpart=locate(b,take)
        assert b.read(newpart)==im.read_bytes() and b.read(locate(b,stay)[3])==a.read(oldpart)
        newrel.set(qn('r:embed'),oldrel.get(qn('r:embed')))
        assert E.tostring(ar,method='c14n')==E.tostring(br,method='c14n')
    assert H(src)==old

@pytest.mark.parametrize('mode',['wrong-series','stale','dirty-seq','dirty-ref','panel','styled-s'])
def test_ambiguous_or_inconsistent_si_binding_refuses_without_creating_file(tmp_path,mode):
    src,im=make(tmp_path,mode=mode);out=tmp_path/'no.docx'
    assert run_request(Q,sources=[src,im],destination=out)['status']=='needs_input' and not out.exists()

@pytest.mark.parametrize('q',[Q.replace('Figure S2','Figures 2'),Q.replace('Figure S2','Figure 2'),
    Q.replace('Figure S2','Figure S2a'),Q.replace('Figure S2','Fig. S2 和 S3'),Q+'，顺便重写题注',
    '不把 SI 中的 Figure S2 换成这张新图，只检查'])
def test_not_an_explicit_whole_supplement_label(q):
    request=intent(q,doc_context=True)
    assert not request or 'issue' in request


@pytest.mark.parametrize('reverse',[False,True])
def test_declared_names_and_frozen_pair_survive_reversed_attachment_order(tmp_path,reverse):
    main,im=make(tmp_path,'paper-A.docx');si,_=make(tmp_path,'extra-B.docx','complex')
    q='正文=paper-A.docx，SI=extra-B.docx；'+Q
    src=[si,main,im] if reverse else [im,main,si];pins={x.resolve():H(x) for x in src}
    out=tmp_path/'si-candidate.docx';r=run_request(q,sources=src,destination=out)
    assert r['status']=='succeeded';report=r['artifacts']['result_1']['metadata']['report']
    assert report['target_document']==si.name and report['unchanged_companion']=={'file':main.name,'sha256':H(main)}
    assert all(H(x)==v for x,v in pins.items())
    # The untouched file is nevertheless pinned: changes invalidate prior permission.
    edit=intent(q,doc_context=True);receipt=bind(si,im,'S2',pins,edit=edit)
    d=Document(main);d.add_paragraph('Updated separately.');d.save(main)
    with pytest.raises(ValueError,match='Frozen'):apply_bound(si,im,tmp_path/'stale.docx','S2',pins,receipt,edit=edit)
    assert not (tmp_path/'stale.docx').exists()

@pytest.mark.parametrize('case',['vague','unknown','one-wrong','false-declaration','same-bytes','duplicate','extra-raster','same-role'])
def test_only_one_demonstrable_target_role(case,tmp_path):
    main,im=make(tmp_path,'main.docx');si,_=make(tmp_path,'SI.docx','complex');q=Q;sources=[main,si,im]
    if case=='vague':q='把 Word 中的图 S2 换成这张新图'
    if case=='unknown':
        p=tmp_path/'opaque.docx';si.rename(p);sources=[main,p,im]
    if case=='one-wrong':sources=[main,im]
    if case=='false-declaration':q='正文=SI.docx，SI=main.docx；'+q
    if case=='same-bytes':si.write_bytes(main.read_bytes())
    if case=='duplicate':sources=[si,si,im]
    if case=='extra-raster':sources+=[tmp_path/'old.png']
    if case=='same-role':
        p=tmp_path/'补充材料.docx';main.rename(p);sources=[p,si,im]
    out=tmp_path/'no.docx';r=run_request(q,sources=sources,destination=out)
    assert r['status']!='succeeded' and not out.exists()

@pytest.mark.parametrize('extra',[{'assemble':True},{'operations':[]},{'renderer':'direct'}])
def test_single_frame_edit_cannot_partly_execute_other_deliverables(tmp_path,extra):
    doc,im=make(tmp_path);out=tmp_path/'candidate.docx'
    state=run_request(Q,sources=[doc,im],destination=out,**extra)
    assert state['status']=='needs_input' and not out.exists()
