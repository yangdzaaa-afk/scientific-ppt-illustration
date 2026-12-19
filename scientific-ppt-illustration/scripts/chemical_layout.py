# SPDX-License-Identifier: MIT
"""2-D graph layout and ChemDraw document settings. No reaction prediction."""

from functools import lru_cache
from math import cos, sin, pi
from statistics import median
from struct import pack, pack_into, unpack

import numpy as np
from rdkit import Chem
from rdkit.Chem import rdDepictor, rdFMCS


def document(raw, style, selected=()):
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
    points, links, remove = {}, {}, []
    for stack, tag, value, offset in records(raw, offsets=True):
        kind, idx = stack[-1]
        if tag in (0x8004, 0x8005):
            offsets[kind, idx] = offset
            if tag == 0x8004:
                atoms.append(idx)
        if len(stack) == 1 and tag in settings:
            remove.append((offset - 4, offset + len(value)))
        elif kind == 0x8004 and tag == 0x422 and value == b"\x01":
            # This writer emits the electron count. CDX expects the spin
            # multiplicity. The input contract permits only one radical electron.
            data[offset] = 2
        elif kind == 0x8004 and tag == 0x200:
            points[idx] = (offset, np.array(unpack("<ii", value), dtype=float))
        elif kind == 0x8005 and tag in (0x604, 0x605):
            links.setdefault(idx, []).append(int.from_bytes(value, "little"))
    # CDX coordinates are (y,x) in signed 16.16 points. The writer's nominal
    # BondLength is not the measured length and varies between RDKit builds.
    unit = median(
        np.linalg.norm(points[a][1] - points[b][1]) for a, b in links.values()
    )
    corner = np.min([p for _, p in points.values()], axis=0)
    for offset, p in points.values():
        xy = (p - corner) * (style.bond_pt / unit) + max(24, 2 * style.label_pt)
        if max(xy) >= 32768:
            raise ValueError("Molecule exceeds CDX page coordinates")
        pack_into("<ii", data, offset, *(round(c * 65536) for c in xy))
    changes = [(start, end, b"") for start, end in remove]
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
            a.GetAtomicNum() != 6 or a.GetIsotope() or a.GetFormalCharge() != 0
            for a in m.GetAtoms()
        ],
        dtype=bool,
    )
    aa = np.linalg.norm(xy[:, None] - xy, axis=2)
    aa[i, j] = aa[j, i] = np.inf
    np.fill_diagonal(aa, np.inf)
    gap = 0.69 + 0.21 * visible[:, None] + 0.21 * visible
    score = 120 * np.sum(np.maximum(0, gap - aa) ** 2)
    t = np.clip(np.sum((xy[:, None] - a) * v, axis=2) / lengths**2, 0, 1)
    dist = np.linalg.norm(xy[:, None] - a - t[:, :, None] * v, axis=2)
    dist[i, np.arange(len(i))] = dist[j, np.arange(len(j))] = np.inf
    score += 100 * np.sum(np.maximum(0, 0.38 + 0.18 * visible[:, None] - dist) ** 2)
    side_a = _cross(v[:, None], a - a[:, None])
    side_b = _cross(v[:, None], b - a[:, None])
    cuts = side_a * side_b < -1e-7
    score += 30 * np.count_nonzero(cuts & cuts.T)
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
    if layout not in ("auto", "rdkit", "coordgen"):
        raise ValueError("Use auto, rdkit or coordgen layout")
    candidates = []
    methods = ["coordgen", "rdkit", "sample"] if layout == "auto" else [layout]
    if layout == "auto" and any(
        b.GetBondType() == Chem.BondType.DATIVE for b in mol.GetBonds()
    ):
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
            xy, cost = _orient(m, _normalized(m))
            _place(m, xy)
            candidates.append((_crowding(m, xy) + cost, m, ()))
        except (ImportError, RuntimeError, ValueError):
            if layout != "auto":
                raise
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
        xy = _normalized(m)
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


def abbreviated(mol, names, protected):
    """Shorten the display copy only. Never condense a marked or stereo site."""
    from rdkit.Chem import rdAbbreviations as ab

    definitions = {
        "Boc": "*C(=O)OC(C)(C)C",
        "Ph": "*c1ccccc1",
        "OMe": "*OC OMe MeO",
        "Ac": "*C(=O)C",
        "Me": "*[CH3]",
        "tBu": "*C(C)(C)C",
        "Et": "*CC",
    }
    if not set(names) <= definitions.keys():
        raise ValueError(f"Choose abbreviations from {list(definitions)}")
    choices = ab.ParseAbbreviations(
        "\n".join(k + " " + v for k, v in definitions.items() if k in names)
    )
    copy = ab.CondenseMolAbbreviations(mol, choices, 0.65)
    indices = list(
        copy.GetPropsAsDict(includePrivate=True).get(
            "_origAtomMapping", range(mol.GetNumAtoms())
        )
    )
    hidden = set(range(mol.GetNumAtoms())) - {
        i for i, a in zip(indices, copy.GetAtoms()) if a.GetAtomicNum()
    }
    for i in hidden:
        a = mol.GetAtomWithIdx(i)
        if (
            i in protected
            or a.GetIsotope()
            or a.GetFormalCharge()
            or a.GetNumRadicalElectrons()
            or a.GetChiralTag()
            or any(b.GetStereo() or b.GetBondDir() for b in a.GetBonds())
        ):
            return mol, list(range(mol.GetNumAtoms()))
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

        spring(i, j, 1.0, 38)
        spring(a[diagonal], b[diagonal], np.clip(distance[diagonal], 1.29, 1.96), 5.0)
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
        if np.dot(u, v) < -0.95 * np.linalg.norm(u) * np.linalg.norm(v):
            result.append((i, a, b))
    return result
