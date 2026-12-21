# SPDX-License-Identifier: MIT
"""Translate a bounded MM_TEXT EMF subset to editable PowerPoint paths via SVG."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import calcsize, iter_unpack, unpack, unpack_from, pack
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import Element, SubElement, tostring

from svg_import import import_svg, MAX_BYTES


STOCK = {
    0x80000000: ("brush", "#ffffff"),
    0x80000004: ("brush", "#000000"),
    0x80000005: ("brush", "none"),
    0x80000006: ("pen", "#ffffff", 1),
    0x80000007: ("pen", "#000000", 1),
    0x80000008: ("pen", "none", 1),
}


def _records(data):
    if not isinstance(data, bytes) or not 108 <= len(data) <= MAX_BYTES:
        raise ValueError("Use a bounded EMF byte stream")
    kind, size = unpack_from("<II", data)
    magic, version, nbytes, count, handles, reserved, desc, off, palette = unpack_from(
        "<4I2H3I", data, 40
    )
    if (
        kind != 1
        or size not in (88, 100, 108)
        or magic != 0x464D4520
        or version != 0x10000
        or nbytes != len(data)
        or not 3 <= count <= 20000
        or not handles
        or any((reserved, desc, off, palette))
        or (size >= 100 and any(data[88:100]))
    ):
        raise ValueError("Unsupported EMF header, extensions, or byte count")
    x, y, u, v = unpack_from("<4i", data, 24)
    dx, dy, mx, my = unpack_from("<4i", data, 72)
    if min(dx, dy, mx, my, u - x, v - y) <= 0 or dx * my != dy * mx:
        raise ValueError("Require positive frame and square reference pixels")
    if size == 108 and unpack_from("<2i", data, 100) != (1000 * mx, 1000 * my):
        raise ValueError("Inconsistent EMF physical units")
    factor = dx / (100 * mx)
    frame = [coord * factor for coord in (x, y, u - x, v - y)]
    records = []
    pos = size
    for index in range(1, count):
        if pos + 8 > len(data):
            raise ValueError("Truncated EMF")
        tag, length = unpack_from("<II", data, pos)
        if length < 8 or length % 4 or pos + length > len(data):
            raise ValueError("Malformed EMF length")
        records.append((tag, data[pos + 8 : pos + length]))
        pos += length
    if (
        pos != len(data)
        or records[-1][0] != 14
        or records[-1][1] not in (pack("<3I", 0, 0, 20), pack("<3I", 0, 16, 20))
    ):
        raise ValueError("Invalid EMF EOF or record count")
    return handles, frame, (u - x) * 90 / 2540, (v - y) * 90 / 2540, records[:-1]


def _rgb(color):
    if color > 0xFFFFFF:
        raise ValueError("Palette colors require manual conversion")
    return "#" + color.to_bytes(3, "little").hex()


def _points(payload, short):
    if len(payload) < 20:
        raise ValueError("Truncated EMF point list")
    count = unpack_from("<I", payload, 16)[0]
    if not 2 <= count <= 20000 or len(payload) != 20 + count * (4 if short else 8):
        raise ValueError("Invalid EMF point count")
    return list(iter_unpack("<2h" if short else "<2i", payload[20:]))


def _svg(data):
    limit, frame, width, height, records = _records(data)
    # Preserve aspect ratio for molecular drawings smaller than PowerPoint's
    # one-inch lower bound. Keep the original physical frame in provenance.
    scale = max(1, 90 / min(width, height))
    svg = Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": str(width * scale),
            "height": str(height * scale),
            "viewBox": " ".join(map(str, frame)),
        },
    )
    left, top, w, h = frame
    handles = dict(STOCK)
    active = {"pen": 0x80000007, "brush": 0x80000000}
    cursor = (0, 0)
    winding = False
    path = None
    ready = False
    clip = None
    shapes = 0

    def coords(point):
        x, y = point
        if not (left <= x <= left + w and top <= y <= top + h):
            raise ValueError("Coordinate outside EMF frame")
        return f"{x} {y}"

    def draw(tag, attrs, *, fill=True, stroke=True):
        nonlocal shapes, clip
        _, color, thickness = handles[active["pen"]]
        brush = handles[active["brush"]][1] if fill else "none"
        if not stroke:
            color = "none"
        if brush == color == "none":
            raise ValueError("EMF primitive has no paint")
        attrs.update(
            {
                "id": f"emr-{i}",
                "fill": brush,
                "stroke": color,
                "stroke-width": str(thickness),
                "stroke-linejoin": "round",
                "stroke-linecap": "round",
            }
        )
        if tag == "path" and brush != "none" and not winding:
            # The existing contour backend resolves even-odd holes before
            # native emission. Do not reinterpret ALTERNATE as nonzero.
            if clip is None:
                clip = SubElement(SubElement(svg, "defs"), "clipPath", id="frame")
                SubElement(
                    clip, "rect", x=str(left), y=str(top), width=str(w), height=str(h)
                )
            attrs.update({"fill-rule": "evenodd", "clip-path": "url(#frame)"})
        SubElement(svg, tag, attrs)
        shapes += 1
        if shapes > 500:
            raise ValueError("EMF shape budget exceeded")

    for i, (tag, body) in enumerate(records, 2):

        def fields(fmt):
            if len(body) != calcsize("<" + fmt):
                raise ValueError(f"Malformed EMF record {i} (type {tag})")
            return unpack("<" + fmt, body)

        if ready and tag not in (62, 63, 64):
            raise ValueError("Expected paint immediately after EndPath")
        if path is not None and not ready and tag not in (27, 54, 5, 88, 60, 61):
            raise ValueError(f"Unsupported command inside EMF path at record {i}")
        if tag in (17, 19):
            (mode,) = fields("I")
            if tag == 17 and mode == 1:
                continue
            if tag != 19 or mode not in (1, 2):
                raise ValueError("Unsupported EMF mapping or fill mode")
            winding = mode == 2
        elif tag in (38, 39):
            if tag == 38:
                key, kind, weight, unused, color = fields("IIiiI")
                if kind != 0 or weight < 0 or unused:
                    raise ValueError("Use solid pen")
                paint = ("pen", _rgb(color), weight or 1)
            else:
                key, kind, color, hatch = fields("4I")
                if kind != 0 or hatch:
                    raise ValueError("Use solid brush")
                paint = ("brush", _rgb(color))
            if not 0 < key < limit or key in handles:
                raise ValueError("Invalid EMF handle")
            handles[key] = paint
        elif tag in (37, 40):
            (key,) = fields("I")
            if key not in handles:
                raise ValueError("Unknown EMF handle")
            if tag == 37:
                active[handles[key][0]] = key
            elif key in STOCK or key in active.values():
                raise ValueError("Invalid EMF object release")
            else:
                del handles[key]
        elif tag in (42, 43):
            x, y, r, b = fields("4i")
            coords((x, y))
            coords((r, b))
            if r <= x or b <= y:
                raise ValueError("Degenerate EMF frame")
            if tag == 43:
                draw(
                    "rect",
                    dict(x=str(x), y=str(y), width=str(r - x), height=str(b - y)),
                )
            else:
                draw(
                    "ellipse",
                    dict(
                        cx=str((x + r) / 2),
                        cy=str((y + b) / 2),
                        rx=str((r - x) / 2),
                        ry=str((b - y) / 2),
                    ),
                )
        elif tag in (3, 4, 86, 87):
            points = _points(body, tag >= 86)
            closed = tag in (3, 86)
            if closed and len(points) < 3:
                raise ValueError("Degenerate EMF polygon")
            draw(
                "path",
                dict(d="M" + " L".join(map(coords, points)) + (" Z" if closed else "")),
                fill=closed,
            )
        elif tag == 59:
            fields("")
            path = []
        elif tag == 27:
            cursor = fields("ii")
            if path is not None:
                if path and path[-1].startswith("M"):
                    raise ValueError("Empty EMF subpath")
                path.append("M" + coords(cursor))
        elif tag in (54, 5, 88):
            points = [fields("ii")] if tag == 54 else _points(body, tag == 88)
            if tag != 54 and len(points) % 3:
                raise ValueError("Incomplete cubic curve")
            segment = ("L" if tag == 54 else "C") + " ".join(map(coords, points))
            if cursor is None:
                raise ValueError("Require explicit MoveTo after CloseFigure")
            if path is None:
                draw("path", dict(d="M" + coords(cursor) + " " + segment), fill=False)
            elif not path or path[-1] == "Z":
                raise ValueError("Start the path with MoveTo")
            else:
                path.append(segment)
            cursor = points[-1]
        elif tag == 61 and path and path[-1][0] in ("C", "L"):
            fields("")
            path.append("Z")
            cursor = None
        elif tag == 60 and path and not path[-1].startswith("M"):
            fields("")
            ready = True
        elif tag in (62, 63, 64) and ready:
            fields("4i")
            if tag != 64:
                # GDI closes each open figure on FillPath and StrokeAndFillPath.
                closed = []
                for segment in path:
                    if segment.startswith("M") and closed and closed[-1] != "Z":
                        closed.append("Z")
                    closed.append(segment)
                if closed[-1] != "Z":
                    closed.append("Z")
                path = closed
            draw("path", dict(d=" ".join(path)), fill=tag != 64, stroke=tag != 62)
            path = None
            cursor = None
            ready = False
        else:
            raise ValueError(f"Unsupported EMF record {i} (type {tag})")
    if not shapes or path is not None:
        raise ValueError("Empty or unfinished EMF drawing")
    return tostring(svg, encoding="utf-8"), dict(
        frame_mm=[width * 25.4 / 90, height * 25.4 / 90],
        page_scale=scale,
        records=len(records) + 2,
        primitives=shapes,
        sha256=sha256(data).hexdigest(),
    )


def import_emf(data):
    svg, info = _svg(data)
    scene = import_svg(svg)
    if scene["metadata"].get("clipping", {}).get("omissions"):
        raise ValueError("EMF conversion would omit painted geometry")
    scene["metadata"]["emf"] = info
    return scene


def convert(source, output):
    from scene_compiler import SceneCompiler

    source, output = Path(source), Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if source.stat().st_size > MAX_BYTES:
        raise ValueError("EMF exceeds input budget")
    data = source.read_bytes()
    scene = import_emf(data)
    compiled = SceneCompiler().compile(scene)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        compiled.canvas.save(stage / "figure.pptx")
        (stage / "figure.scene.json").write_text(
            json.dumps(scene, ensure_ascii=False, indent=2), "utf-8"
        )
        if source.read_bytes() != data:
            raise ValueError("EMF source changed")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    return scene["metadata"]["emf"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("emf", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(convert(args.emf, args.output)))
