# SPDX-License-Identifier: MIT
"""Monochrome vector EMF for RDKit-generated path geometry only."""

import re
from math import hypot
from struct import pack
from xml.etree import ElementTree as ET

# Resolve 1/32 of a nominal 96 dpi drawing pixel.
_U = 32


def _record(kind, payload=b''):
    return pack('<II', kind, len(payload)+8) + payload


def _point(pt):
    return pack('<ii', *(round(x*_U) for x in pt))


def stroke_quad(start, end, radius):
    """Return the closed stroke outline without changing its endpoints."""
    x, y = start
    u, v = end
    length = hypot(u-x, v-y)
    if length <= 0 or radius < 0:
        raise ValueError('stroke segment must have positive length and radius')
    nx, ny = -(v-y)*radius/length, (u-x)*radius/length
    return ((x+nx, y+ny), (u+nx, v+ny),
            (u-nx, v-ny), (x-nx, y-ny))


def trim_segment(start, end, start_trim=0, end_trim=0):
    """Leave a small intentional gap between a bond and a visible atom label."""
    x, y = start
    u, v = end
    length = hypot(u-x, v-y)
    if length <= start_trim + end_trim:
        raise ValueError('bond label gaps consume the segment')
    dx, dy = (u-x)/length, (v-y)/length
    return (x+dx*start_trim, y+dy*start_trim), (u-dx*end_trim, v-dy*end_trim)


def stroke_segments(path):
    """Read the line subpaths used for single, double and triple bonds."""
    pattern = (r'M\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)'
               r'\s*L\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)')
    matches = re.findall(pattern, path)
    if not matches or any(command not in 'ML ,.-0123456789' for command in path):
        raise ValueError('only straight ChemDraw bond paths are supported')
    return [((float(x0), float(y0)), (float(x1), float(y1)))
            for x0, y0, x1, y1 in matches]


def make_line_path(start, end):
    return f'M {start[0]},{start[1]} L {end[0]},{end[1]}'


def _radical_ink(mark, anchor, bond, width, height):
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
    if min(cx, cy, width - cx, height - cy) < radius:
        raise ValueError("Insufficient space for radical")
    points = [
        (cx + radius * cos(i * pi / 16), cy + radius * sin(i * pi / 16))
        for i in range(32)
    ]
    mark.set("d", "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in points) + " Z")


def vector_preview(mol, *, metrics=None, line_ratio=None, label_ratio=None):
    """Return EMF bytes, width and height in drawing units. Never rasterize."""
    from fontTools.pens.basePen import BasePen
    from fontTools.svgLib.path import parse_path
    from rdkit.Chem.Draw import rdMolDraw2D as draw

    svg = draw.MolDraw2DSVG(-1, -1)
    opts = svg.drawOptions()
    opts.useBWAtomPalette()
    opts.clearBackground = False
    opts.scalingFactor = 40
    opts.padding = .085
    if label_ratio is not None:
        opts.baseFontSize = 1.5 * label_ratio
    draw.PrepareAndDrawMolecule(svg, mol)
    from statistics import median
    # RDKit rounds its canvas before fitting, so the scale varies by molecule.
    bond = median((svg.GetDrawCoords(b.GetBeginAtomIdx()) -
                   svg.GetDrawCoords(b.GetEndAtomIdx())).Length() for b in mol.GetBonds())
    if metrics is not None:
        metrics.update(bond=bond, label=svg.FontSize(), line=bond*line_ratio if line_ratio else opts.bondLineWidth)
    svg.FinishDrawing()
    root = ET.fromstring(svg.GetDrawingText())
    _, _, w, h = map(int, root.attrib['viewBox'].split())
    for atom in mol.GetAtoms():
        if atom.GetNumRadicalElectrons():
            # RDKit draws the unpaired electron as an atom-specific filled path
            # with an outline, separate from ordinary atom label glyphs.
            marks = [p for p in root if p.get('class') == f'atom-{atom.GetIdx()}'
                     and 'fill:#000000' in p.get('style', '')
                     and 'stroke:#000000' in p.get('style', '')]
            if len(marks) != 1:
                raise ValueError('No unique radical mark in this RDKit vector preview')
            _radical_ink(marks[0], svg.GetDrawCoords(atom.GetIdx()), bond, w, h)
    if not 0 < max(w, h) <= 20000 or min(w, h) <= 0:
        raise ValueError('invalid molecule preview size')
    bounds = pack('<4i', 0, 0, w*_U-1, h*_U-1)
    frame = pack('<4i', 0, 0, round(w*2540/96), round(h*2540/96))
    records = []

    def emit(kind, *values):
        records.append(_record(kind, pack(f'<{len(values)}I', *values)))

    class Pen(BasePen):
        def _moveTo(self, p):
            records.append(_record(27, _point(p)))

        def _lineTo(self, p):
            records.append(_record(54, _point(p)))

        def _curveToOne(self, a, b, c):
            records.append(_record(5, bounds + pack('<I', 3) + _point(a) + _point(b) + _point(c)))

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
            if hypot(u-x, v-y) == 0:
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
    for node in root:
        if node.tag != '{http://www.w3.org/2000/svg}path' or 'transform' in node.attrib:
            raise ValueError('unexpected RDKit geometry')
        style = dict(kv.split(':') for kv in node.get('style', '').split(';') if kv)
        fill = style.get('fill', node.get('fill', 'none'))
        stroke = style.get('stroke', 'none')
        if (not {fill, stroke} <= {'none', '#000000'} or fill == stroke == 'none'
                or 'stroke-dasharray' in style or any(float(v) != 1 for k, v in style.items()
                                                       if k.endswith('opacity'))):
            raise ValueError('unsupported RDKit paint')
        if fill != 'none':  # outlined text or a solid stereobond
            emit(59)
            parse_path(node.attrib['d'], Pen(None))
            emit(60)
            records.append(_record(62, bounds))
        else:
            radius = bond*line_ratio/2 if line_ratio else float(style['stroke-width'].removesuffix('px'))/2
            match = re.search(r'\bbond-\d+ atom-(\d+) atom-(\d+)\b', node.get('class', ''))
            atom_trim = (0, 0)
            if match:
                # RDKit already clips to its atom glyph. Add a small white
                # moat for PowerPoint EMF importers that render the stroke
                # cap over the glyph outline.
                atom_trim = tuple(
                    1.25 if mol.GetAtomWithIdx(int(index)).GetSymbol() != 'C'
                    or mol.GetAtomWithIdx(int(index)).GetIsotope() else 0
                    for index in match.groups())
            for start, end in stroke_segments(node.attrib['d']):
                if hypot(end[0]-start[0], end[1]-start[1]) > sum(atom_trim) + 1:
                    start, end = trim_segment(start, end, *atom_trim)
                parse_path(make_line_path(start, end), BondPen(None))
    if len(records) < 6:
        raise ValueError('empty RDKit drawing')
    emit(14, 0, 0, 20)
    body = b''.join(records)
    header = bounds + frame + pack('<4I2H3I2i2i3I2i', 0x464d4520, 0x10000,
                                    108+len(body), len(records)+1, 2, 0, 0, 0, 0,
                                    960*_U, 960*_U, 254, 254, 0, 0, 0, 254000, 254000)
    return _record(1, header) + body, w, h
