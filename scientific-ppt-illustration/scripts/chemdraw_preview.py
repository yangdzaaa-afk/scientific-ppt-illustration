# SPDX-License-Identifier: MIT
"""Vector EMF for RDKit-generated path geometry only."""

import re
from math import hypot
from struct import pack
from xml.etree import ElementTree as ET

# Resolve 1/32 of a nominal 96 dpi drawing pixel.
_U = 32


def _record(kind, payload=b''):
    return pack('<II', kind, len(payload) + 8) + payload


def _point(pt):
    return pack('<ii', *(round(x * _U) for x in pt))


def stroke_quad(start, end, radius):
    """Return the closed stroke outline without changing its endpoints."""
    x, y = start
    u, v = end
    length = hypot(u - x, v - y)
    if length <= 0 or radius < 0:
        raise ValueError('stroke segment must have positive length and radius')
    nx, ny = -(v - y) * radius / length, (u - x) * radius / length
    return ((x + nx, y + ny), (u + nx, v + ny), (u - nx, v - ny), (x - nx, y - ny))


def trim_segment(start, end, start_trim=0, end_trim=0):
    """Leave a small intentional gap between a bond and a visible atom label."""
    x, y = start
    u, v = end
    length = hypot(u - x, v - y)
    if length <= start_trim + end_trim:
        raise ValueError('bond label gaps consume the segment')
    dx, dy = (u - x) / length, (v - y) / length
    return (x + dx * start_trim, y + dy * start_trim), (
        u - dx * end_trim,
        v - dy * end_trim,
    )


def stroke_segments(path):
    """Read the line subpaths used for single, double and triple bonds."""
    pattern = (
        r'M\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)'
        r'\s*L\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)'
    )
    matches = re.findall(pattern, path)
    if not matches or any(command not in 'ML ,.-0123456789' for command in path):
        raise ValueError('only straight ChemDraw bond paths are supported')
    return [
        ((float(x0), float(y0)), (float(x1), float(y1))) for x0, y0, x1, y1 in matches
    ]


def make_line_path(start, end):
    return f'M {start[0]},{start[1]} L {end[0]},{end[1]}'


def _radical_ink(mark, anchor, bond, width, height, pad=0):
    """Keep the RDKit direction and draw one legible unpaired-electron mark.

    The default SVG radius is about 0.02 bonds, narrower than a printed
    single bond in many schemes. Resize this specific path, never a label.
    """
    from math import cos, pi, sin

    path = mark.attrib["d"]
    if re.search(r"[^MLZ0-9., +-]", path):
        raise ValueError("Unexpected radical geometry")
    pairs = [
        (float(x), float(y)) for x, y in re.findall(r"([-0-9.]+),([-0-9.]+)", path)
    ]
    if len(pairs) < 8:
        raise ValueError("Expected a filled radical circle")
    xs, ys = zip(*pairs)
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    dx, dy = cx - anchor.x, cy - anchor.y
    distance = hypot(dx, dy)
    if not distance:
        raise ValueError("Ambiguous direction for radical")
    radius = 0.071 * bond
    shift = max(0, 0.185 * bond - distance)
    cx, cy = cx + dx * shift / distance, cy + dy * shift / distance
    if min(cx, cy, width - cx, height - cy) + pad < radius:
        raise ValueError("Insufficient space for radical")
    points = [
        (cx + radius * cos(i * pi / 16), cy + radius * sin(i * pi / 16))
        for i in range(32)
    ]
    mark.set("d", "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in points) + " Z")
    return cx, cy


def _hatches(root, style, bond):
    """Resample RDKit wedge cross-sections as a family, never trim them like bonds."""
    from itertools import groupby

    for key, paths in groupby(root, key=lambda p: p.get("class", "")):
        group = list(paths)
        if (
            not style
            or not key.startswith("bond-")
            or len(group) < 4
            or any("fill:none" not in p.get("style", "") for p in group)
        ):
            yield from group
            continue
        sections = [stroke_segments(p.attrib["d"])[0] for p in group]
        widths = [hypot(a[0] - b[0], a[1] - b[1]) for a, b in sections]
        if max(widths) > 0.35 * bond or widths[-1] <= widths[0]:
            yield from group
            continue

        def mid(pair):
            return [(a + b) / 2 for a, b in zip(*pair)]

        x, y = mid(sections[0])
        u, v = mid(sections[-1])
        count = min(
            len(group),
            max(
                3, round(hypot(u - x, v - y) * style.bond_pt / bond / style.hash_pt) + 1
            ),
        )
        for i in range(count):
            a, b = sections[round(i * (len(group) - 1) / (count - 1))]
            cx, cy = mid((a, b))
            f = bond * style.bold_pt / style.bond_pt / widths[-1]
            node = ET.Element(group[0].tag, group[0].attrib.copy())
            node.set("hatch", "true")
            node.set(
                "d",
                make_line_path(
                    *[
                        (round(cx + (px - cx) * f, 4), round(cy + (py - cy) * f, 4))
                        for px, py in (a, b)
                    ]
                ),
            )
            yield node


class ChargeClearanceError(ValueError):
    """Retry a different layout when the circled charge would cover ink."""


def _circle_charges(root, mol, svg, requested, bond):
    """Replace only the minus glyph. Never neutralize the graph or mask the atom."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.svgLib.path import parse_path
    from math import radians, cos, sin

    def bounds(node):
        pen = BoundsPen(None)
        parse_path(node.get("d"), pen)
        return pen.bounds

    def distance(x, y, box):
        a, b, c, d = box
        return hypot(max(a - x, 0, x - c), max(b - y, 0, y - d))

    def circle(x, y, r):
        return f"M{x - r} {y} A{r} {r} 0 1 1 {x + r} {y} A{r} {r} 0 1 1 {x - r} {y} Z "

    objects = {node: bounds(node) for node in root if node.get("d")}
    placed = []
    size = svg.FontSize()
    radius = size * 0.245
    stroke = size * 0.048
    for i in requested:
        # A minus is a single, short, horizontal rectangular glyph. Check its
        # actual outline because isotope digits, H and element labels coexist.
        marks = []
        for node, (x, y, u, v) in objects.items():
            if (
                node.get("class") == f"atom-{i}"
                and (u - x) > 2 * (v - y)
                and (u - x) < 0.48 * size
                and (v - y) < 0.14 * size
            ):
                marks.append(node)
        if len(marks) != 1 or mol.GetAtomWithIdx(i).GetFormalCharge() != -1:
            raise ValueError("Cannot isolate one negative charge glyph in this font")
        mark = marks[0]
        ox, oy = svg.GetDrawCoords(i)
        candidates = []
        for angle in (
            42,
            138,
            -42,
            -138,
            67,
            113,
            -67,
            -113,
            90,
            -90,
            20,
            160,
            -20,
            -160,
            0,
            180,
        ):
            for factor in (0.73, 0.82, 0.92):
                x = ox + factor * size * cos(radians(angle))
                y = oy - factor * size * sin(radians(angle))
                gap = min(
                    distance(x, y, box)
                    for node, box in objects.items()
                    if node is not mark
                )
                # Diagonal bonds have large bounding rectangles, so measure
                # their shafts instead of reserving an entire empty quadrant.
                if gap < radius + 0.03 * size:
                    gap = min(
                        (
                            distance(x, y, box)
                            for node, box in objects.items()
                            if node is not mark
                            and node.get("class", "").startswith("atom-")
                        ),
                        default=bond,
                    )
                    for b in mol.GetBonds():
                        a, c = svg.GetDrawCoords(b.GetBeginAtomIdx())
                        d, e = svg.GetDrawCoords(b.GetEndAtomIdx())
                        dx, dy = d - a, e - c
                        t = min(
                            1,
                            max(0, ((x - a) * dx + (y - c) * dy) / (dx * dx + dy * dy)),
                        )
                        gap = min(
                            gap, hypot(x - a - t * dx, y - c - t * dy) - bond * 0.065
                        )
                if gap >= radius + 0.025 * size:
                    score = factor + abs(angle - 48) * 0.003 - min(gap / size, 0.36)
                    candidates.append((score, x, y))
        if not candidates:
            raise ChargeClearanceError(
                "No unobstructed sector for the circled charge. Rotate the structure"
            )
        _, x, y = min(candidates)
        # One filled shape, alternate winding. No font-specific circled glyph.
        r = radius
        mark.set(
            "d",
            circle(x, y, r)
            + circle(x, y, r - stroke)
            + f"M{x - 0.59 * r} {y - stroke * 0.55} h{r * 1.18} v{stroke * 1.1} h{-r * 1.18} Z",
        )
        objects[mark] = (x - r, y - r, x + r, y + r)
        placed.append((i, x, y, r))
    return placed


def vector_preview(
    mol,
    *,
    metrics=None,
    line_ratio=None,
    label_ratio=None,
    style=None,
    highlight=(),
    circled=(),
):
    """Return EMF bytes, width and height in drawing units. Never rasterize."""
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path
    from rdkit.Chem.Draw import rdMolDraw2D as draw

    svg = draw.MolDraw2DSVG(-1, -1)
    opts = svg.drawOptions()
    opts.useBWAtomPalette()
    opts.clearBackground = False
    # Bound very long structures before converting their scalable paths to EMF.
    import numpy as np

    xs = mol.GetConformer().GetPositions()[:, :2]
    opts.scalingFactor = min(40.0, 13000 / max(1.0, *np.ptp(xs, axis=0)))
    opts.padding = 0.057
    opts.maxFontSize = -1
    if style:
        from font_metrics import resolve_font

        face = resolve_font(
            style.font, fallback_families=("Liberation Sans", "DejaVu Sans")
        )
        opts.fontFile = str(face.path)
        opts.multipleBondOffset = style.spacing
        opts.additionalAtomLabelPadding = 0.03
    scheme = style
    if label_ratio is not None:
        opts.baseFontSize = 1.5 * label_ratio
    # RDKit may place extra bridgehead hydrogens over ring oxygens.
    # Wedge existing bonds instead, retaining every specified stereo centre.
    prepared = draw.PrepareMolForDrawing(mol, addChiralHs=False)
    opts.prepareMolsBeforeDrawing = False
    svg.DrawMolecule(prepared)
    from statistics import median

    # RDKit rounds its canvas before fitting, so the scale varies by molecule.
    bond = (
        median(
            (
                svg.GetDrawCoords(b.GetBeginAtomIdx())
                - svg.GetDrawCoords(b.GetEndAtomIdx())
            ).Length()
            for b in mol.GetBonds()
        )
        if mol.GetNumBonds()
        else svg.FontSize() / label_ratio
    )
    if metrics is not None:
        metrics.update(
            positions=[tuple(svg.GetDrawCoords(i)) for i in range(mol.GetNumAtoms())],
            bond=bond,
            label=svg.FontSize(),
            line=bond * line_ratio if line_ratio else opts.bondLineWidth,
        )
    svg.FinishDrawing()
    root = ET.fromstring(svg.GetDrawingText())
    _, _, w, h = map(int, root.attrib["viewBox"].split())
    _dative_heads(root, mol, bond)
    # RDKit may allocate only 3 px of height for an all-carbon radical.
    # Pad the vector frame and translate all electron and atom anchors with it.
    pad = (
        round(0.27 * bond)
        if any(a.GetNumRadicalElectrons() for a in mol.GetAtoms())
        else 0
    )
    if circled:
        charges = _circle_charges(root, prepared, svg, circled, bond)
        pad = max(
            pad,
            round(
                2
                + max(max(r - x, r - y, x + r - w, y + r - h) for _, x, y, r in charges)
            ),
        )
        if metrics is not None:
            metrics["charge_centers"] = [
                (i, x + pad, y + pad, r) for i, x, y, r in charges
            ]
    if pad and metrics is not None:
        metrics["positions"] = [(x + pad, y + pad) for x, y in metrics["positions"]]
    for atom in mol.GetAtoms():
        if atom.GetNumRadicalElectrons():
            # RDKit draws the unpaired electron as an atom-specific filled path
            # with an outline, separate from ordinary atom label glyphs.
            marks = [
                p
                for p in root
                if p.get("class") == f"atom-{atom.GetIdx()}"
                and "fill:#000000" in p.get("style", "")
                and "stroke:#000000" in p.get("style", "")
            ]
            if len(marks) != 1:
                raise ValueError("No unique radical mark in this RDKit vector preview")
            cx, cy = _radical_ink(
                marks[0], svg.GetDrawCoords(atom.GetIdx()), bond, w, h, pad
            )
            if metrics is not None:
                metrics.setdefault("radical_centers", []).append(
                    (atom.GetIdx(), cx + pad, cy + pad)
                )
    # Reserve actual ink of attached hydrogens, isotopes and charges. The
    # element centre alone does not describe labels such as HO or NH2.
    if metrics is not None:
        from fontTools.pens.boundsPen import BoundsPen

        for node in root:
            cls = node.get("class", "")
            if not cls.startswith("atom-"):
                continue
            idx = int(cls.split("-")[1])
            pen = BoundsPen(None)
            parse_path(node.get("d"), pen)
            x, y, u, v = pen.bounds
            a, b = (x + u) / 2, (y + v) / 2
            ox, oy = svg.GetDrawCoords(idx)
            if hypot(a - ox, b - oy) > 0.19 * svg.FontSize():
                metrics.setdefault("glyphs", []).append(
                    (a + pad, b + pad, max(u - x, v - y) * 0.51)
                )
    w += 2 * pad
    h += 2 * pad
    if not 0 < max(w, h) <= 20000 or min(w, h) <= 0:
        raise ValueError("invalid molecule preview size")
    bounds = pack("<4i", 0, 0, w * _U - 1, h * _U - 1)
    frame = pack("<4i", 0, 0, round(w * 2540 / 96), round(h * 2540 / 96))
    records = []

    def emit(kind, *values):
        records.append(_record(kind, pack(f"<{len(values)}I", *values)))

    def point(p):
        return _point((p[0] + pad, p[1] + pad))

    class Pen(BasePen):
        def _moveTo(self, p):
            records.append(_record(27, point(p)))

        def _lineTo(self, p):
            records.append(_record(54, point(p)))

        def _curveToOne(self, a, b, c):
            records.append(
                _record(5, bounds + pack("<I", 3) + point(a) + point(b) + point(c))
            )

        def _closePath(self):
            emit(61)

    class BondPen(BasePen):
        # Some Office importers render even a wide EMF cosmetic pen as a
        # hairline. Encode straight strokes as closed, filled quadrilaterals.
        def _moveTo(self, p):
            pass

        def _lineTo(self, p):
            x, y = self._getCurrentPoint()
            u, v = p
            if hypot(u - x, v - y) == 0:
                return
            emit(59)
            pen = Pen(None)
            quad = stroke_quad((x, y), (u, v), radius)
            pen.moveTo(quad[0])
            pen.lineTo(quad[1])
            pen.lineTo(quad[2])
            pen.lineTo(quad[3])
            pen.closePath()
            emit(60)
            records.append(_record(62, bounds))

        def _curveToOne(self, *args):
            raise ValueError('unexpected curved bond stroke')

    emit(19, 1)  # ALTERNATE, including counters in outlined heteroatom labels
    emit(37, 0x80000004)  # BLACK_BRUSH
    if highlight:
        rgb = int.from_bytes(bytes.fromhex(scheme.accent), "little")
        emit(39, 1, 0, rgb, 0)  # EMR_CREATEBRUSHINDIRECT
    _bridge_gaps(root, prepared, bond, svg.GetDrawCoords)
    for node in _hatches(root, scheme, bond):
        if highlight:
            atoms = [int(i) for i in re.findall(r"atom-(\d+)", node.get("class", ""))]
            emit(37, 1 if atoms and all(i in highlight for i in atoms) else 0x80000004)
        if node.tag != '{http://www.w3.org/2000/svg}path' or 'transform' in node.attrib:
            raise ValueError('unexpected RDKit geometry')
        style = dict(kv.split(':') for kv in node.get('style', '').split(';') if kv)
        fill = style.get('fill', node.get('fill', 'none'))
        stroke = style.get('stroke', 'none')
        if (
            not {fill, stroke} <= {'none', '#000000'}
            or fill == stroke == 'none'
            or 'stroke-dasharray' in style
            or any(float(v) != 1 for k, v in style.items() if k.endswith('opacity'))
        ):
            raise ValueError('unsupported RDKit paint')
        if fill != 'none':  # outlined text or a solid stereobond
            emit(59)
            parse_path(node.attrib['d'], Pen(None))
            emit(60)
            records.append(_record(62, bounds))
        else:
            radius = (
                bond * line_ratio / 2
                if line_ratio
                else float(style['stroke-width'].removesuffix('px')) / 2
            )
            match = re.search(
                r'\bbond-\d+ atom-(\d+) atom-(\d+)\b', node.get('class', '')
            )
            atom_trim = (0, 0)
            if (
                match
                and not node.get("hatch")
                and node.attrib["d"].count("M") == 1
                and not mol.GetBondBetweenAtoms(*map(int, match.groups()))
                .GetBondType()
                .name.startswith("DATIVE")
            ):
                # RDKit already clips to its atom glyph. Add a small white
                # moat for PowerPoint EMF importers that render the stroke
                # cap over the glyph outline.
                atom_trim = tuple(
                    1.25
                    if mol.GetAtomWithIdx(int(index)).GetSymbol() != 'C'
                    or mol.GetAtomWithIdx(int(index)).GetIsotope()
                    else 0
                    for index in match.groups()
                )
            for start, end in stroke_segments(node.attrib['d']):
                if hypot(end[0] - start[0], end[1] - start[1]) > sum(atom_trim) + 1:
                    start, end = trim_segment(start, end, *atom_trim)
                parse_path(make_line_path(start, end), BondPen(None))
    if len(records) < 6:
        raise ValueError('empty RDKit drawing')
    if highlight:
        emit(37, 0x80000004)
        emit(40, 1)
    emit(14, 0, 0, 20)
    body = b''.join(records)
    header = (
        bounds
        + frame
        + pack(
            '<4I2H3I2i2i3I2i',
            0x464D4520,
            0x10000,
            108 + len(body),
            len(records) + 1,
            2,
            0,
            0,
            0,
            0,
            960 * _U,
            960 * _U,
            254,
            254,
            0,
            0,
            0,
            254000,
            254000,
        )
    )
    return _record(1, header) + body, w, h


class DativeClearanceError(ValueError):
    """The metal or donor label consumes too much of the shaft."""


def _dative_heads(root, mol, unit):
    """Bound donor arrows to their actual clipped shafts, even for wide metal labels."""
    for b in mol.GetBonds():
        if b.GetBondType().name != "DATIVE":
            continue
        paths = [
            p for p in root if p.get("class", "").startswith(f"bond-{b.GetIdx()} ")
        ]
        if len(paths) != 3:
            raise ValueError("Unexpected dative preview")
        first, second, head = paths
        a, _ = stroke_segments(first.get("d"))[0]
        _, z = stroke_segments(second.get("d"))[0]
        x, y = a
        u, v = z
        length = hypot(u - x, v - y)
        if length < unit * 0.12:
            raise DativeClearanceError(
                "Too little space for a dative arrow. Reduce label_pt or rotate the drawing"
            )
        c, s = (u - x) / length, (v - y) / length
        size = min(0.19 * unit, 0.55 * length)
        root.remove(second)
        first.set("d", make_line_path(a, z))
        head.set(
            "d",
            f"M {u - size * c - 0.36 * size * s},{v - size * s + 0.36 * size * c} L {u},{v} L {u - size * c + 0.36 * size * s},{v - size * s - 0.36 * size * c} Z",
        )


def _bridge_gaps(root, mol, bond, coords=None):
    """Break the rear stroke at a crossing of non-incident bonds in the EMF only."""
    import numpy as np
    from chemical_layout import _cross

    paths = []
    # Wedges are polygons or arrays of short strokes. Use their centre lines
    # only as foreground obstacles and leave the stereochemical glyph intact.
    if coords is not None:
        for edge in mol.GetBonds():
            if edge.GetBondDir().name not in ("BEGINWEDGE", "BEGINDASH"):
                continue
            j, k = edge.GetBeginAtomIdx(), edge.GetEndAtomIdx()
            a, b = [np.array(tuple(coords(idx))) for idx in (j, k)]
            paths.append((edge.GetIdx(), {j, k}, a, b - a, None))
    for node in root:
        m = re.match(r"bond-(\d+) atom-(\d+) atom-(\d+)", node.get("class", ""))
        if not m or "fill:none" not in node.get("style", ""):
            continue
        i, j, k = map(int, m.groups())
        if mol.GetBondWithIdx(i).GetBondType().name == "DATIVE":
            continue
        parts = stroke_segments(node.get("d"))
        if len(parts) == 1:
            a, b = map(np.array, parts[0])
            if np.linalg.norm(a - b) > 0.42 * bond:
                paths.append((i, {j, k}, a, b - a, node))
    if not paths:
        return
    origin = np.array([r[2] for r in paths])
    vec = np.array([r[3] for r in paths])
    for i, ends, a, v, node in paths:
        if node is None:
            continue
        diff = origin - a
        den = _cross(v, vec)
        den[abs(den) < 1e-6] = np.nan
        t = _cross(diff, vec) / den
        u = _cross(diff, v) / den
        size = np.linalg.norm(v)
        half = 0.105 * bond / size
        gaps = []
        for index in np.where(
            (t > half + 0.08) & (t < 0.92 - half) & (u > 0.1) & (u < 0.9)
        )[0]:
            j, other, _, _, foreground = paths[index]
            if ends.intersection(other):
                continue
            if foreground is None or i < j:
                radius = half if foreground is not None else min(
                    1.6 * half, t[index] - 0.1, 0.9 - t[index]
                )
                gaps.append((t[index] - radius, t[index] + radius))
        if gaps:
            lines = []
            prev = 0.0
            for start, end in sorted(gaps) + [(1, 1)]:
                if start > prev:
                    coords = [
                        tuple(round(float(z), 4) for z in a + v * f)
                        for f in (prev, start)
                    ]
                    lines.append(make_line_path(*coords))
                prev = max(prev, end)
            node.set("d", " ".join(lines))
