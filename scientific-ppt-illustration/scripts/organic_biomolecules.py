# SPDX-License-Identifier: MIT
"""Editable schematic projections. No conformer, sequence or linkage inference."""

from collections import defaultdict
from itertools import combinations, permutations
from math import hypot

from chemdraw_ole import SchemeScale
from native_diagrams import group
from organic_projections import BACK, INK, PT, _extent, _text
from pptx_primitives import U, el
from scientific_components import polygon
from visual_scenes import rounded_path

# NCBI SNFG, Tables 1 and 2. Restrict the vocabulary to C1 donors.
SNFG = {
    "Glc": ("circle", "0072BC"),
    "Man": ("circle", "00A651"),
    "Gal": ("circle", "FFD400"),
    "GlcNAc": ("square", "0072BC"),
    "ManNAc": ("square", "00A651"),
    "GalNAc": ("square", "FFD400"),
    "Fuc": ("triangle", "ED1C24"),
}
GEOMETRIES = {
    # Explicit ligand slots, as documented. Depth sign distinguishes both wedges.
    "square_planar": [(0, -76, 0), (76, 0, 0), (0, 76, 0), (-76, 0, 0)],
    "tetrahedral": [(57, -65, 0), (-57, -65, 0), (-46, 68, -1), (46, 68, 1)],
    "octahedral": [
        (0, -106, 0),
        (76, -39, -1),
        (-76, -39, -1),
        (76, 39, 1),
        (-76, 39, 1),
        (0, 106, 0),
    ],
}


def _line(c, name, points, width, color=INK, radius=0):
    line = c.path(name, rounded_path(points, radius), None, color, width)
    line._element.spPr.ln.set("cap", "rnd")
    return line


def _caption(c, name, label, x):
    _text(c, name, label, x, 363, 13, INK, True)


def aldose(sides):
    """Return configurational series and the IUPAC aldohexose stem."""
    if (
        not isinstance(sides, list)
        or len(sides) != 4
        or not set(sides) <= {"left", "right"}
    ):
        raise ValueError("Give four Fischer OH sides from C2 through C5")
    # Standard Fischer positions for the eight D-aldohexoses. Their L mirrors
    # invert every stereocentre, including the reference centre at C5.
    stems = {
        "RRR": "allo",
        "LRR": "altro",
        "RLR": "gluco",
        "LLR": "manno",
        "RRL": "gulo",
        "LRL": "ido",
        "RLL": "galacto",
        "LLL": "talo",
    }
    key = "".join("R" if v == sides[-1] else "L" for v in sides[:3])
    return ("D" if sides[-1] == "right" else "L"), stems[key]


def _sugar(c, page, pt, lw, accent):
    # Established Haworth view: ring oxygen at the rear right, then C1..C5 clockwise.
    sides = page.get("oh_sides")
    series, stem = aldose(sides)
    upper = series == "D"
    with group(c, "Fischer", oh_sides=sides, role="aldohexose projection"):
        x = 119
        _text(c, "C1", "CHO", x, 80, pt)
        _text(c, "C6", "CH_{2}OH", x, 315, pt)
        _line(c, "Backbone", [(x, 99), (x, 295)], lw)
        for i, side in enumerate(sides):
            y = 130 + 45 * i
            _line(c, f"C{i + 2} / horizontal", [(x - 37, y), (x + 37, y)], lw)
            for sign, label in [
                (-1, "HO" if side == "left" else "H"),
                (1, "OH" if side == "right" else "H"),
            ]:
                w, _ = _extent(label, pt)
                _text(c, f"C{i + 2} / {label}", label, x + sign * (38 + w / 2), y, pt)
        _caption(c, "Open chain", "Fischer projection", x)
    for anomer, x in [("α", 375), ("β", 651)]:
        directions = [
            upper == (anomer == "β"),
            *[v == "left" for v in sides[:3]],
            upper,
        ]
        with group(
            c,
            anomer + " pyranose",
            role="Haworth projection",
            anomer=anomer,
            up=directions,
            oh_sides=sides,
        ):
            y = 202
            sites = [
                (x + 81, y),
                (x + 42, y + 43),
                (x - 42, y + 43),
                (x - 81, y),
                (x - 42, y - 43),
            ]
            oxygen = (x + 42, y - 43)
            _text(c, "Ring oxygen", "O", *oxygen, pt)
            _line(c, "C5–O", [sites[4], (oxygen[0] - 14, oxygen[1])], lw)
            _line(c, "O–C1", [(oxygen[0] + 10, oxygen[1] + 11), sites[0]], lw)
            for i in range(4):
                _line(
                    c,
                    f"C{i + 1}–C{i + 2}",
                    sites[i : i + 2],
                    lw * (2.7 if i == 1 else 1.45 if i in (0, 2) else 1),
                )
            for i, ((u, v), up) in enumerate(zip(sites, directions, strict=True), 1):
                label = "CH_{2}OH" if i == 5 else "OH"
                # Align the attached atom to its bond. The two inward labels
                # on the C3/C5 axis share a lane in some L configurations.
                a = u + (_extent(label, pt)[0] - _extent(label[0], pt)[0]) / 2
                if i == 4 or (i == 2 and up):
                    label = "HO"
                    a = u - (a - u)
                inward = (i == 3 and up and not upper) or (i == 5 and not up)
                arm = 16 if inward else 28 if i == 2 and up else 42
                sign = -1 if up else 1
                col = accent if i == 1 else INK
                _line(c, f"C{i} substituent", [(u, v), (u, v + sign * arm)], lw, col)
                _text(
                    c, f"C{i} group", label, a, v + sign * (arm + 16), pt, col, i == 1
                )
            _caption(c, "Anomer", f"{anomer}-{series}-{stem}pyranose", x)


def glycan_tree(page):
    """Return depth and leaf lanes for a single, connected, explicit C1-donor tree."""
    residues, links, root = page["residues"], page["links"], page["root"]
    if (
        not isinstance(residues, dict)
        or not 2 <= len(residues) <= 24
        or root not in residues
    ):
        raise ValueError("Give one reducing end and 2–24 residues")
    if not set(residues.values()) <= SNFG.keys():
        raise ValueError("Unsupported SNFG identity")
    children = {k: [] for k in residues}
    donors = set()
    occupied = set()
    for child, parent, anomer, donor, acceptor in links:
        if (
            child not in residues
            or parent not in residues
            or child == parent
            or child == root
            or child in donors
        ):
            raise ValueError("Every non-root residue must have one parent")
        if (
            type(donor) != int
            or donor != 1
            or type(acceptor) != int
            or acceptor not in (2, 3, 4, 6)
            or anomer not in ("α", "β")
        ):
            raise ValueError("Specify anomer, donor C1 and acceptor C2, C3, C4 or C6")
        if (
            (parent, acceptor) in occupied
            or acceptor == 2
            and residues[parent].endswith("NAc")
            or acceptor == 6
            and residues[parent] == "Fuc"
        ):
            raise ValueError("Unavailable acceptor position")
        occupied.add((parent, acceptor))
        donors.add(child)
        children[parent].append((acceptor, child))
    lanes = {}
    leaves = 0

    def visit(key, depth):
        nonlocal leaves
        # Start at the bottom left and proceed clockwise on the page.
        ys = [visit(k, depth + 1) for _, k in sorted(children[key])]
        if not ys:
            y = leaves
            leaves += 1
        else:
            y = (ys[0] + ys[-1]) / 2
        lanes[key] = (depth, y)
        return y

    visit(root, 0)
    if len(lanes) != len(residues):
        raise ValueError("Disconnected or cyclic glycan")
    if leaves > 4 or max(d for d, _ in lanes.values()) > 7:
        raise ValueError("Reduce branch count or chain depth")
    return lanes


def _symbol(c, name, residue, x, y, r):
    shape, color = SNFG[residue]
    if shape == "circle":
        c.ellipse(name, x - r, y - r, 2 * r, 2 * r, color, "17242D", 1.4)
    elif shape == "square":
        c.rect(name, x - r, y - r, 2 * r, 2 * r, color, "17242D")
    else:
        c.path(
            name,
            polygon([(x, y - r), (x + r, y + r), (x - r, y + r)]),
            color,
            "17242D",
            1.2,
        )


def _glycan(c, page, pt, lw, accent):
    lanes = glycan_tree(page)
    depth = max(v[0] for v in lanes.values())
    height = max(v[1] for v in lanes.values())
    dx = min(126, 640 / depth)
    dy = min(147, 243 / max(1, height))
    positions = {
        k: (400 + (depth / 2 - d) * dx, 194 + (height / 2 - y) * dy)
        for k, (d, y) in lanes.items()
    }
    r = 19 if depth <= 5 else 15
    with group(c, "Linkages", links=page["links"], root=page["root"]):
        for child, parent, a, n, m in page["links"]:
            p, q = positions[child], positions[parent]
            name = child + " to " + parent
            _line(c, name, [p, q], lw)
            x, y = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            label = f"{a}{n}-{m}"
            w, h = _extent(label, 12)
            c.rect(name + " / clearance", x - w / 2, y - h / 2, w, h, "FFFFFF")
            _text(c, name + " / linkage", label, x, y, 12, INK)
    with group(c, "SNFG", role="glycan topology", residues=page["residues"]):
        for k, (x, y) in positions.items():
            residue = page["residues"][k]
            _symbol(c, k + " / " + residue, residue, x, y, r)
    labels = list(dict.fromkeys(page["residues"].values()))
    pitch = min(145, 735 / len(labels))
    with group(c, "Residue key"):
        for i, name in enumerate(labels):
            x = 400 + pitch * (i - (len(labels) - 1) / 2)
            _symbol(c, name + " / key", name, x - 34, 366, 10)
            _text(c, name, name, x + 15, 366, 12)


def peptide_links(page):
    chains = page["chains"]
    if not isinstance(chains, dict) or not 1 <= len(chains) <= 2:
        raise ValueError("Supply one or two explicit peptide sequences")
    for k, seq in chains.items():
        if (
            len(k) != 1
            or not isinstance(seq, str)
            or not 2 <= len(seq) <= 32
            or not set(seq) <= set("ACDEFGHIKLMNPQRSTVWY")
        ):
            raise ValueError(
                "Use chain letters and standard one-letter amino acid codes"
            )
    used = set()
    pairs = []
    for a, i, b, j in page["disulfides"]:
        for k, n in [(a, i), (b, j)]:
            if (
                k not in chains
                or type(n) != int
                or not 1 <= n <= len(chains[k])
                or chains[k][n - 1] != "C"
                or (k, n) in used
            ):
                raise ValueError(
                    "Disulfide requires two unused cysteines at valid positions"
                )
            used.add((k, n))
        if (list(chains).index(a), i) > (list(chains).index(b), j):
            a, i, b, j = b, j, a, i
        pairs.append((a, i, b, j))
    if not 1 <= len(pairs) <= 5:
        raise ValueError("Declare one to five disulfide pairs explicitly")
    for (a, i, b, j), (m, p, n, q) in combinations(pairs, 2):
        if a == b == m == n and max(i, p) < min(j, q):
            raise ValueError("Overlapping same-chain spans require a different layout")
        if a == m and b == n and a != b and (i - p) * (j - q) < 0:
            raise ValueError("Crossing interchain bridges require a different layout")
    return sorted(pairs)


def _peptide(c, page, pt, lw, accent):
    pairs = peptide_links(page)
    same_chain = {(a, n) for a, i, b, j in pairs if a == b for n in (i, j)}
    chains = page["chains"]
    cols = max(map(len, chains.values()))
    dx = min(35, 620 / (cols - 1))
    positions = {}
    for row, (chain, seq) in enumerate(chains.items()):
        y = 211 if len(chains) == 1 else (147, 289)[row]
        x = 400 - (len(seq) - 1) * dx / 2
        with group(c, "Chain " + chain, role="peptide sequence", sequence=seq):
            _text(c, "Chain ID", chain, x - 48, y, 16, INK, True)
            for i, res in enumerate(seq, 1):
                u = x + (i - 1) * dx
                positions[chain, i] = (u, y)
                if res == "C":
                    c.ellipse(
                        f"{chain}{i} highlight", u - 9.6, y - 11, 19.2, 22, "D6F0EB"
                    )
                _text(
                    c,
                    f"{chain}{i} / {res}",
                    res,
                    u,
                    y,
                    13,
                    accent if res == "C" else INK,
                    res == "C",
                )
                if i % 5 == 0 or i == 1:
                    offset = 26 if row else -26
                    if (chain, i) in same_chain:
                        offset = -offset
                    _text(
                        c,
                        "Residue index",
                        str(i),
                        u,
                        y + offset,
                        9.5,
                        BACK,
                    )
    with group(c, "Disulfides", pairs=pairs):
        for a, i, b, j in pairs:
            x, y = positions[a, i]
            u, v = positions[b, j]
            if a == b:
                sign = 1 if y > 211 else -1
                ridge = y + sign * 62
                points = [
                    (x, y + sign * 14),
                    (x, ridge),
                    (u, ridge),
                    (u, y + sign * 14),
                ]
            else:
                points = [(x, y + 14), (x, y + 36), (u, v - 36), (u, v - 14)]
            _line(c, f"{a}{i}–{b}{j}", points, max(lw, 2.1), accent, 9)
    _text(
        c,
        "Bridge index",
        "    ·    ".join(f"{a}{i}–{b}{j}" for a, i, b, j in pairs),
        400,
        377,
        13,
        accent,
        True,
    )


def _bridge_segment(a, b):
    """Clip a straight bridge to its two authored ligand boxes (scene units)."""
    x, y, w, h = a
    dx, dy = b[0] - x, b[1] - y
    distance = hypot(dx, dy)
    if distance == 0:
        raise ValueError("Coincident bridge endpoints")
    u, v = dx / distance, dy / distance

    def trim(width, height):
        return min(width / abs(u) if u else distance, height / abs(v) if v else distance) / 2 + 3

    start, end = trim(w, h), distance - trim(*b[2:])
    if end - start < 10:
        raise ValueError("Shorten ligand labels to leave room for a bridge")
    points = [(x + t * u, y + t * v) for t in (start, end)]
    return points, (u, v)


def _bridge(c, name, a, b, label, pt, lw, accent):
    points, (u, v) = _bridge_segment(a, b)
    x, y = a[:2]
    dx, dy = b[0] - x, b[1] - y
    line = _line(c, name, points, max(1.2, lw * 0.8), accent)
    line._element.spPr.ln.append(el("prstDash", val="dash"))
    size = max(10, pt * 0.82)
    width, height = _extent(label, size)
    offset = (abs(v) * width + abs(u) * height) / 2 + 6
    if u < 0 or (not u and v < 0):
        offset = -offset
    mx = x + dx / 2 + offset * v
    my = y + dy / 2 - offset * u
    if not width / 2 < mx < 800 - width / 2 or not 50 + height / 2 < my < 350 - height / 2:
        raise ValueError("Bridge label exceeds the drawing area")
    _text(c, name + " label", label, mx, my, size, accent, True)


def _check_stereo(kind, labels, stereo):
    """Check explicit labels for repeated sites without assigning an isomer."""
    if stereo not in ("cis", "trans", "fac", "mer"):
        raise ValueError("Use cis, trans, fac or mer stereochemistry")
    if kind == "tetrahedral" or (kind != "octahedral" and stereo in ("fac", "mer")):
        raise ValueError("Stereochemistry label incompatible with coordination geometry")
    # Only check unambiguous repeated literal labels. Different names or binding
    # notations are not treated as interchangeable chemical identities.
    opposite = ((0, 2), (1, 3)) if kind == "square_planar" else ((0, 5), (1, 4), (2, 3))
    count = 3 if stereo in ("fac", "mer") else 2
    # The official projection displays terminal ammonia from either side.
    # Recognize only this known orientation equivalence (CO and OC may differ).
    ammonia = {"NH_{3}", "H_{3}N", "NH3", "H3N", "NH₃", "H₃N"}
    labels = [label.removeprefix("κ ") for label in labels]
    labels = ["NH3" if label in ammonia else label for label in labels]
    repeated = {label for label in labels if labels.count(label) == count}
    if not repeated:
        raise ValueError("Stereochemistry needs an identifiable repeated ligand pair or trio")
    for label in repeated:
        across = any(labels[i] == labels[j] == label for i, j in opposite)
        if across != (stereo in ("trans", "mer")):
            raise ValueError("Stereochemistry conflicts with ordered ligand positions")


def _coord_bond_name(index, z):
    suffix = " toward" if z > 0 else " away" if z < 0 else ""
    return f"Site {index}{suffix}"


def _coord_bond_paths(cx, cy, site, w, h):
    """Declared projection primitives, clipped to the ligand text footprint (scene units)."""
    x, y, z = site
    d = hypot(x, y)
    u, v = x / d, y / d
    stop = d - min(w / 2 / abs(u) if u else d, h / 2 / abs(v) if v else d) - 3

    def at(r, offset=0):
        return cx + r * u - v * offset, cy + r * v + u * offset

    if z == 0:
        return [[at(20), at(stop)]]
    if z > 0:
        return [[at(20), at(stop, 5), at(stop, -5)]]
    paths = []
    for k in range(7):
        t = k / 6
        r = 20 + t * (stop - 20)
        half = 0.7 + 4.3 * t
        paths.append([at(r, -half), at(r, half)])
    return paths


def _coordination(c, page, pt, lw, accent):
    entries = page["entries"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 3:
        raise ValueError("Use one to three metal centres")
    slots = {}
    for i, entry in enumerate(entries):
        kind = entry["geometry"]
        ligands = entry["ligands"]
        charge = entry["charge"]
        if (
            kind not in GEOMETRIES
            or _extent(entry.get("centre"), pt)[0] > 40
            or not isinstance(ligands, list)
            or len(ligands) != len(GEOMETRIES[kind])
            or type(charge) != int
            or abs(charge) > 9
        ):
            raise ValueError(
                "Supply a compatible geometry, ordered ligand list and explicit total charge"
            )
        labels = []
        for ligand in ligands:
            if isinstance(ligand, str):
                label, notation = ligand, ""
            elif isinstance(ligand, dict):
                if ligand.keys() - {"label", "notation"}:
                    raise ValueError("Only label and notation are accepted for a ligand")
                label, notation = ligand.get("label"), ligand.get("notation", "")
                if not isinstance(label, str) or not isinstance(notation, str):
                    raise TypeError("Ligand objects need string label and notation")
            else:
                raise TypeError("Ligands must be short labels or label/notation objects")
            if (not label.strip() or len(label) > 22 or len(notation) > 12
                    or notation and not notation.startswith(("η", "κ", "μ"))):
                raise ValueError("Use short ligand labels and η/κ/μ notation")
            labels.append(f"{notation} {label}".strip())
        cx = 400 + (i - (len(entries) - 1) / 2) * 255
        cy = 206
        with group(
            c,
            kind + " / " + entry["centre"],
            role="coordination schematic",
            entry=entry,
        ):
            for j, ((x, y, z), label) in enumerate(
                zip(GEOMETRIES[kind], labels, strict=True), 1
            ):
                w, h = _extent(label, pt)
                if w > 58:
                    raise ValueError("Use short ligand labels")
                bond_name = _coord_bond_name(j, z)
                slots[i, j - 1] = (cx + x, cy + y, w, h)
                for points in _coord_bond_paths(cx, cy, (x, y, z), w, h):
                    if z > 0:
                        c.path(bond_name, polygon(points), INK)
                    else:
                        _line(c, bond_name, points, lw * .75 if z < 0 else lw)
                _text(c, f"Site {j} ligand", label, cx + x, cy + y, pt)
            _text(c, "Centre", entry["centre"], cx, cy, pt, accent, True)
            if charge:
                extent = 133 if kind == "octahedral" else 102
                for s in (-1, 1):
                    x = cx + s * 111
                    _line(
                        c,
                        "Charge bracket",
                        [
                            (x - s * 9, cy - extent),
                            (x, cy - extent),
                            (x, cy + extent),
                            (x - s * 9, cy + extent),
                        ],
                        lw * 0.8,
                    )
                magnitude = str(abs(charge)) if abs(charge) > 1 else ""
                _text(
                    c,
                    "Total charge",
                    "^{" + magnitude + ("+" if charge > 0 else "−") + "}",
                    cx + 124,
                    cy - extent,
                    pt,
                )
            geometry = kind.replace("_", " ").capitalize()
            stereochemistry = entry.get("stereochemistry")
            if stereochemistry is not None:
                _check_stereo(kind, labels, stereochemistry)
                geometry += f" · {stereochemistry}"
            _caption(c, "Geometry", geometry, cx)
    bridges = page.get("bridges", [])
    if not isinstance(bridges, list) or len(bridges) > 8:
        raise ValueError("Use at most eight explicit coordination bridges")
    if bridges:
        seen = set()
        with group(c, "Bridging ligands", role="coordination bridge", bridges=bridges):
            for i, bridge in enumerate(bridges, 1):
                if not isinstance(bridge, dict) or bridge.keys() - {"a", "b", "label"}:
                    raise ValueError("Each coordination bridge must be an object")
                a, b, label = bridge.get("a"), bridge.get("b"), bridge.get("label")
                if (
                    not isinstance(a, list)
                    or not isinstance(b, list)
                    or len(a) != 2
                    or len(b) != 2
                    or any(type(v) is not int for v in (*a, *b))
                    or not isinstance(label, str)
                    or not label.strip()
                    or len(label) > 18
                    or (a[0], a[1]) not in slots
                    or (b[0], b[1]) not in slots
                    or a[0] == b[0]
                ):
                    raise ValueError("Bridge endpoints use [entry_index, ligand_index] and a short label")
                pair = frozenset((tuple(a), tuple(b)))
                if pair in seen:
                    raise ValueError("Duplicate coordination bridge")
                seen.add(pair)
                _bridge(c, f"Bridge {i}", slots[tuple(a)], slots[tuple(b)], label, pt, lw, accent)


def _coord_text(shape, value):
    """Compare visible characters *and* per-character superscript/subscript signs."""
    from chemistry import formula_runs
    if not shape.has_text_frame or len(shape.text_frame.paragraphs) != 1:
        raise ValueError("Native coordination text changed")
    runs = shape.text_frame.paragraphs[0].runs
    expected = [(ch, (int(r.baseline or 0) > 0) - (int(r.baseline or 0) < 0))
                for r in formula_runs(value, auto_subscripts=False) for ch in r.text]
    actual = []
    for run in runs:
        props = run._r.rPr
        baseline = int(props.get("baseline", 0)) if props is not None else 0
        actual.extend((ch, (baseline > 0) - (baseline < 0)) for ch in run.text)
    if expected != actual or shape.text != "".join(ch for ch, _ in expected):
        raise ValueError("Native coordination ligand, centre, charge or label changed")


def _group_point(group_shape, x, y):
    """Read the translation of a native, unscaled, unrotated top-level group."""
    xf = group_shape._element.grpSpPr.xfrm
    if (xf is None or xf.rot or xf.flipH or xf.flipV or xf.chExt is None
            or xf.ext is None or xf.ext.cx != xf.chExt.cx or xf.ext.cy != xf.chExt.cy):
        raise ValueError("Cannot verify rescaled or rotated coordination groups")
    return ((x + xf.off.x - xf.chOff.x) / U, (y + xf.off.y - xf.chOff.y) / U)


def _coord_bridge_path(group_shape, line):
    geom = line._element.xpath("./p:spPr/a:custGeom/a:pathLst/a:path")
    xf = line._element.spPr.xfrm
    if (len(geom) != 1 or xf is None or xf.rot or xf.flipH or xf.flipV
            or [node.tag.split("}")[-1] for node in geom[0]] != ["moveTo", "lnTo"]):
        raise ValueError("Native bridge line geometry changed")
    path = geom[0]
    w, h = int(path.get("w", 0)), int(path.get("h", 0))
    if not w or not h:
        raise ValueError("Missing native bridge coordinates")
    return [_group_point(group_shape, line.left + int(pt.get("x")) * line.width / w,
                         line.top + int(pt.get("y")) * line.height / h)
            for pt in path.xpath("./*/a:pt")]


def _coord_mark_points(grp, shape, wedge):
    """Decode one painted native segment/solid triangle; no guessed transforms or theme defaults."""
    from pptx.oxml.ns import qn
    sp = shape._element.spPr
    xf = sp.xfrm
    geom = sp.xpath("./a:custGeom/a:pathLst/a:path")
    if (len(geom) != 1 or sp.xpath("./a:prstGeom") or xf is None or xf.rot or xf.flipH or xf.flipV
            or xf.off is None or xf.ext is None or min(shape.width, shape.height) <= 0):
        raise ValueError("Unsupported native coordination bond transform or path")
    path = geom[0]
    seq = ["moveTo", "lnTo", "lnTo", "close"] if wedge else ["moveTo", "lnTo"]
    if [n.tag for n in path] != [qn("a:" + v) for v in seq]:
        raise ValueError("Native coordination bond path commands changed")
    if wedge:
        fills = sp.xpath("./a:solidFill")
        painted = path.get("fill", "norm") == "norm"
    else:
        fills = sp.xpath("./a:ln/a:solidFill")
        lines = sp.xpath("./a:ln")
        painted = (path.get("stroke", "1") in ("1", "true") and len(lines) == 1
                   and int(lines[0].get("w", "0")) > 0)
        if sp.xpath("./a:ln/a:custDash|./a:ln/a:prstDash[not(@val='solid')]|"
                    "./a:ln/a:headEnd[@type and @type!='none']|./a:ln/a:tailEnd[@type and @type!='none']"):
            raise ValueError("Unsupported dashed or arrowed native coordination bond")
    # Do not require a specific colour, line weight or absolute z order. Unsupported
    # paints do not establish a *visible* stroke / filled wedge from this source.
    if not painted or len(fills) != 1 or len(fills[0]) != 1:
        raise ValueError("Missing visible solid coordination bond paint")
    color = fills[0][0]
    if (color.tag not in {qn("a:" + k) for k in ("srgbClr", "schemeClr", "prstClr", "sysClr", "scrgbClr", "hslClr")}
            or any(n.tag in (qn("a:alphaOff"), qn("a:alphaMod")) or
                   (n.tag == qn("a:alpha") and int(n.get("val", "0")) <= 0) for n in color)):
        raise ValueError("Unverified coordination bond opacity")
    w, h = int(path.get("w", 0)), int(path.get("h", 0))
    if min(w, h) <= 0:
        raise ValueError("Missing native coordination path viewport")
    points = []
    for op, node in zip(seq, path, strict=True):
        if op == "close" and not len(node):
            continue
        if op == "close" or len(node) != 1 or node[0].tag != qn("a:pt"):
            raise ValueError("Malformed native coordination path point")
        p = node[0]
        points.append(_group_point(grp, shape.left + int(p.get("x", "")) * shape.width / w,
                                   shape.top + int(p.get("y", "")) * shape.height / h))
    return points


def _coord_bonds(grp, marks, expected, wedge):
    # Match the actual endpoints (or all three triangle vertices), one-to-one.
    # Hatches may be reordered, segments traced backwards, and triangles wound
    # either way. Collapsing or repeating any primitive must not verify.
    remaining = list(expected)
    for shape in marks:
        actual = _coord_mark_points(grp, shape, wedge)
        for i, path in enumerate(remaining):
            if any(all(hypot(x-u, y-v) <= .1 for (x, y), (u, v) in zip(actual, trial, strict=True))
                   for trial in permutations(path)):
                remaining.pop(i)
                break
        else:
            raise ValueError(f"Native coordination bond detached or distorted: {shape.name}")
    if remaining:
        raise ValueError("Native coordination bond mark is missing")


def _coord_entry_sites(grp, entry):
    """Verify this source-authored group's complete native inventory, text and actual bonds."""
    from edit_native import _identity
    from pptx.oxml.ns import qn
    slots, members = {}, defaultdict(list)
    kind = entry["geometry"]
    expected = {"Centre": 1, "Geometry": 1}
    if entry["charge"]:
        expected.update({"Total charge": 1, "Charge bracket": 2})
    for j, (_, _, z) in enumerate(GEOMETRIES[kind], 1):
        expected[f"Site {j} ligand"] = 1
        expected[_coord_bond_name(j, z)] = 7 if z < 0 else 1
    if _identity(grp._element).get("hidden", "0") not in ("0", "false"):
        raise ValueError("Hidden coordination group")
    for shape in grp.shapes:
        if shape._element.tag != qn("p:sp") or _identity(shape._element).get("hidden", "0") not in ("0", "false"):
            raise ValueError("Expected visible native coordination shapes")
        members[shape.name].append(shape)
    if {k: len(v) for k, v in members.items()} != expected:
        raise ValueError("Unexpected, repeated or missing native coordination objects")
    shapes = {name: items[0] for name, items in members.items()}
    centre = shapes["Centre"]
    _coord_text(centre, entry["centre"])
    geometry = kind.replace("_", " ").capitalize()
    if entry.get("stereochemistry"):
        geometry += " · " + entry["stereochemistry"]
    _coord_text(shapes["Geometry"], geometry)
    charge = entry["charge"]
    if charge:
        magnitude = str(abs(charge)) if abs(charge) > 1 else ""
        _coord_text(shapes["Total charge"], "^{" + magnitude + ("+" if charge > 0 else "−") + "}")
    def center(shape):
        return _group_point(grp, shape.left + shape.width / 2, shape.top + shape.height / 2)
    cx, cy = center(centre)
    for j, (ligand, site) in enumerate(zip(entry["ligands"], GEOMETRIES[kind], strict=True)):
        dx, dy, z = site
        value = ligand if isinstance(ligand, str) else (
            ligand.get("notation", "") + " " + ligand["label"]).strip()
        shape = shapes[f"Site {j + 1} ligand"]
        _coord_text(shape, value)
        x, y = center(shape)
        if hypot(x - cx - dx, y - cy - dy) > .1:
            raise ValueError("Visible coordination site position changed")
        pt = shape.text_frame.paragraphs[0].runs[0].font.size
        if pt is None:
            raise ValueError("No explicit ligand font size for coordination bond verification")
        w, h = _extent(value, pt.pt)
        slots[j] = (x, y, w, h)
        key = _coord_bond_name(j + 1, z)
        _coord_bonds(grp, members[key], _coord_bond_paths(cx, cy, site, w, h), wedge=z > 0)
    return slots


def verify_coordination(path, pages):
    """Read back visible coordination bonds, relative sites, labels, charge/stereo, and bridges."""
    from edit_native import _identity, _metadata
    from pptx import Presentation

    counts = []
    for slide, page in zip(Presentation(path).slides, pages, strict=True):
        groups = [s for s in slide.shapes if hasattr(s, "shapes")]
        bridges = page.get("bridges", [])
        expected = len(page["entries"]) + int(bool(bridges))
        if len(groups) != expected or slide._element.xpath(".//p:pic|.//p:oleObj"):
            raise ValueError("Expected editable native coordination groups")
        slots = {}
        for i, (grp, entry) in enumerate(zip(groups[:len(page["entries"])], page["entries"], strict=True)):
            if _metadata(_identity(grp._element)).get("entry") != entry:
                raise ValueError("Coordination sites changed")
            slots.update({(i, j): slot for j, slot in _coord_entry_sites(grp, entry).items()})
        if bridges:
            grp = groups[-1]
            if _metadata(_identity(grp._element)).get("bridges") != bridges:
                raise ValueError("Bridge endpoints changed")
            shapes = {s.name: s for s in grp.shapes}
            for i, item in enumerate(bridges, 1):
                line = shapes[f"Bridge {i}"]
                try:
                    _coord_text(shapes[f"Bridge {i} label"], item["label"])
                except ValueError as error:
                    raise ValueError("Native bridge line or label changed") from error
                expected_points, _ = _bridge_segment(slots[tuple(item["a"])], slots[tuple(item["b"])])
                points = _coord_bridge_path(grp, line)
                if (not line._element.xpath(".//a:prstDash[@val='dash']") or len(points) != 2
                        or any(hypot(x-u, y-v) > .1 for (x,y), (u,v) in zip(points, expected_points))):
                    raise ValueError("Native bridge endpoints or line changed")
        counts.append(expected)
    return counts


def render_biomolecules(canvas, page, scheme):
    """Populate an 800 × 450 slide. Return its editable native groups."""
    views = {
        "sugar": _sugar,
        "glycan": _glycan,
        "peptide": _peptide,
        "coordination": _coordination,
    }
    if (
        page.get("kind") != "biomolecules"
        or page.get("view") not in views
        or not isinstance(scheme, SchemeScale)
    ):
        raise ValueError("Expected a biomolecules page and supported view")
    if (canvas.presentation.slide_width, canvas.presentation.slide_height) != (
        800 * U,
        450 * U,
    ):
        raise ValueError("Biomolecule drawings require an 800 × 450 slide")
    title, note = page.get("title"), page.get("note")
    if _extent(title, 18)[0] > 744 or note and _extent(note, 11)[0] > 744:
        raise ValueError("Shorten title or note")
    start = len(canvas.slide.shapes)
    heading = _text(canvas, "Title", title, 27, 30, 18, bold=True, left=True)
    if page.get("source"):
        from edit_native import set_semantic_metadata

        set_semantic_metadata(heading, {"source": page["source"], "role": page["view"]})
    views[page["view"]](
        canvas,
        page,
        min(15, max(12, scheme.label_pt)),
        min(2.4, max(1.6, scheme.line_pt * PT)),
        scheme.accent,
    )
    if note:
        _text(canvas, "Note", note, 27, 421, 11, BACK, left=True)
    return [s for s in list(canvas.slide.shapes)[start:] if hasattr(s, "shapes")]
