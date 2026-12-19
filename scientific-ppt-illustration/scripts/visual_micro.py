# SPDX-License-Identifier: MIT
"""Calibrated image measurements and editable microscopy panels (no Office automation)."""

import csv
import json
import math
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageColor
from scipy import ndimage as ndi


def positive(number):
    if not math.isfinite(number) or number <= 0:
        raise ValueError("Positive finite calibration or length required")
    return number


def bounds(values):
    lo, hi = values
    if not (math.isfinite(lo) and math.isfinite(hi) and lo < hi):
        raise ValueError("Supply increasing finite display bounds")
    return lo, hi


def measure_lattice(start, end, intervals, step):
    """Segment normal to fringes; positive angle counterclockwise, y down in the image."""
    dx, dy = np.subtract(end, start)
    if type(intervals) != int or intervals < 1:
        raise ValueError("Count the number of intervals between fringes")
    return {
        "spacing": positive(math.hypot(dx, dy)) * positive(step) / intervals,
        "normal_deg": math.degrees(math.atan2(-dy, dx)) % 180,
    }


def fft_image(a, step, annulus=None):
    """Display spectrum and optional zero-phase annular bandpass in cycles / length."""
    h, w = a.shape
    fx = np.fft.fftshift(np.fft.fftfreq(w, step))
    fy = np.fft.fftshift(np.fft.fftfreq(h, step))
    f = np.fft.fftshift(np.fft.fft2(a - a.mean()))
    spectrum = np.log1p(np.abs(f))
    filtered = None
    if annulus is not None:
        low, high = bounds(annulus)
        if low < 0 or high > 0.5 / step:
            raise ValueError("Mask outside the inscribed Nyquist circle")
        radius = np.hypot(fy[:, None], fx)
        mask = (radius >= low) & (radius <= high)
        if not mask.any():
            raise ValueError("Empty annular mask")
        filtered = np.fft.ifft2(np.fft.ifftshift(f * mask)).real
    return spectrum, filtered


def grain_table(a, step, minimum, exclude_border):
    """Label IDs, pixel centers, area, equivalent diameter, moment aspect, circularity."""
    rows = []
    kept = np.zeros_like(a)
    for i, box in enumerate(ndi.find_objects(a), 1):
        if box is None or (
            exclude_border
            and any(s.start == 0 or s.stop == length for s, length in zip(box, a.shape))
        ):
            continue
        mask = a[box] == i
        y, x = np.nonzero(mask)
        n = len(x)
        if n < minimum:
            continue
        kept[box][mask] = i
        eig = np.linalg.eigvalsh(np.cov([x, y], bias=True)) if n > 1 else np.zeros(2)
        # Include within-pixel variance of each square.
        aspect = math.sqrt((eig[1] + 1 / 12) / (eig[0] + 1 / 12))
        padded = np.pad(mask, 1)
        axial = sum(np.count_nonzero(np.diff(padded, axis=k)) for k in (0, 1))
        diagonal = sum(
            np.count_nonzero(p[:-1, :-1] != p[1:, 1:]) for p in (padded, padded[::-1])
        )
        perimeter = math.pi / 8 * (axial + diagonal / math.sqrt(2))
        rows.append(
            [
                i,
                x.mean() + box[1].start,
                y.mean() + box[0].start,
                n * step**2,
                2 * step * math.sqrt(n / math.pi),
                aspect,
                4 * math.pi * n / perimeter**2,
            ]
        )
    if not rows:
        raise ValueError("No retained objects")
    return np.array(rows), kept


def point(p, shape):
    x, y = p
    if not (0 <= x <= shape[1] - 1 and 0 <= y <= shape[0] - 1):
        raise ValueError("Point outside source")
    return x, y


def draw(panels, target):
    from pptx_primitives import Canvas, U, gradient, paint

    columns = min(len(panels), 3 if len(panels) % 3 == 0 else 2)
    per_page = columns * 2
    width = 480
    rows = min(2, math.ceil(len(panels) / columns))
    c = Canvas(width * columns, rows * 528, portable=True)
    for index, panel in enumerate(panels):
        if index and index % per_page == 0:
            c.slide = c.presentation.slides.add_slide(c.presentation.slide_layouts[6])
        row, col = divmod(index % per_page, columns)
        left, top = col * width + 14, row * 528 + 10
        with Image.open(panel["file"]) as im:
            w, h = im.size
        x0, y0, pw, ph = panel.get("crop", (0, 0, w, h))
        scale = min((width - 28) / pw, 422 / ph)
        x, y = left + (452 - pw * scale) / 2, top + 40 + (422 - ph * scale) / 2
        name = panel["name"]
        shapes = [c.text("Caption", name, left, top, 452, 36, 17, "182B37")]
        pic = c.slide.shapes.add_picture(
            str(panel["file"]), *[round(v * U) for v in (x, y, pw * scale, ph * scale)]
        )
        pic.name = name
        if "crop" in panel:
            pic.crop_left, pic.crop_top = x0 / w, y0 / h
            pic.crop_right, pic.crop_bottom = (w - x0 - pw) / w, (h - y0 - ph) / h
        shapes.append(pic)
        if "roi" in panel:
            u, v, r, s = panel["roi"]
            shapes.append(
                paint(
                    c.rect(
                        "Zoom area",
                        x + u * scale,
                        y + v * scale,
                        r * scale,
                        s * scale,
                        None,
                    ),
                    None,
                    "FFAC35",
                    2,
                )
            )
        for j, (u, v, rx, ry) in enumerate(panel.get("rings", [])):
            shapes.append(
                c.ellipse(
                    f"Ring {j + 1}",
                    x + (u + 0.5 - rx) * scale,
                    y + (v + 0.5 - ry) * scale,
                    2 * rx * scale,
                    2 * ry * scale,
                    None,
                    "FFAC35",
                    1.8,
                )
            )
        if "segment" in panel:
            a, b = panel["segment"]
            shapes.append(
                c.path(
                    "Measurement",
                    [
                        (op, x + (u + 0.5) * scale, y + (v + 0.5) * scale)
                        for op, (u, v) in zip("ML", (a, b))
                    ],
                    None,
                    "FFAC35",
                    2.2,
                )
            )
        if "step" in panel:
            base = panel["step"] * pw
            order = 10 ** math.floor(math.log10(base / 4))
            auto = max(
                k * order for k in (0.5, 1, 2, 5) if k * order <= base / 4 * (1 + 1e-12)
            )
            length = positive(panel.get("bar", auto))
            pixels = length * scale / panel["step"]
            if pixels > min(220, pw * scale) + 1e-6:
                raise ValueError("Scale bar too long, choose a smaller length")
            shapes.extend(
                [
                    c.rect("Calibrated bar", left + 9, top + 486, pixels, 4, "182B37"),
                    c.text(
                        "Calibration",
                        f"{length:.6g} {panel['unit']}",
                        left + pixels + 12,
                        top + 470,
                        214,
                        32,
                        14,
                        "182B37",
                    ),
                ]
            )
        if "key" in panel:
            lo, hi = panel["key"]
            shapes.extend(
                [
                    c.rect(
                        "Height scale",
                        left + 286,
                        top + 474,
                        140,
                        10,
                        gradient([(0, "000000", 100), (100, "FFFFFF", 100)]),
                        "50606C",
                    ),
                    c.text("Minimum", f"{lo:.4g}", left + 277, top + 482, 85, 26, 11),
                    c.text("Maximum", f"{hi:.4g}", left + 380, top + 482, 75, 26, 11),
                ]
            )
        c.group(name, shapes)
    c.save(target)


def make(cfg, base, root):
    panels = []
    graphs = []
    info = {"input": cfg, "sources": {}}
    mode = cfg.get("mode", "image")
    if ("step" in cfg) != ("unit" in cfg):
        raise ValueError("Provide both pixel pitch and length unit")
    step = positive(cfg.get("step", 1))
    unit = cfg.get("unit", "px")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("Provide the image-plane unit")
    if "fit" in cfg and (
        mode != "particles" or cfg["fit"] != "lognormal" or "bins" not in cfg
    ):
        raise ValueError("Use fit=lognormal with particle bins")
    if "roi" in cfg and mode not in ("image", "fft"):
        raise ValueError("Use roi with image or fft only")
    if "lattice" in cfg and mode not in ("image", "fft"):
        raise ValueError("Use lattice with image or fft only")
    cal = {"step": step, "unit": unit} if "step" in cfg else {}
    if "bar" in cfg:
        if not cal:
            raise ValueError("Provide pixel calibration for a physical scale bar")
        cal["bar"] = cfg["bar"]

    def read(name, ndim=2):
        path = base / name
        with path.open("rb") as fp:
            if name not in info["sources"]:
                info["sources"][name] = file_digest(fp, "sha256").hexdigest()
        if path.suffix.lower() == ".npy":
            a = np.load(path, mmap_mode="r", allow_pickle=False)
        elif path.suffix.lower() == ".csv":
            a = np.loadtxt(path, delimiter=",")
        else:
            with Image.open(path) as im:
                if getattr(im, "n_frames", 1) != 1 or im.getexif().get(274, 1) != 1:
                    raise ValueError("Supply one unrotated frame")
                if ndim is None:
                    return path, (im.height, im.width)
                if im.mode == "P":
                    raise ValueError("Palette indices are not quantitative data")
                a = np.asarray(im)
        if (
            ndim is None
            or a.ndim != ndim
            or min(a.shape) < 2
            or a.dtype.kind not in "fiu"
        ):
            raise ValueError("Expected real scalar data with specified dimensions")
        if ndim == 2:
            a = np.asarray(a, dtype=float)
            if not np.isfinite(a).all():
                raise ValueError("Nonfinite image values")
        return a

    def raster(stem, name, a, levels=None, calibration=cal, **extras):
        path = root / (stem + ".png")
        if a.ndim == 2:
            if not np.isfinite(a).all():
                raise ValueError("Nonfinite section values")
            lo, hi = bounds(levels or [float(a.min()), float(a.max())])
            info.setdefault("display", {})[stem] = [lo, hi]
            a = np.rint(255 * np.clip((a.astype(float) - lo) / (hi - lo), 0, 1))
        if not np.isfinite(a).all():
            raise ValueError("Nonfinite display values")
        Image.fromarray(a.astype(np.uint8)).save(path)
        panels.append(dict(file=path, name=name, **calibration, **extras))

    def graph(stem, axes, values, kind="line"):
        path = root / (stem + ".csv")
        with path.open("w", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(axes)
            writer.writerows(values)
        graphs.append({"id": stem, "kind": kind, "axes": axes, "source": path.name})

    if mode in ("image", "saed", "fft", "particles"):
        source = cfg["source"]
        path, shape = read(source, None)
        original = dict(
            file=path,
            name=cfg.get("label", "Original"),
            **({} if mode == "saed" else cal),
        )
        panels.append(original)
        if "roi" in cfg:
            x, y, w, h = roi = cfg["roi"]
            if (
                not all(type(i) == int for i in roi)
                or min(x, y) < 0
                or min(w, h) < 1
                or x + w > shape[1]
                or y + h > shape[0]
            ):
                raise ValueError("Invalid pixel crop")
            original["roi"] = roi
            panels.append(
                dict(
                    file=path,
                    name="Detail",
                    crop=roi,
                    **{k: v for k, v in cal.items() if k != "bar"},
                )
            )
        if "lattice" in cfg:
            p, q, n = cfg["lattice"]
            original["segment"] = [point(p, shape), point(q, shape)]
            info["lattice"] = m = measure_lattice(p, q, n, step)
            original["name"] += f"   d = {m['spacing']:.4g} {unit}"
        if mode == "saed":
            if cal or "lattice" in cfg:
                raise ValueError(
                    "Use reciprocal_step with real-space length_unit for diffraction"
                )
            cx, cy = point(cfg["center"], shape)
            rings = original["rings"] = []
            results = info["rings"] = []
            for radius in cfg.get("radii", []):
                if positive(radius) > min(
                    cx + 0.5, cy + 0.5, shape[1] - cx - 0.5, shape[0] - cy - 0.5
                ):
                    raise ValueError("Ring extends outside image")
                rings.append((cx, cy, radius, radius))
                results.append(1 / (radius * positive(cfg["reciprocal_step"])))
            for p in cfg.get("spots", []):
                u, v = point(p, shape)
                radius = min(shape) / 75
                rings.append((u, v, radius, radius))
                info.setdefault("spots", []).append(
                    1
                    / (
                        positive(math.hypot(u - cx, v - cy))
                        * positive(cfg["reciprocal_step"])
                    )
                )
            if not rings:
                raise ValueError("Supply diffraction ring radii or spot locations")
            info["spacing_unit"] = cfg["length_unit"]
        elif mode == "fft":
            a = read(source)
            if "roi" in cfg:
                a = a[y : y + h, x : x + w]
            h, w = a.shape
            spectrum, inverse = fft_image(a, step, cfg.get("annulus"))
            np.save(root / "spectrum.npy", spectrum)
            info["frequency_step_xy"] = [1 / (w * step), 1 / (h * step)]
            rings = []
            fft_name = "FFT   log(1 + |F|)"
            if inverse is not None:
                rings = [
                    (w // 2, h // 2, r * w * step, r * h * step)
                    for r in cfg["annulus"]
                    if r > 0
                ]
                np.save(root / "bandpass.npy", inverse)
            if "peak" in cfg:
                u, v = point(cfg["peak"], a.shape)
                fx, fy = (u - w // 2) / (w * step), (h // 2 - v) / (h * step)
                info["peak"] = {
                    "spacing": 1 / positive(math.hypot(fx, fy)),
                    "normal_deg": math.degrees(math.atan2(fy, fx)) % 180,
                }
                rings.append((u, v, min(4, w / 30), min(4, w / 30)))
                fft_name += f"   d = {info['peak']['spacing']:.4g} {unit}"
            raster("fft", fft_name, spectrum, calibration={}, rings=rings)
            if inverse is not None:
                raster(
                    "bandpass",
                    "Bandpass reconstruction",
                    inverse,
                    calibration={k: v for k, v in cal.items() if k != "bar"},
                )

        elif mode == "particles":
            a = read(cfg.get("mask", source))
            if a.shape != shape:
                raise ValueError("Mask dimensions must match source")
            if "threshold" in cfg and "mask" in cfg:
                raise ValueError("Choose threshold or binary mask")
            if "threshold" in cfg:
                if not math.isfinite(cfg["threshold"]):
                    raise ValueError("Finite threshold required")
                mask = a > cfg["threshold"]
                if cfg.get("dark"):
                    mask = ~mask
            elif "mask" in cfg and np.isin(a, [0, 1, 255]).all():
                mask = a > 0
            else:
                raise ValueError("Supply threshold or registered binary mask")
            labels, _ = ndi.label(mask)
            data, kept = grain_table(
                labels,
                step,
                positive(cfg.get("min_pixels", 1)),
                cfg.get("exclude_border", True),
            )
            np.save(root / "labels.npy", kept)
            raster("mask", "Retained particles", kept > 0, [0, 1])
            np.savetxt(
                root / "particles.csv",
                data,
                delimiter=",",
                header="id,x_px,y_px,area,diameter,aspect,circularity",
                comments="",
            )
            info["count"] = len(data)
            if "bins" in cfg:
                bins = cfg["bins"]
                if type(bins) != int or bins < 2:
                    raise ValueError("Give at least two equal-width bins")
                counts, edges = np.histogram(data[:, 4], bins=bins)
                info["edges"] = edges.tolist()
                centers = (edges[1:] + edges[:-1]) / 2
                graph(
                    "Diameter",
                    [f"Equivalent diameter ({unit})", "Count"],
                    zip(centers, counts),
                    "column",
                )
                if cfg.get("fit") == "lognormal":
                    from scipy.stats import lognorm

                    if len(data) < 3 or not np.ptp(data[:, 4]):
                        raise ValueError("Need at least three varying diameters")
                    sigma, _, scale = lognorm.fit(data[:, 4], floc=0)
                    info["lognormal"] = {"sigma": sigma, "scale": scale, "location": 0}
                    expected = len(data) * np.diff(
                        lognorm.cdf(edges, sigma, scale=scale)
                    )
                    graphs[-1]["curves"] = [
                        {"x": "Center", "y": "Observed", "kind": "column"},
                        {"x": "Center", "y": "Expected", "kind": "line"},
                    ]
                    np.savetxt(
                        root / "Diameter.csv",
                        np.c_[centers, counts, expected],
                        delimiter=",",
                        header="Center,Observed,Expected",
                        comments="",
                    )
    elif mode == "repeats":
        # Independent, explicitly supplied particle diameter measurements.
        names = []
        series = []
        for i, rep in enumerate(cfg["replicates"]):
            path = base / rep["source"]
            with path.open("rb") as fp:
                info["sources"][rep["source"]] = file_digest(fp, "sha256").hexdigest()
            with path.open(encoding="utf-8-sig") as fp:
                if next(csv.reader(fp), [])[4:5] != ["diameter"]:
                    raise ValueError("Expected particles.csv from a calibrated repeat")
            values = np.loadtxt(path, skiprows=1, delimiter=",", usecols=4, ndmin=1)
            if not len(values) or not np.isfinite(values).all() or np.any(values <= 0):
                raise ValueError("Expected positive particle diameters")
            series.append(values)
            names.append(rep["name"])
        if len(series) < 2 or len(set(names)) != len(names) or "Diameter" in names:
            raise ValueError("Supply two or more distinct replicate names")
        edges = np.histogram_bin_edges(np.concatenate(series), bins=cfg["bins"])
        if (
            len(edges) < 3
            or np.any(np.diff(edges) <= 0)
            or edges[0] > min(a.min() for a in series)
            or edges[-1] < max(a.max() for a in series)
        ):
            raise ValueError(
                "Use increasing edges spanning all repeats and at least two bins"
            )
        vals = np.column_stack(
            [(edges[:-1] + edges[1:]) / 2]
            + [np.histogram(a, bins=edges)[0] * 100 / len(a) for a in series]
        )
        with (root / "Repeats.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Diameter"] + names)
            writer.writerows(vals)
        info["edges"] = edges.tolist()
        info["counts"] = [len(a) for a in series]
        graphs.append(
            {
                "id": "Repeats",
                "kind": "line_symbol",
                "source": "Repeats.csv",
                "axes": [
                    f"Equivalent diameter ({cfg['diameter_unit']})",
                    "Bin frequency (%)",
                ],
            }
        )
    elif mode in ("eds", "eels"):
        overlay = None
        if not cfg["channels"]:
            raise ValueError("Empty channel list")
        for i, ch in enumerate(cfg["channels"]):
            a = read(ch["source"])
            lo, hi = bounds(ch["range"])
            color = ImageColor.getrgb(ch["color"])
            rgb = np.clip((a - lo) / (hi - lo), 0, 1)[:, :, None] * color
            if len(color) != 3 or (overlay is not None and overlay.shape != rgb.shape):
                raise ValueError(
                    "Supply registered channels of equal sizes and RGB colors"
                )
            raster(f"channel{i + 1}", ch["name"], np.rint(rgb))
            overlay = rgb if overlay is None else overlay + rgb
        info["clipped_pixels"] = int((overlay > 255).any(axis=2).sum())
        raster("overlay", "Overlay", np.rint(overlay.clip(0, 255)))
    elif mode == "afm":
        a = read(cfg["source"])
        z = cfg["height_unit"]
        diff = a - a.mean()
        info.update(Sa=np.abs(diff).mean(), Sq=np.sqrt((diff**2).mean()))
        raster("height", f"Height ({z})", a, cfg.get("range"))
        panels[-1]["key"] = info["display"]["height"]
        if "tile" in cfg:
            tile = cfg["tile"]
            if type(tile) != int or tile < 2 or any(d % tile for d in a.shape):
                raise ValueError("Use a tile size dividing both axes exactly")
            tiles = a.reshape(a.shape[0] // tile, tile, a.shape[1] // tile, tile)
            sq = tiles.std(axis=(1, 3))
            np.savetxt(root / "Sq.csv", sq, delimiter=",")
            if min(sq.shape) >= 2 and np.ptp(sq) > 0:
                extent = [
                    0,
                    (sq.shape[1] - 1) * tile * step,
                    0,
                    (sq.shape[0] - 1) * tile * step,
                ]
                graphs.append(
                    {
                        "id": "Sq",
                        "kind": "contour",
                        "source": "Sq.csv",
                        "axes": [f"X offset ({unit})", f"Y down ({unit})"],
                        "xymap": extent,
                        "fill_only": True,
                    }
                )
        if "profile" in cfg:
            p, q = [point(pt, a.shape) for pt in cfg["profile"]]
            panels[-1]["segment"] = [p, q]
            distance = positive(math.dist(p, q))
            count = math.ceil(distance) + 1
            profile = ndi.map_coordinates(a, np.linspace(p, q, count).T[::-1], order=1)
            graph(
                "Profile",
                [f"Distance ({unit})", f"Height ({z})"],
                zip(np.linspace(0, distance * step, count), profile),
            )
    elif mode == "ebsd":
        path, shape = read(cfg["source"], None)
        ids = read(cfg["grains"])
        if ids.shape != shape or np.any(ids < 0) or np.any(ids != np.floor(ids)):
            raise ValueError(
                "Provide registered integer grain IDs and orientation image"
            )
        border = np.zeros(shape, bool)
        border[:, 1:] |= np.diff(ids, axis=1) != 0
        border[1:, :] |= np.diff(ids, axis=0) != 0
        panels.append(dict(file=path, name="Orientation", **cal))
        with Image.open(path) as im:
            rgb = np.array(im.convert("RGB"))
        rgb[border] = ImageColor.getrgb(cfg.get("color", "#101010"))
        raster("boundaries", "Grain boundaries", rgb)
        labels, n = np.unique(ids[ids > 0], return_counts=True)
        np.savetxt(
            root / "grains.csv",
            np.c_[labels, n * step**2],
            delimiter=",",
            header="grain,area",
            comments="",
        )
    elif mode == "tomography":
        a = read(cfg["source"], 3)
        for i, (axis, j) in enumerate(cfg["slices"]):
            k = "zyx".index(axis)
            if len(axis) != 1 or type(j) != int or not 0 <= j < a.shape[k]:
                raise ValueError("Invalid section")
            raster(
                f"slice{i + 1}",
                f"{axis} = {j}",
                a[tuple(j if t == k else slice(None) for t in range(3))],
                cfg["range"],
            )
    else:
        raise ValueError("Unknown microscopy mode")
    if mode != "repeats":
        if not panels:
            raise ValueError("No panels")
        draw(panels, root / "microscopy.pptx")
    if graphs:
        (root / "request.json").write_text(
            json.dumps({"figures": [{"panels": graphs}]}, ensure_ascii=False, indent=2),
            encoding="utf8",
        )
    (root / "measurements.json").write_text(
        json.dumps(info, allow_nan=False, ensure_ascii=False, indent=2), encoding="utf8"
    )


def run(config: Path, folder: Path):
    if folder.exists():
        raise FileExistsError(folder)
    cfg = json.loads(config.read_text(encoding="utf-8-sig"))
    folder.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        make(cfg, config.parent, Path(tmp))
        if folder.exists():
            raise FileExistsError(folder)
        Path(tmp).rename(folder)
