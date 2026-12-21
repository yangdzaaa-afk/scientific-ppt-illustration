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
