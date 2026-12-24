# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from panel_delivery import build


def recipe(folder, **data):
    source = folder / "recipe.json"
    source.write_text(json.dumps(data))
    return source


def test_neb_and_matrix_are_editable(tmp_path):
    (tmp_path / "e.csv").write_text("path,E\n0,2\n0.4,5\n2,0\n")
    (tmp_path / "d.csv").write_text("a,b,c\n0,0,2\n1,0,1\n1,1,4\n0,1,3\n")
    src = recipe(
        tmp_path,
        jobs=[
            {
                "id": "trajectory",
                "mode": "neb",
                "source": "e.csv",
                "coordinate": "path",
                "energy_eV": "E",
            },
            {
                "id": "map",
                "mode": "descriptor",
                "source": "d.csv",
                "axes": ["X (nm)", "Y (nm)"],
                "x": "a",
                "y": "b",
                "z": "c",
                "quantity": "Current",
                "unit": "mA",
            },
        ],
    )
    before = src.read_bytes()
    out = tmp_path / "bundle"
    result = build("field_panels", src, out)
    assert result == json.loads((out / "assembly.json").read_text())
    assert result["slides"] == 2 and result["host_started"] is False
    assert src.read_bytes() == before and (out / "panels/fields.json").is_file()
    deck = Presentation(out / "figures.pptx")
    chart = deck.slides[0].shapes[0].chart
    assert list(chart.series[0].values) == [0, 3, -2]
    assert chart.value_axis.axis_title.text_frame.text == "Relative energy (eV)"
    from pptx.enum.chart import XL_AXIS_CROSSES, XL_TICK_LABEL_POSITION
    assert chart.category_axis.crosses == XL_AXIS_CROSSES.MINIMUM
    assert chart.category_axis.tick_label_position == XL_TICK_LABEL_POSITION.LOW
    with ZipFile(out / "figures.pptx") as archive:
        assert any(name.endswith(".xlsx") for name in archive.namelist())
        assert b"0.4" in archive.read("ppt/charts/chart1.xml")
    assert deck.slides[1].shapes[0].text == "Current (mA)"
    assert len(deck.slides[1].shapes[1].shapes) >= 4
    old = (out / "figures.pptx").read_bytes()
    with pytest.raises(FileExistsError):
        build("field_panels", src, out)
    assert (out / "figures.pptx").read_bytes() == old


def test_micrograph_overview_and_measurements(tmp_path):
    Image.fromarray(np.arange(48 * 50, dtype=np.uint16).reshape(48, 50)).save(
        tmp_path / "source.tif"
    )
    src = recipe(
        tmp_path,
        mode="profile",
        source="source.tif",
        roi=[6, 5, 32, 32],
        paths=[
            {"name": "A", "start": [8, 21], "end": [34, 21], "color": "#0E7655"},
            {"name": "B", "start": [23, 32], "end": [23, 9]},
        ],
        step=0.2,
        unit="nm",
    )
    out = tmp_path / "new"
    build("microscopy", src, out)
    slides = Presentation(out / "figures.pptx").slides
    assert len(slides) == 2
    assert (out / "panels/measurements.json").is_file()
    chart = slides[1].shapes[0].chart
    assert [len(s.values) for s in chart.series] == [27, 24]
    assert chart.category_axis.axis_title.text_frame.text == "Distance (nm)"
    assert str(chart.series[0].format.line.color.rgb) == "0E7655"


def test_micrograph_preserves_original_deck(tmp_path):
    Image.new("L", (160, 100)).save(tmp_path / "sample.png")
    src = recipe(tmp_path, source="sample.png", step=0.1, unit="nm")
    out = tmp_path / "bundle"
    report = build("microscopy", src, out, allow_host=True)
    assert report["panels"] == ["overview"] and not report["host_started"]
    assert (out / "figures.pptx").read_bytes() == (
        out / "panels/microscopy.pptx"
    ).read_bytes()


def test_render_has_separate_caption_and_can_be_rebuilt(tmp_path):
    src = recipe(
        tmp_path,
        width=320,
        height=260,
        layers=[
            {
                "kind": "atoms",
                "atoms": [
                    {"key": "O", "xyz": [0, 0, 0], "radius": 0.2, "color": "AA1122"}
                ],
            }
        ],
        title="Single site",
        caption="O",
    )
    out = tmp_path / "bundle"
    result = build("rendered_3d_scene", src, out)
    assert result["slides"] == 1
    assert json.loads((out / "panels/scene.json").read_text()) == json.loads(
        src.read_text()
    )
    shapes = Presentation(out / "figures.pptx").slides[0].shapes
    assert shapes[0].image.blob == (out / "panels/scene.png").read_bytes()
    assert shapes[1].text == "Single site" and shapes[2].text == "O"


def test_origin_failure_does_not_publish(tmp_path, monkeypatch):
    import origin_figures

    def reject(source, dest):
        assert source.name == "compose.json"
        dest.mkdir()
        (dest / "figures.pptx").write_bytes(b"partial")
        raise RuntimeError("rejected")

    monkeypatch.setattr(origin_figures, "build", reject)
    (tmp_path / "e.csv").write_text("path,E\n0,2\n0.4,5\n2,0\n")
    src = recipe(
        tmp_path,
        jobs=[
            {
                "id": "tr",
                "mode": "neb",
                "source": "e.csv",
                "coordinate": "path",
                "energy_eV": "E",
            }
        ],
    )
    with pytest.raises(RuntimeError, match="rejected"):
        build("field_panels", src, tmp_path / "out", allow_host=True)
    assert set(tmp_path.iterdir()) == {src, tmp_path / "e.csv"}


def test_afm_matrix_fits_narrow_page(tmp_path):
    a = np.arange(32 * 32).reshape(32, 32) ** 2
    np.savetxt(tmp_path / "a.csv", a, delimiter=",")
    src = recipe(
        tmp_path,
        mode="afm",
        source="a.csv",
        step=0.1,
        unit="nm",
        height_unit="nm",
        tile=8,
    )
    out = tmp_path / "bundle"
    build("microscopy", src, out)
    deck = Presentation(out / "figures.pptx")
    assert deck.slides[1].shapes[0].text == "Sq (nm)"
    for shape in deck.slides[1].shapes:
        assert 0 <= shape.left < shape.left + shape.width <= deck.slide_width
        assert 0 <= shape.top < shape.top + shape.height <= deck.slide_height


def test_origin_bundle_relocates_sources(tmp_path, monkeypatch):
    import origin_figures

    def compile_origin(source, dest):
        request = json.loads(source.read_text("utf8"))
        native, graph = request["figures"][0]["panels"]
        assert native["slide"] == 1 and graph["id"] == "Profile"
        dest.mkdir()
        (dest / "figures.pptx").write_bytes(
            (source.parent / native["native"]).read_bytes()
        )
        (dest / "index.json").write_text(json.dumps({"source_base": "../panels"}))

    monkeypatch.setattr(origin_figures, "build", compile_origin)
    np.savetxt(tmp_path / "a.csv", np.arange(32 * 32).reshape(32, 32), delimiter=",")
    src = recipe(
        tmp_path,
        mode="afm",
        source="a.csv",
        step=0.1,
        unit="nm",
        height_unit="nm",
        profile=[[0, 0], [29, 29]],
    )
    out = tmp_path / "bundle"
    report = build("microscopy", src, out, allow_host=True)
    assert report["backend"] == "origin" and report["panels"] == ["overview", "Profile"]
    base = json.loads((out / "index.json").read_text())["source_base"]
    assert (out / base / "Profile.csv").is_file()
