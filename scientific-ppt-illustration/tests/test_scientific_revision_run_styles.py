# SPDX-License-Identifier: MIT
"""Changing an explicit index or nearby word is not permission to restyle the entire quote."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request
from native_scripts import W

def run(p,t,rgb,level=None,italic=False,sty=None):
    r=p.add_run(t);r.font.color.rgb=RGBColor.from_string(rgb);r.italic=italic
    if level=='sub':r.font.subscript=True
    if level=='sup':r.font.superscript=True
    if sty:r.style=sty
    return r
def load(f):
    with ZipFile(f) as z:return E.fromstring(z.read('word/document.xml'))
def act(tmp_path,d,a,b,ok=True,*,authored_style=None):
    src=tmp_path/'source.docx';d.save(src)
    if authored_style:
        # python-docx only updates styles.xml. Supply the same synthetic style
        # in both Word style parts; genuine variant disagreement must still fail.
        packed=BytesIO()
        with ZipFile(src) as z, ZipFile(packed,'w') as dest:
            styles=E.fromstring(z.read('word/styles.xml'))
            chosen=next(n for n in styles.findall(W+'style') if n.get(W+'styleId')==authored_style)
            for inf in z.infolist():
                data=z.read(inf.filename)
                if inf.filename=='word/stylesWithEffects.xml':
                    alt=E.fromstring(data);alt.append(deepcopy(chosen));data=E.tostring(alt)
                dest.writestr(inf,data)
        src.write_bytes(packed.getvalue())
    before=src.read_bytes();dst=tmp_path/'candidate.docx'
    result=run_request(f'在 Word 正文中，用修订模式把“{a}”改为“{b}”。',sources=[src],destination=dst)
    assert src.read_bytes()==before
    if ok:
        assert result['status']=='succeeded',result['nodes']
        return next(load(dst).iter(W+'ins'))
    assert result['status']!='succeeded' and not dst.exists()
def trace(node):
    return [(c,r.findtext(W+'t'),r.find(W+'rPr/'+W+'color').get(W+'val'),
             (v.get(W+'val') if (v:=r.find(W+'rPr/'+W+'vertAlign')) is not None else None),
             (s.get(W+'val') if (s:=r.find(W+'rPr/'+W+'rStyle')) is not None else None))
            for r in node.findall(W+'r') for c in r.findtext(W+'t', '')]


def test_mixed_formula_preserves_equal_labels_and_local_changed_word(tmp_path):
    d=Document();p=d.add_paragraph('Read ')
    run(p,'alpha ','2A338A',italic=True);run(p,'TiO','A22630');run(p,'2','A22630','sub');run(p,' peak','222222')
    ins=act(tmp_path,d,'alpha TiO₂ peak','alpha TiO₂ band');values=trace(ins)
    assert ''.join(x[0] for x in values)=='alpha TiO2 band'
    assert [x[2] for x in values]==['2A338A']*6+['A22630']*4+['222222']*5
    assert [x[3] for x in values if x[0]=='2']==['subscript']


@pytest.mark.parametrize('glyph',[True,False])
def test_unchanged_script_preserves_source_representation(tmp_path,glyph):
    d=Document();p=d.add_paragraph()
    if glyph:run(p,'CO₂','A22630')
    else:run(p,'CO','A22630');run(p,'2','A22630','sub')
    run(p,' gas','212222');ins=act(tmp_path,d,'CO₂ gas','CO_{2} vapor')
    vals=trace(ins)
    assert ('₂' if glyph else '2') in [v[0] for v in vals]
    assert [v[3] for v in vals if v[0] in '₂2']==([None] if glyph else ['subscript'])


def test_inherited_source_level_overridden_only_where_requested(tmp_path):
    d=Document();p=d.add_paragraph('Read ');st=d.styles.add_style('DerivedSub',WD_STYLE_TYPE.CHARACTER);st.font.subscript=True
    run(p,'CO','221111');run(p,'23','2E66A1',sty=st);run(p,' sample','212121')
    ins=act(tmp_path,d,'CO₂₃ sample','CO₄5 sample',authored_style='DerivedSub');vals=trace(ins)
    assert [(v[0],v[2],v[3],v[4]) for v in vals if v[0] in '45']==[
        ('4','2E66A1',None,'DerivedSub'),('5','2E66A1','baseline','DerivedSub')]


def test_different_script_roles_are_not_interchangeable(tmp_path):
    d=Document();p=d.add_paragraph();run(p,'CO','222222');run(p,'2','773377','sub');run(p,' phase','164611')
    ins=act(tmp_path,d,'CO₂ phase','CO² phases');vals=trace(ins)
    assert [(v[2],v[3]) for v in vals if v[0]=='2']==[('773377','superscript')]


@pytest.mark.parametrize('same',[True,False])
def test_duplicate_semantic_tokens_with_unbound_authored_style(tmp_path,same):
    d=Document();p=d.add_paragraph();run(p,'CO','AA0033');run(p,'2','AA0033','sub');run(p,' / ','222222')
    col='AA0033' if same else '0000AA';run(p,'CO',col);run(p,'2',col,'sub')
    result=act(tmp_path,d,'CO₂ / CO₂','CO₂',ok=same)
    if same:assert {r[2] for r in trace(result)}=={'AA0033'}


def test_insertion_between_materials_without_an_identifiable_style_fails(tmp_path):
    d=Document();p=d.add_paragraph();run(p,'A','AA0033');run(p,'B','0033AA');run(p,'O','228822');run(p,'2','228822','sub')
    act(tmp_path,d,'ABO₂','AXBO₂',False)


def test_new_subscript_at_finish_of_a_coloured_token_uses_its_local_style(tmp_path):
    d=Document();p=d.add_paragraph();run(p,'Method ','AA0033',italic=True);run(p,'CO','443388');run(p,' gas','008855')
    ins=act(tmp_path,d,'Method CO gas','Method CO₂ gas')
    assert [(v[2],v[3]) for v in trace(ins) if v[0]=='2']==[('443388','subscript')]


def test_distinct_format_histories_are_not_made_one_history(tmp_path):
    d=Document();p=d.add_paragraph();parts=[('Fe','998800',None),('2','336699','sub'),('O','881166',None),('3','448844','sub'),(' trace','262626',None)]
    for i,(word,col,lvl) in enumerate(parts,1):
        r=run(p,word,col,lvl);ch=OxmlElement('w:rPrChange');ch.set(qn('w:id'),str(i));ch.set(qn('w:author'),'Editor');ch.set(qn('w:date'),'2020-01-01T01:00:00Z')
        pr=OxmlElement('w:rPr');sz=OxmlElement('w:sz');sz.set(qn('w:val'),str(20+i));pr.append(sz);ch.append(pr);r._r.get_or_add_rPr().append(ch)
    ins=act(tmp_path,d,'Fe₂O₃ trace','Fe₂O₃ trend')
    assert {n.find(W+'rPr/'+W+'sz').get(W+'val') for n in ins.iter(W+'rPrChange')}=={'21','22','23','24','25'}
    whole=load(tmp_path/'candidate.docx');ids=[n.get(W+'id') for n in whole.iter(W+'rPrChange')];assert len(set(ids))==len(ids)


def test_long_shared_ends_are_not_sent_to_the_difference_matcher(monkeypatch):
    import word_scripted_replacement as w
    real=w.SequenceMatcher;counts=[]
    def count(*args,**kw):
        counts.append((len(args[1]),len(args[2])));return real(*args,**kw)
    monkeypatch.setattr(w,'SequenceMatcher',count)
    a=[('A',None)]*4000+[('3',30000)]+[('B',None)]*4000
    b=a[:4000]+[('4',30000)]+a[4001:]
    out=list(w._edits(a,b));assert counts==[(1,1)] and [x[0] for x in out]==['equal','replace','equal']
    with pytest.raises(ValueError,match='有界'):list(w._edits([('A',None)]*2000,[('B',None)]*2000))
    assert counts==[(1,1)]


def test_repeated_material_with_distinct_following_anchor_is_not_ambiguous(tmp_path):
    d=Document();p=d.add_paragraph();run(p,'CO','AA0033');run(p,'2','AA0033','sub')
    run(p,' / rear ','252525');run(p,'CO','0033AA');run(p,'2','0033AA','sub');run(p,' data','252525')
    ins=act(tmp_path,d,'CO₂ / rear CO₂ data','rear CO₂ data');vals=trace(ins)
    assert [(v[2],v[3]) for v in vals if v[0]=='2']==[('0033AA','subscript')]


def test_surrounding_words_do_not_make_a_repeated_coloured_formula_unambiguous(tmp_path):
    d=Document();p=d.add_paragraph();run(p,'Compare ','262626');run(p,'CO','AA0033');run(p,'2','AA0033','sub')
    run(p,' / ','262626');run(p,'CO','0033AA');run(p,'2','0033AA','sub');run(p,' today','262626')
    act(tmp_path,d,'Compare CO₂ / CO₂ today','Compare CO₂ today',False)


def test_manual_large_style_ties_stop_before_building_origin_matrix(monkeypatch):
    import word_scripted_replacement as w
    def no_matrix(*args):raise AssertionError('over-budget matrix allocated')
    monkeypatch.setattr(w,'array',no_matrix)
    n=2000;tokens=[('A',None)]*n;owners=[i%2 for i in range(n)]
    with pytest.raises(ValueError,match='有界'):
        w._check_origins(tokens,tokens[:-1],owners,['A']*n,[b'red',b'blue'],[b'red',b'blue'],
                         [(owners[i],i) for i in range(n-1)])
