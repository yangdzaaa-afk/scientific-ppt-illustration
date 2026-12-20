# SPDX-License-Identifier: MIT
"""Compile explicit organic-chemistry events into drawable electron arrows.

The event layer is deliberately declarative.  It normalizes recurring mechanism
notation such as HAT and PCET, while requiring the caller to provide every
chemical anchor.  No intermediate, reaction feasibility, charge, or electron
source is inferred here.
"""

from copy import deepcopy


_EVENT_NAMES = {
    "hat": "HAT",
    "hydrogen_atom_transfer": "HAT",
    "pcet": "PCET",
    "set": "SET",
    "oxidative_addition": "oxidative_addition",
    "reductive_elimination": "reductive_elimination",
    "ligand_exchange": "ligand_exchange",
    "migratory_insertion": "migratory_insertion",
    "beta_h_elimination": "beta_h_elimination",
    "photoexcitation": "photoexcitation",
    "energy_transfer": "energy_transfer",
}


def _anchor(value, *, label):
    if not isinstance(value, dict) or not isinstance(value.get("mol"), str):
        raise ValueError(f"{label} must be an anchor object with a molecule id")
    if not (set(value) & {"atom", "donor", "acceptor", "site", "bond", "sigma", "pi", "electron", "hydrogen", "forming"}):
        raise ValueError(f"{label} is missing a chemical anchor")
    return deepcopy(value)


def _arrow(source, target, *, electrons=2, side=None):
    out = {"from": _anchor(source, label="event source"), "to": _anchor(target, label="event target"), "electrons": electrons}
    if side is not None:
        out["side"] = side
    return out


def _explicit_arrows(event):
    arrows = event.get("arrows")
    if arrows is None:
        if "from" not in event or "to" not in event:
            raise ValueError(f"{event['type']} needs explicit arrows or from/to anchors")
        arrows = [_arrow(event["from"], event["to"], electrons=event.get("electrons", 2), side=event.get("side"))]
    if not isinstance(arrows, list) or not arrows:
        raise ValueError(f"{event['type']} arrows must be a non-empty list")
    normalized = []
    for arrow in arrows:
        if not isinstance(arrow, dict) or "from" not in arrow or "to" not in arrow:
            raise ValueError(f"{event['type']} contains an incomplete arrow")
        current = deepcopy(arrow)
        _anchor(current["from"], label="event arrow source")
        _anchor(current["to"], label="event arrow target")
        n = current.get("electrons", 2)
        if type(n) is not int or n not in (1, 2):
            raise ValueError("event arrows must carry one or two electrons")
        normalized.append(current)
    return normalized


def _hydrogen_anchor(value, *, label):
    value = _anchor(value, label=label)
    if "hydrogen" not in value:
        raise ValueError(f"{label} must use hydrogen: parent_atom for an explicit H anchor")
    if type(value["hydrogen"]) is not int or value["hydrogen"] < 0:
        raise ValueError(f"{label}.hydrogen must be a zero-based parent atom index")
    if "hydrogen_index" in value and (
        type(value["hydrogen_index"]) is not int or value["hydrogen_index"] < 0
    ):
        raise ValueError(f"{label}.hydrogen_index must be a non-negative integer")
    return value


def _compile_event(event):
    if not isinstance(event, dict) or not isinstance(event.get("type"), str):
        raise ValueError("Each mechanism event needs a type")
    raw_name = event["type"].strip().lower().replace("-", "_").replace(" ", "_")
    name = _EVENT_NAMES.get(raw_name)
    if name is None:
        raise ValueError(f"Unsupported mechanism event: {event['type']}")

    if name == "HAT":
        radical = event.get("radical", event.get("electron"))
        sigma = event.get("sigma", event.get("hydrogen_bond"))
        hydrogen = event.get("hydrogen")
        if radical is None or sigma is None or hydrogen is None:
            raise ValueError("HAT needs radical, sigma, and hydrogen anchors")
        radical = _anchor(radical, label="HAT radical")
        sigma = _anchor(sigma, label="HAT sigma bond")
        hydrogen = _hydrogen_anchor(hydrogen, label="HAT hydrogen")
        target = event.get("target", radical)
        # A HAT is represented by two fishhooks. The caller chooses the
        # radical centre and X-H bond explicitly, so no reaction is invented.
        arrows = [
            _arrow(radical, hydrogen, electrons=1, side=event.get("radical_side")),
            _arrow(sigma, target, electrons=1, side=event.get("bond_side")),
        ]
    elif name == "PCET":
        electron = event.get("electron")
        proton = event.get("proton")
        if not isinstance(electron, dict) or not isinstance(proton, dict):
            raise ValueError("PCET needs explicit electron and proton from/to anchors")
        if "from" not in electron or "to" not in electron or "from" not in proton or "to" not in proton:
            raise ValueError("PCET electron and proton channels need from/to anchors")
        arrows = [
            _arrow(electron["from"], electron["to"], electrons=electron.get("electrons", 1), side=electron.get("side")),
            _arrow(proton["from"], proton["to"], electrons=proton.get("electrons", 2), side=proton.get("side")),
        ]
        if "hydrogen" in proton["from"]:
            _hydrogen_anchor(proton["from"], label="PCET proton source")
    elif name == "SET":
        arrows = _explicit_arrows(event)
        for arrow in arrows:
            if arrow.get("electrons", 2) != 1:
                raise ValueError("SET arrows must carry one electron")
    else:
        arrows = _explicit_arrows(event)

    return arrows


def _compile_container(container):
    events = container.get("events", [])
    if not events:
        return
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    arrows = container.setdefault("arrows", [])
    if not isinstance(arrows, list):
        raise ValueError("arrows must be a list")
    labels = list(container.get("event_labels", []))
    for event in events:
        arrows.extend(_compile_event(event))
        label = event.get("label") or event.get("type")
        if label and label not in labels:
            labels.append(str(label))
    if labels:
        container["event_labels"] = labels


def compile_events(page):
    """Return a copy with explicit mechanism events expanded into arrows.

    Supported containers are mechanism steps and route/network/cycle nodes.
    Calling the function twice is safe because the marker prevents duplicate
    arrows.  The marker is private recipe metadata and is ignored by renderers.
    """
    page = deepcopy(page)
    if page.get("_organic_events_compiled"):
        return page
    kind = page.get("kind")
    if kind == "panels":
        page["panels"] = [compile_events(panel) for panel in page.get("panels", [])]
    elif kind == "mechanism":
        for step in page.get("steps", []):
            _compile_container(step)
    elif kind in ("route", "cycle", "network"):
        for node in page.get("nodes", []):
            _compile_container(node)
    page["_organic_events_compiled"] = True
    return page


__all__ = ["compile_events"]
