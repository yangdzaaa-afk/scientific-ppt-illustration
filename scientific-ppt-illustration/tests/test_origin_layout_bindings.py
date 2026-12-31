"""CLI tests with an in-memory Origin boundary, not a Windows host acceptance test."""
import json
import os
import re
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import origin_figures
import origin_layout_bindings as bindings
import origin_session


def write(path, project):
    path.write_text("CPY" + json.dumps(project), encoding="utf-8")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8")[3:])


class Host:
    def __init__(self):
        self.variables = {}
        self.imports = 0
        self.damage = None

    def new(self):
        self.project = {"objects": {}, "pages": {}, "size": [1000, 800]}

    def open(self, path):
        self.project = read(path)
        if self.damage and Path(path).name == "figure.opju":
            self.damage(self.project["objects"])
        return True

    def save(self, path):
        write(Path(path), self.project)
        return True

    def graph_list(self, scope):
        assert scope == "p"
        pages = self.project["pages"]

        class Graph:
            def __init__(self, key):
                self.key = key
                self.lname = pages[key]

            @property
            def name(self):
                return self.key

            @name.setter
            def name(self, value):
                pages[value] = pages.pop(self.key)
                self.key = value

            def activate(self):
                pass

        return [Graph(k) for k in pages]

    def set_lt_str(self, key, value):
        self.variables[key] = value

    def get_lt_str(self, key):
        return self.variables[key]

    def lt_float(self, key):
        if key.startswith("run.LoadOC"):
            return 0
        if key == "spiRC":
            return self.rc
        name, field = key.split(".")
        if name == "page":
            return dict(zip(["unit", "width", "height"], [1, *self.project["size"]]))[field]
        return self.project["objects"].get(name, {}).get(field, float("nan"))

    def lt_exec(self, command):
        objects = self.project["objects"]
        if "doc -a" in command:
            self.imports += 1
            for key, label in read(self.variables["spiPath"])["pages"].items():
                while key in self.project["pages"]:
                    key += "1"
                self.project["pages"][key] = label
        elif "win -t layout" in command:
            self.variables["%H"] = "FigurePage"
            self.project["size"] = list(map(int, re.findall(r"page.(?:width|height)=(\d+)", command)))
        elif "win -a" in command:
            self.variables["%H"] = "FigurePage"
        elif "label -s" in command:
            name, text = re.search(r'-n (\w+) "(\w+)"', command).groups()
            objects[name] = dict(text=text, **{k: float(v) for k, v in
                                             re.findall(r"\.(\w+)=([\d.]+)", command)})
        elif "spiTag$" in command:
            self.variables["spiTag"] = objects[re.search(r"=(\w+).text", command)[1]]["text"]
        elif "spiRC=" in command:
            if "label -r" in command:
                objects.pop(command.split(";")[0].split()[-1])
            fn, graph, name, coords = re.search(
                r'spi_(insert|verify)\("FigurePage","(\w+)","(\w*)",([\d,-]+)\)', command
            ).groups()
            rect = dict(zip(("left", "top", "width", "height"), map(int, coords.split(","))))
            if fn == "insert":
                assert graph in self.project["pages"] and name not in objects
                objects[name] = dict(graph=graph, **rect)
                self.rc = 1
            else:
                found = [o for o in objects.values() if o.get("graph") == graph]
                self.rc = -1 if not found else int(found[0] == dict(graph=graph, **rect))
        else:
            raise AssertionError(command)


@pytest.fixture
def run(monkeypatch, tmp_path):
    host = Host()
    monkeypatch.setattr(origin_session, "origin_session", lambda: nullcontext(host))
    write(tmp_path / "raw.opju", {"pages": {"Unused": "side", "G2": "Nyquist", "G1": "LSV"}})

    def execute(config, name="fig3.opju"):
        job = tmp_path / "layout.json"
        job.write_text(json.dumps(config), encoding="utf-8")
        output = tmp_path / name
        monkeypatch.setattr(sys, "argv", ["origin_figures.py", "layout", str(job), str(output)])
        origin_figures.main()
        return output, json.loads(bindings.sidecar(output).read_text(encoding="utf-8"))

    return execute, host


def fresh():
    return {"page_mm": [178, 90], "align": "page", "panels": [
        {"source": "raw.opju", "graph": "LSV", "label": "b"},
        {"source": "./raw.opju", "graph": "Nyquist", "label": "c"},
    ]}


def test_replace_reordered_named_pages_and_preserve_live_author_edits(run, tmp_path, capsys):
    execute, host = run
    output, prior = execute(fresh())
    assert "Whole source" in capsys.readouterr().err
    assert host.imports == 1
    project = read(output)
    assert {o.get("graph") for o in project["objects"].values()} == {None, "G1", "G2"}
    obj, tag = bindings.objects(prior, "b")
    project["objects"][obj].update(left=123, top=159, width=2100, height=1900)
    project["objects"][tag].update(left=125, top=120, fsize=14, text="(B)")
    write(output, project)
    write(tmp_path / "rev.opju", {"pages": {"G1": "LSV", "G2": "Nyquist", "Other": "unused"}})
    updated, record = execute({"layout_from": output.name, "panels": [
        {"source": "rev.opju", "graph": "Nyquist"},
        {"source": "rev.opju", "graph": "LSV"},
    ]}, "rev3.opju")
    assert host.imports == 2
    result = read(updated)
    assert record["slots"]["b"]["rect"] == [123, 159, 2100, 1900]
    assert result["objects"][tag] == project["objects"][tag]
    assert record["slots"]["b"]["label"] == "(B)"
    for k, page in (("b", "LSV"), ("c", "Nyquist")):
        graph = result["objects"][bindings.objects(record, k)[0]]["graph"]
        assert result["pages"][graph] == page
        assert graph not in project["pages"]
    assert read(output) == project
    final, _ = execute({"layout_from": updated.name, "panels": [
        {"source": "rev.opju", "panel_id": "c", "graph": "G2"},
    ]}, "partial.opju")
    assert read(final)["objects"][obj] == result["objects"][obj]
    assert read(final)["objects"][tag] == result["objects"][tag]


def test_only_unresolved_slots_are_reported(run, tmp_path):
    execute, host = run
    config = fresh()
    del config["panels"][1]["graph"]
    with pytest.raises(ValueError, match="c: Choose") as err:
        execute(config)
    assert "b:" not in str(err.value)
    assert not host.imports
    output, _ = execute(fresh())
    with pytest.raises(ValueError, match=r"panel_id for \['Unknown'\]"):
        execute({"layout_from": output.name, "panels": [
            {"source": "raw.opju", "graph": "LSV"},
            {"source": "raw.opju", "graph": "Unknown"},
        ]}, "second.opju")
    with pytest.raises(ValueError, match="panel_id"):
        execute({"layout_from": output.name, "panels": [
            {"source": "raw.opju", "graph": "Nyquist", "label": "b"}
        ]}, "second.opju")
    mapping = bindings.sidecar(output)
    mapping.write_text(mapping.read_text().replace("LSV", "changed"))
    with pytest.raises(ValueError, match="Changed FigurePage map"):
        execute({"layout_from": output.name, "panels": fresh()["panels"]}, "other.opju")
    assert not (tmp_path / "other.opju").exists()


def test_no_cross_namespace_or_duplicate_fallback(run):
    execute, _ = run
    pages = [SimpleNamespace(name="A", lname="B"), SimpleNamespace(name="B", lname="B")]
    for name in ("B", "b", None, ""):
        with pytest.raises(ValueError):
            bindings.resolve_graph(pages, name)
    assert bindings.resolve_graph(pages[:1], None) is pages[0]
    config = fresh()
    config["panels"][1]["graph"] = "G1"
    with pytest.raises(ValueError, match="more than once"):
        execute(config)


@pytest.mark.parametrize("field,value", [("graph", "Unused"), ("width", 1), ("text", "z"), ("fsize", 35)])
def test_reopen_damage_prevents_both_outputs(run, tmp_path, field, value):
    execute, host = run
    def damage(objects):
        next(o for o in objects.values() if field in o)[field] = value
    host.damage = damage
    with pytest.raises(ValueError):
        execute(fresh())
    assert not list(tmp_path.glob("fig3*"))


def test_implicit_short_name_cannot_silently_retarget_after_title_swap(run, tmp_path):
    execute, _ = run
    output, _ = execute(fresh())
    write(tmp_path / "swap.opju", {"pages": {"G1": "Nyquist", "G2": "LSV"}})
    with pytest.raises(ValueError, match="title changed; specify panel_id"):
        execute({"layout_from": output.name, "panels": [
            {"source": "swap.opju", "graph": "G1"},
        ]}, "stale.opju")
    new, receipt = execute({"layout_from": output.name, "panels": [
        {"source": "swap.opju", "graph": "Nyquist"},
        {"source": "swap.opju", "graph": "LSV"},
    ]}, "swap3.opju")
    assert read(new)["pages"][receipt["slots"]["b"]["target"]] == "LSV"
    assert read(new)["pages"][receipt["slots"]["c"]["target"]] == "Nyquist"


def test_added_unrequested_graph_is_detected_on_reopen(run):
    execute, host = run
    host.damage = lambda objects: objects.update(extra={"graph": "Unused"})
    with pytest.raises(ValueError, match="Unexpected graph"):
        execute(fresh())


def test_legacy_single_graph_projects_with_same_short_name(run, tmp_path):
    execute, _ = run
    for name in ["left", "right"]:
        write(tmp_path / f"{name}.opju", {"pages": {"Graph1": name}})
    out, receipt = execute({"page_mm": [178, 90], "align": "page", "panels": [
        {"source": "left.opju", "label": "a"},
        {"source": "right.opju", "label": "b"},
    ]})
    pages = read(out)["pages"]
    assert [pages[s["target"]] for s in receipt["slots"].values()] == ["left", "right"]


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SPI_TEST_PRIVATE_ORIGIN") != "1",
                    reason="explicit private Windows OriginPro host acceptance only")
def test_real_native_layout_reopen_after_manual_move(tmp_path, monkeypatch):
    source = tmp_path / "raw.opju"
    output = tmp_path / "fig3.opju"
    revised = tmp_path / "revised.opju"
    job = tmp_path / "layout.json"

    def launch(config, destination):
        job.write_text(json.dumps(config), encoding="utf-8")
        monkeypatch.setattr(sys, "argv", ["origin_figures.py", "layout", str(job), str(destination)])
        origin_figures.main()
        return json.loads(bindings.sidecar(destination).read_text(encoding="utf-8"))

    with origin_session.origin_session() as op:
        op.new()
        sheet = op.new_sheet("w")
        sheet.cols = 4
        sheet.from_list(0, [1, 2, 3], "X", axis="X")
        for i, name in enumerate(["Other", "Nyquist", "LSV"], 1):
            sheet.from_list(i, [i, i+2, i+1], name, axis="Y")
            g = op.new_graph()
            g.name = name
            g[0].add_plot(sheet, coly=i, colx=0, type="l")
            g[0].rescale()
        assert op.save(str(source))
        op.new()
        original = source.read_bytes()
        prior = launch(fresh(), output)
        assert op.open(str(output))
        bindings.activate(op)
        obj, tag = bindings.objects(prior, "b")
        op.lt_exec(f"{obj}.width=2400;{obj}.left=250;{tag}.left=212;{tag}.fsize=14;")
        assert op.save(str(output))
        op.new()
        before = output.read_bytes()
        record = launch({"layout_from": output.name, "panels": [
            {"source": source.name, "graph": "Nyquist"},
            {"source": source.name, "graph": "LSV"},
        ]}, revised)
        assert record["slots"]["b"]["graph"] == "LSV"
        assert record["slots"]["c"]["graph"] == "Nyquist"
        assert record["slots"]["b"]["rect"][::2] == pytest.approx([250, 2400], abs=2)
        assert record["slots"]["b"]["tag"][::2] == pytest.approx([212, 14], abs=.1)
        assert source.read_bytes() == original and output.read_bytes() == before
