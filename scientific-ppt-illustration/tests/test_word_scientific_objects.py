# SPDX-License-Identifier: MIT
"""Scientific symbols and native Word objects survive full-manuscript editing."""

import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from lxml import etree
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from manuscript_format import apply_styles
from manuscript_lint import lint
from manuscript_objects import MAIN, apply as apply_objects, inspect as inspect_objects
from manuscript_semantics import build_index
from native_scripts import M, W
from office_text import edit_text
from word_layout import apply_layout
from word_math import equation


def _field(paragraph, code, cached):
    for kind, value in (("begin", None), ("instr", code), ("separate", None),
                        ("text", cached), ("end", None)):
        run = paragraph.add_run()
        if kind == "instr":
            node = OxmlElement("w:instrText")
            node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            node.text = value
            run._r.append(node)
        elif kind == "text":
            run.text = value
        else:
            node = OxmlElement("w:fldChar")
            node.set(W + "fldCharType", kind)
            run._r.append(node)


def _mark(paragraph, name, identity, start=True):
    node = OxmlElement("w:bookmarkStart" if start else "w:bookmarkEnd")
    if start:
        node.set(W + "name", name)
    node.set(W + "id", str(identity))
    paragraph._p.append(node)


def _hyperlink(paragraph, doc, url, text):
    rid = doc.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rid)
    link.set(W + "history", "1")
    run = OxmlElement("w:r")
    leaf = OxmlElement("w:t")
    leaf.text = text
    run.append(leaf)
    link.append(run)
    paragraph._p.append(link)


def _raw(body, xml):
    node = etree.fromstring(xml)
    section = body.find(W + "sectPr")
    body.insert(body.index(section), node)


def _note_reference(paragraph, identity="1"):
    node = OxmlElement("w:footnoteReference")
    node.set(W + "id", identity)
    paragraph.add_run()._r.append(node)


def _footnote_part(path):
    with ZipFile(path) as package:
        parts = {name: package.read(name) for name in package.namelist()}
    rels = etree.fromstring(parts["word/_rels/document.xml.rels"])
    rel_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    used = {node.get("Id") for node in rels}
    rid = "rIdFootnote1"
    while rid in used:
        rid += "x"
    etree.SubElement(
        rels, "{" + rel_ns + "}Relationship", Id=rid,
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes",
        Target="footnotes.xml",
    )
    parts["word/_rels/document.xml.rels"] = etree.tostring(
        rels, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    kinds = etree.fromstring(parts["[Content_Types].xml"])
    ct = "http://schemas.openxmlformats.org/package/2006/content-types"
    etree.SubElement(
        kinds, "{" + ct + "}Override", PartName="/word/footnotes.xml",
        ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
    )
    parts["[Content_Types].xml"] = etree.tostring(
        kinds, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    parts["word/footnotes.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
        '<w:continuationSeparator/></w:r></w:p></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:t>Additional SI note on CO'
        '\u2082 control.</w:t></w:r></w:p></w:footnote></w:footnotes>'
    ).encode()
    with ZipFile(path, "w", ZIP_DEFLATED) as package:
        for name, data in parts.items():
            package.writestr(name, data)


def build_document(path):
    """A style-less manuscript with real scientific formatting and native objects."""
    png = BytesIO()
    Image.new("RGB", (600, 240), (230, 240, 250)).save(png, format="PNG")
    doc = Document()
    title = doc.add_paragraph("Catalytic oxidation of methane")
    title.runs[0].font.size = Pt(18)
    title.runs[0].bold = True
    authors = doc.add_paragraph("Alice Smith")
    authors.add_run("1,2").font.superscript = True
    authors.add_run(", Bob Jones")
    authors.add_run("3").font.superscript = True
    authors.add_run(" and Carol Lee")
    authors.add_run("4").font.superscript = True
    doc.add_paragraph("1Department of Chemistry, Example University, Beijing 100000, China")
    doc.add_paragraph("*Corresponding author. E-mail: alice@example.edu")
    doc.add_paragraph("Abstract")
    doc.add_paragraph("We report a durable catalyst.")
    doc.add_paragraph("Keywords—XPS, OER, in situ Raman")
    doc.add_paragraph("1. Introduction").runs[0].bold = True
    body = doc.add_paragraph("NO")
    body.add_run("3").font.subscript = True
    body.add_run("−").font.superscript = True
    body.add_run(" and Cu")
    body.add_run("2+").font.superscript = True
    body.add_run(" at 10 mA cm")
    body.add_run("−2").font.superscript = True
    body.add_run("; turnover 5 μmol h")
    body.add_run("−1").font.superscript = True
    body.add_run(" and 2.3 eV Å")
    body.add_run("−1").font.superscript = True
    body.add_run(". DOI 10.1021/jacs.6b00001, sample S2-1, plot_v2.docx.")
    doc.add_paragraph("1.1. Materials").runs[0].bold = True
    doc.add_paragraph("Cu foil (99.99%) was cleaned.")
    figure = doc.add_paragraph()
    _mark(figure, "fig1_plot", 100)
    figure.add_run().add_picture(BytesIO(png.getvalue()))
    _mark(figure, "fig1_plot", 100, start=False)
    caption = doc.add_paragraph()
    _mark(caption, "fig1_caption", 102)
    caption.add_run("Figure ")
    _field(caption, " SEQ Figure \\* ARABIC ", "1")
    caption.add_run(". Catalytic performance.")
    _mark(caption, "fig1_caption", 102, start=False)
    doc.add_paragraph("Table 1. Summary")
    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Sample", "Current (mA)"
    table.cell(1, 0).text, table.cell(1, 1).text = "A", "10"
    table.cell(2, 0).text, table.cell(2, 1).text = "B", "20"
    doc.add_paragraph("References")
    doc.add_paragraph("1. Smith, A. NO₂ adsorption. J. Catal. 2020, 10, 123.")
    citation = doc.add_paragraph("As shown earlier ")
    _field(citation, " ADDIN ZOTERO_ITEM CSL_CITATION {\"citationID\":\"abc\"} ", "(Smith, 2020)")
    citation.add_run(" and ")
    _field(citation, " ADDIN EN.CITE <EndNote><Cite><Author>Lee</Author></Cite></EndNote> ", "[2]")
    citation.add_run(".")
    reference = doc.add_paragraph("See ")
    _mark(reference, "target_section", 103)
    reference.add_run("Section 2")
    _mark(reference, "target_section", 103, start=False)
    reference.add_run(" and ")
    _field(reference, " REF target_section \\h ", "Section 2")
    reference.add_run(". Page ")
    _field(reference, " PAGEREF target_section \\h ", "4")
    reference.add_run(".")
    display = doc.add_paragraph("j = ")
    display._p.append(equation({"frac": ["I", "A"]}))
    _hyperlink(doc.add_paragraph("Data at "), doc, "https://example.org/Cu\u2082O", "project page")
    tracked = doc.add_paragraph("Catalyst loading")
    deletion = etree.SubElement(tracked._p, W + "del", {W + "id": "200", W + "author": "Reviewer"})
    etree.SubElement(etree.SubElement(deletion, W + "r"), W + "delText").text = " was 1 mg"
    insertion = etree.SubElement(tracked._p, W + "ins", {W + "id": "201", W + "author": "Reviewer"})
    etree.SubElement(etree.SubElement(insertion, W + "r"), W + "t").text = " was 2 mg"
    tracked.add_run(".")
    note = doc.add_paragraph("Additional note")
    _note_reference(note)
    note.add_run(" on the control experiment.")
    commented = doc.add_paragraph("Temperature was kept at ")
    run = commented.add_run("25 °C")
    commented.add_run(" throughout.")
    doc.add_comment(run, text="Confirm the set point.", author="Reviewer")
    doc.add_paragraph("Result of control: 25 °C in CO₂-free electrolyte.")
    _raw(doc.element.body, (
        '<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:sdtPr><w:alias w:val="Locked"/></w:sdtPr><w:sdtContent>'
        '<w:p><w:r><w:t>Locked control NO₂ 25 °C</w:t></w:r></w:p>'
        '</w:sdtContent></w:sdt>'
    ))
    _raw(doc.element.body, (
        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:v="urn:schemas-microsoft-com:vml"><w:r><w:pict>'
        '<v:shape style="width:90pt;height:20pt"><v:textbox><w:txbxContent>'
        '<w:p><w:r><w:t>Figure S1 text box label inside artwork</w:t></w:r></w:p>'
        '</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>'
    ))
    for index, prog in enumerate(("Equation.DSMT4", "Origin50.Application", "ChemDraw.Document.6.0")):
        _raw(doc.element.body, (
            '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:v="urn:schemas-microsoft-com:vml" '
            'xmlns:o="urn:schemas-microsoft-com:office:office"><w:r><w:object>'
            '<v:shape style="width:80pt;height:40pt" id="_x0000_i10' + str(index) + '">'
            '<v:imagedata/></v:shape>'
            '<o:OLEObject Type="Embed" ProgID="' + prog + '" ShapeID="_x0000_i10' + str(index) +
            '" DrawAspect="Content" ObjectID="_' + str(100 + index) + '"/>'
            '</w:object></w:r></w:p>'
        ))
    doc.save(path)
    _footnote_part(path)
    return path


def _snapshot(path, tags):
    with ZipFile(path) as package:
        root = etree.fromstring(package.read(MAIN))
    wanted = {(M if tag == "oMath" else W) + tag for tag in tags}
    return [
        etree.tostring(node, method="c14n", exclusive=True)
        for node in root.iter()
        if node.tag in wanted
    ]


NATIVE_TAGS = (
    "object", "hyperlink", "bookmarkStart", "bookmarkEnd", "commentRangeStart",
    "commentRangeEnd", "commentReference", "ins", "del", "drawing", "txbxContent",
    "sdt", "footnoteReference",
)


def _find(paragraphs, needle):
    return next(text for text in paragraphs if needle in text)


def _document_text(path):
    with ZipFile(path) as package:
        root = etree.fromstring(package.read(MAIN))
    return "".join(node.text or "" for node in root.iter(W + "t"))


def test_messy_manuscript_structure_fields_and_objects(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    original = source.read_bytes()
    index = build_index(source)
    assert source.read_bytes() == original

    roles = [row["role"] for row in index["paragraphs"]]
    assert roles[0:4] == ["title", "author", "affiliation", "corresponding_author"]
    assert roles[4:7] == ["abstract_heading", "abstract", "keywords"]
    assert roles[7] == "heading1" and roles[9] == "heading2"
    assert index["front_matter"]["title"] == ["Catalytic oxidation of methane"]
    assert index["front_matter"]["author"] == ["Alice Smith1,2, Bob Jones3 and Carol Lee4"]
    assert index["front_matter"]["keywords"] == ["XPS, OER, in situ Raman"]
    assert index["front_matter"]["corresponding_author"] == ["E-mail: alice@example.edu"]
    assert index["front_matter"]["affiliation"][0].startswith("1Department of Chemistry")

    text_box = [row for row in index["paragraphs"] if row["role"] == "text_box"]
    assert len(text_box) == 1 and text_box[0]["container"] == "text_box"
    assert "Figure S1" in text_box[0]["text"]
    assert index["summary"]["text_box_paragraph_count"] == 1
    assert "Figure S1" not in "".join(
        row["text"] for row in index["paragraphs"] if row["container"] == "body"
    )

    keywords = [row["keyword"] for row in index["fields"]]
    for expected in ("ADDIN ZOTERO_ITEM", "ADDIN EN.CITE", "SEQ", "REF", "PAGEREF"):
        assert expected in keywords
    assert any(
        "Smith, 2020" in row["value"]
        for row in index["fields"] if row["keyword"].startswith("ADDIN")
    )

    kinds = {row["prog_id"]: row["kind"] for row in index["embedded_objects"]}
    assert kinds == {
        "Equation.DSMT4": "mathtype",
        "Origin50.Application": "origin",
        "ChemDraw.Document.6.0": "chemdraw",
    }
    assert all(row["preview"] and not row["linked"] for row in index["embedded_objects"])
    assert index["hyperlinks"][0]["target"] == "https://example.org/Cu₂O"
    assert index["hyperlinks"][0]["text"] == "project page"
    assert index["ancillary"]["footnote"][0]["text"] == "Additional SI note on CO₂ control."
    assert index["ancillary"]["comment"][0]["text"] == "Confirm the set point."
    assert index["markup_counts"]["txbxContent"] == 1
    assert index["markup_counts"]["object"] == 3
    assert index["summary"]["equation_paragraph_count"] == 1

    report = inspect_objects(source)
    assert [row["prog_id"] for row in report["embedded_objects"]] == [
        "Equation.DSMT4", "Origin50.Application", "ChemDraw.Document.6.0",
    ]
    assert {row["keyword"] for row in report["fields"]} >= {"SEQ", "REF", "ADDIN ZOTERO_ITEM"}
    assert report["hyperlinks"][0]["target"] == "https://example.org/Cu₂O"
    assert report["notes"]["footnotes"][0]["text"] == "Additional SI note on CO₂ control."
    assert report["text_boxes"][0]["text"] == "Figure S1 text box label inside artwork"
    assert [row["kind"] for row in report["objects"]] == ["Figure"]
    assert [row["id"] for row in report["tracked_revisions"]] == ["200", "201"]
    assert report["comments"][0]["selection"] == "25 °C"


def test_lint_ignores_text_box_labels_and_checks_main_text(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    report = lint(source)
    assert report["summary"]["captions"] == 2  # Figure 1 and Table 1
    assert not any(row.get("label") == "S1" for row in report["findings"])
    assert not any(row["code"] == "duplicate_caption_number" for row in report["findings"])


def test_edit_text_preserves_scientific_objects_and_native_scripts(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    output = tmp_path / "edited.docx"
    baseline = {
        tag: _snapshot(source, (tag,)) for tag in NATIVE_TAGS + ("oMath", "instrText")
    }
    rules = {
        "replacements": [
            {"find": "NO₃⁻", "replace": "NO_{2}^{−}", "match": "chemical_formula", "expected": 1},
            {"find": "Cu²⁺", "replace": "Cu^{+}", "match": "chemical_formula", "expected": 1},
            {"find": "mA cm⁻²", "replace": "mA cm^{-2}", "match": "chemical_formula", "expected": 1},
            {"find": "μmol h⁻¹", "replace": "mmol h^{-1}", "match": "chemical_formula", "expected": 1},
            {"find": "eV Å⁻¹", "replace": "eV Å^{-1}", "match": "chemical_formula", "expected": 1},
            {"find": "Cu foil", "replace": "Cu_{2}O foil", "expected": 1},
        ]
    }
    report = edit_text(source, rules, output)
    assert report["replacements"]["NO₃⁻"] == 1
    assert report["replacements"]["eV Å⁻¹"] == 1
    assert report["replacements"]["Cu foil"] == 1
    with ZipFile(source) as before, ZipFile(output) as after:
        root = etree.fromstring(after.read(MAIN))
        old = etree.fromstring(before.read(MAIN))
        for tag in NATIVE_TAGS:
            wanted = {W + tag}
            assert [
                etree.tostring(n, method="c14n", exclusive=True)
                for n in old.iter() if n.tag in wanted
            ] == [
                etree.tostring(n, method="c14n", exclusive=True)
                for n in root.iter() if n.tag in wanted
            ], tag
        assert [etree.tostring(n) for n in old.iter(M + "oMath")] == [
            etree.tostring(n) for n in root.iter(M + "oMath")
        ]
        assert [n.text for n in old.iter(W + "instrText")] == [
            n.text for n in root.iter(W + "instrText")
        ]
        for name in before.namelist():
            if name not in {MAIN, "docProps/core.xml"}:
                assert before.read(name) == after.read(name)

    paragraphs = [paragraph for paragraph in Document(output).paragraphs]
    texts = [paragraph.text for paragraph in paragraphs]
    body = paragraphs[next(i for i, text in enumerate(texts) if "DOI 10.1021/jacs.6b00001" in text)]
    runs = [(run.text, bool(run.font.subscript), bool(run.font.superscript)) for run in body.runs]
    assert ("NO", False, False) in runs
    assert ("2", True, False) in runs and ("−", False, True) in runs
    assert ("+", False, True) in runs
    assert ("-2", False, True) in runs and ("-1", False, True) in runs
    assert not any(text == "3" and sub for text, sub, _ in runs)
    joined = body.text
    assert "NO2− and Cu+ at 10 mA cm-2; turnover 5 mmol h-1 and 2.3 eV Å-1." in joined
    # DOI, sample ID and file name in the same paragraph were not rewritten.
    assert "10.1021/jacs.6b00001" in joined
    assert "S2-1" in joined and "plot_v2.docx" in joined
    # Unicode subscript in a reference item and a locked content control remain.
    assert "1. Smith, A. NO₂ adsorption. J. Catal. 2020, 10, 123." in texts
    assert "Locked control NO₂ 25 °C" in _document_text(output)
    assert "Cu2O foil (99.99%) was cleaned." in texts
    copper = paragraphs[texts.index("Cu2O foil (99.99%) was cleaned.")]
    assert (
        copper.runs[0].text, copper.runs[1].text, bool(copper.runs[1].font.subscript),
    ) == ("Cu", "2", True)
    assert "".join(run.text for run in copper.runs[2:]) == "O foil (99.99%) was cleaned."


def test_ranges_bonds_and_hyphens_are_not_merged(tmp_path):
    source, output = tmp_path / "text.docx", tmp_path / "out.docx"
    doc = Document()
    doc.add_paragraph("C–N bond, C−N hydride, C-N hyphen, range 293–298 K, 293-298 K, sample S2-1.")
    doc.save(source)
    rules = [
        {"find": "C–N", "replace": "C=N", "expected": 1},
        {"find": "C−N", "replace": "C≡N", "expected": 1},
        {"find": "293–298 K", "replace": "298–303 K", "expected": 1},
    ]
    result = edit_text(source, rules, output)
    assert result["replacements"] == {"C–N": 1, "C−N": 1, "293–298 K": 1}
    assert Document(output).paragraphs[0].text == (
        "C=N bond, C≡N hydride, C-N hyphen, range 298–303 K, 293-298 K, sample S2-1."
    )


def test_tracked_edits_and_normalize_scripts_keep_native_objects(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    tracked = tmp_path / "tracked.docx"
    baseline = {
        tag: _snapshot(source, (tag,)) for tag in NATIVE_TAGS + ("oMath", "instrText")
    }
    edits = {
        "tracked_edits": [
            {"anchor": "Cu foil", "replace": "Cu_{2}O film"},
            {"anchor": "cleaned", "after": " at 25 °C"},
            {"anchor": "durable", "replace": "stable"},
        ]
    }
    report = apply_objects(source, edits, tracked)
    ids = [item["id"] for row in report["tracked_edits"] for item in row["revisions"]]
    assert len(ids) == len(set(ids)) == 5
    assert all(int(value) > 201 for value in ids)
    for tag in NATIVE_TAGS + ("oMath", "instrText", "delText"):
        current = _snapshot(tracked, (tag,))
        if tag == "delText":
            assert b"Cu foil" in b"".join(current) and b"durable" in b"".join(current)
            continue
        if tag in {"ins", "del"}:
            # New revisions were inserted next to the pre-existing ones.
            assert [item for item in current if item in baseline[tag]] == baseline[tag], tag
            assert len(current) > len(baseline[tag])
            continue
        assert current == baseline[tag] or tag in {"bookmarkStart", "bookmarkEnd"}, tag
    simple = inspect_objects(tracked)
    assert len(simple["comments"]) == 1 and simple["comments"][0]["selection"] == "25 °C"
    assert len(simple["notes"]["footnotes"]) == 1
    assert [row["prog_id"] for row in simple["embedded_objects"]] == [
        "Equation.DSMT4", "Origin50.Application", "ChemDraw.Document.6.0",
    ]

    decisions = [
        dict(item, action="accept") for row in report["tracked_edits"] for item in row["revisions"]
    ]
    accepted = tmp_path / "accepted.docx"
    apply_objects(tracked, {"revisions": decisions}, accepted)
    paragraphs = [p.text for p in Document(accepted).paragraphs]
    assert "Cu2O film (99.99%) was cleaned at 25 °C." in paragraphs
    assert "We report a stable catalyst." in paragraphs
    for tag in NATIVE_TAGS + ("oMath", "instrText"):
        current = _snapshot(accepted, (tag,))
        if tag in {"bookmarkStart", "bookmarkEnd"}:
            continue
        assert current == baseline[tag], tag

    normalized = tmp_path / "normalized.docx"
    result = apply_objects(source, {"normalize_scripts": True}, normalized)
    assert result["native_scripts"]["converted_runs"] >= 1
    texts = [p.text for p in Document(normalized).paragraphs]
    assert "1. Smith, A. NO₂ adsorption. J. Catal. 2020, 10, 123." in texts
    assert "Locked control NO₂ 25 °C" in _document_text(normalized)
    assert "Result of control: 25 °C in CO2-free electrolyte." in texts
    for tag in NATIVE_TAGS + ("oMath", "instrText"):
        current = _snapshot(normalized, (tag,))
        if tag in {"bookmarkStart", "bookmarkEnd"}:
            continue
        assert current == baseline[tag], tag


def test_tracked_edits_refuse_fields_hyperlinks_controls_and_field_sequences(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    out = tmp_path / "never.docx"
    for anchor in ("Smith, 2020", "project page", "Locked control", "Figure 1"):
        with pytest.raises(ValueError):
            apply_objects(source, {"tracked_edits": [{"anchor": anchor, "replace": "X"}]}, out)
        assert not out.exists()


def test_manuscript_formatter_adds_outline_flags_and_is_idempotent(tmp_path):
    source = build_document(tmp_path / "messy.docx")
    spec = {
        "extends": "sci_manuscript",
        "roles": {
            "body": {"size_pt": 11},
            "heading1": {"bold": True, "size_pt": 14, "keep_with_next": True},
            "heading2": {"bold": True, "italic": True, "size_pt": 12, "keep_with_next": True},
            "Table": {"size_pt": 10, "keep_with_next": True, "keep_together": True},
        },
    }
    before = {tag: _snapshot(source, (tag,)) for tag in NATIVE_TAGS + ("oMath", "instrText")}
    first = tmp_path / "styled.docx"
    report = apply_styles(source, spec, first)
    assert report["reversal_verified"] and report["revisions"] > 0
    # A caption carrying a native SEQ field is preserved and paragraph-level
    # formatting is listed as deferred rather than applied over the field.
    assert "field" in report["protected"].values()
    assert any(entry.get("deferred") for entry in report["applied"])
    index = build_index(first)
    for tag in NATIVE_TAGS + ("oMath", "instrText"):
        assert _snapshot(first, (tag,)) == before[tag], tag
    with ZipFile(first) as package:
        root = etree.fromstring(package.read("word/styles.xml"))
    style_map = {s.get(W + "styleId"): s for s in root.findall(W + "style")}
    heading1 = next(s for sid, s in style_map.items() if sid.startswith("SPI") and "heading1" in sid)
    heading2 = next(s for sid, s in style_map.items() if sid.startswith("SPI") and "heading2" in sid)
    assert heading1.find(W + "pPr/" + W + "outlineLvl").get(W + "val") == "0"
    assert heading2.find(W + "pPr/" + W + "outlineLvl").get(W + "val") == "1"
    table_style = next(s for sid, s in style_map.items() if sid.startswith("SPI") and "Table" in sid)
    assert table_style.find(W + "pPr/" + W + "keepNext") is not None
    assert table_style.find(W + "pPr/" + W + "keepLines") is not None
    rows = {row["paragraph"]: row for row in index["paragraphs"]}
    assert rows[8]["role"] == "heading1" and rows[10]["role"] == "heading2"
    assert rows[8]["style_name"].startswith("SPI heading1")
    assert rows[10]["style_name"].startswith("SPI heading2")
    assert rows[14]["role"] == "Table" and rows[14]["style_name"].startswith("SPI Table")
    assert rows[13]["role"] == "Figure" and rows[13]["style_name"] is None  # SEQ field protected

    second = tmp_path / "again.docx"
    again = apply_styles(first, spec, second)
    assert again["revisions"] == 0 and again["unchanged"] and not again["applied"]
    with ZipFile(first) as a, ZipFile(second) as b:
        assert a.read("word/document.xml") == b.read("word/document.xml")
        assert a.read("word/styles.xml") == b.read("word/styles.xml")

    bad = tmp_path / "bad.docx"
    with pytest.raises(ValueError, match="boolean"):
        apply_styles(source, {"roles": {"Figure": {"keep_with_next": "yes"}}}, bad)
    assert not bad.exists()


def test_layout_fits_and_centres_only_inline_body_figures(tmp_path):
    png = BytesIO()
    Image.new("RGB", (1200, 400), (240, 240, 240)).save(png, format="PNG")
    doc = Document()
    huge = doc.add_paragraph()
    _mark(huge, "fig1_plot", 100)
    huge.add_run().add_picture(BytesIO(png.getvalue()), width=Mm(260))
    _mark(huge, "fig1_plot", 100, start=False)
    doc.add_paragraph("Figure 1. Huge plot.")
    doc.add_paragraph("Table 1. Inline table")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "A"
    table.cell(0, 1).text = "B"
    table.cell(1, 0).paragraphs[0].add_run().add_picture(BytesIO(png.getvalue()), width=Mm(260))
    doc.add_paragraph("Small text paragraph")
    source = tmp_path / "layout.docx"
    doc.save(source)
    raw = source.read_bytes()
    rules = {
        "figures": {"fit": True, "align": "center"},
        "pagination": {"keep_captions": True},
    }
    result, log = apply_layout(raw, rules)
    assert log["figures"]["aligned"] == [
        {"paragraph": 1, "alignment": "center", "previous": None}
    ]
    resized = log["figures"]["resized"]
    assert len(resized) == 1 and resized[0]["paragraph"] == 1
    from_emu, to_emu = resized[0]["from_emu"], resized[0]["to_emu"]
    assert to_emu[0] < from_emu[0]
    assert abs(to_emu[0] / to_emu[1] - from_emu[0] / from_emu[1]) < 0.01
    assert result != raw
    loaded = Document(BytesIO(result))
    assert round(loaded.inline_shapes[0].width.mm, 1) == round(to_emu[0] / 36000, 1)
    assert round(loaded.inline_shapes[0].height.mm, 1) == round(to_emu[1] / 36000, 1)
    assert loaded.paragraphs[0].alignment is not None
    # A picture inside a table cell is not a body-level figure.
    assert round(loaded.inline_shapes[1].width.mm) == 260
    with ZipFile(source) as old, ZipFile(BytesIO(result)) as new:
        for name in old.namelist():
            if name != "word/document.xml":
                assert old.read(name) == new.read(name)
        before_root = etree.fromstring(old.read("word/document.xml"))
        after_root = etree.fromstring(new.read("word/document.xml"))
    assert [n.get(W + "name") for n in after_root.iter(W + "bookmarkStart")] == ["fig1_plot"]
    assert [etree.tostring(n) for n in before_root.iter(W + "bookmarkStart")] == [
        etree.tostring(n) for n in after_root.iter(W + "bookmarkStart")
    ]
    second, report = apply_layout(result, rules)
    assert report["figures"]["resized"] == [] and report["figures"]["aligned"] == []
    assert report["pagination"] == []
    assert second == result
    with pytest.raises(ValueError, match="ratio|Invalid|Figure"):
        apply_layout(raw, {"figures": {"fit": True, "max_width_ratio": 2}})
    with pytest.raises(ValueError, match="alignment|Invalid"):
        apply_layout(raw, {"figures": {"align": "middle"}})
