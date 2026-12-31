"""Portable contract tests; native probe responses here are simulated, not host evidence."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import origin_panel_data as panel
import origin_projects
import origin_refresh_guard as guard


class Page(list):
    def activate(self):
        pass


def host(unit="nA", ymax=100):
    op = NS(status=1, dc=0, formula="", other=1, writes=[], saved={}, query="")
    x = np.array([2., 0., 1.])  # Never sort a sweep.
    y = np.array([10., 50., 70.]) * (ymax / 100)
    sheet = NS(name="Sheet1", cols=2, rows=3, activate=lambda: None,
               get_labels=lambda k: ["", unit], get_str=lambda k: op.query,
               obj=[NS(Name=n, GetStrProp=lambda k: op.formula) for n in ("A", "B")],
               to_list=lambda i: [x, y][i].tolist())

    def write(i, data):
        op.writes.append((i, data))
        y[:] = data

    sheet.from_list = write
    book = Page([sheet])
    book.name = "Book1"
    layer = NS(activate=lambda: None, xlim=(0, 2, 1), ylim=(0, ymax, ymax/5),
               get_int=lambda k: 200 if k.endswith(".pid") else 0,
               label=lambda k: None,
               plot_list=lambda: [NS(name="Book1_B", group=1)])
    graph = Page([layer])
    graph.name = "Graph1"
    # An unrelated graph need not implement any of the selected XY APIs.
    other = Page([NS(activate=lambda: None, plot_list=lambda: [NS(name="Matrix1")])])
    other.name = "Graph2"
    op.graph_list = lambda k: [graph, other]
    op.pages = lambda k: [book]
    op.get_lt_str = lambda k: op.saved.get(k, "")
    op.set_lt_str = op.saved.__setitem__

    def lt(expr):
        if expr.startswith("run.LoadOC"):
            return 0
        if expr == "spi_refresh_source(0,1,3)" or expr == "spi_refresh_plot(0)":
            op.saved.update(spiRefreshX="Book1_A", spiRefreshY="Book1_B",
                            spiRefreshRows="0:2", spiRefreshErr="-")
            return op.status
        if expr == 'spi_refresh_other(0,"Book1_B")':
            return op.other
        return {"wks.hasDC": op.dc, "wks.db.auto": 0}[expr]

    op.lt_float = lt
    op.lt_exec = lambda cmd: None
    op.new = lambda: None
    op.open = op.save = lambda path: True
    op.data = lambda: {"Book1_B": (x.copy(), y.copy())}
    return op


def run_refresh(tmp_path, monkeypatch, op):
    project = tmp_path / "source.opju"
    project.write_bytes(b"untouched")
    (tmp_path / "in.csv").write_text("X,I (nA)\n2,-40\n0,20\n1,120\n")
    spec = dict(project=project.name, data="in.csv", dataset="Book1_B", graph="Graph1",
                book="Book1", sheet="Sheet1", x="A", y="B")
    spec = panel.read_updates({"a": spec}, tmp_path, {"a": {"origin": {}}})["a"]
    monkeypatch.setattr(panel, "_appearance", lambda *args: "look")
    monkeypatch.setattr(panel, "_plots", lambda *args: op.data())
    monkeypatch.setattr(origin_projects, "fingerprint", lambda *a, **k: "unchanged")
    return panel._prepare(op, spec, tmp_path / "staged.opju", op.data(), "look")[2]


@pytest.mark.parametrize("unit,top", [("A", 1e-7), ("µA", 0.1), ("nA", 100)])
def test_refresh_units_and_sweep(tmp_path, monkeypatch, unit, top):
    op = host(unit, top)
    report = run_refresh(tmp_path, monkeypatch, op)
    json.dumps(report, allow_nan=False)
    [curve] = report["visibility"]
    assert curve["before"]["point_count"] == 0
    assert curve["newly_outside"]["point_count"] == 2
    assert curve["after"]["point_rows"] == [1, 3]
    assert curve["needs_review"] and curve["group"] == 1
    assert curve["ylim"] == [0, top]
    assert len(op.writes) == 1 and op.writes[0][0] == 1
    np.testing.assert_allclose(op.writes[0][1], np.array([-.4, .2, 1.2])*top, atol=0)
    assert (tmp_path / "source.opju").read_bytes() == b"untouched"


@pytest.mark.parametrize("field,bad,why", [
    ("formula", "col(A)", "formula"), ("formula", None, "formula"),
    ("status", -2, "mirror"), ("status", -3, "lock"),
    ("status", -4, "analysis"), ("status", -5, "dependent"),
    ("status", 0, "verify"), ("status", np.nan, "verify"),
    ("status", 3, "Y row 2"), ("dc", 1, "connector"), ("dc", np.nan, "connector"),
    ("query", "connected", "database"), ("other", -1, "shared"), ("other", 0, "unverified")
])
def test_protected_or_unknown_never_written(tmp_path, monkeypatch, field, bad, why):
    op = host()
    setattr(op, field, bad)
    with pytest.raises(ValueError, match=why):
        run_refresh(tmp_path, monkeypatch, op)
    assert not op.writes


def test_row_identity_not_count_delta_and_distinct_error_ends():
    x = np.arange(3)
    old = {"Y": (x, np.array([-2., 5., 6.])), "E": (x, np.array([3., 1., 4.]))}
    after = old | {"Y": (x, np.array([2., 12., 7.]))}
    main = dict(layer=0, dataset="Y", error="E", rows="0:-1", xlim=[2, 0], ylim=[0, 10])
    detail = dict(main, layer=1, xlim=[1, 2])
    a, b = guard.visibility(dict(curves=[main, detail], lens={"region": [1,2,0,10]}), old, after)
    assert a["before"]["point_rows"] == [1] and a["after"]["point_rows"] == [2]
    assert a["newly_outside"] == dict(point_count=1, point_rows=[2], endpoint_count=3,
                                       error_endpoints=[[2, "minus"], [2, "plus"], [3, "plus"]])
    assert a["needs_review"] and not b["needs_review"] and b["intentional_zoom"]
    assert b["after"]["point_rows"] == [1, 2]


def test_broken_magnifier_is_not_an_intentional_zoom():
    graph = Page([NS(label=lambda n: True, activate=lambda: None),
                  NS(label=lambda n: None, activate=lambda: None, lt_exec=lambda s: None)])
    with pytest.raises(ValueError, match="drag event"):
        guard.lens_state(graph)


def test_named_error_binding_even_when_plot_order_is_different():
    op = host()
    graph = op.graph_list("p")[0]
    layer = graph[0]
    layer.plot_list = lambda: [NS(name="Book1_D", group=0), NS(name="Book1_B", group=0),
                               NS(name="Book1_C", group=0)]
    layer.get_int = lambda key: {"plot1.pid": 231, "plot2.pid": 201, "plot3.pid": 202}.get(key, 0)

    def lt(expr):
        i = int(expr.split("(")[1][0])
        op.saved.update(spiRefreshX="Book1_A", spiRefreshY="Book1_B" if i == 1 else "Book1_C",
                        spiRefreshRows="0:2", spiRefreshErr="Book1_D" if i == 0 else "-")
        return 1

    op.lt_float = lt
    b, c = guard.bindings(op, graph)["curves"]
    assert b["error"] == "" and c["error"] == "Book1_D"


def test_repeated_y_without_verified_zoom_is_not_owned(tmp_path, monkeypatch):
    op = host()
    graph = op.graph_list("p")[0]
    graph.append(graph[0])
    with pytest.raises(ValueError, match="shared Y"):
        run_refresh(tmp_path, monkeypatch, op)
    assert not op.writes


def test_native_long_names_and_unit_conflict():
    sheet = NS(get_labels=lambda k: ["", "I (µA)" if k == "L" else ""])
    data = np.array([[1., 20.]])
    guard.native_values(["X", "I [nA]"], data, sheet, 0, 1, [])
    assert data[0, 1] == 0.02
    with pytest.raises(ValueError, match="conflict"):
        guard.native_values(["X", "I [V]"], data, sheet, 0, 1, [])


@pytest.mark.parametrize("mode", ["data", "color", "both", "transfer_error"])
def test_stage_updates_keeps_clipboard_sequence_separate(tmp_path, monkeypatch, mode):
    from contextlib import nullcontext
    from zipfile import ZipFile
    import office_session
    import origin_decks
    import origin_figures
    import origin_session

    deck = tmp_path / "source.pptx"
    ZipFile(deck, "w").close()
    op = host()
    graph = op.graph_list("p")[0]
    lt = op.lt_float
    op.lt_float = lambda expr: 100 if expr.startswith("page.") else lt(expr)
    events = []
    doc = NS(Slides=NS(Add=lambda *args: NS()), Close=lambda: events.append("closed"),
             SaveAs=lambda path, fmt: ZipFile(path, "w").close())
    app = NS(Presentations=NS(Add=lambda visible: doc))
    monkeypatch.setattr(panel, "ctypes", NS(windll=NS(user32=NS(GetClipboardSequenceNumber=lambda: 17))))
    monkeypatch.setattr(office_session, "powerpoint_session", lambda: nullcontext(app))
    monkeypatch.setattr(origin_session, "origin_session", lambda: nullcontext(op))
    monkeypatch.setattr(origin_decks, "opened", lambda *args: graph)
    monkeypatch.setattr(origin_figures, "clipboard_snapshot", lambda: "original")
    monkeypatch.setattr(origin_figures, "restore", lambda clip, seq: events.append((clip, seq)))

    def transfer(g, slide, size, seq):
        assert g is graph and seq == [17]
        seq[0] = 22
        events.append("pasted")
        if mode == "transfer_error":
            raise RuntimeError("paste failed")
        return NS()

    monkeypatch.setattr(origin_figures, "transfer", transfer)
    monkeypatch.setattr(panel, "scan", lambda path: {"1/A": {}, "1/Panel1": {}})
    monkeypatch.setattr(panel, "_appearance", lambda *args: "look")
    monkeypatch.setattr(panel, "_plots", lambda *args: op.data())
    monkeypatch.setattr(panel, "_plot_colors", lambda g: ["red"])
    monkeypatch.setattr(panel, "_recolor", lambda *args: (graph, ["red"]))
    monkeypatch.setattr(origin_projects, "fingerprint", lambda *a, **k: "unchanged")
    monkeypatch.setattr(origin_projects, "worksheet_rows", lambda op: [("Book1", "Sheet1", [1])])
    spec = {}
    if mode != "color":
        project = tmp_path / "source.opju"
        project.write_bytes(b"untouched")
        csv = tmp_path / "in.csv"
        csv.write_text("X,I (nA)\n2,-40\n0,20\n1,120\n")
        spec.update(project=project, data=csv, dataset="Book1_B", graph="Graph1",
                    book="Book1", sheet="Sheet1", x="A", y="B", claims=[])
    if mode in ("color", "both"):
        spec["series_colors"] = {"Book1_B": "#FF0000"}
    args = (deck, 1, {"a": {"name": "A"}}, {"a": spec}, tmp_path / "work")
    if mode == "transfer_error":
        with pytest.raises(RuntimeError, match="paste failed"):
            panel.stage_updates(*args)
    else:
        donor, pairs, records = panel.stage_updates(*args)
        assert donor.exists() and pairs == {"1/A": "1/Panel1"}
        assert ("series_colors" in records["a"]) == (mode != "data")
        assert ("visibility" in records["a"]) == (mode != "color")
    assert events == ["pasted", "closed", ("original", 22)]


@pytest.mark.parametrize("status", [*guard._PLOT_FAILURE, 0, float("nan")])
def test_plot_refusal_includes_native_step_and_context(status):
    op = host()
    op.status = status
    with pytest.raises(ValueError) as error:
        guard.bindings(op, op.graph_list("p")[0])
    msg = str(error.value)
    assert "Graph1 layer=0 plot=0 dataset=Book1_B pid=200" in msg
    assert guard._PLOT_FAILURE.get(status, "unknown native probe result") in msg


@pytest.mark.parametrize("pid,wire", [(231, "-"), (200, ""), (200, None)])
def test_no_error_marker_cannot_hide_missing_output_or_an_error_plot(pid, wire):
    op = host()
    graph = op.graph_list("p")[0]
    graph[0].get_int = lambda k: pid if k.endswith(".pid") else 0
    read = op.get_lt_str
    op.get_lt_str = lambda key: wire if key == "spiRefreshErr" else read(key)
    with pytest.raises(ValueError, match="Y error identity"):
        guard.bindings(op, graph)
