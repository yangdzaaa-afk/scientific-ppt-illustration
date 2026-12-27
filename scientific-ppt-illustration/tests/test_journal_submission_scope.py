# SPDX-License-Identifier: MIT
"""Submission checks are read-only; a definite over-limit needs properly scoped evidence."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from scientific_ppt import run_request

JACS="按 JACS Communication 的投稿要求检查这篇 Word 主文，不修改原稿。"
NC="按 Nature Communications Article 的投稿要求检查这篇 Word 主文，不修改原稿。"
ACS_URL="https://researcher-resources.acs.org/publish/author_guidelines?coden=jacsat"
NC_URL="https://www.nature.com/ncomms/submit/article"


def _doc(path, *, words, title=6, tail=None, before=False, no_start=False, cell=False, resumed=False):
    d=Document()
    d.add_paragraph(" ".join(["test"]*title),"Title")
    if before:
        d.add_paragraph("unmarked "*80)
    if not no_start:
        d.styles.add_style("Abstract", WD_STYLE_TYPE.PARAGRAPH)
        d.add_paragraph("sample "*10, "Abstract")
    if cell:
        d.add_table(1,1).cell(0,0).text="References"
    d.add_paragraph("catalyst "*(words-(0 if no_start else 10)))
    if tail is not None:
        d.add_paragraph(tail)
        d.add_paragraph("funding "*100)
    if resumed:
        d.add_heading("Results",1)
        d.add_paragraph("more "*40)
    d.add_heading("References",1);d.add_paragraph("[1] "+("reference "*80))
    d.save(path)
    return path


def _run(req,paths):
    originals={f:hashlib.sha256(f.read_bytes()).hexdigest() for f in paths}
    state=run_request(req,sources=paths)
    assert all(hashlib.sha256(f.read_bytes()).hexdigest()==sha for f,sha in originals.items())
    assert not any(f for f in paths[0].parent.iterdir() if f not in originals)
    return state


def _report(req,paths):
    state=_run(req,paths)
    assert state['status']=='succeeded'
    return state['artifacts']['result_1']['metadata']['report']


def _total(r):
    return [v for v in r['findings'] if v.get('role')=='manuscript' and v['code']=='word_count_mismatch']


@pytest.mark.parametrize('tail',["Acknowledgements","Acknowledgment: The testing facility.", "Associated Content","Author Information","Funding Sources"])
@pytest.mark.parametrize('n',[2200,2201])
def test_jacs_visible_boundaries_are_not_whole_docx(tmp_path,tail,n):
    f=_doc(tmp_path/'paper.docx',words=n,tail=tail,before=True,cell=True)
    r=_report(JACS,[f]);findings=_total(r)
    assert [v['observed'] for v in findings]==([n] if n>2200 else [])
    assert all(v['source_url']==ACS_URL for v in findings)
    scope=r['journal_scope']
    assert (scope['id'],scope['article_type'],scope['article_type_basis'],scope['part'])==('jacsat','Communication','explicit','main')
    assert any(p.get('visible_subtotal')==n for p in r['rule_coverage']['pending'])
    assert r['status']=='review'  # no author or publication clearance even at the limit


def test_normal_sentence_not_an_end_marker(tmp_path):
    f=_doc(tmp_path/'paper.docx',words=2170,tail='Acknowledgment of calibration drift explains these deviations.')
    findings=_total(_report(JACS,[f]))
    assert findings and findings[0]['observed']>2200


@pytest.mark.parametrize('opts,why',[
    ({'no_start':True},'no identifiable'),
    ({'tail':'Acknowledgements','resumed':True},'ambiguous end'),
])
def test_extent_not_identifiable_is_not_an_evaluated_word_limit(tmp_path,opts,why):
    f=_doc(tmp_path/'paper.docx',words=2230,**opts)
    r=_report(JACS,[f]); assert not _total(r) and ['manuscript','words'] not in r['rule_coverage']['evaluated']
    assert any(why in v['reason'] for v in r['rule_coverage']['pending'])


@pytest.mark.parametrize('query',[
    "按 JACS Article 或 Communication 的投稿要求检查这篇 Word 主文。",
    "不用模板，按 JACS Article 或 Communication 的投稿要求检查正文和 SI。",
    "按 JACS 或 Nature Communications 的投稿要求检查这篇 Word 主文。",
    "按 JACS 的投稿要求检查这份 Word 主文，稿型未定。",
    "按 JACS Au 的投稿要求检查这份 Word 主文。",
    "按 Nature 和 Nature Plants 的投稿要求只检查这篇 Word 的摘要字数。",
])
def test_unresolved_journal_specific_request_cannot_report_unscoped_success(tmp_path,query):
    files=[_doc(tmp_path/'paper.docx',words=2220)]
    if 'SI' in query:files.append(_doc(tmp_path/'si.docx',words=12))
    r=_run(query,files)
    assert r['status']=='needs_input' and 'result_1' not in r['artifacts']
    assert '稿型' in json.dumps(r,ensure_ascii=False)


def test_default_not_author_confirmation_and_plain_lint_unaffected(tmp_path):
    f=_doc(tmp_path/'paper.docx',words=200)
    r=_report("按 JACS 的投稿要求检查这篇论文格式",[f])
    assert r['journal_scope']['article_type_basis']=='catalog_default'
    r=_report("不按期刊要求，只检查这篇 Word 的图号，不要修改",[f])
    assert 'journal_scope' not in r and r['spec'] is None


@pytest.mark.parametrize('n',[15,16])
def test_nature_title_rule_has_specific_catalog_page_and_does_not_apply_to_si(tmp_path,n):
    main=_doc(tmp_path/'paper.docx',words=120,title=n);si=_doc(tmp_path/'si.docx',words=100,title=22)
    r=_report("按 Nature Communications Article 的投稿要求检查正文和 SI，不修改文件。",[main,si])
    f=[v for v in r['findings'] if v.get('role')=='title']
    assert [(v['observed'],v['source_url']) for v in f]==([(16,NC_URL)] if n>15 else [])
    assert r['journal_scope']['part']=='main' and r['companion']['journal_scope']['part']=='si'
    assert not [v for v in r['companion']['findings'] if v.get('role')=='title']
    assert all(x['source'].startswith('https://www.nature.com/') for x in r['rule_coverage']['manual_policies'])


@pytest.mark.parametrize("title,words,expected", [
    ("Novel Electrodes and FIRST Results", 264, ["Novel", "FIRST"]),
    ("Novelty and Firsthand Evidence", 250, []),
    ("First-order Reactions", 251, ["First"]),
])
def test_jacs_communication_title_and_split_abstract_are_scoped(tmp_path, title, words, expected):
    d = Document()
    d.add_paragraph(title, "Title")
    d.styles.add_style("Abstract", WD_STYLE_TYPE.PARAGRAPH)
    for n in (125, words - 125):
        d.add_paragraph("trial " * n, "Abstract")
    d.add_heading("Results", 1)
    d.add_paragraph("A novel method was used first.")
    main = tmp_path / "main.docx"
    d.save(main)
    assert not any(f["code"] == "prohibited_title_word" for f in _report(NC, [main])["findings"])
    si = tmp_path / "SI.docx"
    d.save(si)
    query = "按 JACS Communication 投稿要求只读核查正文和 SI 的标题、摘要、图注、表格、原生 Word REF 域和书签，不修改原稿。"
    result = _report(query, [main, si])
    assert result["journal_scope"]["article_type"] == "Communication"
    assert ["title", "excluded_title_words"] in result["rule_coverage"]["evaluated"]
    titles = [f for f in result["findings"] if f["code"] == "prohibited_title_word"]
    assert [f["observed"] for f in titles] == ([expected] if expected else [])
    assert all(f["source_url"] == ACS_URL and f["strength"] == "prohibited" for f in titles)
    counts = [f for f in result["findings"] if f.get("role") == "abstract"]
    assert [f["observed"] for f in counts] == ([words] if words > 250 else [])
    assert all(f["strength"] == "recommended" and f["source_url"] == ACS_URL for f in counts)
    assert not any(f.get("role") in ("title", "abstract") for f in result["companion"]["findings"])


def test_explicit_title_style_precedes_only_the_byline_guess():
    from manuscript_semantics import _role
    phrase = "Novel Electrodes and FIRST Results"
    assert _role(phrase, {"name": "Title"}, False, False)[0] == "title"
    assert _role("Alice Kent and Bob Stone", {}, False, False)[0] == "author"
    assert _role("Authors: Alice Kent and Bob Stone", {"name": "Title"}, False, False)[0] == "author"
