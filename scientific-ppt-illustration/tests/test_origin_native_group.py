# SPDX-License-Identifier: MIT
"""Native group control contract; separate opt-in OriginPro desktop acceptance."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_native import prepare, verify_axes
from origin_series import line_group_spec, native_line_group

BINDINGS = [{"x": 0, "y": col, "yerr": -1} for col in (1, 2, 3)]
COLORS = ["#1254ac", "#ff6e20", "#212121"]


def test_same_axes_cyclic_palette_and_nonconsecutive_worksheet_columns():
    inputs = [dict(row, y=col) for row, col in zip(BINDINGS, (1, 3, 5))]
    assert line_group_spec({"group_curves": "require"}, inputs, COLORS[:2]) == {
        "datasets": ["PanelData_B", "PanelData_D", "PanelData_F"],
        "colors": ["#1254AC", "#FF6E20", "#1254AC"],
    }
    assert [row["y"] for row in inputs] == [1, 3, 5]
    assert line_group_spec({"group_curves": "off"}, inputs, []) is None
    with pytest.raises(ValueError, match="auto, require or off"):
        line_group_spec({"group_curves": "yes"}, inputs, COLORS)
    with pytest.raises(ValueError, match="palette"):
        line_group_spec({"group_curves": "require"}, inputs, ["blue"])


@pytest.mark.parametrize(("kwargs", "rows"), [
    ({}, BINDINGS[:1]), ({"kind": "dual_y"}, BINDINGS),
    ({"template": "UserGraph"}, BINDINGS), ({"drawing": {"inset": [1, 2, 3, 4]}}, BINDINGS),
    ({"curve_styles": [{}, {"line_style": 3}, {}]}, BINDINGS),
    ({}, [BINDINGS[0], BINDINGS[1] | {"yerr": 4}]),
    ({}, [BINDINGS[0], BINDINGS[1] | {"kind": "scatter"}]),
])
def test_no_false_grouping_or_lost_targeted_styling(kwargs, rows):
    assert line_group_spec(kwargs | {"group_curves": "auto"}, rows, COLORS) is None
    with pytest.raises(ValueError, match="grouping requires"):
        line_group_spec(kwargs | {"group_curves": "require"}, rows, COLORS)


class Layer:
    def __init__(self, names):
        self.plots = [SimpleNamespace(name=n, group=0, colorinc=0) for n in names]
        self.calls = []

    def activate(self):
        pass

    def plot_list(self):
        return list(self.plots)

    def group(self, group, begin, end):
        self.calls.append((group, begin, end))
        for i in range(begin, end + 1):
            self.plots[i].group = 1 if i == begin else 2


class Graph(list):
    def activate(self):
        pass


def test_group_readback_refuses_changed_membership_palette_binding_or_increment():
    spec = line_group_spec({"group_curves": "require"}, BINDINGS, COLORS)
    layer = Layer(spec["datasets"])
    g = Graph([layer])
    op = Mock()
    op.get_lt_str.side_effect = lambda name: "prior_" + name
    op.lt_float.side_effect = lambda request: 0 if request.startswith("run.") else 1
    native_line_group(op, g, spec)
    assert layer.calls == [(True, 0, 2)]
    assert [p.group for p in layer.plots] == [1, 2, 2]
    assert all(not hasattr(p, "color") for p in layer.plots)
    encoded = ",".join(str(int.from_bytes(bytes.fromhex(s[1:]), "little")) for s in COLORS)
    op.set_lt_str.assert_any_call("spiLineGroupRGB", encoded)
    for var in ("spiLineGroupSource", "spiLineGroupRGB"):
        op.set_lt_str.assert_any_call(var, "prior_" + var)
    writes = 'spi_line_group_palette(3,"%(spiLineGroupRGB$)",1)'
    reads = 'spi_line_group_palette(3,"%(spiLineGroupRGB$)",0)'
    assert [c.args[0] for c in op.lt_float.call_args_list][-2:] == [writes, reads]
    with pytest.raises(ValueError, match="overwrite"):
        native_line_group(op, g, spec)
    op.reset_mock()
    verify_axes(g, {"native_line_group": spec}, op=op)
    assert not any(c.args[0] == writes for c in op.lt_float.call_args_list)
    assert layer.calls == [(True, 0, 2)]
    layer.plots[-1].group = 0
    with pytest.raises(ValueError, match="not a single"):
        native_line_group(op, g, spec, verify=True)
    layer.plots[-1].group = 2
    layer.plots[0].colorinc = 0
    with pytest.raises(ValueError, match="increment"):
        native_line_group(op, g, spec, verify=True)
    layer.plots[0].colorinc = 1
    op.lt_float.side_effect = lambda request: 0
    with pytest.raises(ValueError, match="not stored"):
        native_line_group(op, g, spec, verify=True)
    assert op.set_lt_str.call_args.args == ("spiLineGroupRGB", "prior_spiLineGroupRGB")
    layer.plots.reverse()
    with pytest.raises(ValueError, match="bindings"):
        native_line_group(op, g, spec, verify=True)


def test_create_routes_group_to_the_group_not_individual_rgb(tmp_path):
    from origin_native import create
    from unittest.mock import patch

    path = tmp_path / "s.csv"
    path.write_text("eV,foil,sample,control\n1,2,3,4\n2,7,9,12\n")
    op = Mock()
    sheet = op.new_sheet.return_value
    g = Graph([Mock()])
    op.new_graph.return_value = g
    calls = []
    def add(sheet, y, x, *, type, colyerr):
        calls.append((y, x, type, colyerr))
        return SimpleNamespace()
    g[0].add_plot.side_effect = add
    item = {"axes": ["E (eV)", "Absorbance"], "kind": "line", "legend": "hide",
            "group_curves": "require"}
    with (patch("origin_native.style_graph") as style, patch("origin_layers.fresh_axes"),
          patch("origin_series.native_line_group") as make):
        create(op, path, item, {"colors": COLORS}, {})
    assert calls == [(i, 0, "l", -1) for i in (1, 2, 3)]
    assert sheet.from_list.call_count == 4
    assert "colors" not in style.call_args.args[-1]
    make.assert_called_once_with(op, g, line_group_spec({"group_curves": "require"}, BINDINGS, COLORS))
    assert item["native_line_group"]["colors"] == [s.upper() for s in COLORS]


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN") != "1",
                    reason="explicit private Windows OriginPro host acceptance only")
def test_real_opju_reopen_and_replace_group_palette_in_one_action(tmp_path):
    from origin_native import reopen, verify_table
    from origin_session import origin_session

    csv, output = tmp_path / "data.csv", tmp_path / "three-lines.opju"
    csv.write_text("x,Ag,Cu,foil\n1,3,4,6\n2,5,7,8\n3,1,9,2\n")
    item = {"id": "overlay", "kind": "line", "axes": ["E (a.u.)", "signal"],
            "legend": "preserve", "group_curves": "require"}
    def render_color_counts(graph, path, colors):
        # Native raster evidence: count actual coloured stroke interiors, not
        # merely the pointer/name of the group palette. No legend swatches.
        from PIL import Image
        graph.save_fig(str(path), width=1000)
        with Image.open(path) as img:
            pixels = np.asarray(img.convert("RGB"), dtype=np.int16)
        return [int(np.all(np.abs(pixels - list(bytes.fromhex(c[1:]))) <= 6, axis=2).sum())
                for c in colors]

    item["legend"] = "hide"
    before_colors = ["#1254AC", "#FF6E20", "#A411AB"]
    after_colors = ["#170044", "#31A08B", "#008CA6"]
    six = before_colors + after_colors
    with origin_session() as op:
        graph, _ = prepare(op, item, csv, output, {"colors": before_colors, "line_pt": 3}, {},
                           native_only=True)
        before_pixels = render_color_counts(graph, tmp_path / "before.png", six)
        assert all(n >= 40 for n in before_pixels[:3])
        name = graph.name
        baseline = item["native_line_group"]
        verify_axes(graph, item, op=op)
        # Simulate exactly one user action in Plot Details > Group: change the
        # master's increment list, not 3 color assignments.
        graph[0].plot_list()[0].colormap = "Candy"
        second = tmp_path / "recolored.opju"
        assert op.save(str(second))
        reopened = reopen(op, second, name)
        assert [p.group for p in reopened[0].plot_list()] == [1, 2, 2]
        assert reopened[0].plot_list()[0].colorinc == 1
        assert reopened[0].plot_list()[0].colormap.casefold() == "candy"
        with pytest.raises(ValueError, match="group palette"):
            native_line_group(op, reopened, baseline, verify=True)
        np.testing.assert_array_equal(verify_table(op, csv, item, return_values=True),
                                      [[1, 3, 4, 6], [2, 5, 7, 8], [3, 1, 9, 2]])
        # The original is untouched.
        native_line_group(op, reopen(op, output, name), baseline, verify=True)

    from origin_projects import edit
    third = tmp_path / "edited-by-workflow.opju"
    revised = baseline | {"colors": after_colors}
    edit(output, {"graph": name, "layer": 0, "group_palette": revised}, third)
    with origin_session() as op:
        after = reopen(op, third, name)
        native_line_group(op, after, revised, verify=True)
        after_pixels = render_color_counts(after, tmp_path / "after.png", six)
        assert all(n <= max(10, m * .1) for n, m in zip(after_pixels[:3], before_pixels[:3]))
        assert all(n >= max(40, m * 5) for n, m in zip(after_pixels[3:], before_pixels[3:]))
        native_line_group(op, reopen(op, output, name), baseline, verify=True)


def test_existing_group_one_palette_write_keeps_topology_and_never_sets_members_color():
    from origin_changes import by_layer, split
    from origin_projects import patch_graph

    spec = line_group_spec({"group_curves": "require"}, BINDINGS, COLORS)
    layer = Layer(spec["datasets"])
    layer.group(True, 0, 2)
    layer.plots[0].colorinc = 1
    prior = layer.calls.copy()
    layer.get_int = lambda prop: 200 if prop.endswith(".pid") else 0
    layer.label = lambda name: None
    graph = Graph([layer])
    op = Mock()
    op.lt_float.side_effect = lambda q: 0 if q.startswith("run.") else 1
    config = by_layer(split({"group_palette": spec}, embedded=True))[0]
    patch_graph(graph, config, False, op)
    patch_graph(graph, config, True, op)
    assert layer.calls == prior
    writes = [c.args[0] for c in op.lt_float.call_args_list if c.args[0].endswith(",1)")]
    assert len(writes) == 1 and writes[0].startswith("spi_line_group_palette")
    assert all(not hasattr(p, "color") for p in layer.plots)
    layer.plots[-1].group = 0
    with pytest.raises(ValueError, match="not a single"):
        patch_graph(graph, config, False, op)
    layer.get_int = lambda prop: 201 if prop.endswith(".pid") else 0
    with pytest.raises(ValueError, match="ordinary native line"):
        patch_graph(graph, config, False, op)


@pytest.mark.parametrize("invalid", [
    {"colors": ["#123456"]}, {"colors": ["#123456", "bad", "#123456"]},
    {"datasets": ["", "x", "y"]},
])
def test_reject_invalid_palette_edits(invalid):
    from origin_changes import by_layer, split
    spec = line_group_spec({"group_curves": "require"}, BINDINGS, COLORS)
    with pytest.raises(ValueError, match="group_palette needs"):
        by_layer(split({"group_palette": spec | invalid}, embedded=True))
    with pytest.raises(ValueError, match="alone"):
        by_layer(split({"group_palette": spec, "plots": [
            {"index": 0, "dataset": spec["datasets"][0], "line_pt": 2}]}))


def test_chinese_palette_request_is_source_bound_and_does_not_consume_unrelated_edits(tmp_path):
    from origin_series import bind_unique_group_palette
    from route_support import ordered_origin_group_palette
    from scientific_ppt import run_request
    from task_router import route
    from unittest.mock import patch

    query = "把 Origin 这组曲线的配色依次换成 #1254ac、#ff6e20、#212121"
    expected = [c.upper() for c in COLORS]
    assert ordered_origin_group_palette(query) == expected
    assert "ordered_group_palette" in route(query)["matched_triggers"]
    assert ordered_origin_group_palette(query + "，并把线宽改成 2 pt") is None
    assert ordered_origin_group_palette("不要" + query) is None
    assert ordered_origin_group_palette(query.replace("#1254ac", "#1254acff")) is None
    source = tmp_path / "original.opju"
    source.write_bytes(b"test-sentinel-not-a-real-origin-project")
    dest = tmp_path / "updated.opju"
    names = ["PanelData_B", "PanelData_C", "PanelData_D"]
    graphs = [{"graph": "Graph1", "layers": [{"layer": 0, "parent_layer": None,
                "plots": names, "groups": [names]}]}]
    captured = []
    def fake_edit(path, config, target):
        captured.append(config)
        target.write_bytes(b"connector-test-only")
        return {"contract": True}
    with (patch("origin_figures.inventory", return_value=graphs) as inspect,
          patch("origin_projects.edit", side_effect=fake_edit)):
        blocked = run_request(query, sources=[source], destination=dest)
        assert blocked["status"] == "needs_input" and not dest.exists() and not inspect.called
        result = run_request(query, sources=[source], destination=dest, allow_host=True)
    assert dest.exists() and result["status"] != "failed"
    assert captured[0]["group_palette"] == {"datasets": names, "colors": expected}
    from hashlib import sha256
    assert captured[0]["source_sha256"] == sha256(source.read_bytes()).hexdigest()
    for ambiguous in [graphs*2, [], [{"graph": "Graph1", "layers": [
            graphs[0]["layers"][0] | {"groups": [names[1:]]}]}]]:
        with pytest.raises(ValueError, match="Cannot identify"):
            bind_unique_group_palette(ambiguous, expected)


def test_unrequested_grouping_preserves_existing_per_curve_output_even_if_colors_present(tmp_path):
    from origin_native import create
    from unittest.mock import patch
    source = tmp_path / "traces.csv"
    source.write_text("E,A,B\n1,2,3\n2,4,5\n")
    assert line_group_spec({}, BINDINGS, COLORS) is None
    assert line_group_spec({"group_curves": "auto"}, BINDINGS, COLORS)
    op = Mock()
    op.new_graph.return_value = Graph([Mock()])
    with (patch("origin_native.style_graph") as style, patch("origin_layers.fresh_axes"),
          patch("origin_series.native_line_group") as native_group):
        create(op, source, {"axes": ["E", "Y"]}, {"colors": COLORS}, {})
    style.assert_called_once()
    assert style.call_args.args[-1]["colors"] == COLORS
    native_group.assert_not_called()


def test_raw_group_flag_is_reachable_from_source_and_text_without_json(tmp_path):
    from scientific_ppt import run_request
    from task_router import route
    from unittest.mock import patch
    from contextlib import contextmanager

    query = "用 Origin 在同一图框绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为‘归一化吸收’，组内批量换色"
    source = tmp_path / "xanes.csv"
    source.write_text("Energy (eV),Ag foil,Sample\n2,3,5\n1,9,4\n")
    out = tmp_path / "grouped.opju"
    expect = {"kind": "line", "group_curves": "require", "axes": ["Energy (eV)", "归一化吸收"]}
    assert "native_grouped_raw_lines" in route(query)["matched_triggers"]
    captured = []
    @contextmanager
    def host():
        yield Mock()

    def prepare(op, panel, src, dst, *args, **kwargs):
        assert src == source and all(panel[k] == v for k, v in expect.items())
        captured.append(panel)
        dst.write_bytes(b"test-host-stub")

    def stub_validation(path, **kw):
        return {"sha256": "test-only"}

    with (patch("origin_session.origin_session", host), patch("origin_native.prepare", side_effect=prepare),
          patch("delivery_check.require", stub_validation)):
        state = run_request(query, sources=[source], destination=out)
        assert state["status"] == "needs_input" and not out.exists() and not captured
        done = run_request(query, sources=[source], destination=out, allow_host=True)
        assert done["status"] != "failed" and out.read_bytes() == b"test-host-stub"
    assert len(captured) == 1
    assert "native_grouped_raw_lines" not in route("用 Origin 画普通曲线，不要原生分组").get("matched_triggers", [])
    lens = route("用 Origin 生成 XANES 取样圈与放大窗，保留原生联动，让取样圈拖动更新曲线")
    assert lens["route"] == "origin_lens" and "native_grouped_raw_lines" not in lens["matched_triggers"]


def test_requested_group_that_cannot_be_identified_never_degrades_to_fake_group(tmp_path):
    from route_support import grouped_raw_request
    from scientific_ppt import run_request
    from unittest.mock import patch
    source = tmp_path / "s.csv"
    source.write_text("eV,sample\n1,2\n2,3\n")
    plain = "用 Origin 在同一图框绘制原生分组折线，第一列为X，其余列为Y，纵轴为‘吸光度’"
    assert "至少两列" in grouped_raw_request(plain, source)["missing"]
    source.write_text("eV,foil,sample\n1,2,3\n2,9,8\n")
    for extra, text in [("未绑定", plain + "，再归一化数据"),
                        ("共同纵轴", plain[:plain.rindex("，")]),
                        ("第一列", "用 Origin 在同一图框绘制原生分组折线，纵轴为‘吸光度’")]:
        out = tmp_path / "no.opju"
        with patch("origin_figures.build") as host:
            state = run_request(text, sources=[source], destination=out, allow_host=True)
            assert state["status"] == "needs_input" and not out.exists()
            host.assert_not_called()
            assert extra in str(state["action_registry"]["missing_parameters"])
