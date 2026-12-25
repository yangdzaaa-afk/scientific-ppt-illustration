# SPDX-License-Identifier: MIT
"""Keep tracked formatting and scientific objects intact across panel renumbering."""
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_format import apply_styles
from native_scripts import W
from panel_mentions import update
from paper_series import register
from scientific_ppt import run_request
from test_paper_series import calls, linked_sources, save


def xml(path):
    with ZipFile(path) as archive:
        return etree.fromstring(archive.read("word/document.xml"))


def snapshot(root):
    # Complete trees. IDs of unrelated author changes may not be silently replaced.
    tags = ("m:oMath", "w:fldSimple", "w:fldChar", "w:instrText", "w:vertAlign", "w:ins")
    return {tag: [etree.tostring(e, method="c14n", exclusive=True) for e in root.iter(qn(tag))]
            for tag in tags}


def _protected(doc):
    p = doc.add_paragraph("Handwritten annotation: ")
    mark = OxmlElement("w:ins")
    mark.set(qn("w:id"), "700")
    mark.set(qn("w:author"), "Fixture author")
    r = OxmlElement("w:r"); t = OxmlElement("w:t")
    t.text = "Do not change Figure 9a."
    r.append(t); mark.append(r); p._p.append(mark)
    m = OxmlElement("m:oMath"); r = OxmlElement("m:r"); t = OxmlElement("m:t")
    t.text = "x+y"; r.append(t); m.append(r); p._p.append(m)
    p = doc.add_paragraph("Cu")
    p.add_run("2").font.subscript = True
    p.add_run("+").font.superscript = True
    f = doc.add_paragraph("Literature: ")
    def marker(kind):
        obj = OxmlElement("w:fldChar"); obj.set(qn("w:fldCharType"), kind)
        f.add_run()._r.append(obj)
    marker("begin")
    ins = OxmlElement("w:instrText"); ins.text = ' ADDIN ZOTERO_ITEM CSL_CITATION {"citationID":"fixture"} '
    f.add_run()._r.append(ins)
    marker("separate")
    f.add_run("(a) Cold conditions")  # identical text inside the field must NOT be changed
    marker("end")


def run_linked_case(folder):
    manifest, changes = linked_sources(folder)
    config = json.loads((folder / "linked-config.json").read_text())
    normalized = {}
    for name in ("article.docx", "SI.docx"):
        doc = Document(folder / name)
        # Force a real tracked format revision on the single run containing both references.
        doc.paragraphs[1].runs[0].font.name = "Courier New"
        doc.paragraphs[1].runs[0].font.size = Pt(17)
        if name == "SI.docx":
            doc.add_paragraph("Figure S1. Supporting calibration only.")
            doc.add_paragraph("See Figure S1 for the independent calibration.")
            # This is an existing author's format change, not the main-text
            # journal profile. Never apply the main journal rule to the SI.
            change = OxmlElement("w:rPrChange")
            change.set(qn("w:id"), "655"); change.set(qn("w:author"), "SI author")
            change.append(OxmlElement("w:rPr"))
            doc.paragraphs[1].runs[0]._r.get_or_add_rPr().append(change)
        _protected(doc)
        authored = folder / ("authored-" + name)
        doc.save(authored)
        if name == "article.docx":
            prepared = folder / ("prepared-" + name)
            assert apply_styles(authored, None, prepared, profile="jacs_article")["reversal_verified"]
        else:
            prepared = authored
        config["documents"][name]["source"] = prepared.name
        normalized[name] = prepared
    manifest = folder / "prepared-series.json"
    register(save(folder / "prepared-config.json", config), manifest)
    frozen = {p: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    out = folder / "delivered"
    state = run_request("修改 Figure 3 后同步正文、SI 和汇报", sources=[manifest, changes],
                        destination=out, allow_host=True)
    assert state["status"] == "succeeded", state["nodes"]
    assert not state["artifacts"]["result_1"]["metadata"]["report"]["review"]
    for name, original in normalized.items():
        result = out / name
        old, new = xml(original), xml(result)
        ids = lambda row: [n.get(W + "id") for n in row.iter(W + "rPrChange")]
        assert set(ids(old)) <= set(ids(new)) and len(set(ids(new))) == len(ids(new))
        # The two letters in the simple body run do not create any new formatting
        # revision. Reordering the mixed-style caption may genuinely split a run.
        old_body, new_body = (node.find(W + "body").findall(W + "p")[1] for node in (old, new))
        assert len(ids(old_body)) == 1 and ids(old_body) == ids(new_body)
        assert snapshot(new) == snapshot(old)
        doc = Document(result)
        if name == "SI.docx":
            assert "Figure S1. Supporting calibration only." in [p.text for p in doc.paragraphs]
            assert "See Figure S1 for the independent calibration." in [p.text for p in doc.paragraphs]
        assert doc.paragraphs[1].text == "See (b) Cold conditions and (a) Warm conditions."
        with ZipFile(result) as z:
            assert any(z.read(k) == (out / "figure.png").read_bytes() for k in z.namelist()
                       if k.startswith("word/media/"))
    assert (out / "talk.pptx").is_file()
    assert all(p.read_bytes() == data for p, data in frozen.items())
    return out


def test_journal_formatted_main_and_si_follow_panel_order_with_one_id_per_revision(tmp_path, calls):
    run_linked_case(tmp_path)
    assert len(calls) == 1


def test_reordering_splits_styled_runs_only_when_needed_and_keeps_new_ids_unique(tmp_path):
    doc = Document()
    p = doc.add_paragraph()
    start = OxmlElement("w:bookmarkStart"); start.set(qn("w:name"), "fig"); start.set(qn("w:id"), "6")
    p._p.append(start)
    for text, idn in (("Caption: (a) Cold.", "10"), (" (b) Warm. Author note.", "11")):
        run = p.add_run(text)
        ch = OxmlElement("w:rPrChange")
        ch.set(qn("w:id"), idn); ch.set(qn("w:author"), "Original author")
        ch.append(OxmlElement("w:rPr")); run._r.get_or_add_rPr().append(ch)
    end = OxmlElement("w:bookmarkEnd"); end.set(qn("w:id"), "6"); p._p.append(end)
    _protected(doc)  # unrelated original ID 700 must not collide
    src, dest = tmp_path / "src.docx", tmp_path / "out.docx"
    doc.save(src)
    before = src.read_bytes()
    rule = {"bookmark": "fig", "reorder": True, "mentions":
            {"cold": "({mark}) Cold.", "warm": "({mark}) Warm."}}
    r = update(src, dest, rule, {"cold": "a", "warm": "b"},
               {"cold": "b", "warm": "a"}, ["warm", "cold"])
    assert r["review"] == [] and src.read_bytes() == before
    assert Document(dest).paragraphs[0].text == "Caption: (a) Warm. (b) Cold. Author note."
    marks = list(xml(dest).iter(W + "rPrChange"))
    ids = [int(m.get(W + "id")) for m in marks]
    assert len(ids) == len(set(ids))
    assert {10, 11} <= set(ids) and all(i > 700 for i in set(ids) - {10, 11})
    assert len(ids) > 2 and all(m.get(W + "author") == "Original author" for m in marks)
    assert snapshot(xml(dest)) == snapshot(xml(src))
    # An ambiguous author edit must not be rewritten.
    ambiguous = Document(src)
    ambiguous.paragraphs[0].add_run(" (a) Cold.")
    changed = tmp_path / "manual.docx"; ambiguous.save(changed)
    rejected = tmp_path / "unchanged.docx"
    report = update(changed, rejected, rule, {"cold":"a","warm":"b"},
                    {"cold":"b","warm":"a"}, ["warm","cold"])
    assert report["review"] and rejected.read_bytes() == changed.read_bytes()
