# SPDX-License-Identifier: MIT
"""The manuscript-only operation cannot assign a known SI to the main output."""
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
import sys
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree as E

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from journal_document_roles import bind_pair, verify_pair
from scientific_ppt import plan_request, run_request
from test_journal_review_candidate import Q, fixtures


def sha(p):
    return sha256(p.read_bytes()).hexdigest()


def test_exact_both_names_bind_in_plan_and_in_candidate(tmp_path):
    main, si, style = fixtures(tmp_path)
    orig = [sha(p) for p in (main, si, style)]
    q = '补充信息=“SI.docx”，主文="main.docx"；'+Q
    plan = plan_request(q, sources=[si, main, style])
    assert plan["source_binding"]["source"] == str(main)
    assert plan["source_binding"]["companion"] == str(si)
    out = tmp_path / "candidate"
    r = run_request(q, sources=[si, main, style], destination=out)
    assert r["status"] == "succeeded"
    rep = r["artifacts"]["result_1"]["metadata"]["report"]
    assert rep["input_roles"] == {"main":{"name":main.name,"sha256":orig[0]},
                                   "si":{"name":si.name,"sha256":orig[1]}}
    assert rep["format"]["revisions"] > 0
    assert sha(out/"SI.docx") == orig[1]
    assert Document(out/"main.docx").paragraphs[0].text == Document(main).paragraphs[0].text
    with ZipFile(main) as a, ZipFile(out/"main.docx") as b:
        assert set(a.namelist()) == set(b.namelist())
        from test_word_generated_style_variants import assert_only_generated_style_definitions
        assert_only_generated_style_definitions(a, b)
        before, after = [E.fromstring(z.read("word/document.xml")) for z in (a,b)]
        for tag in ("ins","fldSimple","bookmarkStart","bookmarkEnd","oMath","drawing"):
            def segments(root):
                return [E.tostring(n,method="c14n",exclusive=True) for n in root.iter() if E.QName(n).localname==tag]
            assert segments(before) and segments(before)==segments(after)
    assert [sha(p) for p in (main,si,style)] == orig


@pytest.mark.parametrize("prefix,reverse",[
    ("",True), ("正文=SI.docx，SI=main.docx；",True),
    ("正文=foo.docx，SI=SI.docx；",False), ("正文=main.docx，SI=main.docx；",False),
    ("正文=MAIN.docx，SI=SI.docx；",False), ("正文=main.docx；",False),
    ("正文=main.docx，SI=SI.docx；接受所有修订；",False),
])
def test_conflicting_nearly_matching_or_incomplete_declaration_never_publishes(tmp_path,prefix,reverse):
    main,si,style=fixtures(tmp_path);out=tmp_path/"candidate"
    src=([si,main] if reverse else [main,si])+[style]; frozen=list(map(sha,src))
    r=run_request(prefix+Q,sources=src,destination=out)
    assert r["status"]=="needs_input" and not out.exists() and list(map(sha,src))==frozen


@pytest.mark.parametrize("names",[
    ("supporting-information.docx","manuscript.docx"),
    ("SI.docx","ambiguous.docx"), ("unknown.docx","Main Text.docx"),
    ("补充材料.docx","补充信息.docx"), ("main.docx","manuscript.docx"),
])
def test_negative_hints_can_block_but_not_implicitly_reassign(tmp_path,names):
    main,si,_=fixtures(tmp_path);a,b=tmp_path/"a",tmp_path/"b";a.mkdir();b.mkdir()
    x=Path(copyfile(main,a/names[0]));y=Path(copyfile(si,b/names[1]))
    with pytest.raises(ValueError): verify_pair(x,y)


def test_uninformative_names_keep_the_documented_order_or_explicit_exact_roles(tmp_path):
    main,si,_=fixtures(tmp_path)
    main=main.rename(tmp_path/"data.7 manuscript-v2.docx");si=si.rename(tmp_path/"silicon study.docx")
    assert bind_pair(Q,[main,si])==(main,si,Q)
    decl='正文=“data.7 manuscript-v2.docx”，SI=`silicon study.docx`；'
    assert bind_pair(decl+Q,[si,main])==(main,si,Q)


def test_ambiguous_or_duplicate_originals_cannot_represent_independent_manuscripts(tmp_path):
    main,si,_=fixtures(tmp_path)
    copyfile(main,si)
    with pytest.raises(ValueError): verify_pair(main,si)
    folder=tmp_path/"elsewhere";folder.mkdir();also=folder/main.name
    d=Document();d.add_paragraph("Distinct bytes, but two same-named attachments.");d.save(also)
    with pytest.raises(ValueError): verify_pair(main,also)
