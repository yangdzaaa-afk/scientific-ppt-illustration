# SPDX-License-Identifier: MIT
from pathlib import Path
from copy import deepcopy
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import origin_peer_style as peer


def test_frame_is_not_outer_object_size(monkeypatch):
    class Layer:
        def plot_list(self):
            return [type("Plot", (), {"group": 0})()]
        def get_int(self,k):
            return 200
    class App:
        def lt_float(self,k):
            return {"layer.unit": 4,"layer.width": 80,"layer.height": 40,"layer.factor": 1.5}[k]
        def lt_exec(self,cmd):
            assert cmd == "layer.unit=4;"
    style = dict(font="Arial",tick_pt=12,title_pt=14,line_pt=2,axis_pt=1)
    monkeypatch.setattr(peer, "summarize", lambda *args: dict(profile=style, observed=dict(
        margins_percent_ltrb=[10,10,10,10], axes=[dict(scale=1),dict(scale=1)])))
    a = peer.measure(App(), [Layer()], [0,0,50,25])
    assert a["frame_mm"] == [40,20] and a["points"]["tick_pt"] == 9
    assert a["points"]["line_pt"] == 1.5
    assert peer.consensus([a,deepcopy(a)])["frame_mm"] == [40,20]
    for key,value in (("font","Calibri"),("axes",[2,1]),("frame_mm",[41,20])):
        with pytest.raises(ValueError):
            peer.consensus([a,dict(a,**{key:value})])
    with pytest.raises(ValueError):
        peer.measure(App(), [Layer(),Layer()])
    with pytest.raises(ValueError):
        peer.measure(App(), [Layer()], [0,0,52,25])


def test_no_target_or_duplicate_peer(tmp_path):
    a,c,f = [tmp_path/(v+".opju") for v in "acf"]
    for path in (a,c,f):
        path.write_bytes(b"target" if path == a else b"same")
    for refs in ([a,c], [c,c], [c], [c,f]):
        with pytest.raises(ValueError):
            peer.run(a,tmp_path/"new.opju",refs)
    assert not (tmp_path/"new.opju").exists()


def test_peer_group_colors_read_each_group_and_reject_missing_values():
    from types import SimpleNamespace

    class App:
        def get_lt_str(self, name):
            return "previous"

        def set_lt_str(self, name, value):
            self.bound = value

        def lt_float(self, command):
            if command.startswith("run.LoadOC"):
                return 0
            return self.values[command]

    app = App()
    app.values = {"spi_peer_group_color(0,2,0)": 0x332211,
                  "spi_peer_group_color(0,2,1)": 0x665544,
                  "spi_peer_group_color(1,2,0)": 0x998877,
                  "spi_peer_group_color(1,2,1)": 0xccbbaa}
    plots = [SimpleNamespace(group=g, colorinc=1) for g in [1,2,1,2]]
    assert peer._group_colors(app, plots) == [["#112233","#445566"],["#778899","#AABBCC"]]
    assert app.bound == "previous"
    app.values["spi_peer_group_color(1,2,1)"] = -1
    with pytest.raises(ValueError, match="palette"):
        peer._group_colors(app, plots)


def test_peer_target_requires_real_worksheet(monkeypatch):
    from types import SimpleNamespace
    graph = [SimpleNamespace(plot_list=lambda: [])]
    monkeypatch.setattr(peer,"reopen",lambda *_:graph)
    monkeypatch.setattr(peer,"measure",lambda *_:{})
    with pytest.raises(ValueError, match="worksheet"):
        peer._panel_state(SimpleNamespace(pages=lambda _:[]),Path("embedded.opju"))
