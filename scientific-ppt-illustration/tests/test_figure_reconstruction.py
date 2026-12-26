# SPDX-License-Identifier: MIT
"""Verify schematic coordinates, retained attribution and native editability."""

import json
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from edit_native import patch_pptx, read_inventory
from figure_reconstruction import describe, reconstruct


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "reference.png"
    Image.new("RGB", (200, 120), "white").save(path)
    return {
        "source": path.name,
        "sha256": describe(path.read_bytes())["sha256"],
        "region_px": [10, 10, 180, 90],
        "width_mm": 90,
        "objects": [
            {
                "id": "cell",
                "kind": "rect",
                "box_px": [10, 10, 180, 90],
                "stroke": "315965",
                "width_pt": 0.8,
            },
            {
                "id": "site",
                "kind": "ellipse",
                "role": "catalyst",
                "box_px": [20, 20, 20, 20],
                "fill": "EE9202",
            },
            {
                "id": "flow",
                "kind": "path",
                "path_px": [["M", 45, 30], ["Q", 80, 36, 100, 30]],
                "arrow": True,
                "stroke": "315965",
            },
            {
                "id": "product",
                "kind": "label",
                "box_px": [100, 10, 70, 40],
                "text": "H_{2}O_{2}",
                "size_pt": 10,
                "bold": True,
            },
        ],
    }


def run(tmp_path, spec):
    config = tmp_path / "request.json"
    config.write_text(json.dumps(spec), "utf-8")
    return reconstruct(config, tmp_path / "result")


@pytest.mark.parametrize("segment,tag", [
    (["Q", 100, 120, 180, 60], "quadBezTo"),
    (["C", 40, 110, 160, 110, 180, 60], "cubicBezTo"),
])
def test_visible_curve_with_external_controls_stays_one_editable_path(tmp_path, source, segment, tag):
    from figure_reconstruction import _bounded_path
    path = [["M", 20, 60], segment]
    split, box = _bounded_path(path, source["region_px"])
    assert len(split) == 3
    assert split[1][-2:] == [100, 90 if tag == "quadBezTo" else 97.5]
    assert box[1] + box[3] <= 100
    source["objects"] = [dict(id="shell", kind="path", path_px=path,
                              stroke="636363", line_join="miter")]
    run(tmp_path, source)
    shapes = Presentation(tmp_path/"result/figure.pptx").slides[0].shapes
    assert len(shapes) == 1
    xml = shapes[0]._element.xml
    assert xml.count("<a:"+tag) == 2 and '<a:miter lim="400000"' in xml
    assert len(path) == 2


@pytest.mark.parametrize("segment", [
    ["Q", 100, 144, 180, 60], ["C", 40, 200, 160, 60, 180, 60],
    ["L", 191, 40], ["Q", 80, 50, 160, 101],
])
def test_actual_outside_curve_or_endpoint_is_rejected(tmp_path, source, segment):
    source["objects"][2]["path_px"] = [["M", 20, 60], segment]
    with pytest.raises(ValueError, match="Path outside"):
        run(tmp_path, source)
    assert not (tmp_path/"result/figure.pptx").exists()


def test_path_join_requires_stroke_and_supported_choice(tmp_path, source):
    source["objects"][2]["line_join"] = "spline"
    with pytest.raises(ValueError, match="line_join"):
        run(tmp_path, source)
    source["objects"][2] = dict(id="tri", kind="path", fill="AAAAAA", line_join="round",
                                path_px=[["M",20,20],["L",30,20],["L",30,40],["Z"]])
    with pytest.raises(ValueError, match="line_join"):
        run(tmp_path, source)


@pytest.mark.parametrize("embed", [False, True])
def test_build_and_revise(tmp_path, source, embed):
    old = (tmp_path / "reference.png").read_bytes()
    report = run(tmp_path, dict(source, embed_reference=embed))
    figure = tmp_path / "result/figure.pptx"
    assert (
        json.loads((figure.parent / "reconstruction.json").read_text("utf-8")) == report
    )
    assert report["objects"][1]["bounds_emu"] == [180000, 180000, 360000, 360000]
    ppt = Presentation(figure)
    assert len(ppt.slides) == 1 + embed
    if embed:
        assert ppt.slides[1]._element.get("show") == "0"
        image = ppt.slides[1].shapes[0]
        assert image.image.blob == old
        assert image.crop_left == 0.05
        assert image.crop_bottom == pytest.approx(1 / 6, abs=0.00001)
    assert len(ppt.slides[0].shapes) == 4
    with ZipFile(figure) as z:
        assert any(n.startswith("ppt/media/") for n in z.namelist()) == embed
        xml = z.read("ppt/slides/slide1.xml")
        assert b"<p:pic" not in xml
        assert b"quadBezTo" in xml and b"tailEnd" in xml
        assert xml.count(b'baseline="-25000"') == 2
    revised = tmp_path / "revised.pptx"
    patch_pptx(
        figure, revised, [{"slide": 1, "semantic_id": "site", "fill_rgb": "995512"}]
    )
    rows = read_inventory(revised)["slides"][0]["shapes"]
    assert rows[1]["fill"]["rgb"] == "995512"
    assert rows[1]["metadata"]["source_sha256"] == source["sha256"]
    assert rows[1]["metadata"]["source_box_px"] == [20, 20, 20, 20]
    assert (tmp_path / "reference.png").read_bytes() == old
    with pytest.raises(FileExistsError):
        run(tmp_path, source)


@pytest.mark.parametrize(
    "change",
    [
        {"sha256": "bad"},
        {"region_px": [0, 0, 199, 125]},
        {"objects": [{"kind": "data", "id": "guessed"}]},
        {
            "objects": [
                {
                    "kind": "label",
                    "id": "bad",
                    "text": "H_{2",
                    "box_px": [20, 20, 25, 25],
                    "size_pt": 9,
                }
            ]
        },
        {
            "objects": [
                {
                    "kind": "path",
                    "id": "bad",
                    "path_px": [["M", 20, 20], ["L", 220, 30]],
                    "stroke": "123456",
                }
            ]
        },
        {
            "objects": [
                {
                    "kind": "rect",
                    "id": "bad",
                    "fill": "112233",
                    "box_px": [20, 20, 30, 30],
                }
            ]
            * 2
        },
        {"objects": []},
    ],
)
def test_no_unapproved_output(tmp_path, source, change):
    source.update(change)
    with pytest.raises(ValueError):
        run(tmp_path, source)
    assert not (tmp_path / "result").exists()

def test_reviewed_components_native_order_and_labels(tmp_path, source):
    from scientific_ppt import run_request
    from reference_reconstruction import assess
    src = tmp_path/source["source"]
    raw = src.read_bytes()
    source["objects"][-1]["text"] = "Anode"
    source["component_groups"] = [{"name": "Transport", "members": ["product", "flow"]}]
    source["required_labels"] = {"product": "Anode"}
    config = tmp_path/"reviewed.json"
    config.write_text(json.dumps(source), "utf8")
    output = tmp_path/"new"
    result = run_request("按原图复刻成原生可编辑 PPT，按确认的组件分组并核对关键标签",
                         sources=[src, config], destination=output, brief=True)
    assert result["status"] == "succeeded", result
    deck = output/"figure.pptx"
    shapes = Presentation(deck).slides[0].shapes
    assert [s.name for s in shapes] == ["cell", "site", "Transport"]
    assert [s.name for s in shapes[-1].shapes] == ["flow", "product"]
    assert assess(deck)["native_labels"]["verified_ids"] == ["product"]
    with pytest.raises(ValueError, match="Required native label"):
        assess(deck, required_labels={"site": "Anode"})
    assert src.read_bytes() == raw


@pytest.mark.parametrize("groups", [
    [("x", ["cell", "product"])], [("x", ["cell", "cell"])],
    [("x", ["flow", "typo"])], [("flow", ["cell", "site"])],
    [("x", ["cell", "site"]), ("y", ["site", "flow"])],
    [("x", ["cell", "site"]), ("x", ["flow", "product"])],
    [("x", ["cell", "site"]), ("y", ["x", "flow"])],
])
def test_unsafe_component_plan_is_atomic(tmp_path, source, groups):
    source["component_groups"] = [dict(name=k, members=v) for k,v in groups]
    with pytest.raises(ValueError, match="component|contiguous"):
        run(tmp_path, source)
    assert not (tmp_path/"result").exists()


@pytest.mark.parametrize("labels", [{"gone": "Anode"}, {"product": "Anode"}, {}, [], {"product": ""}])
def test_required_native_text_blocks_delivery(tmp_path, source, labels):
    source["required_labels"] = labels
    with pytest.raises(ValueError, match="label"):
        run(tmp_path, source)
    assert not (tmp_path/"result").exists()
