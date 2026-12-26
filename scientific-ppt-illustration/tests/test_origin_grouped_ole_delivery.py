# SPDX-License-Identifier: MIT
"""A source-bound grouped OLE handoff. Recording adapters below are NOT native hosts."""
import hashlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

PKG = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PKG / "scripts"))
from origin_figures import _check_embedded_line_group, extract_panel, scan
from origin_native import table
from route_support import grouped_raw_request
from scientific_ppt import plan_request, run_request
from workflow_actions import _origin_build

SOURCE = PKG.parent / "docs/gallery/xas-study/xanes.csv"
DECK = PKG.parent / "docs/gallery/output/xas/figure.pptx"
QUERY = ("用 Origin 在同一图框绘制原生分组折线，第一列为 X，其余列为 Y，纵轴为‘归一化吸收’，"
         "组内批量换色，并作为可编辑 Origin 对象嵌入新建 PPT，保留原始数据和图例")
NATURAL = "在 Origin 画一组曲线，插到 PPT，可打开后按组批量调色，保留原始数据和图例"
Y = ["Reduced", "Ox. scan 1", "Ox. scan 10"]
GROUP = ["PanelData_B", "PanelData_C", "PanelData_D"]
COLORS = ["#1254AC", "#FF6E20", "#A411AB"]
NUMBERS = "a04103f3f9f739257ce16e0736a15b58b5c72030c2db67ce99c78a12e2dfa9cb"
LINKS = [rf"\l({i}) %({i})" for i in (1, 2, 3)]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_real_public_xanes_is_bound_to_source_order_without_scientific_transformation(tmp_path):
    headers, values = table(SOURCE, {})
    assert headers[1:] == Y and values.shape == (270, 4)
    np.testing.assert_array_equal(values[values[:, 0] == 8982.9191, 1:],
                                  [[1.254117, 0.54860763, 0.30584251]])
    p = plan_request(QUERY, sources=[SOURCE])
    b = p["source_binding"]
    assert p["route"]["route"] == "scientific_data_plot"
    assert b["mode"] == "origin_grouped_raw" and b["source_sha256"] == sha(SOURCE)
    assert b["table"] == {"columns": headers, "numbers_sha256": NUMBERS, "rows": 270}
    assert b["parameters"]["series_in_source_order"] == Y
    assert b["parameters"]["delivery"] == "embedded_origin_bundle"
    assert b["missing_inputs"] == ["allow_host"] and "clipboard" in b["delivery_boundary"]
    dest = tmp_path / "grouped"
    with patch("origin_figures.build") as native:
        r = run_request(QUERY, sources=[SOURCE], destination=dest)
        assert r["status"] == "needs_input" and not dest.exists()
        native.assert_not_called()


@pytest.mark.parametrize("request_text,why", [
    (NATURAL, "纵轴"),
    (QUERY + "，另外平滑并归一化", "未绑定"),
    (QUERY.replace("新建 PPT", "已有 PPT"), "未绑定"),
    (QUERY.replace("第一列为 X，其余列为 Y，", ""), "第一列"),
])
def test_never_invents_roles_transforms_or_an_existing_slide(request_text, why, tmp_path):
    dest = tmp_path / "new"
    with patch("origin_figures.build") as native:
        state = run_request(request_text, sources=[SOURCE], destination=dest, allow_host=True)
        assert state["status"] == "needs_input"
        assert why in str(state["action_registry"]["missing_parameters"])
        assert not dest.exists()
        native.assert_not_called()


@pytest.mark.parametrize("suffix", [".opju", ".pptx"])
def test_explicit_embedding_does_not_downgrade_to_a_single_file(suffix, tmp_path):
    dest = tmp_path / ("not-a-bundle" + suffix)
    with patch("origin_figures.build") as native:
        r = run_request(QUERY, sources=[SOURCE], destination=dest, allow_host=True)
        assert r["status"] == "needs_input" and not dest.exists()
        assert "directory" in str(r["action_registry"]["missing_parameters"])
        native.assert_not_called()


def test_explicit_new_ppt_will_not_guess_which_input_to_edit(tmp_path):
    with patch("origin_figures.build") as native:
        r = run_request(QUERY, sources=[SOURCE, DECK], destination=tmp_path/"new", allow_host=True)
        assert r["status"] == "needs_input"
        native.assert_not_called()


def bound():
    return {"source_sha256": sha(SOURCE), "table": grouped_raw_request(QUERY, SOURCE)["table"]}


def panel():
    return {"kind": "line", "group_curves": "require", "check": {"numbers_sha256": NUMBERS},
            "native_line_group": {"colors": list(COLORS), "datasets": list(GROUP)},
            "xy_plots": [{"index": i} for i in range(3)]}


@pytest.mark.parametrize("change", ["none", "labels", "no-sheet", "not-visible", "static",
                                    "order", "missing-entry", "series", "numeric-hash"])
def test_embedded_graph_validation_recording_adapter(change):
    source = bound()
    op, graph, spec = MagicMock(), MagicMock(), panel()
    label = graph[0].label.return_value
    label.text = "\n".join(LINKS)
    op.lt_float.return_value = 1
    sheet = op.find_sheet.return_value
    sheet.get_labels.return_value = source["table"]["columns"]
    if change == "labels":
        sheet.get_labels.return_value = ["E", *reversed(Y)]
    elif change == "no-sheet":
        op.find_sheet.return_value = None
    elif change == "not-visible":
        op.lt_float.return_value = 0
    elif change == "static":
        label.text = "\n".join(Y)
    elif change == "order":
        label.text = "\n".join(reversed(LINKS))
    elif change == "missing-entry":
        label.text = "\n".join(LINKS[:-1])
    elif change == "series":
        spec["native_line_group"]["datasets"].reverse()
    elif change == "numeric-hash":
        spec["check"]["numbers_sha256"] = "wrong"
    if change != "none":
        with pytest.raises(ValueError):
            _check_embedded_line_group(op, graph, spec, source)
    else:
        assert _check_embedded_line_group(op, graph, spec, source) == {
            "datasets": GROUP, "colors": COLORS, "source_series": Y,
            "legend_entries": LINKS, "worksheet": "[PanelData]1"}
    op.new_sheet.assert_not_called()  # don't fabricate an original worksheet


@pytest.mark.parametrize("result", ["complete", "partial", "no-group", "changed-order"])
def test_only_publish_after_staged_native_receipt_recording_adapter(tmp_path, result):
    spec = grouped_raw_request(QUERY, SOURCE)
    dest = tmp_path / "new-bundle"
    source = bound()
    def build(src, stage, *, group_panel, preserve_group_sheet):
        assert src == SOURCE and group_panel == spec["panel"] and preserve_group_sheet is True
        stage.mkdir()
        (stage/"figures.pptx").write_bytes(b"test-double-not-a-real-deck")
        (stage/"index.json").write_text('{"source_base":"unit-test"}')
    def recover(stage, output, *, required_group):
        assert not dest.exists() and (stage/"figures.pptx").exists() and required_group == source
        seen = {"equal": True, "compared": 1000 if result == "partial" else 1080,
                "group": {"source_series": Y if result == "complete" else list(reversed(Y))}}
        if result == "no-group":
            seen.pop("group")
        output.mkdir()
        (output/"verification.json").write_text(json.dumps({"1/panel1": seen}))
    with patch("origin_figures.build", build), patch("origin_figures.recover", recover):
        if result == "complete":
            deck = _origin_build(SOURCE, dest, group_panel=spec["panel"], required_group=source)
            assert deck.parent == dest and json.loads((dest/"index.json").read_text())["embedded_group_check"]["compared"] == 1080
        else:
            with pytest.raises(ValueError, match="readback"):
                _origin_build(SOURCE, dest, group_panel=spec["panel"], required_group=source)
            assert not dest.exists()


@pytest.mark.parametrize("initial,body_fails", [(0, False), (0, True), (1, False)])
def test_private_worksheet_copy_policy_scoped_to_ole_and_restored(initial, body_fails):
    from origin_figures import _copy_group_worksheet
    state = [initial]
    op = MagicMock()
    op.lt_float.side_effect = lambda k: state[0] if k == "@SOW" else pytest.fail(k)
    def assign(command):
        assert command in ("@SOW=1;", "@SOW=0;")
        state[0] = int(command[-2])
    op.lt_exec.side_effect = assign
    def publish():
        with _copy_group_worksheet(op):
            assert state[0] == 1
            if body_fails:
                raise ValueError("paste failed")
    if body_fails:
        with pytest.raises(ValueError, match="paste failed"):
            publish()
    else:
        publish()
    assert state == [initial]
    assert [c.args[0] for c in op.lt_exec.call_args_list] == (["@SOW=1;", "@SOW=0;"] if initial == 0 else [])


def test_unavailable_native_full_worksheet_copy_never_publishes():
    from origin_figures import _copy_group_worksheet
    op = MagicMock()
    op.lt_float.return_value = 0  # host ignored setter
    with pytest.raises(RuntimeError, match="did not enable"):
        with _copy_group_worksheet(op):
            pytest.fail("Cannot publish incomplete workbook")


def test_real_archived_ppt_ole_extract_is_not_a_new_native_activation(tmp_path):
    before = sha(DECK)
    rows = scan(DECK)
    assert set(rows) == {"1/xanes", "1/edge", "1/exafs", "1/wavelet"}
    fingerprint = "c1db51a93fc3b096c5f4b37cddc6c1fbd3ba34ccb5d0e796386156fd025b912b"
    assert rows["1/xanes"]["progId"] == "Origin95.Graph" and rows["1/xanes"]["contents_sha256"] == fingerprint
    dst = tmp_path/"xanes.opju"
    result = extract_panel(DECK, "1/xanes", fingerprint, dst)
    assert sha(dst) == fingerprint and dst.read_bytes().startswith(b"CPYUA")
    assert not result["data_verified"] and sha(DECK) == before


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN") != "1"
                    or os.environ.get("SPI_TEST_PRIVATE_POWERPOINT") != "1",
                    reason="requires opt-in private Windows OriginPro + PowerPoint OLE/clipboard")
def test_real_host_grouped_project_reopened_from_the_new_deck(tmp_path):
    folder = tmp_path/"grouped"
    p = run_request(QUERY, sources=[SOURCE], destination=folder, allow_host=True)
    assert p["status"] == "succeeded"
    index = json.loads((folder/"index.json").read_text(encoding="utf-8-sig"))
    actual = index["embedded_group_check"]
    assert actual["equal"] and actual["compared"] == 1080
    assert actual["group"]["datasets"] == GROUP and actual["group"]["source_series"] == Y
    assert actual["group"]["legend_entries"] == LINKS
    assert scan(folder/"figures.pptx")["1/panel1"]["contents_sha256"] == actual["contents_sha256"]
    assert index["activation"] == index["edit_writeback"] == "not tested"

XPS = ("核查XPS C 1s，第一列为结合能（eV），MS 为实测计数，SC 为来源拟合包络，"
       "来源基准 285.0 eV，报告实测最高点，用 Origin 原生分组叠绘，不重新分峰。")
DATA = "Binding Energy (eV),MS,SC\n286,3,51\n285,5,4\n284,5,3\n"


def test_xps_explicit_roles_and_tied_observed_maxima(tmp_path):
    path = tmp_path / "xps.csv"
    path.write_text(DATA)
    query = XPS.replace("报告实测最高点，用 Origin 原生分组叠绘", "用Origin原生分组叠绘；报告实测峰顶")
    plan = plan_request(query, sources=[path])["source_binding"]
    assert plan["mode"] == "origin_grouped_raw"
    assert plan["parameters"]["xps"]["source_reference_eV"] == 285
    group = grouped_raw_request(query, path)
    assert group["panel"]["reverse_x"] and group["xps"]["max_counts"] == 5
    assert group["xps"]["maxima_eV"] == [285, 284] and group["xps"]["edge_maximum"]
    with patch("workflow_actions._origin_build") as native:
        for host, suffix in [(False, ".opju"), (True, ".pptx")]:
            result = run_request(query, sources=[path], destination=tmp_path / ("out" + suffix), allow_host=host)
            assert result["status"] == "needs_input"
        native.assert_not_called()


@pytest.mark.parametrize("data,query", [
    (DATA.replace("Binding", "Kinetic"), XPS), (DATA.replace("eV", "keV"), XPS),
    (DATA.replace("MS,SC", "SC,MS"), XPS), (DATA.replace("284,", "285,"), XPS),
    (DATA.replace("3,51", "-1,51"), XPS), (DATA.replace("3,51", "3,nan"), XPS),
    (DATA, XPS.replace("来源基准 285.0 eV，", "")), (DATA, XPS + "同时替换 Word 插图"),
    (DATA, XPS + "来源基准 284 eV"), (DATA, XPS.replace("不重新分峰", "重新分峰")),
])
def test_xps_rejects_unbound_science(tmp_path, data, query):
    path = tmp_path / "xps.csv"
    path.write_text(data)
    assert "missing" in grouped_raw_request(query, path)


def test_xps_large_plateau_retains_tie_warning_in_brief(tmp_path):
    from scientific_ppt import _brief_result
    path = tmp_path / "flat.csv"
    path.write_text("BE (eV),MS,SC\n" + "".join(f"{n},1,2\n" for n in range(500)))

    def record(src, dest, *, group_panel):
        assert group_panel["reverse_x"] and src == path
        dest.write_bytes(b"test adapter")
        return dest

    with patch("workflow_actions._origin_build", side_effect=record):
        state = run_request(XPS, sources=[path], destination=tmp_path / "test.opju", allow_host=True)
    assert state["status"] == "succeeded"
    report = _brief_result(state)["result"]["metadata"]["report"]
    assert report["xps"]["maximum_count"] == 500 and report["xps"]["edge_maximum"]
    assert report["xps"]["maxima_examples_eV"] == list(range(5))
    assert len(state["artifacts"]["result_1"]["metadata"]["report"]["xps"]["maxima_eV"]) == 500
