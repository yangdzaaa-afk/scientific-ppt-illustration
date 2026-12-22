# SPDX-License-Identifier: MIT
"""Exact, reversible scientist-authored edits in real Word XML."""

from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from lxml import etree
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_objects import MAIN, apply, inspect
from native_scripts import W


def root(path):
    with ZipFile(path) as z:
        return etree.fromstring(z.read(MAIN))


def original(path):
    doc = Document()
    p = doc.add_paragraph("Background at ")
    p.add_run("5 °C")
    p = doc.add_paragraph("Scan at ")
    doc.add_comment(
        [p.add_run("5 "), p.add_run("°C")], text="Check temperature", author="Reviewer"
    )
    p.add_run(".")
    p = doc.add_paragraph("Before H")
    p.add_run("2").font.subscript = True
    p.add_run("O scans; repeat.")
    p = doc.add_paragraph()
    existing = etree.SubElement(
        p._p, W + "ins", {W + "id": "37", W + "author": "Reviewer"}
    )
    etree.SubElement(etree.SubElement(existing, W + "r"), W + "t").text = "Unresolved"
    for field in ["begin", "separate", "end"]:
        etree.SubElement(p.add_run()._r, W + "fldChar", {W + "fldCharType": field})
        if field == "begin":
            etree.SubElement(
                p.add_run()._r, W + "instrText"
            ).text = " ADDIN ZOTERO_ITEM CSL_CITATION original "
        if field == "separate":
            p.add_run("Cited text")
    hidden = doc.add_paragraph().add_run("Private")
    hidden.font.hidden = True
    doc.save(path)


def resolve(src, out, report, action):
    decisions = [
        dict(item, action=action)
        for row in report["tracked_edits"]
        for item in row["revisions"]
    ]
    apply(src, {"revisions": decisions}, out)
    return Document(out)


def test_reversible_comment_and_scientific_text(tmp_path, monkeypatch):
    monkeypatch.setenv("SPI_AUTHOR", "Editor")
    src, out, accepted, rejected = [
        tmp_path / name for name in ("src.docx", "out.docx", "ok.docx", "no.docx")
    ]
    original(src)
    data = src.read_bytes()
    edits = [
        {"comment": "0", "anchor": "5 °C", "replace": "25 °C"},
        {"anchor": "H2O", "replace": "D2O"},
        {"anchor": "scans", "after": " at E^{0}"},
        {"anchor": "repeat", "before": "please "},
        {"anchor": "Before ", "replace": ""},
    ]
    report = apply(src, {"tracked_edits": edits}, out)
    assert src.read_bytes() == data
    actions = [item for row in report["tracked_edits"] for item in row["revisions"]]
    assert len(set(item["id"] for item in actions)) == len(actions) == 7
    assert all(int(item["id"]) > 37 for item in actions)
    review = inspect(out)
    assert review["comments"][0]["selection"] == "25 °C"
    assert len(review["tracked_revisions"]) == 8
    with ZipFile(src) as before, ZipFile(out) as after:
        for part in set(before.namelist()) - {MAIN, "docProps/core.xml"}:
            assert before.read(part) == after.read(part)
    xml = root(out)
    for change in xml.iter(W + "ins", W + "del"):
        if change.get(W + "id") == "37":
            assert change.get(W + "author") == "Reviewer"
            continue
        assert change.get(W + "author") == "Editor"
        assert change.get(W + "date").endswith("Z")
        if change.tag == W + "del":
            assert not list(change.iter(W + "t"))
    yes = resolve(out, accepted, report, "accept")
    no = resolve(out, rejected, report, "reject")
    assert [p.text for p in yes.paragraphs[:3]] == [
        "Background at 5 °C",
        "Scan at 25 °C.",
        "D2O scans at E0; please repeat.",
    ]
    assert [r.font.subscript for r in yes.paragraphs[2].runs if r.text == "2"] == [True]
    assert [r.font.superscript for r in yes.paragraphs[2].runs if r.text == "0"] == [
        True
    ]
    assert [p.text for p in no.paragraphs] == [p.text for p in Document(src).paragraphs]
    assert inspect(rejected)["comments"] == inspect(src)["comments"]
    for path in (accepted, rejected):
        assert inspect(path)["tracked_revisions"] == inspect(src)["tracked_revisions"]
        assert [n.text for n in root(path).iter(W + "instrText")] == [
            n.text for n in root(src).iter(W + "instrText")
        ]


@pytest.mark.parametrize(
    "edits",
    [
        [{"anchor": "Unresolved", "replace": "accepted"}],
        [{"anchor": "Private", "replace": "visible"}],
        [{"anchor": "Cited text", "replace": "invalid"}],
        [{"anchor": "5 °C", "replace": "ambiguous"}],
        [{"anchor": "5 °", "comment": "0", "replace": "partial"}],
        [{"anchor": "25 °C", "comment": "0", "replace": "stale"}],
        [{"anchor": "5 °C", "comment": "8", "replace": "missing"}],
        [{"anchor": "H2O", "replace": "water"}, {"anchor": "2O", "replace": "overlap"}],
        [{"anchor": "H2O", "replace": "water\nnew"}],
        [{"anchor": "H2O", "replace": "water", "after": "insert"}],
        [{"anchor": "H2O", "replace": "H2O"}],
        [],
    ],
)
def test_refuse_stale_ambiguous_or_protected(tmp_path, edits):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    original(src)
    with pytest.raises(ValueError):
        apply(src, {"tracked_edits": edits}, out)
    assert not out.exists()


def test_tracked_change_inside_field_protected(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    doc = Document()
    p = doc.add_paragraph()
    etree.SubElement(p.add_run()._r, W + "fldChar", {W + "fldCharType": "begin"})
    change = etree.SubElement(
        p._p, W + "ins", {W + "id": "2", W + "author": "Reviewer"}
    )
    etree.SubElement(etree.SubElement(change, W + "r"), W + "t").text = "citation"
    etree.SubElement(p.add_run()._r, W + "fldChar", {W + "fldCharType": "end"})
    doc.save(src)
    with pytest.raises(ValueError):
        apply(src, {"revisions": [{"kind": "ins", "id": "2", "action": "accept"}]}, out)
    assert not out.exists()


def test_integrated_decision_and_new_edits(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    original(src)
    result = apply(
        src,
        {
            "revisions": [{"kind": "ins", "id": "37", "action": "accept"}],
            "tracked_edits": [{"anchor": "Unresolved", "replace": "New text"}],
        },
        out,
    )
    assert all(int(item["id"]) > 37 for item in result["tracked_edits"][0]["revisions"])


def test_middle_index_preserved_on_multiple_changes(tmp_path):
    src, out, final = [tmp_path / name for name in ("s.docx", "o.docx", "final.docx")]
    original(src)
    report = apply(
        src, {"tracked_edits": [{"anchor": "H2O scans", "replace": "D2O traces"}]}, out
    )
    doc = resolve(out, final, report, "accept")
    assert doc.paragraphs[2].text == "Before D2O traces; repeat."
    assert any(run.font.subscript and run.text == "2" for run in doc.paragraphs[2].runs)
