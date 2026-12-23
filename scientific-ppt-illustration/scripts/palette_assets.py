# SPDX-License-Identifier: MIT
"""Export a reviewed semantic palette to selected portable formats."""

import csv
import json
import re
from io import BytesIO, StringIO
from pathlib import Path
from struct import pack

from semantic_palette import (
    _rgb,
    contrast_ratio,
    load_palette,
    origin_series_styles,
    simulate_color,
)

NAMES = {
    "json": "palette.json",
    "csv": "palette.csv",
    "css": "palette.css",
    "ase": "palette.ase",
    "pal": "palette.pal",
    "style": "figure-style.json",
    "png": "palette.png",
    "pdf": "palette-preview.pdf",
    "pptx": "paper-theme.pptx",
}


def _json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def _ase(rows):
    # ASE 1.0, big-endian RGB float triples and normal (non-spot) swatches.
    output = bytearray(pack(">4sHHI", b"ASEF", 1, 0, len(rows)))
    for row in rows:
        name = (row["id"] + "\0").encode("utf-16-be")
        units = len(name) // 2
        if units > 65535 or "\0" in row["id"]:
            raise ValueError("Invalid ASE swatch name")
        rgb = [v / 255 for v in _rgb(row["color"])]
        block = pack(">H", units) + name + pack(">4sfffH", b"RGB ", *rgb, 2)
        output.extend(pack(">HI", 1, len(block)) + block)
    return bytes(output)


def _pal(rows):
    # Windows RIFF PAL, LOGPALETTE v3.00 and an RGB0 PALETTEENTRY per color.
    if len(rows) > 256:
        raise ValueError(
            "RIFF PAL supports up to 256 entries. Select ASE for a larger palette."
        )
    data = pack("<HH", 0x300, len(rows)) + b"".join(
        bytes((*_rgb(row["color"]), 0)) for row in rows
    )
    return pack("<4sI8sI", b"RIFF", len(data) + 12, b"PAL data", len(data)) + data


def _csv(rows):
    buf = StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    keys = "id color marker line_style role scale_type confidence source".split()
    writer.writerow(["entity_id", *keys[1:]])
    writer.writerows([row[key] for key in keys] for row in rows)
    return buf.getvalue().encode()


def _style(result, rows, preset, column):
    from publication_styles import load

    return _json(
        {
            "schema": "scientific-ppt-figure-style-v1",
            "background": result["background"],
            "defaults": load(preset, column),
            "origin_request": {
                "publication_style": preset,
                "publication_column": column,
                "series_colors": result["colors"],
                "series_styles": origin_series_styles(result),
            },
            "legend_order": [row["id"] for row in rows],
            "encodings": result["encodings"],
            "theme_accents": {
                f"accent{i}": row["id"] for i, row in enumerate(rows[:6], 1)
            },
            "css_variables": {row["id"]: row["variable"] for row in rows},
        }
    )


def _theme(rows, background):
    from academic_talk import _textbox
    from native_scripts import A
    from office_output import package, serialize, xml
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.dml import MSO_LINE_DASH_STYLE as Dash
    from pptx.enum.dml import MSO_THEME_COLOR as Theme
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.enum.shapes import MSO_SHAPE as Shape
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Pt

    doc = Presentation()
    doc.slide_width = Pt(720)
    doc.slide_height = Pt(132 + 50 * min(len(rows), 8))
    theme = doc.slide_master.part.part_related_by(RT.THEME)
    tree = xml(theme.blob)
    scheme = tree.find(f"{A}themeElements/{A}clrScheme")
    scheme.set("name", "Scientific palette")
    for n, row in enumerate(rows[:6], 1):
        scheme.find(f"{A}accent{n}/{A}srgbClr").set("val", row["color"][1:])
    theme.blob = serialize(tree)
    markers = {
        "circle": Shape.OVAL,
        "square": Shape.RECTANGLE,
        "triangle": Shape.ISOSCELES_TRIANGLE,
        "diamond": Shape.DIAMOND,
        "plus": Shape.CROSS,
        "cross": Shape.MATH_MULTIPLY,
        "hexagon": Shape.HEXAGON,
        "star": Shape.STAR_5_POINT,
    }
    dashes = {
        "solid": Dash.SOLID,
        "dash": Dash.DASH,
        "dot": Dash.ROUND_DOT,
        "dashdot": Dash.DASH_DOT,
    }

    def label(name, x, y, width, value, size=13, bold=False):
        box = [v * 25.4 / 72 for v in (x, y, width, 1.5 * size)]
        _textbox(
            slide,
            name,
            box,
            [value],
            size=size,
            font="Arial",
            color="1B3448",
            bold=bold,
        )

    def paint(color, index, value):
        if index < 6:
            color.theme_color = Theme[f"ACCENT_{index + 1}"]
        else:
            color.rgb = RGBColor.from_string(value[1:])

    for index, row in enumerate(rows):
        if index % 8 == 0:
            slide = doc.slides.add_slide(doc.slide_layouts[6])
            label("title", 30, 20, 600, "Scientific palette", 24, True)
            label("page", 626, 28, 80, f"{index // 8 + 1} / {(len(rows) + 7) // 8}", 12)
            for x, title in (
                (30, "Entity"),
                (275, "Swatch"),
                (400, "sRGB"),
                (490, "Series"),
                (610, "Binding"),
            ):
                label("column-" + title, x, 66, 94, title, 11, True)

        identity, color = row["id"], row["color"]
        y = 93 + 50 * (index % 8)
        label(
            f"entity-{identity}",
            30,
            y + 7,
            235,
            identity,
            min(15, 232 / len(identity)),
            True,
        )
        label(f"rgb-{identity}", 400, y + 7, 84, color)
        label(
            f"binding-{identity}",
            610,
            y + 7,
            88,
            f"Accent {index + 1}" if index < 6 else "RGB",
        )
        pad = slide.shapes.add_shape(Shape.RECTANGLE, Pt(485), Pt(y), Pt(100), Pt(34))
        pad.name = f"background-{identity}"
        pad.fill.solid()
        pad.fill.fore_color.rgb = RGBColor.from_string(background[1:])
        pad.line.fill.background()
        swatch = slide.shapes.add_shape(
            Shape.RECTANGLE, Pt(275), Pt(y), Pt(101), Pt(34)
        )
        swatch.name = f"swatch-{identity}"
        swatch.fill.solid()
        paint(swatch.fill.fore_color, index, color)
        swatch.line.color.rgb = RGBColor.from_string("D5DDE1")
        swatch.line.width = Pt(0.5)
        if row["line_style"] in dashes:
            line = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT, Pt(491), Pt(y + 17), Pt(579), Pt(y + 17)
            )
            line.name = f"line-{identity}"
            line.line.width = Pt(2.5)
            line.line.dash_style = dashes[row["line_style"]]
            paint(line.line.color, index, color)
        if row["marker"] in markers:
            mark = slide.shapes.add_shape(
                markers[row["marker"]], Pt(528), Pt(y + 10), Pt(14), Pt(14)
            )
            mark.name = f"marker-{identity}"
            mark.fill.solid()
            paint(mark.fill.fore_color, index, color)
            mark.line.fill.background()
    for page in doc.slides:
        for shape in page.shapes:
            shape.shadow.inherit = False
    data = BytesIO()
    doc.save(data)
    return package(data.getvalue(), new=True)


def _preview(rows, background, paths):
    try:
        import pymupdf as pdf
    except ImportError as error:
        raise ImportError(
            "Palette previews require optional requirements-pdf-style.txt"
        ) from error

    modes = ["normal", "gray", "protan", "deutan", "tritan"]
    font, bold = pdf.Font("helv"), pdf.Font("hebo")
    ink = (0.095, 0.19, 0.28)
    muted = (0.29, 0.37, 0.45)

    def rgb(value):
        return tuple(v / 255 for v in _rgb(value))

    def text(x, y, value, size=11, face=font, color=ink, width=160):
        writer = pdf.TextWriter(page.rect)
        size = min(size, width / max(0.1, face.text_length(value, fontsize=1)))
        writer.append((x, y), value, font=face, fontsize=size)
        writer.write_text(page, color=color)

    with pdf.open() as doc:
        for start in range(0, len(rows), 12):
            group = rows[start : start + 12]
            page = doc.new_page(width=700, height=145 + 48 * len(group))
            text(26, 40, "Palette proof", 23, bold)
            text(509, 36, f"BACKGROUND   {background}", 10, bold, muted)
            text(
                26,
                63,
                "Contrast uses the original sRGB swatch and the specified background.",
                11,
                font,
                muted,
                600,
            )
            text(26, 93, "ENTITY   /   sRGB", 10, bold, muted)
            for j, mode in enumerate(modes):
                text(214 + 94 * j, 93, mode.upper(), 10, bold, muted)
            for i, row in enumerate(group):
                y = 102 + 48 * i
                text(26, y + 15, row["id"], 13, bold, width=174)
                ratio = contrast_ratio(row["color"], background)
                text(26, y + 32, f"{row['color']}     {ratio:.2f} : 1", 10, font, muted)
                for j, mode in enumerate(modes):
                    x = 214 + 94 * j
                    page.draw_rect(
                        (x, y, x + 85, y + 38),
                        color=(0.82, 0.85, 0.88),
                        width=0.5,
                        fill=rgb(simulate_color(background, mode)),
                    )
                    page.draw_rect(
                        (x + 4, y + 4, x + 81, y + 34),
                        color=None,
                        fill=rgb(simulate_color(row["color"], mode)),
                    )
            text(
                26,
                page.rect.height - 17,
                "Machado simulations at full severity   /   Screen preview only",
                9,
                font,
                muted,
                545,
            )
            text(
                616,
                page.rect.height - 17,
                f"{start // 12 + 1} / {(len(rows) + 11) // 12}",
                9,
                bold,
                muted,
            )
        if "png" in paths:
            from PIL import Image

            card = Image.new(
                "RGB", (1400, sum(int(page.rect.height) * 2 for page in doc)), "white"
            )
            y = 0
            for page in doc:
                pix = page.get_pixmap(matrix=pdf.Matrix(2, 2))
                card.paste(
                    Image.frombytes("RGB", (pix.width, pix.height), pix.samples), (0, y)
                )
                y += pix.height
            buf = BytesIO()
            card.save(buf, format="PNG", dpi=(144, 144))
            yield "png", buf.getvalue()
        if "pdf" in paths:
            doc.subset_fonts()
            yield "pdf", doc.tobytes(garbage=4, deflate=True)


def export(result, directory, formats, preset, column, output):
    result = load_palette(result)
    if isinstance(formats, str):
        formats = (formats,)
    formats = tuple(formats)
    if formats == ("all",):
        formats = NAMES
    if not formats or set(formats) - NAMES.keys():
        raise ValueError(
            "Select one or more formats from " + ", ".join(NAMES) + " or use all"
        )
    paths = {kind: Path(directory) / NAMES[kind] for kind in formats}
    if output is not None:
        for kind, path in paths.items():
            if kind != "json" and path.resolve() == Path(output).resolve():
                raise ValueError("Manifest path conflicts with a palette asset")
        if "json" not in paths or paths["json"].resolve() != Path(output).resolve():
            paths["manifest"] = Path(output)
    for path in paths.values():
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    if not result.get("entities") or not result.get("encodings"):
        raise ValueError(
            "Export requires a planned palette including entities and encodings"
        )
    rows, used = [], set()
    for entity in result["entities"]:
        identity = entity["id"]
        if any(ord(c) < 32 for c in identity):
            raise ValueError("Use single-line palette IDs")
        encoding = result["encodings"].get(identity, {})
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", identity).strip("-").lower() or "entity"
        suffix = 1
        variable = "--scientific-" + slug
        while variable in used:
            suffix += 1
            variable = f"--scientific-{slug}-{suffix}"
        used.add(variable)
        rows.append(
            {
                **entity,
                "marker": encoding.get("marker", "none"),
                "line_style": encoding.get("line_style", "none"),
                "color": result["colors"][identity],
                "variable": variable,
            }
        )

    css = (
        ":root {\n"
        + "".join(f"  {r['variable']}: {r['color']};\n" for r in rows)
        + "}\n"
    )
    produce = {
        "json": lambda: _json(result),
        "manifest": lambda: _json(result),
        "css": lambda: css.encode(),
        "csv": lambda: _csv(rows),
        "ase": lambda: _ase(rows),
        "pal": lambda: _pal(rows),
        "style": lambda: _style(result, rows, preset, column),
        "pptx": lambda: _theme(rows, result["background"]),
    }
    files = {kind: produce[kind]() for kind in paths if kind in produce}
    if {"png", "pdf"} & paths.keys():
        files.update(_preview(rows, result["background"], paths))

    created = []
    try:
        for kind, path in paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created.append(path)
                stream.write(files[kind])
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return [str(path) for path in paths.values()]
