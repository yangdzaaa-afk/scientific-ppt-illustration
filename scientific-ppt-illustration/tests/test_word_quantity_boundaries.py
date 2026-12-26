# SPDX-License-Identifier: MIT
"""A protected carrier cannot silently cut off a numerical observation's unit."""
from pathlib import Path
import json,sys
from hashlib import sha256
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_quantities import compare_measured_value
from scientific_ppt import main

Q='把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值'
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def el(tag,**attrs):
    n=OxmlElement('w:'+tag)
    for k,v in attrs.items():n.set(qn('w:'+k),str(v))
    return n


def run(s):
    r=el('r');t=el('t');t.text=s;r.append(t);return r


def check(path,loc,value=12,unit='mA'):
    return compare_measured_value(value,unit,[{'document':'d',**loc}],root=path.parent,
                                 documents={'d':{'source':path.name}})['observations'][0]


@pytest.mark.parametrize('kind',['ins','sdt','hyperlink','fldSimple','tab','br','oMath','endnoteReference'])
def test_unbounded_prefix_does_not_certify_truncated_segment(tmp_path,kind):
    d=Document();p=d.add_paragraph('Value: 12 mA')
    if kind in ('tab','br','endnoteReference'):
        p.add_run()._r.append(el(kind))
    elif kind=='oMath':
        m=OxmlElement('m:oMath');r=OxmlElement('m:r');t=OxmlElement('m:t');t.text='/area';r.append(t);m.append(r);p._p.append(m)
    else:
        n=el(kind,**({'instr':'REF unit'} if kind=='fldSimple' else {}));n.append(run(' cm⁻²'));p._p.append(n)
    p.add_run('.');source=tmp_path/'source.docx';d.save(source);before=source.read_bytes()
    o=check(source,{'prefix':'Value: '})
    assert o['status']=='unverified_word_quantity_boundary' and o['unresolved_boundary']['side']=='after'
    assert 'converted' not in o and 'difference' not in o and o['paragraph']==1 and source.read_bytes()==before


def test_explicit_ordinary_suffix_delimits_value_not_later_field(tmp_path):
    d=Document();p=d.add_paragraph('Value: 12 mA; next result ');f=el('fldSimple',instr='REF another');f.append(run('17'));p._p.append(f)
    src=tmp_path/'a.docx';d.save(src);o=check(src,{'prefix':'Value: ','suffix':'; next'})
    assert o['status']=='found' and o['unit']=='mA'
    assert check(src,{'prefix':'Value: ','suffix':'17'})['status']!='found'


def test_bookmark_and_proof_anchors_not_units_or_decimal_boundaries(tmp_path):
    d=Document();p=d.add_paragraph('Val');p._p.append(el('proofErr',type='spellStart'));p.add_run('ue: 1')
    p._p.append(el('bookmarkStart',name='rest',id=1));p.add_run('2 mA');p._p.append(el('bookmarkEnd',id=1));p.add_run(' cm')
    p.add_run('−2').font.superscript=True;p._p.append(el('proofErr',type='spellEnd'));p.add_run('.')
    src=tmp_path/'a.docx';d.save(src)
    assert check(src,{'prefix':'Value: '})['status']=='unit_mismatch'
    assert check(src,{'prefix':'Value: '},12,'mA/cm2')['status']=='found'


@pytest.mark.parametrize('side',['before','after'])
def test_empty_field_still_not_zero_in_table_cell(tmp_path,side):
    d=Document();tb=d.add_table(2,1);tb.cell(0,0).text='Current (mA)';tb.cell(1,0).text='12';p=tb.cell(1,0).paragraphs[0]._p
    f=el('fldSimple',instr='REF pending');f.append(run(''))
    if side=='before':p.insert(0,f)
    else:p.append(f)
    src=tmp_path/'s.docx';d.save(src);o=check(src,{'table':1,'row':2,'column':1,'unit_row':1})
    assert o['status']=='unverified_word_quantity_boundary' and o['cell_role']=='value' and o['cell_row']==2
    assert o['unresolved_boundary']=={'side':side,'node':'w:fldSimple'} and 'converted' not in o


def test_nested_table_not_ignored_beside_a_single_scalar_paragraph(tmp_path):
    d=Document();t=d.add_table(2,1);t.cell(0,0).text='Current (mA)';c=t.cell(1,0)
    c.add_table(1,1).cell(0,0).text='Additional quantity'
    c._tc.remove(c.paragraphs[0]._p);c.paragraphs[0].text='12'
    src=tmp_path/'s.docx';d.save(src)
    assert check(src,{'table':1,'row':2,'column':1,'unit_row':1})['status']=='not_plain_table_cell'


def test_actual_workbook_main_and_si_readonly_cli(tmp_path,capsys):
    book=Workbook();s=book.active;s.title='Measurements';s.append(['Potential (mV)']);s.append([250]);book.save(tmp_path/'source.xlsx')
    for part in ('main','si'):
        d=Document();p=d.add_paragraph('Potential: 250 mV')
        if part=='si':
            ref=el('fldSimple',instr='REF electrode');ref.append(run(' vs RHE'));p._p.append(ref)
            pp=d.add_paragraph();pp._p.append(el('bookmarkStart',name='electrode',id=5));pp.add_run(' vs RHE');pp._p.append(el('bookmarkEnd',id=5))
        d.save(tmp_path/(part+'.docx'))
    spec={'sources':{'data':'source.xlsx'},'objects':{'control':{'inputs':['data']}},
          'documents':{k:{'source':k+'.docx'} for k in ('main','si')},
          'quantities':[{'id':'potential','reference':{'source':'data','sheet':'Measurements','cell':'A2','unit_cell':'A1'},
                         'observations':[{'document':k,'prefix':'Potential: '} for k in ('main','si')]}]}
    cfg=tmp_path/'manifest.json';cfg.write_text(json.dumps(spec));hashes={p:sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    out=tmp_path/'audit.json';main(['--request',Q,'--source',str(cfg),'--execute','--brief','--audit-json',str(out)])
    r=json.loads(capsys.readouterr().out);assert r['status']=='succeeded' and not r['result']['metadata']['host_started']
    data=json.loads(out.read_bytes());q=data['checks']['quantities'][0]
    assert q['status']=='review' and [o['status'] for o in q['observations']]==['found','unverified_word_quantity_boundary']
    assert len(data['review'])==1 and q['reference']['value']=='250' and q['observations'][1]['document']=='si'
    assert all(sha256(p.read_bytes()).hexdigest()==v for p,v in hashes.items())

def test_tracked_paragraph_mark_not_a_confirmed_end(tmp_path):
    d=Document();p=d.add_paragraph('Potential: 250 mV');rpr=el('rPr');rpr.append(el('del',id='7',author='Original collaborator'))
    p._p.get_or_add_pPr().append(rpr);d.add_paragraph(' vs RHE');src=tmp_path/'d.docx';d.save(src)
    o=check(src,{'prefix':'Potential: '},250,'mV')
    assert o['status']=='unverified_word_quantity_boundary' and o['unresolved_boundary']['node']=='w:pPr/w:rPr/w:del'


def test_bookmark_after_quantity_without_continuation_is_safe(tmp_path):
    d=Document();p=d.add_paragraph();p._p.append(el('bookmarkStart',name='measure',id=4));p.add_run('Value: 12 mA.')
    p._p.append(el('bookmarkEnd',id=4));p.add_run()
    f=tmp_path/'d.docx';d.save(f)
    assert check(f,{'prefix':'Value: '})['status']=='found'
