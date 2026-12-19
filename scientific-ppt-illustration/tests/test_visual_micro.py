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
from origin_native import table
from visual_micro import fft_image, run


def sample(tmp_path, **cfg):
    cfg_path = tmp_path / "job.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf8")
    out = tmp_path / "out"
    run(cfg_path, out)
    return out, json.loads((out / "measurements.json").read_text(encoding="utf8"))


def test_tem(tmp_path):
    p = tmp_path / "source.png"
    a = np.tile(np.arange(80, dtype=np.uint8), (40, 1))
    Image.fromarray(a).save(p)
    data = p.read_bytes()
    out, report = sample(
        tmp_path,
        source=p.name,
        roi=[10, 0, 40, 40],
        lattice=[[4, 5], [24, 5], 5],
        step=0.1,
        unit="nm",
        bar=2,
    )
    assert p.read_bytes() == data
    assert report["lattice"]["spacing"] == pytest.approx(0.4)
    with ZipFile(out / "microscopy.pptx") as archive:
        media = [
            archive.read(n) for n in archive.namelist() if n.startswith("ppt/media/")
        ]
        assert media == [data]
    slide = Presentation(out / "microscopy.pptx").slides[0]
    assert len(slide.shapes) == 2
    assert slide.shapes[1].shapes[1].crop_left == 0.125
    assert slide.shapes[1].shapes[1].crop_right == 0.375
    assert slide.shapes[0].shapes[-2].width == slide.shapes[0].shapes[1].width / 4
    with pytest.raises(FileExistsError):
        run(tmp_path / "job.json", out)


def test_fft(tmp_path):
    a = np.tile(np.cos(2 * np.pi * np.arange(80) / 8), (32, 1))
    spectrum, filtered = fft_image(a, 0.25, [0.49, 0.51])
    assert spectrum[16, 50] == pytest.approx(spectrum.max())
    assert np.allclose(filtered, a)
    Image.fromarray(np.rint(120 * a + 120).astype(np.uint8)).save(tmp_path / "a.png")
    out, info = sample(
        tmp_path,
        mode="fft",
        source="a.png",
        step=0.25,
        unit="nm",
        annulus=[0.49, 0.51],
        peak=[50, 16],
    )
    assert info["peak"]["spacing"] == 2
    assert np.load(out / "bandpass.npy").shape == a.shape


def test_saed(tmp_path):
    Image.new("L", (80, 80)).save(tmp_path / "d.png")
    _, info = sample(
        tmp_path,
        mode="saed",
        source="d.png",
        length_unit="nm",
        center=[40, 40],
        radii=[20],
        reciprocal_step=0.1,
        spots=[[40, 60]],
    )
    assert info["rings"] == info["spots"] == [0.5]


@pytest.mark.parametrize("mode", ["eels", "eds"])
def test_mix(tmp_path, mode):
    np.save(tmp_path / "a.npy", np.array([[0, 20], [10, 5]]))
    channels = [
        {"source": "a.npy", "range": [0, 20], "name": name, "color": color}
        for name, color in zip(("X", "Y"), ("#ff0000", "#0000ff"))
    ]
    out, _ = sample(tmp_path, mode=mode, channels=channels)
    with Image.open(out / "overlay.png") as img:
        assert img.getpixel((1, 0)) == (255, 0, 255)
        assert img.getpixel((0, 1)) == (128, 0, 128)


def test_afm(tmp_path):
    a = np.tile(np.arange(10), (6, 1))
    np.save(tmp_path / "a.npy", a)
    out, info = sample(
        tmp_path,
        mode="afm",
        source="a.npy",
        height_unit="nm",
        profile=[[0, 0], [9, 0]],
        step=0.25,
        unit="µm",
    )
    assert info["Sq"] == pytest.approx(a.std())
    assert info["Sa"] == 2.5
    panel = json.loads((out / "request.json").read_text(encoding="utf8"))["figures"][0][
        "panels"
    ][0]
    labels, values = table(out / panel["source"], panel)
    assert labels == ["Distance (µm)", "Height (nm)"]
    assert values[-1].tolist() == [2.25, 9]


def test_particles(tmp_path):
    a = np.zeros((40, 40), np.uint8)
    a[0:5, 0:5] = 255
    a[1:5, 10:14] = 255
    a[15:20, 6:11] = 255
    a[25:32, 25:32] = 255
    Image.fromarray(a).save(tmp_path / "a.png")
    out, info = sample(
        tmp_path,
        mode="particles",
        source="a.png",
        threshold=127,
        min_pixels=5,
        step=0.5,
        unit="nm",
        bins=4,
        fit="lognormal",
    )
    assert info["count"] == 3
    stats = np.loadtxt(out / "particles.csv", delimiter=",", skiprows=1)
    assert stats[:, 3] == pytest.approx([4, 6.25, 12.25])
    assert stats[:, 5] == pytest.approx([1, 1, 1])
    panel = json.loads((out / "request.json").read_text(encoding="utf8"))["figures"][0][
        "panels"
    ][0]
    _, values = table(out / panel["source"], panel)
    assert values[:, 1].sum() == 3


def test_ebsd(tmp_path):
    Image.new("RGB", (10, 10), "white").save(tmp_path / "o.png")
    np.save(tmp_path / "g.npy", np.repeat([1, 2], 50).reshape(10, 10))
    out, _ = sample(tmp_path, mode="ebsd", source="o.png", grains="g.npy")
    with Image.open(out / "boundaries.png") as img:
        assert img.getpixel((4, 5)) == (16, 16, 16)
        assert img.getpixel((4, 4)) == (255, 255, 255)


def test_tomo(tmp_path):
    np.save(tmp_path / "t.npy", np.arange(60).reshape(3, 4, 5))
    out, _ = sample(
        tmp_path,
        mode="tomography",
        source="t.npy",
        slices=[["x", 0], ["y", 2], ["z", 1]],
        range=[0, 255],
    )
    with Image.open(out / "slice1.png") as im:
        assert im.size == (4, 3)
        assert im.getpixel((3, 2)) == 55


@pytest.mark.parametrize(
    "extra",
    [
        {"step": 1},
        {"unit": "nm", "step": -1},
        {"bar": 0.3},
        {"roi": [1, 2, 3, 4]},
        {"mode": "fft", "peak": [1, 1]},
        {"mode": "particles"},
    ],
)
def test_no_partial_output(tmp_path, extra):
    Image.new("L", (2, 2)).save(tmp_path / "a.png")
    with pytest.raises(ValueError):
        sample(tmp_path, source="a.png", **extra)
    assert not (tmp_path / "out").exists()


def test_repeat_frequencies(tmp_path):
    for i, d in enumerate(([1, 3], [2, 2, 4])):
        (tmp_path / f"{i}.csv").write_text(
            "id,x_px,y_px,area,diameter,aspect,circularity\n"
            + "".join(f"1,1,1,1,{v},1,1\n" for v in d)
        )
    out, info = sample(
        tmp_path,
        mode="repeats",
        diameter_unit="nm",
        bins=3,
        replicates=[{"name": f"R{i}", "source": f"{i}.csv"} for i in range(2)],
    )
    assert info["counts"] == [2, 3]
    _, a = table(out / "Repeats.csv", {})
    assert a[:, 1:].sum(axis=0) == pytest.approx([100, 100])


def test_roughness(tmp_path):
    a = np.tile(np.arange(8) ** 2, (6, 1))
    np.save(tmp_path / "a.npy", a)
    out, _ = sample(tmp_path, mode="afm", source="a.npy", height_unit="nm", tile=2)
    panel = json.loads((out / "request.json").read_text(encoding="utf8"))["figures"][0][
        "panels"
    ][0]
    _, a = table(out / "Sq.csv", panel)
    assert a.shape == (3, 4)
    assert np.allclose(a, [0.5, 2.5, 4.5, 6.5])
