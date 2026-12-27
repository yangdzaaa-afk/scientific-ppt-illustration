# SPDX-License-Identifier: MIT
from pathlib import Path
from hashlib import sha256
import sys
from zipfile import ZipFile
import pytest
from lxml import etree as E
from pptx import Presentation
from pptx.util import Inches
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from named_label_edit import bind_saved_label,requested_edit
from scientific_ppt import plan_request,run_request
from edit_native import N,set_semantic_metadata
from saved_slide_title import requested

OLD='Test time at 273 K';NEW='Run time during cooling'
Q=f'After saving the original slide, please change only the slide 1 title from “{OLD}” to “{NEW}”. Keep everything else, including chart, colors, embedded data, units and caption, unchanged. Save a separate PPTX.'
SHORT=f'On slide 1, replace only the title from "{OLD}" to "{NEW}". Save a new PPTX.'

def deck(path,variant=''):
    p=Presentation()
    for pg in (1,2):
        slide=p.slides.add_slide(p.slide_layouts[0 if pg==1 and variant=='template' else 6])
        def text(scope,n,t):
            b=scope.add_textbox(Inches(1),Inches(1),Inches(6),Inches(.42));b.name=n;b.text=t;return b
        scope=slide.shapes
        if pg==1 and variant=='group':scope=scope.add_group_shape().shapes
        t=text(scope,'Title' if pg==2 or variant!='cap only' else 'Plot Caption',OLD)
        other=text(slide.shapes,'Notes','Cooling series (illustrative)')
        if pg!=1:continue
        if variant=='duplicate':other.text=OLD
        if variant=='name collision':other.name='Slide title'
        if variant=='rich':t.text_frame.paragraphs[0].runs[0].text='Test time';t.text_frame.paragraphs[0].add_run().text=' at 273 K'
        if variant=='locked':E.SubElement(t._element.find('p:nvSpPr/p:cNvSpPr',N),'{'+N['a']+'}spLocks',noTextEdit='1')
        if variant=='hidden':t._element.nvSpPr.cNvPr.set('hidden','true')
        if variant=='source owned':set_semantic_metadata(t,{'role':'chart label'})
        if variant=='hyperlink':t.text_frame.paragraphs[0].runs[0].hyperlink.address='https://example.invalid/never-open'
        if variant=='unresolved placeholder':E.SubElement(other._element.find('p:nvSpPr/p:nvPr',N),'{'+N['p']+'}ph',idx='7')
        if variant=='placeholder':E.SubElement(t._element.find('p:nvSpPr/p:nvPr',N),'{'+N['p']+'}ph',type='body')
    p.save(path);return path

def test_complete_request_and_safe_prefix(tmp_path):
    f=deck(tmp_path/'base.pptx');data=f.read_bytes();q=Q
    assert requested_edit(q)==requested(SHORT)
    for ix in (1,2):
        before=f.read_bytes();p=plan_request(q,sources=f);b=p['source_binding'];assert b['mode']=='native_label_edit' and b['state']=='bound_not_executed'
        assert b['source_sha256']==sha256(before).hexdigest() and b['targets'][0]['name']=='Title' and b['target_count']==1
        new=tmp_path/f'edited{ix}.pptx';assert run_request(q,sources=f,destination=new)['status']=='succeeded'
        with ZipFile(f) as a,ZipFile(new) as z:
            changed={k for k in a.namelist() if a.read(k)!=z.read(k)}
            assert changed<={'ppt/slides/slide1.xml','docProps/core.xml'}
            l,r=[E.fromstring(s.read('ppt/slides/slide1.xml')) for s in (a,z)]
            body='.//p:sp[p:nvSpPr/p:cNvPr[@name="Title"]]//a:t';v=l.xpath(body,namespaces=N)[0];w=r.xpath(body,namespaces=N)[0]
            assert w.text==requested(q)['text'];w.text=v.text
            assert E.tostring(l,method='c14n')==E.tostring(r,method='c14n')
        assert f.read_bytes()==before and Presentation(new).slides[1].shapes[0].text==OLD
        f=new;q=SHORT.replace(OLD,NEW).replace(f'to "{NEW}"','to "Measured run time"')
    assert (tmp_path/'base.pptx').read_bytes()==data

@pytest.mark.parametrize('kind',['cap only','duplicate','name collision','group','rich','locked','hidden','source owned','hyperlink','placeholder','unresolved placeholder','template'])
def test_rejects_other_roles_unresolved_bindings_and_duplicates(tmp_path,kind):
    f=deck(tmp_path/'src.pptx',kind);out=tmp_path/'bad.pptx';old=f.read_bytes()
    b=plan_request(Q,sources=f)['source_binding'];assert b['state']=='invalid_supplied_input' and not b.get('targets')
    assert run_request(Q,sources=f,destination=out)['status']!='succeeded' and f.read_bytes()==old and not out.exists()

@pytest.mark.parametrize('bad',[Q.replace('slide 1 title','slide title'),Q.replace('slide 1 title','title'),
    Q+' Also recolor the chart.',Q.replace('unchanged.','unchanged, then copy an extra slide.'),Q.replace('” to',' to'),
    Q.replace(OLD,'Test time'),Q.replace('Save a separate PPTX.','Also rebuild the whole figure.'),
    Q.replace('embedded data','delete the embedded data')])
def test_does_not_apply_partial_and_compound_requests(tmp_path,bad):
    f=deck(tmp_path/'src.pptx');dest=tmp_path/'bad.pptx'
    assert run_request(bad,sources=f,destination=dest)['status']!='succeeded' and not dest.exists()

@pytest.mark.parametrize('kind',['extra deck','repeated deck','no source','host','operations','assemble','existing output'])
def test_only_one_file_and_native_action(tmp_path,kind):
    f=deck(tmp_path/'true.pptx');c=deck(tmp_path/'extra.pptx');out=tmp_path/'bad.pptx';src={'extra deck':[f,c],'repeated deck':[f,f],'no source':[]}.get(kind,f)
    kw={'host':{'allow_host':True},'assemble':{'assemble':True},'operations':{'operations':[{'slide':1,'shape_id':2,'text_equals':OLD,'text':NEW}]}}.get(kind,{})
    if kind=='existing output':out.write_bytes(b'untouched')
    assert run_request(Q,sources=src,destination=out,**kw)['status']!='succeeded'
    assert out.read_bytes()==b'untouched' if kind=='existing output' else not out.exists()

@pytest.mark.parametrize('kind',['new text','selection','role receipt'])
def test_source_role_and_original_words_rebound_at_write_time(tmp_path,monkeypatch,kind):
    import scientific_ppt
    f=deck(tmp_path/'src.pptx');dest=tmp_path/'no.pptx';execute=scientific_ppt.execute_plan
    def stale(plan,*args,**kwargs):
        step=next(n for n in plan['workflow']['nodes'] if n['action'].startswith('route:'))
        run=step['metadata']['execution']
        if kind=='new text':run['operations'][0]['text']='Other result'
        elif kind=='selection':run['operations'][0]['shape_id']=999
        else:run['native_label_binding']['parameters'].pop('named_slide_title')
        return execute(plan,*args,**kwargs)
    monkeypatch.setattr(scientific_ppt,'execute_plan',stale)
    assert run_request(Q,sources=f,destination=dest)['status']=='failed' and not dest.exists()


def test_no_readonly_or_quoted_request_or_general_chart_title_parser():
    assert requested('Please explain '+Q) is None and requested('Do not '+Q) is None
    assert requested('Rebuild the whole slide based on the following example: '+Q) is None
    assert requested('Change only the chart title from "Phase" to "Temperature".') is None
