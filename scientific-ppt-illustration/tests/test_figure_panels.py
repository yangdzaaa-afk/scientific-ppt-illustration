# SPDX-License-Identifier: MIT
"""Integration checks for editable, mixed-source figures and local corrections."""

import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Mm

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from edit_native import patch_pptx
from figure_panels import slide_size
from native_scripts import count_scripts, scientific_segments
from origin_figures import _inherit_print_size, _inherit_style, build, inspect_deck
from origin_layout import plan
from origin_native import origin_text
from origin_package import A, P, xml
from origin_publication import stored_points, targets
from pptx_primitives import Canvas


def recipe(folder, panels):
    p = folder / "layout.json"
    p.write_text(
        json.dumps(
            {
                "purpose": "paper",
                "request": {"page": [200, 112.5], "label_pt": 9},
                "figures": [{"panels": panels}],
            }
        ),
        encoding="utf8",
    )
    return p


def artwork(folder, link=False):
    c = Canvas(600, 420, portable=True)
    a = c.rect("Control", 40, 30, 60, 60, "719DAF")
    b = c.rect("Target", 390, 30, 60, 60, "1F4762")
    arrow = c.slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    arrow.begin_connect(a, 3)
    arrow.end_connect(b, 1)
    c.group("Endpoints", [a, b, arrow])
    label = c.text("Rate", "H₂O", 30, 100, 160, 70, 18)
    if link:
        label.text_frame.paragraphs[0].runs[0].hyperlink.address = "https://example.org"
    pic = BytesIO()
    Image.new("L", (24, 36), 118).save(pic, format="PNG")
    image = c.slide.shapes.add_picture(pic, Mm(70), Mm(38))
    image.crop_right = 0.25
    c.slide.notes_slide.notes_text_frame.text = "Omit notes"
    c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
    c.text("Other", "Omit this slide", 15, 40, 450, 50, 15)
    path = folder / "native.pptx"
    c.save(path)
    return path, pic.getvalue()


def panels():
    return [
        {
            "id": "left",
            "native": "native.pptx",
            "box_mm": [0, 0, 96, 112],
            "label": "a  E_{F}",
        },
        {
            "id": "right",
            "native": "native.pptx",
            "box_mm": [99, 0, 100, 112],
            "label": "b  F^{2−}",
        },
    ]


def test_portable_artwork_assembles_without_desktop_or_numeric_stack(tmp_path):
    source, pic = artwork(tmp_path)
    original = source.read_bytes()
    cfg = recipe(tmp_path, panels())
    out = tmp_path / "result"
    program = """import sys
sys.path.insert(0, sys.argv[1])
from origin_figures import build
build(sys.argv[2],sys.argv[3])
assert not ({"originpro", "numpy", "rdkit", "win32com"} & set(sys.modules))
"""
    subprocess.run([sys.executable, "-B", "-c", program, SCRIPTS, cfg, out], check=True)
    assert source.read_bytes() == original
    path = out / "figures.pptx"
    assert not (out / "projects").exists()
    assert tuple(slide_size(path, 1)) == (Mm(200), Mm(112.5))
    with pytest.raises(ValueError):
        slide_size(path, 2)
    prs = Presentation(path)
    assert not prs.slides[0].has_notes_slide
    with ZipFile(path) as z:
        slide = xml(z, "ppt/slides/slide1.xml")
        assert pic in [z.read(k) for k in z.namelist() if k.startswith("ppt/media/")]
        assert not any(b"Omit" in z.read(k) for k in z.namelist() if k.endswith(".xml"))
        ids = [el.get("id") for el in slide.iter(P + "cNvPr")]
        assert len(ids) == len(set(ids))
        for g in slide.findall(".//" + P + "spTree/" + P + "grpSp"):
            lookup = {el.get("id"): el.get("name") for el in g.iter(P + "cNvPr")}
            assert lookup[next(g.iter(A + "stCxn")).get("id")] == "Control"
            assert lookup[next(g.iter(A + "endCxn")).get("id")] == "Target"
            assert next(g.iter(A + "srcRect")).get("r") == "25000"
            sizes = [int(k.get("sz")) for k in g.iter(A + "rPr") if k.get("sz")]
            assert 500 < min(sizes) == max(sizes) < 1800
        assert not count_scripts(slide)
        assert {"-25000", "30000"} <= {k.get("baseline") for k in slide.iter(A + "rPr")}


def test_find_and_change_a_single_formula_or_rich_run(tmp_path):
    artwork(tmp_path)
    build(recipe(tmp_path, panels()), tmp_path / "figure")
    source = tmp_path / "figure/figures.pptx"
    hits = inspect_deck(source, find="h2o", limit=1)
    assert hits["hits"] == 2 and len(hits["matches"]) == 1
    assert hits["matches"][0]["within"] == "left"
    with pytest.raises(ValueError):
        inspect_deck(source, find="")
    with pytest.raises(ValueError):
        inspect_deck(source, find="Rate", slide=2)
    base = {"name": "Rate", "slide": 1}
    out = tmp_path / "patched.pptx"
    with pytest.raises(ValueError, match="match one shape"):
        patch_pptx(source, out, [base | {"formula": "Fe^{2+}"}])
    with pytest.raises(ValueError, match="run"):
        patch_pptx(source, out, [base | {"within": "left", "text": "H"}])
    report = patch_pptx(
        source,
        out,
        [
            base | {"within": "left", "formula": "SO_{4}^{2−}"},
            base | {"within": "right", "run": 2, "text": "3"},
        ],
    )
    assert report["changed_parts"] == ["ppt/slides/slide1.xml"]
    assert [r["text"] for r in inspect_deck(out, find="Rate")["matches"]] == [
        "SO42−",
        "H3O",
    ]
    with ZipFile(out) as z:
        slide = xml(z, "ppt/slides/slide1.xml")
        labels = [
            [
                (n.findtext(A + "t"), n.find(A + "rPr").get("baseline"))
                for n in k.iter(A + "r")
            ]
            for k in slide.iter(P + "sp")
            if next(k.iter(P + "cNvPr")).get("name") == "Rate"
        ]
        assert labels[0] == [("SO", None), ("4", "-25000"), ("2−", "30000")]
        assert labels[1][1] == ("3", "-25000")


def test_layout_errors_do_not_silently_drop_content(tmp_path):
    source, _ = artwork(tmp_path, link=True)
    original = source.read_bytes()
    with pytest.raises(ValueError, match="self-contained"):
        build(recipe(tmp_path, panels()), tmp_path / "bad-link")
    assert source.read_bytes() == original
    a, b = [p | {"size": [100, 60], "frame": [0, 0, 100, 60]} for p in panels()]
    for box in (
        None,
        [90, 0, 100, 112],
        [100, 0, 101, 112],
        [100, 0, 70, 1],
        [100, 0, -2, 60],
    ):
        with pytest.raises(ValueError):
            plan([a, b | {"box_mm": box}], {"page": [200, 112.5]})
    assert plan([a, b], {"page": [200, 112.5]})["mode"] == "box_mm"


def test_molecular_drawing_remains_editable_and_replacement_is_local(
    tmp_path, monkeypatch
):
    chem = pytest.importorskip("rdkit.Chem")
    if not getattr(chem, "HasChemDrawCDXSupport", lambda: False)():
        pytest.skip("Requires RDKit ChemDraw support")
    from chemdraw_ole import SchemeScale, add_chemdraw
    from chemdraw_update import substitute
    from check_chemdraw import inspect_presentation
    from office_output import CREATOR, CREATED, EDITOR, core_properties

    monkeypatch.setenv("SPI_AUTHOR", "First author")
    c = Canvas(600, 420, portable=True)
    c.rect("Back", 40, 20, 260, 160, "DDEEFA")
    add_chemdraw(
        c.slide, "Alcohol", "CCO", (45, 49, 130, 69), scheme=SchemeScale(22, 12, 1.3)
    )
    c.text("Foreground", "Ethanol", 40, 220, 280, 60, 18)
    c.save(tmp_path / "native.pptx")
    build(recipe(tmp_path, panels()), tmp_path / "result")
    src = tmp_path / "result/figures.pptx"
    before = inspect_presentation(src, edited=True, metrics=True)
    assert list(before) == ["1/left.Alcohol", "1/right.Alcohol"]
    assert inspect_deck(src)["chemdraw"] == list(before)
    assert [s.name for s in Presentation(src).slides[0].shapes][:3] == [
        "left",
        "left.Alcohol",
        "left.2",
    ]
    monkeypatch.setenv("SPI_AUTHOR", "Second author")
    out = tmp_path / "revised.pptx"
    with pytest.raises(ValueError):
        substitute(src, "1/left.Alcohol", "COC", out, match="CCN")
    substitute(src, "1/left.Alcohol", "COC", out, match="CCO")
    after = inspect_presentation(out, edited=True, metrics=True)
    assert before["1/right.Alcohol"] == after["1/right.Alcohol"]
    assert after["1/left.Alcohol"]["display"]["distortion"] < 0.002
    with ZipFile(src) as z, ZipFile(out) as updated:
        assert core_properties(updated).findtext(CREATED) == core_properties(
            z
        ).findtext(CREATED)
        assert core_properties(updated).findtext(CREATOR) == "First author"
        assert core_properties(updated).findtext(EDITOR) == "Second author"
        changes = [k for k in z.namelist() if z.read(k) != updated.read(k)]
        assert (
            sum(k.endswith(".bin") for k in changes)
            == sum(k.endswith(".emf") for k in changes)
            == 1
        )


def test_inference_defers_to_each_explicit_level():
    a, b = {"request": {"axis_pt": 2.7}}, {"project": {"font": "Arial"}}
    cfg = {
        "project": {"tick_pt": 20},
        "figures": [a, b],
        "publication_pt": {"title_pt": 8},
    }
    _inherit_style(
        cfg, {"axis_pt": 3, "title_pt": 28, "tick_pt": 24, "font": "Cambria"}
    )
    assert a["project"] == {"font": "Cambria"}
    assert b["project"] == {"font": "Arial", "axis_pt": 3}
    _inherit_print_size(
        cfg,
        {
            "examples": [
                {
                    "panels": [
                        {
                            "fonts": [
                                {"font": "Arial", "pt": 6, "runs": 15},
                                {"font": "Arial", "pt": 7, "runs": 2},
                            ]
                        }
                    ]
                }
            ]
        },
    )
    assert targets(cfg, a, {"source": "data.csv"}) == {"title_pt": 8}
    assert targets(cfg, b, {"native": "art.pptx"}) == {}
    assert stored_points({"title_pt": 24.48, "axis_pt": 2.94}) == {
        "title_pt": 24.5,
        "axis_pt": 2.9,
    }
    assert list(scientific_segments("E_F · μ_{B} · H₂"))[-1] == ("2", -25000)
    assert origin_text("E_F · μ_{B} · H₂") == r"E_F · μ\-(B) · H\-(2)"
    with pytest.raises(ValueError):
        list(scientific_segments("X_{₂}"))


def test_native_canvas_and_formula_script_sizes(tmp_path):
    c = Canvas(portable=True)
    label = c.text("Moment", "E_F · μ_{B} · O₂^{2−}", 80, 80, 400, 70, 16)
    assert label.text == "E_F · μB · O22−"
    styles = list(label._element.iter(A + "rPr"))
    assert {item.get("sz") for item in styles} == {"1600"}
    assert [r.get("baseline") for r in styles if r.get("baseline")] == [
        "-25000",
        "-25000",
        "30000",
    ]


def test_color_scale_respects_raw_range_and_distinct_labels():
    import numpy as np
    from origin_native import color_scale
    from origin_changes import set_levels
    from types import SimpleNamespace

    calls = []
    layer = SimpleNamespace(lt_exec=calls.append)
    opts = {"flip": True, "decimals": 2, "endcaps": "match"}
    item = {
        "levels": [0, 0.08, 0.16, 0.24, 0.32, 0.4],
        "level_minors": 15,
        "color_scale": opts,
    }
    data = np.array([[0, 0.4], [0.000227074, 0.37221]])
    original = data.copy()
    color_scale(layer, item, data)
    assert np.array_equal(original, data)
    assert "colorAbove=layer.cmap.color80" in calls[0]
    with pytest.raises(ValueError, match="span the data"):
        color_scale(layer, item, 2 * data)
    with pytest.raises(ValueError, match="distinguish"):
        color_scale(layer, item | {"color_scale": {"decimals": 0}}, data)
    plot = SimpleNamespace(zlevels={"minors": 0, "levels": [0, 1]})
    set_levels(plot, item["levels"], 15)
    set_levels(plot, item["levels"], 15, verify=True)
    with pytest.raises(ValueError, match="read-back"):
        set_levels(plot, item["levels"], 3, verify=True)
    with pytest.raises(ValueError, match="increasing"):
        set_levels(plot, [1, 1, 3], 1)


def test_descriptive_titles_reserve_row_instead_of_negative_corner_offset():
    from origin_figures import apply_template, content_page

    cfg = {
        "purpose": "paper",
        "figures": [
            {
                "panels": [
                    {
                        "id": "a",
                        "source": "one.csv",
                        "label": "a  Calibrated intensity",
                    },
                    {"id": "b", "source": "two.csv", "label": "b  Response"},
                ]
            }
        ],
    }
    sheet = apply_template(cfg, {})[0]["figures"][0]
    opts = sheet["layout_defaults"]
    assert "label_offset" not in opts
    for p in sheet["panels"]:
        p.update(frame=[10, 10, 90, 90], size=[100, 100], ink=[0, 0, 100, 100])
    page = content_page(sheet["panels"], opts)
    assert plan(sheet["panels"], opts | {"page": page})["layer_height"] > 0
    cfg["request"] = {"label_offset": [4, -3]}
    explicit = apply_template(cfg, {})[0]
    assert explicit["request"]["label_offset"] == [4, -3]


def test_preview_publishes_only_complete_output(tmp_path, monkeypatch):
    import figure_panels as panels

    pptx, _ = artwork(tmp_path)
    out = tmp_path / "previews"
    monkeypatch.setattr(sys, "platform", "win32")
    before = pptx.read_bytes()

    def export(source, folder, width, save):
        assert source == pptx.resolve() and save and width == 800
        (folder / "page-1.png").write_bytes(b"one")
        if not getattr(export, "complete", False):
            raise RuntimeError("PowerPoint export interrupted")
        return {"page_count": 1}

    monkeypatch.setattr(panels, "_windows_export", export)
    with pytest.raises(RuntimeError, match="interrupted"):
        panels.preview(pptx, out, width=800, roundtrip=True)
    assert not out.exists()
    export.complete = True
    assert panels.preview(pptx, out, width=800, roundtrip=True)["page_count"] == 1
    with pytest.raises(ValueError):
        panels.preview(pptx, out, width=800, roundtrip=True)
    assert pptx.read_bytes() == before


def test_preview_mac_converts_target_pixels_to_document_dpi(tmp_path, monkeypatch):
    import figure_panels as panels
    import render_powerpoint

    pptx, _ = artwork(tmp_path)
    monkeypatch.setattr(sys, "platform", "darwin")
    params = {}
    monkeypatch.setattr(
        render_powerpoint, "render", lambda src, out, **kw: params.update(kw)
    )
    panels.preview(pptx, tmp_path / "preview", width=2400)
    expected = round(2400 / (slide_size(pptx, 1)[0] / 914400))
    assert params == {"dpi": expected, "roundtrip": False}


def test_windows_preview_can_export_only_a_selected_slide(tmp_path, monkeypatch):
    import figure_panels as panels

    pptx, _ = artwork(tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")

    def export(source, folder, width, save, *, slides):
        assert slides == (2,)
        (folder / "page-2.png").write_bytes(b"two")
        return {"page_count": 1, "pages": ["page-2.png"]}

    monkeypatch.setattr(panels, "_windows_export", export)
    for slides in ([], [0], [3], [1, 1]):
        with pytest.raises(ValueError, match="slide numbers"):
            panels.preview(pptx, tmp_path / "bad", slides=slides)
    result = panels.preview(pptx, tmp_path / "selected", slides=[2])
    assert result["pages"] == ["page-2.png"]
    assert [p.name for p in (tmp_path / "selected").iterdir()] == ["page-2.png"]


@pytest.mark.parametrize("failure", [None, "second-deck", "source-changed"])
def test_batch_preview_reuses_host_and_publishes_complete_results(
    tmp_path, monkeypatch, failure
):
    from contextlib import contextmanager
    import figure_panels as panels

    base, _ = artwork(tmp_path)
    other = tmp_path / "SI.pptx"
    other.write_bytes(base.read_bytes())
    config = tmp_path / "preview.json"
    config.write_text(
        json.dumps(
            {
                "decks": [
                    {"source": base.name, "slides": [2], "width_px": 1200},
                    {"source": other.name, "slides": [1], "roundtrip": True},
                ]
            }
        ),
        encoding="utf8",
    )
    monkeypatch.setattr(sys, "platform", "win32")
    calls = []
    owned = object()

    @contextmanager
    def session():
        calls.append("open")
        try:
            yield owned
        finally:
            calls.append("close")

    def export(source, folder, width, save, *, slides, app):
        assert app is owned
        calls.append((source.name, width, save, slides))
        if source == other and failure == "second-deck":
            raise RuntimeError("Export failed")
        name = f"page-{slides[0]}.png"
        (folder / name).write_bytes(b"preview")
        if source == other and failure == "source-changed":
            base.write_bytes(base.read_bytes() + b"external change")
        return {"pages": [name], "page_count": 1}

    monkeypatch.setattr("office_session.powerpoint_session", session)
    monkeypatch.setattr(panels, "_windows_export", export)
    output = tmp_path / "batch"
    if failure:
        with pytest.raises(
            (ValueError, RuntimeError), match="during batch|Export failed"
        ):
            panels.preview_batch(config, output)
        assert not output.exists()
    else:
        report = panels.preview_batch(config, output)
        assert [d["directory"] for d in report["decks"]] == ["deck-01", "deck-02"]
        assert (output / "deck-01/page-2.png").read_bytes() == b"preview"
        assert (output / "deck-02/page-1.png").read_bytes() == b"preview"
        assert (
            json.loads((output / "preview.json").read_text(encoding="utf8")) == report
        )
    assert calls == [
        "open",
        (base.name, 1200, False, (2,)),
        (other.name, 2400, True, (1,)),
        "close",
    ]


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize("failure", [None, "export", "cleanup"])
def test_quick_preview_receipt(tmp_path, monkeypatch, capsys, batch, failure):
    from contextlib import contextmanager
    import figure_panels as panels

    base, _ = artwork(tmp_path)
    folder = tmp_path / "quick"
    receipt = folder / "cleanup.json"
    config = tmp_path / "batch.json"
    config.write_text(json.dumps({"decks": [{"source": base.name}]}))
    monkeypatch.setattr(sys, "platform", "win32")
    host = object()
    closed = []

    @contextmanager
    def session():
        try:
            yield host
        finally:
            closed.append(True)
            if failure != "export":
                line = capsys.readouterr().out
                assert line.startswith("READY ")
                assert json.loads(line[6:])["cleanup_file"] == str(receipt)
                assert receipt.read_bytes() == b""
                assert (folder / ("deck-01" if batch else "") / "page-1.png").is_file()
                if failure == "cleanup":
                    raise RuntimeError("cleanup")

    def export(source, out, width, save, *, app):
        assert app is host
        (out / "page-1.png").write_bytes(b"image")
        if failure == "export":
            raise RuntimeError("export")
        return {"pages": ["page-1.png"]}

    monkeypatch.setattr("office_session.powerpoint_session", session)
    monkeypatch.setattr(panels, "_windows_export", export)
    args = (
        config if batch else base,
        folder,
        {} if batch else dict(width=1200, roundtrip=False, slides=None),
    )
    if failure:
        with pytest.raises(RuntimeError, match=failure):
            panels._review_worker(*args)
    else:
        panels._review_worker(*args)
    assert closed == [True]
    if failure == "export":
        assert not folder.exists()
        assert not capsys.readouterr().out
    else:
        result = json.loads(receipt.read_text())
        assert result["cleanup"] == ("failed" if failure else "complete")
        with pytest.raises(FileExistsError):
            panels._review_worker(*args)
