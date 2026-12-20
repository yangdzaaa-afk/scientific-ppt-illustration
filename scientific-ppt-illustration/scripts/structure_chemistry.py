# SPDX-License-Identifier: MIT
"""Deterministic chemical sanity checks for explicit 3-D structure drawings.

This module checks the supplied topology. It does not infer bonds, optimize a
geometry, predict a reaction, or certify thermodynamics. The ``organic`` mode
is intended as a hard gate before rendering a single organic molecule. The
``coordination`` and ``periodic`` modes keep the checks deliberately broader.
"""

from collections import Counter, deque
from dataclasses import dataclass
import json


_HALOGENS = frozenset(("F", "Cl", "Br", "I"))
_METALS = frozenset(
    "Li Be Na Mg Al K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split()
)


@dataclass(frozen=True)
class StructureChemistryReport:
    mode: str
    valid: bool
    formula: str
    formal_charge: int
    components: int
    valence_sums: tuple
    issues: tuple
    warnings: tuple
    rdkit_sanitized: bool | None

    def record(self):
        return {
            "mode": self.mode,
            "valid": self.valid,
            "formula": self.formula,
            "formal_charge": self.formal_charge,
            "components": self.components,
            "valence_sums": [dict(row) for row in self.valence_sums],
            "issues": list(self.issues),
            "warnings": list(self.warnings),
            "rdkit_sanitized": self.rdkit_sanitized,
        }

    def summary(self):
        state = "valid" if self.valid else "invalid"
        text = f"{state} {self.mode} structure {self.formula}"
        if self.formal_charge:
            text += f" (formal charge {self.formal_charge:+d})"
        if self.issues:
            text += ": " + "; ".join(self.issues)
        return text


class StructureChemistryError(ValueError):
    """Raised when a requested chemistry validation gate fails."""

    def __init__(self, report):
        self.report = report
        super().__init__(report.summary())


def _formula(counts):
    order = []
    if counts.get("C"):
        order.append("C")
    if counts.get("H"):
        order.append("H")
    order.extend(sorted(k for k, v in counts.items() if v and k not in {"C", "H"}))
    return "".join(symbol + (str(counts[symbol]) if counts[symbol] != 1 else "") for symbol in order)


def _components(structure):
    graph = {atom.index: set() for atom in structure.atoms}
    for bond in structure.bonds:
        graph[bond.a].add(bond.b)
        graph[bond.b].add(bond.a)
    remaining = set(graph)
    count = 0
    while remaining:
        count += 1
        start = remaining.pop()
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for neighbor in graph[node]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    queue.append(neighbor)
    return count


def _rdkit_sanitize(structure):
    """Return ``(success, detail)`` without making RDKit a module import gate."""
    try:
        from rdkit import Chem
    except ImportError:
        return None, "RDKit is unavailable"
    try:
        graph = Chem.RWMol()
        for atom in structure.atoms:
            rd_atom = Chem.Atom(atom.element)
            rd_atom.SetFormalCharge(atom.charge)
            rd_atom.SetNoImplicit(True)
            graph.AddAtom(rd_atom)
        order = {
            1: Chem.BondType.SINGLE,
            2: Chem.BondType.DOUBLE,
            3: Chem.BondType.TRIPLE,
        }
        for bond in structure.bonds:
            graph.AddBond(bond.a - 1, bond.b - 1, order[bond.order])
        mol = graph.GetMol()
        result = Chem.SanitizeMol(mol, catchErrors=True)
        if result != Chem.SanitizeFlags.SANITIZE_NONE:
            return False, str(result)
        return True, ""
    except Exception as exc:  # RDKit exceptions are implementation-specific
        return False, str(exc)


def _valence_issue(symbol, charge, total, mode):
    if mode == "periodic" or symbol in _METALS:
        return None
    if symbol == "H":
        if charge == 0 and total != 1:
            return f"H atom has bond-order sum {total}, expected 1"
        if charge and total != 0:
            return f"charged H atom has bond-order sum {total}, expected 0"
        return None
    if symbol == "C":
        limit = 4 if charge >= 0 else 3
    elif symbol == "N":
        limit = 4 if charge >= 0 else 3
    elif symbol == "O":
        limit = 3 if charge > 0 else 1 if charge < 0 else 2
    elif symbol in _HALOGENS:
        limit = 0 if charge < 0 else 1
    elif symbol in {"B", "Si"}:
        limit = 4
    elif symbol in {"P", "S", "Se", "Te"}:
        limit = 6
    else:
        return None
    if total > limit:
        return f"{symbol} atom has bond-order sum {total}, exceeds allowed {limit} for charge {charge:+d}"
    return None


def validate_structure(structure, *, mode="organic", require_connected=None):
    """Validate explicit atoms and bonds before a drawing is emitted.

    ``mode='organic'`` rejects metals, disconnected components and impossible
    main-group valences. ``coordination`` permits metals and broader component
    layouts while still rejecting obvious non-metal over-valence. ``periodic``
    checks topology and RDKit only when possible, without imposing molecular
    valence rules on a crystal.
    """
    if mode not in {"organic", "coordination", "periodic"}:
        raise ValueError("mode must be organic, coordination, or periodic")
    structure.validate()
    if require_connected is None:
        require_connected = mode == "organic"
    counts = Counter(atom.element for atom in structure.atoms)
    charge = sum(atom.charge for atom in structure.atoms)
    components = _components(structure)
    valence = Counter()
    for bond in structure.bonds:
        valence[bond.a] += bond.order
        valence[bond.b] += bond.order
    issues = []
    warnings = []
    if require_connected and components != 1:
        issues.append(f"structure has {components} disconnected components")
    if mode == "organic":
        metals = sorted({atom.element for atom in structure.atoms if atom.element in _METALS})
        if metals:
            issues.append("organic mode does not allow metal elements: " + ", ".join(metals))
    rows = []
    atoms = {atom.index: atom for atom in structure.atoms}
    for index in sorted(atoms):
        atom = atoms[index]
        total = valence[index]
        rows.append({"index": index, "element": atom.element, "charge": atom.charge, "bond_order_sum": total})
        message = _valence_issue(atom.element, atom.charge, total, mode)
        if message:
            issues.append(f"atom {index}: {message}")
        elif mode == "organic" and atom.element == "C" and total < 2:
            warnings.append(f"atom {index}: carbon has unusually low explicit bond-order sum {total}")
        elif mode == "organic" and atom.element == "N" and total == 0:
            warnings.append(f"atom {index}: nitrogen has no explicit bonds")
    sanitized = None
    if mode in {"organic", "coordination"}:
        sanitized, detail = _rdkit_sanitize(structure)
        if sanitized is False:
            issues.append("RDKit sanitization failed" + (f": {detail}" if detail else ""))
        elif sanitized is None:
            warnings.append(detail)
    return StructureChemistryReport(
        mode=mode,
        valid=not issues,
        formula=_formula(counts),
        formal_charge=charge,
        components=components,
        valence_sums=tuple(rows),
        issues=tuple(issues),
        warnings=tuple(warnings),
        rdkit_sanitized=sanitized,
    )


def assert_valid_structure(structure, *, mode="organic", require_connected=None):
    report = validate_structure(structure, mode=mode, require_connected=require_connected)
    if not report.valid:
        raise StructureChemistryError(report)
    return report
