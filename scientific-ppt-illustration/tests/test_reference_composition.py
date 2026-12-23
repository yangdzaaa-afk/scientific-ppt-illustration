# SPDX-License-Identifier: MIT
"""Composition regression cases use schematic masks, never measured data."""
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import sys

from PIL import Image, ImageDraw
from pptx import Presentation
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from reference_reconstruction import inspect_reference, plan, build
from reference_update import _shaft


def fixture(folder, **extra):
    image = folder/"bounds.png"
    Image.new("RGB", (800, 480), "white").save(image)
    request = folder/"scene.json"
    spec = dict(source=image.name, sha256=inspect_reference(image)["sha256"], width_mm=160,
                objects=[dict(id="left", kind="sphere", box_px=[50, 201, 78, 78], fill="287A82"),
                         dict(id="right", kind="sphere", box_px=[672, 201, 78, 78], fill="287A82"),
                         dict(id="cap", kind="label", anchor_id="flow", text="Flow", size_pt=10),
                         dict(id="fixed", kind="label", text="Inlet", box_px=[46, 145, 90, 40], size_pt=10)],
                relations=[dict(id="flow", type="transport", source="left", target="right")],
                visual_review=True)
    spec.update(extra)
    request.write_text(json.dumps(spec))
    return request


def test_multiple_compositions_ranked_without_moving_the_fixed_text(tmp_path):
    request = fixture(tmp_path, visual_review=False, composition=dict(movable=["left", "right"]))
    spec = json.loads(request.read_text())
    for row in spec["objects"][:2]:
        row["box_px"][1] = 352
    request.write_text(json.dumps(spec))
    preview = plan(request)["scene"]["composition"]
    report = build(request, tmp_path/"out")
    assert preview == report["scene"]["composition"]
    viable = [r for r in preview["candidates"] if "cost" in r]
    assert len(viable) >= 3
    assert min(viable, key=lambda r: r["cost"])["name"] == preview["selected"] != "original"
    assert {r["annotation"]["id"] for r in report["objects"]} == {"left", "right", "cap", "fixed", "flow"}
    assert report["objects"][3]["annotation"]["box_px"] == spec["objects"][3]["box_px"]
    spec["composition"]["select"] = "original"
    request.write_text(json.dumps(spec))
    assert plan(request)["scene"]["composition"]["selected"] == "original"
    spec["composition"]["movable"] = ["fixed"]
    request.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="free"):
        plan(request)


@pytest.mark.parametrize("corrupt, expected", [(False, "applied"), (True, "retained_original")])
def test_real_export_protocol_moves_overlays_or_rolls_back(monkeypatch, tmp_path, corrupt, expected):
    import powerpoint_visual_review as host
    import office_session
    request = fixture(tmp_path, preview_layout=True)
    calls = []

    def export(app, source, saved, folder, result):
        deck = Presentation(source)
        slide = deck.slides[0]
        nodes = {s.name: s for s in slide.shapes}
        calls.append(source.name)
        background = Image.new("RGB", (800, 480), "white")
        ImageDraw.Draw(background).rectangle((340, 167, 460, 290), "#253146")
        if result.pop("_isolate", ()):
            background.save(folder.parent/"underlay.png")
        draw = ImageDraw.Draw(background)
        scale = 800/deck.slide_width
        label = nodes["cap"]
        x, y = label.left*scale, label.top*scale
        draw.rectangle((x+5, y+6, x+35, y+15), "#112721")
        shape = nodes["flow"]
        points = [(shape.left*scale+int(pt.get("x"))/1000*800*10160/deck.slide_width,
                   shape.top*scale+int(pt.get("y"))/1000*800*10160/deck.slide_width)
                  for pt in shape._element.xpath(".//a:path/a:moveTo/a:pt|.//a:path/a:quadBezTo/a:pt|.//a:path/a:lnTo/a:pt")]
        route = _shaft([["M", *points[0]], ["Q" if len(points) == 3 else "L", *sum(points[1:], ())]])
        draw.line(list(route.coords), fill="#336070", width=2)
        if corrupt and len(calls) == 2:
            draw.point((0, 0), fill="black")
        background.save(folder/"page-1.png")
        result.update(powerpoint_reopen="pass", visual_export="pass", pdf_export="pass", slides_after=[5])

    monkeypatch.setattr(office_session, "powerpoint_session", lambda: nullcontext(None))
    monkeypatch.setattr(host, "_roundtrip", export)
    result = build(request, tmp_path/"built")
    assert len(calls) == 2, result["powerpoint_review"]
    feedback = result["quality_gate"]["label_feedback"]
    assert feedback["status"] == expected, result["powerpoint_review"]
    assert {i["id"] for i in feedback["layout"]["before"]} == {"cap", "flow"}
    assert not feedback["layout"]["after"]
    assert result["scene"]["relations"][0]["path_px"][1][0] == ("L" if corrupt else "Q")
    output = tmp_path/"built/figure.pptx"
    assert result["figure_sha256"] == sha256(output.read_bytes()).hexdigest()
    assert not list((tmp_path/"built").rglob("underlay.png"))
