# SPDX-License-Identifier: MIT
"""File-level controls for the 2026-12-25 manuscript audit (no Office host)."""

import json
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from lxml import etree
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from journal_library import lint_profile
from manuscript_constraints import parse
from manuscript_semantics import build_index
from scientific_ppt import run_request


def manuscript(tmp_path, paragraphs):
    doc = Document()
    for text, style in paragraphs:
        doc.add_paragraph(text, style)
    p = tmp_path / "input.docx"
    doc.save(p)
    return p


def execute(request, sources, output=None):
    before = [p.read_bytes() for p in sources]
    state = run_request(request, sources=sources, destination=output)
    assert state["status"] == "succeeded", state["nodes"]
    assert before == [p.read_bytes() for p in sources]
    return state["artifacts"]["result_1"]["metadata"]["report"]


def spec_file(tmp_path, **rules):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps(dict(name="controls", **rules)))
    return p


def test_default_scope_lint_routes_all_catalog_profiles(tmp_path):
    src = manuscript(
        tmp_path, [("A title", "Title"), ("Abstract", None), ("word " * 550, None)]
    )
    journals = json.loads((ROOT / "assets/journals/catalog.json").read_text(encoding="utf-8"))[
        "journals"
    ]
    for journal in journals.values():
        req = f"按 {journal['name']} 的投稿要求检查这篇论文格式"
        expected = lint_profile(req)
        rep = execute(req, [src])
        assert rep["spec"] == expected["name"]
        assert "manual_policies" in rep["rule_coverage"]
        if not expected["constraints"]:
            assert rep["status"] == "review"
        if journal["name"].startswith("Applied Catalysis B"):
            assert any(
                f["code"] == "word_count_mismatch" and f["observed"] == 550
                for f in rep["findings"]
            )


def test_joint_journal_scope_is_not_a_license_to_format_si(tmp_path):
    from task_router import route

    request = "按 JACS 的投稿要求检查正文和 SI"
    main = manuscript(tmp_path, [("Results", "Heading 1"), ("Unformatted text.", None)])
    supplement = tmp_path / "SI.docx"
    Document().save(supplement)
    report = execute(request, [main, supplement])
    assert report["spec"] == "jacs_article"
    assert report["companion"]["spec"] == "jacsat"
    output = tmp_path / "formatted.docx"
    pending = run_request("按 JACS 投稿要求整理论文，正文和 SI 一起检查",
                          sources=[main, supplement], destination=output)
    assert pending["status"] == "needs_input" and not output.exists()
    assert [d["status"] for d in pending["requested_deliverables"]] == ["pending"] * 3
    for part in ("SI", "supplementary materials"):
        scope = route(f"按 JACS 的投稿要求检查 {part}")["parameters"]["journal"]
        assert scope["parts"] == ["si"] and scope["profile"] is None
    for query, label in [
        (request, "JACS Article"),
        ("按 JACS Communication 的投稿要求检查正文", "JACS Communication"),
        ("按 Applied Catalysis B 的投稿要求检查正文", "Applied Catalysis B"),
    ]:
        result = route(query)
        assert result["route"] == "manuscript_lint"
        assert any(label in item and "checks" in item for item in result["support"]["required_inputs"])
        assert not any("typography" in item for item in result["support"]["required_inputs"])


def test_journal_format_then_joint_review_publishes_complete_new_directory(tmp_path, monkeypatch):
    import hashlib

    request = "把这篇论文按照 JACS 的投稿要求整理好，正文和 SI 一起检查。"
    main = manuscript(tmp_path, [("Results", "Heading 1"), ("See Figure S2.", None)])
    si = tmp_path / "supp.docx"
    doc = Document()
    doc.add_paragraph("Figure S2. Supporting measurements.")
    doc.save(si)
    inputs = [p.read_bytes() for p in (main, si)]
    dst = tmp_path / "journal-bundle"
    state = run_request(request, sources=[main, si], destination=dst)
    assert state["status"] == "succeeded", state["nodes"]
    assert all(p.is_file() for p in map(Path, [d["path"] for d in state["requested_deliverables"]]))
    assert {p.name for p in dst.iterdir()} == {"main.docx", "SI.docx", "journal-review.json"}
    report = json.loads((dst / "journal-review.json").read_text(encoding="utf-8"))
    assert report["format"]["spec"] == "jacs_article" and report["format"]["revisions"] > 0
    assert report["lint"]["spec"] == "jacs_article" and report["lint"]["companion"]["spec"] == "jacsat"
    assert report["lint"]["source_sha256"] == hashlib.sha256((dst / "main.docx").read_bytes()).hexdigest()
    assert not any(f["code"] == "missing_caption" for f in report["lint"]["findings"])
    assert (dst / "SI.docx").read_bytes() == inputs[1]
    assert [p.read_bytes() for p in (main, si)] == inputs
    assert report["review_required"] and report["visual_validation"] == "not_run"
    meta = state["artifacts"]["result_1"]["metadata"]
    assert meta["bundle"] and meta["review_required"] and not meta["host_started"]
    preserved = {p.name:p.read_bytes() for p in dst.iterdir()}
    assert run_request(request, sources=[main, si], destination=dst)["status"] == "failed"
    assert {p.name:p.read_bytes() for p in dst.iterdir()} == preserved

    bad_si = tmp_path / "broken.docx"
    bad_si.write_bytes(b"not a document")
    untouched = tmp_path / "no-half-bundle"
    assert run_request(request, sources=[main, bad_si], destination=untouched)["status"] == "failed"
    assert not untouched.exists()
    missing = tmp_path / "no-si"
    assert run_request(request, sources=[main], destination=missing)["status"] == "needs_input"
    assert not missing.exists()
    no_authority = run_request(request.replace("JACS", "Applied Catalysis B"),
                               sources=[main, si], destination=missing)
    assert no_authority["status"] == "needs_input" and not missing.exists()
    for suffix in ("，SI 也需要重新排版", "，不要修改正文"):
        protected = run_request(request + suffix, sources=[main, si], destination=missing)
        assert protected["status"] == "needs_input" and not missing.exists()
    assert [p.read_bytes() for p in (main, si)] == inputs
    export = run_request(request + "然后导出 PDF", sources=[main, si], destination=missing)
    assert export["status"] == "needs_input" and not missing.exists()
    assert [d["route"] for d in export["requested_deliverables"]] == [
        "manuscript_format", "manuscript_lint", "figure_print"
    ]

    import cli_runtime

    publish = cli_runtime.publish_new_directory
    def racing_writer(stage, destination):
        destination.mkdir()  # appeared after startup, before final publication
        publish(stage, destination)

    monkeypatch.setattr(cli_runtime, "publish_new_directory", racing_writer)
    collision = run_request(request, sources=[main, si], destination=missing)
    assert collision["status"] == "failed" and list(missing.iterdir()) == []



@pytest.mark.parametrize(
    "rows,over", [([70, 60], True), ([0, 126], True), ([65, 60], False)]
)
def test_science_multiblock_abstract(tmp_path, rows, over):
    src = manuscript(
        tmp_path,
        [("Abstract", None)]
        + [("word " * n, None) for n in rows]
        + [("Introduction", "Heading 1"), ("other " * 1000, None)],
    )
    findings = execute("按 Science 的投稿要求检查这篇论文格式", [src])["findings"]
    counts = [
        f["observed"]
        for f in findings
        if f["code"] == "word_count_mismatch" and f["role"] == "abstract"
    ]
    assert counts == ([sum(rows)] if over else [])


def test_character_limit_and_scoped_total(tmp_path):
    src = manuscript(
        tmp_path,
        [
            ("X" * 74 + " Y", "Title"),
            ("Introduction", "Heading 1"),
            ("word " * 2199, None),
            ("Figure 1. additional graphical caption.", None),
            ("References", "Heading 1"),
            ("reference " * 1000, None),
        ],
    )
    nature = execute("按 Nature 的投稿要求检查这篇论文格式", [src])
    assert any(
        f["code"] == "character_count_mismatch" and f["observed"] == 76
        for f in nature["findings"]
    )
    jacs = execute("按 JACS Communication 的投稿要求检查这篇论文格式", [src])
    match = next(f for f in jacs["findings"] if f.get("role") == "manuscript")
    assert 2200 < match["observed"] < 2210
    assert any(x.get("role") == "manuscript" for x in jacs["rule_coverage"]["pending"])


def test_extracted_thousands_scope_and_compatible_bounds(tmp_path):
    src = manuscript(tmp_path, [("Results", "Heading 1"), ("word " * 201, None)])
    guide = tmp_path / "guide.txt"
    guide.write_text(
        "Body text must not exceed 5,200 words.\nFor revised manuscripts only, body text must be 12 pt."
    )
    out = tmp_path / "profile.json"
    execute("从投稿指南提取排版规范", [guide], out)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert [
        (r["kind"], r["value"]) for r in data["constraints"] if r["property"] == "words"
    ] == [("maximum", 5200)]
    assert (
        next(r for r in data["constraints"] if r["property"] == "size_pt")["strength"]
        == "conditional"
    )
    report = execute("检查 Word 稿件格式", [src, out])
    assert not any(f["code"] == "word_count_mismatch" for f in report["findings"])
    assert report["rule_coverage"]["source_review"]
    _, bounds, _ = parse("Body text must be at least 10 pt and at most 12 pt.")
    assert all(
        r["kind"] == "range" and r["value"] == [10, 12] and not r.get("conflict")
        for r in bounds
    )


def test_fit_uses_final_section_and_column_width(tmp_path):
    doc = Document()
    section = doc.sections[0]
    section.page_width = Mm(210)
    section.left_margin = section.right_margin = Mm(25)
    img = BytesIO()
    Image.new("RGB", (80, 20), "blue").save(img, "PNG")
    doc.add_picture(BytesIO(img.getvalue()), width=Mm(170))
    s = tmp_path / "image.docx"
    doc.save(s)
    cfg = spec_file(
        tmp_path,
        layout={
            "sections": [{"index": 1, "page_mm": [150, 210], "columns": 2}],
            "figures": {"fit": True},
        },
    )
    o = tmp_path / "result.docx"
    rep = execute("修改 Word 原生样式并设置页码", [s, cfg], o)
    assert rep["layout"]["figures"]["resized"]
    result = Document(o)
    assert 43 < result.inline_shapes[0].width.mm < 44
    with ZipFile(s) as a, ZipFile(o) as b:
        for name in a.namelist():
            if name.startswith("word/media/"):
                assert a.read(name) == b.read(name)


@pytest.mark.parametrize(
    "code,new_field",
    [("PAGE", False), ("PAGE \\* MERGEFORMAT", False), ("PAGEREF PAGE", True)],
)
def test_simple_page_field_is_not_duplicated(tmp_path, code, new_field):
    doc = Document()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), code)
    doc.sections[0].footer.paragraphs[0]._p.append(fld)
    s = tmp_path / "in.docx"
    doc.save(s)
    cfg = spec_file(tmp_path, layout={"sections": [{"index": 1, "page_number": True}]})
    out = tmp_path / "out.docx"
    execute("修改 Word 原生样式并设置页码", [s, cfg], out)
    with ZipFile(out) as z:
        root = etree.fromstring(z.read("word/footer1.xml"))
        assert len(list(root.iter(qn("w:fldSimple")))) == 1
        assert len(list(root.iter(qn("w:instrText")))) == int(new_field)


def test_existing_format_revision_is_not_duplicated_by_next_edit(tmp_path):
    doc = Document()
    doc.add_heading("Results", 1)
    p = doc.add_paragraph()
    p.add_run("The crimson sample was measured.").font.size = Pt(18)
    p.add_run(" Already compliant.").font.size = Pt(12)
    s = tmp_path / "in.docx"
    doc.save(s)
    styled = tmp_path / "styled.docx"
    execute(
        "修改 Word 原生样式",
        [s, spec_file(tmp_path, roles={"body": {"size_pt": 12}})],
        styled,
    )
    cfg = tmp_path / "changes.json"
    cfg.write_text(
        json.dumps({"tracked_edits": [{"anchor": "crimson", "replace": "blue"}]})
    )
    out = tmp_path / "reviewed.docx"
    execute("Word 交叉引用", [styled, cfg], out)
    with ZipFile(out) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        changes = list(root.iter(qn("w:rPrChange")))
        all_ids = [
            n.get(qn("w:id"))
            for n in root.iter(qn("w:rPrChange"), qn("w:ins"), qn("w:del"))
        ]
        assert len(changes) == 4
        assert len(all_ids) == len(set(all_ids))
        assert all(
            c.find(qn("w:rPr") + "/" + qn("w:sz")).get(qn("w:val")) == "36"
            for c in changes
        )


def test_plural_and_range_refs_cross_supplement(tmp_path):
    s = manuscript(
        tmp_path,
        [
            ("Results", "Heading 1"),
            ("See Figures 1 and S2, and Figs. S4–S6.", None),
            ("Figure 1. Main.", None),
        ],
    )
    doc = Document()
    for n in (2, 4, 6):
        doc.add_paragraph(f"Figure S{n}. Supplement.")
    si = tmp_path / "support.docx"
    doc.save(si)
    r = execute("检查 Word 稿件图表编号及 SI 交叉引用", [s, si])
    assert [f["label"] for f in r["findings"] if f["code"] == "missing_caption"] == [
        "S5"
    ]
    assert not any(
        f["code"] == "unreferenced_caption" for f in r["companion"]["findings"]
    )


def test_unresolved_count_and_revision_only_rule_cannot_rewrite_initial_paper(tmp_path):
    doc = Document()
    doc.add_heading("Results", 1)
    doc.add_paragraph("Keep my wording and formatting.").runs[0].font.size = Pt(16)
    s = tmp_path / "paper.docx"
    doc.save(s)
    guide = tmp_path / "guide.txt"
    guide.write_text(
        "The manuscript must not exceed 6,000 words including references.\n"
        "For initial submissions there are no formatting requirements.\n"
        "For revised manuscripts only, body text must be 12 pt."
    )
    profile = tmp_path / "profile.json"
    execute("从投稿指南提取排版规范", [guide], profile)
    lint = execute("检查 Word 稿件格式", [s, profile])
    assert any(r["property"] == "words" for r in lint["rule_coverage"]["pending"])
    out = tmp_path / "initial.docx"
    execute("按指定规范修改 Word 原生样式，这是一篇初投稿", [s, profile], out)
    assert out.read_bytes() == s.read_bytes()


def test_companion_rules_are_not_borrowed_from_main_text(tmp_path):
    s = manuscript(
        tmp_path, [("Title", "Title"), ("Abstract", None), ("text " * 130, None)]
    )
    doc = Document()
    doc.add_paragraph("Supporting Information")
    si = tmp_path / "si.docx"
    doc.save(si)
    report = execute("按 Science 的投稿要求检查这篇论文格式和 SI", [s, si])
    assert report["spec"] == "science" and report["companion"]["spec"] == "science"
    assert (
        report["rule_coverage"]["evaluated"]
        != report["companion"]["rule_coverage"]["evaluated"]
    )


def test_explicit_inline_abstract_does_not_absorb_unlabelled_body(tmp_path):
    src = manuscript(
        tmp_path, [("Abstract: short description.", None), ("Real body text.", None)]
    )
    assert [r["role"] for r in build_index(src)["paragraphs"]] == ["abstract", "body"]
