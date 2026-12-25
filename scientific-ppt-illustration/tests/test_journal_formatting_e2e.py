# SPDX-License-Identifier: MIT
"""Journal guidelines applied end to end through the unified entry (P2).

A real DOCX manuscript with deliberately non-compliant typography is routed
from a Chinese request naming a journal in the offline catalog, formatted with
that journal's scoped profile and checked again.  Assertions are limited to
what the shipped catalog and formatter can support:

* JACS / Science / Angewandte Chemie carry a *required* typography rule, so the
  pass changes exactly those roles and keeps the original file intact.
* Paragraphs carrying a field or sub/superscript are reported as protected and
  never restyled (Zotero fields, chemistry notation); plain paragraphs are.
* Nature only *recommends* 12 pt Times double-spaced; it must not authorise a
  rewrite and is reported as needing input instead.
* A check-only request routes to ``manuscript_lint`` and writes nothing.
"""
from __future__ import annotations

import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from manuscript_lint import lint  # noqa: E402
from manuscript_semantics import W, build_index  # noqa: E402
from scientific_ppt import plan_request, run_request  # noqa: E402
from task_router import route  # noqa: E402


def manuscript(folder, *, body_font="Calibri", body_pt=10, pictures=False, field=False):
    """A short manuscript whose typography violates the profiles in scope."""
    doc = Document()
    doc.add_paragraph("Catalytic oxidation of methane over Ag/Ti").style = doc.styles["Title"]
    doc.add_paragraph("Abstract: We report a silver catalyst on titanium with high activity.")
    doc.add_paragraph("Introduction")
    body = doc.add_paragraph("Methane conversion was measured at 300 \u00b0C on Ag/Ti (Figure 1).")
    run = body.add_run(" The rate reached 2.5 mmol g")
    run.font.name = body_font
    run.font.size = Pt(body_pt)
    if field:
        node = OxmlElement("w:fldSimple")
        node.set(qn("w:instr"), "PAGE")
        internal = OxmlElement("w:r")
        text = OxmlElement("w:t")
        text.text = "1"
        internal.append(text)
        node.append(internal)
        body._p.append(node)
    if pictures:
        from PIL import Image

        png = folder / "figure.png"
        Image.new("RGB", (40, 20), "white").save(png)
        doc.add_picture(str(png))
    doc.add_paragraph("Figure 1. Methane conversion over Ag/Ti.")
    path = folder / "manuscript.docx"
    doc.save(path)
    return path


def rich_manuscript(folder):
    """Plain body 1, a body paragraph with a field, and one with a superscript."""
    doc = Document()
    doc.add_paragraph("Abstract: We report a silver catalyst on titanium with high activity.")
    doc.add_paragraph("Methane conversion was measured at 300 \u00b0C (Figure 1).")
    with_field = doc.add_paragraph("See reference ")
    node = OxmlElement("w:fldSimple")
    node.set(qn("w:instr"), "PAGE")
    internal = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    internal.append(text)
    node.append(internal)
    with_field._p.append(node)
    with_sup = doc.add_paragraph("The rate reached 2.5 mmol g")
    sup = with_sup.add_run("-1")
    sup.font.superscript = True
    with_sup.add_run(".")
    doc.add_paragraph("Figure 1. Methane conversion over Ag/Ti.")
    path = folder / "rich.docx"
    doc.save(path)
    return path


def execute(request, source, destination):
    state = run_request(request, sources=[source], destination=destination)
    assert state["status"] == "succeeded", (request, state.get("errors"))
    return state["artifacts"]["result_1"]["metadata"]["report"]


def test_jacs_profile_formats_a_real_word_manuscript(tmp_path):
    source = manuscript(tmp_path)
    before = source.read_bytes()
    output = tmp_path / "jacs" / "formatted.docx"
    output.parent.mkdir()
    report = execute("按照 JACS 的投稿要求整理这篇论文", source, output)

    assert report["spec"] == "jacs_article"
    assert report["reversal_verified"] is True
    assert "jacsat" in report["profile"]["url"]
    assert report["revisions"] > 0
    assert not report["protected"]
    # The original manuscript is never modified.
    assert source.read_bytes() == before

    paragraphs = build_index(output)["paragraphs"]
    assert {row["role"] for row in paragraphs} >= {"title", "abstract", "heading1", "body", "Figure"}
    # JACS requires 1.5- or double-spacing for every text role; the default
    # template's illegal 1.15 spacing (276 twentieths) becomes 1.5 (360).
    assert {row["format"]["line"] for row in paragraphs} == {"360"}
    assert all(set(row["run_format"]["fonts"]) <= {"Times", "Symbol"} for row in paragraphs)

    # Re-running the same profile is idempotent and adds no revisions.
    again = tmp_path / "jacs" / "again.docx"
    second = execute("按照 JACS 的投稿要求整理这篇论文", output, again)
    assert second["unchanged"] is True
    assert again.read_bytes() == output.read_bytes()


def test_jacs_typography_preserves_scientific_objects(tmp_path):
    """Pictures survive the journal pass byte for byte."""
    source = manuscript(tmp_path, pictures=True)
    output = tmp_path / "out" / "formatted.docx"
    output.parent.mkdir()
    report = execute("按照 JACS 的投稿要求整理这篇论文", source, output)
    assert report["reversal_verified"] is True

    with ZipFile(source) as a, ZipFile(output) as b:
        def pictures(archive):
            root = etree.fromstring(archive.read("word/document.xml"))
            return len(list(root.iter(W + "drawing")))

        assert pictures(a) == pictures(b) == 1
        media = sorted(n for n in a.namelist() if n.startswith("word/media/"))
        assert media == sorted(n for n in b.namelist() if n.startswith("word/media/"))
        assert all(a.read(n) == b.read(n) for n in media)


def test_plain_paragraphs_are_restyled_while_field_and_script_paragraphs_are_protected(tmp_path):
    """The formatter restyles plain body text but reports protected paragraphs."""
    source = rich_manuscript(tmp_path)
    output = tmp_path / "out" / "formatted.docx"
    output.parent.mkdir()
    report = execute("按 Science 的投稿要求排版这篇论文", source, output)
    # Science requires single-spaced body text.
    assert report["spec"] == "science"
    protected = report["protected"]
    assert protected.get("3") == "fldSimple"
    assert protected.get("4") == "vertAlign"
    paragraphs = build_index(output)["paragraphs"]
    body = [row for row in paragraphs if row["role"] == "body"]
    assert body[0]["format"]["line"] == "240" and body[0]["text"].startswith("Methane")
    # The protected paragraphs keep their original spacing and objects.
    assert body[1]["format"]["line"] == "276" and body[2]["format"]["line"] == "276"
    with ZipFile(output) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        assert len(list(root.iter(W + "fldSimple"))) == 1, "a field was lost"
        assert len(list(root.iter(W + "vertAlign"))) == 1, "a superscript run was lost"


@pytest.mark.parametrize(
    "request_text, spec_name",
    [
        ("按 Science 的投稿要求排版这篇论文", "science"),
        ("按 Angewandte Chemie 的投稿要求排版这篇论文", "angew"),
    ],
)
def test_journal_profiles_apply_only_their_scoped_rules(tmp_path, request_text, spec_name):
    source = manuscript(tmp_path)
    output = tmp_path / "out" / "formatted.docx"
    output.parent.mkdir()
    report = execute(request_text, source, output)
    assert report["spec"] == spec_name
    paragraphs = build_index(output)["paragraphs"]
    # Science and Angewandte Chemie both require single-spaced body text.
    body = [row for row in paragraphs if row["role"] == "body"]
    assert body and {row["format"]["line"] for row in body} == {"240"}
    # The formatted manuscript lints against the same profile without typography findings.
    findings = lint(output, spec_name=spec_name)["findings"]
    assert not [item for item in findings if item["code"] in {
        "line_spacing_mismatch", "font_mismatch", "font_size_mismatch"}]


def test_journal_without_required_typography_is_not_rewritten(tmp_path):
    """Nature only recommends 12 pt Times double-spaced: nothing may be forced."""
    source = manuscript(tmp_path)
    output = tmp_path / "out" / "formatted.docx"
    output.parent.mkdir()
    state = run_request("按 Nature 投稿要求排版这篇论文", sources=[source], destination=output)
    assert state["status"] == "needs_input"
    assert not output.exists()
    plan = plan_request("按 Nature 投稿要求排版这篇论文")["route"]
    assert plan["route"] == "manuscript_format"
    journal = plan["parameters"]["journal"]
    assert journal["id"] == "nature"
    assert journal["profile"] is None
    assert journal["rules"] > 0


def test_lint_only_journal_request_reports_without_writing(tmp_path):
    source = manuscript(tmp_path)
    before = source.read_bytes()
    state = run_request("按 JACS 的投稿要求检查这篇论文格式", sources=[source])
    assert state["status"] == "succeeded", state.get("errors")
    report = state["artifacts"]["result_1"]["metadata"]["report"]
    assert report["status"] in {"found", "review"}
    assert report["spec"] == "jacs_article"
    assert source.read_bytes() == before
    # A check-only request routes to read-only lint and never applies styles.
    routed = route("按 JACS 的投稿要求检查这篇论文格式")
    assert routed["route"] == "manuscript_lint"
    assert routed["parameters"]["operations"] == [
        "apply_journal_styles", "lint_manuscript"]
    assert routed["suggestions"][0]["route"] == "manuscript_lint"


def test_journal_lookup_is_scope_aware_across_types_and_stages():
    from journal_library import lookup

    communication = lookup("按照 JACS Communication 的投稿要求排版", article_type="Communication")
    assert communication["article_type"] == "Communication"
    si = lookup("按 JACS 补充材料的要求整理", part="si")
    assert si["part"] == "si"
    final = lookup("按 JACS 接收后终稿要求排版", stage="final")
    assert final["stage"] == "final"
    assert lookup("按照某本未收录期刊的投稿要求排版") is None
