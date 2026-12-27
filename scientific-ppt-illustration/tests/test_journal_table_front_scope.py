# SPDX-License-Identifier: MIT
"""Title/Abstract paragraphs inside a study table are data, not paper front matter."""
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from lxml import etree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from manuscript_semantics import build_index
from scientific_ppt import run_request
from test_journal_review_candidate import Q as FORMAT

J = "按 JACS Communication 投稿要求只读核查正文和 SI 的标题、摘要、图注、表格、原生 Word REF 域和书签，不修改原稿。"
GET = "只读提取这份 Word 的标题、摘要与关键词，不改稿。"
HASH = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def doc(path, *, anchored=True, words=248, sensitive=False, order="after", title_style=True):
    d = Document()
    d.styles.add_style("Abstract", WD_STYLE_TYPE.PARAGRAPH)

    def text():
        if anchored:
            d.add_paragraph("Novel author title" if sensitive else "Manuscript author title", "Title")
            d.add_paragraph("Abstract: " + "ion "*words)
            d.add_paragraph("Keywords: Cu; electrode")
        d.add_heading("Results",1)
        d.add_paragraph("See Table 1 for a source record, and Figure S1 for supporting data.")

    def record():
        t = d.add_table(3, 2); t.style = "Table Grid"
        t.cell(0,0).text = "Imported bibliographic entry"
        p=t.cell(0,1).paragraphs[0]
        if title_style: p.style="Title"
        p.add_run("Novel first paper in the dataset")
        t.cell(1,0).text = "Record abstract"
        p=t.cell(1,1).paragraphs[0]
        if title_style: p.style="Abstract"; p.add_run("Imported text from prior work")
        else: p.add_run("Abstract: Imported text from prior work")
        t.cell(2,0).text="Keywords: data; not-front"
        t.cell(2,1).text="0.750 V"
        d.add_paragraph("Table 1. Values from a source record.", "Caption")

    if order == "before": record(); text()
    else: text(); record()
    d.save(path)


def sources(tmp, **kw):
    main,si=tmp/"main.docx",tmp/"SI.docx"
    doc(main,**kw)
    d=Document(); d.add_paragraph("Figure S1. Source spectra.", "Caption"); d.save(si)
    return [main,si]


def report(q, paths):
    result=run_request(q,sources=paths)
    assert result["status"]=="succeeded",result
    return result["artifacts"]["result_1"]["metadata"]["report"]


@pytest.mark.parametrize("words,sensitive,order,title_style", [(248,False,"after",True),(251,True,"before",True),(250,False,"after",False)])
def test_journal_only_scores_actual_title_and_abstract(tmp_path,words,sensitive,order,title_style):
    p=sources(tmp_path,words=words,sensitive=sensitive,order=order,title_style=title_style)
    prior=list(map(HASH,p))
    r=report(J,p)
    assert prior==list(map(HASH,p)); assert set(tmp_path.iterdir())==set(p)
    assert [f["observed"] for f in r["findings"] if f["code"]=="prohibited_title_word"]==([["Novel"]] if sensitive else [])
    assert [f["observed"] for f in r["findings"] if f["code"]=="word_count_mismatch" and f["role"]=="abstract"]==([words] if words>250 else [])
    assert ["title","excluded_title_words"] in r["rule_coverage"]["evaluated"]
    assert ["abstract","words"] in r["rule_coverage"]["evaluated"]
    assert {b["label"] for b in r["citation_bindings"] if b["status"]=="exact_caption"}=={"1","S1"}
    assert r["companion"]["source_sha256"]==prior[1]
    f=report(GET,p[:1])["front_matter"]
    assert f["title"]==["Novel author title" if sensitive else "Manuscript author title"]
    assert f["keywords"]==["Cu; electrode"] and len(f["abstract"])==1 and f["abstract"][0].split()==["ion"]*words
    # Table contents/styling still exist in the full *structural* index.
    full=build_index(p[0]); assert full["front_matter"]["title"]==f["title"]
    assert any(row["container"]=="table_cell" and row["text"]=="0.750 V" for row in full["paragraphs"])
    assert len(full["tables"])==1


def test_table_only_front_candidates_need_manual_binding_instead_of_missing_or_pass(tmp_path):
    main,si=sources(tmp_path,anchored=False)
    q=report(GET,[main])
    assert q["front_matter"]=={"title":[],"abstract":[],"keywords":[]}
    assert set(q["needs_review"])=={"title","abstract","keywords"} and q["not_identified"]==[]
    r=report(J,[main,si]);cov=r["rule_coverage"]
    assert ["title","excluded_title_words"] not in cov["evaluated"] and ["abstract","words"] not in cov["evaluated"]
    assert all(any(p["role"]==role and p["property"]==prop and "table cell" in p["reason"] for p in cov["pending"])
               for role,prop in (("title","excluded_title_words"),("abstract","words")))
    assert not any(f.get("role") in ("title","abstract") for f in r["findings"])


def test_joint_formatting_candidate_and_table_remain_independently_scoped(tmp_path):
    from test_journal_review_candidate import fixtures
    p=fixtures(tmp_path);d=Document(p[0])
    t=d.add_table(2,1)
    t.cell(0,0).paragraphs[0].style="Title";t.cell(0,0).paragraphs[0].add_run("First imported title")
    t.cell(1,0).text="Abstract: "+"imported "*260
    d.save(p[0]);before=list(map(HASH,p));out=tmp_path/"bundle"
    r=run_request(FORMAT,sources=p,destination=out)
    assert r["status"]=="succeeded",r
    assert before==list(map(HASH,p)) and (out/"SI.docx").read_bytes()==p[1].read_bytes()
    audit=json.loads((out/"journal-review.json").read_bytes())["lint"]
    # The actual fixture title has Novel; the added data-cell title is not the paper's.
    assert [f["observed"] for f in audit["findings"] if f["code"]=="prohibited_title_word"]==[["Novel"]]
    assert not any(f.get("role")=="abstract" and f["code"]=="word_count_mismatch" for f in audit["findings"])
    with ZipFile(p[0]) as original, ZipFile(out/"main.docx") as candidate:
        a,b=[ET.fromstring(z.read("word/document.xml")) for z in (original,candidate)]
        for name in ("tbl","oMath","vertAlign","fldSimple","bookmarkStart","bookmarkEnd","drawing"):
            nodes=lambda root:[ET.tostring(n,method="c14n",exclusive=True) for n in root.iter("{*}"+name)]
            assert nodes(a) and nodes(a)==nodes(b), name


@pytest.mark.parametrize("extra_body", [True,False])
def test_explicit_local_role_which_only_occurs_in_data_cells_blocks_entire_bundle(tmp_path,extra_body):
    src=sources(tmp_path,anchored=False)
    style=tmp_path/"style.json"
    roles={"title":{"size_pt":18},"abstract":{"size_pt":12}}
    if extra_body: roles["body"]={"size_pt":14}
    style.write_text(json.dumps({"roles":roles})); src.append(style)
    before=list(map(HASH,src)); dst=tmp_path/"unused"
    state=run_request(FORMAT,sources=src,destination=dst)
    assert state["status"] != "succeeded" and not dst.exists() and before==list(map(HASH,src))
    assert "table cell" in str(state)

def abstract_fixture(folder, boundary, style_roles, *, si_tail=False):
    from io import BytesIO
    from PIL import Image
    main,si=folder/"main.docx",folder/"SI.docx"
    d=Document();d.add_paragraph("Calibrated detector response","Title")
    tbl=d.add_table(2,2);tbl.cell(0,0).text="Run";tbl.cell(0,1).text="Signal (nA)"
    tbl.cell(1,0).text="Control";tbl.cell(1,1).text="0.0625"
    pix=BytesIO();im=Image.new("RGB",(42,24),"white")
    for i in range(3,37):im.putpixel((i,21-i//2),(80,70,60))
    im.save(pix,"PNG");d.add_picture(BytesIO(pix.getvalue()));d.add_paragraph("Figure 1. Calibration trace.","Caption")
    d.add_heading("Abstract",1)
    abstract="Response measurement. "+"signal "*38   # exactly 40 words
    body="The acquisition record was independently checked. "+"detector "*238  # 244 words
    if boundary=="styled":
        d.styles.add_style("Abstract", WD_STYLE_TYPE.PARAGRAPH)
        d.add_paragraph(abstract,"Abstract");d.add_paragraph(body,"Abstract")
    else:
        d.add_paragraph(abstract)
        if boundary=="heading":d.add_heading("Results",1)
        elif boundary=="keywords":d.add_paragraph("Keywords: detector; sampling")
        if boundary!="single":d.add_paragraph(body)
    d.save(main)
    d=Document();d.add_paragraph("Supporting measurements","Title")
    d.add_picture(BytesIO(pix.getvalue()));d.add_paragraph("Figure S1. Supporting calibration trace.","Caption")
    if si_tail:
        d.add_heading("Abstract",1);d.add_paragraph("One unmarked paragraph.");d.add_paragraph("Another paragraph.")
    d.save(si);style=folder/"style.json";style.write_text(json.dumps({"roles":style_roles}));return [main,si,style]

def protected_xml(doc):
    with ZipFile(doc) as z:
        root=ET.fromstring(z.read("word/document.xml"))
        canon=lambda n:ET.tostring(n,method="c14n",exclusive=True)
        return dict(
            media={n:z.read(n) for n in z.namelist() if n.startswith('word/media/') or n.endswith('.rels')},
            tables=[canon(e) for e in root.iter('{*}tbl')],drawings=[canon(e) for e in root.iter('{*}drawing')],
            prose=[canon(p) for p in root.iter('{*}p') if ''.join(p.itertext()).startswith(('Response measurement.','The acquisition record'))],
        )

@pytest.mark.parametrize('boundary,over',[('ambiguous',False),('heading',False),('keywords',False),('styled',True),('single',False)])
def test_joint_abstract_count_agrees_with_front_extraction_boundaries(tmp_path,boundary,over):
    src=abstract_fixture(tmp_path,boundary,{'abstract':{'size_pt':17}},si_tail=boundary=='heading')
    before=list(map(HASH,src));r=report(J,src[:2]);selected=report(GET,src[:1])
    hits=[f['observed'] for f in r['findings'] if f['code']=='word_count_mismatch' and f['role']=='abstract']
    assert hits==([284] if over else [])
    cov=r['rule_coverage']
    if boundary=='ambiguous':
        full=build_index(src[0])
        assert len(full['front_matter']['abstract'])==2 and 'provisional role candidates' in full['front_matter_review']['abstract']
        assert sum(bool(row.get('uncertain_abstract_end')) for row in full['paragraphs'])==2
        assert not selected['front_matter']['abstract'] and 'abstract' in selected['needs_review']
        assert ['abstract','words'] not in cov['evaluated']
        assert any(p['role']=='abstract' and p['property']=='words' and 'Confirm its end' in p['reason'] for p in cov['pending'])
    else:
        assert ['abstract','words'] in cov['evaluated']
        assert len(" ".join(selected["front_matter"]["abstract"]).split())==(284 if over else 40)
    assert r['companion']['source_sha256']==HASH(src[1]) and before==list(map(HASH,src))

@pytest.mark.parametrize('scope',['abstract','mixed','title','bounded'])
def test_local_style_no_partial_application_to_an_unmarked_abstract_tail(tmp_path,scope):
    roles={'title':{'size_pt':19}} if scope=='title' else {'abstract':{'size_pt':17}}
    if scope=='mixed':roles['title']={'size_pt':19}
    src=abstract_fixture(tmp_path,'heading' if scope=='bounded' else 'ambiguous',roles);before=list(map(HASH,src))
    out=tmp_path/'review';state=run_request(FORMAT,sources=src,destination=out)
    assert before==list(map(HASH,src))
    if scope in ('abstract','mixed'):
        assert state['status']!='succeeded' and 'Confirm its end' in str(state) and not out.exists()
        return
    assert state['status']=='succeeded' and HASH(out/'SI.docx')==before[1]
    main=out/'main.docx';doc=Document(main);s=protected_xml(src[0]);t=protected_xml(main)
    assert s['media']==t['media'] and s['tables']==t['tables'] and s['drawings']==t['drawings']
    if scope=='title':
        assert len(s['prose'])==2 and s['prose']==t['prose']
        assert doc.paragraphs[0].style.name.startswith('SPI title')
    else:
        assert next(p for p in doc.paragraphs if p.text.startswith('Response measurement')).style.name.startswith('SPI abstract')
        assert next(p for p in doc.paragraphs if p.text.startswith('The acquisition record')).style.name=='Normal'
