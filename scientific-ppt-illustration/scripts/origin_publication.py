# SPDX-License-Identifier: MIT
"""Map measured print sizes and export native Origin figures."""

import json
import math
import re
import shutil
import struct
from collections import Counter
from itertools import zip_longest
from pathlib import Path
from statistics import median

from delivery_check import author_emf, author_svg, require
from lxml import etree as ET
from origin_projects import number, stage, worksheet_rows, workspace
from PIL import Image

METRICS = {
    "tick_pt",
    "title_pt",
    "colorbar_pt",
    "axis_pt",
    "line_pt",
    "legend_pt",
    "symbol_pt",
}


def source_data(op, path):
    from openpyxl import Workbook, load_workbook

    book = Workbook()
    book.remove(book.active)
    for i, (name, sheet, labels, formulas, cols) in enumerate(worksheet_rows(op), 1):
        ws = book.create_sheet(f"Data{i}")

        def write(row, values, ws=ws):
            for j, v in enumerate(values, 1):
                if isinstance(v, float) and not math.isfinite(v):
                    continue
                cell = ws.cell(row, j, v)
                if isinstance(v, str):
                    cell.data_type = "s"

        write(1, [name, sheet])
        write(2, labels)
        write(3, formulas)
        for r, values in enumerate(zip_longest(*cols), 4):
            write(r, values)
    if not book.worksheets:
        raise ValueError("No worksheet data")
    from office_output import save

    save(book, path)
    check = load_workbook(path, read_only=True)
    try:
        if check.sheetnames != book.sheetnames:
            raise ValueError("Source Data sheet mismatch")
    finally:
        check.close()


def export_options(formats, width_mm, dpi):
    formats = [s.lower().strip().replace("tiff", "tif") for s in formats]
    if (
        not formats
        or len(set(formats)) != len(formats)
        or set(formats) - {"tif", "png", "pdf", "svg", "emf", "xlsx"}
    ):
        raise ValueError("Invalid formats")
    if dpi not in (300, 600):
        raise ValueError("Choose 300/600 dpi")
    return formats, number(width_mm, 1, 500)


def export(
    source,
    folder,
    formats,
    width_mm,
    dpi,
    graph=None,
    layout=False,
    *,
    session=None,
    active_graph=None,
):
    """Export an Origin graph with normalized physical size and local authorship."""
    formats, width_mm = export_options(formats, width_mm, dpi)
    if (
        layout
        and graph
        or (session is None) != (active_graph is None)
        or active_graph is not None
        and (layout or graph)
    ):
        raise ValueError("Select one export target")
    px = round(width_mm / 25.4 * dpi)
    with workspace(folder, session=session) as (op, d):
        if active_graph is not None:
            g = active_graph
        else:
            if not op.open(str(stage(source, d))):
                raise ValueError("Cannot open project")
            from origin_native import select_graph

            g = None if layout else select_graph(op, graph)
        out = d / "exports"
        out.mkdir()
        report = {}
        for fmt in formats:
            path = out / f"figure.{fmt}"
            if fmt == "xlsx":
                source_data(op, path)
                report[fmt] = {
                    "scope": "all nonempty worksheet columns, including unplotted data"
                }
                continue
            if layout:
                op.lt_exec("win -a FigurePage;")
                if op.get_lt_str("%H") != "FigurePage":
                    raise ValueError("Missing FigurePage layout")
            else:
                g.activate()
            ratio = op.lt_float("page.height") / op.lt_float("page.width")
            if not 0 < ratio < 100 or px * px * ratio > 70000000:
                raise ValueError("Excessive output dimensions")
            op.set_lt_str("spiOut", str(d))
            raster = fmt in ("png", "tif")
            opts = f"tr1.Unit:=2 tr1.Width:={px}" if raster else ""
            op.lt_exec(
                f'expgraph -sw type:={fmt} path:="%(spiOut$)" filename:="native" overwrite:=replace {opts};'
            )
            src = d / f"native.{fmt}"
            if not src.exists() or src.stat().st_size < 64:
                raise ValueError(f"Missing {fmt} export")
            meta = {}
            if raster:
                with Image.open(src) as im:
                    if im.width != px or abs(im.height - px * ratio) > max(
                        3, 0.01 * im.height
                    ):
                        raise ValueError("Origin export size mismatch")
                    rgb = im.convert("RGB")
                from office_output import username
                from PIL.PngImagePlugin import PngInfo

                info = PngInfo()
                info.add_text("Author", username())
                rgb.info.clear()
                rgb.save(
                    path,
                    dpi=(dpi, dpi),
                    **(
                        {"compression": "tiff_lzw", "tiffinfo": {315: username()}}
                        if fmt == "tif"
                        else {"pnginfo": info}
                    ),
                )
                with Image.open(path) as check:
                    if (
                        check.mode != "RGB"
                        or abs(check.info["dpi"][0] - dpi) > 0.1
                        or check.size != rgb.size
                    ):
                        raise ValueError("Raster read-back mismatch")
                    meta.update(
                        pixels=check.size, dpi=dpi, width_mm=check.width / dpi * 25.4
                    )
            elif fmt == "pdf":
                from pypdf import PdfReader, PdfWriter

                writer = PdfWriter()
                page = writer.add_page(PdfReader(src).pages[0])
                page.scale_by(width_mm * 72 / 25.4 / float(page.mediabox.width))
                from office_output import username
                from origin_pdf import improve

                meta["text_mapping"] = improve(writer, page)
                writer.add_metadata(
                    {"/Author": username(), "/Creator": "Origin", "/Producer": "Origin"}
                )
                writer.write(str(path))
                check = PdfReader(path).pages[0]
                meta["width_mm"] = float(check.mediabox.width) * 25.4 / 72
                if abs(meta["width_mm"] - width_mm) > 0.02:
                    raise ValueError("PDF width mismatch")
            elif fmt == "svg":
                root = ET.parse(
                    str(src), ET.XMLParser(resolve_entities=False, no_network=True)
                ).getroot()
                box = list(
                    map(float, re.split(r"[, ]+", root.get("viewBox", "").strip()))
                )
                if len(box) != 4 or min(box[2:]) <= 0:
                    raise ValueError("Missing SVG viewBox")
                author_svg(root, new=True)
                root.set("width", f"{width_mm}mm")
                root.set("height", f"{width_mm * box[3] / box[2]}mm")
                path.write_bytes(
                    ET.tostring(root, encoding="utf-8", xml_declaration=True)
                )
                meta["width_mm"] = width_mm
            else:
                data = src.read_bytes()
                if data[40:44] != b" EMF":
                    raise ValueError("Invalid EMF")
                x, y, r, b = struct.unpack_from("<4i", data, 24)
                if r <= x or b <= y:
                    raise ValueError("Empty EMF frame")
                frame = bytearray(data)
                width = round(width_mm * 100)
                struct.pack_into(
                    "<4i",
                    frame,
                    24,
                    x,
                    y,
                    x + width,
                    y + round(width * (b - y) / (r - x)),
                )
                path.write_bytes(author_emf(frame))
                meta["width_mm"] = width / 100
            report[fmt] = meta
        for fmt in formats:
            check = require(out / f"figure.{fmt}", publication=True)
            report[fmt]["sha256"] = check["sha256"]
            report[fmt]["verified"] = check["scope"]
        (out / "report.json").write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
        )
        shutil.copytree(out, folder)


def ppt_type(panels):
    """Use repeated text in Origin's vector preview, excluding sparse outliers."""
    samples = []
    families = Counter()
    for panel in panels:
        rows = [
            r
            for r in panel.get("fonts", [])
            if 2 <= r.get("pt", 0) <= 72 and r.get("font") and r.get("runs", 0) > 0
        ]
        if not rows:
            continue
        tick = max(rows, key=lambda v: v["runs"])
        if tick["runs"] < 3:
            continue
        families[tick["font"]] += tick["runs"]
        title = [
            r
            for r in rows
            if r["font"] == tick["font"] and 1.04 < r["pt"] / tick["pt"] <= 1.55
        ]
        samples.append(
            (tick["pt"], max(title, key=lambda v: v["runs"])["pt"] if title else None)
        )
    if not samples:
        return {}, None
    ticks = [v for v, _ in samples]
    sizes = {"tick_pt": round(median(ticks), 2)}
    titles = [t for _, t in samples if t is not None]
    if titles:
        sizes["title_pt"] = round(median(titles), 2)
    return sizes, families.most_common(1)[0][0]


def targets(config, sheet, item, *, use_preset=True):
    if (
        "image" in item
        or "native" in item
        or "embedded_panel" in item
        or item.get("template")
        or Path(item.get("source", "")).suffix.lower() in (".opju", ".opj", ".pptx")
    ):
        return {}
    result = dict(config.get("publication_point_defaults", {})) if use_preset else {}
    for layer in (config, sheet):
        for key, value in layer.get("layout_defaults", {}).items():
            if value is not None:
                result.pop(key, None)
    for layer in (config, sheet, item):
        values = layer.get("publication_pt", {})
        if not isinstance(values, dict) or values.keys() - METRICS:
            raise ValueError("publication_pt accepts " + ", ".join(sorted(METRICS)))
        result.update(values)
    # A source setting in any explicit scope takes precedence over inference.
    for layer in (config, sheet):
        for field in ("project", "profile", "journal", "request"):
            for k, v in layer.get(field, {}).items():
                if v is not None:
                    result.pop(k, None)
    for key in ("legend_pt", "symbol_pt"):
        if (
            key in item
            or item.get("kind", "line") not in ("line", "line_symbol", "scatter")
            or item.get("drawing")
        ):
            result.pop(key, None)
    if item.get("legend") == "hide":
        result.pop("legend_pt", None)
    if not any(
        (c.get("kind") or item.get("kind")) in ("scatter", "line_symbol")
        for c in item.get("curves", [{}])
    ):
        result.pop("symbol_pt", None)
    if item.get("kind") != "contour":
        result.pop("colorbar_pt", None)
    if item.get("kind") in ("box", "violin", "raincloud", "ternary", "contour"):
        result.pop("line_pt", None)
    for k, v in result.items():
        if type(v) not in (float, int) or not math.isfinite(v) or v <= 0:
            raise ValueError(f"Invalid final size for {k}")
    return result


def source_points(goals, source_height_mm, frame_height_mm, layer_factor):
    if not all(
        math.isfinite(v) and v > 0
        for v in (source_height_mm, frame_height_mm, layer_factor)
    ):
        raise ValueError(
            "Expected positive graph height, printed frame height and layer factor"
        )
    scale = source_height_mm / (frame_height_mm * layer_factor)
    return {k: round(v * scale, 3) for k, v in goals.items()}


def stored_points(values, *, receipt=None):
    """Representable Origin font sizes (half points) and pen weights (tenths)."""
    result = {}
    for k, v in values.items():
        steps = 10 if k in ("axis_pt", "line_pt") else 2
        result[k] = math.floor(v * steps + 0.5) / steps
        if result[k] <= 0:
            raise ValueError(f"{k} below Origin resolution at this scale")
        if receipt is not None:
            receipt[k] = dict(requested_pt=v, write_pt=result[k], step_pt=1 / steps)
    return result


def apply(op, graph, item, height, *, adjust=False):
    """Make a physical measurement after reframing. Inset axes share source points."""
    from origin_native import style_graph

    goals = item.get("print_targets")
    if not goals or not height:
        return
    layer = graph[0]
    layer.activate()
    old = int(op.lt_float("layer.unit"))
    try:
        op.lt_exec("layer.unit=4;")
        mm = op.lt_float("layer.height")
        factor = op.lt_float("layer.factor")
    finally:
        op.lt_exec(f"layer.unit={old};")
    if adjust:
        mm = item["layer_mm"][1]
    # Publication targets are on the printed page. Preserve the actual source
    # command separately: it may be rescaled again during panel fitting.
    source = source_points(goals, mm, height, factor)
    receipt = item.get("point_storage")
    style = stored_points(source, receipt=receipt)
    if receipt is not None:
        for k in source:
            receipt[k]["print_target_pt"] = goals[k]
    style_graph(op, graph, style)
    if "symbol_pt" in style:
        from origin_series import apply_series

        apply_series(graph[0], item, symbol_pt=style["symbol_pt"])
    item.setdefault("source_points", {}).update(style)
    if "_drawing_style" in item:
        item["_drawing_style"].update(style)
    if item.get("kind") == "ternary":
        from origin_specialty import finish_samples

        finish_samples(op, layer, item, [], style)
    for layer in graph:
        layer.activate()
        if "axis_pt" in style:
            from origin_layers import tick_weights

            tick_weights(layer, item, style | item.get("tick_weights", {}))
        legend = layer.label("Legend")
        if legend and "legend_pt" in style:
            legend.set_float("fsize", style["legend_pt"])
        elif legend and "tick_pt" in style and "legend_pt" not in item:
            legend.set_float("fsize", style["tick_pt"])
    graph[0].activate()


def needs_change(item, height):
    if not item.get("print_targets"):
        return False
    values = source_points(
        item["print_targets"], item["layer_mm"][1], height, item["layer_factor"]
    )
    existing = item.get("source_points", {})
    if stored_points(values) == {k: existing.get(k) for k in values}:
        return False
    return any(
        abs(existing.get(k, 0) - v) > max(0.03, v * 0.004) for k, v in values.items()
    )


def tight_edges(item):
    """Detect ink at the Origin page boundary after sizing text at final scale."""
    if len(item.get("plots", ())) != 1:
        return None
    width, height = item["size"]
    left, top, right, bottom = item["ink"]
    edges = (
        left <= width * 0.002,
        top <= height * 0.002,
        width - right <= width * 0.002,
        height - bottom <= height * 0.002,
    )
    return edges if any(edges) else None


def pad_print_edges(op, graph, edges):
    """Grow the graph page and retain the axes' physical dimensions."""
    graph.activate()
    graph[0].activate()
    n = op.lt_float
    old = int(n("layer.unit"))
    op.lt_exec("layer.unit=4;")
    x, y, w, h, factor = [
        n("layer." + key) for key in ("left", "top", "width", "height", "factor")
    ]
    op.lt_exec("layer.unit=1;")
    page_w, page_h = n("page.width"), n("page.height")
    mm_w = 100 * w / n("layer.width")
    mm_h = 100 * h / n("layer.height")
    left, top, right, bottom = [0.06 if edge else 0 for edge in edges]
    op.lt_exec(
        f"layer.unit=4;page.kar=0;page.width={round(page_w * (1 + left + right))};"
        f"page.height={round(page_h * (1 + top + bottom))};"
        f"layer.left={x + left * mm_w};layer.top={y + top * mm_h};"
        f"layer.width={w};layer.height={h};layer.factor={factor};layer.unit={old};doc -uw;"
    )


def record(item, height):
    scale = height * item["layer_factor"] / item["layer_mm"][1]
    item["final_points"] = {
        k: round(scale * v, 3) for k, v in item.get("source_points", {}).items()
    }
