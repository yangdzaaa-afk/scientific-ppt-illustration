# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Mm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scientific_ppt import run_request


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf8")
    return path


def result(state):
    assert state["status"] == "succeeded", [n.get("error") for n in state["nodes"]]
    assert not state["deliverable_ready"]
    json.dumps(state)
    return state["artifacts"]["result_1"]["metadata"]


def test_three_sources_and_unresolved_reply(tmp_path):
    doc = Document()
    doc.add_comment(doc.add_paragraph().add_run("Q"), text="Define Q", author="Reviewer")
    doc.add_paragraph("[[eq]]")
    source = tmp_path / "original.docx"
    doc.save(source)
    changes = save(tmp_path / "changes.json", {
        "equations": [{"anchor": "[[eq]]", "expression": "Q=It", "id": "charge"}]})
    revised = tmp_path / "revised.docx"
    result(run_request("化学式设置原生上下标", sources=[source, changes], destination=revised))
    request = "将审稿意见映射到论文修改位置"
    replies = save(tmp_path / "replies.json", [
        {"comment": "0", "bookmark": "charge", "reply": "Added."},
        {"comment": "1", "bookmark": "missing", "reply": "Pending."}])
    state = run_request(request, sources=[source, revised])
    assert list(state["action_registry"]["missing_parameters"].values()) == [["request"]]
    meta = result(run_request(request, sources=[source, revised, replies]))
    assert meta["review_required"]
    first = meta["report"]["responses"][0]
    assert first["status"] == "linked" and first["revised_selection"] == "Q=It"


@pytest.mark.parametrize("auto", [True, False])
def test_pptx_formula_runs(tmp_path, auto):
    ppt = Presentation()
    slide = ppt.slides.add_slide(ppt.slide_layouts[6])
    box = slide.shapes.add_textbox(Mm(5), Mm(5), Mm(40), Mm(20))
    box.name, box.text = "气体", "CO2"
    src, out = tmp_path / "original.pptx", tmp_path / "out.pptx"
    ppt.save(src)
    request = "把第1页的“气体”改为CO_{2}，使用原生上下标"
    ops = None if auto else [{"slide": 1, "name": "气体", "formula": "CO_{2}"}]
    result(run_request(request, sources=src, destination=out, operations=ops))
    assert 'baseline="-25000"' in Presentation(out).slides[0].shapes[0]._element.xml
    assert "baseline" not in Presentation(src).slides[0].shapes[0]._element.xml


def test_output_protection_and_proposal(tmp_path):
    src = save(tmp_path / "palette.json", {"entities": [{"id": "Cu", "role": "catalyst"}]})
    out = save(tmp_path / "old.json", {})
    for file in (src, out):
        original = file.read_bytes()
        assert run_request("跨图统一配色", sources=src, destination=file)["status"] == "failed"
        assert file.read_bytes() == original
    assert result(run_request("跨图统一配色", sources=src,
                              destination=tmp_path / "new.json"))["status"] == "proposed"


def test_separate_exact_components_and_reject_unexplained_pixels(tmp_path):
    source = tmp_path / "shapes.png"
    image = Image.new("RGB", (240, 160), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 20, 30, 70), fill="#134C72")
    draw.ellipse((50, 60, 80, 90), fill="#134C72")
    image.save(source)
    out = tmp_path / "native"
    meta = result(run_request("把参考图拆成可编辑 PPT", sources=source, destination=out))
    assert meta["bundle"] and meta["review_required"]
    assert len(Presentation(out / "figure.pptx").slides[0].shapes) == 2
    with ZipFile(out / "figure.pptx") as archive:
        assert not any(name.startswith("ppt/media/") for name in archive.namelist())
    draw.line((1, 1, 50, 50), fill="black")
    image.save(source)
    bad = tmp_path / "unrecognized"
    # An unexplained pixel pattern cannot become an automatic native drawing.
    # It now has a recoverable handoff, not a failed opaque reconstruction.
    import hashlib
    original = source.read_bytes()
    refusal = run_request("重绘参考图", sources=source, destination=bad)
    assert refusal["status"] == "needs_input" and not refusal["deliverable_ready"]
    inspection = refusal["reference_inspection"]
    assert inspection["sha256"] == hashlib.sha256(original).hexdigest()
    assert inspection["advanced_plan_template"]["sha256"] == inspection["sha256"]
    assert inspection["capability_handoffs"]
    assert source.read_bytes() == original
    assert not bad.exists()
    meta = result(run_request("不要重绘，直接插入图片", sources=source, destination=tmp_path / "image.pptx"))
    assert meta["status"] == "placed"


@pytest.mark.parametrize("kind", ["H 型池", "流动池", "三电极池"])
def test_device_without_config(tmp_path, kind):
    meta = result(run_request("画个" + kind + "示意图", destination=tmp_path / "device"))
    assert meta["report"]["conceptual_template"]
    assert len(Presentation(tmp_path / "device/scenes.pptx").slides[0].shapes)


def test_assembled_neb_chart(tmp_path):
    (tmp_path / "e.csv").write_text("path,E\n0,2\n0.4,5\n2,0\n")
    src = save(tmp_path / "job.json", {"jobs": [dict(id="trajectory", mode="neb",
               source="e.csv", coordinate="path", energy_eV="E")]})
    out = tmp_path / "assembled"
    meta = result(run_request("准备 NEB 能量路径", sources=src, destination=out, assemble=True))
    assert meta["bundle"] and not meta["host_started"]
    assert list(Presentation(out / "figures.pptx").slides[0].shapes[0].chart.series[0].values) == [0, 3, -2]


def test_vesta_is_a_host_even_with_direct_export(tmp_path):
    cfg = save(tmp_path / "job.json", {})
    state = run_request("批量 VESTA 构型加入 SI", sources=cfg, destination=tmp_path / "out")
    assert state["status"] == "needs_input"
    assert list(state["action_registry"]["missing_parameters"].values()) == [["allow_host"]]


@pytest.mark.parametrize("device", ["H 型电解池", "三电极池", "流动池"])
def test_device_exact_pptx_output_and_labels(tmp_path, device):
    from task_router import route
    output = tmp_path / "new" / "cell.pptx"
    text = f"画一张 {device}示意图，放在一页可编辑的 PPT 里。"
    assert route(text)["support"]["required_inputs"] == ["new PPTX path"]
    meta = result(run_request(text, destination=output))
    assert Path(meta["output"]) == output
    deck = Presentation(output)
    assert len(deck.slides) == 1
    labels = sorted((s for s in deck.slides[0].shapes if s.has_text_frame and s.text),
                    key=lambda s: s.left)
    assert len(labels) == (7 if device == "流动池" else 3)
    assert all(a.left + a.width <= b.left for a, b in zip(labels, labels[1:]))
    before = output.read_bytes()
    assert run_request(text, destination=output)["status"] == "failed"
    assert output.read_bytes() == before
    additional = run_request(f"画一张 {device}示意图，增加气体管路", destination=tmp_path / "other")
    assert additional["status"] == "needs_input" and not (tmp_path / "other").exists()


def test_inline_smiles_and_failed_parse(tmp_path):
    from audit_pptx import audit
    out = tmp_path / "molecule.pptx"
    meta = result(run_request("请用 SMILES: C[C@H](O)F 画分子结构", destination=out))
    assert meta["report"]["drawings"]["1/Compound 1"]["smiles"] == "C[C@H](O)F"
    assert len(Presentation(out).slides[0].shapes) == 1
    audit_result = audit(out, delivery_mode="Hybrid")
    assert not audit_result["errors"] and audit_result["visible_embedded_count"] == 1
    assert audit_result["slides"][0]["editable_leaves"] == 0
    assert not audit_result["slides"][0]["embedded_objects"][0]["host_edit_verified"]
    assert audit(out, require_split=True)["errors"] and audit(out, require_native=True)["errors"]
    preview_only = tmp_path / "preview_only.pptx"
    with ZipFile(out) as source, ZipFile(preview_only, "w") as target:
        for part in source.namelist():
            target.writestr(part, bytes(512) if part.endswith(".bin") else source.read(part))
    assert audit(preview_only)["delivery_mode"] == "Rendered"
    # PowerPoint sometimes shares one relationship across repeated structures.
    from copy import deepcopy
    copy = tmp_path / "repeated.pptx"
    deck = Presentation(out)
    slide = deck.slides[0]
    second = deepcopy(slide.shapes[0]._element)
    second.xpath(".//p:cNvPr")[0].set("id", "42")
    slide.shapes._spTree.append(second)
    deck.save(copy)
    assert audit(copy)["visible_embedded_count"] == 2
    bad = tmp_path / "bad.pptx"
    assert run_request("用 SMILES C1CCC 画分子结构", destination=bad)["status"] == "failed"
    assert not bad.exists()


def test_bound_palette_and_compact_result(tmp_path):
    from scientific_ppt import _brief_result
    from test_palette_apply import fixture
    config = save(tmp_path / "job.json", fixture(tmp_path))
    out = tmp_path / "bundle"
    state = run_request("跨图统一配色", sources=config, destination=out)
    meta = result(state)
    assert meta["bundle"] and meta["report"]["documents"]["a.pptx"]["changed"] == 2
    assert (out / "b.pptx").read_bytes() == (tmp_path / "b.pptx").read_bytes()
    meta["report"]["extra"] = "x" * 2000
    brief = _brief_result(state)
    assert "extra" not in brief["result"]["metadata"]["report"]
    assert "extra" in meta["report"] and brief["result"]["sha256"]


@pytest.mark.parametrize("micro", [True, False])
def test_assembly_keeps_materials_and_reports_limits(tmp_path, micro):
    if micro:
        Image.new("L", (160, 100)).save(tmp_path / "sample.png")
        text, spec = "根据显微图做标尺", dict(source="sample.png", step=0.1, unit="nm")
    else:
        atom = dict(key="O", xyz=[0, 0, 0], radius=0.2, color="AA1122")
        text, spec = "三维构型", dict(width=320, height=260, layers=[dict(kind="atoms", atoms=[atom])],
                                      title="Single site", caption="O")
    src = save(tmp_path / "config.json", spec)
    out = tmp_path / "bundle"
    wrong = tmp_path / "bundle.pptx"
    assert run_request(text, sources=src, destination=wrong, assemble=True)["status"] == "failed"
    assert not wrong.exists()
    meta = result(run_request(text, sources=src, destination=out, assemble=True))
    assert meta["status"] == "assembled" and meta["review_required"]
    assert (out / "panels").is_dir() and (out / "figures.pptx").is_file()
    assert meta["report"] == json.loads((out / "assembly.json").read_text("utf-8"))


def test_reference_review_needs_permission(tmp_path):
    spec = save(tmp_path / "job.json", {"visual_review": True})
    state = run_request("重绘参考图", sources=spec, destination=tmp_path / "ref")
    assert state["status"] == "failed" and "--allow-host" in str(state["nodes"])
    assert not (tmp_path / "ref").exists()
