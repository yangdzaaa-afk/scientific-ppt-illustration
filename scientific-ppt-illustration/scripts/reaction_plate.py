# SPDX-License-Identifier: MIT
"""Balanced reductive branches with common-scale CDX structures and native labels."""

from collections import Counter

from native_diagrams import INK, MUTED, group, stroke, text
from pptx_primitives import el, radial_gradient
from visual_scenes import shade


def atoms(smiles):
    from rdkit import Chem

    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or len(Chem.GetMolFrags(molecule)) != 1:
        raise ValueError("Give one connected structure per node")
    counts = Counter(
        (a.GetAtomicNum(), a.GetIsotope()) for a in Chem.AddHs(molecule).GetAtoms()
    )
    counts["charge"] = Chem.GetFormalCharge(molecule)
    return counts


def equivalents(substrate, product):
    """Balance only explicitly specified net H+/e− reduction and water release."""
    factors = [
        product.get("reactants", 1),
        product["protons"],
        product["electrons"],
        product.get("water", 0),
    ]
    if any(type(k) is not int or k < 0 for k in factors) or not factors[0]:
        raise ValueError("Expected whole, non-negative stoichiometries")
    copies, protons, electrons, water = factors
    delta = Counter(
        {atom: n * copies for atom, n in atoms(substrate["smiles"]).items()}
    )
    delta[1, 0] += protons - 2 * water
    delta[8, 0] -= water
    delta["charge"] += protons - electrons
    delta.subtract(atoms(product["smiles"]))
    if any(delta.values()):
        raise ValueError(f"Net atoms or charge do not balance for {product['name']}")

    def term(k, formula):
        return (str(k) if k > 1 else "") + formula

    left = [term(copies, substrate.get("symbol", "S"))]
    left.extend(term(n, k) for n, k in ((protons, "H^{+}"), (electrons, "e^{−}")) if n)
    return " + ".join(left), term(water, "H_{2}O") if water else ""


def electrode(c, x, y, cells, pitch, metal):
    """Close-packed surface patch. It indicates an interface without assigning a facet."""
    with group(c, "Electrode surface", role="schematic interface"):
        for row in range(3):
            for j in range(cells - row % 2):
                xc = x + (j + 0.5 * (row % 2)) * pitch
                yc = y + (row - 1) * pitch * 0.65 + (j - (cells - 1) / 2) * pitch * 0.08
                d = pitch * 1.04
                color = shade(metal, (1 - row) * 0.11)
                fill = radial_gradient(
                    [
                        (0, shade(color, 0.68), 100),
                        (45, color, 100),
                        (100, shade(color, -0.34), 100),
                    ],
                    (0.30, 0.22),
                )
                c.ellipse(
                    f"Surface {row + 1}.{j + 1}",
                    xc - d / 2,
                    yc - d / 2,
                    d,
                    d,
                    fill,
                    shade(metal, -0.18),
                    0.45,
                )


def reaction_network(c, spec, width, height):
    """Place two or three products, keeping every molecular OLE frame independent."""
    from chemdraw_ole import SchemeScale, add_chemdraw

    if not spec.get("source") or (width, height) != (1200, 675):
        raise ValueError(
            "Specify a source and a 1200 × 675 canvas for the branch diagram"
        )
    substrate, products = spec["substrate"], spec["products"]
    if len(products) not in (2, 3):
        raise ValueError("Choose two or three competing branches")
    scale = SchemeScale(
        **spec.get("scale", {"bond_pt": 30, "label_pt": 17, "line_pt": 2.2})
    )
    # Resolve stoichiometry and positions before adding any drawings.
    net = [equivalents(substrate, p) for p in products]
    center = 310
    gap = 201 if len(products) == 3 else 269
    dy = gap * (len(products) - 1) / 2
    electrode(c, 54, 390, 8, 35, spec.get("metal", "667E91"))
    with group(c, "Reactant and surface", role="substrate", source=spec["source"]):
        text(c, "Substrate", substrate["name"], 176, 154, 318, 23, INK, True)
        text(
            c,
            "Substrate symbol",
            substrate.get("symbol", "S"),
            176,
            204,
            190,
            18,
            MUTED,
        )
        text(
            c, "Interface", spec.get("surface", "Cathode"), 176, 475, 318, 18, INK, True
        )
        if spec.get("intermediate"):
            text(c, "Intermediate", spec["intermediate"], 176, 522, 336, 16, MUTED)
    right_side = []
    for i, (p, (left, water)) in enumerate(zip(products, net, strict=True)):
        y = center - dy + i * gap
        col = p["color"]
        prefix = p["name"]
        with group(
            c,
            prefix + " route",
            role="net reduction",
            reactants=p.get("reactants", 1),
            protons=p["protons"],
            electrons=p["electrons"],
            water=p.get("water", 0),
        ):
            path = c.path(
                prefix + " arrow",
                [
                    ("M", 300, center + (i - (len(products) - 1) / 2) * 9),
                    ("C", 380, center + (y - center) * 0.15, 365, y, 464, y),
                    ("L", 807, y),
                ],
                None,
                col,
                3.1,
            )
            path._element.spPr.ln.append(
                el("tailEnd", type="triangle", w="med", len="med")
            )
            text(c, prefix + " process", p["process"], 614, y - 39, 380, 20, col, True)
            text(c, prefix + " stoichiometry", left, 614, y + 31, 360, 18, INK)
            if p.get("step"):
                text(c, prefix + " step", p["step"], 614, y + 66, 378, 14, MUTED)
            text(c, prefix + " name", prefix, 998, y + 75, 368, 18, INK, True)
            if water:
                text(c, prefix + " coproduct", "+ " + water, 1118, y - 10, 135, 18, INK)
        right_side.append((p, (836, y - 87, 258 if water else 327, 151)))
    with group(c, "Interpretation", role="scope"):
        stroke(c, "Scope line", [(36, 609), (1164, 609)], "C3D1D7", 1.1)
        text(c, "Scope", spec["note"], 600, 640, 1150, 15, MUTED)
    for row, box in [(substrate, (29, 235, 275, 113)), *right_side]:
        add_chemdraw(
            c.slide, row["name"], row["smiles"], [x * 0.8 for x in box], scheme=scale
        )


def ketyl_products(spec):
    """Check the supplied carbonyl, neutral ketyl, alcohol and C–C homodimer.

    Matches only one neutral aldehyde site. No rate, adsorption configuration,
    selectivity or product stereochemistry is inferred from the drawing.
    """
    from rdkit import Chem

    structures = {}
    for role in ("substrate", "ketyl", "alcohol", "dimer"):
        m = Chem.MolFromSmiles(spec[role]["smiles"])
        if m is None or len(Chem.GetMolFrags(m)) != 1 or Chem.GetFormalCharge(m):
            raise ValueError(f"{role} must be one neutral molecular structure")
        radicals = sum(a.GetNumRadicalElectrons() for a in m.GetAtoms())
        if radicals != int(role == "ketyl"):
            raise ValueError("Provide exactly one radical electron on the ketyl")
        structures[role] = m
    start = structures["substrate"]
    sites = start.GetSubstructMatches(Chem.MolFromSmarts("[#6][CH;X3]=[O;X1]"))
    if len(sites) != 1:
        raise ValueError("Choose a substrate with a single aldehyde group")
    _, carbon, oxygen = sites[0]

    def match(m, key):
        Chem.SanitizeMol(m)
        if Chem.MolToSmiles(m) != Chem.MolToSmiles(structures[key]):
            raise ValueError(f"Check the {key} structure and carbonyl site")

    reduced = Chem.RWMol(start)
    reduced.GetBondBetweenAtoms(carbon, oxygen).SetBondType(Chem.BondType.SINGLE)
    atom = reduced.GetAtomWithIdx(carbon)
    atom.SetNumExplicitHs(1)
    atom.SetNoImplicit(True)
    atom.SetNumRadicalElectrons(1)
    match(reduced, "ketyl")
    atom.SetNumRadicalElectrons(0)
    dimer = Chem.RWMol(Chem.CombineMols(reduced, reduced))
    dimer.AddBond(carbon, carbon + start.GetNumAtoms(), Chem.BondType.SINGLE)
    match(dimer, "dimer")
    atom.SetNumExplicitHs(2)
    match(reduced, "alcohol")
    return carbon


def ketyl_branch(c, spec, width, height):
    """A proposed one-electron branch with two independently editable ketyls."""
    from chemdraw_ole import SchemeScale, add_chemdraw

    if (width, height) != (1200, 675) or not spec.get("source"):
        raise ValueError("Use a 1200 × 675 canvas and cite the proposed pathway")
    site = ketyl_products(spec)
    scheme = SchemeScale(
        **spec.get("scale", {"bond_pt": 30, "label_pt": 17, "line_pt": 2.1})
    )
    blue, green, amber = spec.get("colors", ["2E5885", "007768", "A54B21"])
    with group(
        c,
        "One-electron reduction",
        role="proposed intermediate",
        source=spec["source"],
        substrate_index_0based=site,
    ):
        text(c, "Substrate", spec["substrate"]["name"], 120, 68, 225, 22, INK, True)
        text(c, "Intermediate", spec["ketyl"]["name"], 490, 68, 304, 22, blue, True)
        stroke(c, "First reduction", [(220, 177), (379, 177)], blue, 3.4, arrow=True)
        text(c, "First transfer", "H^{+}", 297, 141, 164, 20, blue, True)
        text(
            c,
            "Second radical",
            spec.get("second", "Second ketyl"),
            490,
            533,
            247,
            20,
            blue,
            True,
        )
    electrode(c, 67, 424, 7, 37, spec.get("metal", "658092"))
    with group(c, "Electron supply", role="cathodic transfer"):
        curve = c.path(
            "Electron transfer",
            [("M", 165, 354), ("C", 166, 288, 296, 298, 296, 188)],
            None,
            blue,
            2.7,
        )
        curve._element.spPr.ln.append(el("tailEnd", type="triangle"))
        text(c, "Cathode", spec.get("surface", "Cathode"), 172, 533, 300, 20, INK, True)
        text(c, "Electron", "e^{−}", 245, 243, 70, 22, blue, True)
    with group(c, "Alcohol channel", role="additional reduction"):
        stroke(c, "Second reduction", [(598, 177), (827, 177)], green, 3.4, arrow=True)
        text(c, "Second transfer", "H^{+} + e^{−}", 711, 141, 200, 20, green, True)
        text(c, "Alcohol", spec["alcohol"]["name"], 994, 68, 360, 22, INK, True)
        text(c, "Alcohol reaction", "Further reduction", 713, 220, 247, 17, green)
    with group(c, "Coupling channel", role="radical coupling", copies=2):
        # Both arrows converge into one product, with no implied surface binding.
        c.path(
            "First radical",
            [("M", 579, 210), ("C", 633, 247, 603, 443, 721, 443)],
            None,
            amber,
            3.4,
        )
        stroke(c, "Coupling", [(596, 443), (837, 443)], amber, 3.4, arrow=True)
        text(c, "Coupling reaction", "C–C coupling", 731, 490, 204, 18, amber, True)
        text(c, "Dimer", spec["dimer"]["name"], 1000, 330, 345, 22, INK, True)
    with group(c, "Mechanistic scope", role="qualification"):
        stroke(c, "Scope rule", [(44, 585), (1156, 585)], "C3D1D7", 1.1)
        text(c, "Scope", spec["note"], 600, 627, 1156, 16, MUTED)
    for key, name, bounds in (
        ("substrate", "Aldehyde", (18, 110, 205, 134)),
        ("ketyl", "Ketyl A", (383, 110, 214, 134)),
        ("ketyl", "Ketyl B", (383, 376, 214, 134)),
        ("alcohol", "Alcohol product", (836, 110, 316, 134)),
        ("dimer", "Coupling product", (842, 353, 316, 180)),
    ):
        add_chemdraw(
            c.slide, name, spec[key]["smiles"], [v * 0.8 for v in bounds], scheme=scheme
        )
