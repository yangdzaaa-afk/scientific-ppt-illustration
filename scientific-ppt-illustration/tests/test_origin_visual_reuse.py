"""Cross-platform entry and PNG tests. The Origin application is not simulated as evidence."""
import json
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import MagicMock, Mock

import numpy as np
from PIL import Image, ImageDraw
import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import origin_native
from origin_author_style import appearance, build_style
from origin_figures import _configure, _request, figure_settings
from origin_layout import resolve
from origin_legend import arrange


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf8")
    return path


def reference(path, font, weight):
    return write(path, {
        "format": "origin-style-1", "graph": path.stem,
        "profile": {"font": font, "line_pt": weight, "aspect": 3.14},
        "observed": {"axes": [{"scale": 2, "limits": [91, 99], "text": "private"}],
                     "plots": [{"color": "#aa3322"}, {"color": "#456789"}]},
    })


@pytest.mark.parametrize("option", ["style_source", "learn_from"])
@pytest.mark.parametrize("target,written", [(2, 2), (1.75, 1.8)])
def test_style_cli_to_native_create(tmp_path, option, target, written):
    refs = [reference(tmp_path/f"{i}.json", font, target) for i, font in enumerate(["Arial", "Cambria", "Cambria"])]
    preset = write(tmp_path/"prior.json", {"style": {"fontFace": "Georgia", "lineWidthPt": 4, "tickLabelPt": 16},
                                           "axisLabels": {"bad": "private"}})
    out = tmp_path/"author.json"
    subprocess.run([sys.executable, SCRIPTS/"origin_author_style.py", *refs, "--preset", preset, "--output", out], check=True)
    record = json.loads(out.read_text())
    assert record["profile"] == {"font": "Cambria", "line_pt": target, "tick_pt": 16, "colors": ["#AA3322", "#456789"]}
    assert record["evidence"]["font"]["support"] == 2
    assert "private" not in str(record) and "aspect" not in str(record)
    with pytest.raises(FileExistsError):
        build_style(refs, out)
    raw = {"id": "new", "source": "data.csv", "axes": ["Time", "Current"]}
    config = write(tmp_path/"request.json", {option: out.name, "request": {"tick_pt": 21}, "figures": [
        {"panels": [raw, dict(raw, id="other", template="MyTemplate"), {"id": "old", "source": "old.opju"}]}]})
    cfg, defaults, _ = _request(config)
    cfg, defaults, _ = _configure(cfg, defaults)
    sheet = cfg["figures"][0]
    panel, template, old = sheet["panels"]
    assert not any("_author_style" in p for p in (template, old))
    assert not appearance(panel, 3, {}).get("colors")
    opts, _ = resolve(figure_settings(cfg, sheet))
    op, graph, layer = Mock(), MagicMock(), Mock()
    graph.__getitem__.return_value = layer
    graph.__iter__.return_value = iter([layer])
    op.new_graph.return_value = graph
    op.lt_float.return_value = 1
    layer.plot_list.return_value = [Mock(), Mock()]
    labels = {k: Mock() for k in ("XB", "YL", "Legend")}
    layer.label.side_effect = labels.get
    data = np.array([[0., 1., 2.], [1., 2., 3.]])
    origin_native.create(op, None, panel, opts, defaults, parsed=(["x", "a", "b"], data))
    assert labels["XB"].text == "Time" and labels["YL"].text == "Current"
    assert [plot.color for plot in layer.plot_list()] == record["profile"]["colors"]
    assert panel["source_points"]["tick_pt"] == 21
    assert panel["source_points"]["line_pt"] == written
    planned = {"requested_pt": target, "write_pt": written, "step_pt": .1}
    assert record["planned_point_storage"]["line_pt"] == planned
    assert panel["point_storage"]["line_pt"] == planned
    for plot in layer.plot_list():
        plot.set_float.assert_any_call("line.width", written)
    assert any("font(Cambria)" in str(cmd) for cmd in op.lt_exec.call_args_list)


def test_conflicts_not_broken_by_preset_or_duplicate_votes(tmp_path):
    a = reference(tmp_path/"a.json", "Arial", 2)
    b = reference(tmp_path/"b.json", "Calibri", 2)
    result = build_style([a, b], tmp_path/"style.json", a)
    assert "font" not in result["profile"] and result["evidence"]["font"]["source"] == "conflict"
    with pytest.raises(ValueError, match="Duplicate"):
        build_style([a, b, a], tmp_path/"duplicate.json")


class Graph:
    name = "Graph1"

    def __init__(self, background, *, spill=False):
        self.background = background
        self.spill = spill
        self.legend = Mock()
        self.legend.text = "\\l(1) %(1)\n\\l(3) %(3)"
        self.legend.get_float.return_value = 19
        self.state = {"layer.left": 0, "layer.top": 0, "layer.width": 100, "layer.height": 100,
                      "page.width": 400, "page.height": 200, "layer.unit": 1,
                      "legend.show": 1, "legend.left": 290, "legend.top": 20}
        self.renders = 0

    def lt_exec(self, cmd):
        for name, value in re.findall(r"(\w+\.\w+)=(-?\d+)", cmd):
            self.state[name] = int(value)

    def lt_float(self, name):
        wrapped = "\n" not in self.legend.text
        if name == "legend.height":
            return 20 if wrapped else 48
        if name == "legend.width":
            return 170 if wrapped else 80
        return self.state[name]

    def save_fig(self, path, width):
        self.renders += 1
        im = self.background.copy()
        if self.state["legend.show"]:
            a, b = self.state["legend.left"], self.state["legend.top"]
            ImageDraw.Draw(im).rectangle((a, b, a+self.lt_float("legend.width")-1,
                                          b+self.lt_float("legend.height")-1), fill="black")
            if self.spill:
                ImageDraw.Draw(im).point((200, 100), fill="blue")
        im.save(path)

    def __getitem__(self, index):
        return self

    def label(self, key):
        return self.legend

    def activate(self):
        pass

    def save(self, path):
        return True


@pytest.mark.parametrize("scene", ["clear", "thin_peak", "wrap", "full", "spill"])
def test_native_arrange_export_roundtrip(scene, tmp_path, monkeypatch):
    im = Image.new("RGB", (400, 200), "white")
    pen = ImageDraw.Draw(im)
    if scene == "thin_peak":
        pen.line([(310, 150), (335, 24), (340, 150)], fill="#fcfcfc")
    if scene in ("wrap", "full"):
        for y in range(0, 201, 36 if scene == "wrap" else 12):
            pen.line([(0, y), (399, y)], fill="#fcfcfc")
    if scene == "spill":
        pen.line([(0, 92), (399, 92)], fill="red")
    graph = Graph(im, spill=scene == "spill")
    restored = Graph(im)
    op = Mock(lt_exec=lambda cmd: restored.lt_exec(cmd) if restored.active else graph.lt_exec(cmd),
              lt_float=lambda key: restored.lt_float(key) if restored.active else graph.lt_float(key))
    restored.active = False
    def reopen(*args):
        restored.active = True
        return restored
    monkeypatch.setattr(origin_native, "reopen", reopen)
    item = {"xy_plots": [{"index": 0}, {"index": 2}]}
    saved = arrange(op, graph, item, tmp_path/"example.opju")
    check = item["legend_check"]
    assert saved is restored and check["attempts"] <= 2 and graph.renders <= 4
    assert saved.legend.text.split() == [r"\l(1)", "%(1)", r"\l(3)", "%(3)"]
    assert not saved.legend.set_float.called
    if scene in ("full", "spill"):
        assert "review" in check["status"] and "legend_columns" not in item
        assert saved.state["legend.left"] == 290 and "\n" in saved.legend.text
        return
    assert check["status"] == "clear"
    if scene == "clear":
        assert check["attempts"] == 0 and check["left"] == 290
    if scene == "thin_peak":
        assert check["attempts"] == 1 and check["left"] != 290
    assert item["legend_columns"] == (2 if scene == "wrap" else 1)


def test_named_author_colors_follow_identity_not_column_order():
    from origin_author_style import bind
    colors = ["#AB0011", "#113355"]
    panels = [{"source": "a.csv", "series": names} for names in (["A", "B"], ["B", "A"])]
    bind({"figures": [{"panels": panels}]}, {"profile": {"colors": colors}})
    assert appearance(panels[0], 2, {})["colors"] == colors
    assert appearance(panels[1], 2, {})["colors"] == colors[::-1]


def test_saved_legend_rejects_lost_wrap_or_size():
    graph = Graph(Image.new("RGB", (400, 200)))
    item = {"source_points": {}, "legend_tokens": graph.legend.text,
            "legend_check": {"status": "clear", "rendered_box_px": [290, 20, 370, 68],
                             "legend_pt": 19, "left": 290, "top": 20}}
    graph.legend.get_float.return_value = 18
    with pytest.raises(ValueError, match="type size"):
        origin_native.verify_points(graph, graph, item)
    graph.legend.get_float.return_value = 19
    graph.legend.text = graph.legend.text.replace("\n", " ")
    with pytest.raises(ValueError, match="legend lost"):
        origin_native.verify_points(graph, graph, item)

def test_effective_width_reopen_excludes_error_and_symbol_only_plots():
    graph = MagicMock()
    plots = [Mock() for _ in range(4)]
    graph[0].plot_list.return_value = plots
    item = {"source_points":{"line_pt":1.8},
            "point_storage":{"line_pt":{"requested_pt":1.75,"write_pt":1.8,"step_pt":.1}},
            "xy_plots":[{"index":0,"kind":"line"},{"index":2,"kind":"line_symbol"},
                        {"index":3,"kind":"scatter"}]}
    plots[0].get_float.return_value=1.8
    plots[2].get_float.return_value=1.800001
    origin_native.verify_points(Mock(), graph, item)
    assert item["point_storage"]["line_pt"]["reopened_pt"] == [1.8,1.800001]
    assert not plots[1].get_float.called and not plots[3].get_float.called
    plots[2].get_float.return_value=1.7
    with pytest.raises(ValueError,match="requested 1.75 pt, write 1.8 pt"):
        origin_native.verify_points(Mock(), graph, item)


def test_width_report_not_taken_from_config(tmp_path):
    config=write(tmp_path/"request.json",{"figures":[{"panels":[{"id":"p","source":"data.csv",
                                               "point_storage":{"line_pt":{"reopened_pt":[99]}}}]}]})
    cfg,_,_=_request(config)
    assert "point_storage" not in cfg["figures"][0]["panels"][0]


def test_author_style_brief_distinguishes_plan_from_write(tmp_path):
    ref = reference(tmp_path/"one.json", "Arial", 1.75)
    out = tmp_path/"author.json"
    cmd = [sys.executable,SCRIPTS/"scientific_ppt.py","--brief","--execute","--request",
           "提取 Origin 作者样式","--source",ref,"--output",out]
    info = json.loads(subprocess.run(cmd,capture_output=True,check=True).stdout)["result"]["metadata"]
    assert not info["host_started"]
    assert info["report"]["profile"]["line_pt"]==1.75
    assert info["report"]["planned_point_storage"]["line_pt"]=={
        "requested_pt":1.75,"write_pt":1.8,"step_pt":.1}
    assert "reopened_pt" not in out.read_text()


def test_single_project_entry_propagates_native_receipt(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from scientific_ppt import run_request

    ref = reference(tmp_path/"source.json", "Arial", 1.75)
    build_style([ref], tmp_path/"style.json")
    (tmp_path/"data.csv").write_text("X,Y\n0,1\n1,2\n")
    config = write(tmp_path/"request.json", {"style_source":"style.json","figures":[
        {"panels":[{"id":"a","source":"data.csv"}]}]})
    receipt = {"requested_pt":1.75,"write_pt":1.8,"step_pt":.1,"reopened_pt":[1.8]}

    def fake_prepare(op, item, src, project, appearance, defaults, native_only):
        assert native_only and item["_author_style"]["line_pt"] == 1.75
        item["point_storage"]={"line_pt":receipt.copy()}
        project.write_bytes(b"CPYUA" + bytes(1024))
        return Mock(), {}

    monkeypatch.setattr("origin_session.origin_session", lambda: nullcontext(Mock()))
    monkeypatch.setattr("origin_native.prepare", fake_prepare)
    text = "用 Nyquist 数据绘制 EIS 图"
    state = run_request(text, sources=config, destination=tmp_path/"test.opju", allow_host=True)
    assert state["status"] == "succeeded", [node.get("error") for node in state["nodes"]]
    assert state["artifacts"]["result_1"]["metadata"]["report"]["point_storage"]["line_pt"] == receipt
