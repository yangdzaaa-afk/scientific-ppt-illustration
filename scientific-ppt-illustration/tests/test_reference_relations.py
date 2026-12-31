# SPDX-License-Identifier: MIT
import json
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile

from lxml import etree as ET
from PIL import Image
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from edit_native import N, _shapes, patch_pptx
from reference_reconstruction import build, inspect_reference, plan
from reference_update import refresh


def request(folder):
    image = folder / "space.png"
    Image.new("RGB", (960, 500), "white").save(image)
    nodes = [dict(id=name, kind="sphere", role=role, fill="43758B", box_px=[x, y, 60, 60])
             for name, role, x, y in (("left", "solution", 55, 170), ("site", "active_site", 440, 170),
                                      ("right", "solution", 850, 170), ("e", "electron_donor", 194, 380),
                                      ("p", "proton_donor", 730, 380))]
    labels = [dict(id="condition", kind="label", anchor_id="feed", relation_field="condition", size_pt=11),
              dict(id="site-name", kind="label", anchor_id="site", text="Site", size_pt=10)]
    # This tests an explicitly designed native gradient trail on a blank coordinate sheet.
    spec = dict(source=image.name, sha256=inspect_reference(image)["sha256"], width_mm=178, visual_review=False,
                style_policy={"mode":"enhance","requested_change":"Add the illustrated transport and diffusion trails"},
                objects=nodes+labels, relations=[
                    dict(id="feed", type="adsorption", source="left", target="site", step="1",
                         condition="Binding", bend=-.38, trail=dict(width_px=28)),
                    dict(id="release", type="desorption", source="site", target="right", step="3",
                         condition="Release", bend=-.35, trail=dict(width_px=24, mode="diffusion")),
                    dict(id="electron", type="electron_transfer", source="e", target="site", step="2"),
                    dict(id="proton", type="proton_transfer", source="p", target="site", step="2")])
    config = folder/"input.json"
    config.write_text(json.dumps(spec))
    return config


def contents(path):
    with ZipFile(path) as package:
        assert package.testzip() is None
        root = ET.fromstring(package.read("ppt/slides/slide1.xml"))
        return {row["metadata"]["id"]: (row, node) for row, node in _shapes(root)}


def test_links_trails_and_two_local_revisions(tmp_path):
    config = request(tmp_path)
    report = build(config, tmp_path/"a")
    original = tmp_path/"a/figure.pptx"
    scene = report["scene"]
    assert scene["mechanism"]["electron_proton_steps"] == [
        dict(step="2", electrons=["electron"], protons=["proton"], shared_targets=["site"])]
    assert set(scene["mechanism"]["junctions"]["site"]) == {"feed", "electron", "proton"}
    before = contents(original)
    assert before["condition"][0]["metadata"]["relation_field"] == "condition"
    assert before["feed/trail/core"][0]["metadata"]["trail_for"] == "feed"
    assert before["release/trail/core"][1].find(".//a:gradFill", N) is not None
    assert before["feed/trail/halo"][1].find(".//a:quadBezTo", N) is not None
    report2 = refresh(original, report, {"move_px": {"left": [20, 20]}}, tmp_path/"b")
    assert report2["refresh"]["routed"] == ["feed"]
    edited = tmp_path/"b/figure.pptx"
    after = contents(edited)
    for key in ("site", "release", "proton", "electron", "release/trail/core"):
        assert ET.tostring(before[key][1]) == ET.tostring(after[key][1])
    for key in ("feed", "feed/trail/core", "condition"):
        assert before[key][0]["bounds_emu"] != after[key][0]["bounds_emu"]
    report3 = refresh(edited, report2, {"relations": {"feed": {"condition": "H₂O"}}}, tmp_path/"c")
    latest = contents(tmp_path/"c/figure.pptx")
    assert report3["refresh"]["routed"] == []
    assert set(report3["refresh"]["changed"]) == {"feed", "condition"}
    assert latest["condition"][1].xpath(".//a:rPr[@baseline='-25000']", namespaces=N)
    assert latest["feed"][0]["metadata"]["relation"]["condition"] == "H₂O"
    assert sha256(original.read_bytes()).hexdigest() == report["figure_sha256"]


def test_manual_label_and_recolor_survive_and_manual_path_conflict_stops(tmp_path):
    report = build(request(tmp_path), tmp_path/"a")
    manual = tmp_path/"manual.pptx"
    patch_pptx(tmp_path/"a/figure.pptx", manual, [
        dict(slide=1, semantic_id="site-name", move_mm=[0, -6]),
        dict(slide=1, semantic_id="proton", line_rgb="119911")])
    changes = dict(move_px={"site": [5, 15]}, expected_sha256=sha256(manual.read_bytes()).hexdigest())
    edited = refresh(manual, report, changes, tmp_path/"b")
    assert "site-name" in edited["refresh"]["pinned_labels"]
    result = contents(tmp_path/"b/figure.pptx")
    assert ET.tostring(result["site-name"][1]) == ET.tostring(contents(manual)["site-name"][1])
    assert result["proton"][0]["line"]["rgb"] == "119911"
    modified = tmp_path/"handle.pptx"
    from office_zip import rewrite
    with ZipFile(manual) as src:
        xml = ET.fromstring(src.read("ppt/slides/slide1.xml"))
        path = next(node for row, node in _shapes(xml) if row["metadata"]["id"] == "feed")
        path.find(".//a:quadBezTo/a:pt", N).set("x", "12345")
        rewrite(src, modified, {"ppt/slides/slide1.xml": ET.tostring(xml)})
    with pytest.raises(ValueError, match="manually edited"):
        refresh(modified, report, dict(changes, expected_sha256=sha256(modified.read_bytes()).hexdigest()), tmp_path/"c")
    assert not (tmp_path/"c").exists()


@pytest.mark.parametrize("changes", [dict(trail={"width_px": -1}), dict(type="proton_transfer"),
                                     dict(bend=1.1), dict(trail={"width_px": True})])
def test_bad_trails_do_not_publish(tmp_path, changes):
    cfg = request(tmp_path)
    spec = json.loads(cfg.read_text())
    spec["relations"][0].update(changes)
    cfg.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        build(cfg, tmp_path/"out")
    assert not (tmp_path/"out").exists()


def test_direction_conflict_visible_before_styling_and_in_short_delivery(tmp_path):
    from scientific_ppt import plan_request, run_request, _brief_result
    from pptx import Presentation

    picture = tmp_path / "two.png"
    img = Image.new("RGB", (800, 300), "white")
    from PIL import ImageDraw
    pen = ImageDraw.Draw(img)
    for x in (60, 630):
        pen.ellipse((x, 95, x+110, 205), fill="#346D78")
    pen.line((188, 150, 612, 150), "#234859", 4)
    pen.polygon(((612, 150), (593, 142), (593, 158)), fill="#234859")
    img.save(picture)
    spec = dict(source=picture.name, sha256=sha256(picture.read_bytes()).hexdigest(),
                objects=[dict(id=name, kind="ellipse", box_px=[x, 95, 110, 110], role=role, fill="346D78")
                         for name, x, role in (("A",60,"electron_acceptor"), ("B",630,"electron_donor"))],
                relations=[dict(id="transfer", type="electron_transfer", source="A", target="B")],
                width_mm=150, visual_review=False)
    cfg = tmp_path/"drawing.json"
    cfg.write_text(json.dumps(spec))
    args = dict(sources=[picture, cfg])
    request_text = "按这张参考图原样重建为可编辑原生PPT"
    review = plan_request(request_text, **args)["source_binding"]["relation_review"]
    assert review["review"][0]["risk"] == "check_transfer_direction"
    assert review["review"][0]["roles"] == ["electron_acceptor", "electron_donor"]
    assert not list(tmp_path.glob("*.pptx"))
    out = tmp_path/"candidate"
    receipt = _brief_result(run_request(request_text, **args, destination=out))
    assert receipt["result"]["metadata"]["report"]["relation_review"] == review
    # Report, do not silently reverse a faithfully copied arrow.
    row, path = contents(out/"figure.pptx")["transfer"]
    assert row["metadata"]["relation"]["source"] == "A"
    assert path.find(".//a:tailEnd", N).get("type") == "triangle"
    assert len(Presentation(out/"figure.pptx").slides) == 1


def test_same_geometry_different_claims():
    from reference_relations import review_declared
    nodes = [{"id":"A"}, {"id":"B"}]
    edges = [dict(id="link", source="A", target="B", type="association"),
             dict(id="other", source="B", target="A", type="association")]
    spec = {"objects": nodes, "relations": edges}
    review = review_declared(spec)
    assert review["undirected"] == 2 and not review["directed"] and "review" not in review
    for edge in edges:
        edge["type"] = "transport"
    assert review_declared(spec)["review"][0]["ids"] == ["link", "other"]
    for edge, carrier in zip(edges, ["electron_transfer", "proton_transfer"]):
        edge.update(type=carrier, step="I", source="A", target="B")
    assert review_declared(spec)["cooccurrence"]["steps"] == ["I"]
    edges[1]["step"] = "II"
    assert "cooccurrence" not in review_declared(spec)


def test_generic_improvement_does_not_publish_a_literal_trace(tmp_path):
    from scientific_ppt import plan_request, run_request
    image = Image.new("RGB", (440, 280), "white")
    image.paste("#1C5866", (60, 90, 135, 170))
    image.paste("#CA9B52", (240, 90, 315, 170))
    ref = tmp_path/"source.png"
    image.save(ref)
    out = tmp_path/"unreviewed"
    result = run_request("把这张图美化一下", sources=[ref], destination=out)
    assert result["status"] == "needs_input" and not out.exists()
    packet = result["reference_inspection"]
    assert "design_review" in packet and "review_enhancement_request" not in packet
    for prompt in ("美化一下这张图", "请帮我优化一下这幅科研图"):
        assert plan_request(prompt, sources=[ref])["reference_inspection"]["design_review"]
    for prompt in ("不要美化这张图", "只检查，不要改", "按参考图原样重绘成可编辑 PPT"):
        assert "design_review" not in plan_request(prompt, sources=[ref]).get("reference_inspection", {})
    assert run_request("按参考图原样重绘成可编辑 PPT", sources=[ref], destination=out)["status"] == "succeeded"
