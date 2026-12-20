# SPDX-License-Identifier: MIT
"""Compile donor semantics before drawing. Never infer a reaction or add arrows."""


def resolve_page(page, default="compact"):
    """Read the input graph, not the textual spelling or the displayed charge."""
    # Expand declarative HAT/PCET and catalyst events before charge and donor
    # normalization.  The compiler only consumes explicit anchors and never
    # fabricates a mechanism.
    from organic_events import compile_events

    return _resolve_page(compile_events(page), default)


def _resolve_page(page, default):
    style = page.get("electron_style", default)
    if style not in ("compact", "detailed"):
        raise ValueError("Use compact or detailed electron_style")
    if page["kind"] == "panels":
        page["panels"] = [_resolve_page(p, style) for p in page["panels"]]
    elif page["kind"] == "mechanism":
        for step in page["steps"]:
            _resolve(step, step["reactants"] + step["products"], style)
    else:
        for node in page["nodes"]:
            if (
                node.get("arrows")
                or node.get("sites")
                or (
                    page["kind"] in ("network", "cycle")
                    and "-" in node.get("smiles", "")
                )
            ):
                _resolve(node, [node], style)
    return page


def _resolve(spec, items, style):
    from organic_sites import _index, _state
    from rdkit import Chem

    molecules = {}
    aliases = {}
    for item in items:
        if "smiles" not in item:
            continue
        key = item["id"]
        mol = Chem.MolFromSmiles(item["smiles"])
        if mol is None:
            raise ValueError("Invalid molecule in mechanism")
        molecules[key] = (mol, item)
        negative = {a.GetIdx() for a in mol.GetAtoms() if a.GetFormalCharge() == -1}
        if style == "compact" and negative:
            item["circled"] = sorted(negative | set(item.get("circled", [])))
            # Even explicit legacy pair anchors on anions use the same
            # charge centre. Preserve other sites and neutral partners.
            kept = []
            site_ids = set()
            for site in item.get("sites", []):
                if site["id"] in site_ids:
                    raise ValueError("Duplicate electron site id")
                site_ids.add(site["id"])
                if site["kind"] == "pair" and site["atom"] in negative:
                    aliases[key, site["id"]] = site["atom"]
                else:
                    kept.append(site)
            item["sites"] = kept
    for arrow in spec.get("arrows", []):
        if arrow.get("kind") == "proton":
            source = arrow.get("from")
            if (
                not isinstance(source, dict)
                or "electrons" in arrow
                or "hydrogen" not in source
            ):
                raise ValueError(
                    "Use a hydrogen source without an electron count for proton displacement"
                )
        target = arrow.get("to")
        if isinstance(target, dict) and "hydrogen" in target:
            key = target.get("mol")
            if key in molecules:
                mol, item = molecules[key]
                from organic_sites import _hydrogen_index

                i = _hydrogen_index(
                    mol,
                    target["hydrogen"],
                    item.get("hydrogens", ()),
                    target.get("hydrogen_index"),
                )
                arrow["to"] = {"mol": key, "atom": i}
        ref = arrow["from"]
        if isinstance(ref, list) and len(ref) == 2:
            ref = {"mol": ref[0], "atom": ref[1]}
        if not isinstance(ref, dict) or ref.get("mol") not in molecules:
            continue
        key = ref["mol"]
        mol, item = molecules[key]
        if set(ref) == {"mol", "site"} and (key, ref["site"]) in aliases:
            arrow["from"] = {"mol": key, "charge": aliases[key, ref["site"]]}
            continue
        if "hydrogen" in ref:
            if arrow.get("kind") != "proton" or "electrons" in arrow:
                raise ValueError(
                    "Use an X-H bond as electron source or a PCET proton channel"
                )
            parent = ref["hydrogen"]
            from organic_sites import _hydrogen_index

            i = _hydrogen_index(
                mol,
                parent,
                item.get("hydrogens", ()),
                ref.get("hydrogen_index"),
            )
            arrow["from"] = {"mol": key, "atom": i}
            continue
        if set(ref) not in ({"mol", "atom"}, {"mol", "donor"}):
            continue
        i = ref.get("atom", ref.get("donor"))
        atom = _index(mol, i)
        if atom.GetNumRadicalElectrons() == 1 and arrow.get("electrons", 2) == 1:
            arrow["from"] = {"mol": key, "electron": i}
        elif atom.GetFormalCharge() == -1 and style == "compact":
            if arrow.get("electrons", 2) == 2:
                _state(mol, i, 1)
            arrow["from"] = {"mol": key, "charge": i}
        elif (arrow.get("electrons", 2) == 2 or "donor" in ref) and (
            "donor" in ref
            or atom.GetSymbol() in ("O", "N", "S", "P", "F", "Cl", "Br", "I", "Se")
        ):
            # One marker per participating pair. No spectator pairs by default.
            _state(mol, i, 1)
            sites = item.setdefault("sites", [])
            selected = next(
                (
                    site
                    for site in sites
                    if site["kind"] == "pair" and site["atom"] == i
                ),
                None,
            )
            if selected is None:
                selected = {"kind": "pair", "atom": i, "id": f"donor-{i}"}
                sites.append(selected)
            arrow["from"] = {"mol": key, "site": selected["id"]}
