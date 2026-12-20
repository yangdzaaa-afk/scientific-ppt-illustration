# SPDX-License-Identifier: MIT
"""Small, closed-step checks for drawing. Never generate products for the user."""

from collections import Counter

from chemdraw_identity import is_metal
from organic_sites import _hydrogen_index, _index, _state
from rdkit import Chem


def _read(items, ids):
    if not isinstance(items, list) or not items:
        raise ValueError("Give both sides of the reaction")
    total = Counter()
    graph = Chem.RWMol()
    records = {}
    for item in items:
        if not isinstance(item, dict):
            raise TypeError("Use a molecule record for each species")
        key = item.get("id")
        if not isinstance(key, str) or not key or key in ids:
            raise ValueError("Use unique molecule IDs within a step")
        ids.add(key)
        if item.get("particle") == "electron" and not (
            {"smiles", "text"} & item.keys()
        ):
            total["charge"] -= 1
            continue
        smiles = item.get("smiles")
        if (
            not isinstance(smiles, str)
            or not 1 <= len(smiles) <= 8192
            or "particle" in item
        ):
            raise ValueError(
                "Balance needs SMILES for every species or particle=electron"
            )
        mol = Chem.MolFromSmiles(smiles)
        if not mol or not 1 <= mol.GetNumAtoms() <= 384:
            raise ValueError(f"Invalid molecule {key}")
        selected = item.get("hydrogens", [])
        if (
            not isinstance(selected, (list, tuple))
            or any(
                type(i) is not int or not 0 <= i < mol.GetNumAtoms() for i in selected
            )
            or len(set(selected)) != len(selected)
        ):
            raise ValueError("Invalid hydrogens list")
        # Use precisely the drawing's numbering, then make remaining H explicit
        # so RDKit cannot silently re-protonate an atom during comparison.
        expanded = Chem.AddHs(mol, onlyOnAtoms=sorted(selected)) if selected else mol
        explicit = Chem.AddHs(expanded)
        total.update((a.GetAtomicNum(), a.GetIsotope()) for a in explicit.GetAtoms())
        total["charge"] += Chem.GetFormalCharge(explicit)
        records[key] = mol, selected, graph.GetNumAtoms()
        graph.InsertMol(explicit)
    return total, graph, records


def _signature(graph):
    # Compare canonical components, with multiplicity and isotope labels.
    # Explicit electron counts are also checked because legal metal valences
    # and radical states need not be recoverable from a SMILES string alone.
    graph.UpdatePropertyCache(strict=False)
    return (
        Chem.MolToSmiles(graph, isomericSmiles=True),
        Counter(
            (a.GetAtomicNum(), a.GetFormalCharge(), a.GetNumRadicalElectrons())
            for a in graph.GetAtoms()
        ),
    )


class Step:
    def __init__(self, step):
        ids = set()
        before, self.graph, self.records = _read(step.get("reactants"), ids)
        after, self.products, self.product_records = _read(step.get("products"), ids)
        before.subtract(after)
        diffs = []
        for key, n in before.items():
            if not n:
                continue
            if key == "charge":
                label = "formal charge"
            else:
                z, a = key
                label = (
                    str(a) if a else ""
                ) + Chem.GetPeriodicTable().GetElementSymbol(z)
            diffs.append(f"{label} {-n:+d}")
        if diffs:
            raise ValueError(
                "Unbalanced step (products minus reactants): " + ", ".join(diffs)
            )

    def check(self, name):
        if _signature(self.graph) != _signature(self.products):
            raise ValueError(
                f"{name}: supplied products disagree with declared bonds, charges, H or radical sites"
            )

    def center(self, ref, roles=("atom",)):
        if (
            not isinstance(ref, dict)
            or not isinstance(ref.get("mol"), str)
            or ref["mol"] not in self.records
        ):
            raise ValueError("Use an explicit reactant molecule anchor")
        mol, _, offset = self.records[ref["mol"]]
        kind = next((k for k in roles if set(ref) == {"mol", k}), None)
        if not kind:
            raise ValueError(f"Expected one reactant site: {roles}")
        atom = _index(mol, ref[kind])
        if atom.GetAtomicNum() == 1:
            raise ValueError("Use the X-H bond for electrons, not the H nucleus")
        if kind == "metal" and not is_metal(atom.GetAtomicNum()):
            raise ValueError("The metal anchor must identify a metal")
        if kind == "charge" and atom.GetFormalCharge() != -1:
            raise ValueError("Expected a negative charge")
        if kind == "electron" and atom.GetNumRadicalElectrons() != 1:
            raise ValueError("Expected a radical electron")
        return offset + atom.GetIdx()

    def hydrogen(self, ref):
        if (
            not isinstance(ref, dict)
            or not {"mol", "hydrogen"} <= ref.keys()
            or set(ref) - {"mol", "hydrogen", "hydrogen_index"}
        ):
            raise ValueError("Specify hydrogen by its parent")
        key = ref["mol"]
        parent = ref["hydrogen"]
        x = self.center({"mol": key, "atom": parent})
        mol, selected, offset = self.records[key]
        i = _hydrogen_index(mol, parent, selected, ref.get("hydrogen_index"))
        h = offset + i
        link = self.graph.GetBondBetweenAtoms(x, h)
        if not link or link.GetBondType() != Chem.BondType.SINGLE:
            raise ValueError("A single X-H bond is required")
        return x, h, i

    def change_charge(self, i, delta):
        atom = self.graph.GetAtomWithIdx(i)
        atom.SetFormalCharge(atom.GetFormalCharge() + delta)

    def electron(self, source, target):
        src = self.center(source, ("atom", "donor", "charge", "electron"))
        dst = self.center(target, ("atom", "acceptor", "metal"))
        if src == dst:
            raise ValueError("Use distinct redox centres")
        neutral_pair = False
        for i, delta in ((src, 1), (dst, -1)):
            atom = self.graph.GetAtomWithIdx(i)
            count = atom.GetNumRadicalElectrons()
            if count > 1:
                raise ValueError("Require localized zero/one radical sites")
            if delta == 1 and not count:
                _state(self.graph, i, 1)
                neutral_pair = atom.GetFormalCharge() == 0
            atom.SetNumRadicalElectrons(1 - count)
            self.change_charge(i, delta)
        if neutral_pair and "atom" in source:
            source["donor"] = source.pop("atom")

    def transfer(self, ref, target, *, radical):
        x, h, i = self.hydrogen(ref)
        dst = self.center(
            target, ("atom", "electron") if radical else ("atom", "acceptor", "metal")
        )
        if x == dst or self.graph.GetBondBetweenAtoms(dst, h):
            raise ValueError("The transferred hydrogen needs a new partner")
        if radical:
            if (
                self.graph.GetAtomWithIdx(dst).GetNumRadicalElectrons() != 1
                or self.graph.GetAtomWithIdx(x).GetNumRadicalElectrons()
            ):
                raise ValueError(
                    "HAT needs an actual radical and a closed-shell X-H site"
                )
            self.graph.GetAtomWithIdx(dst).SetNumRadicalElectrons(0)
            self.graph.GetAtomWithIdx(x).SetNumRadicalElectrons(1)
        else:
            _state(self.graph, dst, 1)
            self.change_charge(x, -1)
            self.change_charge(dst, 1)
        self.graph.RemoveBond(x, h)
        self.graph.AddBond(dst, h, Chem.BondType.SINGLE)
        return i

    def polar(self, arrows):
        """Nu: -> E and E-L -> L, with a single bond to the leaving atom."""
        if (
            not isinstance(arrows, list)
            or len(arrows) != 2
            or any(
                not isinstance(a, dict) or a.get("electrons", 2) != 2 or "kind" in a
                for a in arrows
            )
        ):
            raise ValueError("Polar substitution needs two electron-pair arrows")
        attack, release = arrows
        donor = self.center(attack.get("from"), ("atom", "charge", "donor"))
        target = attack.get("to")
        if isinstance(target, dict) and "hydrogen" in target:
            _, center, index = self.hydrogen(target)
        else:
            center = self.center(target, ("atom", "acceptor"))
            index = center - self.records[target["mol"]][2]
        leaving = self.center(release.get("to"))
        source = release.get("from")
        key = target["mol"]
        pair = [index, leaving - self.records[key][2]]
        if (
            not isinstance(source, dict)
            or set(source) != {"mol", "sigma"}
            or source["mol"] != key
            or release["to"]["mol"] != key
            or source["sigma"] not in (pair, pair[::-1])
            or len({donor, center, leaving}) != 3
        ):
            raise ValueError("The sigma pair must return to the departing atom")
        link = self.graph.GetBondBetweenAtoms(center, leaving)
        if (
            not link
            or link.GetBondType() != Chem.BondType.SINGLE
            or self.graph.GetBondBetweenAtoms(donor, center)
            or self.graph.GetAtomWithIdx(center).GetChiralTag()
        ):
            raise ValueError("Use a single leaving bond and a non-stereogenic center")
        _state(self.graph, donor, 1)
        self.graph.RemoveBond(center, leaving)
        self.graph.AddBond(donor, center, Chem.BondType.SINGLE)
        self.change_charge(donor, 1)
        self.change_charge(leaving, -1)
        self.check("Polar substitution")

    def exchange(self, donor, metal, leaving):
        d = self.center(donor, ("atom", "donor", "charge"))
        m = self.center(metal, ("atom", "metal"))
        l = self.center(leaving)
        if not is_metal(self.graph.GetAtomWithIdx(m).GetAtomicNum()):
            raise ValueError("Ligand exchange needs a metal")
        link = self.graph.GetBondBetweenAtoms(l, m)
        if (
            not link
            or link.GetBondType() != Chem.BondType.DATIVE
            or link.GetEndAtomIdx() != m
            or d == m
            or self.graph.GetBondBetweenAtoms(d, m)
        ):
            raise ValueError(
                "Expected leaving ligand -> metal dative bond and a free incoming site"
            )
        _state(self.graph, d, 1)
        self.graph.RemoveBond(l, m)
        self.graph.AddBond(d, m, Chem.BondType.DATIVE)
