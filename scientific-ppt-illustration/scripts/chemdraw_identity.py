# SPDX-License-Identifier: MIT
"""Compare a graph independent of CDX atom numbering. Never deduce bonds by distance."""

from collections import Counter
from math import hypot

from chemdraw_ole import _chem


def canonical(mol):
    chem = _chem()
    copy = chem.Mol(mol)
    if copy.GetStereoGroups():
        raise ValueError("Enhanced stereo groups require separate confirmation")
    for atom in copy.GetAtoms():
        if not atom.GetAtomicNum() or atom.HasQuery():
            raise ValueError("Unresolved atom, abbreviation or query")
        # Map numbers label atoms. They are not chemical substituents.
        atom.SetAtomMapNum(0)
    if any(b.HasQuery() for b in copy.GetBonds()):
        raise ValueError("Unresolved query bond")
    return chem.MolToSmiles(copy, isomericSmiles=True)


def read_identity(data):
    """Read every top-level fragment, including counterions and separate molecules."""
    from chemdraw_measure import records

    chem = _chem()
    fragments = 0
    native_dative = 0
    for stack, tag, raw in records(data):
        if tag == 0x8003 and sum(t == tag for t, _ in stack) == 1:
            fragments += 1
        if (
            tag == 0x600
            and stack[-1][0] == 0x8005
            and int.from_bytes(raw, "little") == 0x1000
        ):
            native_dative += 1
    molecules = chem.MolsFromCDXML(data)
    if not molecules or len(molecules) != fragments:
        raise ValueError("CDX fragment count changed during interpretation")
    parts = [canonical(m) for m in molecules]
    if (
        sum(
            b.GetBondType() == chem.BondType.DATIVE
            for m in molecules
            for b in m.GetBonds()
        )
        != native_dative
    ):
        raise ValueError("CDX dative bond count changed")
    aggregate = chem.MolFromSmiles(".".join(parts))
    if aggregate is None:
        raise ValueError("Unsupported disconnected components")
    result = {"smiles": canonical(aggregate)}
    # Projection is evidence only for the drawn cis/trans arrangement. Never infer 3D.
    projections = [p for m in molecules for p in projected_pairs(m)]
    if projections:
        result["drawn_opposites"] = sorted(projections)
    return result


def projected_pairs(mol):
    """Pair opposite neighbors in an unambiguous four-arm drawing."""
    if not mol.GetNumConformers():
        return
    conf = mol.GetConformer()
    for center in mol.GetAtoms():
        if center.GetDegree() != 4 or not is_metal(center.GetAtomicNum()):
            continue
        p = conf.GetAtomPosition(center.GetIdx())
        neighbors = list(center.GetNeighbors())
        vectors = []
        for a in neighbors:
            q = conf.GetAtomPosition(a.GetIdx())
            x, y = q.x - p.x, q.y - p.y
            d = hypot(x, y)
            if d < 1e-6:
                break
            vectors.append((x / d, y / d))
        if len(vectors) != 4:
            continue
        pairs = []
        bad = False
        for i, (x, y) in enumerate(vectors):
            for j, (u, v) in enumerate(vectors[:i]):
                dot = x * u + y * v
                if dot < -0.94:
                    pairs.append((i, j))
                elif abs(dot) > 0.35:
                    bad = True
        if (
            not bad
            and len({k for pair in pairs for k in pair}) == 4
            and len(pairs) == 2
        ):
            for i, j in pairs:
                a, b = sorted([neighbors[i].GetSymbol(), neighbors[j].GetSymbol()])
                yield f"{center.GetSymbol()}:{a}-{b}"


def is_metal(z):
    return (
        z in (3, 4, 11, 12, 13, 19, 20, 31, 37, 38, 49, 50, 55, 56, 81, 82, 83, 87, 88)
        or 21 <= z <= 30
        or 39 <= z <= 48
        or 57 <= z <= 80
        or 89 <= z <= 112
    )


def parse(smiles):
    chem = _chem()
    if (
        not isinstance(smiles, str)
        or not 1 <= len(smiles) <= 32768
        or any(c.isspace() or c in "|\0" for c in smiles)
    ):
        raise ValueError("Require explicit SMILES without names or annotations")
    mol = chem.MolFromSmiles(smiles)
    if not mol:
        raise ValueError("Cannot parse SMILES")
    return chem.MolFromSmiles(canonical(mol))


def evidence(row):
    chem = _chem()
    from rdkit.Chem import rdCIPLabeler

    mol = parse(row["smiles"])
    rdCIPLabeler.AssignCIPLabels(mol)
    centers = []
    stereo = []
    warnings = []
    for center in mol.GetAtoms():
        if not is_metal(center.GetAtomicNum()):
            continue
        links = []
        for b in center.GetBonds():
            partner = b.GetOtherAtom(center)
            order = str(b.GetBondType())
            if order == "DATIVE":
                order = "donor" if b.GetEndAtomIdx() == center.GetIdx() else "acceptor"
            links.append(
                {
                    "neighbor": partner.GetIdx() + 1,
                    "element": partner.GetSymbol(),
                    "type": order,
                }
            )
        centers.append(
            {
                "atom": center.GetIdx() + 1,
                "element": center.GetSymbol(),
                "formal_charge": center.GetFormalCharge(),
                "links": links,
            }
        )
        if len(links) >= 4:
            warnings.append(
                f"atom {center.GetIdx() + 1}: verify spatial coordination against independent geometry"
            )
    for item in chem.FindPotentialStereo(mol):
        kind = str(item.type)
        obj = (
            mol.GetAtomWithIdx(item.centeredOn)
            if kind.startswith("Atom_")
            else mol.GetBondWithIdx(item.centeredOn)
        )
        location = (
            [obj.GetIdx() + 1]
            if kind.startswith("Atom_")
            else [obj.GetBeginAtomIdx() + 1, obj.GetEndAtomIdx() + 1]
        )
        entry = {"kind": kind, "atoms": location, "status": str(item.specified)}
        if obj.HasProp("_CIPCode"):
            entry["CIP"] = obj.GetProp("_CIPCode")
        if entry["status"] != "Specified":
            warnings.append(f"{kind} {location}: stereo not specified")
        stereo.append(entry)
    return {
        "components": len(chem.GetMolFrags(mol)),
        "charge": chem.GetFormalCharge(mol),
        "centers": centers,
        "stereo": stereo,
        "drawn_opposites": row.get("drawn_opposites", []),
        "review": warnings,
    }


def verify_graph(key, row, spec):
    chem = _chem()
    if "smiles" not in spec or set(spec) - {"smiles", "opposites", "require_stereo"}:
        raise ValueError(f"{key}: invalid chemical reference")
    if not row.get("smiles"):
        raise ValueError(f"{key}: structure mismatch, no graph")
    expected = parse(spec["smiles"])
    actual = parse(row["smiles"])
    if canonical(actual) != canonical(expected):
        left, right = chem.Mol(actual), chem.Mol(expected)
        for mol in (left, right):
            chem.RemoveStereochemistry(mol)
        if canonical(left) == canonical(right):
            reason = "stereochemistry"
        elif chem.MolToSmiles(left, False) == chem.MolToSmiles(right, False):
            reason = "isotopes"
        elif chem.GetFormalCharge(left) != chem.GetFormalCharge(right):
            reason = "charge"
        elif Counter(str(b.GetBondType()) for b in left.GetBonds()) != Counter(
            str(b.GetBondType()) for b in right.GetBonds()
        ):
            reason = "bond orders or coordination"
        else:
            reason = "connectivity, component identity or dative direction"
        raise ValueError(f"{key}: structure mismatch, check {reason}")
    if "opposites" in spec:
        pairs = spec["opposites"]
        if (
            not isinstance(pairs, list)
            or not pairs
            or not all(isinstance(p, str) for p in pairs)
            or sorted(pairs) != sorted(row.get("drawn_opposites", []))
        ):
            raise ValueError(
                f"{key}: projected ligand arrangement differs or is ambiguous"
            )
    if type(spec.get("require_stereo", False)) is not bool:
        raise TypeError("require_stereo must be a boolean")
    if spec.get("require_stereo") and any(
        str(s.specified) != "Specified" for s in chem.FindPotentialStereo(actual)
    ):
        raise ValueError(f"{key}: unspecified stereo")
