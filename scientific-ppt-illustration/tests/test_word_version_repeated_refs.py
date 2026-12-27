# SPDX-License-Identifier: MIT
"""A saved REF can disappear behind identical visible SI text and a second working REF."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from lxml import etree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from document_audit import audit
from manuscript_objects import W, compare
from scientific_ppt import main

REQUEST = "只比较两版 Word 补充材料，查看图文变化，不修改文档。"


def field(p, code, cache, complex_field):
    if code is None:
        p.add_run(cache)
    elif not complex_field:
        f = ET.SubElement(p._p, W+"fldSimple", {W+"instr": code})
        ET.SubElement(ET.SubElement(f, W+"r"), W+"t").text = cache
    else:
        for tag, val in (("fldChar", "begin"), ("instrText", code),
                         ("fldChar", "separate"), ("t", cache), ("fldChar", "end")):
            el = ET.SubElement(ET.SubElement(p._p, W+"r"), W+tag)
            if tag == "fldChar":
                el.set(W+"fldCharType", val)
            else:
                el.text = val


def make(path, refs, *, other=None, reversed_forms=False):
    d = Document()
    p = d.add_paragraph("The two traces are shown in ")
    for i, (code, val) in enumerate(refs):
        p.add_run("Figure S")
        field(p, code, val, bool(i % 2) ^ reversed_forms)
        p.add_run(("a and ", "b.")[i % 2])
    if other:
        p = d.add_paragraph("See also ")
        field(p, other, "7", False)
    p = d.add_paragraph("Figure S", style="Caption")
    ET.SubElement(p._p, W+"bookmarkStart", {W+"id": "7", W+"name": "FigS7"})
    field(p, "SEQ Figure", "7", False)
    ET.SubElement(p._p, W+"bookmarkEnd", {W+"id": "7"})
    p.add_run(". Synthetic relaxation data.")
    d.save(path)
    return path


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def read_fields(p):
    with ZipFile(p) as z:
        xml = ET.fromstring(z.read("word/document.xml"))
    first = xml.find(W+"body/"+W+"p")
    refs = [(n.get(W+"instr") or n.text or "").strip() for n in first.iter(W+"fldSimple", W+"instrText")]
    return "".join(x.text or "" for x in first.iter(W+"t")), refs


@pytest.mark.parametrize("kind", ["REF", "PAGEREF"])
def test_public_compare_and_bundle_do_not_lose_one_unlinked_field(tmp_path, capsys, kind):
    code = kind + " FigS7"
    original = make(tmp_path/"original.docx", [(code, "7"), (code, "7")])
    revised = make(tmp_path/"revised.docx", [(None, "7"), (code, "7")])
    initial = [digest(original), digest(revised)]
    text, refs = read_fields(original)
    assert refs == [code, code] and read_fields(revised) == (text, [code])
    main(["--request", REQUEST, "--source", str(original), "--source", str(revised), "--brief", "--execute"])
    result = json.loads(capsys.readouterr().out)
    assert result["route"] == "document_comparison" and result["status"] == "succeeded"
    report = result["result"]["metadata"]["report"]
    assert report["source_sha256"] == initial[0] and report["revised_sha256"] == initial[1]
    assert [k for k,v in report.items() if k.endswith("changes") and v] == ["reference_changes"]
    row, = report["reference_changes"]
    assert row["key"] == [1,kind,"FigS7"] and row["comparison"] == "ordered_occurrences_not_paired"
    assert [row[k]["count"] for k in ("before","after")] == [2,1]
    for side in ("before","after"):
        assert len(row[side]["occurrences"]) == row[side]["count"]
        assert all(o == {"paragraph":1,"field":kind,"target":"FigS7","value":"7","status":"found"}
                   for o in row[side]["occurrences"])
    combined = audit({"word":{"before":str(original),"after":str(revised)}})
    assert combined["status"] == "review_required" and combined["review"] == [{"source":"Word","changes":["reference_changes"]}]
    assert [digest(original),digest(revised)] == initial and set(tmp_path.iterdir()) == {original,revised}


@pytest.mark.parametrize("old,new", [(["7","7"],["8","7"]), (["8","7"],["7","8"]),
                                    (["7","7"],[]), ([],["7","7"]), (["8","7"],["8","7"])])
def test_order_and_multiplicity_of_saved_values(tmp_path, old, new):
    def save(name, vals):
        return make(tmp_path/name, [("REF FigS7",v) for v in vals])
    a, b = save("old.docx", old), save("new.docx", new)
    changes = compare(a,b)["reference_changes"]
    if old == new:
        assert not changes
        return
    r, = changes
    for side, vals in (("before", old), ("after", new)):
        assert r[side]["count"] == len(vals)
        assert [o["value"] for o in r[side]["occurrences"]] == vals
        assert [o["status"] for o in r[side]["occurrences"]] == ["found" if v == "7" else "stale_cache" for v in vals]


def test_singletons_and_other_keys_retain_old_row_schema(tmp_path):
    a = make(tmp_path/"a.docx",[("REF FigS7","7"),("PAGEREF FigS7","7")],other="REF FigS7")
    b = make(tmp_path/"b.docx",[("REF FigS7","8"),("PAGEREF FigS7","7")],other="REF FigS7")
    r, = compare(a,b)["reference_changes"]
    assert r["key"] == (1,"REF","FigS7") and set(r) == {"key","before","after"}
    assert r["before"]["status"] == "found" and r["after"]["status"] == "stale_cache"


def test_retarget_only_one_of_repeated_fields_does_not_hide_the_loss(tmp_path):
    a = make(tmp_path/"a.docx",[("REF FigS7","7")]*2)
    b = make(tmp_path/"b.docx",[("REF Missing","7"),("REF FigS7","7")])
    changes = {v["key"][-1]:v for v in compare(a,b)["reference_changes"]}
    assert changes["FigS7"]["after"]["count"] == 1
    assert changes["Missing"]["before"] is None and changes["Missing"]["after"]["status"] == "missing_bookmark"


def test_same_saved_report_or_unrelated_prose_is_not_a_ref_change(tmp_path):
    refs = [("REF FigS7","7")]*2
    a = make(tmp_path/"a.docx", refs)
    b = make(tmp_path/"b.docx", refs, reversed_forms=True)
    assert compare(a,b)["reference_changes"] == []
    d = Document(b); d.add_paragraph("Review completed."); d.save(b)
    result = compare(a,b)
    assert result["paragraph_changes"] and not result["reference_changes"]
