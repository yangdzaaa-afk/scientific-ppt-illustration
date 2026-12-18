# SPDX-License-Identifier: MIT
"""Regression checks for native edits without starting a desktop session."""

import json
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as Obj

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import origin_native
import origin_projects as projects
from origin_changes import by_layer, contour, followers, masked, split
from origin_revision import check_render_change, scope
from origin_revision import edit as embedded_edit


class Plot:
    def __init__(self, name, group=0, levels=()):
        self.name = name
        self.group = group
        self.fields = {
            "line.width": 2.0,
            "symbol.size": 6.0,
            "line.type": 1,
            "symbol.kind": 2,
            "color": 3,
        }
        self.zlevels = {"levels": list(levels), "minors": 0}
        self.colormap = "gray"
        self.layer = Obj(GetNumProp=lambda key: len(self.zlevels["levels"]))

    def get_float(self, key):
        return self.fields[key]

    get_int = get_float

    def set_float(self, key, v):
        self.fields[key] = v

    set_int = set_float


class Layer:
    def __init__(self, *plots, parent=0, xlink=0):
        self.items = list(plots)
        self.fields = {
            "link": parent,
            "unit": 7 if parent else 1,
            "x.link": xlink,
            "y.link": 0,
        }
        self.get_int = self.fields.get
        self.obj = Obj(GraphObjects=[])
        self.xlim = (1, 2, 0.2)
        self.ylim = (3, 4, 0.2)

    def activate(self):
        pass

    def label(self, name):
        return None

    def plot_list(self):
        return self.items

    def axis(self, which):
        return Obj(scale=1)

    def set_xlim(self, a, b):
        self.xlim = (a, b, 0.2)

    def set_ylim(self, a, b):
        self.ylim = (a, b, 0.2)


class Graph(list):
    def __init__(self, name, *layers):
        self.name = name
        super().__init__(layers)

    def activate(self):
        pass


class Matrix:
    def __init__(self):
        self.name = "A"
        self.depth = 2
        self.planes = [
            np.arange(6, dtype=t).reshape(2, 3) for t in (np.int32, np.float64)
        ]
        self.xymap = (0, 1, 0, 1)

    def to_np2d(self, i):
        return self.planes[i]

    def get_labels(self, k):
        return ["a", "b"]


class Book(list):
    name = "Matrix"


class Session:
    def __init__(self):
        self.g = Graph(
            "G",
            Layer(Plot("a", 1), Plot("b", 2), Plot("c", 2)),
            Layer(parent=1, xlink=1),
        )
        self.h = Graph("H", Layer(Plot("M", levels=[0, 1]), Plot("N", levels=[0, 1])))
        self.matrix = Matrix()

    def pages(self, k):
        return [] if k == "w" else [Book([self.matrix])]

    def graph_list(self, k):
        return [self.g, self.h]

    def lt_exec(self, cmd):
        self.g[1].xlim = self.g[0].xlim

    def lt_float(self, k):
        return 1

    def save(self, p):
        Path(p).write_bytes(b"CPYUA mock changed")
        return True

    def new(self):
        pass


def request():
    return {
        "changes": [
            {
                "graph": "G",
                "x": {"range": [2, 6], "followers": [{"layer": 1, "range": [2, 6]}]},
            },
            {
                "graph": "G",
                "groups": [
                    {
                        "index": 0,
                        "datasets": ["a", "b", "c"],
                        "members": [{}, {"line_pt": 4.5}, {"line_style": 2}],
                    }
                ],
            },
            {"graph": "G", "layer": 1, "linked": True, "y": {"range": [2, 10]}},
            {
                "graph": "H",
                "contours": [
                    {"index": 1, "dataset": "N", "levels": [0, 0.3, 1], "minors": 2}
                ],
            },
        ]
    }


def run(tmp_path, monkeypatch, mutate=None, config=None):
    op = Session()
    src = tmp_path / "original.opju"
    src.write_bytes(b"CPYUA mock original")
    dst = tmp_path / "edited.opju"
    folder = tmp_path / "staging"
    folder.mkdir()

    @contextmanager
    def workspace(output):
        yield op, folder

    def reopen(session, p, name):
        if p.name == "edited.opju" and mutate:
            mutate(op)
        return op.g

    monkeypatch.setattr(projects, "workspace", workspace)
    monkeypatch.setattr(origin_native, "reopen", reopen)
    projects.edit(src, request() if config is None else config, dst)
    return op, src, dst


def test_multi_page_roundtrip_and_byte_exact_restore(tmp_path, monkeypatch):
    op, src, dst = run(tmp_path, monkeypatch)
    assert op.g[0].items[1].get_float("line.width") == 4.5
    assert op.g[0].items[2].get_int("line.type") == 2
    assert op.g[1].xlim[:2] == (2, 6)
    assert op.g[1].ylim[:2] == (2, 10)
    assert op.h[0].items[0].zlevels["levels"] == [0, 1]
    assert op.h[0].items[1].zlevels["minors"] == 2
    record = json.loads(projects.receipt(dst).read_text())
    assert record["verified_layers"] == {"G": [0, 1], "H": [0]}
    restored = tmp_path / "restored.opju"
    projects.undo(dst, src, restored)
    assert restored.read_bytes() == src.read_bytes() == b"CPYUA mock original"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda op: op.g[0].items[0].set_float("line.width", 4.5),
        lambda op: op.g[0].items[2].set_int("color", 99),
        lambda op: op.g[1].set_xlim(2, 5),
        lambda op: op.h[0].items[0].zlevels.update(levels=[1, 3]),
        lambda op: op.h[0].items[1].zlevels.update(minors=4),
        lambda op: op.g[1].fields.update({"x.link": 2}),
        lambda op: op.matrix.planes.__setitem__(0, op.matrix.planes[0].astype(float)),
        lambda op: op.matrix.planes[1].fill(6),
    ],
)
def test_interference_not_published(tmp_path, monkeypatch, mutate):
    with pytest.raises(ValueError):
        run(tmp_path, monkeypatch, mutate)
    assert not (tmp_path / "edited.opju").exists()
    assert not projects.receipt(tmp_path / "edited.opju").exists()
    assert (tmp_path / "original.opju").read_bytes() == b"CPYUA mock original"


def test_untargeted_graph_and_pin(tmp_path, monkeypatch):
    cfg = {"graph": "G", "y": {"range": [0, 20]}}
    with pytest.raises(ValueError, match="H/0/limits"):
        run(tmp_path, monkeypatch, lambda op: op.h[0].set_xlim(3, 8), cfg)
    other = tmp_path / "pass2"
    other.mkdir()
    with pytest.raises(ValueError, match="digest"):
        run(other, monkeypatch, config=cfg | {"source_sha256": "stale"})


def test_chained_followers_are_explicit():
    g = Graph("G", Layer(), Layer(parent=1, xlink=1), Layer(parent=2, xlink=2))
    spec = {"range": [1, 2], "followers": [{"layer": 1, "range": [1, 2]}]}
    with pytest.raises(ValueError, match="followers"):
        followers(g, 0, "x", spec, False)
    spec["followers"].append({"layer": 2, "range": [10, 20]})
    g[2].set_xlim(10, 20)
    followers(g, 0, "x", spec, True)
    assert masked({0: {"x": spec}})[2]["x"]["range"] == [10, 20]
    g[0].fields.update({"link": 3, "x.link": 1})
    with pytest.raises(ValueError, match="Cycle"):
        followers(g, 0, "x", spec, True)


def test_reject_collisions():
    with pytest.raises(ValueError, match="Duplicate"):
        by_layer([{"x": {"range": [1, 2]}}] * 2)
    with pytest.raises(ValueError, match="Duplicate"):
        by_layer([{"plots": [{"index": 0, "dataset": "x", "line_pt": 2}]}] * 2)
    with pytest.raises(ValueError, match="Contour"):
        contour(
            [Plot("b", levels=[0, 1])],
            {"index": 0, "dataset": "a", "levels": [1, 2]},
            False,
        )
    with pytest.raises(ValueError):
        split({"changes": [{"style": {"tick_pt": 22}}]}, embedded=True)


def test_embedded_change_set():
    op = Session()
    items = request()["changes"][:3]
    for item in items:
        item.pop("graph")
    patch = {"changes": items}
    scope({"edits": {"a": patch}}, {"a": {}}, {"a"}, set())
    embedded_edit(op, op.g, patch, False)
    embedded_edit(op, op.g, patch, True)
    old = {
        "runs": 2,
        "count": 4,
        "text": "a",
        "geometry": "path",
        "estimated_fonts": [1],
    }
    check_render_change(old, old | {"text": "b"}, patch)
    with pytest.raises(ValueError, match="text"):
        check_render_change(old, old | {"text": "b"}, {"changes": [items[1]]})


def test_column_formula_change_even_if_values_identical():
    fields = {"formula": "A*2"}
    sheet = Obj(
        rows=2,
        cols=1,
        obj=[Obj(GetStrProp=fields.get)],
        name="source",
        get_labels=lambda k: [""],
        to_list=lambda i: [2, 4],
    )
    op = Session()
    op.pages = lambda k: [Book([sheet])] if k == "w" else []
    original = projects.fingerprint(op)
    assert next(iter(projects.worksheet_rows(op)))[3] == ["A*2"]
    fields["formula"] = "A+A"
    assert projects.fingerprint(op) != original
