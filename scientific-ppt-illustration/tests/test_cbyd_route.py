# SPDX-License-Identifier: MIT
"""Public Chemistry by Design route conversion checks."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from cbyd_route import build_recipe


def source():
    return {
        "background": {"name": "fixture", "author": "public", "year": 2026},
        "synthesis": [
            {
                "reaction_smiles": "CCO>>CC=O",
                "conditions": {"raw_description": "MnO2", "YIELD": []},
            },
            {
                "reaction_smiles": "CC=O.O>>CC(=O)O",
                "conditions": {"raw_description": "oxidation", "YIELD": ["82%"]},
            },
        ],
    }


def test_public_rapamycin_gallery_recipe_is_continuous_and_provenanced():
    recipe = json.loads(
        (ROOT / "examples" / "organic-rapamycin.json").read_text(encoding="utf-8")
    )
    page = recipe["pages"][0]
    assert len(page["nodes"]) == 46
    assert len(page["edges"]) == 45
    assert page["source"]["repository"] == "Chemistry by Design"
    assert page["source"]["license"] == "CC BY 4.0"
    assert page["source"]["route"]["doi"] == "10.1021/ja00073a083"
    assert all(
        page["edges"][i]["source"] == page["nodes"][i]["id"]
        and page["edges"][i]["target"] == page["nodes"][i + 1]["id"]
        for i in range(45)
    )

    from rdkit import Chem

    assert all(Chem.MolFromSmiles(node["smiles"]) is not None for node in page["nodes"])


def test_route_conversion_refuses_a_continuity_break():
    bad = deepcopy(source())
    reactants, agents, _ = bad["synthesis"][0]["reaction_smiles"].split(">")
    bad["synthesis"][0]["reaction_smiles"] = f"{reactants}>{agents}>N#N"
    with pytest.raises(ValueError, match="continuity break"):
        build_recipe(bad, steps=2)


def test_route_yield_lists_are_serialized_as_text():
    data = source()
    record = next(
        row for row in data["synthesis"] if isinstance(row.get("conditions", {}).get("YIELD"), list)
        and row["conditions"]["YIELD"]
    )
    page = build_recipe(data, start=data["synthesis"].index(record), steps=1)["pages"][0]
    assert page["edges"][0]["yield_text"] == "; ".join(record["conditions"]["YIELD"])


def test_route_does_not_repeat_yield_in_conditions():
    data = source()
    data["synthesis"][0]["conditions"] = {
        "raw_description": "MsCl; CH2Cl2; 99%",
        "YIELD": ["99%"],
    }
    edge = build_recipe(data, steps=1)["pages"][0]["edges"][0]
    assert edge["conditions"] == "MsCl; CH2Cl2"
    assert edge["yield_text"] == "99%"
