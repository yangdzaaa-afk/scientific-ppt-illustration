# SPDX-License-Identifier: MIT
"""Project declared electron sites onto a molecule. Coordinates are page units."""

import math
from collections import Counter

import numpy as np
from organic_routes import INK, _put, _text
from pptx_primitives import el
from rdkit import Chem


def _index(mol, i):
    if type(i) is not int or not 0 <= i < mol.GetNumAtoms():
        raise ValueError("Use zero-based atom indices in input SMILES order")
    return mol.GetAtomWithIdx(i)


def _hydrogen_index(mol, parent, selected, ordinal=None):
    """Map a parent atom to its explicit H index in the expanded RDKit graph."""
    if type(parent) is not int or parent < 0 or parent >= mol.GetNumAtoms():
        raise ValueError("hydrogen must refer to a valid parent atom index")
    if parent not in selected:
        raise ValueError("Declare the hydrogen parent in the molecule hydrogens list")
    expanded = Chem.AddHs(mol, onlyOnAtoms=sorted(set(selected)))
    hydrogens = [
        n.GetIdx()
        for n in expanded.GetAtomWithIdx(parent).GetNeighbors()
        if n.GetAtomicNum() == 1
    ]
    if not hydrogens:
        raise ValueError("The selected parent has no explicit hydrogen")
    if ordinal is None and len(hydrogens) == 1:
        ordinal = 0
    if type(ordinal) is not int or ordinal not in range(len(hydrogens)):
        raise ValueError("Supply a valid zero-based hydrogen_index for the chosen H")
    return hydrogens[ordinal]


def _unit(a):
    d = np.linalg.norm(a)
    if d < 1e-6:
        raise ValueError("The indicated chemical sites coincide")
    return a / d


def _normal(u):
    return np.array([-u[1], u[0]])


def _dot(canvas, name, xy, r, color):
    return canvas.ellipse(name, *(xy - r), 2 * r, 2 * r, color)


def _state(mol, i, count):
    """Upper bound for conventional main-group Lewis structures only."""
    a = _index(mol, i)
    if a.GetSymbol() not in ("B", "C", "N", "O", "F", "Si", "P", "S", "Cl", "Br", "I"):
        return
    if a.GetIsAromatic():
        if a.GetSymbol() == "N" and a.GetFormalCharge() > 0:
            raise ValueError("No localized donor pair on this aromatic nitrogen")
        if count > 1 and a.GetSymbol() == "N" and a.GetFormalCharge() == 0:
            raise ValueError("Too many declared lone pairs on aromatic nitrogen")
        return
    if any(b.GetBondType() == Chem.BondType.DATIVE for b in a.GetBonds()):
        return
    available = (
        Chem.GetPeriodicTable().GetNOuterElecs(a.GetAtomicNum())
        - a.GetFormalCharge()
        - a.GetTotalValence()
        - a.GetNumRadicalElectrons()
    )
    if count * 2 > available:
        raise ValueError(f"Too many declared lone pairs on atom {i}")


def _direction(center, radius, obstacles, angle, bounds, margin):
    """Pick a free sector around the glyph. Positive angles point up."""
    best = None
    x, y, w, h = bounds
    for theta in (
        range(0, 360, 15) if angle is None else [angle, angle - 15, angle + 15]
    ):
        rad = math.radians(theta)
        v = np.array([math.cos(rad), -math.sin(rad)])
        p = center + v * radius
        clearance = min(
            (
                np.linalg.norm(q - p) - r
                for q, r in obstacles
                if np.linalg.norm(q - center) > 1e-5
            ),
            default=radius,
        )
        edge = min(p[0] - x, p[1] - y, x + w - p[0], y + h - p[1])
        cost = min(clearance, 0.9 * radius, edge) + 0.05 * radius * math.cos(rad * 4)
        if angle is not None and theta == angle and clearance >= margin:
            cost += radius
        if best is None or cost > best[0]:
            best = (cost, v, edge, clearance)
    if best is None or min(best[2:]) < margin:
        raise ValueError(
            "No room for this electron site. Increase padding or choose another angle"
        )
    return best[1]


def _atom_clearance(atom, bond, label):
    if atom.GetAtomicNum() == 6 and not (
        atom.GetFormalCharge() or atom.GetIsotope() or atom.GetNumRadicalElectrons()
    ):
        return 0.12 * bond
    return 0.42 * label + 0.055 * bond


class Sites:
    """One local electron diagram. No charges or spin assignments are inferred."""

    def __init__(self, canvas, records, bounds, obstacles, bond, label, color, prefix):
        self.canvas = canvas
        self.bounds = bounds
        self.obstacles = list(obstacles)
        self.bond = bond
        self.label = label
        self.color = color
        self.prefix = prefix
        self.atoms = {}
        self.electrons = {}
        self.points = {}
        self.charges = {}
        self.spent = Counter()
        self.radii = {}
        for rec in records:
            key = rec["id"]
            mol = Chem.MolFromSmiles(rec["smiles"])
            if key in self.atoms or not mol:
                raise ValueError(
                    "Use distinct molecule identifiers with parseable structures"
                )
            if rec.get("hydrogens"):
                mol = Chem.AddHs(mol, onlyOnAtoms=sorted(rec["hydrogens"]))
            x, y, w, h = rec["box"]
            origin = np.array([x, y])
            coords = origin + np.array(rec["points"]) * [w, h]
            if coords.shape != (mol.GetNumAtoms(), 2):
                raise ValueError("Molecule and stored anchor count differ")
            self.atoms[key] = (mol, coords)
            for atom, p in zip(mol.GetAtoms(), coords):
                rad = _atom_clearance(atom, bond, label)
                self.radii[key, atom.GetIdx()] = rad
                self.obstacles.append((p, rad))
            for b in mol.GetBonds():
                u, v = coords[b.GetBeginAtomIdx()], coords[b.GetEndAtomIdx()]
                self.obstacles.extend(
                    (p, 0.09 * bond) for p in np.linspace(u, v, 8)[1:-1]
                )
            for dx, dy, dr in rec.get("glyphs", []):
                self.obstacles.append((origin + np.array([dx * w, dy * h]), dr * w))
            for i, dx, dy, dr in rec.get("charges", []):
                point = origin + np.array([dx * w, dy * h])
                self.charges[key, i] = (point, dr * w)
                self.obstacles.append((point, dr * w))
            for i, dx, dy in rec["radicals"]:
                point = origin + np.array([dx * w, dy * h])
                self.electrons[key, i] = point
                self.obstacles.append((point, 0.1 * bond))
        for rec in records:
            self._place(rec)

    def _place(self, rec):
        key = rec["id"]
        mol, coords = self.atoms[key]
        tally = Counter()
        # Explicit directions reserve space first.
        for site in sorted(rec.get("sites", []), key=lambda d: "angle" not in d):
            kind, i, name = site["kind"], site["atom"], site["id"]
            _index(mol, i)
            if not isinstance(name, str) or not name or (key, name) in self.points:
                raise ValueError("Give each site a unique string id")
            if kind not in ("pair", "vacant", "orbital", "label"):
                raise ValueError("Use pair, vacant, orbital or label")
            b = self.bond
            center = coords[i]
            offset = self.radii[key, i] + (0.185 * b if kind == "pair" else 0.45 * b)
            axis = _direction(
                center, offset, self.obstacles, site.get("angle"), self.bounds, 0.1 * b
            )
            p = center + axis * offset
            tangent = _normal(axis)
            title = f"{self.prefix} / {key} / {name}"
            color = site.get("color", self.color)
            if kind == "pair":
                tally[i] += 1
                _state(mol, i, tally[i])
                for j, sign in enumerate((-1, 1)):
                    _dot(
                        self.canvas,
                        title + f" / {j + 1}",
                        p + sign * 0.085 * b * tangent,
                        0.048 * b,
                        color,
                    )
                size = 0.14 * b
            elif kind in ("vacant", "orbital"):
                # Schematic lobe. No orbital calculation is represented.
                tip = p + 0.32 * b * axis
                foot = p - 0.33 * b * axis
                spread = 0.29 * b * tangent
                self.canvas.path(
                    title,
                    [
                        ("M", *foot),
                        ("C", *(p + spread), *(tip + spread), *tip),
                        ("C", *(tip - spread), *(p - spread), *foot),
                        ("Z",),
                    ],
                    None if kind == "vacant" else color,
                    color,
                    0.9,
                )
                size = 0.28 * b
            else:
                block = _text(
                    site["text"], 2 * b, max(6, self.label * 0.57), False, color
                )
                if len(block.lines) != 1:
                    raise ValueError("Use a short electron-state label")
                _put(self.canvas, title, block, p[0], p[1] - block.height / 2)
                size = max(block.width, block.height) / 2
            self.points[key, name] = (p, size, kind, i)
            self.obstacles.append((p, size))

    def locate(self, ref, source=False, n=0):
        if isinstance(ref, list):
            key, *idx = ref
            if len(idx) not in (1, 2):
                raise ValueError("Expected atom or bond anchor")
            ref = {
                "mol": key,
                ("atom" if len(idx) == 1 else "bond"): idx[0] if len(idx) == 1 else idx,
            }
        fields = set(ref) - {"mol", "side"}
        if len(fields) != 1:
            raise ValueError("Choose exactly one anchor")
        kind = fields.pop()
        data = ref[kind]
        if kind == "forming":
            if source or len(data) != 2:
                raise ValueError("A forming bond must be a target between two atoms")
            (a, i), (b, j) = data
            p, _ = self.locate([a, i])
            q, _ = self.locate([b, j])
            if a == b and (i == j or self.atoms[a][0].GetBondBetweenAtoms(i, j)):
                raise ValueError(
                    "A forming bond requires distinct, currently unbonded atoms"
                )
            return p + (q - p) * (0.5 if n == 1 else 0.75), 0.025 * self.bond
        key = ref["mol"]
        if key not in self.atoms:
            raise ValueError(f"Missing molecule anchor: {key}")
        mol, coords = self.atoms[key]
        if kind == "site":
            if (key, data) not in self.points:
                raise ValueError(f"Missing site {key}/{data}")
            point, r, role, i = self.points[key, data]
            if role == "label" or (source and role == "vacant"):
                raise ValueError("An empty orbital or label cannot supply electrons")
            if source and role in ("pair", "orbital"):
                self._consume((key, kind, data), n, 2)
            return point, r * 0.87
        if kind in ("bond", "pi", "sigma"):
            i, j = data
            _index(mol, i)
            _index(mol, j)
            link = mol.GetBondBetweenAtoms(i, j)
            if link is None:
                raise ValueError("Electron source or destination is not a bond")
            v = coords[j] - coords[i]
            p = coords[i] + v / 2
            if kind == "pi":
                if link.GetBondTypeAsDouble() < 1.5:
                    raise ValueError("A pi anchor needs a multiple or aromatic bond")
                side = ref.get("side", 1)
                if side not in (1, -1):
                    raise ValueError("Choose pi side 1 or -1")
                p = p + side * self.bond * 0.09 * _normal(_unit(v))
            if source:
                self._consume(
                    (key, "pi" if kind == "pi" else "bond", min(i, j), max(i, j)), n, 2
                )
            return p, 0.055 * self.bond
        atom = _index(mol, data)
        if kind == "charge":
            if atom.GetFormalCharge() != -1 or (key, data) not in self.charges:
                raise ValueError(
                    "A charge anchor requires a visible singly negative site"
                )
            if source:
                _state(mol, data, 1)
                self._consume((key, kind, data), n, 2)
            center, r = self.charges[key, data]
            return center, r + 0.05 * self.bond
        if kind == "electron":
            if (
                (key, data) not in self.electrons
                or not atom.GetNumRadicalElectrons()
                or n != 1
            ):
                raise ValueError(
                    "A radical electron needs a visible radical and a fishhook"
                )
            if source:
                self._consume((key, kind, data), n, 1)
            return self.electrons[key, data], 0.11 * self.bond
        if kind == "hydrogen":
            if source:
                raise ValueError("Use the X-H bond as the electron source")
            parent = data
            parent_atom = _index(mol, parent)
            hs = [
                n.GetIdx() for n in parent_atom.GetNeighbors() if n.GetAtomicNum() == 1
            ]
            if len(hs) != 1:
                raise ValueError("Hydrogen anchor is ambiguous or was not expanded")
            return coords[hs[0]], self.radii[key, hs[0]]
        if kind not in ("atom", "acceptor", "metal", "donor"):
            raise ValueError("Unknown electronic anchor")
        if (
            source
            and atom.GetAtomicNum() == 1
            and atom.GetFormalCharge() == 0
            and not atom.GetNumRadicalElectrons()
        ):
            raise ValueError("Use the X-H bond as the electron source")
        if source and kind in ("acceptor", "metal"):
            raise ValueError("Use a donor atom, site or bond as the electron source")
        return coords[data], self.radii[key, data]

    def _consume(self, key, n, available):
        self.spent[key] += n
        if self.spent[key] > available:
            raise ValueError(
                "Declared arrows spend more electrons than this source holds"
            )

    def contact(self, item, index):
        (p, r), (q, s) = [self.locate(item[k]) for k in ("from", "to")]
        axis = _unit(q - p)
        kind = item["kind"]
        styles = {
            "hydrogen": "sysDot",
            "pi-stack": "dash",
            "ion-pair": "sysDot",
            "lewis": "dash",
            "forming": "dash",
            "breaking": "dash",
            "steric": "sysDashDot",
            "contact": "sysDot",
        }
        if kind not in styles or np.linalg.norm(q - p) <= r + s:
            raise ValueError("Unknown or overlapping contact")
        a = p + axis * r
        b = q - axis * s
        line = self.canvas.path(
            f"{self.prefix} / {kind} {index}",
            [("M", *a), ("L", *b)],
            None,
            item.get("color", self.color),
            1.0,
        )
        line._element.spPr.ln.append(el("prstDash", val=styles[kind]))
        self.obstacles.extend((xy, 0.06 * self.bond) for xy in np.linspace(a, b, 10))

    def bracket(self, records):
        b = self.bond
        boxes = np.array([r["box"] for r in records])
        x, y = boxes[:, :2].min(axis=0) - 0.43 * b
        u, v = (boxes[:, :2] + boxes[:, 2:]).max(axis=0) + 0.43 * b
        for sign, t in ((1, x), (-1, u)):
            self.canvas.path(
                f"{self.prefix} / TS {sign}",
                [
                    ("M", t + sign * 0.24 * b, y),
                    ("L", t, y),
                    ("L", t, v),
                    ("L", t + sign * 0.24 * b, v),
                ],
                None,
                INK,
                1,
            )
        _put(
            self.canvas,
            self.prefix + " / TS mark",
            _text("‡", 25, 10, True),
            u + 8,
            y - 10,
        )
