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


@pytest.mark.parametrize("revision", [False, True])
@pytest.mark.parametrize("corrupt, expected", [(False, "applied"), (True, "retained_original")])
def test_real_export_protocol_moves_overlays_or_rolls_back(monkeypatch, tmp_path, corrupt, expected, revision):
    import powerpoint_visual_review as host
    import office_session
    request = fixture(tmp_path, preview_layout=True, visual_review=not revision)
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
    if revision:
        from reference_update import refresh
        base = build(request, tmp_path/"base")
        source = tmp_path/"base/figure.pptx"
        result = refresh(source, base, {"move_px": {"left": [-6, 0]}, "visual_review": True},
                         tmp_path/"built")
        assert sha256(source.read_bytes()).hexdigest() == base["figure_sha256"]
        assert set(result["quality_gate"]["label_feedback"]["scope"]) == {"cap", "flow"}
        assert set(result["refresh"]["changed"]) <= {"left", "cap", "flow"}
        for name in ("fixed", "right"):
            def node(path):
                return next(s._element.xml for s in Presentation(path).slides[0].shapes if s.name == name)
            assert node(source) == node(tmp_path/"built/figure.pptx")
    else:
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


def test_exported_ink_changes_the_decision_in_one_session(monkeypatch,tmp_path):
    from contextlib import contextmanager
    import office_session
    import powerpoint_visual_review as host

    cfg = fixture(tmp_path,composition={"movable":["left","right"],"preview_count":3})
    spec = json.loads(cfg.read_text())
    spec["objects"] = spec["objects"][:2]
    cfg.write_text(json.dumps(spec))
    calls, lifetime = [], []
    app = object()
    @contextmanager
    def owned():
        lifetime.append("entered")
        yield app
        lifetime.append("left")

    def render(active, source, saved, folder, result):
        assert active is app
        calls.append(source)
        picture = Image.new("RGB",(800,480),"white")
        if result.pop("_isolate", ()):
            picture.save(folder.parent/"underlay.png")
            result["underlay_export"] = "pass"
        draw=ImageDraw.Draw(picture)
        # Simulate uneven visual mass in the geometry winner while preserving
        # the same objects. The selected report must follow the export.
        cx = 400 if len(calls)==2 else 105
        draw.ellipse((cx-50,190,cx+50,290),fill="#228899")
        picture.save(folder/"page-1.png")
        (folder/"visual-export.pdf").write_bytes(b"%PDF-1.5\n%%EOF")
        result.update(powerpoint_reopen="pass",visual_export="pass",pdf_export="pass",slides_after=[5])

    monkeypatch.setattr(office_session,"powerpoint_session",owned)
    monkeypatch.setattr(host,"_roundtrip",render)
    decision=plan(cfg)["scene"]["composition"]
    assert decision["selection_basis"]=="geometry_pending_powerpoint"
    report=build(cfg,tmp_path/"out")
    chosen=report["scene"]["composition"]
    assert len(calls)==3 and lifetime==["entered","left"]
    assert chosen["geometry_selected"]==decision["selected"]!=chosen["selected"]
    assert chosen["previews"][1]["name"]==chosen["selected"]
    assert chosen["previews"][1]["preview_sha256"]==sha256((tmp_path/"out/review/page-1.png").read_bytes()).hexdigest()
    assert json.loads((tmp_path/"out/reconstruction.json").read_text("utf8"))["scene"]["composition"]==chosen
    assert len(list(tmp_path.rglob("*.pptx")))==1


@pytest.mark.parametrize("options",[
    {"preview_count":0}, {"preview_count":True}, {"preview_count":6},
    {"preview_count":2,"select":"original"},
])
def test_invalid_preview_requests_never_launch_office(tmp_path,options):
    request=fixture(tmp_path,composition=dict(options,movable=["left","right"]))
    with pytest.raises(ValueError,match="preview"):
        build(request,tmp_path/"out")
    assert not (tmp_path/"out").exists()


def test_curve_envelope_does_not_exempt_its_entire_bounding_rectangle():
    from preview_layout import _verified
    first=Image.new("RGB",(300,200),"white")
    second=first.copy()
    background=first.copy()
    old={"relations":[{"id":"flow","path_px":[["M",20,160],["L",280,160]]}]}
    new={"relations":[{"id":"flow","path_px":[["M",20,160],["Q",150,10,280,160]]}]}
    ImageDraw.Draw(first).line(list(_shaft(old["relations"][0]["path_px"]).coords),fill="black",width=2)
    ImageDraw.Draw(second).line(list(_shaft(new["relations"][0]["path_px"]).coords),fill="black",width=2)
    args=(first,second,background,(old,new),{"flow"},[0,0,300,200],1)
    assert _verified(*args)
    second.putpixel((150,120),(60,110,220))
    assert not _verified(*args)


@pytest.mark.parametrize("source, target, corner", [
    ((10, 90), (230, 90), (211, 99)),
    ((230, 90), (10, 90), (29, 81)),
    ((90, 160), (90, 20), (99, 39)),
])
def test_default_powerpoint_triangle_tangent_and_association(source, target, corner):
    from preview_layout import _areas
    scene = {"relations": [{"id": "flow", "width_pt": 4, "type": "transport",
                            "path_px": [["M", *source], ["L", *target]]}]}

    def covered(point):
        _, _, (left, top, right, bottom), mask = next(
            _areas(scene, [0, 0, 250, 200], (250, 200), 1, clearance=3))
        x, y = point
        return left <= x < right and top <= y < bottom and mask.getpixel((x-left, y-top))

    assert covered(corner)
    assert not covered((130, 104))
    scene["relations"][0]["type"] = "association"
    assert not covered(corner)


@pytest.mark.parametrize("review", [False, "false", 1])
def test_preview_ranking_requires_explicit_host_review(monkeypatch, tmp_path, review):
    import office_session
    monkeypatch.setattr(office_session, "powerpoint_session", lambda: pytest.fail("unexpected host"))
    cfg = fixture(tmp_path, visual_review=review, composition={"movable": ["left"], "preview_count": 3})
    with pytest.raises(ValueError, match="visual_review"):
        build(cfg, tmp_path/"out")
    assert not (tmp_path/"out").exists()


def test_failed_or_empty_candidate_previews_do_not_publish(monkeypatch, tmp_path):
    import office_session
    import powerpoint_visual_review as host

    cfg = fixture(tmp_path, composition={"movable": ["left", "right"], "preview_count": 3})
    monkeypatch.setattr(office_session, "powerpoint_session", lambda: nullcontext(object()))
    calls = []

    def export(app, source, saved, folder, result):
        calls.append(source)
        if len(calls) == 1:
            raise RuntimeError("test export failed")
        image = Image.new("RGB", (800, 480), "white")
        if len(calls) == 3:
            image.save(folder.parent/"underlay.png")
            result["underlay_export"] = "pass"
        if len(calls) == 2:
            result["underlay_error"] = "test missing background"
            ImageDraw.Draw(image).rectangle((300, 200, 500, 280), fill="navy")
        image.save(folder/"page-1.png")
        result.update(powerpoint_reopen="pass", visual_export="pass", pdf_export="pass", slides_after=[5])

    monkeypatch.setattr(host, "_roundtrip", export)
    with pytest.raises(ValueError, match="test export failed.*test missing background.*foreground"):
        build(cfg, tmp_path/"out")
    assert len(calls) == 3
    assert not list(tmp_path.rglob("*.pptx"))
    assert not (tmp_path/"out").exists()


def test_bad_sphere_fails_before_office_or_any_publication(monkeypatch, tmp_path):
    import office_session
    monkeypatch.setattr(office_session, "powerpoint_session", lambda: pytest.fail("unexpected host"))
    cfg = fixture(tmp_path, composition={"movable": ["left", "right"], "preview_count": 3})
    spec = json.loads(cfg.read_text())
    spec["objects"][0]["box_px"][3] = 60
    cfg.write_text(json.dumps(spec))
    with pytest.raises(ValueError, match="square"):
        build(cfg, tmp_path/"out")
    assert not list(tmp_path.rglob("*.pptx"))
