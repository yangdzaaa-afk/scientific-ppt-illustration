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
