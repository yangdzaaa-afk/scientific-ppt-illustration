# SPDX-License-Identifier: MIT
"""Convert a public Chemistry by Design reaction list into a linear route recipe.

The source JSON supplies structures and conditions. This module selects the largest
product and the reactant that continues the previous intermediate. It does not
infer missing branches, yields or reaction chemistry.
"""

import argparse
import json
import re
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import rdFMCS


def _parts(text):
    return [part for part in text.split(".") if part]


def _mol(smiles):
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        raise ValueError(f"RDKit cannot parse source SMILES: {smiles[:80]}")
    return molecule


def _canonical(smiles):
    return Chem.MolToSmiles(_mol(smiles), isomericSmiles=True)


def _main_product(products):
    return max(
        products,
        key=lambda smiles: (_mol(smiles).GetNumHeavyAtoms(), len(smiles)),
    )


def _continuing_reactant(reactants, previous):
    if previous is None:
        return max(
            reactants,
            key=lambda smiles: (_mol(smiles).GetNumHeavyAtoms(), len(smiles)),
        )
    target = _canonical(previous)
    exact = [smiles for smiles in reactants if _canonical(smiles) == target]
    if exact:
        return exact[0]
    reference = _mol(previous)
    scored = []
    for smiles in reactants:
        candidate = _mol(smiles)
        match = rdFMCS.FindMCS(
            [reference, candidate],
            timeout=2,
            ringMatchesRingOnly=True,
            completeRingsOnly=True,
        )
        scored.append((match.numAtoms, candidate.GetNumHeavyAtoms(), smiles))
    return max(scored, key=lambda row: (row[0], row[1], len(row[2])))[2]


def _step_parts(step):
    reaction = step.get("reaction_smiles")
    if not isinstance(reaction, str) or reaction.count(">") != 2:
        raise ValueError(
            "Each source step needs reaction_smiles in reactants>agents>products form"
        )
    reactants, _, products = reaction.split(">")
    return _parts(reactants), _parts(products)


def _yield(step):
    value = (step.get("conditions") or {}).get("YIELD")
    if isinstance(value, (list, tuple)):
        values = [str(item).strip() for item in value if str(item).strip()]
        return "; ".join(values) if values else None
    if value in (None, ""):
        return None
    return str(value).strip()


def _without_yield(text, value):
    """Remove a yield repeated in a raw condition string.

    Chemistry by Design records often include the yield both in the raw
    description and in ``YIELD``.  Keeping it in the outcome shelf prevents a
    duplicated percentage in the rendered Scheme while preserving every other
    source condition verbatim.
    """
    if not text or not value:
        return text
    for token in (part.strip() for part in value.split(";") if part.strip()):
        pattern = re.escape(token)
        text = re.sub(rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])", "", text,
                      flags=re.IGNORECASE)
    # Empty condition fields and doubled separators are presentation noise,
    # rather than chemistry.  Do not normalize internal reagent names.
    text = re.sub(r"\s*;\s*;\s*", "; ", text)
    text = re.sub(r"^\s*;\s*|\s*;\s*$", "", text)
    return text.strip()


def _condition(step):
    conditions = step.get("conditions") or {}
    text = conditions.get("raw_description")
    if not isinstance(text, str) or not text.strip():
        parts = []
        for key in (
            "GENERAL_REAGENTS",
            "CATALYSTS",
            "LIGANDS",
            "SOLVENTS",
            "MODIFIERS",
        ):
            values = conditions.get(key) or []
            parts.extend(str(value) for value in values)
        text = "; ".join(parts)
    if not text:
        return None
    return _without_yield(text.strip(), _yield(step)) or None


def build_recipe(source, *, start=0, steps=45, title=None, size=(1200, 850)):
    records = source.get("synthesis") if isinstance(source, dict) else source
    if not isinstance(records, list):
        raise TypeError("Source JSON needs a synthesis list")
    if type(start) is not int or type(steps) is not int or start < 0 or steps < 1:
        raise ValueError("start and steps must be positive integers")
    records = records[start : start + steps]
    if len(records) != steps:
        raise ValueError("Requested route segment exceeds the source list")
    nodes = []
    edges = []
    previous = None
    for number, record in enumerate(records, start + 1):
        reactants, products = _step_parts(record)
        if not reactants or not products:
            raise ValueError(f"Source step {number} has no structures")
        reactant = _continuing_reactant(reactants, previous)
        product = _main_product(products)
        if previous is not None and _canonical(reactant) != _canonical(previous):
            raise ValueError(
                f"Route continuity break before source step {number}. "
                "Choose another segment or supply a branch explicitly."
            )
        if not nodes:
            nodes.append({"id": "I0", "smiles": reactant, "label": "I0"})
        node_id = f"I{len(nodes)}"
        nodes.append({"id": node_id, "smiles": product, "label": node_id})
        edge = {
            "source": nodes[-2]["id"],
            "target": node_id,
            "footnote": f"CbyD step {number}",
        }
        condition = _condition(record)
        if condition:
            edge["conditions"] = condition
        if _yield(record):
            edge["yield_text"] = _yield(record)
        edges.append(edge)
        previous = product
    background = source.get("background", {}) if isinstance(source, dict) else {}
    citation = " · ".join(
        str(value)
        for value in (
            background.get("name"),
            background.get("author"),
            background.get("year"),
            background.get("citation"),
            background.get("doi"),
        )
        if value
    )
    note = (
        "Public Chemistry by Design route segment. "
        + citation
        + ". Structures and conditions are transcribed from the source JSON."
    )
    route = {
        "kind": "route",
        "style": "nature",
        "size": list(size),
        "wrap": True,
        "title": title
        or f"{background.get('name', 'Natural product')} total synthesis",
        "note": note,
        "source": {
            "repository": "Chemistry by Design",
            "license": "CC BY 4.0",
            "url": "https://github.com/chemistry-by-design/cbyd",
            "route": background,
            "start": start + 1,
            "steps": steps,
        },
        "nodes": nodes,
        "edges": edges,
    }
    return {"style": "nature", "size": list(size), "pages": [route]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--steps", type=int, default=45)
    parser.add_argument("--title")
    args = parser.parse_args()
    recipe = build_recipe(
        json.loads(args.source.read_text(encoding="utf-8")),
        start=args.start,
        steps=args.steps,
        title=args.title,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(recipe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
