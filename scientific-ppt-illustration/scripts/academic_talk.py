# SPDX-License-Identifier: MIT
"""Assemble an authored research talk from traceable scientific panels."""

import argparse
from hashlib import file_digest
from itertools import count
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Mm, Pt

from figure_panels import _copy_origin, _copy_slide, contain
from native_scripts import scientific_segments
from office_output import save, write
from origin_package import scan


def _digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _textbox(slide, name, box, lines, *, size, font, color, bold=False):
    shape = slide.shapes.add_textbox(*map(Mm, box))
    shape.name = name
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    for i, line in enumerate(lines):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.space_after = Pt(size * 0.65)
        for value, level in scientific_segments(line):
            run = para.add_run()
            run.text = value
            run.font.name = font
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = RGBColor.from_string(color)
            if level:
                run._r.get_or_add_rPr().set("baseline", str(level))
    return shape


def _artwork(slide, row, frame, root, decks, origins, sources):
    if not isinstance(row, dict) or not {"id", "source"} <= row.keys() <= {
        "id",
        "source",
        "kind",
        "slide",
        "panel",
        "label",
    }:
        raise ValueError("Use id, source and optional kind, slide, panel or label")
    key = row["id"]
    if (
        not isinstance(key, str)
        or not key
        or any(shape.name == key for shape in slide.shapes)
    ):
        raise ValueError("Provide a distinct artwork name per slide")
    source = (root / row["source"]).resolve(strict=True)
    if source not in sources:
        sources[source] = _digest(source)
    kind = row.get("kind", "image")
    item = {"id": key}
    if kind == "image":
        with Image.open(source) as doc:
            size = doc.size
        placed = contain(size, frame)
        shape = slide.shapes.add_picture(str(source), *map(Mm, placed))
        shape.name = key
    elif kind in {"native", "origin"}:
        if source not in decks:
            decks[source] = Presentation(source)
        donor = decks[source]
        ids = count(slide.shapes._next_shape_id)
        if kind == "origin":
            panel = row.get("panel")
            if source not in origins:
                origins[source] = scan(source)
            if panel not in origins[source]:
                raise ValueError(f"{key}: select an existing slide/Origin panel name")
            origin = origins[source][panel]
            item.update(
                embedded_panel=panel, page_box_mm=contain(origin["box_mm"][2:], frame)
            )
            _copy_origin(
                item, donor.slides[int(panel.split("/", 1)[0]) - 1], slide, ids
            )
            return item["page_box_mm"], origin["contents_sha256"]
        number = row.get("slide", 1)
        if type(number) is not int or not 1 <= number <= len(donor.slides):
            raise ValueError(f"{key}: select an existing slide")
        item["size"] = [donor.slide_width, donor.slide_height]
        placed = item["page_box_mm"] = contain(item["size"], frame)
        _copy_slide(item, donor.slides[number - 1], slide, ids)
    else:
        raise ValueError(
            "Artwork kind must be image, native (including ChemDraw), or origin"
        )
    return placed, None


def _animate(path, schedules):
    from office_session import powerpoint_session

    with powerpoint_session() as app:
        document = app.Presentations.Open(str(path), False, False, False)
        try:
            for number, names in schedules.items():
                slide = document.Slides(number)
                sequence = slide.TimeLine.MainSequence
                for name, trigger in names:
                    shape = slide.Shapes(name)
                    sequence.AddEffect(shape, 1, 0, trigger)  # Appear.
                if sequence.Count < len(names):
                    raise ValueError(
                        f"PowerPoint did not retain slide {number} animation steps"
                    )
                shape = sequence = slide = None
            document.Save()
        finally:
            document.Close()
            shape = sequence = slide = document = None


def build(config, output):
    config = Path(config).resolve(strict=True)
    if Path(output).is_symlink():
        raise FileExistsError(output)
    output = Path(output).resolve()
    if output.suffix.lower() != ".pptx" or output.exists():
        raise ValueError("Use a new PPTX file")
    request = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(request, dict) or request.keys() - {
        "slides",
        "template",
        "master",
        "layout",
        "font",
    }:
        raise ValueError("Provide slides and optional template, layout, or font")
    if not isinstance(request.get("slides"), list) or not request["slides"]:
        raise ValueError("Provide an authored list of slides")
    template = (
        (config.parent / request["template"]).resolve(strict=True)
        if "template" in request
        else None
    )
    sources = {template: _digest(template)} if template else {}
    presentation = Presentation(template) if template else Presentation()
    if not template:
        presentation.slide_width, presentation.slide_height = Mm(338.667), Mm(190.5)
    master = request.get("master", 0)
    if type(master) is not int or not 0 <= master < len(presentation.slide_masters):
        raise ValueError("Select an existing zero-based master")
    layouts = presentation.slide_masters[master].slide_layouts
    index = request.get("layout", 6)
    if type(index) is not int or not 0 <= index < len(layouts):
        raise ValueError("Select an existing zero-based slide layout")
    layout = layouts[index]
    if any(p.placeholder_format.type not in (13, 15, 16) for p in layout.placeholders):
        raise ValueError("Choose a master layout with an empty content area")
    font = request.get("font", "Arial")
    if not isinstance(font, str) or not font.strip():
        raise ValueError("Provide a font family")
    w, h = presentation.slide_width / 36000, presentation.slide_height / 36000
    margin, title_h, bottom = w * 0.05, h * 0.15, h * 0.91
    decks, origins, expected, schedules = {}, {}, {}, {}
    for row in request["slides"]:
        if not isinstance(row, dict) or not {"title"} <= row.keys() <= {
            "title",
            "bullets",
            "artwork",
            "citation",
            "notes",
            "appear",
        }:
            raise ValueError("Each slide needs a title and optional content")
        bullets, art = row.get("bullets", []), row.get("artwork", [])
        citation, notes = row.get("citation", ""), row.get("notes", "")
        if (
            not isinstance(row["title"], str)
            or not row["title"].strip()
            or not isinstance(bullets, list)
            or any(not isinstance(b, str) for b in bullets)
            or not isinstance(art, list)
            or not all(isinstance(v, str) for v in (citation, notes))
        ):
            raise ValueError("Use authored text, bullets and artwork entries")
        slide = presentation.slides.add_slide(layout)
        number = len(presentation.slides)
        _textbox(
            slide,
            "_talk_title",
            (margin, h * 0.045, w - 2 * margin, title_h),
            [row["title"]],
            size=28,
            font=font,
            color="183046",
            bold=True,
        )
        body_y = h * 0.19
        art_left = w * 0.40 if bullets and art else margin
        if bullets:
            width = (art_left if art else w) - 2 * margin
            _textbox(
                slide,
                "_talk_body",
                (margin, body_y, width, bottom - body_y),
                ["• " + b for b in bullets],
                size=18,
                font=font,
                color="263647",
            )
        labels = {}
        if art:
            gap = w * 0.025
            cell = (w - margin - art_left - gap * (len(art) - 1)) / len(art)
            if cell <= 0:
                raise ValueError("Artwork does not fit the available slide width")
            for i, item in enumerate(art):
                label = item.get("label", "") if isinstance(item, dict) else ""
                if not isinstance(label, str):
                    raise ValueError("Use text for an artwork label")
                art_top = body_y + (12 if label else 0)
                box = (art_left + i * (cell + gap), art_top, cell, bottom - art_top)
                placed, digest = _artwork(
                    slide, item, box, config.parent, decks, origins, sources
                )
                if label:
                    x, y, width, _ = placed
                    name = item["id"] + "_label"
                    if any(shape.name == name for shape in slide.shapes):
                        raise ValueError("Artwork label collides with another object")
                    labels[item["id"]] = name
                    _textbox(
                        slide,
                        name,
                        (x, y - 10, width, 8),
                        [label],
                        size=16,
                        font=font,
                        color="183046",
                        bold=True,
                    )
                if digest is not None:
                    expected[f"{number}/{item['id']}"] = digest
        if citation:
            _textbox(
                slide,
                "_talk_citation",
                (margin, h * 0.94, w - 2 * margin, h * 0.05),
                [citation],
                size=9,
                font=font,
                color="495766",
            )
        if notes or citation:
            slide.notes_slide.notes_text_frame.text = "\n".join(
                v for v in (notes, citation) if v
            )
        appear = row.get("appear", [])
        names = [shape.name for shape in slide.shapes]
        if not isinstance(appear, list) or any(
            not isinstance(a, str) or names.count(a) != 1 for a in appear
        ):
            raise ValueError("Choose existing top-level named shapes for appear steps")
        if len(set(appear)) != len(appear):
            raise ValueError("Choose each animation target once")
        if appear:
            steps = []
            for name in appear:
                steps.append((name, 1))
                if name in labels and labels[name] not in appear:
                    steps.append((labels[name], 2))
            schedules[number] = steps
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / "talk.pptx"
        save(presentation, staged, new=template is None, source=template)
        if schedules:
            _animate(staged, schedules)
        if expected:
            actual = scan(staged)
            if any(
                actual.get(key, {}).get("contents_sha256") != digest
                for key, digest in expected.items()
            ):
                raise ValueError("An embedded Origin panel did not round-trip")
        if any(_digest(path) != digest for path, digest in sources.items()):
            raise ValueError("A source file changed during talk assembly")
        write(staged.read_bytes(), output, edited=False)
    return {
        "slides": len(presentation.slides),
        "source_sha256": {str(p): v for p, v in sources.items()},
        "origin_panels": expected,
        "animated_slides": sorted(schedules),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.request, args.output), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
