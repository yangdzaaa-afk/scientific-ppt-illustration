# SPDX-License-Identifier: MIT
"""Targeted cross-document figure updates: one bound target changes, everything else stays byte-identical."""

import json
import posixpath
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.util import Mm, Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from figure_revision import revise  # noqa: E402
from office_pictures import WP  # noqa: E402
from origin_package import A, P, R, digest  # noqa: E402
from panel_refresh import inventory as panel_inventory  # noqa: E402

DOCX_NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _diagram(container, text):
    first, second = [
        container.add_shape(MSO_SHAPE.OVAL, Mm(x), Mm(6), Mm(12), Mm(12))
        for x in (6, 42)
    ]
    first.name, second.name = "feed", "site"
    second.text = text
    second.text_frame.paragraphs[0].font.size = Pt(8)
    arrow = container.add_connector(
        MSO_CONNECTOR.STRAIGHT, Mm(18), Mm(12), Mm(42), Mm(12)
    )
    arrow.name = "transfer"
    arrow.begin_connect(first, 3)
    arrow.end_connect(second, 1)


def _pptx_picture_part(path, slide, name):
    """Resolve the media part and its digest behind one named picture on one slide."""
    with ZipFile(path) as archive:
        root = etree.fromstring(archive.read(f"ppt/slides/slide{slide}.xml"))
        rels = etree.fromstring(
            archive.read(f"ppt/slides/_rels/slide{slide}.xml.rels")
        )
        matches = [
            picture
            for picture in root.iter(P + "pic")
            if picture.find(P + "nvPicPr/" + P + "cNvPr").get("name") == name
        ]
        assert len(matches) == 1, (slide, name, len(matches))
        rid = matches[0].find(P + "blipFill/" + A + "blip").get(R + "embed")
        target = next(link.get("Target") for link in rels if link.get("Id") == rid)
        part = posixpath.normpath(posixpath.join("ppt/slides", target))
        return part, digest(archive.read(part))


def _docx_picture_part(path, name):
    with ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        rels = etree.fromstring(archive.read("word/_rels/document.xml.rels"))
        matches = [
            node for node in root.iter(WP + "docPr") if node.get("name") == name
        ]
        assert len(matches) == 1, (name, len(matches))
        blip = next(matches[0].getparent().iter(A + "blip"))
        rid = blip.get(R + "embed")
        target = next(link.get("Target") for link in rels if link.get("Id") == rid)
        part = "word/" + target
        return part, digest(archive.read(part))


def _docx_picture_extent(path, name):
    with ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
        node = next(n for n in root.iter(WP + "docPr") if n.get("name") == name)
        extent = next(node.getparent().iter(WP + "extent"))
        return extent.get("cx"), extent.get("cy")


def _parts(path):
    with ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _diff(before, after):
    return sorted(
        (before.keys() ^ after.keys())
        | {name for name in before.keys() & after.keys() if before[name] != after[name]}
    )


def _owner_pins(path, slide=1):
    return {
        row["name"]: row["expected_sha256"]
        for row in panel_inventory(path, slide).values()
    }


def _replace_media(path, part, data):
    """Simulate a manual refinement: rewrite one media member in place."""
    from io import BytesIO

    from office_zip import rewrite

    target = Path(path)
    before = target.read_bytes()
    with ZipFile(target) as archive:
        buffer = BytesIO()
        rewrite(archive, buffer, {part: data})
    target.write_bytes(buffer.getvalue())
    assert digest(target.read_bytes()) != digest(before)


def _build(tmp_path):
    """Create a figure deck, a donor, a main text, SI, a shared-media copy and an old talk."""
    colors = {"old": (88, 122, 149), "si": (120, 96, 60), "talk": (60, 110, 90), "logo": (30, 30, 30)}
    for name, color in colors.items():
        size = {"si": (1600, 1200), "talk": (300, 225), "logo": (240, 72)}.get(name, (120, 90))
        Image.new("RGB", size, color).save(tmp_path / f"{name}.png")
    Image.new("RGB", (1200, 900), (200, 80, 40)).save(tmp_path / "new-figure.png")

    donor = Presentation()
    donor.slide_width, donor.slide_height = Mm(60), Mm(28)
    _diagram(donor.slides.add_slide(donor.slide_layouts[6]).shapes, "Ag")
    donor.save(tmp_path / "donor.pptx")

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for i, (name, x) in enumerate((("scheme", 5), ("second", 75))):
        picture = slide.shapes.add_picture(
            str(tmp_path / "old.png"), Mm(x), Mm(20), width=Mm(60)
        )
        picture.name = name
    group = slide.shapes.add_group_shape()
    group.name = "mechanism"
    _diagram(group.shapes, "Cu")
    group.left, group.top = Mm(5), Mm(90)
    note = slide.shapes.add_textbox(Mm(75), Mm(90), Mm(60), Mm(10))
    note.name = "note"
    note.text = "Keep this note"
    old = deck.slides.add_slide(deck.slide_layouts[6])
    old.shapes.add_picture(
        str(tmp_path / "old.png"), Mm(10), Mm(20), width=Mm(50)
    ).name = "second"
    old_note = old.shapes.add_textbox(Mm(10), Mm(80), Mm(60), Mm(10))
    old_note.name = "old_notes"
    old_note.text = "Old slide stays"
    deck.save(tmp_path / "src.pptx")

    main = Document()
    main.add_paragraph("Figure 1 | Overall scheme of the catalyst.")
    figure = main.add_picture(str(tmp_path / "old.png"), width=Mm(140))
    figure._inline.docPr.set("name", "Figure 1")
    logo = main.add_picture(str(tmp_path / "logo.png"), width=Mm(40))
    logo._inline.docPr.set("name", "logo")
    main.add_paragraph("See Figure 1 for details.")
    main.add_paragraph("Figure 2 is unchanged.")
    main.save(tmp_path / "main.docx")

    si = Document()
    si.add_paragraph("Figure S1 | SI scheme.")
    picture = si.add_picture(str(tmp_path / "si.png"), width=Mm(160))
    picture._inline.docPr.set("name", "Figure 1")
    si.save(tmp_path / "SI.docx")

    shared = Document()
    shared.add_paragraph("Figure S2 | Two drawings share one media part.")
    first = shared.add_picture(str(tmp_path / "old.png"), width=Mm(100))
    first._inline.docPr.set("name", "figA")
    second = shared.add_picture(str(tmp_path / "old.png"), width=Mm(60))
    second._inline.docPr.set("name", "figB")
    shared.save(tmp_path / "shared.docx")

    talk = Presentation()
    talk.slides.add_slide(talk.slide_layouts[6]).shapes.add_textbox(
        Mm(10), Mm(10), Mm(80), Mm(10)
    ).text = "Title slide stays"
    second_slide = talk.slides.add_slide(talk.slide_layouts[6])
    second_slide.shapes.add_picture(
        str(tmp_path / "talk.png"), Mm(10), Mm(20), width=Mm(80)
    ).name = "scheme"
    second_slide.shapes.add_textbox(Mm(10), Mm(80), Mm(80), Mm(10)).text = "Older slide"
    third = talk.slides.add_slide(talk.slide_layouts[6])
    third.shapes.add_picture(
        str(tmp_path / "logo.png"), Mm(10), Mm(20), width=Mm(60)
    ).name = "keep"
    third.shapes.add_textbox(Mm(10), Mm(80), Mm(80), Mm(10)).text = "Unrelated slide"
    talk.save(tmp_path / "old-talk.pptx")


def _render(color=(40, 120, 180), size=(1200, 900)):
    def render(source, folder, **options):
        folder.mkdir()
        Image.new("RGB", size, color).save(folder / "page-1.png")
        return {"renderer": "fixture"}

    return render


def _request(tmp_path, **overrides):
    src = tmp_path / "src.pptx"
    pins = _owner_pins(src, 1)
    main_part, main_pin = _docx_picture_part(tmp_path / "main.docx", "Figure 1")
    si_part, si_pin = _docx_picture_part(tmp_path / "SI.docx", "Figure 1")
    shared_part, shared_pin = _docx_picture_part(tmp_path / "shared.docx", "figA")
    talk_part, talk_pin = _pptx_picture_part(tmp_path / "old-talk.pptx", 2, "scheme")
    request = {
        "base": "src.pptx",
        "preview_slide": 1,
        "width_px": 1200,
        "artwork": {
            "1/scheme": {
                "image": "new-figure.png",
                "expected_sha256": pins["scheme"],
            },
            "1/mechanism": {
                "native": "donor.pptx",
                "expected_sha256": pins["mechanism"],
            },
        },
        "documents": {
            "main.docx": {
                "source": "main.docx",
                "image": {"name": "Figure 1", "expected_sha256": main_pin},
                "replacements": [
                    {
                        "find": "Figure 1 | Overall scheme",
                        "replace": "Figure 2 | Overall scheme",
                        "expected": 1,
                    }
                ],
            },
            "SI.docx": {
                "source": "SI.docx",
                "image": {"name": "Figure 1", "expected_sha256": si_pin},
            },
            "talk.pptx": {
                "source": "old-talk.pptx",
                "image": {
                    "slide": 2,
                    "name": "scheme",
                    "expected_sha256": talk_pin,
                },
            },
            "shared.docx": {
                "source": "shared.docx",
                "image": {
                    "name": "figA",
                    "expected_sha256": shared_pin,
                    "isolate": True,
                },
            },
        },
    }
    request.update(overrides)
    return request


def _run(tmp_path, monkeypatch, **overrides):
    monkeypatch.setattr("figure_panels.preview", _render())
    config = tmp_path / "request.json"
    config.write_text(json.dumps(_request(tmp_path, **overrides)), "utf-8")
    output = tmp_path / "revision"
    return revise(config, output), output


def test_one_figure_update_reaches_only_bound_targets(tmp_path, monkeypatch):
    _build(tmp_path)
    report, output = _run(tmp_path, monkeypatch)
    assert sorted(report["documents"]) == ["SI.docx", "main.docx", "shared.docx", "talk.pptx"]
    figure = output / "figure.pptx"
    new_bytes = (output / "figure.png").read_bytes()
    assert report["figure_sha256"] == digest(figure.read_bytes())

    # --- base deck: only the selected picture panel and the selected native panel changed.
    before, after = _parts(tmp_path / "src.pptx"), _parts(figure)
    changed = _diff(before, after)
    assert "ppt/slides/slide1.xml" in changed and "ppt/slides/slide2.xml" not in changed
    assert "ppt/slides/_rels/slide2.xml.rels" not in changed
    pins_before, pins_after = _owner_pins(tmp_path / "src.pptx"), _owner_pins(figure)
    scheme_part, scheme_pin = _pptx_picture_part(figure, 1, "scheme")
    assert pins_after["scheme"] == scheme_pin == digest((tmp_path / "new-figure.png").read_bytes())
    # The same media part was shared with "second"; isolation leaves that occurrence untouched.
    second_part, second_pin = _pptx_picture_part(figure, 1, "second")
    assert second_part == "ppt/media/image1.png"
    assert second_pin == pins_before["second"] and pins_after["second"] == pins_before["second"]
    assert scheme_part != second_part and after[second_part] == before["ppt/media/image1.png"]
    assert after[second_part] == (tmp_path / "old.png").read_bytes()
    assert pins_after["mechanism"] != pins_before["mechanism"]
    note_before = next(s for s in Presentation(tmp_path / "src.pptx").slides[0].shapes if s.name == "note")
    note_after = next(s for s in Presentation(figure).slides[0].shapes if s.name == "note")
    assert note_after._element.xml == note_before._element.xml
    # Slide 2's same-named picture keeps its media and XML.
    assert _pptx_picture_part(figure, 2, "second") == _pptx_picture_part(tmp_path / "src.pptx", 2, "second")
    # The native panel keeps its outer identity and position, and gains the donor drawing.
    old_group = next(s for s in Presentation(tmp_path / "src.pptx").slides[0].shapes if s.name == "mechanism")
    new_group = next(s for s in Presentation(figure).slides[0].shapes if s.name == "mechanism")
    assert (old_group.shape_id, old_group.left, old_group.top, old_group.width, old_group.height) == (
        new_group.shape_id,
        new_group.left,
        new_group.top,
        new_group.width,
        new_group.height,
    )
    assert new_group.shapes[1].text == "Ag"
    assert new_group.shapes[1].text != old_group.shapes[1].text
    untouched = {
        "ppt/slides/slide2.xml",
        "ppt/slides/_rels/slide2.xml.rels",
        "ppt/presentation.xml",
        "docProps/app.xml",
        "ppt/theme/theme1.xml",
    }
    assert all(after[name] == before[name] for name in untouched)

    # --- main text: figure image refreshed, caption numbering replaced, logo and prose untouched.
    main_before, main_after = _parts(tmp_path / "main.docx"), _parts(output / "main.docx")
    part, pin = _docx_picture_part(output / "main.docx", "Figure 1")
    assert main_after[part] == new_bytes
    assert pin == digest(new_bytes)
    assert _docx_picture_extent(output / "main.docx", "Figure 1") == _docx_picture_extent(
        tmp_path / "main.docx", "Figure 1"
    )
    logo_part, logo_pin = _docx_picture_part(output / "main.docx", "logo")
    assert main_after[logo_part] == main_before[logo_part] == (tmp_path / "logo.png").read_bytes()
    assert logo_pin == _docx_picture_part(tmp_path / "main.docx", "logo")[1]
    text = "\n".join(
        "".join(p.itertext())
        for p in etree.fromstring(main_after["word/document.xml"]).iter("{%s}p" % DOCX_NS["w"])
    )
    assert "Figure 2 | Overall scheme of the catalyst." in text
    assert "See Figure 1 for details." in text
    assert "Figure 2 is unchanged." in text
    main_changed = _diff(main_before, main_after)
    assert report["documents"]["main.docx"]["changed_parts"] == main_changed
    assert set(main_changed) == {part, "word/document.xml", "docProps/core.xml"}
    for name in ("word/styles.xml", "word/settings.xml", "word/fontTable.xml", "word/theme/theme1.xml"):
        assert main_after[name] == main_before[name]

    # --- SI: a different-resolution copy of the same-named figure is updated from its own pin.
    si_before, si_after = _parts(tmp_path / "SI.docx"), _parts(output / "SI.docx")
    si_part_out, si_pin_out = _docx_picture_part(output / "SI.docx", "Figure 1")
    assert si_after[si_part_out] == new_bytes and si_pin_out == digest(new_bytes)
    assert _docx_picture_extent(output / "SI.docx", "Figure 1") == _docx_picture_extent(
        tmp_path / "SI.docx", "Figure 1"
    )
    assert set(_diff(si_before, si_after)) == {si_part_out, "docProps/core.xml"}
    assert report["documents"]["SI.docx"]["changed_parts"] == _diff(si_before, si_after)

    # --- older talk: only the bound picture on slide 2 changes; other slides and media stay.
    talk_before, talk_after = _parts(tmp_path / "old-talk.pptx"), _parts(output / "talk.pptx")
    talk_changed = _diff(talk_before, talk_after)
    assert set(talk_changed) == {"ppt/media/image1.png", "docProps/core.xml"}
    assert report["documents"]["talk.pptx"]["changed_parts"] == talk_changed
    for stable in ("ppt/slides/slide1.xml", "ppt/slides/slide2.xml", "ppt/slides/slide3.xml", "ppt/presentation.xml"):
        assert talk_after[stable] == talk_before[stable]
    assert _pptx_picture_part(output / "talk.pptx", 3, "keep") == _pptx_picture_part(
        tmp_path / "old-talk.pptx", 3, "keep"
    )
    assert _pptx_picture_part(output / "talk.pptx", 2, "scheme")[1] == digest(new_bytes)

    # --- shared media: only figA is forked; figB keeps the original media part and bytes.
    shared_before, shared_after = _parts(tmp_path / "shared.docx"), _parts(output / "shared.docx")
    fig_a, pin_a = _docx_picture_part(output / "shared.docx", "figA")
    fig_b, pin_b = _docx_picture_part(output / "shared.docx", "figB")
    assert fig_a != fig_b
    assert shared_after[fig_a] == new_bytes and pin_a == digest(new_bytes)
    assert fig_b == "word/media/image1.png"
    assert shared_after[fig_b] == shared_before[fig_b] == (tmp_path / "old.png").read_bytes()
    assert pin_b == _docx_picture_part(tmp_path / "shared.docx", "figB")[1]
    shared_changed = _diff(shared_before, shared_after)
    assert report["documents"]["shared.docx"]["changed_parts"] == shared_changed
    assert set(shared_changed) == {
        "word/document.xml",
        "word/_rels/document.xml.rels",
        "docProps/core.xml",
        fig_a,
    }
    assert report["documents"]["main.docx"]["output"] == "main.docx"
    assert report["artwork"]["1/scheme"] == {
        "kind": "image",
        "before": _owner_pins(tmp_path / "src.pptx")["scheme"],
        "source_sha256": digest((tmp_path / "new-figure.png").read_bytes()),
    }
    assert (output / "revision.json").exists()


def test_stale_pin_after_manual_refinement_is_refused(tmp_path, monkeypatch):
    _build(tmp_path)
    # Bindings are registered against the original documents before any manual work.
    request = _request(tmp_path)
    _, old_pin = _docx_picture_part(tmp_path / "main.docx", "Figure 1")
    # The author manually refines the main-text figure after the binding was registered.
    manual = tmp_path / "manual"
    manual.mkdir()
    for path in tmp_path.glob("*"):
        if path.is_file():
            (manual / path.name).write_bytes(path.read_bytes())
    main_part, _ = _docx_picture_part(manual / "main.docx", "Figure 1")
    Image.new("RGB", (600, 450), (10, 200, 10)).save(manual / "refined.png")
    _replace_media(manual / "main.docx", main_part, (manual / "refined.png").read_bytes())
    monkeypatch.setattr("figure_panels.preview", _render())
    config = manual / "request.json"
    config.write_text(json.dumps(request), "utf-8")
    with pytest.raises(ValueError, match="fingerprint changed"):
        revise(config, manual / "revision")
    assert not (manual / "revision").exists()
    assert _docx_picture_part(manual / "main.docx", "Figure 1")[1] != old_pin


def test_shared_media_without_isolate_is_refused(tmp_path, monkeypatch):
    _build(tmp_path)
    request = _request(tmp_path)
    request["documents"]["shared.docx"]["image"].pop("isolate")
    monkeypatch.setattr("figure_panels.preview", _render())
    config = tmp_path / "request.json"
    config.write_text(json.dumps(request), "utf-8")
    with pytest.raises(ValueError, match="expected one picture reference"):
        revise(config, tmp_path / "revision")
    assert not (tmp_path / "revision").exists()


def test_aspect_change_is_refused_unless_the_frame_is_refit(tmp_path, monkeypatch):
    _build(tmp_path)
    # A 16:9 render no longer matches the 4:3 frames of the bound manuscript copies.
    monkeypatch.setattr("figure_panels.preview", _render(size=(1600, 900)))
    config = tmp_path / "request.json"
    config.write_text(json.dumps(_request(tmp_path)), "utf-8")
    with pytest.raises(ValueError, match="aspect changed"):
        revise(config, tmp_path / "revision")
    assert not (tmp_path / "revision").exists()


@pytest.mark.parametrize("owner", ["~$main.docx", "~$in.docx"])
def test_open_office_document_is_refused_before_any_write(tmp_path, monkeypatch, owner):
    _build(tmp_path)
    lock = tmp_path / owner
    lock.write_bytes(b"owner")
    monkeypatch.setattr("figure_panels.preview", _render())
    config = tmp_path / "request.json"
    config.write_text(json.dumps(_request(tmp_path)), "utf-8")
    with pytest.raises(ValueError, match="Close the open Office document"):
        revise(config, tmp_path / "revision")
    assert not (tmp_path / "revision").exists()
    # Closing the document (removing the owner file) lets the same request proceed.
    lock.unlink()
    report = revise(config, tmp_path / "revision")
    assert set(report["documents"]) == {"SI.docx", "main.docx", "shared.docx", "talk.pptx"}


def test_existing_output_directory_is_never_overwritten(tmp_path, monkeypatch):
    _build(tmp_path)
    monkeypatch.setattr("figure_panels.preview", _render())
    config = tmp_path / "request.json"
    config.write_text(json.dumps(_request(tmp_path)), "utf-8")
    output = tmp_path / "revision"
    output.mkdir()
    marker = output / "manual.txt"
    marker.write_text("keep", "utf-8")
    with pytest.raises(FileExistsError):
        revise(config, output)
    assert marker.read_text("utf-8") == "keep"
    assert not (output / "figure.pptx").exists()


def test_cropped_docx_picture_keeps_its_crop_rectangle(tmp_path, monkeypatch):
    _build(tmp_path)
    # Add a crop to the main-text figure while keeping the stored 4:3 media.
    main = tmp_path / "main.docx"
    with ZipFile(main) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    root = etree.fromstring(parts["word/document.xml"])
    blip = next(root.iter(A + "blip"))
    fill = blip.getparent()
    crop = etree.Element(A + "srcRect", l="10000", t="5000", r="10000", b="5000")
    fill.insert(1, crop)
    parts["word/document.xml"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    from io import BytesIO

    from office_zip import rewrite

    with ZipFile(main) as archive:
        buffer = BytesIO()
        rewrite(archive, buffer, {"word/document.xml": parts["word/document.xml"]})
    main.write_bytes(buffer.getvalue())
    report, output = _run(tmp_path, monkeypatch)
    assert report["documents"]["main.docx"]["changed_parts"]
    with ZipFile(output / "main.docx") as archive:
        after = etree.fromstring(archive.read("word/document.xml"))
    crops = list(after.iter(A + "srcRect"))
    assert [(c.get("l"), c.get("t"), c.get("r"), c.get("b")) for c in crops] == [
        ("10000", "5000", "10000", "5000")
    ]
    part, pin = _docx_picture_part(output / "main.docx", "Figure 1")
    assert pin == digest((output / "figure.png").read_bytes())
