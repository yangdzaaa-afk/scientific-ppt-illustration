# SPDX-License-Identifier: MIT
"""Chapter TOC ownership, including split field codes; no real host refresh."""
from io import BytesIO
from pathlib import Path
import json, sys
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from manuscript_format import apply_styles
from scientific_ppt import main
from word_chapter_toc import chapter_toc_scope
from word_layout import apply_layout


def el(tag,**attr):
    n=OxmlElement('w:'+tag)
    for k,v in attr.items():n.set(qn('w:'+k),v)
    return n


def simple(parent,code):
    n=el('fldSimple',instr=code);parent.append(n);return n


def mark(parent,kind):
    r=el('r');r.append(el('fldChar',fldCharType=kind));parent.append(r)


def instruction(parent,value):
    r=el('r');n=el('instrText');n.text=value;r.append(n);parent.append(r)


@pytest.mark.parametrize('code,kind',[
    (' TOC ','chapter'),(r'ToC \o "1-3" \h \z \u','chapter'),(r'TOC \u \n 2-4','chapter'),
    (r'TOC \h \* MERGEFORMAT','chapter'),(r'TOC \o \p "-" \w','chapter'),
    (r'TOC \c "Supplementary Figure" \h','caption'),(r'TOC \a 图 \z','caption'),
    (r'TOC \o "1-3" \s Chapter \d ":"','chapter'),(r'TOC \c "Table" \n','caption'),
    (r'TOC \c "Scheme" \p "\"','caption'),('TOCCopy',None),
    (r'DOCPROPERTY "TOC \c Figure"',None)])
def test_offline_sources_not_display_or_quoted_switches(code,kind):
    d=Document();simple(d.add_paragraph()._p,code)
    assert chapter_toc_scope(d.element.body)=={k:int(k==kind) for k in ('chapter','caption')}


@pytest.mark.parametrize('code',[r'TOC \c "Figure" \o "1-3"',r'TOC \c',r'TOC \c "\o"',r'TOC \t "Caption,1"',
    r'TOC \f F',r'TOC \b Part1 \o "1-2"',r'TOC \unknown',r'TOC \o "3-1"',r'TOC \o "1-3',
    r'TOC \c Fig \c Table','TOC '+' '*4199+r'\f F'])
def test_unproven_sources_are_not_duplicates_or_permission_to_add(code):
    d=Document();simple(d.add_paragraph()._p,code)
    with pytest.raises(ValueError,match='chapter_toc_scope'):chapter_toc_scope(d.element.body)


@pytest.mark.parametrize('kind',['ins','del','moveTo','cell','smartTag','bound','placeholder','result','operand','broken',
                                  'operator_split','unknown_switch_fragment','two'])
def test_uncertain_scope_never_writes(kind):
    d=Document();n=d.add_paragraph()._p;code=r' TOC \o "1-3" '
    if kind in ('ins','del','moveTo','smartTag'):
        outer=el(kind);n.append(outer);simple(outer,code)
    elif kind=='cell':simple(d.add_table(rows=1,cols=1).cell(0,0).paragraphs[0]._p,code)
    elif kind in ('bound','placeholder'):
        sdt=el('sdt');pr=el('sdtPr');pr.append(el('dataBinding' if kind=='bound' else 'showingPlcHdr'));sdt.append(pr)
        cont=el('sdtContent');sdt.append(cont);n.append(sdt);simple(cont,code)
    elif kind=='two':simple(n,code);simple(d.add_paragraph()._p,code)
    elif kind=='broken':mark(n,'begin');instruction(n,code);mark(n,'separate')
    elif kind in ('result','operand'):
        mark(n,'begin');instruction(n,' IF 1 = ')
        if kind=='result':mark(n,'separate')
        simple(n,code);mark(n,'end')
    else:
        mark(n,'begin');instruction(n,' T' if kind=='operator_split' else ' TOC ')
        inside=el('ins');n.append(inside);simple(inside,'REF Used')
        instruction(n,'OC' if kind=='operator_split' else r'\u');mark(n,'end')
    with pytest.raises(ValueError,match='chapter_toc_scope'):chapter_toc_scope(d.element.body)


def test_true_chapter_code_in_sdt_cached_revision_ref_survives(tmp_path):
    d=Document();sdt=el('sdt');cont=el('sdtContent');sdt.append(cont);d.element.body.insert(0,sdt)
    p=el('p');cont.append(p);mark(p,'begin')
    for frag in [' T','O','c ',r'\o "1-2"']:instruction(p,frag)
    mark(p,'separate');h=el('hyperlink');p.append(h);simple(h,'PAGEREF Methods')
    q=el('p');cont.append(q);ins=el('ins',id='7',author='A');q.append(ins);r=el('r');t=el('t');t.text='entry';r.append(t);ins.append(r);mark(q,'end')
    simple(d.add_paragraph()._p,r'TOC \c "Figure"');b=BytesIO();d.save(b);raw=b.getvalue()
    out,rep=apply_layout(raw,{'toc':5})
    assert rep['toc']=='preserved' and rep['toc_scope']=={'existing_chapter':1,'preserved_caption_directories':1}
    assert out==raw


def test_real_unified_entry_host_permission_is_not_a_refresh_request(tmp_path,capsys,monkeypatch):
    import word_layout
    def forbidden(*args):pytest.fail('host refresh not requested')
    monkeypatch.setattr(word_layout,'refresh_toc',forbidden)
    d=Document();d.add_heading('Results',1);simple(d.add_paragraph()._p,r'TOC \c "Figure"')
    src=tmp_path/'draft.docx';d.save(src);before=src.read_bytes()
    cfg=tmp_path/'rules.json';cfg.write_text('{"layout":{"toc":3}}')
    dst=tmp_path/'new.docx'
    main(['--request','按规范排版 Word，添加章节目录，不刷新已有域','--source',str(src),'--source',str(cfg),'--output',str(dst),'--execute','--brief','--allow-host'])
    r=json.loads(capsys.readouterr().out);meta=r['result']['metadata']
    assert r['status']=='succeeded' and not meta['host_started'] and 'toc_updated' not in meta['report']['layout']
    assert chapter_toc_scope(Document(dst).element.body)=={'chapter':1,'caption':1}
    assert src.read_bytes()==before and apply_layout(dst.read_bytes(),{'toc':3})[0]==dst.read_bytes()


def test_refresh_needs_explicit_optin_and_verified_single_target(tmp_path,monkeypatch):
    import office_session
    monkeypatch.setattr(office_session,'word_session',lambda:pytest.fail('unsafe host open'))
    d=Document();d.add_heading('Results',1);simple(d.add_paragraph()._p,r'TOC \c "Table"')
    src=tmp_path/'draft.docx';d.save(src);cfg=tmp_path/'rules.json'
    cfg.write_text('{"layout":{"toc":2,"refresh_chapter_toc":true}}');dst=tmp_path/'new.docx'
    with pytest.raises(ValueError,match='--allow-host'):apply_styles(src,cfg,dst)
    with pytest.raises(ValueError,match='chapter_toc_refresh_scope'):apply_styles(src,cfg,dst,allow_host=True)
    assert not dst.exists()
    for invalid in ({'refresh_chapter_toc':True},{'toc':3,'refresh_chapter_toc':1}):
        with pytest.raises(ValueError,match='refresh_chapter_toc'):apply_layout(src.read_bytes(),invalid)

@pytest.mark.parametrize('q,wants',[
    ('按规范排版 Word；仅刷新章节目录',True),('按规范排版 Word；请更新章节目录。',True),
    ('按规范排版 Word，文中原话是“刷新章节目录”',False),('按规范排版 Word，不要刷新章节目录',False),
    ('按规范排版 Word，刷新章节目录；不要更新域',False),('Set layout; refresh only the chapter table of contents',True),
    ('Do not open Word; refresh the chapter table of contents',False),
    ('refresh the chapter table of contents; no field updates',False)])
def test_refresh_operation_clause_is_not_permission_or_quoted_content(q,wants):
    from word_chapter_toc import explicit_refresh
    assert explicit_refresh(q)==wants


def test_rule_cannot_override_unified_request_not_to_refresh(tmp_path,capsys,monkeypatch):
    import word_layout
    monkeypatch.setattr(word_layout,'refresh_toc',lambda _:pytest.fail('contradictory refresh reached host'))
    d=Document();d.add_heading('Results',1);src=tmp_path/'d.docx';d.save(src);dst=tmp_path/'out.docx'
    cfg=tmp_path/'r.json';cfg.write_text('{"layout":{"toc":3,"refresh_chapter_toc":true}}')
    with pytest.raises(SystemExit) as exit_status:
        main(['--request','按规范排版 Word，添加章节目录，不刷新已有域','--source',str(src),'--source',str(cfg),
              '--execute','--output',str(dst),'--brief','--allow-host'])
    assert exit_status.value.code==2
    assert json.loads(capsys.readouterr().out)['status']=='failed' and not dst.exists()


def test_explicit_refresh_cannot_report_success_after_only_inserting_a_field(tmp_path,monkeypatch):
    import word_layout
    monkeypatch.setattr(word_layout,'refresh_toc',lambda _:pytest.fail('no refresh rule'))
    d=Document();d.add_heading('Methods',1);src=tmp_path/'d.docx';d.save(src);dst=tmp_path/'out.docx'
    cfg=tmp_path/'r.json';cfg.write_text('{"layout":{"toc":3}}')
    with pytest.raises(ValueError,match='refresh_chapter_toc'):
        apply_styles(src,cfg,dst,allow_host=True,request_text='按规范排版 Word；仅刷新章节目录')
    assert not dst.exists()


@pytest.mark.parametrize('guard',['header-history','tracking','locked'])
def test_scoped_explicit_refresh_cannot_open_word_over_review_state(tmp_path,monkeypatch,guard):
    import office_session
    monkeypatch.setattr(office_session,'word_session',lambda:pytest.fail('unsafe native refresh'))
    d=Document();d.add_heading('Methods',1);f=simple(d.add_paragraph()._p,r'TOC \o "1-3"')
    if guard=='tracking':d.settings.element.append(el('trackRevisions'))
    elif guard=='header-history':
        p=d.sections[0].header.paragraphs[0]._p;n=el('ins',id='7',author='Other');p.append(n)
        r=el('r');t=el('t');t.text='reviewed';r.append(t);n.append(r)
    else:f.set(qn('w:fldLock'),'true')
    src=tmp_path/'src.docx';d.save(src);dst=tmp_path/'out.docx'
    with pytest.raises(ValueError,match='chapter_toc_refresh_scope'):
        apply_styles(src,None,dst,profile={'layout':{'toc':3,'refresh_chapter_toc':True}},
                     allow_host=True,request_text='按规范排版 Word；仅刷新章节目录')
    assert not dst.exists()


@pytest.mark.parametrize('family',['moveToRange','customXmlInsRange'])
def test_range_markers_distinguish_toc_inside_and_after_a_collaborator_change(family):
    d=Document();p=d.add_paragraph()._p;p.append(el(family+'Start',id='15'));f=simple(p,'TOC')
    p=d.add_paragraph()._p;p.append(el(family+'End',id='15'))
    with pytest.raises(ValueError,match='chapter_toc_scope'):chapter_toc_scope(d.element.body)
    f.getparent().remove(f);p.append(f)
    assert chapter_toc_scope(d.element.body)=={'chapter':1,'caption':0}
