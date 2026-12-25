# SPDX-License-Identifier: MIT
"""Compose a one-page editable graphical abstract from supplied scientific panels."""

from __future__ import annotations

import argparse
import json
import math
from time import perf_counter
from pathlib import Path


def _number(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return float(value)


def _box(value, label):
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError(f"{label} must be [x, y, width, height]")
    box = [_number(item, label) for item in value]
    if box[2] <= 0 or box[3] <= 0:
        raise ValueError(f"{label} must have positive size")
    return box


def _page_box(value, label, page):
    box = _box(value, label)
    if box[0] < 0 or box[1] < 0 or box[0] + box[2] > page[0] or box[1] + box[3] > page[1]:
        raise ValueError(f"{label} exceeds page_mm")
    return box


def _color(value, label):
    if not isinstance(value, str) or len(value.lstrip("#")) != 6:
        raise ValueError(f"{label} must be six-digit RGB")
    value = value.lstrip("#")
    try:
        int(value, 16)
    except ValueError as error:
        raise ValueError(f"{label} must be six-digit RGB") from error
    return value.upper()


def _path(root, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Panel source must be a path")
    path = (root / value).resolve(strict=True)
    if path.is_dir() or not path.is_relative_to(root):
        raise ValueError("Panel source must be a file under the request directory")
    return path


def _source_size(path, kind, slide):
    if kind == "image":
        from PIL import Image

        with Image.open(path) as image:
            return [float(image.width), float(image.height)]
    if kind == "native":
        from figure_panels import slide_size

        return [float(value) for value in slide_size(path, slide)]
    raise ValueError("Panel kind must be image or native")


def _auto_panel_boxes(config, page, panels):
    """Create a deterministic collision-free grid when layout is requested."""
    layout = config.get("layout")
    missing = [index for index, item in enumerate(panels) if "box_mm" not in item]
    if not missing:
        return None
    if layout is None:
        return None
    if not isinstance(layout, dict) or layout.get("mode", "grid") != "grid":
        raise ValueError("layout.mode must be grid")
    if len(missing) != len(panels):
        raise ValueError("grid layout requires box_mm on none of the panels")
    columns = layout.get("columns", math.ceil(math.sqrt(len(panels))))
    if type(columns) is not int or not 1 <= columns <= len(panels):
        raise ValueError("layout.columns must be a positive integer")
    margin = _number(layout.get("margin_mm", 8), "layout.margin_mm")
    gap = _number(layout.get("gap_mm", 4), "layout.gap_mm")
    top = _number(layout.get("top_mm", 20 if config.get("title") or config.get("subtitle") else margin), "layout.top_mm")
    bottom = _number(layout.get("bottom_mm", margin), "layout.bottom_mm")
    if min(margin, gap, top, bottom) < 0:
        raise ValueError("layout spacing must be nonnegative")
    rows = math.ceil(len(panels) / columns)
    width = (page[0] - 2 * margin - (columns - 1) * gap) / columns
    height = (page[1] - top - bottom - (rows - 1) * gap) / rows
    if width <= 0 or height <= 0:
        raise ValueError("layout grid does not fit page_mm")
    return [
        [
            margin + (index % columns) * (width + gap),
            top + (index // columns) * (height + gap),
            width,
            height,
        ]
        for index, item in enumerate(panels)
    ]


def _validate(config, root):
    page = config.get("page_mm", [180, 100])
    if not isinstance(page, list) or len(page) != 2:
        raise ValueError("page_mm must be [width, height]")
    page = [_number(value, "page_mm") for value in page]
    if min(page) <= 0:
        raise ValueError("page_mm must be positive")
    panels = config.get("panels")
    if not isinstance(panels, list) or not panels:
        raise ValueError("Supply at least one panel")
    if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) for item in panels):
        raise ValueError("Each panel needs a unique id")
    auto_boxes = _auto_panel_boxes(config, page, panels)
    seen = set()
    prepared = []
    for index, item in enumerate(panels):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError("Each panel needs a unique id")
        identity = item["id"].strip()
        if not identity or identity in seen:
            raise ValueError("Panel ids must be unique and nonempty")
        seen.add(identity)
        raw_box = auto_boxes[index] if auto_boxes else item.get("box_mm")
        box = _page_box(raw_box, f"{identity}.box_mm", page)
        kind = item.get("kind", "image")
        slide = item.get("slide", 1)
        if kind == "native" and (type(slide) is not int or slide < 1):
            raise ValueError(f"{identity}.slide must be a positive integer")
        source = _path(root, item.get("source"))
        size = _source_size(source, kind, slide)
        prepared.append(
            {
                "id": identity,
                "kind": kind,
                "source": source,
                "slide": slide,
                "size": size,
                "box_mm": box,
                "caption": item.get("caption"),
                "caption_box_mm": _page_box(
                    item["caption_box_mm"], f"{identity}.caption_box_mm", page
                )
                if "caption_box_mm" in item
                else None,
            }
        )
    arrows = config.get("arrows", [])
    if not isinstance(arrows, list):
        raise ValueError("arrows must be a list")
    for arrow in arrows:
        if (
            not isinstance(arrow, dict)
            or arrow.get("from") not in seen
            or arrow.get("to") not in seen
        ):
            raise ValueError("Each arrow must refer to existing panel ids")
        if "label" in arrow and arrow["label"] is not None and not isinstance(arrow["label"], str):
            raise ValueError("arrow.label must be text")
        width = _number(arrow.get("width_pt", 1.5), "arrow.width_pt")
        if not 0 < width <= 20:
            raise ValueError("arrow.width_pt must be in (0, 20]")
        _color(arrow.get("color", "286C75"), "arrow.color")
        if arrow.get("arrowhead", "triangle") not in {"triangle", "stealth", "oval", "diamond", "none"}:
            raise ValueError("arrow.arrowhead is unsupported")
    for key, default, label in (
        ("title_box_mm", [8, 2, page[0] - 16, 9], "title_box_mm"),
        ("subtitle_box_mm", [8, 11, page[0] - 16, 6], "subtitle_box_mm"),
    ):
        if key in config or config.get(label.split("_")[0]):
            _page_box(config.get(key, default), label, page)
    for key in ("title_pt", "subtitle_pt"):
        if key in config and not 1 <= _number(config[key], key) <= 144:
            raise ValueError(f"{key} must be in [1, 144]")
    return page, prepared, arrows


def _text(slide, value, box, *, size, bold=False, color="18212B", name=None):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Mm, Pt

    shape = slide.shapes.add_textbox(*[Mm(v) for v in box])
    if name:
        shape.name = name
    frame = shape.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Mm(0)
    frame.margin_top = frame.margin_bottom = Mm(0)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    run = paragraph.add_run()
    run.text = str(value)
    run.font.name = "Arial"
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)
    return shape


def _scientific_text(slide, value, box, *, size, name, bold=False, color="18212B"):
    from native_scripts import scientific_segments
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Mm, Pt

    shape = slide.shapes.add_textbox(*[Mm(v) for v in box])
    shape.name = name
    frame = shape.text_frame
    frame.clear()
    frame.margin_left = frame.margin_right = Mm(0)
    frame.margin_top = frame.margin_bottom = Mm(0)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.CENTER
    for text, baseline in scientific_segments(str(value)):
        run = paragraph.add_run()
        run.text = text
        run.font.name = "Arial"
        run.font.size = Pt(size * (0.72 if baseline else 1))
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)
        if baseline:
            run._r.get_or_add_rPr().set("baseline", str(baseline))
    return shape


def _arrow(slide, arrow, boxes, index):
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Mm, Pt

    left = boxes[arrow["from"]]
    right = boxes[arrow["to"]]
    x1, y1 = left[0] + left[2], left[1] + left[3] / 2
    x2, y2 = right[0], right[1] + right[3] / 2
    if x2 < x1:
        x1, x2 = left[0] + left[2] / 2, right[0] + right[2] / 2
        y1, y2 = left[1] + left[3], right[1]
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Mm(x1), Mm(y1), Mm(x2), Mm(y2)
    )
    line.name = arrow.get("name", f"Graphical abstract arrow {index}")
    line.line.color.rgb = RGBColor.from_string(_color(arrow.get("color", "286C75"), "arrow.color"))
    line.line.width = Pt(_number(arrow.get("width_pt", 1.5), "arrow.width_pt"))
    # python-pptx does not expose line arrowheads. Add the DrawingML tailEnd
    # directly while keeping the connector a native, editable PowerPoint line.
    ln = line.line._get_or_add_ln()
    for child in tuple(ln):
        if child.tag.endswith("}tailEnd"):
            ln.remove(child)
    tail = OxmlElement("a:tailEnd")
    tail.set("type", arrow.get("arrowhead", "triangle"))
    tail.set("w", "med")
    tail.set("len", "med")
    ln.append(tail)
    if arrow.get("label"):
        mid = [(x1 + x2) / 2 - 10, (y1 + y2) / 2 - 4, 20, 8]
        _scientific_text(slide, arrow["label"], mid, size=8, name=f"{line.name} label")
    return line


def build(config, output):
    """Build a new one-slide abstract without modifying supplied panel files."""
    started = perf_counter()
    config = Path(config).resolve(strict=True)
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    spec = json.loads(config.read_text(encoding="utf-8-sig"))
    page, panels, arrows = _validate(spec, config.parent)
    validated = perf_counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    from figure_panels import assemble

    sheet = {
        "options": {"page": page, "labels": False},
        "layout": {"frames": {item["id"]: item["box_mm"] for item in panels}},
        "panels": [],
    }
    for item in panels:
        row = {
            "id": item["id"],
            "size": item["size"],
            "box_mm": item["box_mm"],
            # origin_layout.geometry() consumes source-coordinate bounds as
            # [left, top, right, bottom]. The page placement remains the
            # [x, y, width, height] frame above.
            "frame": [0.0, 0.0, item["size"][0], item["size"][1]],
            "ink": [0.0, 0.0, item["size"][0], item["size"][1]],
            "_source": str(item["source"]),
        }
        row[item["kind"]] = str(item["source"])
        if item["kind"] == "native":
            row["slide"] = item["slide"]
        sheet["panels"].append(row)
    try:
        assemble(output, [sheet], fresh=True)
        assembled = perf_counter()
        from pptx import Presentation

        deck = Presentation(output)
        slide = deck.slides[0]
        title = spec.get("title")
        if title:
            title_box = _page_box(
                spec.get("title_box_mm", [8, 2, page[0] - 16, 9]),
                "title_box_mm",
                page,
            )
            _scientific_text(
                slide,
                title,
                title_box,
                size=_number(spec.get("title_pt", 18), "title_pt"),
                bold=True,
                name="Graphical abstract title",
            )
        subtitle = spec.get("subtitle")
        if subtitle:
            subtitle_box = _page_box(
                spec.get("subtitle_box_mm", [8, 11, page[0] - 16, 6]),
                "subtitle_box_mm",
                page,
            )
            _scientific_text(
                slide,
                subtitle,
                subtitle_box,
                size=_number(spec.get("subtitle_pt", 9), "subtitle_pt"),
                name="Graphical abstract subtitle",
            )
        boxes = {item["id"]: item["box_mm"] for item in panels}
        for index, arrow in enumerate(arrows, 1):
            _arrow(slide, arrow, boxes, index)
        for item in panels:
            if item["caption"]:
                box = item["caption_box_mm"] or [
                    item["box_mm"][0],
                    item["box_mm"][1] + item["box_mm"][3] + 1,
                    item["box_mm"][2],
                    7,
                ]
                box = _page_box(box, f"{item['id']}.caption_box_mm", page)
                _scientific_text(
                    slide, item["caption"], box, size=8, name=f"{item['id']} caption"
                )
        deck.core_properties.title = spec.get("title", "Graphical abstract")
        deck.core_properties.subject = "Scientific PPT Illustration"
        decorated = perf_counter()
        deck.save(output)
        saved = perf_counter()
    except Exception:
        # The caller owns this newly requested path. Never leave a half-built
        # deliverable behind when assembly or decoration fails.
        output.unlink(missing_ok=True)
        raise
    has_media = bool(slide._element.xpath(".//p:pic | .//a:blipFill | .//p:graphicFrame[not(.//c:chart)]"))
    has_native = bool(slide._element.xpath(".//p:sp[not(p:spPr/a:blipFill)] | .//p:cxnSp | .//c:chart"))
    return {
        "output": str(output),
        "delivery_mode": ("Hybrid" if has_native else "Rendered") if has_media else "Native",
        "native_editability": {
            "title": "editable" if spec.get("title") else "not_present",
            "arrows": "editable" if arrows else "not_present",
            "captions": "editable" if any(item["caption"] for item in panels) else "not_present",
            "panels": "source_native_only" if all(item["kind"] == "native" for item in panels) else "image_objects",
        },
        "rendered_components": [item["id"] for item in panels if item["kind"] == "image"],
        "visual_validation": "not_run",
        "slide": 1,
        "panels": len(panels),
        "native_panels": sum(item["kind"] == "native" for item in panels),
        "arrows": len(arrows),
        "captions": sum(bool(item["caption"]) for item in panels),
        "timing_ms": {
            "validate": round((validated - started) * 1000, 3),
            "assemble": round((assembled - validated) * 1000, 3),
            "decorate": round((decorated - assembled) * 1000, 3),
            "save": round((saved - decorated) * 1000, 3),
            "total": round((saved - started) * 1000, 3),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.config, args.output), ensure_ascii=False))


if __name__ == "__main__":
    main()
