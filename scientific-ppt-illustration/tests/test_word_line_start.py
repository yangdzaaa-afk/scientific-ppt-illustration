# SPDX-License-Identifier: MIT
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import json,sys
import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import plan_request,run_request
from word_line_start import resolve_marks
Q='按我附的期刊规范排版这篇 Word 主文，只改行号：从摘要正文的“Background and Aims”段开始连续逐行编号，前面的标题页和摘要标题不编号。其余格式、文献域、公式、图和 SI 保持不变。'
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def fixture(d,case='ok',journal='Author-confirmed journal'):
    doc=Document();doc.add_heading('Sample main manuscript',0);doc.sections[0].header.paragraphs[0].text='Keep header'
    if case!='same-section':doc.add_section(WD_SECTION.NEW_PAGE)
    doc.add_heading('Abstract',1);p=doc.add_paragraph();pre=p.add_run('Background');p.add_run(' and Aims. Verified observations.')
    doc.add_paragraph('Methods. Three specimens are shown.')
    doc.add_section(WD_SECTION.NEW_PAGE);body=doc.add_paragraph('Independent body text.')
    if case=='inherited':
        base=doc.styles.add_style('Excluded base',WD_STYLE_TYPE.PARAGRAPH)
        base.element.get_or_add_pPr().append(OxmlElement('w:suppressLineNumbers'))
        st=doc.styles.add_style('Child of base',WD_STYLE_TYPE.PARAGRAPH);st.base_style=base;body.style=st
    if case=='hidden':pre.font.hidden=True
    if case=='repeated':doc.add_paragraph('Background and Aims. Elsewhere.')
    if case=='late-only':pre.text='Earlier';doc.add_paragraph('Background and Aims. Elsewhere.')
    if case=='marked':body._p.append(OxmlElement('w:ins'))
    if case=='field-crossing':
        for para,tag in [(doc.paragraphs[0],'begin'),(body,'end')]:
            m=OxmlElement('w:fldChar');m.set(qn('w:fldCharType'),tag);para.add_run()._r.append(m)
    if case=='old-offset':
        for sec in list(doc.sections)[1:]:
            n=OxmlElement('w:lnNumType');n.set(qn('w:start'),'24');n.set(qn('w:restart'),'newPage');n.set(qn('w:countBy'),'3');sec._sectPr.insert_element_before(n,'w:cols')
    f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),' REF Sample ');r=OxmlElement('w:r');t=OxmlElement('w:t');t.text='1';r.append(t);f.append(r);body._p.append(f)
    math=OxmlElement('m:oMath');r=OxmlElement('m:r');t=OxmlElement('m:t');t.text='x';r.append(t);math.append(r);body._p.append(math)
    doc.add_table(rows=1,cols=1).cell(0,0).text='Unchanged table'
    main=d/'main.docx';si=d/'SI.docx';doc.save(main);supp=Document();supp.add_paragraph('Supporting Information');supp.save(si)
    cfg={'name':journal,'roles':{},'provenance':{'journal':journal,'part':'main','stage':'initial','article_type':'Article','url':'https://example.invalid/declared-fixture'},
         'layout':{'line_numbers_from':{'after_heading':'Abstract','paragraph_prefix':'Background and Aims'}}}
    file=d/'scope.json';file.write_text(json.dumps(cfg));return main,si,file,cfg
def canon(x):return E.tostring(x,method='c14n',exclusive=True)
def unz(p):
    with ZipFile(p) as z:return {n:z.read(n) for n in z.namelist()}

@pytest.mark.parametrize('case,journal',[('ok','Unknown target explicitly supplied'),('old-offset','Known-name fixture'),('same-section','Nature')])
def test_native_origin_and_exact_reversal(tmp_path,case,journal):
    main,si,prof,cfg=fixture(tmp_path,case,journal);prior=unz(main);si0=si.read_bytes();f=tmp_path/'new.docx';files=[si,prof,main]
    detail=plan_request(Q,sources=files)['source_binding']
    assert detail['parameters']['journal']==journal and detail['state']=='profile_bound_document_checks_pending'
    res=run_request(Q,sources=files,destination=f)
    assert res['status']=='succeeded',res['nodes']
    rep=res['artifacts']['result_1']['metadata']['report'];assert rep['protected_si']['filename']==si.name and rep['protected_si']['modified'] is False
    log=rep['line_numbering'];marks=log['property_revisions']
    b=unz(f);part='word/document.xml';assert b.keys()==prior.keys() and [n for n in b if b[n]!=prior[n]]==[part]
    old=E.fromstring(prior[part]);marked=E.fromstring(b[part]);accepted=deepcopy(marked);denied=deepcopy(marked)
    resolve_marks(accepted,marks,False);resolve_marks(denied,marks,True);assert canon(old)==canon(denied)
    paras=accepted.findall(W+'body/'+W+'p');num=log['first_paragraph'];assert all(n.find(W+'pPr/'+W+'suppressLineNumbers') is not None for n in paras[:num-1])
    assert all(n.find(W+'pPr/'+W+'suppressLineNumbers') is None for n in paras[num-1:])
    secs=list(accepted.iter(W+'sectPr'))[log['first_section']-1:];ns=[s.find(W+'lnNumType') for s in secs]
    assert all(n.get(W+'countBy')=='1' and n.get(W+'restart')=='continuous' for n in ns)
    assert [n.get(W+'start') for n in ns]==['0']+[None]*(len(ns)-1)
    assert si0==si.read_bytes() and prior==unz(main)

@pytest.mark.parametrize('why',['hidden','inherited','repeated','late-only','marked','field-crossing','scope','extra-margins','style-edit','wrong-part','no-spec','wrong-stage','supp-only','alt-operation','source-twice','read-only'])
def test_do_not_number_an_ambiguous_or_broader_scope(tmp_path,why):
    main,si,prof,cfg=fixture(tmp_path,why);q=Q;files=[main,prof];k={}
    if why=='scope':cfg['layout']={'sections':[{'index':2,'line_numbers':1}]}
    if why=='extra-margins':cfg['layout']['sections']=[{'index':2,'margins_mm':[10]*4}]
    if why=='style-edit':cfg['roles']={'body':{'bold':True}}
    if why=='wrong-part':cfg['provenance']['part']='si'
    if why=='wrong-stage':cfg['provenance']['stage']='unconfirmed'
    if why=='supp-only':files=[si,prof]
    if why=='source-twice':files=[main,prof,main]
    if why=='no-spec':files=[main]
    if why=='alt-operation':k={'allow_host':True,'operations':[]}
    if why=='read-only':q=Q+'另外将标题改成粗体。'
    prof.write_text(json.dumps(cfg));dest=tmp_path/'should-not-exist.docx'
    r=run_request(q,sources=files,destination=dest,**k)
    assert r['status']!='succeeded' and not dest.exists(),(why,r['nodes'])
