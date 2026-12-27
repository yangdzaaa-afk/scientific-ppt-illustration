# SPDX-License-Identifier: MIT
"""Geometry checks and in-memory CDX/OOXML round trips. No desktop automation."""

import sys
from copy import deepcopy
from io import BytesIO
from itertools import combinations, pairwise
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import organic_routes as routes
from check_chemdraw import inspect_presentation
from chemdraw_ole import SchemeScale
from pptx_primitives import Canvas, U

chem = pytest.importorskip("rdkit.Chem")
pytest.importorskip("olefile")
pytestmark = pytest.mark.skipif(
    not getattr(chem, "HasChemDrawCDXSupport", lambda: False)(),
    reason="requires ChemDraw-enabled RDKit",
)
SCALE = SchemeScale(14.4, 10, 0.6)
MOLECULES = ("CCO", "CC(=O)O", "CCN", "CCCl", "CCOC", "CCC", "CC=O")


def example(n, pairs, kind="route"):
    # Synthetic layout cases only. The edges are not proposed transformations.
    nodes = [
        {"id": str(j), "smiles": MOLECULES[j % len(MOLECULES)], "label": f"{j + 1}a"}
        for j in range(n)
    ]
    steps = [
        {
            "source": str(a),
            "target": str(b),
            "label": f"Step {i + 1}",
            "conditions": "H₂O, 25 °C",
            "yield_text": "82%",
            "selectivity_text": "96% ee",
        }
        for i, (a, b) in enumerate(pairs)
    ]
    return {
        "kind": kind,
        "title": "Geometry exercise",
        "note": "Synthetic layout test",
        "nodes": nodes,
        "edges": steps,
    }


def assert_clear(canvas):
    for slide in canvas.presentation.slides:
        ink = []
        for shape in slide.shapes:
            l, t = shape.left / U, shape.top / U
            r, b = l + shape.width / U, t + shape.height / U
            assert (
                l >= 0
                and t >= 0
                and r <= canvas.presentation.slide_width / U
                and b <= canvas.presentation.slide_height / U
            )
            if not shape.name.endswith("/ arrow"):
                ink.append((shape.name, l, t, r, b))
        for (u, l, t, r, b), (v, x, y, z, w) in combinations(ink, 2):
            assert min(r, z) - max(l, x) < 0.01 or min(b, w) - max(t, y) < 0.01, (u, v)


def check_objects(canvas, plan, page):
    out = BytesIO()
    canvas.presentation.save(out)
    out.seek(0)
    objects = inspect_presentation(out, metrics=True)
    by_id = {
        node["id"]: chem.MolToSmiles(chem.MolFromSmiles(node["smiles"]))
        for node in page["nodes"]
    }
    assert len(objects) == sum(len(p["nodes"]) for p in plan)
    for p in plan:
        for k in p["nodes"]:
            row = objects[f"{p['slide']}/Compound {k}"]
            assert row["smiles"] == by_id[k]
            assert row["display"]["distortion"] < 0.0001
            assert row["display"]["bond_pt"] == pytest.approx(SCALE.bond_pt, abs=0.001)


def test_diamond_and_retro():
    canvas = Canvas(800, 450)
    page = example(4, [(0, 1), (0, 2), (1, 3), (2, 3)])
    page["nodes"][1]["branch"] = 2
    page["nodes"][2]["branch"] = 1
    page["edges"][1].update(relation="retro", footnote="a  Isolated")
    page["edges"][3]["conditions"] = "K_{2}CO_{3}\n室温"
    before = deepcopy(page)
    rendered = routes.render_routes(canvas, page, SCALE)
    assert page == before
    assert len(rendered) == 1 and sorted(rendered[0]["edges"]) == list(range(4))
    items = {s.name: s for s in canvas.slide.shapes}
    assert items["Compound 1"].top > items["Compound 2"].top
    assert len(items["Step 2 / arrow"]._element.xpath(".//a:moveTo")) == 3
    assert len(canvas.slide._element.xpath(".//a:tailEnd[@type='triangle']")) == 3
    assert canvas.slide._element.xpath(".//a:rPr[@baseline='-25000']")
    assert "室温" in [s.text for s in items.values() if s.has_text_frame]
    assert_clear(canvas)
    check_objects(canvas, rendered, page)


def test_route_conditions_use_native_formula_baselines():
    page = example(2, [(0, 1)])
    page["edges"][0]["conditions"] = "CH2Cl2; BF3·OEt2; H2O; 80 °C"
    canvas = Canvas(800, 450)
    routes.render_routes(canvas, page, SCALE)
    condition = next(shape for shape in canvas.slide.shapes if shape.name == "Step 1.2")
    baselines = condition._element.xpath(".//a:rPr[@baseline='-25000']")
    assert len(baselines) == 5
    # The temperature is a measurement, so its 80 remains on the normal
    # baseline while formula digits receive native subscript formatting.
    assert any(
        run.text == "O; 80"
        and run._r.get_or_add_rPr().get("baseline") is None
        for run in condition.text_frame.paragraphs[0].runs
    )


def test_shorter_branch_aligns_to_join():
    page = example(4, [(0, 1), (1, 3), (2, 3)])
    canvas = Canvas(800, 450)
    assert len(routes.render_routes(canvas, page, SCALE)) == 1
    centers = {s.name: s.left + s.width / 2 for s in canvas.slide.shapes}
    assert abs(centers["Compound 1"] - centers["Compound 2"]) < 3
    assert_clear(canvas)


@pytest.mark.parametrize("n", [2, 3, 4, 6])
def test_cycle(n):
    page = example(n, [(i, (i + 1) % n) for i in reversed(range(n))], "cycle")
    page.update(center="Catalytic cycle")
    canvas = Canvas(800, 450)
    plan = routes.render_routes(canvas, page, SCALE)
    assert len(plan) == 1 and plan[0]["edges"] == list(reversed(range(n)))
    xml = canvas.slide._element
    assert len(xml.xpath(".//a:cubicBezTo")) >= n
    assert len(xml.xpath(".//a:tailEnd")) == n
    assert_clear(canvas)
    check_objects(canvas, plan, page)


@pytest.mark.parametrize("cycle", [False, True])
def test_continuations_repeat_intermediate_at_original_scale(cycle):
    n = 14
    page = example(
        n,
        [(i, (i + 1) % n) for i in range(n if cycle else n - 1)],
        "cycle" if cycle else "route",
    )
    canvas = Canvas(800, 450)
    canvas.slide = canvas.presentation.slides.add_slide(
        canvas.presentation.slide_layouts[6]
    )
    plan = routes.render_routes(canvas, page, SCALE)
    assert len(plan) > 1
    assert [p["slide"] for p in plan] == list(range(2, len(plan) + 2))
    assert canvas.slide == canvas.presentation.slides[-1]
    assert [i for p in plan for i in p["edges"]] == list(range(len(page["edges"])))
    for previous, current in pairwise(plan):
        assert set(previous["nodes"]) & set(current["nodes"])
    if cycle:
        assert plan[-1]["nodes"][-1] == "0"
    assert_clear(canvas)
    check_objects(canvas, plan, page)


def test_shared_core_forwarded_at_both_boundaries(monkeypatch):
    page = example(2, [(0, 1)])
    page["core"] = "CC"
    page["nodes"][1]["core"] = None
    calls = []

    def intercept(func):
        def wrapper(*args, **kwargs):
            calls.append((func.__name__, kwargs.pop("core", None)))
            return func(*args, **kwargs)

        return wrapper

    monkeypatch.setattr(routes, "shared", intercept(routes.shared))
    monkeypatch.setattr(routes, "add_chemdraw", intercept(routes.add_chemdraw))
    routes.render_routes(Canvas(800, 450), page, SCALE)
    assert calls == [
        (op, core) for op in ("shared", "add_chemdraw") for core in ("CC", None)
    ]


@pytest.mark.parametrize(
    "error", ["cycle", "separate", "direction", "unknown", "relation", "overflow"]
)
def test_failed_plan_leaves_slide_clean(error):
    page = example(3, [(0, 1), (1, 2)])
    if error == "cycle":
        page["edges"].append({"source": "2", "target": "0"})
    if error == "separate":
        page["kind"] = "cycle"
    if error == "direction":
        page["nodes"][2]["stage"] = 0
    if error == "unknown":
        page["edges"][0]["source"] = "missing"
    if error == "relation":
        page["edges"][0]["relation"] = "unknown"
    if error == "overflow":
        page["edges"][1]["conditions"] = "W" * 200
    canvas = Canvas(800, 450)
    with pytest.raises(ValueError):
        routes.render_routes(canvas, page, SCALE)
    assert not canvas.slide.shapes and len(canvas.presentation.slides) == 1


def test_parallel_paths_and_explicit_branch_order():
    # The input order in the product column is reversed.
    page = example(4, [(0, 3), (1, 2)])
    canvas = Canvas(800, 450)
    assert len(routes.render_routes(canvas, page, SCALE)) == 1
    items = {s.name: s for s in canvas.slide.shapes}
    assert items["Compound 3"].top < items["Compound 2"].top
    assert_clear(canvas)
    page["nodes"][2]["branch"] = -1
    # Incompatible fixed ordering uses separate pages rather than crossed arrows.
    assert len(routes.render_routes(Canvas(800, 450), page, SCALE)) == 2


def test_long_chain_wrap_and_overlay():
    page = example(10, [(j, j + 1) for j in range(9)])
    for e in page["edges"]:
        e.pop("label")
        e.pop("selectivity_text")
    page["nodes"][0]["padding"] = 10
    calls = []

    def record(canvas, item, drawing, box, scheme, name):
        assert drawing.atoms and scheme == SCALE and name.endswith(item["id"])
        calls.append((item["id"], box))

    canvas = Canvas(800, 450)
    plan = routes.render_routes(canvas, page, SCALE, node_overlay=record)
    assert len(plan) == 1 and len(calls) == 10
    assert len({round(box[1] + box[3] / 2) for _, box in calls}) >= 2
    assert plan[0]["edges"] == list(range(9))
    assert_clear(canvas)
    check_objects(canvas, plan, page)
    page["wrap"] = False
    assert len(routes.render_routes(Canvas(800, 450), page, SCALE)) > 1


def test_network_example():
    import json

    config = json.loads(
        (Path(__file__).parents[1] / "examples/network.json").read_text("utf8")
    )
    canvas = Canvas(*config["size"])
    page = config["pages"][0]
    plan = routes.render_routes(canvas, page, SCALE)
    assert len(plan) == 1 and len(plan[0]["edges"]) == 5
    assert_clear(canvas)
    assert len(canvas.slide._element.xpath(".//p:oleObj")) == 2
    assert canvas.slide._element.xpath(".//a:prstDash[@val='dash']")
    shape = next(s for s in canvas.slide.shapes if s.name == "Step 5 / arrow")
    desc = json.loads(shape._element.xpath("./p:nvSpPr/p:cNvPr/@descr")[0])
    assert desc["label"] == "2 × 1 e⁻" and desc["highlight"]
    assert shape._element.xpath(".//a:srgbClr/@val") == [SCALE.accent]


def test_shared_intermediate_and_explicit_return():
    page = example(
        7, [(0, 1), (1, 2), (2, 3), (3, 0), (0, 4), (4, 5), (5, 6), (6, 0)], "network"
    )
    page["cycles"] = [["0", "1", "2", "3"], ["0", "4", "5", "6"]]
    for e in page["edges"]:
        for key in ("conditions", "yield_text", "selectivity_text"):
            del e[key]
    page["edges"][1]["relation"] = "resonance"
    page["edges"][4]["relation"] = "equilibrium"
    canvas = Canvas(800, 450)
    plan = routes.render_routes(canvas, page, SCALE)
    assert len(plan[0]["nodes"]) == 7
    assert len(canvas.slide._element.xpath(".//a:headEnd")) == 1
    assert_clear(canvas)
    check_objects(canvas, plan, page)
    page["edges"].pop()
    with pytest.raises(ValueError, match="closing"):
        routes.render_routes(Canvas(), page, SCALE)


def test_pinned_branch_backflow():
    nodes = [
        {"id": k, "text": k, "pos": p}
        for k, p in zip("abc", [[0.2, 0.25], [0.8, 0.25], [0.5, 0.75]], strict=True)
    ]
    page = {
        "kind": "network",
        "nodes": nodes,
        "edges": [{"source": a, "target": b} for a, b in ("ab", "bc", "cb", "ca")],
    }
    page["edges"][0].update(label="Transfer", label_pos=[0.5, 0.1])
    c = Canvas(800, 450)
    plan = routes.render_routes(c, page, SCALE)
    assert sorted(plan[0]["edges"]) == [0, 1, 2, 3]
    assert_clear(c)
    page["edges"][0]["label_pos"] = [0.2, 0.25]
    with pytest.raises(ValueError, match="overlaps"):
        routes.render_routes(Canvas(), page, SCALE)

def test_new_scheme_stores_reopenable_structures_not_flat_pictures(tmp_path):
    import json
    import olefile
    from zipfile import ZipFile
    from scientific_ppt import run_request

    spec={'size':[780,300],'pages':[{'kind':'route','title':'Keto–enol forms',
          'nodes':[{'id':'k','label':'Ketone','smiles':'CC(C)=O'},{'id':'e','label':'Enol','smiles':'CC(O)=C'}],
          'edges':[{'source':'k','target':'e','relation':'equilibrium'}]}]}
    src=tmp_path/'route.json';src.write_text(json.dumps(spec))
    before=src.read_bytes();out=tmp_path/'new.pptx'
    r=run_request('绘制有机反应路线图，后续可在 ChemDraw 中改键。',sources=[src],destination=out)
    assert r['status']=='succeeded' and src.read_bytes()==before
    with ZipFile(out) as z:
        keys=[]
        for name in sorted(n for n in z.namelist() if n.startswith('ppt/embeddings/')):
            with olefile.OleFileIO(BytesIO(z.read(name))) as cf:
                m,=chem.MolsFromCDXML(cf.openstream('CONTENTS').read())
                keys.append(chem.MolToInchiKey(m))
    assert keys==[chem.MolToInchiKey(chem.MolFromSmiles(n['smiles'])) for n in spec['pages'][0]['nodes']]
