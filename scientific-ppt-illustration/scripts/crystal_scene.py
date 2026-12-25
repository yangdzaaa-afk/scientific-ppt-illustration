# SPDX-License-Identifier: MIT
"""CIF/POSCAR -> executable Scene IR for the crystal_structure route.

The native crystal vocabulary already exists: `periodic_structure` Scene IR
adapter (periodic_structure.py) compiles explicit positions, cell edges,
basis-axis labels and Miller sections into editable PowerPoint objects with a
full periodic record preserved in native metadata.  This module only joins the
existing pieces for the unified entry:

* read a CIF (expanding declared symmetry through periodic_symmetry) or a
  POSCAR into a `PeriodicStructure`;
* assign the VESTA element colours (explicit six-digit RGB);
* assemble a small Scene IR scene (page, title, crystal object) from
  request-stated options (supercell, Miller planes, camera angles).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from periodic_structure import PeriodicStructure, PeriodicBudget, read_periodic

DEFAULT_PAGE = (1200, 675)
MIN_PAGE = 90
MAX_PAGE = 5040
DEFAULT_SCALE = 80.0
DEFAULT_ELEVATION = 25.0
DEFAULT_AZIMUTH = 35.0


def load_structure(path, *, expand_symmetry=True):
    """Read CIF or POSCAR; declared symmetry is expanded when present.

    ``expand_symmetry`` uses periodic_symmetry.expand_cif, which parses only the
    declared operations (no group search).  A P1 CIF is returned as is.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".json":
        payload = path.read_text(encoding="utf-8-sig")
        raise ValueError("Use a .cif, .vasp or POSCAR text file for the crystal structure")
    if suffix in {".poscar", ".vasp"} or path.name.upper() in {"POSCAR", "CONTCAR"}:
        return read_periodic(path, format="poscar")
    if suffix in {".cif", ".mcif"}:
        raw = path.read_bytes()
        if expand_symmetry:
            try:
                from periodic_symmetry import expand_cif

                expanded = expand_cif(raw, source_name=path.name,
                                      provenance=("crystal_structure route",))
                return expanded.periodic
            except ImportError:
                pass
            except ValueError:
                # P1 or already-explicit files parse directly; a malformed file
                # still raises the clearer read_periodic error below.
                pass
        return read_periodic(path, format="cif")
    raise ValueError(f"Unsupported structure file {path.name}; supply .cif, .vasp or POSCAR")


def _parse_supercell(text):
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or "")))
    match = re.search(r"(\d)\s*[x×*]\s*(\d)\s*[x×*]\s*(\d)", compact, re.I)
    if match:
        return tuple(int(v) for v in match.groups())
    match = re.search(r"(?:超胞|supercell)\s*(?:为|是|:|：)?\s*(\d)", compact)
    if match:
        n = int(match.group(1))
        return (n, n, n)
    return None


def _parse_planes(text):
    planes = []
    for match in re.finditer(r"[\(（]\s*(-?\d)\s*(-?\d)?\s*(-?\d)?\s*[\)）]", str(text or "")):
        values = [int(v) for v in match.groups() if v is not None]
        if len(values) == 2:
            values.append(0)
        if len(values) == 3 and any(values):
            hkl = tuple(values)
            if hkl not in planes:
                planes.append(hkl)
    return planes


def _parse_angles(text):
    compact = unicodedata.normalize("NFKC", str(text or "")).casefold()
    azimuth = DEFAULT_AZIMUTH
    elevation = DEFAULT_ELEVATION
    match = re.search(r"方位角?\s*(?:为|是|:|：|=)?\s*(-?\d+(?:\.\d+)?)", compact)
    if match:
        azimuth = float(match.group(1))
    match = re.search(r"(?:仰角|俯仰角|elevation)\s*(?:为|是|:|：|=)?\s*(-?\d+(?:\.\d+)?)", compact)
    if match:
        elevation = float(match.group(1))
    return azimuth, elevation


def options_from_request(text):
    """Only options the user actually stated: supercell, hkl planes, camera."""
    options = {}
    supercell = _parse_supercell(text)
    if supercell:
        options["supercell"] = list(supercell)
    planes = _parse_planes(text)
    if planes:
        options["planes"] = [{"hkl": list(hkl), "offset": 0.5, "label": "(" + " ".join(str(v) for v in hkl) + ")"}
                             for hkl in planes]
    azimuth, elevation = _parse_angles(text)
    if azimuth != DEFAULT_AZIMUTH or elevation != DEFAULT_ELEVATION:
        options["camera"] = {"azimuth": azimuth, "elevation": elevation}
    return options


def element_colors(structure, *, palette=None):
    """VESTA element colours (explicit RGB), optionally overridden by palette."""
    from vesta_palette import periodic_colors

    elements = sorted({site.element for site in structure.sites})
    try:
        colours = periodic_colors(elements)
    except ValueError:
        # Unknown element: fall back to a neutral grey so the layout still compiles.
        colours = {element: "9AA5B1" for element in elements}
    if palette:
        for element, value in palette.items():
            if element in colours:
                colours[element] = str(value).lstrip("#").upper()
    return colours


def build_scene(structure, *, destination_name="crystal", page=DEFAULT_PAGE,
                supercell=(1, 1, 1), planes=(), camera=None, colors=None,
                title=None, subtitle=None):
    """Assemble a Scene IR dict (schema_version 1) with one crystal object."""
    width, height = page
    if any(not MIN_PAGE <= float(v) <= MAX_PAGE for v in (width, height)):
        raise ValueError("page size outside 90..5040 logical px")
    view = {"origin": [width / 2, height / 2 + 20], "scale": DEFAULT_SCALE,
            "azimuth": DEFAULT_AZIMUTH, "elevation": DEFAULT_ELEVATION}
    view.update(camera or {})
    geometry = {
        "structure": structure.record(),
        "colors": colors or element_colors(structure),
        "camera": view,
    }
    if any(int(v) != 1 for v in supercell):
        geometry["supercell"] = {"counts": [int(v) for v in supercell]}
    if planes:
        geometry["planes"] = list(planes)
    objects = []
    if title:
        objects.append({"id": "title", "type": "text",
                        "geometry": {"x": 40, "y": 18, "width": width - 80, "height": 40,
                                     "text": title},
                        "style": {"font_size": 22, "text_color": "1F2D3A"}})
    objects.append({"id": destination_name, "type": "periodic_structure", "geometry": geometry})
    if subtitle:
        objects.append({"id": "source", "type": "text",
                        "geometry": {"x": 40, "y": height - 46, "width": width - 80, "height": 32,
                                     "text": subtitle},
                        "style": {"font_size": 13, "text_color": "4A5A68"}})
    return {
        "schema_version": 1,
        "page": {"width": int(width), "height": int(height)},
        "objects": objects,
        "metadata": {"generator": "crystal_scene", "source": "crystal_structure route"},
    }
