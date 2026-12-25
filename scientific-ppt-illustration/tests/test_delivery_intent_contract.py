# SPDX-License-Identifier: MIT
"""Guard task intent at the unified boundary, independent of Office availability."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
from route_support import figure_print_parameters, origin_decks_parameters
from scientific_ppt import run_request
from task_router import route
from test_entry_gaps_round2 import _deck, _roles
from test_entry_gaps_wired import _micro_deck


def test_negated_apply_is_a_real_read_only_check(tmp_path):
    template = _deck(tmp_path / "template.pptx")
    target = _deck(tmp_path / "target.pptx", fonts=("Calibri", "Calibri"))
    roles = _roles(tmp_path / "roles.json")
    profile = tmp_path / "profile.json"
    run_request("学习这个参考 PPT 的模板样式", sources=[template, roles], destination=profile)
    orig = target.read_bytes()
    q = "只检查模板样式是否兼容，不要修改目标 PPTX"
    state = run_request(q, sources=[profile, target], destination=tmp_path / "check.json")
    assert state["status"] == "succeeded"
    assert state["artifacts"]["result_1"]["metadata"]["report"]["mode"] == "check"
    wrong = tmp_path / "wrong.pptx"
    assert run_request(q, sources=[profile, target], destination=wrong)["status"] == "failed"
    assert not wrong.exists() and target.read_bytes() == orig
    assert origin_decks_parameters("只检查嵌入的 Origin 图样式，不要修改")["mode"] == "review"
    assert origin_decks_parameters("统一修改嵌入的 Origin 图")["mode"] == "restyle"


def test_print_scope_is_explicit():
    parsed = figure_print_parameters("保留 2 mm 白边，按 85 mm 宽仅导出第 2–3 页 PNG，不要 PDF 和 TIFF")
    assert parsed == {"width_mm": 85., "formats": ["png"], "slides": [2, 3]}
    assert figure_print_parameters("第 1、3 至 5 页")["slides"] == [1, 3, 4, 5]
    assert figure_print_parameters("第2页至第4页")["slides"] == [2, 3, 4]
    for invalid in ("导出第3至1页", "导出第2页和最后一页", "导出除第2页外的PPT", "不要 PDF"):
        with pytest.raises(ValueError):
            figure_print_parameters(invalid)


def test_explicit_xanes_zoom_vs_overlay(tmp_path):
    zoom = "以 Ag foil 为参考比较三条 Ag K-edge XANES 的吸收边位移，放大近边，保留 Origin 联动"
    overlay = "把所有样品与 Ag foil 标准样的 XANES 谱画在同一张 Origin 图"
    assert route(zoom)["route"] == "origin_lens"
    assert route(overlay)["route"] == "scientific_data_plot"
    raw = tmp_path / "data.csv"
    raw.write_text("Energy_eV,sample,Ag foil\n25513,0.1,0.2\n25514,0.9,0.8\n")
    state = run_request(overlay, sources=[raw], destination=tmp_path / "out", allow_host=True)
    assert state["status"] == "needs_input"
    assert "overlay" in str(state["action_registry"]["missing_parameters"])


@pytest.mark.parametrize("publish_files", [True, False])
def test_scale_then_print_preserves_first_artifact_and_checks_second(tmp_path, monkeypatch, publish_files):
    import figure_print

    deck, calibration = _micro_deck(tmp_path)
    spec = tmp_path / "scale.json"
    spec.write_text(json.dumps(calibration))
    output = tmp_path / "edited.pptx"
    request = "给 TEM 图把比例尺从 50 nm 改成 100 nm 并绑定放大区域，然后按 90 mm 宽导出 PDF"

    def print_stub(source, directory, **args):
        assert Path(source) == output and args["width_mm"] == 90
        names = {s.name for s in Presentation(source).slides[0].shapes}
        assert "a.bar" in names  # renderer receives the edited deck, not the original
        directory.mkdir()
        data = b"test-host-output"
        record = {"pages": [{"slide": 1, "files": {"pdf": {"sha256": hashlib.sha256(data).hexdigest()}}}]}
        (directory / "print.json").write_text(json.dumps(record))
        if publish_files:
            (directory / "page-1.pdf").write_bytes(data)
        return {"page_count": 1}
    monkeypatch.setattr(figure_print, "print_figures", print_stub)
    pre = run_request(request, sources=[deck, spec], destination=output)
    assert pre["status"] == "needs_input" and not output.exists()
    assert pre["action_registry"]["missing_parameters"]["route_2_figure_print"] == ["allow_host"]
    res = run_request(request, sources=[deck, spec], destination=output, allow_host=True)
    assert res["status"] == ("succeeded" if publish_files else "failed")
    assert [e["status"] for e in res["requested_deliverables"]] == ["succeeded", "succeeded" if publish_files else "failed"]


def test_two_unbound_deliverables_are_not_reported_as_done(tmp_path):
    deck, _spec = _micro_deck(tmp_path)
    out = tmp_path / "never.pptx"
    state = run_request("给 TEM 图加 100 nm 比例尺，然后检查 Word 稿件的题注编号",
                        sources=[deck], destination=out)
    assert state["status"] == "needs_input" and not out.exists()
    assert [s["route"] for s in state["requested_deliverables"]] == ["microscopy", "manuscript_lint"]
