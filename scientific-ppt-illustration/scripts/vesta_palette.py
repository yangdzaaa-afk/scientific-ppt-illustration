# SPDX-License-Identifier: MIT
"""VESTA-compatible elemental style preset for native structure scenes.

The bundled JSON is a derived color/radius table. It does not redistribute the
VESTA executable or the original distributed ``elements.ini`` file. A caller
may also pass a local ``elements.ini`` to :func:`load_vesta_palette` when exact
installation-specific values are required.
"""

from dataclasses import dataclass
import json
from functools import lru_cache
from pathlib import Path
import re


_ASSET = Path(__file__).resolve().parents[1] / "assets" / "vesta-elements.json"
_LINE = re.compile(
    r"^\s*(\d+)\s+(\S+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+"
    r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$"
)


@dataclass(frozen=True)
class VestaElement:
    atomic_number: int
    symbol: str
    radius_1: float
    radius_2: float
    radius_3: float
    rgb: tuple
    hex: str


@dataclass(frozen=True)
class VestaStyle:
    name: str = "vesta"
    bond_color: str = "7F7F7F"
    background: str = "FFFFFF"
    atom_material: str = "matte-polymer"
    radius_scale: float = 0.28
    source: str = "Derived VESTA elemental palette"


def _validate(rows):
    if not rows:
        raise ValueError("VESTA palette is empty")
    symbols = [row.symbol for row in rows]
    if len(symbols) != len(set(symbols)):
        raise ValueError("VESTA palette contains duplicate element symbols")
    numbers = [row.atomic_number for row in rows if row.symbol != "D"]
    if numbers != list(range(1, 97)):
        raise ValueError("VESTA palette must contain atomic numbers 1..96")
    for row in rows:
        if not re.fullmatch(r"[0-9A-F]{6}", row.hex):
            raise ValueError(f"invalid VESTA color for {row.symbol}")
        if len(row.rgb) != 3 or any(type(value) not in (int, float) or not 0 <= value <= 1 for value in row.rgb):
            raise ValueError(f"invalid VESTA RGB for {row.symbol}")
    return tuple(rows)


def _from_json(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "scientific-ppt-illustration-vesta-elements-v1":
        raise ValueError("unsupported VESTA palette schema")
    rows = []
    for item in data.get("elements", ()):
        rows.append(VestaElement(
            int(item["atomic_number"]), item["symbol"],
            float(item["radius_1"]), float(item["radius_2"]), float(item["radius_3"]),
            tuple(float(value) for value in item["rgb"]), item["hex"].upper(),
        ))
    return _validate(rows)


def _from_ini(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        match = _LINE.match(line)
        if not match:
            continue
        atomic_number, symbol, r1, r2, r3, red, green, blue = match.groups()
        rgb = tuple(float(value) for value in (red, green, blue))
        rgb8 = tuple(round(value * 255) for value in rgb)
        rows.append(VestaElement(
            int(atomic_number), symbol, float(r1), float(r2), float(r3), rgb,
            "".join(f"{value:02X}" for value in rgb8),
        ))
    return _validate(rows)


@lru_cache(maxsize=4)
def load_vesta_palette(path=None):
    """Load the bundled preset or a caller-supplied local VESTA file."""
    return _from_ini(path) if path is not None else _from_json(_ASSET)


def element_preset(symbol, *, path=None):
    rows = {row.symbol: row for row in load_vesta_palette(path)}
    try:
        return rows[symbol]
    except KeyError as exc:
        raise ValueError(f"VESTA has no elemental preset for {symbol!r}") from exc


def colors(*, path=None, include_deuterium=True):
    rows = load_vesta_palette(path)
    return {row.symbol: row.hex for row in rows if include_deuterium or row.symbol != "D"}


def style(name="vesta"):
    if not isinstance(name, str) or name.lower() != "vesta":
        raise ValueError("Only the vesta structure preset is available")
    return VestaStyle()


def atom_displays(
    structure, *, radius_scale=None, material=None, path=None, semantic_palette=None
):
    """Build explicit ``AtomDisplay`` values for a StructureData object.

    ``semantic_palette`` optionally overrides only the explicitly named
    elements while retaining the VESTA radius and material preset.  This lets
    a paper-wide entity mapping travel into structure figures without changing
    unmentioned elements or guessing a scientific identity.
    """
    from ball_stick_scene import AtomDisplay
    from semantic_palette import palette_colors

    preset = style()
    scale = preset.radius_scale if radius_scale is None else radius_scale
    if type(scale) not in (int, float) or scale <= 0:
        raise ValueError("radius_scale must be positive")
    material = preset.atom_material if material is None else material
    rows = {row.symbol: row for row in load_vesta_palette(path)}
    overrides = {} if semantic_palette is None else palette_colors(semantic_palette)
    displays = []
    for atom in structure.atoms:
        if atom.element not in rows:
            raise ValueError(f"VESTA preset has no color for {atom.element}")
        item = rows[atom.element]
        color = overrides.get(atom.element, item.hex).lstrip("#").upper()
        displays.append(AtomDisplay(atom.index, item.radius_1 * scale, color, material))
    return tuple(displays)


def periodic_colors(elements, *, path=None, semantic_palette=None):
    """Return the explicit element-color mapping required by periodic scenes."""
    from semantic_palette import palette_colors

    palette = {row.symbol: row.hex for row in load_vesta_palette(path)}
    overrides = {} if semantic_palette is None else palette_colors(semantic_palette)
    values = {}
    for element in elements:
        if element not in palette:
            raise ValueError(f"VESTA preset has no color for {element}")
        values[element] = overrides.get(element, palette[element]).lstrip("#").upper()
    return values
