# SPDX-License-Identifier: MIT
"""Native publication exports at explicit physical size. No clipboard or PowerPoint."""

import json
import math
import re
import shutil
import struct
from itertools import zip_longest

from delivery_check import author_emf, author_svg, require
from lxml import etree as ET
from origin_native import select_graph
from origin_projects import number, stage, worksheet_rows, workspace
from PIL import Image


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


def export(source, folder, formats, width_mm, dpi, graph=None, layout=False):
    formats = [s.lower().strip().replace("tiff", "tif") for s in formats]
    if (
        not formats
        or len(set(formats)) != len(formats)
        or set(formats) - {"tif", "png", "pdf", "svg", "emf", "xlsx"}
    ):
        raise ValueError("Invalid formats")
    if dpi not in (300, 600) or layout and graph:
        raise ValueError("Choose 300/600 dpi and one export target")
    width_mm = number(width_mm, 1, 500)
    px = round(width_mm / 25.4 * dpi)
    with workspace(folder) as (op, d):
        if not op.open(str(stage(source, d))):
            raise ValueError("Cannot open project")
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
