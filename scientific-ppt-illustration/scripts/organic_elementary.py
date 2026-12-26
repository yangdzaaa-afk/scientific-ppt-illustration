# SPDX-License-Identifier: MIT
"""Chemically constrained elementary mechanism events.

These rules validate a supplied local graph rewrite. They never predict a product,
oxidation state, excited state or reaction feasibility.
"""

import math
import re

from rdkit import Chem

SINGLE = Chem.BondType.SINGLE
DOUBLE = Chem.BondType.DOUBLE
TRIPLE = Chem.BondType.TRIPLE
LIGHT = {"photoexcitation", "energy_transfer"}
METAL_EVENTS = {
    "oxidative_addition": 2,
    "reductive_elimination": -2,
    "migratory_insertion": 0,
    "beta_h_elimination": 0,
}
MAIN_GROUP = {5, 6, 7, 8, 9, 14, 15, 16, 17, 35, 53}


def _atom_index(ref):
    if not isinstance(ref, dict) or set(ref) - {"mol", "atom", "metal"}:
        raise ValueError("Use an atom anchor with mol and atom")
    if "atom" not in ref and "metal" not in ref:
        raise ValueError("Use an atom anchor with mol and atom")
    return ref.get("metal", ref.get("atom"))


def _atom(ref):
    return {"mol": ref["mol"], "atom": _atom_index(ref)}


def _pair(a, b):
    return {"forming": [[a["mol"], _atom_index(a)], [b["mol"], _atom_index(b)]]}


def _bond(a, b, kind="sigma"):
    if a["mol"] != b["mol"]:
        raise ValueError("A bond anchor must use one molecule")
    return {"mol": a["mol"], kind: [_atom_index(a), _atom_index(b)]}


def _strict_fields(event, allowed):
    unknown = set(event) - {"type", "label"} - set(allowed)
    if unknown:
        raise ValueError(f"Unexpected fields for {event['type']}: {sorted(unknown)}")


def _link(graph, i, j, expected):
    if i == j:
        raise ValueError("Reaction sites must be distinct")
    link = graph.GetBondBetweenAtoms(i, j)
    actual = link.GetBondType() if link else None
    if actual != expected:
        want = expected.name if expected else "no bond"
        raise ValueError(f"Expected {want} between declared sites")
    if link and link.GetStereo():
        raise ValueError("Explicit local stereochemistry requires a manual mechanism")
    return link


def _element(graph, i, atomic_number):
    if graph.GetAtomWithIdx(i).GetAtomicNum() != atomic_number:
        symbol = Chem.GetPeriodicTable().GetElementSymbol(atomic_number)
        raise ValueError(f"Expected {symbol} site")


def _closed_shell(graph, *indices):
    for i in indices:
        atom = graph.GetAtomWithIdx(i)
        if (
            atom.GetNumRadicalElectrons()
            or atom.GetFormalCharge()
            or atom.GetChiralTag()
        ):
            raise ValueError("Elementary rules need neutral closed-shell local sites")


def _sigma(step, ref):
    if not isinstance(ref, dict) or set(ref) != {"mol", "sigma"}:
        raise ValueError("Specify a sigma bond as mol and sigma")
    pair = ref["sigma"]
    if (
        not isinstance(pair, list)
        or len(pair) != 2
        or any(type(i) is not int for i in pair)
    ):
        raise ValueError("Specify two sigma atom indices")
    a, b = ({"mol": ref["mol"], "atom": i} for i in pair)
    _link(step.graph, step.center(a), step.center(b), SINGLE)
    return a, b


def _metal(step, ref):
    i = step.center(ref, ("atom", "metal"))
    atom = step.graph.GetAtomWithIdx(i)
    if not 21 <= atom.GetAtomicNum() <= 112 or atom.GetAtomicNum() in (
        31,
        32,
        33,
        34,
        49,
        50,
        81,
        82,
        83,
    ):
        raise ValueError("The selected center must be a transition metal")
    if atom.GetNumRadicalElectrons() or atom.GetChiralTag():
        raise ValueError("Use a closed-shell transition-metal center")
    return i


def _oxidation(event, metal, name):
    values = event.get("oxidation")
    if (
        not isinstance(values, list)
        or len(values) != 2
        or any(type(v) is not int for v in values)
        or any(abs(v) > 10 for v in values)
        or values[1] - values[0] != METAL_EVENTS[name]
    ):
        raise ValueError(
            f"{name} requires oxidation [before, after] with change {METAL_EVENTS[name]:+d}"
        )
    return values


def _metal_change(step, event, name):
    _strict_fields(
        event,
        {
            "metal",
            "oxidation",
            "flow",
            "bond",
            "a",
            "b",
            "alpha",
            "beta",
            "migrating",
            "hydrogen",
            "carbonyl",
        },
    )
    if type(event.get("flow", True)) is not bool:
        raise ValueError("flow must be boolean")
    metal = event.get("metal")
    m = _metal(step, metal)
    _oxidation(event, m, name)
    graph = step.graph
    if name in ("oxidative_addition", "reductive_elimination"):
        adding = name == "oxidative_addition"
        if adding:
            a, b = _sigma(step, event.get("bond"))
        else:
            a, b = event.get("a"), event.get("b")
            if not isinstance(a, dict) or not isinstance(b, dict):
                raise ValueError(
                    "Reductive elimination needs two ligand anchors a and b"
                )
            if a["mol"] != b["mol"] or a["mol"] != metal["mol"]:
                raise ValueError("Metal ligands a and b must be in the metal complex")
        i, j = step.center(a), step.center(b)
        if (
            graph.GetAtomWithIdx(i).GetAtomicNum() not in MAIN_GROUP
            or graph.GetAtomWithIdx(j).GetAtomicNum() not in MAIN_GROUP
        ):
            raise ValueError("Use main-group X ligand sites")
        _closed_shell(graph, i, j)
        _link(graph, i, j, SINGLE if adding else None)
        _link(graph, m, i, None if adding else SINGLE)
        _link(graph, m, j, None if adding else SINGLE)
        if adding:
            graph.RemoveBond(i, j)
            graph.AddBond(m, i, SINGLE)
            graph.AddBond(m, j, SINGLE)
            pairs = [(_bond(a, b), _pair(metal, a)), (_atom(metal), _pair(metal, b))]
        else:
            graph.RemoveBond(m, i)
            graph.RemoveBond(m, j)
            graph.AddBond(i, j, SINGLE)
            # Inverse of the formal two-pair addition above: one pair makes
            # A-B and the other returns to M, not four electrons into A-B.
            pairs = [(_bond(metal, a), _pair(a, b)), (_bond(metal, b), _atom(metal))]
    elif name == "beta_h_elimination":
        alpha = event.get("alpha")
        hydrogen = event.get("hydrogen")
        if not isinstance(alpha, dict) or not isinstance(hydrogen, dict):
            raise ValueError("β-H elimination needs alpha and hydrogen anchors")
        i = step.center(alpha)
        _, h, local = step.hydrogen(hydrogen)
        j = step.center({"mol": hydrogen["mol"], "atom": hydrogen["hydrogen"]})
        _element(graph, i, 6)
        _element(graph, j, 6)
        _closed_shell(graph, i, j)
        _link(graph, m, i, SINGLE)
        _link(graph, m, j, None)
        _link(graph, i, j, SINGLE)
        _link(graph, j, h, SINGLE)
        if alpha["mol"] != hydrogen["mol"]:
            raise ValueError("Alpha and beta carbon must be in one ligand")
        graph.RemoveBond(m, i)
        graph.RemoveBond(j, h)
        graph.RemoveBond(i, j)
        graph.AddBond(i, j, DOUBLE)
        graph.AddBond(m, h, SINGLE)
        pairs = [
            (
                _bond(metal, alpha),
                _bond(alpha, {"mol": alpha["mol"], "atom": hydrogen["hydrogen"]}),
            ),
            (
                _bond(
                    {"mol": alpha["mol"], "atom": hydrogen["hydrogen"]},
                    {"mol": alpha["mol"], "atom": local},
                ),
                _pair(metal, {"mol": alpha["mol"], "atom": local}),
            ),
        ]
    else:
        migrating = event.get("migrating")
        if not isinstance(migrating, dict):
            raise ValueError("Migratory insertion needs a migrating ligand")
        r = step.center(migrating)
        _element(graph, r, 6)
        _link(graph, m, r, SINGLE)
        if "carbonyl" in event:
            carbonyl = event["carbonyl"]
            c = step.center(carbonyl)
            _element(graph, c, 6)
            _link(graph, c, m, Chem.BondType.DATIVE)
            carbon = graph.GetAtomWithIdx(c)
            oxy = [a for a in carbon.GetNeighbors() if a.GetAtomicNum() == 8]
            if (
                len(oxy) != 1
                or carbon.GetFormalCharge() != -1
                or oxy[0].GetFormalCharge() != 1
            ):
                raise ValueError("CO insertion needs a [C-]#[O+] ligand")
            o = oxy[0].GetIdx()
            _link(graph, c, o, TRIPLE)
            if _link(graph, c, r, None) is None:
                graph.RemoveBond(m, r)
                graph.RemoveBond(c, m)
                graph.RemoveBond(c, o)
                graph.AddBond(m, c, SINGLE)
                graph.AddBond(c, r, SINGLE)
                graph.AddBond(c, o, DOUBLE)
                graph.GetAtomWithIdx(c).SetFormalCharge(0)
                graph.GetAtomWithIdx(o).SetFormalCharge(0)
            # o belongs to the assembled, H-expanded balance graph. Saved arrow
            # anchors use indices local to the named reactant, not the entire side.
            oxygen = {"mol": carbonyl["mol"], "atom": o - step.records[carbonyl["mol"]][2]}
            pairs = [
                (_bond(metal, migrating), _pair(migrating, carbonyl)),
                (_bond(carbonyl, oxygen, "pi"), oxygen),
            ]
        else:
            alpha, beta = event.get("alpha"), event.get("beta")
            if not isinstance(alpha, dict) or not isinstance(beta, dict):
                raise ValueError("Alkene insertion needs alpha and beta")
            i, j = step.center(alpha), step.center(beta)
            _element(graph, i, 6)
            _element(graph, j, 6)
            _closed_shell(graph, r, i, j)
            _link(graph, i, j, DOUBLE)
            _link(graph, m, r, SINGLE)
            _link(graph, m, i, None)
            _link(graph, m, j, None)
            graph.RemoveBond(m, r)
            graph.RemoveBond(i, j)
            graph.AddBond(m, i, SINGLE)
            graph.AddBond(r, j, SINGLE)
            graph.AddBond(i, j, SINGLE)
            pairs = [
                (_bond(metal, migrating), _pair(migrating, beta)),
                (_bond(alpha, beta, "pi"), _pair(metal, alpha)),
            ]
    # ``flow`` controls only the visual electron-flow overlay.  The local
    # rewrite still runs so a complete declaration can be checked against its
    # supplied products when the user intentionally requests a clean scheme.
    if not event.get("flow", True):
        return []
    return [{"from": source, "to": target, "electrons": 2} for source, target in pairs]


def _identity(records, key):
    if not isinstance(key, str) or key not in records:
        raise ValueError("Unknown optical participant")
    mol = records[key][0]
    if len(Chem.GetMolFrags(mol)) != 1 or any(
        a.GetNumRadicalElectrons() for a in mol.GetAtoms()
    ):
        raise ValueError(
            "Optical states need one closed-shell molecule per participant"
        )
    return Chem.MolToSmiles(mol, isomericSmiles=True)


def _state(item):
    state = item.get("state")
    if not isinstance(state, str) or not re.fullmatch(r"[ST][0-9]+", state):
        raise ValueError("Specify S0..S9 or T1..T9 for every optical species")
    return state


def _optical(step, container, event, name):
    light = name == "photoexcitation"
    _strict_fields(event, {"wavelength_nm"} if light else {"donor", "acceptor", "mode"})
    reactants, products = container["reactants"], container["products"]
    count = 1 if light else 2
    if len(reactants) != count or len(products) != count:
        raise ValueError(f"{name} needs {count} species on each side")
    states = {item["id"]: _state(item) for item in reactants + products}
    if light:
        left, right = reactants[0], products[0]
        if _identity(step.records, left["id"]) != _identity(
            step.product_records, right["id"]
        ):
            raise ValueError("Photoexcitation must preserve molecular identity")
        if left["state"][0] != right["state"][0] or int(right["state"][1:]) <= int(
            left["state"][1:]
        ):
            raise ValueError(
                "Photoexcitation must raise the state within one spin manifold"
            )
        wavelength = event.get("wavelength_nm")
        if wavelength is not None and (
            type(wavelength) not in (int, float)
            or not math.isfinite(wavelength)
            or wavelength <= 0
        ):
            raise ValueError("wavelength_nm must be a positive finite number")
        return []
    if event.get("mode") not in ("singlet", "triplet"):
        raise ValueError("Energy transfer mode must be singlet or triplet")
    used = set()
    for role in ("donor", "acceptor"):
        mapping = event.get(role)
        if not isinstance(mapping, list) or len(mapping) != 2:
            raise ValueError(f"{role} must be [reactant_id, product_id]")
        src, dst = mapping
        if _identity(step.records, src) != _identity(step.product_records, dst):
            raise ValueError("Energy transfer must preserve participant identity")
        used.update(mapping)
        ground, excited = (
            (states[dst], states[src])
            if role == "donor"
            else (states[src], states[dst])
        )
        if ground != "S0" or excited[0] != event["mode"][0].upper() or excited == "S0":
            raise ValueError(
                "Energy transfer needs donor deactivation and acceptor activation"
            )
    if used != set(states):
        raise ValueError("Map each optical participant exactly once")
    return []


def compile_elementary(step, container, event, name):
    if name in LIGHT:
        arrows = _optical(step, container, event, name)
    else:
        arrows = _metal_change(step, event, name)
    return arrows
