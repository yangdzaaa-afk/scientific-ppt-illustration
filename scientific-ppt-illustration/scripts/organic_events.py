# SPDX-License-Identifier: MIT
"""Expand user-specified movements. Only closed steps can be checked against products."""

from copy import deepcopy

# Events with a closed molecular step are checked against the graph rewritten by
# the event compiler.  Keeping this list semantic avoids the old situation in
# which a named elementary event could silently render a wrong product.
_CHECKED = {"hat", "pcet", "set", "ligand_exchange"}
_REWRITES = {
    "oxidative_addition",
    "reductive_elimination",
    "migratory_insertion",
    "beta_h_elimination",
}
# These event names are deliberately declaration-oriented.  They provide a
# stable vocabulary for arrows and labels while leaving the supplied products
# and mechanistic interpretation with the researcher.  Only the closed graph
# rewrites above claim deterministic product construction.
_DECLARED = {
    "sn1", "sn2", "e1", "e2",
    "nucleophilic_addition", "nucleophilic_acyl_substitution",
    "electrophilic_aromatic_substitution", "nucleophilic_aromatic_substitution",
    "radical_chain", "radical_cascade", "cycloaddition", "pericyclic",
    "rearrangement", "resonance", "tautomerization", "proton_transfer",
    "hydrogen_bond", "pi_stacking", "ion_pair", "coordination",
    "transition_state", "partial_bonding",
}
_EXPLICIT = {
    "oxidative_addition",
    "reductive_elimination",
    "migratory_insertion",
    "beta_h_elimination",
    "photoexcitation",
    "energy_transfer",
}


_ALIASES = {
    "hydrogen_atom_transfer": "hat",
    "proton_coupled_electron_transfer": "pcet",
    "single_electron_transfer": "set",
    "oxidativeaddition": "oxidative_addition",
    "reductiveelimination": "reductive_elimination",
    "ligandexchange": "ligand_exchange",
    "migratoryinsertion": "migratory_insertion",
    "betahelimination": "beta_h_elimination",
}


def _name(event):
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise TypeError("Each mechanism event needs a type")
    name = event["type"].strip().lower().replace("-", "_").replace(" ", "_")
    name = name.replace("β", "beta")
    name = _ALIASES.get(name, name)
    if name not in _CHECKED | _EXPLICIT | _DECLARED:
        raise ValueError(f"Unsupported mechanism event: {name}")
    return name


def _arrow(source, target, n, side=None, **style):
    if not isinstance(source, dict) or not isinstance(target, dict):
        raise TypeError("Use explicit from/to anchors")
    a = {"from": source, "to": target, "electrons": n, **style}
    if side is not None:
        a["side"] = side
    return a


def _explicit(event, *, single=False):
    arrows = event.get("arrows", [event])
    if not isinstance(arrows, list) or not arrows or (single and len(arrows) != 1):
        raise ValueError(
            "Give one arrow for SET, or a nonempty arrow list for annotations"
        )
    if "arrows" in event and {"from", "to", "electrons"} & event.keys():
        raise ValueError("Provide arrows or from/to, not both")
    for a in arrows:
        if not isinstance(a, dict):
            raise TypeError("Expected an explicit arrow")
        n = a.get("electrons", 1 if single else 2)
        if type(n) is not int or n not in (1, 2) or (single and n != 1):
            raise ValueError("SET needs one electron. Other arrows carry one or two.")
        if isinstance(a.get("from"), dict) and "hydrogen" in a["from"]:
            raise ValueError(
                "An H nucleus cannot supply an electron arrow. Use the X-H bond."
            )
        yield _arrow(
            a.get("from"),
            a.get("to"),
            n,
            a.get("side"),
            **{k: a[k] for k in ("wing", "color") if k in a},
        )


def _declared(event, name):
    """Compile a researcher-declared mechanism without inventing chemistry.

    The event still gets strict arrow syntax checks.  Product reconstruction is
    intentionally omitted because these labels cover mechanisms whose omitted
    species, resonance conventions, or stereochemical details are supplied by
    the caller.
    """
    arrows = list(_explicit(event))
    if name in {"resonance", "tautomerization"} and not arrows:
        raise ValueError(f"{name} needs at least one electron-flow arrow")
    return arrows


def _hat(event, step):
    rad = event.get("radical", event.get("electron"))
    ref = event.get("hydrogen")
    if not rad or not ref:
        raise ValueError("HAT needs radical and hydrogen anchors")
    h = step.transfer(ref, rad, radical=True)
    key, x = ref["mol"], ref["hydrogen"]
    sigma = {"mol": key, "sigma": [x, h]}
    supplied = event.get("sigma", event.get("hydrogen_bond", sigma))
    if (
        not isinstance(supplied, dict)
        or supplied.get("mol") != key
        or set(supplied) not in ({"mol", "sigma"}, {"mol", "bond"})
    ):
        raise ValueError("HAT sigma must belong to the X-H donor")
    pair = supplied.get("sigma", supplied.get("bond"))
    if (
        not isinstance(pair, list)
        or not all(type(i) is int for i in pair)
        or pair not in ([x, h], [h, x])
    ):
        raise ValueError("HAT sigma must be the selected X-H bond")
    partner = [rad["mol"], rad.get("atom", rad.get("electron"))]
    new = {"forming": [partner, [key, h]]}
    if event.get("target", new) != new:
        raise ValueError("HAT target is the forming radical-H bond")
    # Three fishhooks account explicitly for the radical and BOTH X-H electrons.
    return [
        _arrow(rad, new, 1, event.get("radical_side")),
        _arrow(sigma, new, 1, event.get("bond_side"), wing=-1),
        _arrow(sigma, {"mol": key, "atom": x}, 1, event.get("residue_side")),
    ]


def _compile(name, event, step, container=None):
    if name in _EXPLICIT:
        if not step:
            return list(_explicit(event))
        if "arrows" in event or {"from", "to", "electrons"} & event.keys():
            raise ValueError(f"{name} uses named elementary anchors on a complete step")
        from organic_elementary import compile_elementary

        return compile_elementary(step, container, event, name)
    if name in _DECLARED:
        if step is not None and not (event.get("arrows") or {"from", "to", "electrons"} <= event.keys()):
            raise ValueError(f"{name} needs explicit arrows on a complete step")
        return _declared(event, name)
    if not step:
        raise ValueError(
            f"{name} needs reactants and products. Use arrows for a local node."
        )
    if name == "set":
        (a,) = _explicit(event, single=True)
        step.electron(a["from"], a["to"])
        return [a]
    if {"from", "to", "electrons", "arrows"} & event.keys():
        raise ValueError(f"{name} requires named chemical anchors")
    if name == "hat":
        return _hat(event, step)
    if name == "pcet":
        electron, proton = event.get("electron"), event.get("proton")
        if (
            not isinstance(electron, dict)
            or not isinstance(proton, dict)
            or not {"from", "to"} <= proton.keys()
        ):
            raise ValueError("PCET needs electron and proton channels")
        if set(proton) - {"from", "to", "side", "color"}:
            raise ValueError("A proton displacement carries no electron count")
        (a,) = _explicit(electron, single=True)
        step.electron(a["from"], a["to"])
        step.transfer(proton["from"], proton["to"], radical=False)
        return [a, dict(proton, kind="proton")]
    donor, metal, leaving = (event.get(k) for k in ("incoming", "metal", "leaving"))
    if not all(isinstance(ref, dict) for ref in (donor, metal, leaving)) or metal.get(
        "mol"
    ) != leaving.get("mol"):
        raise ValueError("Specify incoming donor, metal and bound leaving ligand")
    step.exchange(donor, metal, leaving)
    bond = {
        "mol": metal["mol"],
        "bond": [leaving["atom"], metal.get("metal", metal.get("atom"))],
    }
    return [
        _arrow(donor, metal, 2, event.get("incoming_side")),
        _arrow(bond, leaving, 2, event.get("leaving_side")),
    ]


def _container(container, closed):
    events = container.pop("events", [])
    if not isinstance(events, list):
        raise TypeError("events must be a list")
    balance = container.get("balance", False)
    if type(balance) is not bool and balance != "polar":
        raise ValueError("Use boolean balance or polar")
    if events and balance == "polar":
        raise ValueError("Polar checks require two explicit arrows without events")
    if not events and not container.get("balance"):
        return
    if container.get("balance") and not closed:
        raise ValueError("Balance checks need a complete reaction step")
    if events and closed and container.get("balance") is False:
        raise ValueError("Balance cannot be disabled for a declared event")
    names = [_name(event) for event in events]
    checked = any(name in _CHECKED | _REWRITES for name in names)
    if checked and any(
        "particle" in item
        for side in ("reactants", "products")
        for item in (container.get(side) or [])
        if isinstance(item, dict)
    ):
        raise ValueError(
            "Use balance with an explicit half-reaction for a free electron"
        )
    if checked and (len(events) != 1 or container.get("arrows")):
        raise ValueError(
            "Use one checked event per step. Split extra arrows into separate steps."
        )
    step = None
    if closed:
        from organic_balance import Step

        step = Step(container)
        if balance == "polar":
            step.polar(container.get("arrows"))
    if not events:
        return
    arrows = container.setdefault("arrows", [])
    if not isinstance(arrows, list):
        raise TypeError("arrows must be a list")
    labels = container.setdefault("event_labels", [])
    for name, event in zip(names, events):
        arrows.extend(_compile(name, event, step, container))
        if step is not None and name in _CHECKED | _REWRITES:
            step.check(name.upper())
        label = event.get("label", event["type"])
        if label and label not in labels and label != container.get("label"):
            labels.append(label)


def compile_events(page):
    """Consume event declarations once on a private copy, including nested panels."""

    def visit(p):
        if p["kind"] == "panels":
            for panel in p["panels"]:
                visit(panel)
        elif p["kind"] == "mechanism":
            for i, step in enumerate(p["steps"], 1):
                try:
                    _container(step, True)
                except (ValueError, TypeError) as exc:
                    raise ValueError(f"Step {i}: {exc}") from exc
        elif p["kind"] in ("route", "cycle", "network"):
            for node in p["nodes"]:
                _container(node, False)

    result = deepcopy(page)
    visit(result)
    return result
