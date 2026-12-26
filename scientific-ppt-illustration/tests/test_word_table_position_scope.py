# SPDX-License-Identifier: MIT
"""A stored table selector must not silently jump a locked table, row or cell."""
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree as E
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_objects import apply
from manuscript_semantics import build_index
from scientific_ppt import main,run_request
from word_layout import apply_layout
from native_scripts import W

Q='按照提供的规范排版 Word 论文正文'
RULE={'header_rows':1,'numeric_columns':[2],'keep_rows':True}


def el(tag,**attrs):
    n=OxmlElement('w:'+tag)
    for a,v in attrs.items():n.set(qn('w:'+a),v)
    return n


def wrap(n,kind='sdt'):
    p=n.getparent();at=p.index(n);outer=el(kind);p.insert(at,outer)
    if kind=='sdt':
        pr=el('sdtPr');pr.append(el('lock',val='sdtContentLocked'));outer.append(pr)
        inner=el('sdtContent');outer.append(inner)
    else:inner=outer
    inner.append(n)
    return outer


def table(doc,tag='A'):
    t=doc.add_table(3,3)
    for i,data in enumerate([['Sample','Current (mA)','Note'],[tag,'12','keep left'],['B','8','stable']]):
        for j,v in enumerate(data):t.cell(i,j).text=v
    return t


def save(d,f):
    d.save(f);return f.read_bytes()


def layout(raw,*indices):
    return apply_layout(raw,{'tables':[dict(index=i,**RULE) for i in indices]})


@pytest.mark.parametrize('level',['table','row','cell'])
@pytest.mark.parametrize('kind',['sdt','customXml'])
def test_actual_wrapper_never_silently_changes_positional_target(tmp_path,kind,level):
    d=Document();first=table(d);second=table(d,'Y')
    target={'table':first._tbl,'row':first.rows[0]._tr,'cell':first.cell(1,0)._tc}[level]
    wrap(target,kind);p=tmp_path/'doc.docx';raw=save(d,p)
    with pytest.raises(ValueError,match='table_(position|grid)_unverified'):layout(raw,1)
    # Object-authoring API has an explicit header fingerprint. Two tables may
    # share headers: a matching header alone does not prove a stable ordinal.
    dest=tmp_path/'other.docx'
    with pytest.raises(ValueError):
        apply(p,{'tables':[dict(index=1,headers=['Sample','Current (mA)','Note'],**RULE)]},dest)
    assert not dest.exists() and p.read_bytes()==raw
    r=build_index(p)['table_position_review']
    if level=='table':assert r['first_unmapped_table_container']=={'before_direct_index':1,'container':'w:'+kind}
    else:assert r['tables_with_unverified_grid'][0]['direct_index']==1


@pytest.mark.parametrize('mark',['ins','del','tblGridChange','tblPrExChange','cellIns','cellDel','cellMerge','trPrChange'])
def test_unsettled_native_structure_blocks_before_repeat_or_align(tmp_path,mark):
    d=Document();t=table(d)
    if mark in ('ins','del','trPrChange'):prop=t.rows[0]._tr.get_or_add_trPr()
    elif mark=='tblGridChange':prop=t._tbl.tblGrid
    elif mark=='tblPrExChange':prop=el('tblPrEx');t.rows[0]._tr.insert(0,prop)
    else:prop=t.cell(0,0)._tc.get_or_add_tcPr()
    prop.append(el(mark,id='22',author='Synthetic reviewer'));f=tmp_path/'s.docx';raw=save(d,f)
    with pytest.raises(ValueError,match=mark):layout(raw,1)
    assert mark in build_index(f)['table_position_review']['tables_with_unverified_grid'][0]['reason']


def test_separate_nested_or_later_members_do_not_block_authorized_target(tmp_path):
    d=Document();d.add_paragraph('Measured cells');t=table(d);other=table(d,'X')
    inner=t.cell(1,2).add_table(2,1);inner.cell(0,0).text='Settings';inner.cell(1,0).text='42';wrap(inner.rows[0]._tr)
    wrap(other._tbl);src=tmp_path/'s.docx';raw=save(d,src)
    before=E.fromstring(ZipFile(BytesIO(raw)).read('word/document.xml'))
    output,r=layout(raw,1);after=E.fromstring(ZipFile(BytesIO(output)).read('word/document.xml'))
    ns={'w':W[1:-1]};xp=lambda e,s:e.xpath(s,namespaces=ns)
    for s in ('//w:tbl//w:tbl','/w:document/w:body/w:sdt'):
        assert E.tostring(xp(before,s)[0],method='c14n')==E.tostring(xp(after,s)[0],method='c14n')
    assert r['tables']==[1] and xp(after,'/w:document/w:body/w:tbl[1]/w:tr[2]/w:tc[2]/w:p/w:pPr/w:jc/@w:val')==['right']
    assert build_index(src)['table_position_review']['first_unmapped_table_container']['before_direct_index']==2


def test_text_level_revisions_sdt_and_textbox_are_not_row_or_table_slots(tmp_path):
    d=Document();p=d.add_paragraph();s=el('sdt');p._p.append(s);c=el('sdtContent');s.append(c)
    tx=el('txbxContent');c.append(tx);tx.append(el('tbl'))
    t=table(d);r=t.cell(1,0).paragraphs[0].runs[0]._r;wrap(r,'ins')
    doc=tmp_path/'s.docx';raw=save(d,doc);out,stats=layout(raw,1)
    assert stats['tables']==[1] and b'w:ins' in ZipFile(BytesIO(out)).read('word/document.xml')
    assert 'table_position_review' not in build_index(doc)


def test_materializing_a_later_ambiguous_table_never_publishes_partial_candidate(tmp_path):
    d=Document();table(d);locked=table(d,'locked');wrap(locked._tbl);table(d,'last')
    path=tmp_path/'paper.docx';before=save(d,path);spec=tmp_path/'lab.json'
    spec.write_text(json.dumps({'name':'ordered','roles':{},'layout':{'tables':[dict(index=i,**RULE) for i in (1,2)]}}))
    dst=tmp_path/'candidate.docx';state=run_request(Q,sources=[path,spec],destination=dst)
    assert state['status']=='failed' and not dst.exists() and path.read_bytes()==before
    assert 'table_position_unverified' in str(state['nodes'])


def test_only_wrapped_table_is_not_an_empty_safe_inventory(tmp_path,capsys):
    d=Document();t=table(d);wrap(t._tbl);p=tmp_path/'paper.docx';before=save(d,p);full=tmp_path/'audit.json'
    main(['--request','提取 Word 的全文结构和段落角色','--source',str(p),'--execute','--brief','--audit-json',str(full)])
    assert json.loads(capsys.readouterr().out)['status']=='succeeded';r=json.loads(full.read_bytes())
    assert r['tables']==[] and r['table_position_review']['first_unmapped_table_container']['before_direct_index']==1 and p.read_bytes()==before
    with pytest.raises(ValueError,match='table_position_unverified'):layout(before,1)


def test_compatibility_or_altchunk_is_not_silently_ignored(tmp_path):
    d=Document();t=table(d);s=E.Element('{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent')
    p=t._tbl.getparent();p.insert(p.index(t._tbl),s);f=E.SubElement(s,'{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback')
    f.append(t._tbl);table(d)
    path=tmp_path/'alt.docx';raw=save(d,path)
    with pytest.raises(ValueError,match='AlternateContent'):layout(raw,1)
    d=Document();t=table(d);t._tbl.addprevious(el('altChunk'));raw=save(d,path)
    with pytest.raises(ValueError,match='altChunk'):layout(raw,1)


def test_proven_grid_before_preserves_table_column_index(tmp_path):
    d=Document();t=table(d);r=t.rows[1]._tr;r.remove(r.findall(W+'tc')[0]);r.get_or_add_trPr().append(el('gridBefore',val='1'))
    f=tmp_path/'s.docx';raw=save(d,f);out,_=layout(raw,1)
    root=E.fromstring(ZipFile(BytesIO(out)).read('word/document.xml'));n={'w':W[1:-1]}
    ps=root.xpath('//w:tbl/w:tr[2]/w:tc/w:p',namespaces=n)
    assert len(ps)==2 and ps[0].xpath('w:r/w:t/text()',namespaces=n)==['12']
    assert ps[0].xpath('w:pPr/w:jc/@w:val',namespaces=n)==['right'] and not ps[1].xpath('w:pPr/w:jc',namespaces=n)
    assert 'table_position_review' not in build_index(f)
