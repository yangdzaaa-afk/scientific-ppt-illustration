# SPDX-License-Identifier: MIT
"""Test authored manuscript objects and protected Word package parts."""

import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image
from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from manuscript_objects import MAIN, apply, inspect, media_part
from native_scripts import W, M
from office_output import xml


def _field(paragraph, code, text):
    for tag, value in [
        ("fldChar", "begin"),
        ("instrText", code),
        ("fldChar", "separate"),
        ("t", text),
        ("fldChar", "end"),
    ]:
        node = etree.SubElement(paragraph.add_run()._r, W + tag)
        if tag == "fldChar":
            node.set(W + "fldCharType", value)
        else:
            node.text = value


def test_index_and_write_native_objects_without_touching_citations(tmp_path):
    original, result = tmp_path / "original.docx", tmp_path / "result.docx"
    doc = Document()
    para = doc.add_paragraph("Figure ")
    _field(para, " SEQ Figure \\* ARABIC ", "1")
    para.add_run(". Existing caption")
    para = doc.add_paragraph("See @reff")
    para.add_run("ig with @reft.")
    _field(para, " ADDIN ZOTERO_ITEM CSL_CITATION original ", "(Author, 2025)")
    doc.add_paragraph("@fig", style="Caption")
    doc.add_paragraph("@tab", style="Caption")
    doc.add_paragraph("@eq")
    doc.add_paragraph("@eqn")
    doc.add_paragraph("@scheme", style="Caption")
    deleted = etree.SubElement(doc.add_paragraph()._p, W + "del")
    deletion_text = etree.SubElement(etree.SubElement(deleted, W + "r"), W + "delText")
    deletion_text.text = "@fig"
    doc.save(original)
    baseline = original.read_bytes()
    report = apply(
        original,
        {
            "objects": [
                {
                    "anchor": "@fig",
                    "kind": "Figure",
                    "id": "kinetics",
                    "caption": "O_{2} reduction",
                },
                {"anchor": "@tab", "kind": "Table", "id": "conditions", "prefix": "S"},
                {"anchor": "@eqn", "kind": "Equation", "id": "rate_number"},
                {"anchor": "@scheme", "kind": "Scheme", "id": "paths"},
            ],
            "references": [
                {"anchor": "@reffig", "target": "kinetics"},
                {"anchor": "@reft", "target": "conditions"},
            ],
            "equations": [
                {
                    "anchor": "@eq",
                    "id": "rate_equation",
                    "expression": [
                        {"subsup": ["r", "0", "2"]},
                        "=",
                        {"frac": ["Q", {"sub": ["t", "r"]}]},
                    ],
                }
            ],
        },
        result,
    )
    assert original.read_bytes() == baseline
    assert report["objects"][0]["number"] == "1"
    assert report["objects"][1]["number"] == "2"
    assert report["objects"][1]["bookmarks"] == ["kinetics"]
    assert [item["value"] for item in report["references"]] == ["Figure 2", "Table S1"]
    assert [item["status"] for item in report["references"]] == ["found", "found"]
    assert report["equations"][0]["bookmarks"] == ["rate_equation"]
    assert report["objects"] == inspect(result)["objects"]
    with ZipFile(result) as after, ZipFile(original) as before:
        for name in set(before.namelist()) - {MAIN, "docProps/core.xml"}:
            assert after.read(name) == before.read(name)
        root = xml(after.read(MAIN))
        assert root.find(".//" + M + "f") is not None
        assert root.find(".//" + M + "sSubSup") is not None
        assert any("ZOTERO_ITEM" in node.text for node in root.iter(W + "instrText"))
        assert root.find(".//" + W + "delText").text == "@fig"

    revised = tmp_path / "revised.docx"
    report = apply(
        result,
        {
            "equations": [
                {
                    "bookmark": "rate_equation",
                    "expression": {"nary": ["∫", "0", "t", "r dt"]},
                },
            ]
        },
        revised,
    )
    assert report["equations"][0]["bookmarks"] == ["rate_equation"]
    with ZipFile(revised) as z:
        root = xml(z.read(MAIN))
        assert root.find(".//" + M + "nary") is not None
        assert root.find(".//" + M + "f") is None


def test_missing_reference_stale_cache_and_ambiguous_edit(tmp_path):
    path, out = tmp_path / "source.docx", tmp_path / "unused.docx"
    doc = Document()
    para = doc.add_paragraph("@a @a")
    start = etree.SubElement(
        para._p, W + "bookmarkStart", {W + "name": "label", W + "id": "1"}
    )
    para.add_run("Figure 3")
    etree.SubElement(para._p, W + "bookmarkEnd", {W + "id": start.get(W + "id")})
    _field(para, " REF label \\h ", "Figure 1")
    _field(para, " PAGEREF missing \\h ", "8")
    doc.save(path)
    assert [row["status"] for row in inspect(path)["references"]] == [
        "stale_cache",
        "missing_bookmark",
    ]
    with pytest.raises(ValueError, match="found 2"):
        apply(path, {"references": [{"anchor": "@a", "target": "label"}]}, out)
    assert not out.exists()


def test_bookmarked_picture_and_native_table_style(tmp_path):
    original, output = tmp_path / "source.docx", tmp_path / "styled.docx"
    image = tmp_path / "source.png"
    Image.new("RGB", (100, 50), "blue").save(image)
    doc = Document()
    para = doc.add_paragraph()
    flat = etree.SubElement(
        para._p, W + "bookmarkStart", {W + "name": "kinetics_plot", W + "id": "2"}
    )
    para.add_run().add_picture(str(image))
    etree.SubElement(para._p, W + "bookmarkEnd", {W + "id": flat.get(W + "id")})
    table = doc.add_table(rows=3, cols=2)
    table.rows[0].cells[0].text = "Temperature (°C)"
    table.rows[0].cells[1].text = "Scan (mV/s)"
    table.rows[1].cells[0].text = "5"
    table.rows[1].cells[1].text = "10"
    table.rows[2].cells[0].merge(table.rows[2].cells[1]).text = "Conditions unchanged"
    doc.save(original)
    assert media_part(original, "KINETICS_PLOT") == "word/media/image1.png"
    rules = {
        "tables": [
            {
                "index": 1,
                "headers": ["Temperature (°C)", "Scan (mV/s)"],
                "numeric_columns": [1, 2],
            }
        ]
    }
    apply(original, rules, output)
    assert media_part(output, "kinetics_plot") == "word/media/image1.png"
    with ZipFile(output) as package:
        root = xml(package.read(MAIN))
        table = root.find(".//" + W + "tbl")
        assert table.find(".//" + W + "tblHeader") is not None
        assert len(list(table.iter(W + "gridSpan"))) == 1
        assert [n.get(W + "val") for n in table.iter(W + "jc")] == ["right", "right"]
    styled = Document(output)
    assert styled.tables[0].rows[1].cells[1].text == "10"
    assert styled.tables[0].rows[2].cells[0].text == "Conditions unchanged"


def test_track_decisions_and_visible_comparison(tmp_path):
    from manuscript_objects import compare

    original, revised = tmp_path / "source.docx", tmp_path / "edited.docx"
    doc = Document()
    p = doc.add_paragraph("Temperature ")
    deletion = etree.SubElement(
        p._p, W + "del", {W + "id": "4", W + "author": "Reviewer"}
    )
    etree.SubElement(etree.SubElement(deletion, W + "r"), W + "delText").text = "5 °C"
    insertion = etree.SubElement(
        p._p, W + "ins", {W + "id": "5", W + "author": "Reviewer"}
    )
    etree.SubElement(etree.SubElement(insertion, W + "r"), W + "t").text = "25 °C"
    doc.save(original)
    assert [row["id"] for row in inspect(original)["tracked_revisions"]] == ["4", "5"]
    apply(
        original,
        {
            "revisions": [
                {"id": "4", "kind": "del", "action": "reject"},
                {"id": "5", "kind": "ins", "action": "reject"},
            ]
        },
        revised,
    )
    assert not inspect(revised)["tracked_revisions"]
    assert Document(revised).paragraphs[0].text == "Temperature 5 °C"
    report = compare(original, revised)
    assert report["paragraph_changes"][0]["before"] == ["Temperature 25 °C"]
    assert report["paragraph_changes"][0]["after"] == ["Temperature 5 °C"]


def test_compare_detects_omml_structure_changes_without_bookmarks(tmp_path):
    from manuscript_objects import compare
    from word_math import equation

    original, revised = tmp_path / "equation-a.docx", tmp_path / "equation-b.docx"
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph._p.append(equation({"frac": ["a", "b"]}))
    paragraph._p.append(equation({"sub": ["c", "d"]}))
    doc.save(original)
    with ZipFile(original) as package:
        parts = {name: package.read(name) for name in package.namelist()}
    root = xml(parts[MAIN])
    first = root.find(".//" + M + "oMath")
    first.getparent().replace(first, equation({"sub": ["a", "b"]}))
    parts[MAIN] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    with ZipFile(revised, "w") as package:
        for name, value in parts.items():
            package.writestr(name, value)
    report = compare(original, revised)
    assert len(report["equation_changes"]) == 1
    assert report["equation_changes"][0]["change"] == "structure"
    assert report["equation_changes"][0]["before"]["operators"] == ["f"]
    assert report["equation_changes"][0]["after"]["operators"] == ["sSub"]
