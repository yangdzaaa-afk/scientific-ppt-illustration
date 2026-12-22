# SPDX-License-Identifier: MIT
"""Word revision tools preserve unselected scientific content."""

import json
from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from lxml import etree
from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import manuscript_objects as mo
from native_scripts import W, M


def source_doc(p, extra=None):
    doc = Document()
    doc.add_paragraph("[[eq]]")
    tab = doc.add_table(rows=4, cols=3)
    tab.cell(0, 0).text = "Run"
    tab.cell(0, 1).text = "Conditions"
    tab.cell(1, 1).text = "T (K)"
    tab.cell(1, 2).text = "Time (s)"
    tab.cell(2, 0).text = "A"
    tab.cell(2, 1).text = "298"
    tab.cell(2, 2).text = "3600"
    if extra:
        extra(tab)
    doc.save(p)


def table_request():
    return {
        "tables": [
            {
                "index": 1,
                "headers": ["Run", "Conditions", ""],
                "header_rows": 2,
                "merges": [[1, 1, 2, 1], [1, 2, 1, 3]],
                "keep_rows": True,
                "numeric_columns": [2, 3],
            }
        ]
    }


def test_merge_multiline_and_edit(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    source_doc(src)
    original = src.read_bytes()
    req = table_request()
    req["equations"] = [
        {
            "anchor": "[[eq]]",
            "id": "rate",
            "display": "center",
            "expression": {
                "aligned": [
                    ["j=", {"frac": ["I", "A"]}],
                    ["Q=", {"nary": ["∫", "0", "t", "I(t)dt"]}],
                ]
            },
        }
    ]
    report = mo.apply(src, req, out)
    assert original == src.read_bytes()
    assert report["equations"][0]["bookmarks"] == ["rate"]
    table = Document(out).tables[0]
    assert table.cell(1, 0).text == "Run"
    assert table.cell(0, 2).text == "Conditions"
    assert table.cell(2, 2).text == "3600"
    assert table.cell(0, 1).width == table.cell(2, 1).width + table.cell(2, 2).width
    with ZipFile(out) as archive:
        root = etree.fromstring(archive.read(mo.MAIN))
        assert len(list(root.iter(W + "tblHeader"))) == 2
        assert len(list(root.iter(W + "cantSplit"))) == 4
        assert (
            root.find(".//" + M + "oMathPara/" + M + "oMathParaPr/" + M + "jc").get(
                M + "val"
            )
            == "center"
        )
        assert (
            root.find(".//" + M + "oMathPara/" + M + "oMath/" + M + "eqArr") is not None
        )
    final = tmp_path / "final.docx"
    mo.apply(
        out,
        {"equations": [{"bookmark": "rate", "expression": {"frac": ["Q", "t"]}}]},
        final,
    )
    with ZipFile(final) as archive:
        assert (
            etree.fromstring(archive.read(mo.MAIN)).find(
                ".//" + M + "oMathPara/" + M + "oMath/" + M + "f"
            )
            is not None
        )


def test_tensor_and_explicit_reaction_omml(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    source_doc(src)
    request = {
        "equations": [
            {
                "anchor": "[[eq]]",
                "id": "tensor",
                "expression": {
                    "tensor": {
                        "base": "T",
                        "left_sub": "i",
                        "left_sup": "j",
                        "right_sub": "k",
                        "right_sup": "l",
                    }
                },
            }
        ]
    }
    mo.apply(src, request, out)
    with ZipFile(out) as archive:
        root = etree.fromstring(archive.read(mo.MAIN))
        assert root.find(".//" + M + "sPre") is not None
        assert root.find(".//" + M + "sSubSup") is not None
    final = tmp_path / "reaction.docx"
    mo.apply(out, {"equations": [{"bookmark": "tensor", "expression": {
        "reaction": {"reactants": {"chem": "CO_{2}"},
                      "conditions": "2e−, H+", "products": {"chem": "CH_{4}"}}
    }}]}, final)
    with ZipFile(final) as archive:
        text = "".join(etree.fromstring(archive.read(mo.MAIN)).itertext())
        assert "CO" in text and "CH" in text and "2e" in text


@pytest.mark.parametrize(
    "ranges",
    [
        [[3, 1, 3, 2]],
        [[1, 1, 3, 1]],
        [[1, 1, 1, 1]],
        [[0, 1, 1, 2]],
        [[1, 2, 1, 3], [1, 2, 1, 3]],
        [[1, 2, 1, 4]],
        [[True, 2, 1, 3]],
    ],
)
def test_invalid_merge(tmp_path, ranges):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    source_doc(src)
    req = table_request()
    req["tables"][0]["merges"] = ranges
    with pytest.raises(ValueError):
        mo.apply(src, req, out)
    assert not out.exists()


def test_reject_bookmark_and_inline(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    source_doc(
        src,
        lambda tab: etree.SubElement(
            tab.cell(0, 2).paragraphs[0]._p,
            W + "bookmarkStart",
            {W + "id": "3", W + "name": "Keep"},
        ),
    )
    with pytest.raises(ValueError, match="upper-left"):
        mo.apply(src, table_request(), out)
    with pytest.raises(ValueError, match="dedicated"):
        mo.apply(
            src,
            {"equations": [{"anchor": "eq", "display": "left", "expression": "x"}]},
            out,
        )
    assert not out.exists()


def test_responses_and_compare_cli(tmp_path, monkeypatch, capsys):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    doc = Document()
    run = doc.add_paragraph().add_run("Q")
    doc.add_comment(run, text="State the definition.", author="Reviewer")
    doc.add_paragraph("[[eq]]")
    image = tmp_path / "sample.png"
    Image.new("RGB", (16, 16), "red").save(image)
    doc.add_picture(str(image))
    doc.save(src)
    mo.apply(
        src,
        {"equations": [{"anchor": "[[eq]]", "expression": "Q=It", "id": "charge"}]},
        out,
    )
    replies = [
        {"comment": "0", "bookmark": "charge", "reply": "Added."},
        {"comment": "1", "bookmark": "missing", "reply": "Pending."},
    ]
    records = mo.responses(src, out, replies)
    assert records["unlinked_comments"] == []
    link = records["responses"][0]
    assert link["status"] == "linked" and link["original"]["selection"] == "Q"
    assert link["revised_selection"] == "Q=It" and link["paragraph"] == 2
    assert records["responses"][1]["status"] == "missing_or_ambiguous_comment"
    replies[0]["bookmark"] = "missing"
    assert len(mo.responses(src, out, replies)["unlinked_comments"]) == 1
    revised = tmp_path / "r.docx"
    Document().save(revised)
    monkeypatch.setattr(sys, "argv", ["script", "compare", str(src), str(revised)])
    mo.main()
    assert json.loads(capsys.readouterr().out)["media_part_changes"][0]["after"] is None
    monkeypatch.setattr(
        mo, "refresh", lambda source, output: {"ok": source == src and output == out}
    )
    monkeypatch.setattr(sys, "argv", ["script", "refresh", str(src), str(out)])
    mo.main()
    assert json.loads(capsys.readouterr().out) == {"ok": True}


def test_compare_reports_tables_equations_references_and_revision_layers(tmp_path):
    source = tmp_path / "source.docx"
    revised = tmp_path / "revised.docx"
    source_doc(source)
    document = Document(source)
    document.add_paragraph("[[figure]]")
    document.add_paragraph("[[see]]")
    document.save(source)
    modified = tmp_path / "modified.docx"
    document = Document(source)
    document.tables[0].cell(2, 2).text = "7200"
    document.save(modified)
    mo.apply(
        modified,
        {
            "objects": [{"anchor": "[[figure]]", "kind": "Figure", "id": "figure"}],
            "references": [{"anchor": "[[see]]", "target": "figure"}],
            "equations": [{"anchor": "[[eq]]", "id": "rate", "expression": {"frac": ["I", "A"]}}],
        },
        revised,
    )
    report = mo.compare(source, revised)
    assert report["table_changes"]
    assert report["equation_changes"]
    assert report["bookmark_changes"]
    assert report["numbered_object_changes"]
    assert "reference_changes" in report
    assert "tracked_revision_changes" in report


def test_compare_detects_omml_structure_change_with_same_visible_text(tmp_path):
    source = tmp_path / "source.docx"
    first = tmp_path / "first.docx"
    revised = tmp_path / "revised.docx"
    source_doc(source)
    mo.apply(source, {"equations": [{"anchor": "[[eq]]", "id": "formula",
                                      "expression": {"frac": ["a", "b"]}}]}, first)
    mo.apply(first, {"equations": [{"bookmark": "formula", "expression": {"sub": ["a", "b"]}}]}, revised)
    report = mo.compare(first, revised)
    assert report["equation_changes"]
    assert report["equation_changes"][0]["before"]["structure_sha256"] != report["equation_changes"][0]["after"]["structure_sha256"]


def test_compare_retains_both_math_nodes_and_follows_a_moved_bookmark(tmp_path):
    before, after = tmp_path / "before.docx", tmp_path / "after.docx"
    document = Document()
    paragraph = document.add_paragraph()
    paragraph._p.append(mo.equation({"frac":["a","b"]}))
    paragraph._p.append(mo.equation({"sup":["x","2"]}))
    stable = document.add_paragraph()
    etree.SubElement(stable._p,W+"bookmarkStart",{W+"name":"stable",W+"id":"60"})
    stable._p.append(mo.equation({"frac":["m","n"]}))
    etree.SubElement(stable._p,W+"bookmarkEnd",{W+"id":"60"})
    document.save(before)
    math = paragraph._p.findall(M+"oMath")
    paragraph._p.replace(math[0],mo.equation({"sub":["a","b"]}))
    stable.insert_paragraph_before("New heading")
    document.save(after)
    changes = mo.compare(before,after)["equation_changes"]
    assert [row["change"] for row in changes] == ["position","structure"]
    assert changes[0]["key"] == ("bookmark","stable")
    assert changes[1]["before"]["ordinal"] == 1
    assert changes[1]["after"]["operators"] == ["sSub"]


def test_template_style_reuse(tmp_path):
    src, out = tmp_path / "s.docx", tmp_path / "o.docx"
    source_doc(src)
    styles = mo.paragraph_styles(src)["styles"]
    assert "Caption" in {row["id"] for row in styles}
    row = {
        "kind": "Equation",
        "id": "rate",
        "anchor": "[[eq]]",
        "paragraph_style": "Missing",
    }
    with pytest.raises(ValueError, match="unique paragraph style"):
        mo.apply(src, {"objects": [row]}, out)
    row["paragraph_style"] = "Caption"
    mo.apply(src, {"objects": [row]}, out)
    assert Document(out).paragraphs[0].style.name == "Caption"
    assert (
        next(
            row for row in mo.paragraph_styles(out)["styles"] if row["id"] == "Caption"
        )["explicit_paragraph_count"]
        == 1
    )
