# SPDX-License-Identifier: MIT
"""Portable tests for selected PowerPoint print pages and native raster recovery."""

import json
import sys
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pymupdf
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import figure_print
import office_session
from figure_pdf import restore_pictures
from figure_print import print_figures
from paper_pdf_restore import _pixels


def png(color, size=(320, 200), mode="RGB", spot=False):
    img = Image.new(mode, size, color)
    if spot:
        img.paste("cyan", (160, 80, 175, 95))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def make_deck(path, second="blue", *, hidden=True):
    deck = Presentation()
    deck.slide_width = Pt(288)
    deck.slide_height = Pt(144)
    for i, color in enumerate(("red", second, "green")):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_picture(BytesIO(png(color)), Pt(10), Pt(10), Pt(80), Pt(50))
        if i == 2 and hidden:
            slide._element.set("show", "0")
    deck.core_properties.author = "Research team"
    deck.save(path)
    return path


def host_page(color="red", *, x=10, second=None):
    with pymupdf.open() as doc:
        page = doc.new_page(width=288, height=144)
        page.insert_text((10, 95), "0.25", fontsize=8)
        page.draw_line((15, 91), (68, 107), width=0.8)
        page.insert_image((x, 10, x + 80, 60), stream=png(color, (80, 50)))
        if second:
            page.insert_image((110, 10, 190, 60), stream=png(second, (80, 50)))
        # Match Office print output, which uses DeviceRGB for these pictures.
        for xref, *_ in page.get_images():
            doc.xref_set_key(xref, "ColorSpace", "/DeviceRGB")
            doc.xref_set_key(xref, "DecodeParms", "null")
        return doc.tobytes()


@pytest.fixture
def host(monkeypatch):
    calls = []

    @contextmanager
    def fake():
        calls.append("start")
        try:
            yield SimpleNamespace(Version=16)
        finally:
            calls.append("quit")

    def render(app, source, folder, pages, total):
        assert total == 3
        assert source.name == "slides.pptx"
        with ZipFile(source) as z:
            for n, _, _ in pages:
                calls.append(n)
                im = Image.open(BytesIO(z.read(f"ppt/media/image{n}.png")))
                (folder / f"{n}.pdf").write_bytes(host_page(im.getpixel((0, 0))))

    monkeypatch.setattr(figure_print, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(office_session, "powerpoint_session", fake)
    monkeypatch.setattr(figure_print, "_print_pages", render)
    return calls


def test_visible_pages_recover_pixels_and_print_at_actual_size(tmp_path, host):
    source = make_deck(tmp_path / "input.pptx")
    original = source.read_bytes()
    folder = tmp_path / "delivery"
    result = print_figures(source, folder, formats=("pdf", "png", "tiff"), dpi=300)
    assert source.read_bytes() == original
    assert host == ["start", 1, 2, "quit"]
    assert result == {
        "page_count": 2,
        "restored_images": 2,
        "reused": 0,
        "powerpoint_sessions": 1,
    }
    record = json.loads((folder / "print.json").read_text())["pages"][0]
    assert record["width_mm"] == 101.6
    assert record["vector_paths"] == 1 and record["stroke_pt"] == [0.8]
    assert record["text_sizes"] == [{"pt": 8.0, "runs": 1, "numeric": 1}]
    assert record["images"] == [{"pixels": [320, 200], "ppi": [288, 288]}]
    assert not (folder / "page-3.pdf").exists()
    with pymupdf.open(folder / "page-1.pdf") as doc:
        assert doc.metadata["author"] == "Research team"
        assert doc[0].get_text().strip() == "0.25"
        info = doc[0].get_image_info(xrefs=True)[0]
        assert (
            _pixels(doc, info["xref"]).tobytes()
            == Image.open(BytesIO(png("red"))).tobytes()
        )
    for fmt in ["png", "tif"]:
        with Image.open(folder / ("page-1." + fmt)) as rgb:
            assert rgb.size == (1200, 600)
            assert rgb.info["dpi"][0] == pytest.approx(300, abs=0.1)
            assert rgb.getpixel((100, 120)) == (255, 0, 0)
    with pytest.raises(FileExistsError):
        print_figures(source, folder)


def test_selected_hidden_slide_and_keep_host_images(tmp_path, host):
    src = make_deck(tmp_path / "input.pptx")
    folder = tmp_path / "print"
    info = print_figures(src, folder, slides=[3, 1], restore=False)
    assert host == ["start", 3, 1, "quit"]
    assert info["restored_images"] == 0
    rows = json.loads((folder / "print.json").read_text())["pages"]
    assert [r["slide"] for r in rows] == [3, 1]
    assert all(r["images"][0]["pixels"] == [80, 50] for r in rows)


def test_bound_cache_reuses_only_unchanged_pages_and_rechecks_hash(tmp_path, host):
    src = make_deck(tmp_path / "input.pptx")
    first = tmp_path / "first"
    print_figures(src, first)
    host.clear()
    updated = make_deck(tmp_path / "edit.pptx", "yellow")
    second = tmp_path / "second"
    info = print_figures(updated, second, reuse=first)
    assert info["reused"] == 1 and host == ["start", 2, "quit"]
    assert (first / "page-1.pdf").read_bytes() == (second / "page-1.pdf").read_bytes()
    host.clear()
    third = tmp_path / "third"
    info = print_figures(
        updated, third, reuse=second, width_mm=50.8, formats=["pdf", "png"]
    )
    assert info["reused"] == 2 and not host
    row = json.loads((third / "print.json").read_text())["pages"][0]
    assert row["rescaled"] and row["width_mm"] == 50.8
    assert row["text_sizes"][0]["pt"] == 4
    assert row["images"][0]["ppi"] == [576, 576]
    (third / "page-2.pdf").write_bytes(b"changed")
    info = print_figures(updated, tmp_path / "repaired", reuse=third)
    assert info["reused"] == 1 and host == ["start", 2, "quit"]
    host.clear()
    print_figures(updated, tmp_path / "no-originals", reuse=second, restore=False)
    assert host == ["start", 1, 2, "quit"]


@pytest.mark.parametrize(
    "options",
    [
        {"slides": []},
        {"slides": [True]},
        {"slides": [2, 2]},
        {"slides": [4]},
        {"dpi": 72},
        {"formats": []},
        {"formats": ["svg"]},
        {"formats": ["tif", "tiff"]},
        {"width_mm": 0},
        {"width_mm": float("nan")},
        {"restore": "yes"},
    ],
)
def test_invalid_requests_never_launch_host(tmp_path, host, options):
    src = make_deck(tmp_path / "input.pptx")
    with pytest.raises(ValueError):
        print_figures(src, tmp_path / "out", **options)
    assert not host and list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize(
    "case", ["crop", "rotate", "mask", "nearby", "different", "shared", "spot", "twice"]
)
def test_ambiguous_sources_and_local_changes_leave_host_untouched(tmp_path, case):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    src = png(
        "blue" if case == "different" else "red",
        mode="RGBA" if case == "mask" else "RGB",
        spot=case == "spot",
    )
    shape = slide.shapes.add_picture(BytesIO(src), Pt(10), Pt(10), Pt(80), Pt(50))
    if case == "crop":
        shape.crop_left = 0.1
    if case == "rotate":
        shape.rotation = 90
    if case == "twice":
        slide.shapes.add_picture(BytesIO(src), Pt(10), Pt(10), Pt(80), Pt(50))
    path = tmp_path / "a.pptx"
    deck.save(path)
    pdf = host_page(
        x=11 if case == "nearby" else 10, second="red" if case == "shared" else None
    )
    with ZipFile(path) as z:
        data, rows = restore_pictures(pdf, z, "ppt/slides/slide1.xml")
    assert data == pdf
    assert all(r["status"] == "host" and r["reason"] for r in rows)
    if case == "spot":
        assert "Local" in rows[0]["reason"]


def test_mixed_page_keeps_cropped_neighbour_and_vector_path(tmp_path):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(BytesIO(png("red")), Pt(10), Pt(10), Pt(80), Pt(50))
    slide.shapes.add_picture(
        BytesIO(png("blue")), Pt(110), Pt(10), Pt(80), Pt(50)
    ).crop_left = 0.1
    path = tmp_path / "a.pptx"
    deck.save(path)
    pdf = host_page(second="blue")
    with ZipFile(path) as z:
        data, rows = restore_pictures(pdf, z, "ppt/slides/slide1.xml")
    assert [r["status"] for r in rows] == ["original", "host"]
    with (
        pymupdf.open(stream=data, filetype="pdf") as doc,
        pymupdf.open(stream=pdf, filetype="pdf") as before,
    ):
        assert doc[0].get_cdrawings() == before[0].get_cdrawings()
        assert doc[0].read_contents() == before[0].read_contents()
        assert [i["width"] for i in doc[0].get_image_info()] == [320, 80]
        assert len(doc[0].get_images()) == 2


def test_export_refuses_raced_source_and_partial_output(tmp_path, host, monkeypatch):
    src = make_deck(tmp_path / "input.pptx")
    func = figure_print._print_pages

    def concurrent(*args):
        func(*args)
        make_deck(src, "orange")

    monkeypatch.setattr(figure_print, "_print_pages", concurrent)
    with pytest.raises(ValueError, match="changed during export"):
        print_figures(src, tmp_path / "stale")
    assert list(tmp_path.iterdir()) == [src]
    assert host[-1] == "quit"


def test_master_edit_invalidates_cached_pages(tmp_path, host):
    src = make_deck(tmp_path / "input.pptx")
    first = tmp_path / "first"
    print_figures(src, first)
    modified = tmp_path / "modified.pptx"
    with ZipFile(src) as z, ZipFile(modified, "w") as altered:
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename == "ppt/theme/theme1.xml":
                data = data + b" "
            altered.writestr(item, data)
    host.clear()
    print_figures(modified, tmp_path / "second", reuse=first)
    assert host == ["start", 1, 2, "quit"]


def test_explicit_range_and_private_deck_close(tmp_path):
    calls = []

    class Office:
        Count = 3

        def __call__(self, n):
            return SimpleNamespace(SlideID=255 + n)

        def Open(self, path, *options):
            assert options == (True, False, False)
            return self

        def Close(self):
            calls.append("closed")

        def ClearAll(self):
            calls.append("clear")

        def Add(self, a, b):
            assert a == b
            return a

        def ExportAsFixedFormat(self, path, *args):
            assert args[:6] == (2, 2, 0, 1, 1, -1)
            assert args[7] == 4
            calls.append(args[6])

    app = Office()
    app.Presentations = app.Slides = app
    app.PrintOptions = SimpleNamespace(Ranges=app)
    figure_print._print_pages(app, "dummy", tmp_path, [(3, 258, ""), (1, 256, "")], 3)
    assert calls == ["clear", 3, "clear", 1, "closed"]
    with pytest.raises(ValueError, match="identity"):
        figure_print._print_pages(app, "dummy", tmp_path, [(1, 300, "")], 3)
    assert calls[-2:] == ["closed", "closed"]
