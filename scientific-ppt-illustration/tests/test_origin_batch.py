# SPDX-License-Identifier: MIT
import json
import sys
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from origin_batch import projects
from origin_profiles import prepare_profiles
from origin_series import resolve_plots


def test_series_styles_across_trace_kinds():
    trace = {
        "source": "test.csv",
        "series": ["A"] * 4,
        "curves": [
            {"kind": k} for k in ("line", "scatter", "line_symbol", "line_symbol")
        ],
    }
    trace["curves"][3]["yerr"] = "err"
    defaults = {"marker": "circle", "fill": "open", "marker_every": 8, "line_style": 3}
    cfg = {"series_styles": {"A": defaults}, "figures": [{"panels": [trace]}]}
    prepare_profiles(cfg, {})
    assert trace["curve_styles"] == [
        {"line_style": 3},
        {"marker": "circle", "fill": "open"},
        defaults,
        {"marker": "circle", "fill": "open", "line_style": 3},
    ]
    bindings = [dict(c, yerr=4 if "yerr" in c else -1) for c in trace["curves"]]
    resolve_plots(trace, bindings)
    trace["curve_styles"][0]["marker"] = "square"
    prepare_profiles(cfg, {})
    with pytest.raises(ValueError, match="symbols"):
        resolve_plots(trace, bindings)


@pytest.fixture
def host(monkeypatch):
    calls = []

    class Fake:
        def new(self):
            pass

    app = Fake()

    @contextmanager
    def session():
        calls.append("open")
        try:
            yield app
        finally:
            calls.append("close")

    def build(op, panel, source, dest, style, defaults, *, native_only, print_width_mm):
        assert op is app and native_only
        calls.append(panel["id"])
        dest.write_bytes(
            source.read_bytes() + json.dumps(panel, sort_keys=True).encode()
        )
        return panel["id"], {}

    def reopen(op, path, name):
        assert op is app and name is None
        calls.append("reopen " + path.stem)
        return path.stem

    def require(path, **kw):
        return {"sha256": sha256(path.read_bytes()).hexdigest()}

    def output(project, dest, formats, width, dpi, *, session, active_graph):
        assert session is app and active_graph == project.stem
        dest.mkdir()
        report = {}
        for fmt in formats:
            file = dest / ("figure." + fmt)
            file.write_bytes(project.read_bytes() + str((fmt, width, dpi)).encode())
            report[fmt] = require(file)
        (dest / "report.json").write_text(json.dumps(report))

    monkeypatch.setattr("origin_session.origin_session", session)
    monkeypatch.setattr("origin_native.prepare", build)
    monkeypatch.setattr("origin_native.reopen", reopen)
    monkeypatch.setattr("origin_publication.export", output)
    monkeypatch.setattr("delivery_check.require", require)
    return calls


def _config(root):
    panels = []
    for key in ("a", "b", "c"):
        (root / (key + ".csv")).write_text("X,Y\n1,2\n2,3\n")
        panels.append({"id": key, "source": key + ".csv", "kind": "line"})
    return {"figures": [{"panels": panels}]}


def test_projects_change_only_one_and_export_subsets(host, tmp_path):
    job = _config(tmp_path)
    file = tmp_path / "batch.json"

    def run(name, previous=None, dpi=300, width=85):
        file.write_text(json.dumps(job))
        host.clear()
        return projects(
            file,
            tmp_path / name,
            formats=["pdf", "png"],
            width_mm=width,
            dpi=dpi,
            reuse=tmp_path / previous if previous else None,
        )

    assert run("first")["projects"] == 3
    assert host == ["open", "a", "b", "c", "close"]
    second = run("same", "first", width=85.0)
    assert second["reused_projects"] == 3 and second["reused_exports"] == 6 and not host
    (tmp_path / "b.csv").write_text("X,Y\n1,2\n2,4\n")
    third = run("updated", "same")
    assert (third["reused_projects"], third["reused_exports"]) == (2, 4)
    assert host == ["open", "b", "close"]
    fourth = run("print", "updated", dpi=600)
    assert (fourth["reused_projects"], fourth["reused_exports"]) == (3, 3)
    assert host == ["open", "reopen a", "reopen b", "reopen c", "close"]
    (tmp_path / "print/exports/a/figure.pdf").write_bytes(b"corrupt")
    (tmp_path / "print/projects/c.opju").write_bytes(b"corrupt")
    fixed = run("fixed", "print", dpi=600)
    assert fixed["reused_projects"] == 2 and fixed["reused_exports"] == 5
    assert host == ["open", "reopen a", "c", "close"]
    job["figures"][0]["panels"][0]["axis_options"] = {"x": {"range": [1, 3]}}
    assert run("scaled", "fixed", dpi=600)["reused_projects"] == 2
    assert host == ["open", "a", "close"]
    job["figures"][0]["panels"].reverse()
    assert run("reordered", "scaled", dpi=600)["reused_projects"] == 3
    assert not host
    with pytest.raises(FileExistsError):
        run("reordered")


def test_projects_only_and_late_failure_cleanup(host, tmp_path, monkeypatch):
    job = _config(tmp_path)
    file = tmp_path / "batch.json"
    file.write_text(json.dumps(job))
    summary = projects(file, tmp_path / "native")
    assert summary["exports"] == 0
    assert not (tmp_path / "native/exports").exists()
    stale = tmp_path / "native/projects/b.opju"
    before = stale.read_bytes()

    def fail(*args, **kwargs):
        raise RuntimeError("test host")

    monkeypatch.setattr("origin_publication.export", fail)
    with pytest.raises(RuntimeError, match="test host"):
        projects(
            file,
            tmp_path / "missing",
            formats=["pdf"],
            width_mm=80,
            reuse=tmp_path / "native",
        )
    assert not (tmp_path / "missing").exists() and host[-1] == "close"
    assert stale.read_bytes() == before
    assert not any(p.name.startswith("tmp") for p in tmp_path.iterdir())


@pytest.mark.parametrize("case", ["../bad", "nul", "A", ""])
def test_ids_checked_before_startup(host, tmp_path, case):
    job = _config(tmp_path)
    job["figures"][0]["panels"][-1]["id"] = case
    file = tmp_path / "batch.json"
    file.write_text(json.dumps(job))
    with pytest.raises(ValueError, match="IDs"):
        projects(file, tmp_path / "bad")
    assert host == [] and not (tmp_path / "bad").exists()
