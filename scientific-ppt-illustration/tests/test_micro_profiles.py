# SPDX-License-Identifier: MIT
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image
from pptx import Presentation

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts"))
from origin_native import table
from visual_micro import run


def config(tmp_path, **options):
    a = np.arange(48 * 50, dtype=np.uint16).reshape(48, 50)
    path = tmp_path / "source.tif"
    Image.fromarray(a).save(path)
    job = {
        "mode": "profile",
        "source": path.name,
        "roi": [6, 5, 32, 32],
        "paths": [
            {"name": "A", "start": [8, 21], "end": [34, 21], "color": "#0E7655"},
            {"name": "B", "start": [23, 32], "end": [23, 9]},
        ],
        "step": 0.2,
        "unit": "nm",
        "centered": True,
        **options,
    }
    jobfile = tmp_path / "job.json"
    jobfile.write_text(json.dumps(job), encoding="utf8")
    return jobfile, a


def test_tiff_pixel_centers_ragged_columns(tmp_path):
    job, a = config(tmp_path)
    out = tmp_path / "folder"
    run(job, out)
    q = json.loads((out / "request.json").read_text(encoding="utf8"))["figures"][0][
        "panels"
    ][0]
    _, v = table(out / q["source"], q)
    np.testing.assert_array_equal(v[:, 1], a[21, 8:35])
    np.testing.assert_array_equal(v[:24, 3], a[32:8:-1, 23])
    assert np.isnan(v[24:, 3]).all()
    assert v[0, 0] == pytest.approx(-2.6)
    assert v[13, 0] == 0
    assert q["colors"][0] == "#0E7655"
    info = json.loads((out / "measurements.json").read_text(encoding="utf8"))
    assert "region" not in info
    assert info["profiles"]["A"]["sampling"] == "pixel_centers"
    assert info["images"]["source.tif"]["bits_per_sample"] == [16]
    with ZipFile(out / "microscopy.pptx") as archive:
        photos = [n for n in archive.namelist() if n.startswith("ppt/media/")]
        assert len(photos) == 1
        assert archive.read(photos[0]) == (tmp_path / "source.tif").read_bytes()
    deck = Presentation(out / "microscopy.pptx")
    left, right = list(deck.slides[0].shapes)[:2]
    assert left.shapes[1].width / left.shapes[1].height == pytest.approx(50 / 48)
    assert right.shapes[1].crop_left == pytest.approx(6 / 50)
    assert right.shapes[1].crop_top == pytest.approx(5 / 48, abs=1e-5)
    assert right.shapes[1].width == right.shapes[1].height
    assert all(
        s.left >= 0
        and s.top >= 0
        and s.left + s.width <= deck.slide_width
        and s.top + s.height <= deck.slide_height
        for s in deck.slides[0].shapes
    )
    layout = json.loads((out / "compose.json").read_text(encoding="utf8"))
    assert layout["request"]["page"] == [160, 90]
    assert layout["figures"][0]["panels"][0]["native"] == "microscopy.pptx"


def test_mask_holes_and_calibration(tmp_path):
    mask = np.zeros((48, 50), bool)
    mask[10:20, 14:24] = True
    mask[13:15, 16:18] = False
    mask[22:26, 28:32] = True
    np.save(tmp_path / "mask.npy", mask)
    job, _ = config(tmp_path, mask="mask.npy", seed=[15, 11])
    run(job, tmp_path / "out")
    info = json.loads(
        (tmp_path / "out" / "measurements.json").read_text(encoding="utf8")
    )
    assert info["region"]["pixel_count"] == 96
    assert info["region"]["area"] == pytest.approx(96 * 0.04)
    assert info["region"]["equivalent_diameter"] == pytest.approx(
        2 * np.sqrt(96 * 0.04 / np.pi)
    )
    assert np.load(tmp_path / "out" / "roi_mask.npy").sum() == 96
    slide = Presentation(tmp_path / "out" / "microscopy.pptx").slides[0]
    contour = next(s for s in slide.shapes[1].shapes if s.name == "Measured region")
    assert len(contour._element.xpath(".//a:moveTo")) == 2


def test_subpixel_diagonal(tmp_path):
    job, _ = config(
        tmp_path,
        paths=[{"name": "D", "start": [9.5, 11.5], "end": [13.5, 14.5]}],
        centered=False,
    )
    run(job, tmp_path / "out")
    info = json.loads(
        (tmp_path / "out" / "measurements.json").read_text(encoding="utf8")
    )
    assert info["profiles"]["D"]["sampling"] == "bilinear"
    rows = np.loadtxt(tmp_path / "out" / "profiles.csv", skiprows=1, delimiter=",")
    np.testing.assert_allclose(
        rows[:, 1], np.linspace(11.5 * 50 + 9.5, 14.5 * 50 + 13.5, 6)
    )
    np.testing.assert_allclose(rows[:, 0], np.arange(6) * 0.2)


@pytest.mark.parametrize(
    "option",
    [
        {"threshold": 100, "seed": [12, 11]},
        {"paths": [{"name": "A", "start": [10, 4], "end": [20, 15]}]},
        {"paths": [{"name": "A", "start": [10, 10], "end": [10, 10]}]},
        {"threshold": 0},
        {"bar": 50},
        {"ylim": [0, 100, 10]},
        {"xlim": [0, 1, 0.2]},
        {"paths": []},
    ],
)
def test_no_partial_results(tmp_path, option):
    job, _ = config(tmp_path, **option)
    with pytest.raises(ValueError):
        run(job, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_real_public_cell(tmp_path):
    from skimage import data

    # Installed copies need no repository gallery checkout.
    path = tmp_path / "cell.png"
    Image.fromarray(data.cell()).save(path)
    job = tmp_path / "job.json"
    cfg = {
        "mode": "profile",
        "source": str(path),
        "step": 0.107,
        "unit": "µm",
        "roi": [316, 242, 220, 264],
        "seed": [428, 374],
        "threshold": "otsu",
        "centered": True,
        "paths": [
            {"name": "Horizontal", "start": [335, 374], "end": [521, 374]},
            {"name": "Vertical", "start": [428, 281], "end": [428, 467]},
        ],
    }
    job.write_text(json.dumps(cfg), encoding="utf8")
    out = tmp_path / "results"
    run(job, out)
    info = json.loads((out / "measurements.json").read_text(encoding="utf8"))
    r = info["region"]
    assert r["threshold"] == 110
    assert r["pixel_count"] == 12070
    assert r["area"] == pytest.approx(138.18943)
    assert r["equivalent_diameter"] == pytest.approx(13.2645485)
    assert all(t["sampling"] == "pixel_centers" for t in info["profiles"].values())
    original = data.cell()
    rows = np.loadtxt(out / "profiles.csv", skiprows=1, delimiter=",")
    np.testing.assert_array_equal(rows[:, 1], original[374, 335:522])
    np.testing.assert_array_equal(rows[:, 3], original[281:468, 428])
