# SPDX-License-Identifier: MIT
"""The status summary and examples must come from the real, complete current scan."""
from hashlib import sha256
import json,os
from pathlib import Path
import sys
from zipfile import ZipFile
import pytest
P=Path(__file__).resolve().parents[1];sys.path.insert(0,str(P/'scripts'))
from entity_provenance_brief import compact
from entity_source_scanner import scan_sources
from scientific_ppt import run_request,_brief_result
Q="正文和原始表中的同一对象身份如何确认，列出来源候选和别名冲突"
def report(state):return state["artifacts"]["result_1"]["metadata"]["report"]
def identity(p):return sha256(p.read_bytes()).hexdigest()
def get(result):return _brief_result(result)["result"]["metadata"]["report"]
def test_real_cross_source_complete_and_bounded(tmp_path):
    csv=tmp_path/"trace.csv";csv.write_text('Cu and Ag\n'*220+'Cu\n')
    doc=tmp_path/"paper.docx"
    from docx import Document
    d=Document();d.add_paragraph("TiO₂");d.add_paragraph('Cu and Ag');d.save(doc)
    unknown=tmp_path/'logs.other';unknown.write_text('not inspected')
    files=[csv,doc,unknown];pins=list(map(identity,files))
    full=run_request(Q,sources=files);brief=run_request(Q,sources=files,brief=True)
    assert full['status']==brief['status']=='succeeded'
    orig=report(full);short=report(brief)
    assert short==get(full)==get(brief)==compact(orig)
    assert orig['summary']==short['summary'] and short['summary']['skipped_sources']==1
    assert len(short['examples'])==8 and short['omitted_candidate_rows']==len(orig['candidates'])-8
    assert 'candidates' not in short and all('candidates' not in s for s in short['sources'])
    assert [s['sha256']for s in short['sources']]==pins==list(map(identity,files))
    assert {s['index'] for s in short['sources']}=={1,2,3}
    assert all(sum(s['by_status'].values())==s['candidate_rows'] for s in short['sources'])
    assert short['sources'][2]['skipped']==orig['sources'][2]['skipped']
    assert all(short['summary'][k]==sum(s['by_status'].get(k,0)for s in short['sources'])for k in ('ambiguous','unique','pending'))
    assert {e['source_index'] for e in short['examples']}=={1,2}
    assert {e['status']for e in short['examples']}=={'unique','ambiguous'}
    for e in short['examples']:
        o=orig['sources'][e['source_index']-1]['candidates'][e['candidate_row']-1]
        assert all(e[k]==o[k]for k in ('status','entity','object','evidence','matched_aliases','candidates','reason'))
    assert orig['automatic_confirmation'] is short['automatic_confirmation'] is False
    assert len(json.dumps(short))<len(json.dumps(orig))/15
    assert not short.get('deliverable_ready')
    assert brief['artifacts']['result_1']['metadata']['review_required']
def test_zero_small_and_same_stat_mutation(tmp_path):
    f=tmp_path/'log.txt';f.write_text('Cu\n');t=f.stat().st_mtime_ns
    def scan():return report(run_request(Q,sources=[f],brief=True))
    a=scan();assert a['examples'][0]['entity']=='Cu'and a['omitted_candidate_rows']==0
    f.write_text('Ag\n');os.utime(f,ns=(t,t));b=scan();assert b['examples'][0]['entity']=='Ag'and b['sources'][0]['sha256']!=a['sources'][0]['sha256']
    f.write_text('Nothing measured.\n');c=scan();assert c['examples']==[] and c['summary']['candidate_count']==c['omitted_candidate_rows']==0
@pytest.mark.parametrize('brief',[True,False])
def test_source_changes_after_freezing_are_not_reported(tmp_path,monkeypatch,brief):
    f=tmp_path/'records.txt';f.write_text('Cu');import entity_source_scanner as scanner
    scan=scanner.scan_sources
    def changed(paths):
        f.write_text('Ag');return scan(paths)
    monkeypatch.setattr(scanner,'scan_sources',changed)
    state=run_request(Q,sources=[f],brief=brief)
    assert state['status']=='failed' and 'result_1' not in state['artifacts'] and 'source changed' in str(state['nodes'])
def test_pending_and_long_literals_reported_without_faking_complete(tmp_path):
    p=tmp_path/'notes.json';p.write_text(json.dumps({'A'*420:'Cu '+'measured '*60}));orig=scan_sources([p],labels=['Unknown sample'],include_pending=True)
    a=compact(orig);assert a['summary']['pending']==1 and a['omitted_candidate_rows']==0
    waiting=next(e for e in a['examples']if e['status']=='pending')
    assert waiting['label']=='Unknown sample' and waiting['entity'] is None
    ex=next(e for e in a['examples']if e['status']=='unique')
    assert ex['fields_shortened'] and len(ex['object']['json_path'])==180 and len(ex['evidence'])==180
    assert len(orig['candidates'][0]['evidence'])>len(ex['evidence'])
    assert a['full_schema']==orig['schema']

def test_discovery_binds_sources_not_an_unrequested_graph(tmp_path,monkeypatch):
    from scientific_ppt import plan_request
    import entity_source_scanner
    monkeypatch.setattr(entity_source_scanner,'scan_sources',lambda *a,**k:pytest.fail('discovery executed source scan'))
    f=tmp_path/'a.csv';f.write_text('Cu\n')
    p=plan_request(Q,sources=[f]);b=p['source_binding']
    assert b['state']=='bound_not_executed' and b['missing_inputs']==[]
    assert p['route']['primary']=='scripts/entity_source_scanner.py'
    assert b['parameters']['sources']==[{'name':f.name,'sha256':identity(f)}]
    assert 'not confirmed' in b['delivery_boundary']

def test_sample_different_ambiguous_locations_when_available(tmp_path):
    f=tmp_path/'measurements.csv';f.write_text('Cu and Ag\n'*25)
    r=compact(scan_sources([f]))
    assert len({e['object']['line'] for e in r['examples']})==8
    assert r['omitted_candidate_rows']==r['summary']['candidate_count']-8

def test_pdf_each_page_extracted_once_and_blank_pages_do_not_renumber(tmp_path,monkeypatch):
    pdf=pytest.importorskip('pypdf');canvas=pytest.importorskip('reportlab.pdfgen.canvas')
    p=tmp_path/'sample.pdf';c=canvas.Canvas(str(p))
    for txt in ('Cu','', 'Cu and Ag'):
        if txt:c.drawString(30,700,txt)
        c.showPage()
    c.save()
    old=pdf.PageObject.extract_text;called=[]
    def tracked(self,*a,**k):
        called.append(self.indirect_reference.idnum);return old(self,*a,**k)
    monkeypatch.setattr(pdf.PageObject,'extract_text',tracked)
    r=report(run_request(Q,sources=[p],brief=True))
    assert len(called)==len(set(called))==3
    assert r['sources'][0]['chunks']==2 and {e['object']['page'] for e in r['examples']}=={1,3}
