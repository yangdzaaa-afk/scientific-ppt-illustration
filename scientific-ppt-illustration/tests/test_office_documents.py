import sys
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from office_documents import _excel_updates, _excel_value_equal, _word_replacements
from office_text import edit_text
from native_scripts import A, W
from office_output import xml


def test_word_edit_schema_is_small_and_deterministic():
    assert _word_replacements([{"find": "CH₂", "replace": "CH3"}]) == [
        {"find": "CH₂", "replace": "CH3"}
    ]
    with pytest.raises(ValueError):
        _word_replacements([{"find": ""}])
    with pytest.raises(ValueError):
        _word_replacements([{"find": "x", "replace": 1}])


def test_excel_edit_schema_rejects_ambiguous_or_invalid_updates():
    assert _excel_updates(
        [
            {"sheet": "Data", "cell": "b2", "value": 3.0},
            {"sheet": "Data", "cell": "C3", "formula": "=A1+B1"},
        ]
    ) == [
        {"sheet": "Data", "cell": "B2", "value": 3.0},
        {"sheet": "Data", "cell": "C3", "formula": "=A1+B1"},
    ]
    for row in (
        {"sheet": "Data", "cell": "A0", "value": 1},
        {"sheet": "Data", "cell": "A1", "value": 1, "formula": "=1"},
        {"sheet": "Data", "cell": "A1"},
    ):
        with pytest.raises(ValueError):
            _excel_updates([row])


def test_excel_numeric_verification_tolerates_com_rounding():
    assert _excel_value_equal(1.00000000001, 1.0)
    assert not _excel_value_equal(1.01, 1.0)


def test_docx_cross_run_matching_and_private_image_update(tmp_path):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from PIL import Image

    original = tmp_path / "report.docx"
    output = tmp_path / "revision.docx"
    picture = tmp_path / "plot.png"
    new = tmp_path / "updated.png"
    Image.new("RGB", (40, 20), "white").save(picture)
    Image.new("RGB", (80, 40), "gray").save(new)
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run("prefix Ox").bold = True
    paragraph.add_run("ide")
    paragraph.add_run(" standard / Oxide").italic = True
    paragraph.add_run(" / ")
    paragraph.add_run("Ox")
    paragraph.add_run().add_tab()
    paragraph.add_run("ide")
    doc.add_picture(str(picture))
    doc.sections[0].header.paragraphs[0].text = "Oxide"
    field = doc.add_paragraph()
    for kind in ("begin", "separate", "end"):
        if kind == "end":
            field.add_run("Oxide")
        char = OxmlElement("w:fldChar")
        char.set(qn("w:fldCharType"), kind)
        field.add_run()._r.append(char)
    doc.save(original)
    before = original.read_bytes()
    media = "word/media/image1.png"
    request = {
        "replacements": [
            {"find": "Oxide standard", "replace": "X_{2}^{+}", "expected": 1},
            {"find": "Oxide", "replace": "Y", "expected": 2},
            {"find": "Y", "replace": "Z", "expected": 0},
        ],
        "images": [
            {
                "part": media,
                "source": new.name,
                "expected_sha256": sha256(picture.read_bytes()).hexdigest(),
            }
        ],
    }
    assert edit_text(original, request)["images"] == [media]
    report = edit_text(original, request, output)
    assert set(report["changed_parts"]) == {
        "word/document.xml",
        "word/header1.xml",
        media,
    }
    assert original.read_bytes() == before
    with ZipFile(original) as old, ZipFile(output) as result:
        tree = xml(result.read("word/document.xml"))
        runs = list(next(tree.iter(W + "p")).iter(W + "r"))
        assert [run.findtext(W + "t") for run in runs] == [
            "prefix ",
            "X",
            "2",
            "+",
            " / ",
            "Y",
            " / ",
            "Ox",
            None,
            "ide",
        ]
        assert [
            r.find(W + "rPr/" + W + "vertAlign").get(W + "val") for r in runs[2:4]
        ] == ["subscript", "superscript"]
        assert runs[2].find(W + "rPr/" + W + "b") is not None
        assert runs[4].find(W + "rPr/" + W + "i") is not None
        assert list(tree.iter(W + "t"))[-1].text == "Oxide"
        assert result.read(media) == new.read_bytes()
        assert all(
            old.read(n) == result.read(n)
            for n in old.namelist()
            if n not in {*report["changed_parts"], "docProps/core.xml"}
        )
    with pytest.raises(ValueError, match="expected 99 matches"):
        edit_text(
            original,
            [{"find": "Oxide", "replace": "Y", "expected": 99}],
            tmp_path / "wrong.docx",
        )
    assert not (tmp_path / "wrong.docx").exists()
    with pytest.raises(ValueError, match="fingerprint changed"):
        edit_text(output, {"images": request["images"]})
    doc.add_picture(str(picture))
    shared = tmp_path / "shared.docx"
    doc.save(shared)
    with pytest.raises(ValueError, match="found 2"):
        edit_text(shared, {"images": request["images"]})


def test_pptx_note_and_slide_replacements_preserve_other_parts(tmp_path):
    from pptx import Presentation
    from pptx.util import Mm

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(Mm(0), Mm(0), Mm(40), Mm(20)).text = "Ion O₂"
    notes = slide.notes_slide.notes_text_frame
    notes.text = "Ion O2"
    extra = notes.add_paragraph().add_run()
    extra.text = (
        "Generated by Python"  # A local edit must leave unrelated notes intact.
    )
    source, output = tmp_path / "source.pptx", tmp_path / "edited.pptx"
    prs.save(source)
    result = edit_text(
        source, [{"find": "O₂", "replace": "N_{2}", "expected": 2}], output
    )
    assert result["replacements"] == {"O₂": 2}
    with ZipFile(output) as deck:
        for part in result["changed_parts"]:
            runs = list(xml(deck.read(part)).iter(A + "r"))
            run = next(r for r in runs if r.findtext(A + "t") == "2")
            assert run.find(A + "rPr").get("baseline") == "-25000"
        assert b"Generated by Python" in deck.read("ppt/notesSlides/notesSlide1.xml")


def test_chemical_formula_distinguishes_charge_radicals_and_chinese_prose(tmp_path):
    from docx import Document

    doc = Document()
    paragraph = doc.add_paragraph("O₂ CO₂ NO₂ O₂⁻ O2- O₂⁺ O₂· O₂自由基 [O₂]− (O₂)₂ O")
    paragraph.add_run("2").font.subscript = True
    paragraph.add_run("−").font.superscript = True
    source, output = tmp_path / "source.docx", tmp_path / "edited.docx"
    doc.save(source)
    rules = [
        {"find": "O₂", "replace": "O_{3}", "match": "chemical_formula", "expected": 2},
        {"find": "O_{2}^{−}", "replace": "O_{3}^{−}", "match": "chemical_formula", "expected": 3},
    ]
    edit_text(source, rules, output)
    assert Document(output).paragraphs[0].text == (
        "O3 CO₂ NO₂ O3− O3− O₂⁺ O₂· O3自由基 [O₂]− (O₂)₂ O3−"
    )


def test_whole_word_is_generic_and_can_mix_with_substring_rules(tmp_path):
    from docx import Document

    source, output = tmp_path / "source.docx", tmp_path / "edited.docx"
    doc = Document()
    paragraph = doc.add_paragraph("x")
    paragraph.add_run("y, xyz zxyz _xy xy2; αxy (xy). O₂ CO₂ NO₂; waterline")
    doc.save(source)
    rules = [
        {"find": "xy", "replace": "111", "match": "whole_word", "expected": 2},
        {"find": "O₂", "replace": "X", "match": "whole_word", "expected": 1},
        {"find": "water", "replace": "base", "match": "substring", "expected": 1},
    ]
    assert edit_text(source, rules)["replacements"] == {"xy": 2, "O₂": 1, "water": 1}
    edit_text(source, rules, output)
    assert (
        Document(output).paragraphs[0].text
        == "111, xyz zxyz _xy xy2; αxy (111). X CO₂ NO₂; baseline"
    )
    assert edit_text(source, [{"find": "xy", "replace": "111"}])["replacements"] == {
        "xy": 7
    }


def test_tracked_format_revision_keeps_text_editable(tmp_path):
    """A journal typography pass writes w:rPrChange; wording must stay editable."""
    from docx import Document
    from docx.shared import Pt

    from manuscript_format import apply_styles
    from panel_mentions import update

    source, styled = tmp_path / "source.docx", tmp_path / "styled.docx"
    doc = Document()
    p = doc.add_paragraph("See ")
    run = p.add_run("more")
    run.font.name = "Calibri"
    run.font.size = Pt(10)
    doc.save(source)
    report = apply_styles(source, None, styled, profile="jacs_article")
    assert report["revisions"] > 0
    with ZipFile(styled) as archive:
        root = xml(archive.read("word/document.xml"))
        assert list(root.iter(W + "rPrChange")), "expected a tracked format change"

    # Text replacement still finds the run after the style pass.
    result = edit_text(styled, [{"find": "more", "replace": "MORE"}])
    assert result["replacements"] == {"more": 1}
    edited = tmp_path / "edited.docx"
    edit_text(styled, [{"find": "more", "replace": "MORE"}], edited)
    assert Document(edited).paragraphs[0].text == "See MORE"
    with ZipFile(edited) as archive:
        root = xml(archive.read("word/document.xml"))
        changed = [n for n in root.iter(W + "r") if n.findtext(W + "t") == "MORE"][0]
        # The tracked format history survives text editing.
        assert changed.find(W + "rPr/" + W + "rPrChange") is not None

    # Panel-mention updates also see the styled text.
    mention = tmp_path / "mention.docx"
    doc = Document()
    paragraph = doc.add_paragraph("Figure 1. (a) Warm O")
    sub = paragraph.add_run("2")
    sub.font.subscript = True
    paragraph.add_run(". (b) Cold O2.")
    doc.save(mention)
    styled_mention = tmp_path / "styled-mention.docx"
    apply_styles(mention, None, styled_mention, profile="jacs_article")
    rule = {"mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."}}
    outcome = update(styled_mention, tmp_path / "out.docx", rule,
                     {"Cold": "b", "Warm": "a"}, {"Cold": "b", "Warm": "a"}, ["Cold", "Warm"])
    assert not outcome["review"], outcome["review"]


def test_tracked_format_revision_keeps_text_editable(tmp_path):
    """A journal typography pass writes w:rPrChange; wording must stay editable."""
    from docx import Document
    from docx.shared import Pt

    from manuscript_format import apply_styles
    from panel_mentions import update

    source, styled = tmp_path / "source.docx", tmp_path / "styled.docx"
    doc = Document()
    p = doc.add_paragraph("See ")
    run = p.add_run("more")
    run.font.name = "Calibri"
    run.font.size = Pt(10)
    doc.save(source)
    report = apply_styles(source, None, styled, profile="jacs_article")
    assert report["revisions"] > 0
    with ZipFile(styled) as archive:
        root = xml(archive.read("word/document.xml"))
        assert list(root.iter(W + "rPrChange")), "expected a tracked format change"

    # Text replacement still finds the run after the style pass.
    result = edit_text(styled, [{"find": "more", "replace": "MORE"}])
    assert result["replacements"] == {"more": 1}
    edited = tmp_path / "edited.docx"
    edit_text(styled, [{"find": "more", "replace": "MORE"}], edited)
    assert Document(edited).paragraphs[0].text == "See MORE"
    with ZipFile(edited) as archive:
        root = xml(archive.read("word/document.xml"))
        changed = [n for n in root.iter(W + "r") if n.findtext(W + "t") == "MORE"][0]
        # The tracked format history survives text editing.
        assert changed.find(W + "rPr/" + W + "rPrChange") is not None

    # Panel-mention updates also see the styled text.
    mention = tmp_path / "mention.docx"
    doc = Document()
    paragraph = doc.add_paragraph("Figure 1. (a) Warm O")
    sub = paragraph.add_run("2")
    sub.font.subscript = True
    paragraph.add_run(". (b) Cold O2.")
    doc.save(mention)
    styled_mention = tmp_path / "styled-mention.docx"
    apply_styles(mention, None, styled_mention, profile="jacs_article")
    rule = {"mentions": {"Cold": "({mark}) Cold O2.", "Warm": "({mark}) Warm O2."}}
    outcome = update(styled_mention, tmp_path / "out.docx", rule,
                     {"Cold": "b", "Warm": "a"}, {"Cold": "b", "Warm": "a"}, ["Cold", "Warm"])
    assert not outcome["review"], outcome["review"]
