# SPDX-License-Identifier: MIT
from contextlib import contextmanager
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree as ET

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Mm, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from edit_native import read_inventory
from template_profile import apply_profile, compare_masters, learn, reuse_master


def make_deck(path, *, fonts=("Arial", "Arial"), sizes=(10, 10)):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i in range(2):
        box = slide.shapes.add_textbox(Mm(10 + i * 70), Mm(10), Mm(50), Mm(10))
        box.name = f"panel_{i}_label"
        run = box.text_frame.paragraphs[0].add_run()
        run.text = f"Panel {i}"
        run.font.name = fonts[i]
        run.font.size = Pt(sizes[i])
        run.font.color.rgb = RGBColor(0, 127, 135)
    deck.save(path)


def test_learn_profile_records_uniform_role_and_masters(tmp_path):
    source = tmp_path / "source.pptx"
    make_deck(source)
    profile = learn(
        source,
        [
            {
                "role": "labels",
                "slides": [1],
                              "select": {"text_contains": "Panel"},
                "fields": ["font", "font_pt", "text_rgb"],
            }
        ],
    )
    role = profile["roles"][0]
    assert role["matched"] == 2
    assert role["values"] == {"font": "Arial", "font_pt": 10.0, "text_rgb": "007F87"}
    assert not role["conflicts"]
    assert profile["masters"]["masters"]
    assert compare_masters(source, profile)["compatible"]


def test_master_check_reports_layout_mismatch(tmp_path):
    source = tmp_path / "source.pptx"
    target = tmp_path / "target.pptx"
    make_deck(source)
    make_deck(target)
    profile = learn(source, [{"role": "labels", "slides": [1],
                              "select": {"suffix": "_label"},
                              "fields": ["font"]}])
    profile["masters"]["masters"][0]["layouts"].append({"name": "Missing layout"})
    report = compare_masters(target, profile)
    assert not report["compatible"]
    assert any(row["field"] == "layouts" for row in report["review"])


def test_reuse_master_isolated_copy_and_validates_output(tmp_path, monkeypatch):
    template = tmp_path / "lab.potx"
    source = tmp_path / "source.pptx"
    output = tmp_path / "styled.pptx"
    make_deck(template)
    make_deck(source)
    source_bytes = source.read_bytes()
    events = []
    staged = None

    class FakePresentation:
        ReadOnly = False

        def ApplyTemplate(self, path):
            assert Path(path) != template
            assert Path(path).parent == staged.parent
            assert Path(path).read_bytes() == template.read_bytes()
            events.append(("template", path))

        def SaveAs(self, path):
            events.append(("save", path))
            Path(path).write_bytes(staged.read_bytes())

        def Close(self):
            events.append(("close", None))

    class FakePresentations:
        def Open(self, path, *args):
            nonlocal staged
            staged = Path(path)
            return FakePresentation()

    class FakeApp:
        Presentations = FakePresentations()

    @contextmanager
    def fake_session():
        yield FakeApp()

    monkeypatch.setattr("office_session.powerpoint_session", fake_session)
    report = reuse_master(template, source, output)
    assert output.is_file() and source.read_bytes() == source_bytes
    assert report["source_sha256"]
    assert [event[0] for event in events] == ["template", "save", "close"]
    with pytest.raises(ValueError, match="Output must be new"):
        reuse_master(template, source, output)


def test_apply_profile_requires_approval_for_conflicts(tmp_path):
    source = tmp_path / "source.pptx"
    make_deck(source, fonts=("Arial", "Calibri"))
    profile = learn(
        source,
        [
            {
                "role": "labels",
                "slides": [1],
                "select": {"suffix": "_label"},
                "fields": ["font"],
            }
        ],
    )
    target = tmp_path / "target.pptx"
    result = apply_profile(source, profile, target)
    assert result["review"][0]["reason"] == "approval_required"
    assert not target.exists()


def test_learning_allows_omitted_fields_and_partial_conflict_approval_is_refused(tmp_path):
    source = tmp_path / "source.pptx"
    make_deck(source, fonts=("Arial", "Calibri"))
    profile = learn(source, [{"role": "labels", "slides": [1],
                              "select": {"suffix": "_label"}}])
    assert any(item["field"] == "font" for item in profile["roles"][0]["conflicts"])
    target = tmp_path / "target.pptx"
    result = apply_profile(source, profile, target, overrides={"labels": {"font_pt": 9}})
    assert result["review"]
    assert not target.exists()


def test_learning_resolves_theme_font_when_run_font_is_inherited(tmp_path):
    source = tmp_path / "source.pptx"
    make_deck(source)
    rewritten = tmp_path / "inherited.pptx"
    with ZipFile(source) as archive, ZipFile(rewritten, "w", ZIP_DEFLATED) as output:
        for info in archive.infolist():
            data = archive.read(info.filename)
            if info.filename == "ppt/slides/slide1.xml":
                root = ET.fromstring(data)
                for props in root.xpath(".//a:rPr", namespaces={"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}):
                    for child in list(props):
                        if ET.QName(child).localname in {"latin", "solidFill"}:
                            props.remove(child)
                data = ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            output.writestr(info, data)
    profile = learn(rewritten, [{"role": "labels", "slides": [1],
                                "select": {"suffix": "_label"}, "fields": ["font"]}])
    assert profile["roles"][0]["values"]["font"] == "Calibri"


def test_mixed_runs_keep_inherited_and_explicit_fonts_until_overridden(tmp_path):
    from pptx.oxml.xmlchemy import OxmlElement

    source, target, output = (tmp_path / name for name in ("source.pptx","target.pptx","out.pptx"))
    make_deck(source)
    deck = Presentation(source)
    paragraph = deck.slides[0].shapes[0].text_frame.paragraphs[0]
    ppr = paragraph._p.get_or_add_pPr()
    default = OxmlElement("a:defRPr")
    latin = OxmlElement("a:latin")
    latin.set("typeface","Georgia")
    default.append(latin)
    ppr.append(default)
    paragraph.add_run().text = " inherited"
    deck.save(source)
    profile = learn(source,[{"role":"label","select":{"names":["panel_0_label"]},"fields":["font"]}])
    conflict, = profile["roles"][0]["conflicts"]
    assert conflict["values"] == [["Arial","Georgia"]]
    deck.save(target)
    report = apply_profile(target,profile,output,overrides={"label":{"font":"Times New Roman","text_rgb":"334455"}})
    assert not report["review"]
    runs = Presentation(output).slides[0].shapes[0].text_frame.paragraphs[0].runs
    for run in runs:
        assert run.font.name == "Times New Roman"
        assert str(run.font.color.rgb) == "334455"
        assert run._r[0].tag.endswith("}rPr")


def test_apply_profile_can_approve_conflict_and_preserves_other_shapes(tmp_path):
    template = tmp_path / "template.pptx"
    target = tmp_path / "target.pptx"
    make_deck(template)
    make_deck(target, fonts=("Calibri", "Calibri"), sizes=(12, 12))
    profile = learn(
        template,
        [
            {
                "role": "labels",
                "slides": [1],
                "select": {"suffix": "_label"},
                "fields": ["font", "font_pt"],
            }
        ],
    )
    result = apply_profile(
        target,
        profile,
        tmp_path / "out.pptx",
        overrides={"labels": {"font": "Arial", "font_pt": 10}},
    )
    assert not result["review"]
    rows = read_inventory(tmp_path / "out.pptx")["slides"][0]["shapes"]
    assert all(row["name"].endswith("_label") for row in rows)
    restored = Presentation(tmp_path / "out.pptx")
    for shape in restored.slides[0].shapes:
        assert shape.text_frame.paragraphs[0].runs[0].font.name == "Arial"
        assert shape.text_frame.paragraphs[0].runs[0].font.size == Pt(10)


@pytest.mark.parametrize("bad", [{}, {"role": "x"}, {"role": "x", "fields": ["bad"]}])
def test_invalid_profile_rule_fails(tmp_path, bad):
    source = tmp_path / "source.pptx"
    make_deck(source)
    with pytest.raises(ValueError):
        learn(source, [bad])
