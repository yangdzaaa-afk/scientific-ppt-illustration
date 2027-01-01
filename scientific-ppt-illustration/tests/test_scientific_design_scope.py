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
                                "用 ChemDraw 画给定分子结构示意图。", "按原始数据画一张公式换算示意图。",
                                "按计时电流表计算观测区间的有符号电荷积分", "把第 1 页标题的字号改为 18 磅。"])
def test_bound_facts_do_not_trigger_research(capsys, q):
    assert "figure_review" not in brief(capsys, q)


def test_declared_steps_keep_exact_binder(capsys):
    q = "画一张可编辑的研究流程图：洗涤→干燥→称量"
    r = brief(capsys, q)
    assert r["route"] == "scene_compile" and "核对明示" in r["figure_review"]["before_drawing"]
    assert "新绘示意先调研" not in str(r)
