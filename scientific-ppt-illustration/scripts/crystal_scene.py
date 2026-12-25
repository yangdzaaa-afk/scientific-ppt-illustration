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

from math import cos, hypot, isclose, radians
import re
import unicodedata
from pathlib import Path

from periodic_structure import read_periodic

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
    match = re.search(r"(?<![\d.x×*+-])(\d+)[x×*](\d+)[x×*](\d+)(?![\d.x×*])", compact, re.I)
    if match:
        return tuple(int(v) for v in match.groups())
    if re.search(r"\d[x×*]\d", compact, re.I):
        raise ValueError("Use three positive integer supercell counts (NxMxK)")
    match = re.search(r"(?:超胞|supercell)(?:为|是|:|=)?(\d+)(?![\d.])", compact, re.I)
    if match:
        n = int(match.group(1))
        return (n, n, n)
    return None


def _hex_axes(structure):
    if structure is None:
        return False
    a, b, c = structure.lattice
    norm = [hypot(*v) for v in (a, b, c)]
    def cosine(u, v, i, j):
        return sum(x*y for x,y in zip(u,v))/(norm[i]*norm[j])
    # Conventional hexagonal axes only. Do not reinterpret rhombohedral or
    # arbitrarily transformed cells just because the user typed four indices.
    return (isclose(norm[0],norm[1],rel_tol=1e-4)
            and abs(cosine(a,b,0,1)-cos(radians(120))) < 1e-4
            and abs(cosine(a,c,0,2)) < 1e-4 and abs(cosine(b,c,1,2)) < 1e-4)


def _parse_planes(text, structure):
    planes = []
    source = unicodedata.normalize("NFKC",str(text or "")).replace("−", "-")
    source = re.sub(r"(\d)[\u0304\u0305]", r"-\1", source)
    for match in re.finditer(r"\(([-+\d,\s]+)\)", source):
        before = re.split(r"[，,。；;！？!?]|但是|但|而是|而要|改画|\bbut\b",source[:match.start()],flags=re.I)[-1]
        if re.search(r"(?:不要|不画|不标|不显示|不绘制|无需|不用|不需要|别|忽略|排除|取消|omit|exclude|without|do not|don't)",before,re.I):
            continue
        if re.match(r"\s*(?:晶面|面)?\s*(?:先)?(?:不要画|不要标|不画|不标|不显示|别画|不绘制)", source[match.end():]):
            continue
        raw = match[1].strip()
        if not raw:
            continue
        if re.search(r"[,\s]",raw):
            parts = re.split(r"[,\s]+",raw)
        else:
            parts = re.findall(r"[+-]?\d",raw)
            if "".join(parts) != raw:
                raise ValueError("Malformed Miller plane indices")
        if len(parts) == 1:
            continue  # ordinary parenthetical number, not (hkl)
        if len(parts) not in (3,4) or not all(re.fullmatch(r"[+-]?\d+",x) for x in parts):
            raise ValueError("Supply (h k l) or hexagonal (h k i l); separate multi-digit indices with spaces")
        values = tuple(map(int,parts))
        if not any(values):
            raise ValueError("Miller plane (000) is undefined")
        if len(values)==4:
            h,k,i,l=values
            if i != -h-k or not _hex_axes(structure):
                raise ValueError("Four-index Miller planes require h+k+i=0 and conventional hexagonal axes")
            hkl=(h,k,l)
        else:
            hkl=values
        plane={"hkl":list(hkl),"offset":0.5 if max(hkl)>0 else -0.5,
               "label":"("+" ".join(map(str,values))+")"}
        if plane not in planes:
            planes.append(plane)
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


def options_from_request(text, *, structure=None):
    """Only options the user actually stated: supercell, hkl planes, camera."""
    options = {}
    supercell = _parse_supercell(text)
    if supercell:
        options["supercell"] = list(supercell)
    planes = _parse_planes(text, structure)
    if planes:
        options["planes"] = planes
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


def _fit_view(structure, colors, counts, planes, view, viewport):
    """Fit the *emitted* primitive boxes, including fixed-size text and markers."""
    from crystal_geometry import MillerPlane, Supercell
    from scene_periodic_structure import prepare_periodic_scene
    from spatial_geometry import Camera
    left,top,right,bottom=viewport
    if min(right-left,bottom-top)<=0:
        raise ValueError("No space for crystal after reserving titles and margins")
    cell=Supercell(tuple(counts))
    sections=[MillerPlane(**{**p, "hkl": tuple(p["hkl"])}) for p in planes]
    current={**view, "origin":[0.,0.]}
    for _ in range(12):
        plan=prepare_periodic_scene(structure,colors,cell,Camera(**current),planes=sections)
        x,y,r,b=plan.bounds
        factor=min((right-left)/(r-x),(bottom-top)/(b-y))
        if factor>=1:
            current["origin"]=[(left+right-x-r)/2,(top+bottom-y-b)/2]
            return current
        current["scale"]*=factor*.95
    raise ValueError("Crystal plus fixed-size labels cannot fit page; reduce supercell or increase page size")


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
    colors = colors or element_colors(structure)
    if not ({"origin", "scale"} & (camera or {}).keys()):
        view = _fit_view(structure, colors, supercell, planes, view,
                         (12, 68 if title else 12, width-12, height-(54 if subtitle else 12)))
    geometry = {
        "structure": structure.record(),
        "colors": colors,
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
