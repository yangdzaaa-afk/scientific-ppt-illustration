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
