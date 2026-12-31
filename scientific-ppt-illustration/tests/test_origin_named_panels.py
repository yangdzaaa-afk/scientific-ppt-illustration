"""Portable entry checks. Simulated host calls do not count as a Windows acceptance run."""

from contextlib import nullcontext
from pathlib import Path
import json
import sys
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
from zipfile import ZipFile

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from test_saved_origin_pair import setup, alter, SRC
from scientific_ppt import run_request, plan_request
from origin_package import scan, contents
import origin_named_panels as named

Q = "从同一份 OPJU 里取 LSV 和 Nyquist，替换 Figure 3 的 b、c，其他不动，另存一份可编辑的 PPT。"


def inputs(tmp):
    deck, _ = setup(tmp)
    alter(
        deck,
        lambda x: x.replace(b'name="xanes"', b'name="Figure 3b"').replace(
            b'name="edge"', b'name="Figure 3c"'
        ),
    )
    project = tmp / "source.opju"
    with ZipFile(deck) as z:
        project.write_bytes(contents(z.read(scan(deck)["1/Figure 3b"]["ole"])))
    return deck, project


def test_preflight_and_only_missing_slot(tmp_path):
    deck, project = inputs(tmp_path)
    plan = plan_request(Q, sources=[deck, project])
    assert plan["route"]["route"] == "origin_named_panels"
    assert plan["source_binding"]["origin_bound"]["panels"]["b"]["graph"] == "LSV"
    out = tmp_path / "new.pptx"
    assert (
        run_request(Q, sources=[project, deck], destination=out)["status"]
        == "needs_input"
    )
    alter(deck, lambda x: x.replace(b"Figure 3c", b"Figure 4c"))
    plan = plan_request(Q, sources=[deck, project])
    issue = plan["source_binding"]["source_role_issue"]
    assert "3c" in issue and "3b" not in issue
    assert not out.exists()


@pytest.mark.parametrize(
    "q",
    [
        Q.replace(" 和 Nyquist", ""),
        Q.replace("b、c", "b、b"),
        Q + "删掉第一页",
        Q.replace("其他不动", "同时改色"),
    ],
)
def test_no_partial_edit(q):
    with pytest.raises(ValueError):
        named.parse(q)


def test_real_package_swapped_with_mocked_hosts(tmp_path, monkeypatch):
    import origin_package

    deck, project = inputs(tmp_path)
    old = scan(deck)
    op = MagicMock()
    op.graph_list.return_value = [
        NS(name="other"),
        NS(name="N", lname="Nyquist"),
        NS(name="LSV"),
    ]
    monkeypatch.setattr("origin_session.origin_session", lambda: nullcontext(op))

    def reopen(op, path, name):
        if name is None and path.name.startswith("readback"):
            assert path.read_bytes() != b""
            name = "LSV" if path.name == "readback-1.opju" else "N"
        return NS(name=name)

    monkeypatch.setattr("origin_native.reopen", reopen)
    monkeypatch.setattr(named, "_fonts", lambda *a: ([100, 60], {"x": 9}, 1))
    monkeypatch.setattr(
        named, "_snapshot", lambda op, g: ({}, {"Book_B": ([1, 2], [3, 4])})
    )
    monkeypatch.setattr(named, "_verify_sheet", lambda *a: None)

    def donor(op, root, sheets):
        assert [s["panels"][0]["graph"] for s in sheets] == ["LSV", "N"]
        (root / "figures.pptx").write_bytes(SRC.read_bytes())

    monkeypatch.setattr("origin_figures.publish", donor)
    splice = origin_package.replace

    def gallery(base, source, pairs, candidate):
        assert pairs == {"1/Figure 3b": "1/b", "1/Figure 3c": "2/c"}
        return splice(
            base, source, {"1/Figure 3b": "1/edge", "1/Figure 3c": "1/xanes"}, candidate
        )

    monkeypatch.setattr(origin_package, "replace", gallery)
    out = tmp_path / "new.pptx"
    result = run_request(Q, sources=[deck, project], destination=out, allow_host=True)
    assert result["status"] == "succeeded", [n.get("error") for n in result["nodes"]]
    now = scan(out)
    for key, other in (("1/Figure 3b", "1/Figure 3c"), ("1/Figure 3c", "1/Figure 3b")):
        assert now[key]["contents_sha256"] == old[other]["contents_sha256"]
        assert now[key]["box_mm"] == old[key]["box_mm"]
    assert now["1/exafs"] == old["1/exafs"] and now["1/wavelet"] == old["1/wavelet"]
    with ZipFile(deck) as a, ZipFile(out) as b:
        assert a.read("ppt/slides/slide1.xml") == b.read("ppt/slides/slide1.xml")


def test_font_adjustment_and_readback(tmp_path, monkeypatch):
    op, graph = MagicMock(), MagicMock()
    readings = iter(
        [
            ([100, 60], {"x": 7, "Legend": 7}, 0.5),
            ([100, 60], {"x": 9, "Legend": 8}, 0.5),
        ]
    )
    monkeypatch.setattr(named, "_fonts", lambda *a: next(readings))
    monkeypatch.setattr("origin_native.reopen", lambda *a: graph)
    named._prepare(
        op, graph, [0, 0, 50, 30], {"x": 9, "Legend": 8}, tmp_path / "test.opju", "b"
    )
    op.lt_exec.assert_called_with("layer.x.label.pt=18.0;")
    graph[0].label("Legend").set_float.assert_called_with("fsize", 16)
    with pytest.raises(ValueError):
        named._check_fonts({"x": 9}, {"x": 8}, "b")


def test_only_selected_xy_and_error_columns(tmp_path, monkeypatch):
    sheet = MagicMock()
    sheet.cols = 4
    sheet.obj = [NS(Name=k) for k in "ABCD"]
    values = [[1, 2], [3, 4], [0.1, 0.2], [np.nan, None]]
    sheet.to_list = lambda i: values[i]
    monkeypatch.setattr("origin_projects.column_formulas", lambda s: [])
    book = MagicMock()
    book.name = "Book"
    book.__len__.return_value = 1
    book.__getitem__.return_value = sheet
    op = NS(
        pages=lambda kind: [book] if kind == "w" else [],
        graph_list=lambda kind: ["LSV"],
    )
    plots = {"Book_B": (values[0], values[1]), "Book_C": (values[0], values[2])}
    state = {"curves": [dict(x="Book_A", dataset="Book_B", error="Book_C")]}
    named._verify_sheet(op, plots, state)
    values[3] = [3, 4]
    with pytest.raises(ValueError, match="Book_D"):
        named._verify_sheet(op, plots, state)


def test_layout_authorization(tmp_path):
    p = tmp_path / "draw.opju"
    p.write_bytes(b"placeholder")
    layout = tmp_path / "plan.json"
    layout.write_text(
        json.dumps(
            dict(
                page_mm=[150, 90],
                panels=[dict(graph=k, source=p.name) for k in ["LSV", "Nyquist"]],
            )
        )
    )
    q = "按布局方案生成 Origin LayoutPage"
    result = run_request(q, sources=[p, layout], destination=tmp_path / "new.opju")
    assert (
        result["metadata"]["route"] == "origin_layout_page"
        and result["status"] == "needs_input"
    )


def test_author_and_errors_through_entry(tmp_path):
    from openpyxl import Workbook

    files = []
    for name in ["one", "two"]:
        p = tmp_path / (name + ".json")
        p.write_text(
            json.dumps(
                dict(
                    format="origin-style-1",
                    graph=name,
                    profile=dict(font="Arial", line_pt=2),
                    observed={"plots": []},
                )
            )
        )
        files.append(p)
    out = tmp_path / "author.json"
    state = run_request(
        "按这两份参考图提取一下 Origin 样式", sources=files, destination=out
    )
    assert (
        state["metadata"]["route"] == "origin_author_style"
        and state["status"] == "succeeded"
    ), [n.get("error") for n in state["nodes"]]
    metadata = state["artifacts"]["result_1"]["metadata"]
    assert metadata["host_started"] is False
    assert metadata["completion_claim"] == "style_json_only_not_applied"
    assert json.loads(out.read_text())["profile"]["font"] == "Arial"
    book = Workbook()
    for row in [
        ["Time (s)", "A mean (V)", "A SD (V)"],
        [0, 1, 0.1],
        [1, 2, 0.2],
        [2, 3, 0.3],
    ]:
        book.active.append(row)
    source = tmp_path / "table.xlsx"
    book.save(source)
    state = run_request("帮我看看这个表的标准差配对对不对", sources=[source])
    assert (
        state["metadata"]["route"] == "origin_error_preview"
        and state["status"] == "succeeded"
    ), [n.get("error") for n in state["nodes"]]
    assert state["artifacts"]["result_1"]["metadata"]["report"]["error_pairing"]


def test_source_only_checks_all_names_before_opening_embedded_panels(monkeypatch):
    op = MagicMock()
    op.graph_list.return_value = [NS(name="Graph7", lname="Nyquist"), NS(name="LSV")]
    probe = MagicMock(side_effect=lambda op, graph: (graph.name, {}))
    monkeypatch.setattr(named, "_snapshot", probe)
    with pytest.raises(ValueError, match="absent"):
        named.source_bindings(op, {"b": "LSV", "c": "absent"})
    probe.assert_not_called()
    names, states = named.source_bindings(op, {"b": "LSV", "c": "Nyquist"})
    assert names == {"b": "LSV", "c": "Graph7"}
    assert [states[k][0] for k in ("b", "c")] == ["LSV", "Graph7"]
    op.open.assert_not_called()


@pytest.fixture
def clipboard(monkeypatch):
    cb = MagicMock(CF_UNICODETEXT=13, CF_DIB=8, error=OSError)
    cb.formats = [13, 1, 7, 16, 49158, 49160]
    labels = {
        49158: "HTML Format",
        49159: "Rich Text Format",
        49160: "Chromium custom",
        49161: "PNG",
        49162: "private format label",
    }
    cb.GetClipboardFormatName.side_effect = labels.__getitem__
    cb.RegisterClipboardFormat.side_effect = {
        v: k for k, v in labels.items()
    }.__getitem__
    cb.EnumClipboardFormats.side_effect = lambda n: (cb.formats + [0])[
        cb.formats.index(n) + 1 if n else 0
    ]
    cb.IsClipboardFormatAvailable.side_effect = lambda n: n in cb.formats
    cb.GetClipboardData.side_effect = lambda n: "private" if n == 13 else b"payload"
    monkeypatch.setitem(sys.modules, "win32clipboard", cb)
    yield cb
    cb.EmptyClipboard.assert_not_called()
    cb.SetClipboardData.assert_not_called()
    assert cb.OpenClipboard.call_count == cb.CloseClipboard.call_count


def test_format_preflight_uses_no_data_and_strict_backup_rechecks(clipboard):
    import origin_figures as figures

    figures.clipboard_preflight()
    clipboard.GetClipboardData.assert_not_called()
    clipboard.RegisterClipboardFormat.assert_not_called()
    assert figures.clipboard_snapshot(strict=True) == {
        13: "private",
        49158: b"payload",
        49160: b"payload",
    }
    clipboard.GetClipboardData.reset_mock()
    clipboard.formats.append(49162)
    with pytest.raises(RuntimeError, match="49162") as exc:
        figures.clipboard_snapshot(strict=True)
    assert "private" not in str(exc.value)
    clipboard.GetClipboardData.assert_not_called()


@pytest.mark.parametrize("unsupported", [2, 14, 49162])
def test_unsupported_format_never_acquires_powerpoint(
    tmp_path, monkeypatch, clipboard, unsupported
):
    import origin_figures as figures

    host = MagicMock(side_effect=AssertionError("No PowerPoint permitted"))
    monkeypatch.setattr("office_session.powerpoint_session", host)
    clipboard.formats.append(unsupported)
    with pytest.raises(RuntimeError, match=f"format ID {unsupported}") as caught:
        figures.publish(None, tmp_path, [{"options": {"strict_clipboard": True}}])
    assert "private" not in str(caught.value)
    clipboard.GetClipboardData.assert_not_called()
    host.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_paste_proxies_released_before_sta_exit(
    tmp_path, monkeypatch, clipboard, failed
):
    from contextlib import contextmanager
    from weakref import ref
    import origin_figures as figures
    import office_session

    class Proxy:
        pass

    refs, closed = [], []

    @contextmanager
    def host():
        yield NS(_oleobj_=object())
        closed.append(all(p() is None for p in refs))
        raise RuntimeError("private exit timed out")

    def receive(stream, iid):
        proxy = Proxy()
        refs.append(ref(proxy))
        return proxy

    api = NS(
        IID_IDispatch=object(),
        CoMarshalInterThreadInterfaceInStream=lambda iid, obj: object(),
        CoGetInterfaceAndReleaseStream=receive,
    )
    monkeypatch.setattr(office_session, "powerpoint_session", host)
    monkeypatch.setitem(sys.modules, "pythoncom", api)
    monkeypatch.setitem(sys.modules, "win32com", NS())
    monkeypatch.setitem(sys.modules, "win32com.client", NS(Dispatch=lambda x: x))

    def build(op, folder, sheets, app):
        slide = Proxy()
        refs.append(ref(slide))
        if failed:
            raise ValueError("primary paste failure")

    monkeypatch.setattr(figures, "_publish_with_app", build)
    with pytest.raises(
        ValueError if failed else RuntimeError,
        match="primary paste failure" if failed else "private exit timed out",
    ) as caught:
        figures.publish(None, tmp_path, [{"options": {"strict_clipboard": True}}])
    assert closed == [True]
    if failed and hasattr(caught.value, "add_note"):
        assert "private exit timed out" in caught.value.__notes__[0]


def test_changed_format_stops_before_presentation_or_copy(
    clipboard, monkeypatch, tmp_path
):
    import origin_figures as figures

    figures.clipboard_preflight()
    clipboard.formats.append(2)
    monkeypatch.setattr(
        figures.ctypes,
        "windll",
        NS(user32=NS(GetClipboardSequenceNumber=lambda: 1)),
        raising=False,
    )
    app, op = MagicMock(), MagicMock()
    sheets = [{"options": {"strict_clipboard": True, "page": [100, 100]}}]
    with pytest.raises(RuntimeError, match="format ID 2"):
        figures._publish_with_app(op, tmp_path, sheets, app)
    app.Presentations.Add.assert_not_called()
    clipboard.GetClipboardData.assert_not_called()
    assert not op.mock_calls
