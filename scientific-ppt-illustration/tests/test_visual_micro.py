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


def touching_example(tmp_path):
    y, x = np.ogrid[:60, :90]
    pair = ((x - 26) ** 2 + (y - 30) ** 2 <= 15**2) | (
        (x - 51) ** 2 + (y - 30) ** 2 <= 15**2
    )
    mask = pair.copy()
    mask[:6, :6] = True
    Image.fromarray(mask.astype("uint8") * 255).save(tmp_path / "pair.png")
    np.save(tmp_path / "mask.npy", mask)
    return pair, mask


def test_touching_split_and_replay(tmp_path):
    from skimage.measure import perimeter_crofton

    pair, mask = touching_example(tmp_path)
    cfg = {
        "mode": "particles",
        "source": "pair.png",
        "mask": "mask.npy",
        "step": 0.25,
        "unit": "nm",
        "bins": 4,
    }
    out, info = sample(tmp_path, **cfg, watershed={"prominence": 0.5})
    assert info["components"] == 2 and info["basins"] == 3 and info["count"] == 2
    assert info["length_unit"] == "nm"
    assert info["foreground_area"] == mask.sum() / 16
    assert info["retained_area"] == pair.sum() / 16
    assert info["edges"][0] > 0
    partition = np.load(out / "partition.npy")
    kept = np.load(out / "labels.npy")
    assert np.array_equal(kept > 0, pair)
    assert np.array_equal(partition > 0, mask)
    assert np.array_equal(mask, np.load(tmp_path / "mask.npy"))
    rows = np.loadtxt(out / "particles.csv", delimiter=",", skiprows=1)
    for row in rows:
        pixels = kept == row[0]
        assert pixels.sum() == 682
        assert row[3] == pytest.approx(682 / 16)
        assert row[4] == pytest.approx(2 * np.sqrt(row[3] / np.pi))
        assert row[6] == pytest.approx(4 * np.pi * 682 / perimeter_crofton(pixels) ** 2)
    with Image.open(out / "segmentation.png") as im:
        assert im.getpixel((26, 30)) == (255, 231, 30)
        assert im.getpixel((0, 0)) == (255, 100, 50)
        assert im.getpixel((38, 30)) == (0, 220, 210)
    assert len(Presentation(out / "microscopy.pptx").slides[0].shapes) == 3
    job = tmp_path / "job.json"
    job.write_text(json.dumps(dict(cfg, watershed={"markers": "out/markers.json"})))
    run(job, tmp_path / "rerun")
    assert (tmp_path / "rerun" / "particles.csv").read_bytes() == (
        out / "particles.csv"
    ).read_bytes()
    assert np.array_equal(np.load(tmp_path / "rerun" / "labels.npy"), kept)


def test_merge_and_split_manual(tmp_path):
    pair, _ = touching_example(tmp_path)
    out, info = sample(tmp_path, mode="particles", source="pair.png", threshold=120)
    assert info["count"] == 1
    assert not (out / "markers.json").exists()
    job = tmp_path / "job.json"
    cfg = info["input"]
    cfg["watershed"] = {"markers": [[26, 30], [51, 30], [2, 2]]}
    job.write_text(json.dumps(cfg))
    run(job, tmp_path / "rerun")
    labels = np.load(tmp_path / "rerun" / "labels.npy")
    assert labels.max() == 2
    assert np.array_equal(labels > 0, pair)


@pytest.mark.parametrize(
    "spec",
    [
        {"markers": [[26, 30]]},
        {"markers": [[1, 1], [26, 30], [26, 30]]},
        {"markers": [[1, 1], [26, 30], [70, 20]]},
        {"markers": [[1, 1], [26.4, 30]]},
        {"prominence": 0},
        {"prominence": 1, "markers": [[1, 1], [26, 30]]},
        True,
    ],
)
def test_bad_seed_spec(tmp_path, spec):
    touching_example(tmp_path)
    with pytest.raises(ValueError):
        sample(
            tmp_path,
            mode="particles",
            source="pair.png",
            mask="mask.npy",
            watershed=spec,
        )
    assert not (tmp_path / "out").exists()


def test_reject_mixed_units(tmp_path):
    touching_example(tmp_path)
    out, _ = sample(
        tmp_path,
        mode="particles",
        source="pair.png",
        mask="mask.npy",
        step=0.25,
        unit="nm",
    )
    job = tmp_path / "job.json"
    job.write_text(
        json.dumps(
            {
                "mode": "repeats",
                "diameter_unit": "mm",
                "replicates": [{"name": "R", "source": "out/particles.csv"}],
            }
        )
    )
    with pytest.raises(ValueError, match="unit"):
        run(job, tmp_path / "bad")
    assert (out / "particles.csv").exists()


def test_real_coin_photo(tmp_path):
    from scipy import ndimage as ndi
    from skimage import data
    from skimage.filters import threshold_local
    from skimage.morphology import disk

    # Fixed foreground for this photograph; no such processing in the CLI.
    image = data.coins()
    Image.fromarray(image).save(tmp_path / "coins.png")
    threshold = threshold_local(image, 101, method="mean", offset=-10)
    mask = ndi.binary_fill_holes(
        ndi.binary_closing(image > threshold, structure=disk(2))
    )
    mask = ndi.binary_opening(mask, structure=disk(3))
    np.save(tmp_path / "coins-mask.npy", mask)
    out, report = sample(
        tmp_path,
        mode="particles",
        source="coins.png",
        mask="coins-mask.npy",
        min_pixels=500,
        watershed={"prominence": 5},
    )
    rows = np.loadtxt(out / "particles.csv", delimiter=",", skiprows=1)
    assert report["count"] == 24 and report["length_unit"] == "px"
    assert rows[:, 3].sum() == mask.sum()
    assert rows[:, 4].mean() == pytest.approx(45.01, abs=0.2)


def test_min_area_keeps_exact_boundary(tmp_path):
    a = np.zeros((12, 12), np.uint8)
    a[1:4, 1:4] = 1
    a[5:7, 5:8] = 1
    Image.fromarray(a).save(tmp_path / "particles.png")
    out, report = sample(
        tmp_path,
        source="particles.png",
        mode="particles",
        step=0.25,
        unit="nm",
        threshold=0,
        min_area=9 / 16,
        watershed={"prominence": 2.5},
    )
    assert report["count"] == 1 and report["basins"] == 2
    assert report["retained_area"] == 9 / 16
    assert report["median_diameter"] == pytest.approx(2 * np.sqrt(9 / 16 / np.pi))
    assert np.count_nonzero(np.load(out / "labels.npy")) == 9


def test_replicated_grayscale_rgb_tiff_retains_source_and_uses_only_roi(tmp_path):
    image = np.tile(np.arange(100, dtype=np.uint8), (84, 1))
    rgb = np.repeat(image[:, :, None], 3, axis=2)
    rgb[-5:, :] = [255, 0, 0]
    source = tmp_path / "microscope.tif"
    Image.fromarray(rgb).save(source)
    before = source.read_bytes()
    roi = [14, 7, 32, 16]
    out, info = sample(tmp_path, mode="fft", source=source.name, roi=roi)
    meta = info["images"][source.name]
    assert meta["scalar_roi"] == roi
    assert meta["bits_per_sample"] == [8, 8, 8]
    assert info["frequency_unit"] == "cycles/px"
    np.testing.assert_allclose(
        np.load(out / "spectrum.npy"), fft_image(image[7:23, 14:46], 1)[0]
    )
    slide = Presentation(out / "microscopy.pptx").slides[0]
    assert (
        slide.shapes[0].shapes[1].image.blob
        == slide.shapes[1].shapes[1].image.blob
        == before
    )
    assert source.read_bytes() == before
    assert slide.shapes[1].shapes[1].width / slide.shapes[1].shapes[
        1
    ].height == pytest.approx(2)


@pytest.mark.parametrize("pixel", [[100, 100, 101], [100, 100, 100, 0]])
def test_fft_color_and_transparency_rejected(tmp_path, pixel):
    a = np.full((10, 12, len(pixel)), 100, dtype=np.uint8)
    if len(pixel) == 4:
        a[:, :, 3] = 255
    a[5, 4] = pixel
    Image.fromarray(a).save(tmp_path / "frame.tif")
    with pytest.raises(ValueError, match="identical opaque"):
        sample(tmp_path, mode="fft", source="frame.tif", roi=[2, 1, 7, 6])


def test_fft_16bit_tiff_no_loss(tmp_path):
    a = (np.arange(4096, dtype=np.uint16) * 11).reshape(64, 64)
    path = tmp_path / "high.tif"
    Image.fromarray(a).save(path)
    out, info = sample(tmp_path, mode="fft", source=path.name, roi=[8, 8, 32, 32])
    assert info["images"][path.name]["bits_per_sample"] == [16]
    np.testing.assert_allclose(
        np.load(out / "spectrum.npy"), fft_image(a[8:40, 8:40], 1)[0]
    )
    assert (
        Presentation(out / "microscopy.pptx").slides[0].shapes[0].shapes[1].image.blob
        == path.read_bytes()
    )
