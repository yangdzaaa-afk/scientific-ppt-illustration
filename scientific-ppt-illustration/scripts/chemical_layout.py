# SPDX-License-Identifier: MIT
"""2-D graph layout and ChemDraw document settings. No reaction prediction."""

from functools import lru_cache
from itertools import pairwise
from math import cos, pi, sin
from statistics import median
from struct import pack, pack_into, unpack

import numpy as np
from rdkit import Chem
from rdkit.Chem import rdDepictor, rdFMCS


def document(raw, style, selected=(), *, carbon_labels=()):
    """Style only fresh RDKit CDX, preserving every graph and stereobond record."""
    from chemdraw_measure import records

    def fixed(v):
        return pack("<i", round(v * 65536))

    font = style.font.encode("ascii")
    settings = {
        0x100: pack("<5H", 0, 1, 3, 1252, len(font)) + font,
        0x803: fixed(style.angle),
        0x804: pack("<H", round(style.spacing * 1000)),
        0x805: fixed(style.bond_pt),
        0x806: fixed(style.bold_pt),
        0x807: fixed(style.line_pt),
        0x808: fixed(style.margin_pt),
        0x809: fixed(style.hash_pt),
        0x80A: pack("<4H", 3, 96, round(style.label_pt * 20), 3),
        0x80B: pack("<4H", 3, 0, round(style.label_pt * 20), 3),
    }
    data = bytearray(raw)
    if selected:
        rgb = [channel * 257 for channel in bytes.fromhex(style.accent)]
        settings[0x300] = pack("<10H", 3, 65535, 65535, 65535, 0, 0, 0, *rgb)
    offsets = {}
    atoms = []
    last_id = 0
    atom_ends = {}
    points, links, remove = {}, {}, []
    for stack, tag, value, offset in records(raw, offsets=True):
        kind, idx = stack[-1]
        last_id = max(last_id, idx)
        if kind == 0x8004:
            atom_ends[idx] = offset + len(value)
        if tag in (0x8004, 0x8005):
            offsets[kind, idx] = offset
            if tag == 0x8004:
                atoms.append(idx)
        if len(stack) == 1 and tag in settings:
            remove.append((offset - 4, offset + len(value)))
        elif kind == 0x8004 and tag == 0x422 and value == b"\x01":
            # This writer emits the electron count. CDX expects the spin
            # multiplicity. Each marked site has one unpaired electron.
            data[offset] = 2
        elif kind == 0x8004 and tag == 0x200:
            points[idx] = (offset, np.array(unpack("<ii", value), dtype=float))
        elif kind == 0x8005 and tag in (0x604, 0x605):
            links.setdefault(idx, []).append(int.from_bytes(value, "little"))
    # CDX coordinates are (y,x) in signed 16.16 points. The writer's nominal
    # BondLength is not the measured length and varies between RDKit builds.
    unit = (
        median(np.linalg.norm(points[a][1] - points[b][1]) for a, b in links.values())
        if links
        else 1.0
    )  # one atom: position only, no distance to normalize
    corner = np.min([p for _, p in points.values()], axis=0)
    for offset, p in points.values():
        xy = (p - corner) * (style.bond_pt / unit) + max(24, 2 * style.label_pt)
        if max(xy) >= 32768:
            raise ValueError("Molecule exceeds CDX page coordinates")
        pack_into("<ii", data, offset, *(round(c * 65536) for c in xy))
    changes = [(start, end, b"") for start, end in remove]
    # Keep the central C visible when ChemDraw opens a cumulene. RDKit
    # displays this label in the preview but omits the CDX text child.
    for n, i in enumerate(carbon_labels, 1):
        end = atom_ends[atoms[i]]
        label = pack("<2H", 1, 0) + settings[0x80A] + b"C"
        child = pack("<HIHH", 0x8006, last_id + n, 0x700, len(label)) + label + b"\0\0"
        changes.append((end, end, child))
    if selected:
        # CDX reserves 0 and 1 for foreground and background. Colour 4
        # follows the table's white and black entries.
        colored = {atoms[i] for i in selected}
        for (kind, idx), offset in offsets.items():
            if (kind == 0x8004 and idx in colored) or (
                kind == 0x8005 and all(a in colored for a in links[idx])
            ):
                changes.append((offset, offset, pack("<3H", 0x301, 2, 4)))
    for start, end, payload in sorted(changes, reverse=True):
        data[start:end] = payload
    data[28:28] = b"".join(pack("<HH", k, len(v)) + v for k, v in settings.items())
    return bytes(data)


def _edges(m):
    return np.array([(b.GetBeginAtomIdx(), b.GetEndAtomIdx()) for b in m.GetBonds()]).T


def _normalized(m):
    i, j = _edges(m)
    xy = m.GetConformer().GetPositions()[:, :2]
    lengths = np.linalg.norm(xy[i] - xy[j], axis=1)
    if not np.all(np.isfinite(lengths)) or min(lengths) < 1e-6:
        raise ValueError("Degenerate 2D coordinates")
    return (xy - xy.mean(axis=0)) / np.median(lengths)


def _place(m, xy):
    conf = m.GetConformer()
    conf.Set3D(False)
    for index, (x, y) in enumerate(xy):
        conf.SetAtomPosition(index, (x * 1.5, y * 1.5, 0))


def _cross(a, b):
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _crowding(m, xy):
    """All distances are in median bonds. Never count an incident edge."""
    i, j = _edges(m)
    a, b = xy[i], xy[j]
    v = b - a
    lengths = np.linalg.norm(v, axis=1)
    visible = np.array(
        [
            a.GetAtomicNum() != 6
            or a.GetIsotope()
            or a.GetFormalCharge() != 0
            or bool(a.GetNumRadicalElectrons())
            for a in m.GetAtoms()
        ],
        dtype=bool,
    )
    aa = np.linalg.norm(xy[:, None] - xy, axis=2)
    aa[i, j] = aa[j, i] = np.inf
    np.fill_diagonal(aa, np.inf)
    gap = 0.69 + 0.21 * visible[:, None] + 0.21 * visible
    score = 120 * np.sum(np.maximum(0, gap - aa) ** 2)
    # A hydroxyl or amine can extend horizontally even if the bond is
    # vertical. Allow the extra glyph width on either side of the label.
    extended = np.array(
        [
            atom.GetAtomicNum() in (7, 8, 16) and atom.GetTotalNumHs() > 0
            for atom in m.GetAtoms()
        ]
    )
    if extended.any():
        clearance = aa[extended][:, visible]
        score += 32 * np.sum(np.maximum(0, 1.46 - clearance) ** 2)
    # Equal weight on compression and extension relative to the median
    # prevents selecting a tiny inner ring inside a much larger polygon.
    score += 145 * np.sum(np.maximum(0, np.abs(np.log(lengths)) - 0.29) ** 2)
    t = np.clip(np.sum((xy[:, None] - a) * v, axis=2) / lengths**2, 0, 1)
    dist = np.linalg.norm(xy[:, None] - a - t[:, :, None] * v, axis=2)
    dist[i, np.arange(len(i))] = dist[j, np.arange(len(j))] = np.inf
    score += 100 * np.sum(np.maximum(0, 0.38 + 0.18 * visible[:, None] - dist) ** 2)
    side_a = _cross(v[:, None], a - a[:, None])
    side_b = _cross(v[:, None], b - a[:, None])
    cuts = side_a * side_b < -1e-7
    # Near-parallel crossings are harder to read than a clean bridge gap.
    crossing = cuts & cuts.T
    score += 30 * np.count_nonzero(crossing)
    if crossing.any():
        lhs, rhs = np.where(crossing)
        sine = abs(_cross(v[lhs], v[rhs])) / (lengths[lhs] * lengths[rhs])
        score += 45 * np.sum(np.maximum(0, 0.82 - sine) ** 2)
    # Reward evenly spaced exit vectors, particularly at stereocentres.
    for atom in m.GetAtoms():
        if atom.GetDegree() < 3:
            continue
        rays = xy[[n.GetIdx() for n in atom.GetNeighbors()]] - xy[atom.GetIdx()]
        rays /= np.linalg.norm(rays, axis=1)[:, None]
        score += 30 * np.sum(np.maximum(0, np.triu(rays @ rays.T, 1) - 0.62) ** 2)

    # A branch folded completely into the face of a drawn ring can hide
    # a multiple bond even when no two bond centre lines intersect.
    for ring in m.GetRingInfo().AtomRings():
        if len(ring) < 5:
            continue
        outside = [
            k
            for k in range(len(xy))
            if k not in ring and not m.GetAtomWithIdx(k).IsInRing()
        ]
        if not outside:
            continue
        points = xy[outside]
        corners = xy[list(ring)]
        following = np.roll(corners, -1, axis=0)
        edges = following - corners
        cross = _cross(edges, points[:, None] - corners)
        rising = corners[:, 1] <= points[:, None, 1]
        below = following[:, 1] <= points[:, None, 1]
        winding = (rising & ~below & (cross > 0)).sum(axis=1) - (
            ~rising & below & (cross < 0)
        ).sum(axis=1)
        score += 38 * np.count_nonzero(winding)
    return score + 10 * np.sum((lengths - 1) ** 2) + 28 * len(_straight_carbons(m, xy))


def _orient(m, xy):
    """Rotate, never reflect. Prefer horizontal spread and 30-degree increments."""
    i, j = _edges(m)
    dx, dy = (xy[j] - xy[i]).T
    angles = np.arctan2(dy, dx)
    preferred = -np.angle(np.exp(12j * angles).sum()) / 12
    # Estimate the extra width of OH/NH labels along the free side of the
    # glyph. This discriminates otherwise equivalent rotations of dense rings.
    hydrogens = [
        a for a in m.GetAtoms() if a.GetAtomicNum() in (7, 8, 16) and a.GetTotalNumHs()
    ]
    best, out = float("inf"), xy
    for theta in (0, *(preferred + k * pi / 6 for k in range(6))):
        c, s = cos(theta), sin(theta)
        p = xy @ np.array([[c, s], [-s, c]])
        w, h = np.ptp(p, axis=0)
        cost = (
            0.2 * w
            + 0.85 * h
            + 0.025 * w * h
            + 0.65 * np.mean(1 - np.cos(12 * (angles + theta)))
        )
        # Keep acyclic zig-zags horizontal instead of climbing stairs.
        cost += 0.18 * np.mean(1 + np.cos(6 * (angles + theta)))
        for atom in hydrogens:
            if not atom.GetDegree():
                continue
            center = p[atom.GetIdx()]
            axis = center - np.mean(
                p[[n.GetIdx() for n in atom.GetNeighbors()]], axis=0
            )
            vec = np.eye(2)[np.argmax(abs(axis))] * np.sign(axis)
            gap = np.linalg.norm(p - (center + 0.48 * vec), axis=1)
            gap[atom.GetIdx()] = np.inf
            cost += 35 * max(0, 0.72 - min(gap)) ** 2
        if cost < best - 1e-6:
            best, out = cost, p
    return out, best


def _free(mol, layout):
    # Binary keys preserve input atom order, isotopes and stereo. Hand each
    # caller fresh conformers so a rotated or edited drawing never poisons reuse.
    return [
        (score, Chem.Mol(m), match)
        for score, m, match in _cached_free(mol.ToBinary(), layout)
    ]


@lru_cache(maxsize=96)
def _cached_free(key, layout):
    mol = Chem.Mol(key)
    if layout not in ("auto", "rdkit", "coordgen"):
        raise ValueError("Use auto, rdkit or coordgen layout")
    candidates = []
    methods = ["coordgen", "rdkit", "sample"] if layout == "auto" else [layout]
    if layout == "auto" and any(
        b.GetBondType() == Chem.BondType.DATIVE for b in mol.GetBonds()
    ):
        methods = ["rdkit"]
    large = mol.GetNumAtoms() > 96
    disconnected = len(Chem.GetMolFrags(mol)) > 1
    if layout == "auto" and (large or disconnected):
        methods = ["rdkit"]
    for method in methods:
        m = Chem.Mol(mol)
        try:
            if method == "coordgen":
                from rdkit.Chem import rdCoordGen

                params = rdCoordGen.CoordGenParams()
                params.minimizerPrecision = params.sketcherBestPrecision
                rdCoordGen.AddCoords(m, params)
            else:
                sampled = method == "sample"
                rdDepictor.Compute2DCoords(
                    m,
                    forceRDKit=True,
                    useRingTemplates=True,
                    nSample=40 if sampled else 0,
                    nFlipsPerSample=3 if sampled else 0,
                    sampleSeed=37,
                )
            xy = _normalized(m)
            if disconnected:
                xy = _pack_components(m, xy)
                cost = 0
            else:
                xy, cost = _orient(m, xy)
            _place(m, xy)
            candidates.append((_crowding(m, xy) + cost, m, ()))
        except (ImportError, RuntimeError, ValueError, IndexError):
            if layout != "auto":
                raise
    if disconnected or large:
        return sorted(candidates, key=lambda x: x[0])
    if layout == "auto" and candidates and methods != ["rdkit"]:
        for seed in _ring_seeds(mol, min(c[0] for c in candidates)):
            xy, cost = _orient(seed, _normalized(seed))
            _place(seed, xy)
            candidates.append((_crowding(seed, xy) + cost, seed, ()))
    candidates.sort(key=lambda x: x[0])
    if (
        layout == "auto"
        and candidates
        and candidates[0][0] > 10
        and mol.GetRingInfo().NumRings() >= 2
    ):
        for score, m, _ in candidates[:2]:
            if score > candidates[0][0] + 120:
                break
            tuned = _relax(m)
            xy, cost = _orient(tuned, _normalized(tuned))
            _place(tuned, xy)
            candidates.append((_crowding(tuned, xy) + cost, tuned, ()))
    if layout == "auto" and candidates and min(c[0] for c in candidates) > 60:
        # Seed less folded embeddings around a ring junction. Only an
        # ephemeral layout graph is opened. Relax and export the complete graph.
        for seed in _junction_seeds(mol):
            tuned = _relax(seed)
            xy, cost = _orient(tuned, _normalized(tuned))
            _place(tuned, xy)
            candidates.append((_crowding(tuned, xy) + cost, tuned, ()))
    return sorted(candidates, key=lambda x: x[0])


def common_core(smiles, previous=None):
    """Build a bounded connected ring-complete MCS with reference coordinates."""
    molecules = [Chem.MolFromSmiles(s) for s in smiles]
    if previous is not None:
        molecules.insert(0, previous)
    if len(molecules) < 2 or any(m is None for m in molecules):
        raise ValueError("Need at least two valid structures for auto alignment")
    result = rdFMCS.FindMCS(
        molecules,
        ringMatchesRingOnly=True,
        completeRingsOnly=True,
        matchValences=True,
        timeout=3,
    )
    if result.canceled or result.numAtoms < 3:
        raise ValueError(
            "No substantial common scaffold found. Specify core or split the series"
        )
    m = molecules[0]
    if previous is None:
        m = _free(m, "auto")[0][1]
    indices = m.GetSubstructMatch(Chem.MolFromSmarts(result.smartsString))
    xy = _normalized(m)[list(indices)]
    return result.smartsString, tuple(map(tuple, xy)), previous is None


@lru_cache(maxsize=64)
def _reference(core):
    if isinstance(core, str):
        m = Chem.MolFromSmiles(core)
        if m is None or m.GetNumAtoms() < 2 or len(Chem.GetMolFrags(m)) != 1:
            raise ValueError("Specify a connected scaffold SMILES")
        return _free(m, "auto")[0][1]
    query, positions, _ = core
    m = Chem.MolFromSmarts(query)
    m.AddConformer(Chem.Conformer(len(positions)))
    _place(m, positions)
    return m


def proximity(trials, pair):
    """Prefer a short through-space contact across one freely rotatable bond."""
    i, j = pair
    ranked = []
    for _, mol, match in trials[:4]:
        path = Chem.GetShortestPath(mol, i, j)
        if len(path) < 4:
            raise ValueError("near needs non-adjacent sites across a rotatable bond")
        xy = _normalized(mol)

        def score(points, mol=mol):
            return _crowding(mol, points) + 4 * np.linalg.norm(points[i] - points[j])

        ranked.append((score(xy), mol, match))
        for a, b in list(pairwise(path))[1:-1]:
            bond = mol.GetBondBetweenAtoms(a, b)
            if (
                bond.IsInRing()
                or bond.GetBondType() != Chem.BondType.SINGLE
                or bond.GetStereo()
            ):
                continue
            cut = Chem.RWMol(mol)
            cut.RemoveBond(a, b)
            moving = next(list(f) for f in Chem.GetMolFrags(cut) if j in f)
            if any(mol.GetAtomWithIdx(k).GetChiralTag() for k in moving):
                continue
            axis = xy[b] - xy[a]
            axis /= np.linalg.norm(axis)
            points = xy.copy()
            points[moving] = (xy[moving] - xy[a]) @ (
                2 * np.outer(axis, axis) - np.eye(2)
            ) + xy[a]
            alt = Chem.Mol(mol)
            _place(alt, points)
            ranked.append((score(points), alt, match))
    return sorted(ranked, key=lambda t: t[0])


def planar_star(mol, sequence):
    """A drawing order for a four-coordinate metal with four one-atom donors."""
    from chemdraw_identity import is_metal

    if mol.GetNumAtoms() != 5 or mol.GetNumBonds() != 4:
        raise ValueError("square_planar supports four one-atom ligands")
    (center,) = set(range(5)) - set(sequence)
    atom = mol.GetAtomWithIdx(center)
    if (
        not is_metal(atom.GetAtomicNum())
        or atom.GetChiralTag()
        or any(
            b.GetBondType() != Chem.BondType.DATIVE or b.GetEndAtomIdx() != center
            for b in mol.GetBonds()
        )
    ):
        raise ValueError(
            "Use four ligand -> metal bonds without encoded metal stereochemistry"
        )
    result = Chem.Mol(mol)
    result.AddConformer(Chem.Conformer(5), assignId=True)
    points = np.zeros((5, 2))
    points[list(sequence)] = np.array([[-1, 1], [1, 1], [1, -1], [-1, -1]]) / np.sqrt(2)
    _place(result, points)
    return [(0, result, ())]


def candidates(mol, layout, core):
    if core is None:
        return _free(mol, layout)
    soft = isinstance(core, str) and core.startswith("orient:")
    ref = _reference(core[7:] if soft else core)
    matches = mol.GetSubstructMatches(ref, uniquify=True, maxMatches=16)
    if not matches:
        raise ValueError("Molecule does not contain requested core")
    results = []
    for match in () if soft else matches:
        m = Chem.Mol(mol)
        params = rdDepictor.ConstrainedDepictionParams()
        params.forceRDKit = True
        rdDepictor.GenerateDepictionMatching2DStructure(
            m, ref, list(enumerate(match)), -1, params
        )
        xy = _pack_components(m, _normalized(m))
        _place(m, xy)
        results.append((_crowding(m, xy), m, match))
    if soft or (
        isinstance(core, tuple) and core[2] and min(v[0] for v in results) > 15
    ):
        # A hard constraint across a ring closure can fold the substituent
        # through a bridge. Allow a rotation-only best fit for automatic MCS.
        target = ref.GetConformer().GetPositions()[:, :2] / 1.5
        target -= target.mean(axis=0)
        for score, m, _ in _free(mol, layout)[:3]:
            xy = _normalized(m)
            for match in matches:
                a = xy[list(match)]
                a = a - a.mean(axis=0)
                u, _, vt = np.linalg.svd(a.T @ target)
                rot = u @ np.diag([1, np.linalg.det(u @ vt)]) @ vt
                copy = Chem.Mol(m)
                _place(copy, xy @ rot)
                results.append(
                    (
                        _crowding(copy, xy) + 10 + 3 * np.sum((a @ rot - target) ** 2),
                        copy,
                        match,
                    )
                )
    return sorted(results, key=lambda x: x[0])


_GROUPS = {
    "TBDPS": "*[Si](c1ccccc1)(c1ccccc1)C(C)(C)C",
    "TIPS": "*[Si](C(C)C)(C(C)C)C(C)C",
    "TBS": "*[Si](C)(C)C(C)(C)C",
    "TMS": "*[Si](C)(C)C",
    "Fmoc": "*C(=O)OCC1c2ccccc2-c2ccccc21",
    "Cbz": "*C(=O)OCc1ccccc1",
    "Boc": "*C(=O)OC(C)(C)C",
    "Ts": "*S(=O)(=O)c1ccc(C)cc1",
    "Ms": "*S(=O)(=O)C",
    "Bz": "*C(=O)c1ccccc1",
    "Bn": "*Cc1ccccc1",
    "Ph": "*c1ccccc1",
    "OAc": "*OC(=O)C",
    "OMe": "*OC OMe MeO",
    "OEt": "*OCC OEt EtO",
    "Ac": "*C(=O)C",
    "tBu": "*C(C)(C)C",
    "iPr": "*C(C)C",
    "Et": "*CC",
    "Me": "*[CH3]",
}


@lru_cache(maxsize=64)
def _abbreviation_rules(names):
    from rdkit.Chem import rdAbbreviations as ab

    if not names <= _GROUPS.keys():
        raise ValueError(f"Choose abbreviations from {list(_GROUPS)}")
    return ab.ParseAbbreviations(
        "\n".join(k + " " + v for k, v in _GROUPS.items() if k in names)
    )


def abbreviated(mol, names, protected):
    """Shorten independent safe matches in a display copy, never the CDX."""
    from rdkit.Chem import rdAbbreviations as ab

    choices = _abbreviation_rules(frozenset(names))
    labeled = ab.LabelMolAbbreviations(mol, choices, 0.8)
    blocked = set(protected)
    for atom in mol.GetAtoms():
        if (
            atom.GetIsotope()
            or atom.GetFormalCharge()
            or atom.GetNumRadicalElectrons()
            or atom.GetChiralTag()
            or any(
                b.GetStereo()
                or b.GetBondDir()
                or b.GetBondType() == Chem.BondType.DATIVE
                for b in atom.GetBonds()
            )
        ):
            blocked.add(atom.GetIdx())
    copy = Chem.Mol(mol)
    Chem.ClearMolSubstanceGroups(copy)
    for group in Chem.GetMolSubstanceGroups(labeled):
        if blocked.isdisjoint(group.GetAtoms()):
            Chem.AddMolSubstanceGroup(copy, group)
    if not Chem.GetMolSubstanceGroups(copy):
        return mol, list(range(mol.GetNumAtoms()))
    copy = ab.CondenseAbbreviationSubstanceGroups(copy)
    west = {"OMe": "MeO", "OEt": "EtO", "OAc": "AcO"}
    for atom in copy.GetAtoms():
        if atom.HasProp("atomLabel") and atom.GetProp("atomLabel") in west:
            label = atom.GetProp("atomLabel")
            atom.SetProp("_displayLabel", label)
            atom.SetProp("_displayLabelW", west[label])
    indices = list(copy.GetPropsAsDict(includePrivate=True)["_origAtomMapping"])
    if not copy.GetNumBonds():
        return mol, list(range(mol.GetNumAtoms()))
    _place(copy, _normalized(copy))
    return copy, indices


def rotate(mol, degrees):
    """Rigid counterclockwise rotation of both the CDX and vector preview."""
    radians = float(degrees) * pi / 180
    c, s = cos(radians), sin(radians)
    _place(mol, _normalized(mol) @ np.array([[c, s], [-s, c]]))


def _relax(mol, *, retry=True):
    """Refine a crowded candidate in the drawing plane, not a 3D force field."""
    from scipy.optimize import minimize

    seed = _normalized(mol)
    for idx, first, last in _straight_carbons(mol, seed):
        u = seed[first] - seed[last]
        if np.linalg.norm(u) < 1e-8:
            continue
        perp = np.array([-u[1], u[0]]) / np.linalg.norm(u)
        options = [seed[idx] + sign * 0.38 * perp for sign in (-1, 1)]
        seed[idx] = max(
            options,
            key=lambda p: min(np.linalg.norm(np.delete(seed, idx, 0) - p, axis=1)),
        )
    i, j = _edges(mol)
    labels = np.array([a.GetAtomicNum() != 6 for a in mol.GetAtoms()])
    a, b = np.triu_indices(len(seed), 1)
    pairs = Chem.GetDistanceMatrix(mol)[a, b]
    # Soft angle springs only for second neighbours. Small rings retain
    # their short diagonals. Do not prescribe impossible 120° bridge angles.
    diagonal = pairs == 2
    distance = np.linalg.norm(seed[a] - seed[b], axis=1)
    gap = 0.84 + 0.18 * labels[a] + 0.18 * labels[b]
    x, y = np.where(
        (np.arange(len(seed))[:, None] != i) & (np.arange(len(seed))[:, None] != j)
    )
    ai, bi = i[y], j[y]

    bend = [
        (atom.GetIdx(), *(a.GetIdx() for a in atom.GetNeighbors()))
        for atom in mol.GetAtoms()
        if atom.GetAtomicNum() == 6
        and atom.GetDegree() == 2
        and atom.GetHybridization() == Chem.HybridizationType.SP3
    ]
    if bend:
        center, left, right = np.array(bend).T

    def objective(flat):
        points = flat.reshape(-1, 2)
        diff = points - seed
        loss = 0.26 * (diff**2).sum()
        grad = 0.52 * diff

        def spring(first, second, rest, stiffness, repulsive=False):
            nonlocal loss
            v = points[first] - points[second]
            norm = np.maximum(np.linalg.norm(v, axis=1), 1e-8)
            delta = norm - rest
            if repulsive:
                delta = delta.clip(max=0)
            loss += stiffness * np.sum(delta**2)
            f = (2 * stiffness * delta / norm)[:, None] * v
            np.add.at(grad, first, f)
            np.add.at(grad, second, -f)

        # A long second-neighbour spring cannot distinguish a bent pair
        # of long bonds from a straight pair of short bonds. Penalize the
        # actual angle so unlabeled methylene vertices remain visible.
        if bend:
            q = points[left] - points[center]
            r = points[right] - points[center]
            u = np.maximum(np.linalg.norm(q, axis=1), 1e-8)[:, None]
            v = np.maximum(np.linalg.norm(r, axis=1), 1e-8)[:, None]
            q, r = q / u, r / v
            cosine = np.sum(q * r, axis=1, keepdims=True)
            delta = np.minimum(cosine + 0.80, 0)
            loss += 90 * np.sum(delta**2)
            grad_l = 180 * delta * (r - cosine * q) / u
            grad_r = 180 * delta * (q - cosine * r) / v
            np.add.at(grad, left, grad_l)
            np.add.at(grad, right, grad_r)
            np.add.at(grad, center, -grad_l - grad_r)
        spring(i, j, 1.0, 38)
        spring(a[diagonal], b[diagonal], np.clip(distance[diagonal], 1.29, 1.89), 5.0)
        outside = pairs > 1
        spring(a[outside], b[outside], gap[outside], 32, True)
        v = points[bi] - points[ai]
        q = points[x] - points[ai]
        t = np.clip(
            np.sum(q * v, axis=1) / np.maximum(np.sum(v * v, axis=1), 1e-8), 0, 1
        )
        n = q - v * t[:, None]
        norm = np.maximum(np.linalg.norm(n, axis=1), 1e-8)
        delta = np.minimum(0, norm - (0.47 + 0.19 * labels[x]))
        loss += 42 * np.sum(delta**2)
        f = (84 * delta / norm)[:, None] * n
        np.add.at(grad, x, f)
        np.add.at(grad, ai, (t - 1)[:, None] * f)
        np.add.at(grad, bi, -t[:, None] * f)
        return loss, grad.ravel()

    result = minimize(
        objective,
        seed.ravel(),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 65, "maxcor": 5},
    )
    m = Chem.Mol(mol)
    _place(m, result.x.reshape(-1, 2))
    # Untangling a crowded ring can itself straighten a hidden CH2. Allow
    # one new bending seed, keeping it only if the total drawing improves.
    if retry and _straight_carbons(m, _normalized(m)):
        bent = _relax(m, retry=False)
        if _crowding(bent, _normalized(bent)) < _crowding(m, _normalized(m)):
            return bent
    return m


def _junction_seeds(mol):
    rings = mol.GetRingInfo()
    count = 0
    for b in mol.GetBonds():
        if (
            b.GetBondType() != Chem.BondType.SINGLE
            or not b.IsInRing()
            or not any(
                rings.NumAtomRings(a.GetIdx()) > 1
                for a in (b.GetBeginAtom(), b.GetEndAtom())
            )
        ):
            continue
        skeleton = Chem.RWMol(mol)
        skeleton.RemoveBond(b.GetBeginAtomIdx(), b.GetEndAtomIdx())
        skeleton.ClearComputedProps()
        skeleton.UpdatePropertyCache(strict=False)
        Chem.GetSymmSSSR(skeleton)
        try:
            rdDepictor.Compute2DCoords(skeleton, forceRDKit=True)
        except (RuntimeError, ValueError):
            continue
        seed = Chem.Mol(mol)
        seed.RemoveAllConformers()
        seed.AddConformer(Chem.Conformer(skeleton.GetConformer()))
        try:
            _normalized(seed)
        except ValueError:
            continue
        yield seed
        count += 1
        if count == 10:
            break


def _straight_carbons(mol, xy):
    result = []
    for atom in mol.GetAtoms():
        if (
            atom.GetAtomicNum() != 6
            or atom.GetDegree() != 2
            or atom.GetHybridization() != Chem.HybridizationType.SP3
        ):
            continue
        i = atom.GetIdx()
        a, b = [n.GetIdx() for n in atom.GetNeighbors()]
        u, v = xy[a] - xy[i], xy[b] - xy[i]
        if np.dot(u, v) < -0.87 * np.linalg.norm(u) * np.linalg.norm(v):
            result.append((i, a, b))
    return result


def _pack_components(mol, xy):
    """Move intact disconnected fragments apart without inserting dummy bonds."""
    pieces = Chem.GetMolFrags(mol)
    if len(pieces) == 1:
        return xy
    cursor = 0.0
    xy = xy.copy()
    for piece in sorted(pieces, key=len, reverse=True):
        indices = list(piece)
        p = xy[indices]
        xy[indices] += [cursor - p[:, 0].min(), -p[:, 1].mean()]
        cursor += np.ptp(p[:, 0]) + 3.2
    return xy - xy.mean(axis=0)


def _ring_seeds(mol, best):
    """Use the graph only. These projections never assign molecular geometry."""
    rings = mol.GetRingInfo().AtomRings()
    if not rings:
        return
    n = mol.GetNumAtoms()
    trials = []
    if len(rings) == 1 and len(rings[0]) == n and n >= 9:
        # A polygon keeps the central opening accessible in crown ethers.
        theta = np.arange(n) * 2 * pi / n
        xy = np.empty((n, 2))
        xy[list(rings[0])] = np.column_stack((np.cos(theta), np.sin(theta)))
        trials.append(xy)
    if len(rings) >= 2 and n <= 48 and best > 10:
        # A regular prism has two isomorphic faces joined by a perfect
        # matching. Compare the usual oblique projection against nested rings.
        for ring in rings:
            if len(ring) * 2 != n or len(ring) < 4:
                continue
            across = [
                [
                    a.GetIdx()
                    for a in mol.GetAtomWithIdx(i).GetNeighbors()
                    if a.GetIdx() not in ring
                ]
                for i in ring
            ]
            if any(len(part) != 1 for part in across):
                continue
            opposite = [part[0] for part in across]
            if len(set(opposite)) != len(ring) or not any(
                set(opposite) == set(r) for r in rings
            ):
                continue
            if any(
                mol.GetBondBetweenAtoms(k, opposite[j - 1]) is None
                for j, k in enumerate(opposite)
            ):
                continue
            theta = np.arange(len(ring)) * 2 * pi / len(ring)
            face = np.column_stack((np.cos(theta), np.sin(theta))) / (
                2 * sin(pi / len(ring))
            )
            for angle in (0, pi / (2 * len(ring))):
                xy = np.empty((n, 2))
                xy[list(ring)] = face
                xy[opposite] = face + 0.79 * np.array([cos(angle), sin(angle)])
                trials.append(xy)
            break
        # Harmonic embeddings with alternative outer faces. For a cage the
        # inner face is often too small, so try expanding the interior too.
        adjacency = Chem.GetAdjacencyMatrix(mol).astype(float)
        laplacian = np.diag(adjacency.sum(axis=1)) - adjacency
        for ring in sorted(rings, key=len, reverse=True)[:6]:
            if len(ring) < 4:
                continue
            boundary = list(ring)
            inside = np.setdiff1d(np.arange(n), boundary)
            if not len(inside):
                continue
            theta = np.arange(len(ring)) * 2 * pi / len(ring)
            xy = np.zeros((n, 2))
            xy[boundary] = np.column_stack((np.cos(theta), np.sin(theta)))
            xy[inside] = np.linalg.solve(
                laplacian[np.ix_(inside, inside)], adjacency[inside] @ xy
            )
            # Project pendant branches away from their junctions.
            for atom in mol.GetAtoms():
                if atom.GetDegree() == 1:
                    base = atom.GetNeighbors()[0]
                    j = base.GetIdx()
                    v = xy[j] - np.mean(
                        xy[[a.GetIdx() for a in base.GetNeighbors()]], axis=0
                    )
                    xy[atom.GetIdx()] += (
                        v / max(np.linalg.norm(v), 1e-8) * sin(pi / len(ring))
                    )
            for scale in (1.0, 1.4):
                scaled = xy.copy()
                scaled[inside] *= scale
                trials.append(scaled)
        # Additional projections for cages without a planar embedding.
        _, eigenvectors = np.linalg.eigh(laplacian)
        cloud = eigenvectors[:, 1:4]
        for k in range(10):
            z = (k + 0.5) / 10
            angle = k * pi * (3 - 5**0.5)
            trials.append(
                cloud
                @ np.array(
                    [
                        [-sin(angle), cos(angle) * z],
                        [cos(angle), sin(angle) * z],
                        [0, -((1 - z * z) ** 0.5)],
                    ]
                )
            )
    if not trials:
        return
    ranked = []
    for xy in trials:
        seed = Chem.Mol(mol)
        seed.AddConformer(Chem.Conformer(n))
        _place(seed, xy)
        try:
            norm = _normalized(seed)
        except ValueError:
            continue
        ranked.append((_crowding(seed, norm), seed))
    for _, seed in sorted(ranked, key=lambda t: t[0])[:3]:
        yield seed
