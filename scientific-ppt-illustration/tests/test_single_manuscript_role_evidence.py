# SPDX-License-Identifier: MIT
"""Label and inspect only the document which the read-only request actually selects."""
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile
from lxml import etree
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

ROOT=Path(__file__).resolve().parents[1];SCRIPT=ROOT/'scripts/scientific_ppt.py'
SI='按 JACS Article 投稿要求只读检查 SI 的标题与图注，核查原生 Word REF 域，不检查主文，不修改文档。'
ONE='按 JACS Article 投稿要求只读检查 SI 的图注、原生 Word REF 域与书签，不刷新域。'
MAIN='只读检查正文的题注和原生 REF 域，不检查 SI，不修改原稿。'
def field(p,code,cache):
    n=OxmlElement('w:fldSimple');n.set(qn('w:instr'),code)
    r=OxmlElement('w:r');t=OxmlElement('w:t');t.text=cache;r.append(t);n.append(r);p._p.append(n)
def docs(root):
    files=[]
    for is_si in (False,True):
        d=Document();n='S4' if is_si else '4';d.add_paragraph('See Figure '+n+'.')
        c=d.add_paragraph('Figure '+('S' if is_si else ''),style='Caption')
        b=OxmlElement('w:bookmarkStart');b.set(qn('w:id'),'7');b.set(qn('w:name'),'Cap');c._p.append(b)
        field(c,' SEQ Figure ','4');e=OxmlElement('w:bookmarkEnd');e.set(qn('w:id'),'7');c._p.append(e)
        c.add_run('. Original. ');field(c,' ADDIN ZOTERO_ITEM CSL_CITATION {} ','[7]')
        p=d.add_paragraph('See Figure ');field(p,' REF '+('SI_Missing' if is_si else 'Cap')+' ','4')
        m=OxmlElement('m:oMath');r=OxmlElement('m:r');t=OxmlElement('m:t');t.text='a+b';r.append(t);m.append(r);p._p.append(m)
        d.add_heading('References',1);d.add_paragraph('1. Citations to Figure 98 of another article.')
        f=root/('SI.docx' if is_si else 'main.docx');d.save(f);files.append(f)
    return files
def call(root,q,*args,forbid=()):
    cmd=[sys.executable,str(SCRIPT)]
    if forbid:
        # Observe the real subprocess, including any attempted package open merely to hash it.
        shim="""import os,sys,runpy,json
denied=set(json.loads(sys.argv[1]));sys.argv=sys.argv[2:];sys.path.insert(0,os.path.dirname(sys.argv[0]))
def audit(event,args):
 if event=='open' and isinstance(args[0],str) and os.path.abspath(args[0]) in denied:
  raise AssertionError('excluded manuscript was opened')
sys.addaudithook(audit);runpy.run_path(sys.argv[0],run_name='__main__')"""
        cmd=[sys.executable,'-c',shim,json.dumps([str(f) for f in forbid]),str(SCRIPT)]
    r=subprocess.run([*cmd,'--request',q,'--brief',*map(str,args)],cwd=root,capture_output=True)
    assert r.stdout and b'excluded manuscript was opened' not in r.stderr+r.stdout
    return json.loads(r.stdout)

def test_single_si_plan_and_real_local_field_evidence(tmp_path):
    main,si=docs(tmp_path);pins={f:sha256(f.read_bytes()).hexdigest() for f in (main,si)}
    for req in (SI,ONE):
        plan=call(tmp_path,req,'--source',si,forbid=[main]);p=plan['parameters']
        assert plan['source_binding']['state']=='bound_not_executed' and not plan.get('missing_inputs')
        assert p['documents']==p['native_ref_roles']==['si'] and p['operations']==['lint_manuscript']
        assert p['journal']['part']=='si' and plan['source_binding']['run_output']=='stdout; no --output'
        status=call(tmp_path,req,'--source',si,'--execute',forbid=[main])
        source=status['result'];rep=source['metadata']['report']
        assert source['path'] is None and source['metadata']['host_started'] is False
        assert rep['journal_scope']['part']=='si' and rep['document_scope']['documents'][0]['source_sha256']==pins[si]
        assert rep['native_word_references']['document_role']=='si'
        assert rep['native_word_references']['counts']=={'not_found_in_main_story':1}
        assert rep['native_word_references']['fields'][0]['bookmark']=='SI_Missing'
        assert all(v['document_role']=='si' for v in rep['citation_bindings'])
    pos=call(tmp_path,MAIN,'--source',main,'--execute',forbid=[si])
    r=pos['result']['metadata']['report'];assert r['native_word_references']['counts']=={'saved_text_matches':1} and r['native_word_references']['document_role']=='main'
    assert {f:sha256(f.read_bytes()).hexdigest() for f in pins}==pins and set(tmp_path.iterdir())==set(pins)

@pytest.mark.parametrize('req,files',[(SI,['main']), (ONE,['main']), (MAIN,['si']), (SI,['main','si']),
                                       (SI,['si','main']), (SI,['si','si'])])
def test_contrary_duplicated_or_extra_sources_never_frozen(req,files,tmp_path):
    main,si=docs(tmp_path);mapping={'main':main,'si':si};paths=[mapping[x] for x in files]
    args=[word for f in paths for word in ('--source',f)]
    plan=call(tmp_path,req,*args,forbid=paths)
    assert plan['source_binding']['state']=='invalid_supplied_input' and plan['missing_inputs']
    r=call(tmp_path,req,*args,'--execute',forbid=paths)
    assert r['status']=='needs_input' and r['result'] is None and not r['deliverable_ready']
    assert set(tmp_path.iterdir())=={main,si}

def test_neutral_filename_is_not_rejected_no_source_refresh_and_other_routes(tmp_path):
    main,si=docs(tmp_path);other=si.rename(tmp_path/'draft 7.docx')
    a=call(tmp_path,SI,'--source',other,'--execute');assert a['result']['metadata']['report']['native_word_references']['fields'][0]['bookmark']=='SI_Missing'
    assert call(tmp_path,SI)['source_binding']['state']=='needs_input'
    assert call(tmp_path,SI,'--execute')['status']=='needs_input'
    for flags in [('--output',tmp_path/'modified.docx'),('--allow-host',)]:
        a=call(tmp_path,SI,'--source',other,'--execute',*flags);assert a['status']=='needs_input' and not a['result']
    update=call(tmp_path,'更新 Word 原生题注和交叉引用','--source',other,'--execute')
    assert not update['result'] and update['status']!='succeeded'
    joint=call(tmp_path,'只读核查正文和 SI 的图表交叉引用，检查 REF 域和书签。','--source',main,'--source',other,'--execute')
    assert joint['result']['metadata']['report']['document_scope']['mode']=='joint_read_only'
    assert set(tmp_path.iterdir())=={main,other}

def test_declared_local_single_rule_not_a_second_manuscript_or_policy(tmp_path):
    main,si=docs(tmp_path);f=tmp_path/'rules.json'
    scope='按所附规则只读检查 SI 的图注和原生 Word REF 域，不检查主文，不修改稿件。'
    base={'name':'localSI','roles':{},'lint':{'require_caption_references':False}}
    f.write_text(json.dumps(base))
    ok=call(tmp_path,scope,'--source',si,'--source',f,'--execute',forbid=[main])
    rep=ok['result']['metadata']['report']
    assert rep['spec']=='localSI' and rep['document_scope']['rule_file']['sha256']==sha256(f.read_bytes()).hexdigest()
    for q,bad in [(scope,dict(base,extends='other.json')),(scope,dict(base,provenance={'part':'main'})),
                  (SI,base),(scope.replace('所附规则','JACS Article 投稿要求和所附规则'),base)]:
        f.write_text(json.dumps(bad))
        x=call(tmp_path,q,'--source',si,'--source',f,'--execute',forbid=[main])
        assert x['status']=='needs_input' and x['result'] is None
    assert set(tmp_path.iterdir())=={si,main,f}
