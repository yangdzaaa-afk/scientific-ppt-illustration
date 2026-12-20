# SPDX-License-Identifier: MIT
"""Named 3-D structure styles derived from installed scientific tools.

The registry separates an element palette from geometry controls.  It does not
claim that a display radius is a measured atomic radius.  ``vesta`` uses the
bundled VESTA table, while ``jmol`` and ``cpk`` use the vendored ASE-derived
table.  VMD-style ``licorice`` and ``spacefill`` are geometry presets built on
the same explicit atom/bond scene.
"""

from dataclasses import dataclass
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[1]
_ASE_ASSET = _ROOT / "assets" / "structure-style-elements.json"


@dataclass(frozen=True)
class StructureStyle:
    name: str
    kind: str
    palette: str
    radius_source: str
    radius_scale: float
    bond_width: float
    bond_color: str
    material: str
    light: tuple
    description: str


_STYLES = {
    "vesta": StructureStyle("vesta", "ball_stick", "vesta", "vesta_radius_1", .28, .060, "A6B2BD", "matte-polymer", (-.65, -.55, 1.), "VESTA elemental palette with compact matte spheres"),
    "jmol": StructureStyle("jmol", "ball_stick", "jmol", "covalent", .28, .060, "BFC7CC", "matte-polymer", (-.65, -.55, 1.), "ASE Jmol colors and covalent radii"),
    "cpk": StructureStyle("cpk", "ball_stick", "cpk", "covalent", .28, .060, "BFC2C5", "matte-polymer", (-.65, -.55, 1.), "ASE CPK colors and covalent radii"),
    "chem3d": StructureStyle("chem3d", "ball_stick", "chem3d", "covalent", .26, .055, "C5CBD0", "metal", (-.58, -.52, 1.), "neutral Chem3D-like ball-and-stick presentation"),
    "licorice": StructureStyle("licorice", "ball_stick", "jmol", "covalent", .095, .030, "5F6870", "matte-polymer", (-.65, -.55, 1.), "VMD Licorice-like thin atom and bond display"),
    "spacefill": StructureStyle("spacefill", "ball_stick", "cpk", "vdw", .28, .012, "8A8A8A", "matte-polymer", (-.58, -.50, 1.), "VMD/CPK-style space-filling display"),
    "soft_light": StructureStyle("soft_light", "ball_stick", "jmol", "covalent", .28, .060, "D0D5D9", "matte-polymer", (-.30, -.22, 1.), "soft-light scientific rendering with restrained specular response"),
    "coordination_polyhedra": StructureStyle("coordination_polyhedra", "polyhedra", "vesta", "vesta_radius_1", .28, .060, "7F7F7F", "ceramic", (-.45, -.35, 1.), "explicit coordination polyhedra; requires declared vertices or ligand geometry"),
}


def available_styles():
    """Return the registered style names in stable order."""
    return tuple(_STYLES)


def style(name="vesta"):
    """Resolve a named style and reject undocumented aliases."""
    if not isinstance(name, str) or name.casefold() not in _STYLES:
        raise ValueError(f"unknown structure style {name!r}; choose from {available_styles()}")
    return _STYLES[name.casefold()]


def _ase_elements():
    data = json.loads(_ASE_ASSET.read_text(encoding="utf-8"))
    if data.get("schema") != "scientific-ppt-illustration-structure-styles-v1":
        raise ValueError("unsupported structure style element asset")
    return data["elements"]


def _hex(rgb):
    return "".join(f"{max(0, min(255, int(round(float(v) * 255)))):02X}" for v in rgb)


def _palette(symbol, palette, *, path=None):
    if palette == "vesta":
        from vesta_palette import element_preset
        return element_preset(symbol, path=path).hex
    if palette == "chem3d":
        from molecules import element_style
        legacy = element_style("default")
        if symbol in legacy:
            return legacy[symbol][0]
        palette = "jmol"
    row = _ase_elements().get(symbol)
    if row is None:
        # Elements beyond the ASE radius table can still use the complete
        # bundled VESTA palette when that source contains them.
        from vesta_palette import element_preset
        return element_preset(symbol, path=path).hex
    return row[palette]


def _radius(symbol, radius_source, *, path=None):
    if radius_source == "vesta_radius_1":
        from vesta_palette import element_preset
        return element_preset(symbol, path=path).radius_1
    row = _ase_elements().get(symbol)
    if row is None:
        if radius_source == "vdw":
            raise ValueError(f"no bundled van der Waals radius for {symbol}")
        from vesta_palette import element_preset
        return element_preset(symbol, path=path).radius_1
    value = row["vdw_radius"] if radius_source == "vdw" else row["covalent_radius"]
    if value is None:
        if radius_source == "vdw":
            raise ValueError(f"no bundled van der Waals radius for {symbol}")
        value = row["covalent_radius"]
    return float(value)


def atom_color(symbol, style_name="vesta", *, path=None):
    """Resolve one shared molecular palette color for both render backends."""
    spec = style(style_name)
    if spec.palette == "vesta":
        # The source table is retained, with an explicit light organic scheme
        # so carbon and hydrogen do not disappear against white backgrounds.
        return {"C": "94A3B2", "H": "FAFBFC", "O": "F04444"}.get(
            symbol, _palette(symbol, spec.palette, path=path))
    return _palette(symbol, spec.palette, path=path)


def atom_display_radius(symbol, style_name="vesta", *, model="ball-stick", path=None):
    """Resolve a backend-independent molecular radius in coordinate units.

    Space filling uses the bundled ASE van der Waals radius directly. A
    missing value is an error rather than a silent covalent-radius substitute.
    Custom renderer radii are applied separately by that backend.
    """
    spec = style(style_name)
    if model == "spacefill":
        return _radius(symbol, "vdw", path=path)
    if model not in ("ball-stick", "licorice"):
        raise ValueError("model must be ball-stick, licorice, or spacefill")
    scale = spec.radius_scale * (1.35 if model == "ball-stick" else .42)
    return _radius(symbol, spec.radius_source, path=path) * scale


def bond_display_radius(style_name="vesta", *, model="ball-stick"):
    """Return the shared world-unit radius for rendered chemical bonds."""
    spec = style(style_name)
    if model == "spacefill":
        raise ValueError("spacefill does not draw chemical bonds")
    if model not in ("ball-stick", "licorice"):
        raise ValueError("model must be ball-stick, licorice, or spacefill")
    return spec.bond_width * (.54 if model == "licorice" else 1.0)


def atom_displays(structure, style_name="vesta", *, radius_scale=None, path=None):
    """Build explicit ``AtomDisplay`` records for a named style."""
    from ball_stick_scene import AtomDisplay
    spec = style(style_name)
    scale = spec.radius_scale if radius_scale is None else radius_scale
    if type(scale) not in (int, float) or scale <= 0:
        raise ValueError("radius_scale must be positive")
    return tuple(
        AtomDisplay(atom.index, _radius(atom.element, spec.radius_source, path=path) * scale,
                    atom_color(atom.element, style_name, path=path), spec.material)
        for atom in structure.atoms
    )


def prepare_ball_stick(structure, camera, style_name="vesta", *, chemistry="none", options=None, budget=None, path=None):
    """Prepare a native scene from a named style.

    ``coordination_polyhedra`` is intentionally rejected here because its
    topology needs explicit polyhedron vertices.  Use the existing polyhedron
    scene adapter for that style.
    """
    from ball_stick_scene import BallStickOptions, prepare_ball_stick as _prepare
    spec = style(style_name)
    if spec.kind != "ball_stick":
        raise ValueError("coordination_polyhedra needs an explicit polyhedron scene")
    options = options or BallStickOptions(bond_width=spec.bond_width, bond_color=spec.bond_color, light=spec.light)
    displays = atom_displays(structure, style_name, path=path)
    kwargs = {"options": options, "chemistry": chemistry}
    if budget is not None:
        kwargs["budget"] = budget
    return _prepare(structure, camera, displays, **kwargs)

