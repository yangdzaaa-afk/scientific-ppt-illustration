# SPDX-License-Identifier: MIT
"""Closed-step checks. An attractive drawing or a CDX round trip is insufficient."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
Chem = pytest.importorskip("rdkit.Chem")

from organic_electrons import resolve_page
from organic_events import compile_events


def gallery():
    return json.loads(
        (ROOT / "examples/organic-events.json").read_text(encoding="utf-8")
    )


def row(page, step):
    return gallery()["pages"][page - 1]["steps"][step - 1]


def resolve(step):
    return resolve_page({"kind": "mechanism", "steps": [step]})["steps"][0]


def atom(key, i=0):
    return {"mol": key, "atom": i}


def species(key, smiles, **kwargs):
    return dict(id=key, smiles=smiles, **kwargs)


def chlorination():
    return {
        "label": "Hydrogen abstraction",
        "reactants": [species("Cl", "[Cl]"), species("RH", "C", hydrogens=[0])],
        "products": [species("HCl", "Cl", hydrogens=[0]), species("R", "[CH3]")],
        "events": [
            {
                "type": "HAT",
                "radical": atom("Cl"),
                "hydrogen": {"mol": "RH", "hydrogen": 0, "hydrogen_index": 2},
            }
        ],
    }


@pytest.mark.parametrize("page,step,alias", [
    (2, 1, "single electron transfer"),
    (2, 2, "proton-coupled electron transfer"),
    (3, 1, "LigandExchange"),
])
def test_long_names_keep_the_same_chemistry(page, step, alias):
    data = row(page, step)
    expected = resolve(data)["arrows"]
    data["events"][0]["type"] = alias
    assert resolve(data)["arrows"] == expected


def test_hat_represents_each_electron_and_distinguishes_equivalent_hydrogens():
    step = chlorination()
    original = deepcopy(step)
    answer = resolve(step)
    assert step == original
    assert answer["event_labels"] == ["HAT"]
    a, b, c = answer["arrows"]
    assert [x["electrons"] for x in (a, b, c)] == [1, 1, 1]
    assert a["from"] == {"mol": "Cl", "electron": 0}
    assert a["to"] == b["to"] == {"forming": [["Cl", 0], ["RH", 3]]}
    assert b["from"] == c["from"] == {"mol": "RH", "sigma": [0, 3]}
    assert c["to"] == atom("RH")
    del step["events"][0]["hydrogen"]["hydrogen_index"]
    with pytest.raises(ValueError, match="hydrogen_index"):
        resolve(step)


def test_reject_old_hat_and_wrong_cc_even_after_restoring_mass():
    step = chlorination()
    step["reactants"] = [species("Cl", "C[CH2]"), species("RH", "CC", hydrogens=[0])]
    step["products"] = [species("p", "CCC")]
    event = step["events"][0]
    event.update(radical=atom("Cl", 1), sigma={"mol": "RH", "bond": [0, 1]})
    with pytest.raises(ValueError, match="Unbalanced.*C -1"):
        resolve(step)
    step["products"] = [species("p", "CC"), species("r", "[CH2]C")]
    with pytest.raises(ValueError, match="selected X-H"):
        resolve(step)
    event["sigma"]["bond"] = [0, 2]
    with pytest.raises(ValueError, match="selected X-H"):
        resolve(step)
    event["sigma"]["bond"] = [4, 0]
    assert resolve(step)["arrows"][1]["from"]["sigma"] == [0, 4]
    event["radical"] = atom("Cl", 0)
    with pytest.raises(ValueError, match="actual radical"):
        resolve(step)


def test_hat_rejects_wrong_regioisomer_with_same_total_radicals():
    step = chlorination()
    step["reactants"][1]["smiles"] = "CCC"
    step["products"][1]["smiles"] = "C[CH]C"
    with pytest.raises(ValueError, match="HAT: supplied products"):
        resolve(step)


def test_old_ester_pcet_and_incorrect_channels():
    step = row(1, 2)
    step.pop("balance")
    step["events"] = row(2, 2)["events"]
    step["products"] = [species("ester", "COC(=O)C")]
    del step["arrows"]
    with pytest.raises(ValueError, match="Unbalanced.*formal charge"):
        resolve(step)
    step = row(2, 2)
    event = step["events"][0]
    event["proton"]["electrons"] = 2
    with pytest.raises(ValueError, match="proton displacement"):
        resolve(step)
    del event["proton"]["electrons"]
    event["electron"]["from"] = event["proton"]["from"]
    with pytest.raises(ValueError, match="H nucleus"):
        resolve(step)
    event["electron"]["from"] = atom("phenol")
    event["proton"]["to"] = atom("amine")
    with pytest.raises(ValueError, match="reactant"):
        resolve(step)


def test_pcet_matches_sites_and_keeps_proton_separate():
    step = row(2, 2)
    step["events"][0]["electron"]["from"] = atom("phenol")
    red, blue = resolve(step)["arrows"]
    assert red["from"] == {"mol": "phenol", "site": "donor-0"} and red["electrons"] == 1
    assert blue == {
        "from": atom("phenol", 13),
        "to": atom("phenol", 12),
        "kind": "proton",
    }
    step["products"][0]["smiles"] = "[O]c1ccccc1-c1cc[nH+]cc1"
    with pytest.raises(ValueError, match="PCET: supplied products"):
        resolve(step)


def test_sn2_cannot_be_promoted_to_set_even_with_same_balance():
    step = row(1, 3)
    assert [a["electrons"] for a in resolve(step)["arrows"]] == [2, 2]
    step["events"] = [
        dict(
            type="SET",
            electrons=1,
            **{"from": atom("fluoride"), "to": atom("alkyl", 1)},
        )
    ]
    step.pop("balance")
    step["arrows"].pop(0)
    with pytest.raises(ValueError, match="one checked event"):
        resolve(step)
    del step["arrows"]
    with pytest.raises(ValueError, match="SET: supplied products"):
        resolve(step)


def test_set_wrong_acceptor_and_electron_count():
    step = row(2, 1)
    event = step["events"][0]
    assert resolve(step)["arrows"][0]["from"] == {"mol": "phenolate", "charge": 0}
    event["electrons"] = 2
    with pytest.raises(ValueError, match="one electron"):
        resolve(step)
    event.update(electrons=1, to=atom("oxidant", 1))
    with pytest.raises(ValueError, match="SET: supplied products"):
        resolve(step)


def test_ligand_exchange_requires_departure_and_retains_hydrogens():
    step = row(3, 1)
    x, y = resolve(step)["arrows"]
    assert x["from"] == {"mol": "water", "site": "donor-0"}
    assert y["from"] == {"mol": "complex", "bond": [0, 1]}
    assert y["to"] == atom("complex")
    assert [x["electrons"], y["electrons"]] == [2, 2]
    del step["events"][0]["leaving"]
    with pytest.raises(ValueError, match="leaving ligand"):
        resolve(step)
    step["reactants"] = [species("metal", "[Fe+2]Cl"), species("ligand", "N")]
    step["products"] = [species("product", "N[Fe+2]Cl")]
    with pytest.raises(ValueError, match="Unbalanced.*H -1"):
        resolve(step)


def test_independent_ammine_substitution_requires_dative_bond():
    step = {
        "reactants": [species("a", "N"), species("b", "N->[Ag+]<-O")],
        "products": [species("c", "N->[Ag+]<-N"), species("d", "O")],
        "events": [
            {
                "type": "ligand_exchange",
                "incoming": atom("a"),
                "metal": atom("b", 1),
                "leaving": atom("b", 2),
            }
        ],
    }
    assert len(resolve(step)["arrows"]) == 2
    step["reactants"][1]["smiles"] = "N->[Ag+]O"
    step["products"][1]["smiles"] = "[OH]"
    with pytest.raises(ValueError, match="dative bond"):
        resolve(step)


def test_half_reaction_requires_electron_and_does_not_transmute_isotopes():
    step = row(3, 2)
    assert resolve(step)["products"][1]["particle"] == "electron"
    step["products"].pop()
    with pytest.raises(ValueError, match="formal charge"):
        resolve(step)
    step = row(1, 2)
    step["products"][0]["smiles"] = "C[18OH]"
    with pytest.raises(ValueError, match="18O"):
        resolve(step)


@pytest.mark.parametrize(
    "s", ["[O-]C", "[NH2-]", "[S-]C", "[CH3-]", "[F-]", "[Cl-]", "[Br-]", "[I-]"]
)
def test_local_negative_donor_display(s):
    # Only the donor fragment is under test.
    page = {
        "kind": "route",
        "nodes": [species("a", s, arrows=[{"from": atom("a"), "to": atom("b")}])],
    }
    donor = resolve_page(page)["nodes"][0]
    assert donor["circled"] == [0] and not donor.get("sites")
    assert donor["arrows"][0]["from"] == {"mol": "a", "charge": 0}


@pytest.mark.parametrize(
    "name",
    [
        "oxidative_addition",
        "reductive_elimination",
        "migratory_insertion",
        "beta-H elimination",
        "photoexcitation",
        "energy transfer",
    ],
)
def test_annotation_only_events_preserve_user_arrows(name):
    arrow = {
        "from": {"mol": "a", "site": "occupied"},
        "to": {"mol": "a", "site": "vacant"},
        "electrons": 1,
    }
    page = {
        "kind": "network",
        "nodes": [{"events": [{"type": name, "arrows": [arrow]}]}],
    }
    out = compile_events(page)
    assert out["nodes"][0]["arrows"] == [arrow]
    assert compile_events(out) == out


def test_reject_bypasses_and_partial_events():
    step = row(2, 1)
    step["balance"] = False
    with pytest.raises(ValueError, match="cannot be disabled"):
        resolve(step)
    step["events"][0]["type"] = "unknown"
    del step["balance"]
    with pytest.raises(ValueError, match="Unsupported"):
        resolve(step)
    with pytest.raises(ValueError, match="needs reactants"):
        compile_events({"kind": "cycle", "nodes": [{"events": [{"type": "HAT"}]}]})
    step = row(1, 2)
    step.pop("balance")
    step["arrows"][0]["from"] = {"mol": "acid", "hydrogen": 3}
    with pytest.raises(ValueError, match="X-H"):
        resolve(step)


@pytest.mark.skipif(
    not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)(), reason="CDX required"
)
def test_gallery_delivery_and_relink(tmp_path):
    from check_chemdraw import inspect_presentation
    from organic_links import relink
    from organic_synthesis import build
    from pptx import Presentation
    from pptx.util import Pt

    cfg = gallery()
    original = deepcopy(cfg)
    out = tmp_path / "gallery.pptx"
    assert build(cfg, out) == {"slides": 4, "molecules": 34}
    assert cfg == original
    rows = inspect_presentation(out, edited=True)
    assert {k: v["smiles"] for k, v in rows.items()} == {
        f"{i}/Step {j} / {item['id']}": Chem.CanonSmiles(item["smiles"])
        for i, page in enumerate(cfg["pages"], 1)
        for j, step in enumerate(page["steps"], 1)
        for item in step["reactants"] + step["products"]
        if "smiles" in item
    }
    deck = Presentation(out)
    page = deck.slides[1]
    (proton,) = [s for s in page.shapes if s.name.startswith("Proton transfer ")]
    assert proton._element.xpath(".//a:prstDash[@val='dash']")
    assert proton._element.xpath(".//a:tailEnd[@type='arrow']")
    x = proton.left
    next(s for s in page.shapes if s.name == "Step 2 / phenol").left += Pt(4)
    moved, fixed = tmp_path / "moved.pptx", tmp_path / "fixed.pptx"
    deck.save(moved)
    assert relink(moved, fixed)["updated"] == 1
    updated = Presentation(fixed).slides[1]
    assert (
        abs(next(s.left for s in updated.shapes if s.name == proton.name) - x - Pt(4))
        < 5
    )
    assert inspect_presentation(fixed, edited=True) == rows
    bad = tmp_path / "bad.pptx"
    cfg["pages"][0]["steps"][0]["products"].pop()
    with pytest.raises(ValueError, match="Unbalanced"):
        build(cfg, bad)
    assert not bad.exists()


@pytest.mark.parametrize("index", [2, 3])
def test_polar_arrows_are_pairs_and_must_return_to_the_leaving_atom(index):
    step = row(1, index)
    resolve(step)
    step["arrows"][0]["electrons"] = 1
    with pytest.raises(ValueError, match="electron-pair"):
        resolve(step)
    step["arrows"][0]["electrons"] = 2
    step["arrows"][1]["to"]["atom"] = 1
    with pytest.raises(ValueError, match="departing atom"):
        resolve(step)


def test_polar_regioisomer_rejected():
    step = row(1, 3)
    step["reactants"][1]["smiles"] = "CCCBr"
    step["products"][0]["smiles"] = "CC(F)C"
    step["arrows"][0]["to"]["atom"] = 2
    step["arrows"][1] = {
        "from": {"mol": "alkyl", "sigma": [2, 3]},
        "to": atom("alkyl", 3),
    }
    with pytest.raises(ValueError, match="Polar substitution: supplied"):
        resolve(step)


def test_layout_hints_in_original_atom_order():
    import numpy as np
    from chemical_layout import candidates, planar_star, proximity

    molecule = Chem.MolFromSmiles("Oc1ccccc1-c1ccccn1")
    trial = proximity(candidates(molecule, "auto", None), [0, 12])[0][1]
    xy = trial.GetConformer().GetPositions()
    assert np.linalg.norm(xy[0] - xy[12]) < 3.2
    assert Chem.MolToSmiles(molecule) == Chem.MolToSmiles(trial)
    metal = Chem.MolFromSmiles(row(3, 1)["reactants"][1]["smiles"])
    xy = planar_star(metal, [0, 2, 4, 3])[0][1].GetConformer().GetPositions()
    assert np.dot(xy[2] - xy[1], xy[4] - xy[1]) == pytest.approx(0)
    with pytest.raises(ValueError, match="metal"):
        planar_star(metal, [0, 1, 2, 3])


@pytest.mark.parametrize(
    ("smiles", "n"), [("O=C=O", 1), ("C=C=C", 1), ("O=C=C=C=O", 3), ("CC=O", 0)]
)
def test_cumulenes_retain_visible_central_carbon_in_cdx(smiles, n):
    from io import BytesIO

    import olefile
    from chemdraw_measure import records
    from chemdraw_ole import STYLES, cdx_identity, shared

    if not getattr(Chem, "HasChemDrawCDXSupport", lambda: False)():
        pytest.skip("CDX required")
    drawing = shared(smiles, scheme=STYLES["mechanism"])
    with olefile.OleFileIO(BytesIO(drawing.storage)) as ole:
        data = ole.openstream("CONTENTS").read()
    assert cdx_identity(data) == Chem.CanonSmiles(smiles)
    assert (
        sum(tag == 0x700 and value.endswith(b"C") for _, tag, value in records(data))
        == n
    )


def elementary_step(name, reactants, products, **event):
    return resolve_page(
        {
            "kind": "mechanism",
            "steps": [
                {
                    "reactants": reactants,
                    "products": products,
                    "events": [{"type": name, **event}],
                }
            ],
        }
    )["steps"][0]


@pytest.mark.parametrize("addition", ["oxidative_addition", "OxidativeAddition"])
def test_oxidative_addition_and_reductive_elimination_are_graph_rewrites(addition):
    step = elementary_step(
        addition,
        [species("complex", "P->[Pd]<-P"), species("rxn", "CBr")],
        [species("product", "C[Pd](Br)(<-P)<-P")],
        metal={"mol": "complex", "metal": 1},
        oxidation=[0, 2],
        bond={"mol": "rxn", "sigma": [0, 1]},
    )
    assert len(step["arrows"]) == 2 and all(a["electrons"] == 2 for a in step["arrows"])
    step = elementary_step(
        "reductive_elimination",
        [species("complex", "C[Pd](Br)(<-P)<-P")],
        [species("complex_out", "P->[Pd]<-P"), species("rxn", "CBr")],
        metal={"mol": "complex", "metal": 1},
        oxidation=[2, 0],
        a={"mol": "complex", "atom": 0},
        b={"mol": "complex", "atom": 2},
    )
    assert len(step["arrows"]) == 2


def test_oxidative_addition_rejects_wrong_bond_and_oxidation():
    base = {
        "reactants": [species("complex", "P->[Pd]<-P"), species("rxn", "CBr")],
        "products": [species("product", "C[Pd](Br)(<-P)<-P")],
        "events": [
            {
                "type": "oxidative_addition",
                "metal": {"mol": "complex", "metal": 1},
                "oxidation": [0, 1],
                "bond": {"mol": "rxn", "sigma": [0, 1]},
            }
        ],
    }
    with pytest.raises(ValueError, match="oxidation"):
        resolve_page({"kind": "mechanism", "steps": [base]})
    base["events"][0]["oxidation"] = [0, 2]
    base["events"][0]["bond"]["sigma"] = [0, 0]
    with pytest.raises(ValueError, match="distinct"):
        resolve_page({"kind": "mechanism", "steps": [base]})


def test_migratory_insertion_handles_alkene_and_carbonyl():
    alkene = elementary_step(
        "migratory_insertion",
        [species("complex", "C[Pd](<-P)<-P"), species("alkene", "C=C")],
        [species("product", "CC[CH2][Pd](<-P)<-P")],
        metal={"mol": "complex", "metal": 1},
        oxidation=[2, 2],
        migrating={"mol": "complex", "atom": 0},
        alpha={"mol": "alkene", "atom": 0},
        beta={"mol": "alkene", "atom": 1},
    )
    assert len(alkene["arrows"]) == 2
    carbonyl = elementary_step(
        "migratory_insertion",
        [species("complex", "C[Pd](<-P)(<-P)(<-[C-]#[O+])")],
        [species("product", "[CH3][C](=O)[Pd](<-P)<-P")],
        metal={"mol": "complex", "metal": 1},
        oxidation=[2, 2],
        migrating={"mol": "complex", "atom": 0},
        carbonyl={"mol": "complex", "atom": 4},
    )
    assert len(carbonyl["arrows"]) == 2
    assert carbonyl["arrows"][1]["from"].get("pi") == [4, 5]


def test_beta_h_elimination_requires_a_real_beta_h_and_forms_hydride():
    step = elementary_step(
        "beta_H_elimination",
        [species("complex", "CC[Pd](<-P)<-P", hydrogens=[0])],
        [species("product", "C=C.[H][Pd](<-P)<-P")],
        metal={"mol": "complex", "metal": 2},
        oxidation=[2, 2],
        alpha={"mol": "complex", "atom": 1},
        hydrogen={"mol": "complex", "hydrogen": 0, "hydrogen_index": 0},
    )
    assert len(step["arrows"]) == 2
    with pytest.raises(ValueError, match="hydrogen_index"):
        elementary_step(
            "beta_H_elimination",
            [species("complex", "CC[Pd](<-P)<-P", hydrogens=[0])],
            [species("product", "C=C.[H][Pd](<-P)<-P")],
            metal={"mol": "complex", "metal": 2},
            oxidation=[2, 2],
            alpha={"mol": "complex", "atom": 1},
            hydrogen={"mol": "complex", "hydrogen": 0},
        )


def test_photoexcitation_and_energy_transfer_preserve_graph_identity():
    photo = elementary_step(
        "photoexcitation",
        [species("g", "C", state="S0")],
        [species("e", "C", state="S1")],
        wavelength_nm=450,
    )
    assert photo["arrows"] == [] and photo["event_labels"] == ["photoexcitation"]
    transfer = elementary_step(
        "energy_transfer",
        [species("d", "C", state="S1"), species("a", "N", state="S0")],
        [species("dp", "C", state="S0"), species("ap", "N", state="S1")],
        mode="singlet",
        donor=["d", "dp"],
        acceptor=["a", "ap"],
    )
    assert transfer["arrows"] == []
    bad = {
        "reactants": [species("d", "C1CC1", state="S1"), species("a", "N", state="S0")],
        "products": [species("dp", "C=CC", state="S0"), species("ap", "N", state="S1")],
        "events": [
            {
                "type": "energy_transfer",
                "mode": "singlet",
                "donor": ["d", "dp"],
                "acceptor": ["a", "ap"],
            }
        ],
    }
    with pytest.raises(ValueError, match="identity"):
        resolve_page({"kind": "mechanism", "steps": [bad]})


def test_complete_events_cannot_fall_back_to_manual_arrows():
    step = {
        "reactants": [species("complex", "P->[Pd]<-P"), species("rxn", "CBr")],
        "products": [species("product", "C[Pd](Br)(<-P)<-P")],
        "events": [
            {
                "type": "oxidative_addition",
                "metal": {"mol": "complex", "metal": 1},
                "oxidation": [0, 2],
                "bond": {"mol": "rxn", "sigma": [0, 1]},
                "arrows": [{"from": atom("complex", 1), "to": atom("rxn", 0)}],
            }
        ],
    }
    with pytest.raises(ValueError, match="named elementary anchors"):
        resolve_page({"kind": "mechanism", "steps": [step]})


def test_structural_elementary_events_reject_balanced_but_wrong_products():
    step = {
        "reactants": [species("complex", "C[Pd](<-P)<-P"), species("alkene", "CC=C")],
        # Same elemental inventory as the valid insertion, with the new bond at
        # the opposite alkene carbon.  Stoichiometric balance alone is not
        # sufficient for a mechanism drawing.
        "products": [species("product", "CC(C)[CH2][Pd](<-P)<-P")],
        "events": [{
            "type": "migratory_insertion",
            "metal": {"mol": "complex", "metal": 1},
            "oxidation": [2, 2],
            "migrating": {"mol": "complex", "atom": 0},
            "alpha": {"mol": "alkene", "atom": 1},
            "beta": {"mol": "alkene", "atom": 2},
        }],
    }
    with pytest.raises(ValueError, match="MIGRATORY_INSERTION: supplied products"):
        resolve_page({"kind": "mechanism", "steps": [step]})


def test_metal_event_flow_false_suppresses_only_electron_overlay():
    step = elementary_step(
        "oxidative_addition",
        [species("complex", "P->[Pd]<-P"), species("rxn", "CBr")],
        [species("product", "C[Pd](Br)(<-P)<-P")],
        metal={"mol": "complex", "metal": 1},
        oxidation=[0, 2],
        bond={"mol": "rxn", "sigma": [0, 1]},
        flow=False,
    )
    assert step["arrows"] == []


@pytest.mark.parametrize("name", ["SN1", "SN2", "E1", "E2", "cycloaddition", "proton transfer"])
def test_declared_mechanism_vocabulary_keeps_explicit_arrows(name):
    arrow = {"from": atom("a", 0), "to": atom("b", 0), "electrons": 2}
    page = {"kind": "network", "nodes": [{"events": [{"type": name, "arrows": [arrow]}]}]}
    assert compile_events(page)["nodes"][0]["arrows"] == [arrow]
