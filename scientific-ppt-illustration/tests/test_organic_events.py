# SPDX-License-Identifier: MIT
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from organic_events import compile_events
from organic_electrons import resolve_page


def test_hat_expands_to_two_explicit_fishhooks():
    page = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [
                {"id": "rad", "smiles": "C[CH2]"},
                {"id": "donor", "smiles": "CC", "hydrogens": [1]},
            ],
            "products": [{"id": "product", "smiles": "CCC"}],
            "events": [{
                "type": "HAT",
                "radical": {"mol": "rad", "atom": 1},
                "sigma": {"mol": "donor", "bond": [0, 1]},
                "hydrogen": {"mol": "donor", "hydrogen": 1, "hydrogen_index": 0},
                "target": {"mol": "rad", "atom": 1},
            }],
        }],
    }
    compiled = resolve_page(page)
    arrows = compiled["steps"][0]["arrows"]
    assert len(arrows) == 2
    assert all(a["electrons"] == 1 for a in arrows)
    assert arrows[0]["to"] == {"mol": "donor", "atom": 2}
    assert arrows[1]["from"] == {"mol": "donor", "bond": [0, 1]}
    assert compiled["steps"][0]["event_labels"] == ["HAT"]


def test_pcet_keeps_proton_and_electron_channels_distinct():
    page = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [
                {"id": "base", "smiles": "C[O-]"},
                {"id": "acid", "smiles": "CC(=O)O", "hydrogens": [3]},
            ],
            "products": [{"id": "salt", "smiles": "COC(=O)C"}],
            "events": [{
                "type": "PCET",
                "electron": {
                    "from": {"mol": "base", "atom": 1},
                    "to": {"mol": "acid", "atom": 1},
                    "electrons": 1,
                },
                "proton": {
                    "from": {"mol": "acid", "hydrogen": 3},
                    "to": {"mol": "base", "atom": 1},
                },
            }],
        }],
    }
    compiled = resolve_page(page)
    arrows = compiled["steps"][0]["arrows"]
    assert [a["electrons"] for a in arrows] == [1, 2]
    assert arrows[0]["from"] == {"mol": "base", "charge": 1}
    assert arrows[1]["from"] == {"mol": "acid", "atom": 4}


@pytest.mark.parametrize("event_type", ["SET", "oxidative_addition", "reductive_elimination", "ligand_exchange", "migratory_insertion", "beta-H elimination", "photoexcitation", "energy transfer"])
def test_explicit_events_are_normalized_without_inference(event_type):
    raw = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [{"id": "a", "smiles": "C"}],
            "products": [{"id": "b", "smiles": "C"}],
            "events": [{"type": event_type, "arrows": [{"from": {"mol": "a", "atom": 0}, "to": {"mol": "b", "atom": 0}, "electrons": 1}]}],
        }],
    }
    out = compile_events(raw)
    assert out["steps"][0]["arrows"][0]["electrons"] == 1
    assert out["steps"][0]["event_labels"] == [event_type]


def test_events_reject_missing_anchors_and_unknown_types():
    base = {"kind": "mechanism", "steps": [{"reactants": [], "products": [], "events": []}]}
    bad = copy.deepcopy(base)
    bad["steps"][0]["events"] = [{"type": "HAT", "radical": {"mol": "a", "atom": 0}}]
    with pytest.raises(ValueError, match="HAT needs"):
        compile_events(bad)
    bad["steps"][0]["events"] = [{"type": "not-a-real-event", "arrows": []}]
    with pytest.raises(ValueError, match="Unsupported"):
        compile_events(bad)


@pytest.mark.parametrize("smiles", ["[O-]", "[N-]", "[S-]", "[C-]", "[F-]", "[Cl-]", "[Br-]", "[I-]"])
def test_compact_mode_uses_circled_minus_for_singly_charged_donors(smiles):
    page = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [{"id": "anion", "smiles": smiles}],
            "products": [{"id": "acceptor", "smiles": "C"}],
            "arrows": [{
                "from": {"mol": "anion", "atom": 0},
                "to": {"mol": "acceptor", "atom": 0},
                "electrons": 2,
            }],
        }],
    }
    resolved = resolve_page(page)
    donor = resolved["steps"][0]["reactants"][0]
    arrow = resolved["steps"][0]["arrows"][0]
    assert donor["circled"] == [0]
    assert "sites" not in donor or donor["sites"] == []
    assert arrow["from"] == {"mol": "anion", "charge": 0}


def test_neutral_donor_draws_only_the_participating_lone_pair():
    page = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [{"id": "alcohol", "smiles": "CO"}],
            "products": [{"id": "acceptor", "smiles": "C"}],
            "arrows": [{
                "from": {"mol": "alcohol", "atom": 1},
                "to": {"mol": "acceptor", "atom": 0},
                "electrons": 2,
            }],
        }],
    }
    resolved = resolve_page(page)
    donor = resolved["steps"][0]["reactants"][0]
    arrow = resolved["steps"][0]["arrows"][0]
    assert donor.get("circled", []) == []
    assert donor["sites"] == [{"kind": "pair", "atom": 1, "id": "donor-1"}]
    assert arrow["from"] == {"mol": "alcohol", "site": "donor-1"}


def test_multiple_hydrogens_require_an_explicit_hydrogen_index():
    page = {
        "kind": "mechanism",
        "steps": [{
            "reactants": [
                {"id": "rad", "smiles": "[CH2]C"},
                {"id": "donor", "smiles": "CC", "hydrogens": [1]},
            ],
            "products": [{"id": "product", "smiles": "CCC"}],
            "events": [{
                "type": "HAT",
                "radical": {"mol": "rad", "atom": 1},
                "sigma": {"mol": "donor", "bond": [0, 1]},
                "hydrogen": {"mol": "donor", "hydrogen": 1},
                "target": {"mol": "rad", "atom": 1},
            }],
        }],
    }
    with pytest.raises(ValueError, match="hydrogen_index"):
        resolve_page(page)


def test_example_is_public_and_compiles():
    cfg = json.loads((ROOT / "examples" / "organic-events.json").read_text(encoding="utf-8"))
    out = {"pages": [resolve_page(page) for page in cfg["pages"]]}
    assert out["pages"][0]["steps"][0]["event_labels"] == ["HAT"]
    assert out["pages"][0]["steps"][1]["event_labels"] == ["PCET"]
