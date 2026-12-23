# SPDX-License-Identifier: MIT
"""Local color edits on self-contained VESTA 3 projects, preserving other bytes."""

import re
from collections import Counter

from periodic_structure import ELEMENTS


def palette(colors, *, sites=False):
    if not isinstance(colors, dict):
        raise TypeError("Expected a color map")
    for name, color in colors.items():
        if (
            not isinstance(name, str)
            or not name
            or (not sites and name not in ELEMENTS)
        ):
            raise ValueError(f"Unknown element or site name: {name}")
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Use #RRGGBB colors")
    return colors


def bound_colors(config, root):
    """Map explicit element names to paper entity IDs without guessing their roles."""
    from pathlib import Path

    colors = palette(config.get("element_colors", {})).copy()
    bindings = config.get("palette_elements", {})
    source = config.get("semantic_palette")
    if source is None and not bindings:
        return colors
    if source is None or not isinstance(bindings, dict) or not bindings:
        raise ValueError("Supply semantic_palette and explicit palette_elements bindings")
    from semantic_palette import palette_colors
    from scientific_entities import canonicalize

    mapped = palette_colors(Path(root) / source if isinstance(source, str) else source)
    for element, entity in bindings.items():
        identity = canonicalize(entity) if isinstance(entity, str) else entity
        if not isinstance(identity, str) or identity not in mapped:
            raise ValueError(f"Unknown palette entity for element {element}: {entity}")
        color = mapped[identity]
        if element in colors and colors[element].upper() != color:
            raise ValueError(f"Conflicting colors for VESTA element {element}")
        colors[element] = color
    return palette(colors)


def _sections(lines):
    """Limit imports to one embedded structure without grid or external file links."""
    if not lines or not re.fullmatch(
        rb"#VESTA_FORMAT_VERSION\s+3(?:\.\d+)+", lines[0].strip()
    ):
        raise ValueError("Expected a VESTA 3 project")
    offsets = {}
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        field = line.split()[0].upper()
        if field in (
            b"IMPORT",
            b"VECTR_IMPORT",
            b"INCLUDE",
            b"PHASE",
            b"DATAGRID",
            b"VOLUM",
            b"FILE",
        ):
            raise ValueError("Use one embedded structure without external or grid data")
        if field in (b"STRUC", b"SITET", b"ATOMT", b"SCENE", b"BKGRC"):
            if field in offsets:
                raise ValueError("Repeated section in VESTA project")
            offsets[field] = i + 1
    if len(offsets) != 5:
        raise ValueError("Expected embedded STRUC, SITET, ATOMT, SCENE and BKGRC")
    bg = offsets[b"BKGRC"]
    if bg >= len(lines) or lines[bg].split() != [b"255"] * 3:
        raise ValueError("Use a white VESTA background for trimming")
    return offsets


def _rows(lines, start, step=1):
    seen = set()
    for i in range(start, len(lines), step):
        entry = lines[i].split()
        if not entry or not entry[0].isdigit():
            break
        number = int(entry[0])
        if not number:
            return
        if number in seen or len(entry) < (7 if step == 2 else 10):
            raise ValueError("Invalid or duplicate VESTA row")
        seen.add(number)
        yield i, number, entry
    raise ValueError("Incomplete VESTA section")


def _paint(row, color):
    rgb = bytes.fromhex(color[1:])
    spans = list(re.finditer(rb"\S+", row))
    for match, value in reversed(list(zip(spans[3:9], rgb * 2))):
        token = match.group()
        if not token.isdigit() or int(token) > 255:
            raise ValueError("Invalid VESTA color")
        if int(token) != value:
            row = row[: match.start()] + str(value).encode() + row[match.end() :]
    return row


def project(data, elements=None, sites=None):
    """Return project bytes and present elements. Site labels are exact and unique."""
    if len(data) > 2000000 or b"\0" in data:
        raise ValueError("Invalid or oversized VESTA file")
    elements = palette({} if elements is None else elements)
    sites = palette({} if sites is None else sites, sites=True)
    lines = data.splitlines(keepends=True)
    offsets = _sections(lines)
    atoms = {
        n: (fields[1].decode(), fields[2].decode())
        for _, n, fields in _rows(lines, offsets[b"STRUC"], 2)
    }
    labels = Counter(label for _, label in atoms.values())
    if not atoms:
        raise ValueError("Empty VESTA structure")
    for label in sites:
        if labels[label] != 1:
            raise ValueError(f"Missing or ambiguous VESTA site: {label}")
    styled = set()
    for i, n, fields in _rows(lines, offsets[b"SITET"]):
        if n not in atoms or fields[1].decode() != atoms[n][1]:
            raise ValueError("VESTA site identity mismatch")
        element, label = atoms[n]
        color = sites.get(label, elements.get(element))
        if color:
            lines[i] = _paint(lines[i], color)
        styled.add(n)
    if styled != atoms.keys():
        raise ValueError("Incomplete VESTA site styles")
    present = {el for el, _ in atoms.values()}
    atom_styles = set()
    for i, n, fields in _rows(lines, offsets[b"ATOMT"]):
        el = fields[1].decode()
        if el in elements and el in present:
            if el in atom_styles:
                raise ValueError(f"Ambiguous element style: {el}")
            lines[i] = _paint(lines[i], elements[el])
            atom_styles.add(el)
    if atom_styles != present.intersection(elements):
        raise ValueError("Missing VESTA element style")
    return b"".join(lines), present
