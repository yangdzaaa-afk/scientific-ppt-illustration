# SPDX-License-Identifier: MIT
"""Editable schematic projections. No conformer, sequence or linkage inference."""

from itertools import combinations
from math import hypot

from chemdraw_ole import SchemeScale
from native_diagrams import group
from organic_projections import BACK, INK, PT, _extent, _text
from pptx_primitives import U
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


def _coordination(c, page, pt, lw, accent):
    entries = page["entries"]
    if not 1 <= len(entries) <= 3:
        raise ValueError("Use one to three metal centres")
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
        cx = 400 + (i - (len(entries) - 1) / 2) * 255
        cy = 206
        with group(
            c,
            kind + " / " + entry["centre"],
            role="coordination schematic",
            entry=entry,
        ):
            for j, ((x, y, z), label) in enumerate(
                zip(GEOMETRIES[kind], ligands, strict=True), 1
            ):
                d = hypot(x, y)
                u, v = x / d, y / d
                w, h = _extent(label, pt)
                if w > 58:
                    raise ValueError("Use short ligand labels")
                stop = (
                    d - min(w / 2 / abs(u) if u else d, h / 2 / abs(v) if v else d) - 3
                )

                def at(r, offset=0, cx=cx, cy=cy, u=u, v=v):
                    return cx + r * u - v * offset, cy + r * v + u * offset

                name = f"Site {j}"
                if z == 0:
                    _line(c, name, [at(20), at(stop)], lw)
                elif z > 0:
                    c.path(
                        name + " toward",
                        polygon([at(20), at(stop, 5), at(stop, -5)]),
                        INK,
                    )
                else:
                    for k in range(7):
                        t = k / 6
                        r = 20 + t * (stop - 20)
                        half = 0.7 + 4.3 * t
                        _line(c, name + " away", [at(r, -half), at(r, half)], lw * 0.75)
                _text(c, name + " ligand", label, cx + x, cy + y, pt)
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
            _caption(c, "Geometry", kind.replace("_", " ").capitalize(), cx)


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
