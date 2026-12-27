# SPDX-License-Identifier: MIT
"""An identifier is not an entire Word run; a font split is not an identifier boundary."""
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile
import sys

import pytest
from docx import Document
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from native_scripts import W, M, normalize_runs, _literal_ranges
from manuscript_objects import apply

def runs(p):
    return [(r.findtext(W+"t"),r.find(W+"rPr/"+W+"vertAlign").get(W+"val") if r.find(W+"rPr/"+W+"vertAlign") is not None else None) for r in p.iter(W+"r") if r.find(W+"t") is not None]

def root(path):
    with ZipFile(path) as z:return E.fromstring(z.read("word/document.xml"))

@pytest.mark.parametrize("token",["https://example.org/δ¹⁸O?q=D₂O","10.0000/synthetic-SO₄",
                                  "record-δ¹⁸O.csv","“tracer δ¹⁸O data.csv”","'tracer δ¹⁸O data.csv'"])
def test_adjacent_authored_science_is_native_without_rewriting_identifier(tmp_path,token):
    doc=Document();p=doc.add_paragraph("D₂O and "+token+" contrast with H₂¹⁸O.")
    src=tmp_path/"a.docx";out=tmp_path/"b.docx";doc.save(src);before=src.read_bytes()
    report=apply(src,{"normalize_scripts":True},out)
    assert src.read_bytes()==before and report["native_scripts"]["converted_runs"]==1
    p=next(root(out).iter(W+"p")); styled=runs(p)
    assert [(v,level) for v,level in styled if level]==[("2","subscript"),("2","subscript"),("18","superscript")]
    assert token in ''.join(v for v,level in styled if not level)
    assert normalize_runs(p)==0


@pytest.mark.parametrize("fragments",[["https:/","/example.org/δ","¹⁸O"],["10.","0000/", "synthetic-δ¹⁸O"],
                                      ["data-δ","¹⁸O",".csv"],["“data δ","¹⁸O reference",".csv”"]])
def test_identifier_broken_by_author_run_or_bookmark_is_not_changed(tmp_path,fragments):
    doc=Document();p=doc.add_paragraph();p.add_run("H₂O ")
    for i,frag in enumerate(fragments):
        r=p.add_run(frag);r.bold=bool(i%2)
        if i==0:
            for name in ("bookmarkStart","bookmarkEnd"):
                mark=E.Element(W+name,{W+"id":"11"})
                if name=="bookmarkStart":mark.set(W+"name","SourceToken")
                p._p.append(mark)
    p.add_run(" and D₂O.");src=tmp_path/'source.docx';out=tmp_path/'out.docx';doc.save(src)
    report=apply(src,{"normalize_scripts":True},out)
    assert report["native_scripts"]["converted_runs"]==2
    original=next(root(src).iter(W+'p'));cand=next(root(out).iter(W+'p'))
    token=''.join(fragments);assert token in ''.join(v for v,level in runs(cand) if not level)
    for frag in fragments:
        by_text=lambda p: next(n for n in p if n.tag==W+"r" and n.findtext(W+"t")==frag)
        assert E.tostring(by_text(original),method="c14n")==E.tostring(by_text(cand),method="c14n")


def test_literal_range_never_crosses_break_field_or_math_into_normal_prose():
    p=E.fromstring(f'<w:p xmlns:w="{W[1:-1]}" xmlns:m="{M[1:-1]}"><w:r><w:t>https://example.org/δ¹⁸O</w:t><w:br/><w:t>D₂O</w:t></w:r><m:oMath><m:r><m:t>k²</m:t></m:r></m:oMath><w:fldSimple w:instr=" REF bookmark "><w:r><w:t>H₂O</w:t></w:r></w:fldSimple></w:p>'.encode())
    math=E.tostring(p.find(M+"oMath")); fld=E.tostring(p.find(W+"fldSimple"))
    assert normalize_runs(p)==1 and normalize_runs(p)==0
    assert E.tostring(p.find(M+"oMath"))==math and E.tostring(p.find(W+"fldSimple"))==fld
    assert len(list(p.iter(W+'br')))==1 and ('2','subscript') in runs(p)
    assert ('https://example.org/δ¹⁸O', None) in runs(p)


def test_literal_continues_inside_directional_word_wrapper_not_through_its_edges():
    p=E.fromstring(f'<w:p xmlns:w="{W[1:-1]}"><w:r><w:t>H₂O </w:t></w:r><w:dir w:val="ltr"><w:r><w:t>10.0000/</w:t></w:r><w:r><w:t>CO₂</w:t></w:r></w:dir><w:r><w:t> D₂O</w:t></w:r></w:p>'.encode())
    before=E.tostring(p.find(W+"dir"))
    assert normalize_runs(p)==2 and E.tostring(p.find(W+"dir"))==before
    assert [value for value,level in runs(p) if level]==["2","2"]
