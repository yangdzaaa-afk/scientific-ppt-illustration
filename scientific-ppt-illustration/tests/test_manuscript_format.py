# SPDX-License-Identifier: MIT
import json
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.shared import Pt
from lxml import etree
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from manuscript_format import apply_styles
from manuscript_lint import lint
from manuscript_semantics import W, build_index
from scientific_ppt import run_request
from task_router import route


def execute(text, paths, dest=None):
    state = run_request(text, sources=paths, destination=dest)
    assert state["status"] == "succeeded", state.get("errors")
    return state["artifacts"]["result_1"]["metadata"]["report"]


def test_front_matter_and_scientific_body(tmp_path):
    doc = Document()
    lines = [
        ("Alice Smith, Bob Jones", "author"), ("Abstract: A new catalyst.", "abstract"),
        ("Keywords: XRD, Ag", "keywords"), ("1. Experimental", "heading1"),
        ("1. Add solvent.", "body"),
        ("2 mL of electrolyte was added.", "body"), ("1H NMR confirmed the product.", "body"),
        ("Figure 2 | Catalytic performance.", "Figure"), ("References", "references_heading"),
        ("1. Smith, A. Journal 2020.", "reference_item"), ("[2] Jones et al.", "reference_item"),
    ]
    for text, _ in lines:
        doc.add_paragraph(text)
    path = tmp_path / "article.docx"
    doc.save(path)
    report = execute("识别全文结构并提取摘要关键词", path)
    assert [row["role"] for row in report["paragraphs"]] == [role for _, role in lines]
    assert report["front_matter"]["abstract"] == ["A new catalyst."]
    assert report["front_matter"]["keywords"] == ["XRD, Ag"]


def test_generated_styles_preserve_heading_roles(tmp_path):
    src, spec, out = (tmp_path / k for k in ("a.docx", "rules.json", "b.docx"))
    doc = Document()
    doc.add_heading("Results", level=2)
    doc.save(src)
    spec.write_text('{"extends":"sci_manuscript"}')
    apply_styles(src, spec, out)
    assert build_index(out)["paragraphs"][0]["role"] == "heading2"


def test_inherited_and_overridden_formats(tmp_path):
    doc = Document()
    base = doc.styles["Normal"]
    base.font.name, base.font.size, base.font.bold = "Arial", Pt(13), True
    base.paragraph_format.space_after = Pt(3)
    child = doc.styles.add_style("Child", WD_STYLE_TYPE.PARAGRAPH)
    child.base_style = base
    sub = doc.styles.add_style("Sub", WD_STYLE_TYPE.PARAGRAPH)
    sub.base_style = child
    doc.add_paragraph("Inherited", style=sub)
    p = doc.add_paragraph("Direct", style=sub)
    p.runs[0].bold = False
    char = doc.styles.add_style("Custom Char", WD_STYLE_TYPE.CHARACTER)
    char.font.size = Pt(15)
    p.runs[0].style = char
    path = tmp_path / "original.docx"
    doc.save(path)
    a, b = build_index(path)["paragraphs"]
    assert a["run_format"]["fonts"] == ["Arial"]
    assert a["run_format"]["sizes_pt"] == [13] and a["run_format"]["bold"]
    assert a["format"]["after_pt"] == 3
    assert b["run_format"]["sizes_pt"] == [15] and not b["run_format"]["bold"]


def test_companion_cross_references(tmp_path):
    main, si = tmp_path / "main.docx", tmp_path / "si.docx"
    doc = Document()
    doc.add_paragraph("See Figure S4b.")
    doc.add_paragraph("Figure 1. Main")
    doc.save(main)
    doc = Document()
    doc.add_paragraph("Figure S4 | Data")
    doc.add_paragraph("See Figure 1.")
    doc.save(si)
    assert lint(main)["findings"]
    report = execute("仅检查 Word 论文，不重绘、不修改配色", [main, si])
    assert report["findings"] == report["companion"]["findings"] == []
    doc.add_paragraph("See Figure S5.")
    doc.save(si)
    report = lint(main, companion=si)
    assert report["status"] == "review"
    assert report["companion"]["findings"][0]["label"] == "S5"


def field(p, kind):
    f = OxmlElement("w:fldChar")
    f.set(W + "fldCharType", kind)
    p.add_run()._r.append(f)


def test_tracked_style_preserves_objects_and_field_extents(tmp_path):
    src, spec, out = (tmp_path / k for k in ("a.docx", "spec.json", "b.docx"))
    doc = Document()
    p = doc.add_paragraph("Plain text.")
    p.runs[0].font.size = Pt(17)
    p.runs[0].italic = True
    p = doc.add_paragraph("See ")
    field(p, "begin")
    code = OxmlElement("w:instrText")
    code.text = ' ADDIN ZOTERO_ITEM CSL_CITATION {"citationID":"demo"}'
    p.add_run()._r.append(code)
    field(p, "separate")
    doc.add_paragraph("Result")
    field(doc.add_paragraph("[1]"), "end")
    doc.add_paragraph("H").add_run("2").font.subscript = True
    doc.add_paragraph("Ag").add_run("+").font.superscript = True
    doc.add_paragraph("Formula")._p.append(OxmlElement("m:oMath"))
    png = BytesIO()
    Image.new("RGB", (4, 5), "white").save(png, format="PNG")
    doc.add_paragraph("Image").add_run().add_picture(png)
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Keep"
    doc.save(src)
    before = src.read_bytes()
    spec.write_text(json.dumps({"extends": "sci_manuscript", "roles": {"body": {"size_pt": 11}}}))
    prompt = "保护 Zotero 引用并修改全文字体"
    result = execute(prompt, [src, spec], out)
    assert src.read_bytes() == before
    assert result["reversal_verified"] and len(result["applied"]) == 6
    assert len(result["protected"]) == 8
    assert build_index(out)["paragraphs"][0]["run_format"]["sizes_pt"] == [11]
    assert Document(out).paragraphs[0].runs[0].italic
    with ZipFile(src) as a, ZipFile(out) as b:
        xml = "word/document.xml"
        from test_word_generated_style_variants import assert_only_generated_style_definitions
        assert_only_generated_style_definitions(a, b)
        old, new = (etree.fromstring(z.read(xml)) for z in (a, b))
        for tag in ("instrText", "fldChar", "vertAlign", "drawing", "tbl"):
            assert [etree.tostring(n) for n in old.iter(W + tag)] == [etree.tostring(n) for n in new.iter(W + tag)]
        assert len(list(new.iter(W + "pPrChange"))) == 1
        assert len(list(new.iter(W + "rPrChange"))) == 6
        assert list(new.iter(W + "p"))[2].find(".//" + W + "rPrChange") is None
    with pytest.raises(ValueError, match="new DOCX"):
        apply_styles(src, spec, out)
    assert run_request("根据 JACS Communication 要求批量统一 Word 格式", sources=src, destination=tmp_path / "new.docx")[
        "status"] == "needs_input"
    article = tmp_path / "article.docx"
    profile = execute("根据 JACS 要求批量统一 Word 格式", src, article)
    assert profile["spec"] == "jacs_article" and "jacsat" in profile["profile"]["url"]
    assert Document(article).paragraphs[0].style.paragraph_format.line_spacing == 1.5


def test_route_boundaries():
    assert route("根据 JACS 规范修改 Word 原生样式")["route"] == "manuscript_format"
    assert route("仅检查 Word 论文，不重绘、不修改配色")["route"] == "manuscript_lint"
    assert route("保护 Zotero 引用并修改全文字体")["route"] == "manuscript_format"
    assert route("不要修改 Word 字体")["route"] != "manuscript_format"
    assert [s["route"] for s in route("全文配色、Word 与 SI 格式一起修改")["suggestions"]] == [
        "paper_linked_revision", "manuscript_format", "paper_visual_consistency"]
