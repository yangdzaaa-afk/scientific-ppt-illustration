# SPDX-License-Identifier: MIT
"""Read-only scientific quantity audit: a displayed percent and the stored fraction are not equal numbers."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile
from lxml import etree as E
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from openpyxl import Workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles import Font
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
import pytest
K=Path(__file__).resolve().parents[1];sys.path.insert(0,str(K/'scripts'))
from scientific_ppt import run_request
from workbook_percent import percent_basis

Q='把正文、SI 和 Excel 数据放在一起做联合审查，核对实验数值'
H=lambda p:sha256(p.read_bytes()).hexdigest()
SS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def fixture(root,val,fmt,declared='%',observed='42',obsunit='%',special='',tol=0):
    b=Workbook();ws=b.active;ws.title='Results';ws.append(['numerator','denominator',f'Rate ({declared})'])
    ws.append([21,50,'=A2/B2' if special in ('cached','uncached') else val])
    ws['C2'].number_format=fmt
    if special in ('cf','other-cf','colour'):
        dxf=(DifferentialStyle(font=Font(color='008800')) if special=='colour' else
             DifferentialStyle(numFmt=NumberFormat(numFmtId=2,formatCode='0.00')))
        ws.conditional_formatting.add('D2:D9' if special=='other-cf' else 'C2:C9',
                                      Rule(type='expression',dxf=dxf,formula=['1=1']))
    if special=='column':ws.column_dimensions['C'].number_format='0.0%'
    if special=='row':ws.row_dimensions[2].number_format='0.0%'
    file=root/'source.xlsx';b.save(file)
    if special=='cached':
        temp=root/'cache.tmp'
        with ZipFile(file) as a,ZipFile(temp,'w')as out:
            for info in a.infolist():
                data=a.read(info)
                if info.filename=='xl/worksheets/sheet1.xml':
                    sheet=E.fromstring(data);c=sheet.find(f".//{SS}c[@r='C2']")
                    assert c.findtext(SS+'f')=='A2/B2'
                    c.find(SS+'v').text=str(val);data=E.tostring(sheet)
                out.writestr(info,data)
        temp.replace(file)
    w=Document();w.add_paragraph('Numeric result: '+observed+' '+obsunit+'.')
    p=w.add_paragraph()._p
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),' REF Fig_A ')
    rr=OxmlElement('w:r');tt=OxmlElement('w:t');tt.text='Figure 1';rr.append(tt);field.append(rr);p.append(field)
    change=OxmlElement('w:ins')
    for k,v in {'id':'19','author':'Other reviewer','date':'2026-01-01T00:00:00Z'}.items():change.set(qn('w:'+k),v)
    rr=OxmlElement('w:r');tt=OxmlElement('w:t');tt.text='Unrelated revision';rr.append(tt);change.append(rr);p.append(change)
    eq=OxmlElement('m:oMath');rr=OxmlElement('m:r');tt=OxmlElement('m:t');tt.text='x';rr.append(tt);eq.append(rr);p.append(eq)
    main=root/'main.docx';w.save(main)
    w=Document();t=w.add_table(rows=2,cols=1);t.cell(0,0).text=f'Rate ({obsunit})';t.cell(1,0).text=observed
    si=root/'si.docx';w.save(si)
    manifest={'sources':{'s':file.name},'documents':{'main':{'source':main.name},'si':{'source':si.name}},
              'objects':{'test':{'inputs':['s']}},'quantities':[{'id':'rate','tolerance':tol,
              'reference':{'source':'s','sheet':'Results','cell':'C2','unit_cell':'C1'},'observations':[
              {'document':'main','prefix':'Numeric result: '},{'document':'si','table':1,'row':2,'column':1,'unit_row':1}]}]}
    cfg=root/'manifest.json';cfg.write_text(json.dumps(manifest),encoding='utf-8');return cfg,file,main,si


def report(tmp,*a,**kw):
    cfg,file,main,si=files=fixture(tmp,*a,**kw);before={p.name:H(p) for p in files}
    result=run_request(Q,sources=[cfg])
    assert result['status']=='succeeded' and before=={p.name:H(p) for p in files}
    meta=result['artifacts']['result_1']['metadata'];assert meta['route']=='manuscript_review' and not meta['host_started']
    review=meta['report'];assert review['sources']['s']['sha256']==H(file)
    return review['checks']['quantities'][0]


@pytest.mark.parametrize('val,fmt,unit,observed,obsunit,expected,basis',[
    (.42,'0.00%','%','42.00','%','found','stored_fraction_as_percent'),
    (.42,'0.00%','%','0.42','%','different','stored_fraction_as_percent'),
    (.42,'0%','fraction','42','%','found','stored_fraction_as_percent'),
    (.42,'0%','%','0.42','fraction','found','stored_fraction_as_percent'),
    (42,'0.00','%','42','%','found','stored_numeric'),
    (.42,'General','%','0.42','%','found','stored_numeric'),
    (.42,'0.00"%"','%','0.42','%','found','stored_numeric_literal_percent'),
    (.42,r'0.00\%','%','0.42','%','found','stored_numeric_literal_percent'),
    (-.42,'0.00%;[Red](0.00%);0.00','%','-42','%','found','stored_fraction_as_percent'),
    (0,'0.00%;[Red](0.00%);0.00','%','0','%','found','stored_numeric'),
    (-.42,'0.00;[Red]-0.0%','%','-42','%','found','stored_fraction_as_percent'),
    (.42,'0.00;[Red]-0.0%','%','0.42','%','found','stored_numeric'),
    (1.43,'0%','%','143','%','found','stored_fraction_as_percent'),
    (.42,'0.0E+00','%','0.42','%','found','stored_numeric'),
    (.42056,'0%','%','42.056','%','found','stored_fraction_as_percent')])
def test_native_storage_vs_literal_points_and_word_table(tmp_path,val,fmt,unit,observed,obsunit,expected,basis):
    row=report(tmp_path,val,fmt,unit,observed,obsunit)
    assert [x['status'] for x in row['observations']]==[expected]*2
    ref=row['reference'];assert ref['excel_percent']['basis']==basis and Decimal(ref['raw'])==Decimal(str(val))
    assert Decimal(ref['value'])==Decimal(str(val))*(100 if basis=='stored_fraction_as_percent' and unit=='%' else 1)


@pytest.mark.parametrize('val,fmt,unit,special,status',[
    (.42,'0.00%','mV','','percent_format_unit_mismatch'),(.42,r'0.00\%','fraction','','percent_format_unit_mismatch'),
    (.42,'[>=1]0%;0.0','%','','unverified_excel_percent_format'),(.42,'0.0,,%','%','','unverified_excel_percent_format'),
    (.42,'0.0%%','%','','unverified_excel_percent_format'),(.42,'0%00','%','','unverified_excel_percent_format'),
    (.42,'0.0%','%','cf','unverified_excel_percent_format'),(.42,'General','%','column','unverified_excel_percent_format'),
    (.42,'General','%','row','unverified_excel_percent_format'),(.42,'0%','%','uncached','blank_or_uncached')])
def test_ambiguous_reference_is_review_not_a_document_correction(tmp_path,val,fmt,unit,special,status):
    row=report(tmp_path,val,fmt,unit,special=special)
    assert row['status']=='review' and row['reference']['status']==status
    assert [v['status'] for v in row['observations']]==['reference_unavailable']*2


@pytest.mark.parametrize('special',['cached','other-cf','colour'])
def test_cached_numeric_and_unrelated_or_colour_only_formats(tmp_path,special):
    r=report(tmp_path,.42,'0.00%',special=special)
    assert r['status']=='found' and r['reference']['excel_percent']['calculation'].endswith('not recalculated')


def test_declared_tolerance_is_in_percentage_points_not_raw_fraction(tmp_path):
    row=report(tmp_path,.42056,'0%',observed='42',tol=.05)
    assert row['status']=='review' and all(Decimal(x['difference'])==Decimal('-.056') for x in row['observations'])


def test_percent_sign_in_quoted_comment_or_spacing_is_not_an_operator():
    assert percent_basis('0.0_%;0%',Decimal('2'))==('stored_numeric',1)
    # Semicolon in a literal is never a section separator. Unknown decorative
    # text in the *negative* section must not affect the positive section.
    assert percent_basis('0.0%;0.0"note;%"',Decimal('.42'))==('stored_fraction_as_percent',1)


def test_numeric_looking_excel_text_is_not_scaled_by_numeric_format(tmp_path):
    row=report(tmp_path,'0.42','0.0%',observed='0.42')
    assert row['status']=='found' and row['reference']['excel_percent']['basis']=='text_value_no_numeric_percent_scaling'


def test_explicit_reference_unit_and_correct_percentage_point_tolerance(tmp_path):
    cfg,src,main,si=fixture(tmp_path,.42056,'0%','%','42',tol=.057)
    spec=json.loads(cfg.read_bytes());ref=spec['quantities'][0]['reference'];ref.pop('unit_cell');ref['unit']='%'
    cfg.write_text(json.dumps(spec));before=[H(path) for path in (cfg,src,main,si)]
    d=run_request(Q,sources=[cfg]); assert before==[H(path) for path in (cfg,src,main,si)]
    q=d['artifacts']['result_1']['metadata']['report']['checks']['quantities'][0]
    assert q['status']=='found' and Decimal(q['reference']['value'])==Decimal('42.056')


def test_native_percent_style_does_not_become_moles_in_a_derived_calculation(tmp_path):
    cfg,src,main,si=fixture(tmp_path,.42,'0%');spec=json.loads(cfg.read_bytes());quote=spec['quantities'][0]
    quote['reference']={'formula':'yield',
        'product':{'source':'s','sheet':'Results','cell':'C2','unit':'mmol'},
        'theoretical':{'source':'s','sheet':'Results','cell':'B2','unit':'mmol'}}
    cfg.write_text(json.dumps(spec));before=[H(x) for x in (cfg,src,main,si)]
    result=run_request(Q,sources=[cfg]);r=result['artifacts']['result_1']['metadata']['report']['checks']['quantities'][0]
    assert r['status']=='review' and r['reference']['status']=='input_unavailable'
    assert r['reference']['product']['status']=='percent_format_unit_mismatch'
    assert [H(x) for x in (cfg,src,main,si)]==before
