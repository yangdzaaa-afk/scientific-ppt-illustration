# SPDX-License-Identifier: MIT
"""Entry-level checks using new, fictional diagrams. No service or instrument."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from apparatus_map import read_map
from apparatus_workflow import move_request
from scientific_ppt import run_request, plan_request

REDRAW = "请按原图重绘这张装置图，保留管线和流向，做成可编辑 PPT。"
MOVE = "把泵移到右边，保留回流方向，其他别动"


def _parts(path):
    return {s.name: s._element.xml for s in Presentation(path).slides[0].shapes}


def _network(tmp_path):
    # Distinct orientations, a product branch and a return via an oval pump.
    f = tmp_path / "loop.png"
    im = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        pytest.skip("Requires DejaVu Sans")
    for x, y, name in [(150,165,"Feed"),(450,165,"Cell"),(750,165,"Separator"),
                       (1050,165,"Product"),(600,435,"Pump")]:
        fn = draw.ellipse if name=="Pump" else draw.rectangle
        fn((x-105,y-55,x+105,y+55), "#ebeff3", "#26364b", 3)
        draw.text((x,y), name, font=font, anchor="mm", fill="#26364b")
    for path in [[(255,165),(345,165)],[(555,165),(645,165)],[(855,165),(945,165)],
                 [(750,220),(750,435),(705,435)],[(495,435),(450,435),(450,220)]]:
        a,b=path[-2:]
        u,v=[(i>j)-(i<j) for i,j in zip(b,a)]
        x,y=b[0]-2*u,b[1]-2*v
        color = "#0c786b" if len(path)>2 else "#26364b"
        draw.line(path[:-1]+[(x-4*u,y-4*v)], color, 3)
        draw.polygon([(x,y),(x-18*u+8*v,y-18*v-8*u),(x-18*u-8*v,y-18*v+8*u)],color)
    im.save(f)
    return f


@pytest.mark.skipif(not shutil.which("tesseract"), reason="local English OCR not installed")
def test_new_network_move_and_preserve_manual_formatting(tmp_path):
    pytest.importorskip("scipy.ndimage")
    source = _network(tmp_path)
    folder = tmp_path/"draft"
    s = run_request("把这张图照原样复刻成可编辑 PPT",sources=[source],destination=folder)
    assert s["status"]=="succeeded"
    f = folder/"figure.pptx"
    spec = read_map(f)
    assert len(spec["links"])==len(spec["nodes"])==5
    # Observing a triangle is evidence for the graphical direction only.
    assert {e["role"] for e in spec["links"]} == {"directed"}
    assert set(s["artifacts"]["result_1"]["metadata"]["report"]["review"]["direction_only"]) == {
        e["id"] for e in spec["links"]}
    with ZipFile(f) as archive:
        assert not any(n.startswith("ppt/media/") for n in archive.namelist())
    assert spec["sha256"]==sha256(source.read_bytes()).hexdigest()
    old = tmp_path/"hand-edited.pptx"
    deck = Presentation(f)
    shape = next(s for s in deck.slides[0].shapes if s.name=="product")
    shape.fill.fore_color.rgb = RGBColor.from_string("D1ECDA")
    shape.text_frame.paragraphs[0].runs[0].text="Outlet"
    deck.save(old)
    before = old.read_bytes()
    output = tmp_path/"moved.pptx"
    assert plan_request(MOVE, sources=[old])["source_binding"]["mode"]=="apparatus_move"
    result = run_request(MOVE,sources=[old],destination=output)
    assert result["status"]=="succeeded" and old.read_bytes()==before
    info=result["artifacts"]["result_1"]["metadata"]["report"]
    assert info["dx"]>0 and info["dy"]==0
    assert {(e["from"],e["to"]) for e in info["map"]["links"] if e["id"] in info["rerouted"]}=={
        ("separator","pump"),("pump","cell")}
    a,b = _parts(old),_parts(output)
    assert a.keys()==b.keys()
    assert {k for k in a if a[k]!=b[k]}=={"pump",*info["rerouted"]}
    follow = tmp_path/"again"
    assert run_request("Move Pump left 15 px, preserve connections",sources=[output],
                       destination=follow)["status"]=="succeeded"
    assert _parts(follow/"figure.pptx")["product"]==a["product"]


def test_visual_map_fallback_requires_original_and_preserves_leaders(tmp_path,monkeypatch):
    # Reviewed, manually annotated simple raster. The unmarked leader is not a pipe.
    monkeypatch.setenv("PATH","")
    f=tmp_path/"source.png"
    im=Image.new("RGB",(660,400),"white")
    draw=ImageDraw.Draw(im)
    for box in [(50,100,180,190),(420,100,550,190),(50,265,180,325)]:
        draw.rectangle(box,fill="#E7F0F4",outline="#244350",width=2)
    draw.line([(180,145),(420,145)],"#13776A",3)
    draw.polygon([(420,145),(404,138),(404,152)],"#13776A")
    draw.line([(115,190),(115,265)],"#243650",2)
    im.save(f)
    hold=tmp_path/"hold"
    blocked=run_request(REDRAW,sources=[f],destination=hold)
    assert blocked["status"]=="needs_input" and not hold.exists()
    plan=blocked["reference_inspection"]["apparatus_review"]["starter"]
    plan["apparatus_map"].update(nodes=[
        dict(id="supply",box=[50,100,130,90]),dict(id="vessel",box=[420,100,130,90]),
        dict(id="key",box=[50,265,130,60])],
        links=[{"id":"s","from":"supply","to":"vessel","color":"13776A"},
               {"id":"keyline","from":"supply","to":"key","role":"leader"}])
    cfg=tmp_path/"map.json"
    cfg.write_text(json.dumps(plan),encoding="utf-8")
    out=tmp_path/"bound"
    assert plan_request(REDRAW,sources=[f,cfg])["source_binding"]["plan_kind"]=="reviewed apparatus map"
    assert run_request(REDRAW,sources=[f,cfg],destination=out)["status"]=="succeeded"
    assert read_map(out/"figure.pptx")["links"][1]["role"]=="leader"
    changed=tmp_path/"changed.pptx"
    assert run_request("只把“supply”向右移动 30 像素，其他不变",sources=[out/"figure.pptx"],
                       destination=changed)["status"]=="succeeded"
    assert "triangle" not in _parts(changed)["keyline"]
    assert _parts(changed)["vessel"]==_parts(out/"figure.pptx")["vessel"]
    assert _parts(changed)["keyline"]!=_parts(out/"figure.pptx")["keyline"]
    for key,val in [("sha256","0"*64),("width",672),("links",[])]:
        invalid={**plan,"apparatus_map":{**plan["apparatus_map"],key:val}}
        cfg.write_text(json.dumps(invalid),encoding="utf-8")
        assert run_request(REDRAW,sources=[f,cfg],destination=hold)["status"]!="succeeded"
        assert not hold.exists()


@pytest.mark.parametrize("text",["不要把泵移到右边","怎么把泵移到右边","举例：把泵向右移","Move Pump right and erase line",
                                 "把泵移到右边，顺便反转流向","只检查，不要移动","把泵向右移 1 cm","把泵和阀移到右边"])
def test_do_not_infer_permissions_or_units(text):
    assert not move_request(text)


def test_undirected_connection_is_not_a_leader_or_a_current(tmp_path):
    from apparatus_map import build_map, move_part
    spec = dict(schema="apparatus-map-v1", sha256="f"*64, width=540, height=220,
                nodes=[dict(id="l", box=[40, 75, 120, 60]), dict(id="r", box=[375, 75, 120, 60])],
                links=[{"id":"join", "from":"l", "to":"r", "role":"association"}])
    a, b = tmp_path/"initial.pptx", tmp_path/"moved.pptx"
    build_map(spec, a)
    move_part(a, b, target="r", dx=18, dy=0)
    for deck in (a, b):
        assert read_map(deck)["links"][0]["role"] == "association"
        assert "triangle" not in _parts(deck)["join"]
