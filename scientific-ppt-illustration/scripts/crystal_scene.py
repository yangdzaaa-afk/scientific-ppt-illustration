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

from math import atan2, cos, degrees, fsum, hypot, isclose, radians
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
    """Bind explicit native-camera degrees, never a prefix of a range or a different unit."""
    q=unicodedata.normalize("NFKC",str(text or "")).casefold().replace("−","-")
    # A bilingual term is one name, not two independent preferences.
    q=re.sub(r"方位角\s*\(\s*azimuth\s*\)","方位角",q)
    q=re.sub(r"(俯仰角|仰角)\s*\(\s*elevation\s*\)",r"\1",q)
    names=re.compile(r"(?<![a-z])(?:azimuth|elevation)(?![a-z])|方位角|俯仰角|仰角|方位(?=\s*[为是:=+\d-])")
    value=re.compile(r"\s*(?:为|是|[:=]|设为|设成|to\b|of\b)?\s*([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))"
                     r"\s*(?:°|度|deg(?:ree)?s?\b)?(?=$|[\s,;。!?、]|\.(?:\s|$))")
    help_="Specify one affirmative numeric degree value per crystal camera angle (azimuth ±360°, elevation ±90°); no range, alternative or implied frame."
    angles={}
    for term in names.finditer(q):
        key='azimuth' if term[0] in ('azimuth','方位角','方位') else 'elevation'
        before=re.split(r'[;,。.!?]',q[:term.start()])[-1];tail=q[term.end():]
        m=value.match(tail)
        if m is None:
            # No numerical choice was made in an explicit keep/default clause.
            if (re.match(r"\s*(?:保持默认|使用默认|(?:at|as) (?:its |the )?default)",tail)
                    or re.search(r"(?:不(?:明确)?指定|without specifying)\s*(?:方位角或|azimuth or )?$",before)):
                continue
            raise ValueError(help_)
        after=tail[m.end():].lstrip()
        # Require a complete declaration. A spaced exponent, radian suffix,
        # interval, or other unit must not be truncated to its first number.
        next_angle=re.sub(r"^(?:(?:only\s+)?and\s+(?:leave\s+)?|且|和|与|、)","",after).lstrip()
        if after and after[0] not in ',;。.!' and not names.match(next_angle):
            raise ValueError(help_)
        if (re.search(r"不要|无需|别|不采用|不使用|禁止|忽略|只读|仅检查|只检查|不按|(?:\b(?:no|not|never|without|avoid|ignore|instead of|read.only|inspect only))\b",before)
                or re.search(r"如果|是否|大约|大概|不确定|\b(?:if|whether|maybe|about)\b",before)
                or re.search(r"[?？]",q)
                or re.match(r"[,、]\s*[+\-\d.]",after)
                or key in angles or abs(float(m[1]))>(360 if key=='azimuth' else 90)):
            raise ValueError(help_)
        angles[key]=float(m[1])
    if angles and re.search(r"滚转|\broll\b|xy_from_x_toward_y|从\s*[+]?[xyz]\s*向\s*[+]?[xyz]|朝上|水平向右",q):
        raise ValueError(help_)
    return angles.get('azimuth',DEFAULT_AZIMUTH),angles.get('elevation',DEFAULT_ELEVATION)


# Signed, source-bound observer directions, not an implicit plane annotation.
# A direction family, unspecified side or screen roll is *not* a single camera.
_INDEXED_CLAUSE = re.compile(
    r"从\s*(?:\[([^\[\]]{1,42})\]\s*(?:晶带轴|晶向|方向|一侧)?|"
    r"\(([^()]{1,42})\)\s*(?:晶面|面)?\s*(?:的)?\s*正法(?:线|向)(?:方向)?)\s*"
    r"(?:方向)?\s*(?:看向|望向|朝向)\s*(?:晶胞)?原点")
_INDEXED_CUE = re.compile(
    r"(?:从|沿|正对|面向|view(?:ed)?\s+(?:from|along))\s*[+\-]?\s*[\[(<{⟨][^。;；，]{0,55}"
    r"(?:看|观察|视角|投影|望向|朝向|法线|法向|晶带轴|origin)|"
    r"\[[^\[\]]{1,42}\]\s*(?:方向|晶向|晶带轴)\s*(?:观察|投影|视角)|"
    r"\([^()]{1,42}\)\s*(?:晶面|面)?\s*(?:的)?\s*(?:正|负)?法(?:线|向)\s*(?:方向)?\s*(?:观察|投影|视角)",re.I)
_VIEW_HELP='指定单一观察方向：从 [u v w] 晶向看向原点，或从 (h k l) 晶面的正法向看向原点；不猜测方向族、正反面或屏幕滚转。'


def split_indexed_view(text):
    """Return the rest of the request and any explicit signed observer indices."""
    source=unicodedata.normalize('NFKC',str(text or '')).replace('−','-')
    source=re.sub(r'(\d)[\u0304\u0305]',r'-\1',source)
    hits=list(_INDEXED_CLAUSE.finditer(source))
    if not hits:
        if _INDEXED_CUE.search(source):raise ValueError(_VIEW_HELP)
        return text,None
    if len(hits)!=1:raise ValueError(_VIEW_HELP)
    m=hits[0];rest=source[:m.start()]+' '+source[m.end():]
    before=re.split(r'[，。；;,!！?？]',source[:m.start()])[-1]
    if (re.search(r'(?:不|别|禁止|无需|避免|排除|取消|忽略|标注|标出|箭头)',before)
            or re.search(r'(?:只|仅)(?:检查|审查|核对|分析|查看)|只读|read.only|inspect only|不要(?:创建|生成|修改|导出|写入)',source,re.I)
            or re.match(r'(?:的?箭头|的?标注|的?连线)',source[m.end():].lstrip())
            or _INDEXED_CUE.search(rest)
            or re.search(r'方位角?|仰角|俯角|azimuth|elevation|滚转|roll\b|朝上|水平向右|顺时针|逆时针',rest,re.I)):
        raise ValueError(_VIEW_HELP)
    raw=(m[1] or m[2]).strip()
    parts=re.split(r'[,\s]+',raw) if re.search(r'[,\s]',raw) else re.findall(r'[+-]?\d',raw)
    if (len(parts) not in (3,4) or not all(re.fullmatch(r'[+-]?\d{1,4}',v) for v in parts)
            or not re.search(r'[,\s]',raw) and ''.join(parts)!=raw):
        raise ValueError(_VIEW_HELP)
    indices=tuple(map(int,parts))
    if not any(indices) or max(map(abs,indices))>1000:raise ValueError(_VIEW_HELP)
    return rest,('direct_direction' if m[1] is not None else 'reciprocal_plane_normal',indices)


def _indexed_camera(structure,kind,indices):
    if structure is None:raise ValueError('Indexed crystal view needs the original source lattice')
    direct=kind=='direct_direction'
    coeff=indices
    if len(indices)==4:
        h,k,i,l=indices
        if h+k+i or not _hex_axes(structure):
            raise ValueError('Four-index views require conventional hexagonal axes and index 3 = -index 1 -index 2')
        # For directions a3=-a1-a2. For a plane normal the redundant
        # third index is removed; those are *not* interchangeable operations.
        coeff=(h-i,k-i,l) if direct else (h,k,l)
    basis=structure.lattice if direct else structure.lattice_geometry.reciprocal(two_pi=False)
    xyz=tuple(fsum(c*v[d] for c,v in zip(coeff,basis)) for d in range(3))
    n=hypot(*xyz)
    if not n:raise ValueError('Cannot resolve zero observer direction')
    u=tuple(v/n for v in xyz);horizontal=hypot(u[0],u[2])
    # Spatial.Camera view_direction points from the scene towards the viewer;
    # its elevation is measured from the world XZ plane (not the lattice ab plane).
    az=degrees(atan2(u[0],u[2])) if horizontal>1e-12 else 0.
    el=degrees(atan2(u[1],horizontal)) if horizontal>1e-12 else (90. if u[1]>0 else -90.)
    return {'azimuth':az,'elevation':el,'indexed_view':{
        'kind':kind,'indices':list(indices),'three_axis_coefficients':list(coeff),
        'unit_toward_observer':list(u),'source_sha256':structure.source_sha256,
        'convention':'Observer on the signed source direction looking toward the lattice origin; existing orthographic roll, no diffraction or structure inference.'}}


def unpack_indexed_camera(structure,camera):
    """Keep the reproducible source declaration separate from native Camera kwargs."""
    view=dict(camera or {});receipt=view.pop('indexed_view',None)
    if receipt is not None:
        if (not isinstance(receipt,dict) or receipt.get('kind') not in ('direct_direction','reciprocal_plane_normal')
                or not isinstance(receipt.get('indices'),list) or len(receipt['indices']) not in (3,4)
                or any(type(v) is not int or abs(v)>1000 for v in receipt['indices']) or not any(receipt['indices'])):
            raise ValueError('Invalid signed lattice camera declaration')
        expected=_indexed_camera(structure,receipt['kind'],tuple(receipt['indices']))
        if receipt!=expected['indexed_view'] or any(view.get(k)!=expected[k] for k in ('azimuth','elevation')):
            raise ValueError('Indexed camera differs from the bound source lattice and observer side')
    return view,receipt


def options_from_request(text, *, structure=None):
    """Only options the user actually stated: supercell, hkl planes, camera."""
    from periodic_site_labels import requested as site_callouts_requested
    callouts=site_callouts_requested(text)
    text, indexed = split_indexed_view(text)
    options = {'site_callouts':True} if callouts else {}
    supercell = _parse_supercell(text)
    if supercell:
        options["supercell"] = list(supercell)
    from miller_section_request import parse as bound_sections
    rest,bound,slices=bound_sections(text,structure,_parse_planes)
    planes = _parse_planes(rest, structure)+bound
    if slices:options["slices"]=slices
    if planes:
        options["planes"] = planes
    azimuth, elevation = _parse_angles(text)
    if indexed:
        options['camera']=_indexed_camera(structure,*indexed)
    elif azimuth != DEFAULT_AZIMUTH or elevation != DEFAULT_ELEVATION:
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


def _annotations(planes,slices):
    from crystal_geometry import MillerPlane,MillerSlice
    return ([MillerPlane(**{**p,"hkl":tuple(p["hkl"])}) for p in planes],
            [MillerSlice(**{**s,"hkl":tuple(s["hkl"])}) for s in slices])


def _fit_view(structure, colors, counts, planes, view, viewport,*,slices=()):
    """Fit the *emitted* primitive boxes, including fixed-size text and markers."""
    from crystal_geometry import Supercell
    from scene_periodic_structure import prepare_periodic_scene
    from spatial_geometry import Camera
    left,top,right,bottom=viewport
    if min(right-left,bottom-top)<=0:
        raise ValueError("No space for crystal after reserving titles and margins")
    cell=Supercell(tuple(counts))
    sections,intervals=_annotations(planes,slices)
    current={**view, "origin":[0.,0.]}
    for _ in range(12):
        plan=prepare_periodic_scene(structure,colors,cell,Camera(**current),planes=sections,slices=intervals)
        x,y,r,b=plan.bounds
        factor=min((right-left)/(r-x),(bottom-top)/(b-y))
        if factor>=1:
            current["origin"]=[(left+right-x-r)/2,(top+bottom-y-b)/2]
            return current
        current["scale"]*=factor*.95
    raise ValueError("Crystal plus fixed-size labels cannot fit page; reduce supercell or increase page size")


def build_scene(structure, *, destination_name="crystal", page=DEFAULT_PAGE,
                supercell=(1, 1, 1), planes=(), slices=(), camera=None, colors=None,
                title=None, subtitle=None, site_callouts=False):
    """Assemble a Scene IR dict (schema_version 1) with one crystal object."""
    width, height = page
    if any(not MIN_PAGE <= float(v) <= MAX_PAGE for v in (width, height)):
        raise ValueError("page size outside 90..5040 logical px")
    view = {"origin": [width / 2, height / 2 + 20], "scale": DEFAULT_SCALE,
            "azimuth": DEFAULT_AZIMUTH, "elevation": DEFAULT_ELEVATION}
    camera, indexed_view = unpack_indexed_camera(structure,camera)
    view.update(camera)
    colors = colors or element_colors(structure)
    if not ({"origin", "scale"} & (camera or {}).keys()):
        view = _fit_view(structure, colors, supercell, planes, view,
                         (12, 68 if title else 12, width-12, height-(54 if subtitle else 12)),slices=slices)
    geometry = {
        "structure": structure.record(),
        "colors": colors,
        "camera": view,
    }
    if any(int(v) != 1 for v in supercell):
        geometry["supercell"] = {"counts": [int(v) for v in supercell]}
    if planes:
        geometry["planes"] = list(planes)
    if slices:geometry["slices"]=list(slices)
    if site_callouts:
        from periodic_site_labels import affected
        from scene_periodic_structure import prepare_periodic_scene
        from crystal_geometry import Supercell
        from spatial_geometry import Camera
        if site_callouts is not True or title or subtitle:
            raise ValueError('Callouts support one source crystal on a new page, not surrounding authored content')
        sections,intervals=_annotations(planes,slices)
        base=prepare_periodic_scene(structure,colors,Supercell(tuple(supercell)),Camera(**view),planes=sections,slices=intervals)
        selected=affected(base.crystal)
        if selected:geometry['site_callouts']=[width,height]
    objects = []
    if title:
        objects.append({"id": "title", "type": "text",
                        "geometry": {"x": 40, "y": 18, "width": width - 80, "height": 40,
                                     "text": title},
                        "style": {"font_size": 22, "text_color": "1F2D3A"}})
    objects.append({"id": destination_name, "type": "periodic_structure", "geometry": geometry,
                    **({"metadata": {"indexed_view": indexed_view}} if indexed_view else {})})
    if subtitle:
        objects.append({"id": "source", "type": "text",
                        "geometry": {"x": 40, "y": height - 46, "width": width - 80, "height": 32,
                                     "text": subtitle},
                        "style": {"font_size": 13, "text_color": "4A5A68"}})
    return {
        "schema_version": 1,
        "page": {"width": int(width), "height": int(height)},
        "objects": objects,
        "metadata": {"generator": "crystal_scene", "source": "crystal_structure route",
                     **({"indexed_view": indexed_view} if indexed_view else {}),
                     **({"callout_label_count":len(selected)} if site_callouts and selected else {})},
    }
