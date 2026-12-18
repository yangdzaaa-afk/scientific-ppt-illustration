# SPDX-License-Identifier: MIT
"""OriginPro operations. Run in a fresh external Python process on trusted sources."""

import csv
import math
import re
import shutil

import numpy as np
from native_scripts import script_char
from origin_package import digest
from PIL import Image


def origin_text(value):
    value = value.replace("_(ECSA)", r"\-(ECSA)")
    text = ""
    previous = None
    for c in value:
        part, level = script_char(c) or (c, None)
        if level != previous:
            if previous:
                text += ")"
            if level:
                text += r"\+(" if level > 0 else r"\-("
        previous = level
        text += part
    return text + (")" if previous else "")


def table(path, item):
    """Read explicit XY or matrix inputs. Never infer physical coordinates."""
    matrix = item.get("kind") == "contour"
    if path.suffix.lower() == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            if "sheet" not in item and len(book.sheetnames) != 1:
                raise ValueError("Select a worksheet")
            rows = list(book[item.get("sheet", book.sheetnames[0])].values)
        finally:
            book.close()
    else:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(
                csv.reader(
                    f,
                    delimiter=item.get(
                        "delimiter",
                        "\t" if path.suffix.lower() in (".tsv", ".txt") else ",",
                    ),
                )
            )
    if not rows:
        raise ValueError("Empty data")
    headers = [] if matrix else rows.pop(0)
    data = np.asarray(rows, dtype=np.float64)
    if data.ndim != 2 or min(data.shape) < 2 or not np.isfinite(data).all():
        raise ValueError(
            "Expected finite rectangular data with at least 2 rows and columns"
        )
    if matrix:
        bounds = item.get("xymap", [])
        if (
            len(bounds) != 4
            or not all(math.isfinite(v) for v in bounds)
            or not (bounds[1] > bounds[0] and bounds[3] > bounds[2])
        ):
            raise ValueError("Supply known X and Y min/max for the matrix")
    elif len(headers) != data.shape[1] or not all(headers):
        raise ValueError("Expected one header for each data column")
    return list(map(str, headers)), data


def style_graph(op, graph, settings):
    """Change only requested properties. Preserve source formatting by default."""
    font = settings.get("font")
    if font and not re.fullmatch(r"[\w .-]+", font):
        raise ValueError("Invalid font family")
    colors = settings.get("colors")
    if colors is not None and (
        not colors or any(not re.fullmatch(r"#[a-fA-F0-9]{6}", c) for c in colors)
    ):
        raise ValueError("Expected hex series colors")
    for layer in graph:
        layer.activate()
        for a in ("x", "y", "x2", "y2"):
            for opt, key in [("tick_pt", "label.pt"), ("axis_pt", "thickness")]:
                if opt in settings:
                    op.lt_exec(f"layer.{a}.{key}={settings[opt]};")
            if font:
                op.lt_exec(f"layer.{a}.label.font=font({font});")
        for name in ("XB", "YL", "XT", "YR"):
            title = layer.label(name)
            if title:
                if font:
                    title.set_int("font", int(op.lt_float(f"font({font})")))
                if "title_pt" in settings:
                    title.set_float("fsize", settings["title_pt"])
        for i, plot in enumerate(layer.plot_list()):
            if colors:
                plot.color = colors[i % len(colors)]
            if "line_pt" in settings:
                plot.set_float("line.width", settings["line_pt"])


def create(op, path, item, opts, preset):
    headers, data = table(path, item)
    kind = item.get("kind", "line")
    op.new()
    if kind == "contour":
        sheet = op.new_sheet("m")
        sheet.from_np(data)
        sheet.xymap = item["xymap"]
        graph = op.new_graph(template=item.get("template", "contour"))
        layer = graph[0]
        plot = layer.add_mplot(sheet, 0, type="contour")
        layer.rescale()
        layer.activate()
        op.lt_exec("spectrum1.title=0;")
        if "levels" in item:
            edges = item["levels"]
            if (
                len(edges) < 2
                or not all(math.isfinite(x) for x in edges)
                or min(np.diff(edges)) <= 0
            ):
                raise ValueError("Provide increasing contour edges")
            plot.zlevels = dict(minors=0, levels=edges)
        if "palette" in item:
            plot.colormap = item["palette"]
        if item.get("fill_only"):
            layer.activate()
            op.lt_exec(
                "layer.cmap.showLines(3);layer.cmap.showLabels(3);layer.cmap.updateScale();"
            )
    else:
        code = {"line": "l", "scatter": "s", "line_symbol": "y", "column": "c"}[kind]
        if "series" in item and len(item["series"]) != data.shape[1] - 1:
            raise ValueError("Expected one series identity per Y column")
        sheet = op.new_sheet()
        sheet.cols = data.shape[1]
        for j, name in enumerate(headers):
            sheet.from_list(
                j, data[:, j].tolist(), lname=origin_text(name), axis="Y" if j else "X"
            )
        graph = op.new_graph(template=item.get("template", "line"))
        layer = graph[0]
        for j in range(1, data.shape[1]):
            layer.add_plot(sheet, j, 0, type=code)
        layer.rescale()
        if "reverse_x" in item:
            if type(item["reverse_x"]) is not bool:
                raise ValueError("reverse_x must be boolean")
            layer.lt_exec(f"layer.x.reverse={int(item['reverse_x'])};")
        if len(headers) > 2:
            layer.lt_exec("legend -r;")
    sheet.get_book().name = "PanelData"
    graph.activate()
    layer.activate()
    titles = item.get("axes", headers if len(headers) == 2 else None)
    if not titles or len(titles) != 2:
        raise ValueError("Specify both axis titles, including known units")
    for name, value in zip(("XB", "YL"), titles):
        axis = layer.label(name)
        if axis is None:
            raise ValueError("Missing axis title in template")
        axis.text = origin_text(value)
    defaults = {}
    if not item.get("template"):
        style = preset.get("style", {})
        for key, source in [
            ("font", "fontFace"),
            ("tick_pt", "tickLabelPt"),
            ("title_pt", "axisTitlePt"),
            ("axis_pt", "axisThicknessPt"),
            ("line_pt", "lineWidthPt"),
        ]:
            if source in style:
                defaults[key] = style[source]
        if kind != "contour" and preset.get("colors"):
            defaults["colors"] = preset["colors"][
                "themePalette" if len(headers) == 2 else "groupCurvePalette"
            ]
    appearance = defaults | opts
    if kind == "contour":
        # A contour's data scale uses a palette, never line-series colors.
        appearance.pop("colors", None)
        appearance.pop("line_pt", None)
    style_graph(op, graph, appearance)
    if item.get("technique") and not item.get("template") and layer.label("Legend"):
        # Prefer an empty upper corner on linear XY graphs. Keep the native legend.
        x0, x1, _ = layer.xlim
        y0, y1, _ = layer.ylim
        if x1 > x0 and y1 > y0:
            x = (data[:, 0] - x0) / (x1 - x0)
            if item.get("reverse_x"):
                x = 1 - x
            high = np.max(data[:, 1:], axis=1) > y0 + 0.75 * (y1 - y0)
            if (high & (x > 0.7)).sum() > (high & (x < 0.3)).sum():
                old = int(op.lt_float("layer.unit"))
                try:
                    op.lt_exec(
                        "layer.unit=1;legend.left=page.width*(layer.left+layer.width*0.03)/100;doc -uw;"
                    )
                finally:
                    op.lt_exec(f"layer.unit={old};")
    return graph


def verify_table(op, src, item):
    _, data = table(src, item)
    matrix = item.get("kind") == "contour"
    sheet = op.find_sheet("m" if matrix else "w", "[PanelData]1")
    if sheet is None:
        raise ValueError("Missing PanelData source sheet")
    if matrix:
        saved = sheet.to_np2d()
        if not np.allclose(sheet.xymap, item["xymap"], rtol=1e-12, atol=1e-12):
            raise ValueError("Changed matrix coordinates")
    else:
        saved = np.column_stack([sheet.to_list(j) for j in range(data.shape[1])])
    if not np.array_equal(saved, data):
        raise ValueError(f"Source data changed: {item['id']}")
    return dict(
        shape=list(data.shape), numbers_sha256=digest(data.astype("<f8").tobytes())
    )


def select_graph(op, name=None):
    graphs = op.graph_list("p")
    matches = [g for g in graphs if not name or g.name == name]
    if len(matches) != 1:
        raise ValueError(f"Choose one Graph from {[g.name for g in graphs]}")
    g = matches[0]
    g.activate()
    g[0].activate()
    return g


def reopen(op, path, name):
    op.new()
    if not op.open(str(path)):
        raise ValueError(f"Cannot open project {path.name}")
    return select_graph(op, name)


def measure(op, graph, image, index=0):
    graph.activate()
    layer = graph[index]
    layer.activate()
    n = op.lt_float
    # Changing units is only used on the working project; restore before copying.
    old = int(n("layer.unit"))
    if old == 7:
        raise ValueError("Select the primary layer instead of a linked layer")
    try:
        op.lt_exec("layer.unit=1;")
        x, y, w, h = [n("layer." + s) / 100 for s in ("left", "top", "width", "height")]
        op.lt_exec("layer.unit=4;")
        layer_mm = [n("layer.width"), n("layer.height")]
    finally:
        op.lt_exec(f"layer.unit={old};doc -uw;")
    graph.save_fig(str(image), width=1300)
    with Image.open(image) as im:
        mask = np.asarray(im.convert("RGB")).min(axis=2) < 225
    yy, xx = np.nonzero(mask)
    if not len(xx):
        raise ValueError("Empty graph")
    ph, pixels = mask.shape
    # Integer raster export dimensions round differently from an OLE page.
    # Use the physical layer for geometry, raster pixels only for ink bounds.
    pw = ph * h / w * layer_mm[0] / layer_mm[1]
    return dict(
        size=[pw, ph],
        frame=[x * pw, y * ph, (x + w) * pw, (y + h) * ph],
        ink=[
            int(xx.min()) * pw / pixels,
            int(yy.min()),
            int(xx.max() + 1) * pw / pixels,
            int(yy.max() + 1),
        ],
        layer_mm=layer_mm,
        tick_pt=min(n("layer.x.label.pt"), n("layer.y.label.pt")),
        native_style=dict(
            tick=[
                (
                    n(f"layer.{axis}.label.font"),
                    n(f"layer.{axis}.label.pt"),
                    n(f"layer.{axis}.thickness"),
                )
                for axis in ("x", "y")
            ],
            titles=[
                (t.get_int("font"), t.get_float("fsize"))
                if (t := layer.label(name))
                else None
                for name in ("XB", "YL")
            ],
            lines=sorted({plot.get_float("line.width") for plot in layer.plot_list()}),
        ),
        reversed_x=bool(n("layer.x.reverse")),
        graph=graph.name,
        plots=[[p.name for p in l.plot_list()] for l in graph],
    )


def reframe(op, graph, ratio):
    """Change the layer, not PPT scaling. Preserve physical margins and layer factor."""
    if len(graph) != 1:
        raise ValueError("Multi-layer reflow needs a matching Origin template")
    graph.activate()
    graph[0].activate()
    n = op.lt_float
    old = int(n("layer.unit"))
    op.lt_exec("layer.unit=4;")
    x, y, w, h, factor = [
        n("layer." + s) for s in ("left", "top", "width", "height", "factor")
    ]
    new = ratio * h
    # Derive page units/mm from this project rather than assuming a printer DPI.
    op.lt_exec("layer.unit=1;")
    scale = n("page.width") * n("layer.width") / 100 / w
    page = round(n("page.width") + (new - w) * scale)
    op.lt_exec(
        f"layer.unit=4;page.kar=0;page.width={page};layer.left={x};layer.top={y};"
        f"layer.width={new};layer.height={h};layer.factor={factor};layer.unit={old};doc -uw;"
    )


def prepare(op, item, source, project, opts, preset):
    raw = source.suffix.lower() not in (".opj", ".opju")
    if raw:
        graph = create(op, source, item, opts, preset)
    else:
        copy = project.with_suffix(source.suffix)
        shutil.copyfile(source, copy)
        graph = reopen(op, copy, item.get("graph"))
        style_graph(op, graph, opts)
    name = graph.name
    if not op.save(str(project)):
        raise ValueError("Origin save failed")
    g = reopen(op, project, name)
    if "series" in item and "colors" in item:
        observed = ["#%02X%02X%02X" % tuple(p.color) for p in g[0].plot_list()]
        if observed != [c.upper() for c in item["colors"]]:
            raise ValueError(f"{item['id']}: Origin series color mismatch")
        item["verified_colors"] = observed
    check = (
        verify_table(op, source, item)
        if raw
        else {"status": "source project, inspect plot ranges"}
    )
    return g, check


def recover_table(op, src, item):
    """For graphs authored here, recover embedded XY datasets or native matrix."""
    _, expected = table(src, item)
    if item.get("kind") == "contour":
        verify_table(op, src, item)
        return op.find_sheet("m", "[PanelData]1").to_np2d()
    from openpyxl.utils import get_column_letter

    sheet = op.find_sheet("w", "[PanelData]1")
    if sheet is None:
        # Origin may store graph datasets without a visible worksheet.
        sheet = op.new_sheet()
        sheet.cols = expected.shape[1]
        for n in range(sheet.cols):
            name = get_column_letter(n + 1)
            sheet.lt_exec(f"col({name})=PanelData_{name};")
    actual = np.column_stack([sheet.to_list(j) for j in range(expected.shape[1])])
    if not np.array_equal(expected, actual):
        raise ValueError(f"Embedded XY mismatch: {item['id']}")
    return actual
