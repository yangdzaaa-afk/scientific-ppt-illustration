# SPDX-License-Identifier: MIT
"""Assemble prepared microscopy, numerical and VTK panels into a new figure bundle."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx_primitives import Canvas, U


def _read(path):
    return json.loads(path.read_text("utf-8-sig"))


def _write(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)


def _render_scene(source, folder):
    from rendered_scientific_3d import render_scientific_3d_png

    spec = _read(source)
    if isinstance(spec, list):
        spec = {"layers": spec}
    options = {
        "width",
        "height",
        "background",
        "transparent",
        "max_faces",
        "camera",
        "lighting",
    }
    if not isinstance(spec, dict) or spec.keys() - options - {
        "layers",
        "title",
        "caption",
    }:
        raise ValueError(
            "Expected layers, optional title/caption and rendering options"
        )
    folder.mkdir()
    image = folder / "scene.png"
    report = render_scientific_3d_png(
        spec["layers"], image, **{k: spec[k] for k in spec.keys() & options}
    )
    report["path"] = image.name
    _write(folder / "scene.json", spec)
    _write(folder / "render.json", report)
    return [
        {
            "id": "scene",
            "image": image.name,
            "title": spec.get("title", source.stem),
            "caption": spec.get("caption", ""),
        }
    ]


def _label(canvas, name, text, *box, size=16, bold=True):
    label = canvas.text(name, text, *box, size=size, bold=bold, text_alignment="center")
    label.text_frame.word_wrap = True
    label.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE


def _picture(canvas, panel, folder, w, h):
    from PIL import Image

    path = folder / panel["image"]
    title = panel.get("title", panel["id"])
    caption = panel.get("caption", "")
    with Image.open(path) as im:
        scale = min(w * 0.94 / im.width, h * (0.77 if caption else 0.85) / im.height)
        width, height = im.width * scale, im.height * scale
    pic = canvas.slide.shapes.add_picture(
        str(path),
        round(U * (w - width) / 2),
        round(U * ((h - height) / 2 + (0 if caption else 0.04 * h))),
        round(U * width),
        round(U * height),
    )
    pic.name = panel["id"] + " / rendered image"
    _label(
        canvas,
        panel["id"] + " / title",
        title,
        0.03 * w,
        0.015 * h,
        0.94 * w,
        0.08 * h,
        size=18,
    )
    if caption:
        _label(
            canvas,
            panel["id"] + " / caption",
            caption,
            0.03 * w,
            0.895 * h,
            0.94 * w,
            0.09 * h,
            size=14,
            bold=False,
        )


def _matrix_bound_labels(low, high, options):
    """Format only the two generated matrix legend numbers, never the field data."""
    from math import isfinite

    bounds = low, high
    exact = tuple(map(str, bounds))
    if not isinstance(options, dict) or options.keys() - {"decimals"}:
        raise ValueError("Only decimals is supported for host-free matrix color scales")
    if "decimals" in options:
        places = options["decimals"]
        if type(places) is not int or not 0 <= places <= 12:
            raise ValueError("Specify 0 to 12 decimal places")
        labels = tuple(format(v, f".{places}f") for v in bounds)
        if low < high and float(labels[0]) >= float(labels[1]):
            raise ValueError("Increase decimals to distinguish the colorbar bounds")
        return labels
    if low == high:
        return exact
    # Measure rounding against the range, not just the size of a large common offset.
    span = high - low
    tolerance = 0.005 * span if isfinite(span) else 0.005 * high - 0.005 * low
    for precision in range(4, 18):
        candidates = tuple(format(v, f".{precision}g") for v in bounds)
        # Leave ordinary, already short numbers alone, including zero and its sign.
        labels = tuple(c if len(c) + 3 < len(e) else e for c, e in zip(candidates, exact))
        numbers = tuple(map(float, labels))
        if numbers[0] < numbers[1] and all(abs(n - v) <= tolerance for n, v in zip(numbers, bounds)):
            return labels
    return exact


def _matrix(canvas, panel, values, info, w, h):
    """Display measured nodes on true coordinates. Leave explicit contour levels to Origin."""
    import numpy as np
    from scalar_fields import ScalarGrid2D, draw_axes, draw_heatmap

    if "levels" in panel or "palette" in panel or values.size > 4900:
        raise ValueError(
            "Use --allow-host for explicit Origin contour scales or large matrices"
        )
    job, result = info["input"], info.get("results", {})
    quantity = result.get("quantity", job.get("quantity", job.get("z", "")))
    unit = job.get("unit", "")
    # Rows of this source field run down from the top-left AFM tile center.
    image_rows = panel["id"] == "Sq" and job.get("mode") == "afm"
    if image_rows:
        quantity, unit = "Sq", job["height_unit"]
    a, b, c, d = panel["xymap"]
    grid = ScalarGrid2D(
        np.linspace(a, b, values.shape[1]).tolist(),
        np.linspace(c, d, values.shape[0]).tolist(),
        values.tolist(),
    )
    left = max(110, 0.20 * w)
    right = w - max(140, 0.23 * w)
    region = {"origin": (left, 0.83 * h), "size": (right - left, 0.65 * h), "y_down": image_rows}
    name = panel["id"]
    title = quantity + (f" ({unit})" if unit else "") if quantity else name
    _label(canvas, name + " / title", title, 0.1 * w, 0.018 * h, 0.8 * w, 0.08 * h)
    bounds = grid.minimum, grid.maximum
    labels = _matrix_bound_labels(*bounds, panel.get("color_scale", job.get("color_scale", {})))
    legend = {f"{name} / colorbar {key}": (str(value), label)
              for key, value, label in zip(("minimum", "maximum"), bounds, labels)}
    heat = draw_heatmap(canvas, name, grid, mode="node", **region)
    # The default colorbar label boxes can extend past narrow microscopy pages.
    for shape in heat.shapes:
        if shape.name in legend:
            exact, label = legend[shape.name]
            if label != exact:
                # Keep the native run/style, and the round-trip value on the label itself.
                shape.text_frame.paragraphs[0].runs[0].text = label
                shape._element.nvSpPr.cNvPr.set("descr", "Unrounded colorbar value: " + exact)
        if shape.has_text_frame and shape.text:
            shape.width = min(shape.width, round((w - 5) * U) - shape.left)
            shape.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    heat.shapes._recalculate_extents()
    canvas.rect(
        name + " / frame", left, 0.18 * h, right - left, 0.65 * h, None, "111111"
    )
    axes = draw_axes(
        canvas,
        name + " / axes",
        grid,
        labels=panel["axes"],
        ticks=(3 if w < 700 else 5, 5),
        **region,
    )
    for shape in axes.shapes:
        if shape.has_text_frame and shape.text:
            shape.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE


def _chart(canvas, panel, names, values, w, h, *, xy_data=None, xy_rowsets=None):
    """Build editable Office charts using the exact column pairs resolved by Origin's reader."""
    from pptx.chart.data import CategoryChartData, XyChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import (
        XL_CHART_TYPE as ChartType,
    )
    from pptx.enum.chart import (
        XL_AXIS_CROSSES,
        XL_MARKER_STYLE,
        XL_TICK_LABEL_POSITION,
        XL_TICK_MARK,
    )
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Pt

    if xy_rowsets is not None and (values is not None or panel.get("column_map")
            or panel["kind"] in ("column","category_line") or len(xy_rowsets) != len(names)-1):
        raise ValueError("Use independent XY rowsets only for separately measured X/Y pairs")
    curves = panel.get("column_map") or [
        {"x": 0, "y": i, "rows": len(values) if xy_rowsets is None else len(xy_rowsets[i-1]), "kind": panel["kind"]}
        for i in range(1, len(names))
    ]
    kinds = {curve["kind"] for curve in curves}
    if len(kinds) != 1 or any(c.get("gaps") or c.get("yerr", -1) != -1 for c in curves):
        raise ValueError("Use --allow-host for mixed plots, gaps or error bars")
    kind = kinds.pop()
    types = {
        "column": ChartType.COLUMN_CLUSTERED,
        "category_line": ChartType.LINE_MARKERS,
        "line_symbol": ChartType.XY_SCATTER_LINES,
        "line": ChartType.XY_SCATTER_LINES_NO_MARKERS,
        "scatter": ChartType.XY_SCATTER,
    }
    categorical=kind in ("column","category_line")
    if xy_data is not None and categorical:
        raise ValueError("An XY workbook cannot back a category chart")
    data = CategoryChartData() if categorical else (XyChartData() if xy_data is None else xy_data)
    for curve in curves:
        x, y = curve["x"], curve["y"]
        name = names[y]
        if name.startswith(("=", "{=")):
            raise ValueError("Series names must be labels")
        if xy_rowsets is None:
            rows = values[: curve["rows"]]
        else:
            rows, y = xy_rowsets[y-1], 1
        if categorical:
            data.categories = rows[:, x].tolist()
            data.add_series(name, rows[:, y].tolist())
        else:
            series = data.add_series(name)
            for row in rows:
                if getattr(data,"explicit_empty_slots",False) and row[x] is None and row[y] is None:
                    series.add_data_point(None,None)  # no source X, Y or invented point here
                else:series.add_data_point(float(row[x]), float(row[y]))
    shape = canvas.slide.shapes.add_chart(
        types[kind],
        round(0.035 * w * U),
        round(0.035 * h * U),
        round(0.93 * w * U),
        round(0.93 * h * U),
        data,
    )
    shape.name = panel["id"]
    chart = shape.chart
    if kind=="category_line" or getattr(data,"explicit_empty_slots",False):
        # Explicit missing measurements are gaps, never implicit zeros.
        plot_chart=chart._chartSpace.chart
        nodes=plot_chart.xpath("./c:dispBlanksAs")
        blank=nodes[0] if nodes else OxmlElement("c:dispBlanksAs")
        if not nodes:plot_chart.insert_element_before(blank,"c:showDLblsOverMax","c:extLst")
        blank.set("val","gap")
    if kind=="category_line":
        from io import BytesIO
        from openpyxl import load_workbook
        native=chart.part.chart_workbook
        book=load_workbook(BytesIO(native.xlsx_part.blob))
        try:
            book.active["A1"]=names[0]
            stream=BytesIO();book.save(stream);native.update_from_xlsx_blob(stream.getvalue())
        finally:book.close()
    chart.font.name = "Arial"
    chart.has_legend = (len(curves) > 1 or getattr(data,"explicit_empty_slots",False)) and panel.get("legend") != "hide"
    style = min(1, w / 900, h / 650)
    if chart.has_legend:
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(22 * style)
    for axis, label, limit in zip(
        (chart.category_axis, chart.value_axis),
        panel["axes"],
        ("xlim", "ylim"),
        strict=True,
    ):
        axis.has_title = True
        axis.axis_title.text_frame.text = label
        axis.axis_title.text_frame.paragraphs[0].font.size = Pt(22 * style)
        axis.tick_labels.font.size = Pt(18 * style)
        axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        if not categorical:
            axis.crosses = XL_AXIS_CROSSES.MINIMUM
        axis.has_major_gridlines = False
        axis.major_tick_mark = XL_TICK_MARK.OUTSIDE
        axis.minor_tick_mark = XL_TICK_MARK.OUTSIDE
        if limit in panel.get("drawing", {}):
            axis.minimum_scale, axis.maximum_scale, axis.major_unit = panel["drawing"][
                limit
            ]
    frame = OxmlElement("c:spPr")
    line = OxmlElement("a:ln")
    line.set("w", str(int(Pt(1.5 * style))))
    fill = OxmlElement("a:solidFill")
    color = OxmlElement("a:srgbClr")
    color.set("val", "111111")
    fill.append(color)
    line.append(fill)
    frame.append(line)
    chart._chartSpace.chart.plotArea.append(frame)
    colors = panel.get("colors") or (
        ["515151", "F14040", "1A6FDF"] if len(curves) > 1 else ["111111"]
    )
    for i, series in enumerate(chart.series):
        rgb = RGBColor.from_string(colors[i % len(colors)].lstrip("#"))
        if kind == "column":
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = rgb
        else:
            series.smooth = False
            if kind != "scatter":
                series.format.line.color.rgb = rgb
                series.format.line.width = Pt(3 * style)
            if kind in ("line_symbol", "scatter", "category_line"):
                series.marker.style = XL_MARKER_STYLE.CIRCLE
                series.marker.size = max(2, round(9 * style))
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = rgb
                series.marker.format.line.color.rgb = rgb
    return shape


def _portable(folder, deck, panels):
    from origin_native import table

    native = folder / "microscopy.pptx"
    if native.exists() and not panels:
        deck.write_bytes(native.read_bytes())
        return
    c = Canvas(950, 675, portable=True)
    if native.exists():
        c.presentation = Presentation(native)
    w, h = c.presentation.slide_width / U, c.presentation.slide_height / U
    for i, p in enumerate(panels):
        if i or native.exists():
            c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        if "image" in p:
            _picture(c, p, folder, w, h)
        else:
            names, values = table(folder / p["source"], p)
            if p.get("kind") == "contour":
                info = (
                    _read(folder / "measurements.json")
                    if native.exists()
                    else _read(folder / "fields.json")[p["id"].lower()]
                )
                _matrix(c, p, values, info, w, h)
            else:
                _chart(c, p, names, values, w, h)
    c.save(deck)


def _origin(folder, stage, panels):
    from origin_figures import build as compile_origin

    recipe = folder / "compose.json"
    if not recipe.exists():
        _write(recipe, {"figures": [{"panels": panels}]})
    compile_origin(recipe, stage)
    index = _read(stage / "index.json")
    if (stage / index["source_base"]).resolve() != folder.resolve():
        raise ValueError("Origin source folder mismatch")
    index["source_base"] = "panels"
    (stage / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), "utf8"
    )


def build(route, source: Path, destination: Path, *, allow_host=False, vtk_pins=None):
    """Publish one new self-contained deck and its intermediate panels, or nothing."""
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    before = sha256(source.read_bytes()).hexdigest()
    if vtk_pins is not None:
        from workflow_engine import _digest
        if (route!="field_panels" or allow_host or vtk_pins.get(source)!=before
                or any(_digest(p)!=h for p,h in vtk_pins.items() if p!=source)):
            raise ValueError("Host-free VTK profile inputs changed before assembly")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "bundle"
        folder = Path(tmp) / "panels"
        if route == "rendered_3d_scene":
            panels = _render_scene(source, folder)
        else:
            if route == "field_panels":
                from visual_fields import run
            elif route == "microscopy":
                from visual_micro import run
            else:
                raise ValueError("Unsupported panel route")
            run(source, folder)
            request = folder / "request.json"
            panels = _read(request)["figures"][0]["panels"] if request.exists() else []
        deck = stage / "figures.pptx"
        native = folder / "microscopy.pptx"
        overviews = []
        if native.exists():
            overviews = [
                {
                    "id": "overview" if i == 1 else f"overview{i}",
                    "native": native.name,
                    "slide": i,
                }
                for i, _ in enumerate(Presentation(native).slides, 1)
            ]
        origin = allow_host is True and any("source" in p for p in panels)
        if origin:
            _origin(folder, stage, overviews + panels)
        else:
            stage.mkdir()
            _portable(folder, deck, panels)
        folder.rename(stage / "panels")
        slides = Presentation(deck).slides
        if not slides or any(not slide.shapes for slide in slides):
            raise ValueError("Expected a nonempty figure on every slide")
        report = {
            "route": route,
            "slides": len(slides),
            "source_sha256": before,
            "figure_sha256": sha256(deck.read_bytes()).hexdigest(),
            "backend": "origin" if origin else "powerpoint_ooxml",
            "host_started": origin,
            "visual_validation": "not_run",
            "editability": "Captions and overlays remain editable. Raster images retain fixed pixels.",
            "panels": [p["id"] for p in overviews + panels],
            "files": sorted(
                p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()
            ),
        }
        if vtk_pins is not None and any(_digest(p)!=h for p,h in vtk_pins.items() if p!=source):
            raise ValueError("VTK mesh changed during assembly")
        if sha256(source.read_bytes()).hexdigest() != before:
            raise ValueError("Panel recipe changed during assembly")
        _write(stage / "assembly.json", report)
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(destination)
        stage.rename(destination)
    return report
