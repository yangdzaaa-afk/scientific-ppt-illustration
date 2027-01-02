# SPDX-License-Identifier: MIT
"""A generated candidate is not a scientific endorsement."""
from pathlib import Path
import sys
import json

from PIL import Image
from pptx import Presentation
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scientific_ppt import main


def brief(capsys, request, *sources, out=None, code=0):
    argv = ["--brief", "--request", request]
    for path in sources:
        argv += ["--source", str(path)]
    if out:
        argv += ["--execute", "--output", str(out)]
    if code:
        with pytest.raises(SystemExit) as exc:
            main(argv)
        assert exc.value.code == code
    else:
        main(argv)
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("request_text", [
    "请画一张多孔薄膜的渗透示意图。",
    "画一幅界面传输机理示意图，用于组会。",
    "绘制半导体导电原理图",
])
def test_plain_concept_is_not_a_missing_image_or_an_entire_talk(capsys, tmp_path, request_text):
    plan = brief(capsys, request_text)
    assert plan["route"] == "scene_compile"
    assert "先调研" in plan["figure_review"]["before_drawing"]
    assert not any("PNG" in item for item in plan["required_inputs"])
    out = tmp_path / "missing.pptx"
    pending = brief(capsys, request_text, out=out, code=2)
    assert pending["figure_review"] == plan["figure_review"]
    assert not out.exists()


def test_device_candidate_declares_pending_review_without_extra_input(tmp_path, capsys):
    q = "画个三电极池示意图"
    plan = brief(capsys, q)
    assert plan["required_inputs"] == ["new PPTX path"]
    result = brief(capsys, q, out=tmp_path / "candidate.pptx")
    assert result["status"] == "succeeded" and not result["deliverable_ready"]
    assert result["figure_review"] == plan["figure_review"]
    assert result["figure_review"]["status"] == "agent_review_pending"
    assert "模板不是依据" in result["figure_review"]["before_drawing"]


def test_role_not_shape_or_arrow_orientation_drives_warning(tmp_path, capsys):
    components = [{"kind": "valve", "id": "a"}, {"kind": "separator", "id": "b"}]
    pages = [{"components": components, "links": [{"role": role, "points": endpoints}]}
             for role, endpoints in [
                 ("flow", ["a.outlet", "b.inlet"]), ("flow", ["a.inlet", "b.drain"]),
                 ("flow", ["a.inlet", "a.outlet"]),
                 ("link", ["a.inlet", "b.drain"]), ("flow", [[20, 200], "b.inlet"])]]
    source = tmp_path / "entry.json"
    source.write_text(json.dumps({"slides": pages}))
    output = tmp_path / "entry.pptx"
    result = brief(capsys, "用原生场景绘制实验装置", source, out=output)
    meta = result["result"]["metadata"]
    assert meta["review_required"] and not result["deliverable_ready"]
    review = meta["report"]["scene_review"]
    assert review["count"] == 2
    assert [(r["slide"], r["endpoint"], r["anchor"]) for r in review["findings"]] == [
        (2, "source", "a.inlet"), (2, "target", "b.drain")]
    assert all("工况" in r["check"] for r in review["findings"])
    assert len(Presentation(output).slides) == 5


def test_reference_roles_alone_do_not_prove_wrong_direction():
    from reference_relations import trace_relations
    roles = {"x": {"role": "inlet"}, "y": {"role": "outlet"}}
    edges = [{"id": "a", "source": "x", "target": "y", "type": "transport"},
             {"id": "b", "source": "y", "target": "x", "type": "transport", "condition": "reverse"}]
    graph, risks = trace_relations(edges, roles)
    assert not risks and graph["nodes"]["y"]["outgoing"] == ["b"]


def test_review_precedes_even_exact_flat_reconstruction(tmp_path, capsys):
    src = tmp_path / "source.png"
    image = Image.new("RGB", (400, 260), "white")
    image.paste("#236582", (30, 60, 120, 160))
    image.paste("#AD823E", (220, 50, 310, 160))
    image.save(src)
    original = src.read_bytes()
    for i, q in enumerate(("按这张参考图重建可编辑 PPT", "按这张参考图原样重建可编辑 PPT")):
        review = brief(capsys, q, src)["figure_review"]
        done = brief(capsys, q, src, out=tmp_path / str(i))
        assert done["figure_review"] == review and not done["deliverable_ready"]
        assert "普通还原" in review["before_drawing"] and "明确要求原样" in review["before_drawing"]
        assert len(Presentation(tmp_path / str(i) / "figure.pptx").slides[0].shapes) == 2
        assert src.read_bytes() == original


def test_only_added_explanation_in_a_mixed_request(tmp_path, capsys):
    source = tmp_path / "data.csv"
    source.write_text("E,mu\n1,10\n2,20\n")
    base = "用 Origin 排版这组光谱"
    for q in (base, base + "，不要画机理图", base + "，标题改成“画一张机理示意图”"):
        assert "figure_review" not in brief(capsys, q, source)
    q = base + "，再加一个电荷转移机理示意图。"
    plan = brief(capsys, q, source)
    assert "仅对新增" in plan["figure_review"]["before_drawing"]
    assert plan["route"] == "scientific_data_plot"
    assert not (tmp_path / "result").exists()


@pytest.mark.parametrize("q", ["用 SMILES: CCO 画一张分子结构图。", "用 ChemDraw 画给定结构，嵌进 PPT，不改结构身份。",
                                "用 ChemDraw 画给定分子结构示意图。", "用 ChemDraw 画这个分子的结构图", "按原始数据画一张公式换算示意图。",
                                "按计时电流表计算观测区间的有符号电荷积分", "把第 1 页标题的字号改为 18 磅。"])
def test_bound_facts_do_not_trigger_research(capsys, q):
    assert "figure_review" not in brief(capsys, q)


def test_declared_steps_keep_exact_binder(capsys):
    q = "画一张可编辑的研究流程图：洗涤→干燥→称量"
    r = brief(capsys, q)
    assert r["route"] == "scene_compile" and "核对明示" in r["figure_review"]["before_drawing"]
    assert "新绘示意先调研" not in str(r)


def test_scoped_intents_protect_literals_and_other_panels(tmp_path, capsys):
    data = tmp_path / "unseen.csv"
    data.write_text("E,mu\n1,2\n2,4\n")
    for q in ("Origin 只改颜色，右边再补一幅界面传输机理示意图。",
              "保持原始数值，判断谱峰归属并标在图上。"):
        assert brief(capsys, q, data)["figure_review"]["scope"] == ["new_claim"]
    for q in ("按数据画曲线，别加机理图", "按原图的数值作图，不用画机制图",
              "将图题改为“判断峰归属并标注机理图”", "Plot the curves, do not add a schematic."):
        assert "figure_review" not in brief(capsys, q, data)
    assert brief(capsys, "Draw a schematic of a counterflow heat exchanger.")["route"] == "scene_compile"


def test_source_bound_direction_survives_exact_copy_and_recheck(tmp_path, capsys):
    from hashlib import sha256
    from reference_update import refresh
    from reference_relations import review_declared
    picture = tmp_path / "ref.png"
    image = Image.new("RGB", (780, 320), "white")
    image.paste("#236582", (50, 100, 160, 210))
    image.paste("#236582", (600, 100, 710, 210))
    image.save(picture)
    digest = sha256(picture.read_bytes()).hexdigest()
    edge = dict(id="feed", type="transport", source="A", target="B", condition="run")
    note = dict(locator="sample manual section 4", source="B", target="A", type="transport", condition="run")
    spec = dict(source=picture.name, sha256=digest, objects=[
        dict(id=name, kind="ellipse", box_px=[x,100,110,110], fill="236582") for name,x in [("A",50),("B",600)]],
        relations=[edge], relation_basis={"feed":note}, width_mm=160, visual_review=False)
    cfg = tmp_path / "plan.json"
    cfg.write_text(json.dumps(spec))
    ordinary = brief(capsys, "请按这张参考图重建为可编辑原生PPT", picture, cfg)
    assert ordinary["figure_review"]["scope"] == ["review_reference"]
    assert ordinary["source_binding"]["relation_review"]["conflicting_relations"] == ["feed"]
    out = tmp_path / "candidate"
    result = brief(capsys, "按这张参考图原样重建可编辑原生PPT", picture, cfg, out=out)
    assert result["figure_review"]["scope"] == ["preserve_source"]
    summary = result["result"]["metadata"]["report"]["relation_review"]
    assert summary == ordinary["source_binding"]["relation_review"]
    report = json.loads((out/"reconstruction.json").read_text())
    assert report["scene"]["relations"][0]["source"] == "A"
    assert sha256(picture.read_bytes()).hexdigest() == digest
    updated = refresh(out/"figure.pptx", report,
                      {"relations":{"feed":{"source":"B","target":"A"}}}, tmp_path/"corrected")
    assert updated["scene"]["relations"][0]["source"] == "B"
    assert not updated["scene"]["risks"]
    note["condition"] = "reverse"
    assert review_declared(spec)["review"][0]["risk"] == "different_evidence_scope"
    edge["type"] = note["type"] = "association"
    note["condition"] = edge["condition"]
    assert "review" not in review_declared(spec)
    note["source"] = "missing"
    with pytest.raises(ValueError):
        review_declared(spec)


def test_review_is_scoped_to_the_frozen_inputs_and_reopened_output(tmp_path):
    from figure_task_contract import prepare, validate, REQUIRED_REVIEW_KEYS
    from hashlib import sha256
    src = tmp_path / "source.csv"
    src.write_text("x,y\n1,2\n")
    req = tmp_path/"request.json"
    out = tmp_path/"output.pptx"
    frozen = tmp_path/"contract.json"
    panel = dict(id="a",role="signal",source=src.name)
    data = dict(task="update panel", constraints=["keep observations"], sources=[src.name],
                outputs=[out.name], panels=[panel], scope=dict(include=["a"]))
    for bad in ([panel, panel], [{**panel, "source":"other.csv"}]):
        req.write_text(json.dumps(dict(data, panels=bad)))
        with pytest.raises(ValueError):
            prepare(req)
    req.write_text(json.dumps(data))
    prepare(req, frozen)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(out)
    seen = validate(frozen, require_outputs=True)
    assert seen["valid"] and not seen["review_current"]
    review = dict(status="pass", completed=list(REQUIRED_REVIEW_KEYS),
                  output_sha256={out.name:sha256(out.read_bytes()).hexdigest()})
    assert validate(frozen, review=review)["review_current"]
    deck = Presentation(out)
    deck.slides.add_slide(deck.slide_layouts[6])
    deck.save(out)
    assert not validate(frozen, review=review)["review_current"]


def test_verify_the_saved_native_arrow_not_just_the_scene(tmp_path, capsys):
    from zipfile import ZipFile
    from lxml import etree
    from edit_native import N
    from scene_delivery import review_saved_connections
    objects = [dict(id=k, type="rect", geometry=dict(x=x, y=100, width=110, height=90))
               for k, x in [("start",60), ("end",520)]]
    link = dict(id="path", source="start", target="end", metadata=dict(scientific_relation="transport"))
    basis = {"path": dict(source="start", target="end", type="transport", locator="bench spec §2")}
    src = tmp_path/"source.json"
    src.write_text(json.dumps(dict(schema_version=1, page=dict(width=700, height=350),
                                   metadata=dict(relation_basis=basis), objects=objects, connections=[link])))
    out = tmp_path/"deck.pptx"
    state = brief(capsys, "用场景 JSON 编译出可编辑 PPTX", src, out=out)
    assert state["result"]["metadata"]["report"]["scene_review"]["count"] == 0
    pptx = tmp_path/"changed.pptx"
    with ZipFile(out) as original, ZipFile(pptx, "w") as modified:
        for name in original.namelist():
            blob = original.read(name)
            if name == "ppt/slides/slide1.xml":
                page = etree.fromstring(blob)
                connector = page.find(".//p:cxnSp", N)
                connector.find(".//a:tailEnd", N).set("type", "none")
                head = connector.find(".//a:headEnd", N)
                if head is None:
                    head = etree.SubElement(connector.find(".//a:ln", N), "{"+N["a"]+"}headEnd")
                head.set("type", "triangle")
                blob = etree.tostring(page)
            modified.writestr(name, blob)
    assert review_saved_connections(pptx, basis)["findings"][0]["risk"] == "declared_relation_conflict"
    assert review_saved_connections(out, basis)["count"] == 0



def test_changed_molecule_has_a_scoped_advisory_not_a_data_edit():
    from chemdraw_update import identity_review
    original = {"1/a": {"smiles": "CCO"}, "1/b": {"smiles": "CCN"}, "2/c": {"smiles": "CCN"}}
    changed = {**original, "1/a": {"smiles": "CCN"}}
    assert not identity_review(original, original, ["1/b"])
    result = identity_review(original, changed, ["1/a"])
    assert result["structure_review"][0]["same_structure_on_slide"] == ["1/b"]
    assert not identity_review(changed, changed, ["1/a"])
    assert changed["1/a"]["smiles"] == "CCN" and original["1/a"]["smiles"] == "CCO"


@pytest.mark.parametrize("prompt", [
    "帮我画清楚传感器怎么测位移", "做张图讲明白干涉仪为什么有条纹",
    "绘制光路图，解释干涉条纹的形成", "用图说明纤维为什么能导光",
    "画一台封闭减速器，从上方斜看外观。", "画一张全反射光路图",
    "做一个细胞核的剖面图", "画一组太阳能电池的分层爆炸图",
    "画一个微流控芯片，俯视图", "Draw a cross section of an insulated flask."
])
def test_new_drawing_without_schematic_keyword(capsys, prompt):
    result = brief(capsys, prompt)
    assert result["route"] == "scene_compile"
    assert result["figure_review"]["scope"] == ["new_schematic"]
    assert not any("PNG" in k for k in result["required_inputs"])


def test_material_visibility_does_not_move_a_bound_feature(tmp_path, capsys):
    from view_review import review_saved_view
    from spatial_geometry import Camera
    # A transparent cover is a valid expression. The location stays invariant.
    src = tmp_path / "scene.json"
    camera = dict(projection="perspective", focal_distance=100, near=1, scale=2,
                  origin=[180,100], azimuth=0, elevation=0)
    spec = dict(feature="detail", surface="inner", cover="casing", mode="translucent",
                locator="design section A", camera=camera, point=[60,0,-20])
    x, y, _ = Camera(**camera).project(spec["point"])
    assert x == 280 and y == 100
    detail = dict(id="detail", type="ellipse", geometry=dict(x=x-6,y=y-6,width=12,height=12),
                  metadata={"physical_surface":"inner"}, style=dict(fill="876523"))
    face = dict(id="casing",type="path",geometry=dict(commands=[
        ["M",60,20],["L",340,20],["L",330,168],["L",90,180],["Z"]]),
                style=dict(fill=["129ABD",35]))
    basis = [spec]
    def run(n, objects):
        src.write_text(json.dumps(dict(schema_version=1,page=dict(width=400,height=200),
            metadata=dict(view_basis=basis),objects=objects)))
        dst = tmp_path / f"out{n}.pptx"
        result = brief(capsys, "将场景 JSON 编译为原生 PPTX", src, out=dst)
        check = result["result"]["metadata"]["report"]["view_review"]
        assert check == review_saved_view(dst,basis) and not result["deliverable_ready"]
        return check["findings"][0]["risks"] if check["count"] else []
    assert run(1,[detail,face]) == []
    assert "feature_in_front_of_cover" in run(2,[face,detail])
    detail["metadata"]["physical_surface"] = "outer"
    assert run(3,[detail,face]) == ["surface_conflict"]
    detail["metadata"]["physical_surface"] = "inner"
    face["style"]["fill"] = "129ABD"
    assert run(4,[detail,face]) == ["cover_opacity_mismatch"]
    spec["mode"] = "opaque"
    assert not run(5,[detail,face])
    pres = Presentation(tmp_path/"out5.pptx")
    pres.slides[0].shapes[0].left = 0
    pres.save(tmp_path/"moved.pptx")
    assert review_saved_view(tmp_path/"moved.pptx",basis)["findings"][0]["risks"] == ["lost_overlap"]
    # The sample is STILL inside both shapes: checking only overlap misses a shift.
    from edit_native import patch_pptx
    small = tmp_path / "shift.pptx"
    out = tmp_path / "out5.pptx"
    key = Presentation(out).slides[0].shapes[0].shape_id
    receipt = patch_pptx(out, small, [dict(slide=1, shape_id=key, move_mm=[0, .6])])
    assert receipt["changes"][0]["review_required"]
    assert not review_saved_view(small, basis)["count"]
    registered = [dict(spec, feature_anchor=[.5, .5], anchor_tolerance=.1)]
    assert review_saved_view(out, registered)["count"] == 0
    assert review_saved_view(small, registered)["findings"][0]["risks"] == ["feature_anchor_shifted"]
    with pytest.raises(ValueError):
        review_saved_view(small, [dict(spec, feature_anchor=[.5, .5])])
    spec["point"][2] = 99
    assert run(6,[detail,face]) == ["point_clipped"]


def test_explanation_intent_preserves_calibrated_microscopy_and_data(capsys):
    assert brief(capsys, "画一幅晶格条纹局部放大图")["route"] == "microscopy"
    for text in ("用 Origin 把给定的电流数据画成电流随时间变化的曲线",
                 "请问怎么画一个表格", "标题改成“画清楚芯片怎么工作”",
                 "给定 SMILES 用 ChemDraw 画分子结构式"):
        assert "figure_review" not in brief(capsys, text)
