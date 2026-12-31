# SPDX-License-Identifier: MIT
"""Conservative local intake for single-layer, labelled apparatus diagrams.

Only closed, light nodes and disjoint solid orthogonal arrows are eligible.
An unaccounted component rejects the whole map; there is no nearest-neighbour
or reading-order fallback for connectivity.
"""
from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import time
from pathlib import Path


class _Ambiguous(ValueError):
    pass


def _require(condition):
    if not condition:
        raise _Ambiguous()


def _label(mask, executable, deadline):
    import numpy as np
    from PIL import Image

    y, x = np.nonzero(mask)
    _require(len(x) and x.min() >= 2 and y.min() >= 2)
    _require(x.max() < mask.shape[1] - 2 and y.max() < mask.shape[0] - 2)
    crop = mask[y.min():y.max()+1, x.min():x.max()+1]
    h, w = crop.shape
    _require(9 <= h <= 180 and w <= 28 * h and crop.any(axis=1).all())
    _require(abs(x.min() + x.max() + 1 - mask.shape[1]) <= mask.shape[1] * .25)
    _require(abs(y.min() + y.max() + 1 - mask.shape[0]) <= mask.shape[0] * .35)
    scale = max(1, round(48 / h))
    img = Image.fromarray((~crop).astype('uint8') * 255)
    canvas = Image.new("L", (w * scale + 40, h * scale + 40), 255)
    canvas.paste(img.resize((w * scale, h * scale)), (20, 20))
    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    remaining = deadline - time.monotonic()
    _require(remaining > 0)
    result = subprocess.run(
        [executable, "stdin", "stdout", "-l", "eng", "--psm", "7", "tsv"],
        input=buf.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=min(remaining, 4), check=True,
    )
    words = []
    for line in result.stdout.decode().splitlines():
        row = line.split("\t")
        if row[0] == "5":
            _require(len(row) == 12 and float(row[10]) >= 75)
            _require(re.fullmatch(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", row[11]))
            words.append(row[11])
    _require(0 < len(words) <= 6)
    # A descender adds ink height without changing the type size. Relate
    # the measured ink to the actual letters, not to a single cap height.
    label = " ".join(words)
    try:
        from PIL import ImageFont
        font = ImageFont.truetype("DejaVuSans.ttf", 100)
        _, top, _, bottom = font.getbbox(label)
        return label, h * 100 / (bottom - top)
    except (OSError, ImportError):
        return label, h / (.97 if re.search("[gpqyj]", label) else .76)


def _color(pixels):
    import numpy as np
    _require(len(pixels))
    return bytes(np.median(pixels, axis=0).astype('uint8')).hex().upper()


def _shape(h, w, ellipse):
    import numpy as np
    if not ellipse:
        return np.ones((h, w), dtype=bool)
    y, x = np.ogrid[:h, :w]
    return ((2*x+1-w)/w)**2 + ((2*y+1-h)/h)**2 <= 1


def _scale(shape):
    # Map renderer uses source pixels at 90 dpi, scaled to fit Office limits.
    return min(5040/max(shape), max(1., 90/min(shape)))


def _nodes(rgb, ink, executable, deadline):
    import numpy as np
    from scipy import ndimage as nd

    regions, count = nd.label(~ink)
    _require(count < 4000)
    nodes = []
    wires = ink.copy()
    covered = ink.copy()
    scale = _scale(ink.shape)
    for idx, (ys, xs) in enumerate(nd.find_objects(regions), 1):
        x, y = xs.start, ys.start
        w, h = xs.stop - x, ys.stop - y
        if w < 36 or h < 24 or x < 2 or y < 2:
            continue
        if xs.stop >= ink.shape[1]-1 or ys.stop >= ink.shape[0]-1:
            continue
        inside = nd.binary_fill_holes(regions[ys, xs] == idx)
        ellipse = inside.mean() < .9
        if np.mean(inside != _shape(h, w, ellipse)) > .035:
            continue
        # Sample border thickness along the normal, away from possible ports.
        widths = []
        for a, b, length, region, plane in [(x, y, h, inside, ink), (y, x, w, inside.T, ink.T)]:
            for part in (.38, .43, .57, .62):
                row = plane[b + int(length * part)]
                # Start at this interior, not at the first white pixel in the
                # bounding box. The latter may be outside an ellipse.
                pos = np.flatnonzero(region[int(length * part)])
                _require(len(pos))
                for ray in (row[:a+pos[0]][::-1], row[a+pos[-1]+1:]):
                    end = np.flatnonzero(~ray[:14])
                    if len(end):
                        widths.append(end[0])
        _require(len(widths) >= 10)
        t = int(np.median(widths))
        _require(1 <= t <= 12 and min(x, y) > t)
        box = [x-t, y-t, w+2*t, h+2*t]
        outer = np.s_[y-t:ys.stop+t, x-t:xs.stop+t]
        footprint = _shape(box[3], box[2], ellipse)
        _require(footprint.shape == ink[outer].shape)
        rim = footprint.copy()
        rim[t:-t, t:-t] &= ~inside
        stroke = rim & ink[outer]
        _require(stroke.sum() >= .75 * rim.sum())
        label_mask = inside & ink[ys, xs]
        label, height = _label(label_mask, executable, deadline)
        name = label.lower().replace(" ", "_")
        if not name[0].isalpha():
            name = "part_" + name
        _require(not any(n["id"] == name for n in nodes))
        # Inclusive raster bounds become continuous geometric bounds.
        box[2] -= 1
        box[3] -= 1
        nodes.append(dict(id=name, label=label, box=box,
                          shape="ellipse" if ellipse else "rect",
                          font_pt=round(height*.8*scale, 2), width_pt=round(t*.8*scale, 2),
                          fill=_color(rgb[ys, xs][inside & ~label_mask]),
                          stroke=_color(rgb[outer][stroke]),
                          text_color=_color(rgb[ys, xs][label_mask])))
        _require(len(nodes) <= 16)
        mask = nd.binary_dilation(footprint)
        wires[outer][mask] = False
        covered[outer][mask] = True
    _require(len(nodes) >= 2)
    # Pale annotations or pipes must not disappear at the dark-ink threshold.
    residual = (rgb.min(axis=2) < 232) & ~nd.binary_dilation(covered, iterations=2)
    _require(not residual.any())
    return nodes, wires


def _ports(nodes):
    for node in nodes:
        x, y, w, h = node["box"]
        for side, a, b, axis, sign in (
            ("left", x, y+h//2, 0, -1), ("right", x+w, y+h//2, 0, 1),
            ("top", x+w//2, y, 1, -1), ("bottom", x+w//2, y+h, 1, 1),
        ):
            yield node["id"], side, (a, b), axis, sign


def _route(points, start, end):
    """Fit only axis-aligned I, L, U and Z routes with supported bends."""
    import numpy as np
    _, _, p, axis, sign = start
    _, _, q, other, opposite = end
    transverse = 1-axis
    if axis != other:
        bend = list(p)
        bend[axis] = q[axis]
        via = [bend]
    elif abs(p[transverse]-q[transverse]) <= 2 and sign != opposite:
        via = []
    else:
        counts = np.bincount(points[axis])
        peak = np.flatnonzero(counts >= .85 * counts.max())
        _require(peak[-1]-peak[0] <= 10)
        via = [list(p), list(q)]
        for bend in via:
            bend[axis] = round(float(np.median(peak)))
    path = [p, *via, q]
    _require((path[1][axis]-p[axis])*sign >= 20)
    _require((path[-2][other]-q[other])*opposite >= 20)
    # Assign every ink pixel to the nearest segment, then check both
    # longitudinal continuity and transverse thickness, including the arrow.
    dist = []
    for i, (a, b) in enumerate(zip(path, path[1:])):
        d = (axis+i) % 2
        u, v = points[d], points[1-d]
        lo, hi = sorted([a[d], b[d]])
        _require(hi-lo >= 20)
        dist.append(np.maximum(abs(v-a[1-d]), np.maximum(lo-u, u-hi)))
    nearest = np.argmin(dist, axis=0)
    profiles = []
    for i, (a, b) in enumerate(zip(path, path[1:])):
        d = (axis+i) % 2
        length = abs(b[d]-a[d])
        along = (points[d]-a[d]) * (1 if b[d]>a[d] else -1)
        keep = nearest == i
        _require(keep.any())
        counts = np.bincount(along[keep].clip(0, length), minlength=length+1)
        active = np.flatnonzero(counts)
        _require(active[0] <= 10 and active[-1] >= length-10)
        _require(counts[active[0]:active[-1]+1].all())
        profiles.append(counts)
    width = int(np.median(np.concatenate(profiles)))
    _require(1 <= width <= 10)
    tips = []
    for profile in (profiles[0], profiles[-1][::-1]):
        # A filled triangle grows from a narrow tip to a wide base and
        # abruptly narrows to the shaft. A blunt line is not directional.
        limit = len(profile)//2 if len(profiles) == 1 else len(profile)-5
        sample = profile[:min(45, limit)]
        large = np.flatnonzero(sample >= max(width+3, width*1.7))
        if not len(large):
            tips.append(0)
            continue
        base = int(large[-1])
        tip = int(np.flatnonzero(sample)[0])
        height = int(sample.max())
        _require(5 <= base-tip <= 36 and 7 <= height <= 38)
        _require(sample[tip:tip+2].mean() < height*.6)
        _require(sample[base-1:base+1].mean() > height*.75)
        _require(np.diff(sample[tip:base+1]).min() >= -2)
        _require(profile[base+1:base+4].max() <= width+1)
        tips.append(base)
    _require(sum(bool(t) for t in tips) == 1)
    arrow = start if tips[0] else end
    _, _, origin, d, direction = arrow
    offset = (points[d]-origin[d])*direction
    head = (offset >= 0) & (offset <= max(tips)) & (nearest == (0 if tips[0] else len(dist)-1))
    _require(np.min(dist, axis=0)[~head].max() <= width/2 + 2)
    for step in np.unique(offset[head]):
        row = points[1-d, head & (offset == step)] - origin[1-d]
        _require(row.max()-row.min()+1 == len(row))
        _require(abs(row.min()+row.max()) <= 4)
    if tips[0]:
        return end, start, via[::-1], width
    return start, end, via, width


def _links(nodes, wires, rgb):
    import numpy as np
    from scipy import ndimage as nd
    components, n = nd.label(wires, structure=np.ones((3, 3)))
    _require(1 <= n <= 40)
    links = []
    for idx, (ys, xs) in enumerate(nd.find_objects(components), 1):
        y, x = np.nonzero(components[ys, xs] == idx)
        points = np.array([x+xs.start, y+ys.start])
        endpoints = []
        for port in _ports(nodes):
            _, _, center, axis, sign = port
            u = (points[axis]-center[axis]) * sign
            v = abs(points[1-axis]-center[1-axis])
            if np.any((u > 0) & (u <= 10) & (v <= 2)):
                endpoints.append(port)
        _require(len(endpoints) == 2 and endpoints[0][0] != endpoints[1][0])
        a, b, via, width = _route(points, *endpoints)
        links.append({"id": f"wire_{idx}", "from": a[0], "to": b[0],
                      "source_port": a[1], "target_port": b[1], "via": via,
                      "role": "directed", "width_pt": round(width*.8*_scale(wires.shape), 2),
                      "color": _color(rgb[points[1], points[0]])})
    _require({n["id"] for n in nodes} == {e[k] for e in links for k in ("from", "to")})
    return links


def inspect_map(source: Path) -> dict | None:
    """Read one local image, or defer the complete image to visual review."""
    try:
        import numpy as np
        from PIL import Image
        executable = shutil.which("tesseract")
        _require(executable and source.is_file())
        limit = 16 * 1024 * 1024
        with source.open("rb") as stream:
            raw = stream.read(limit + 1)
        _require(len(raw) <= limit)
        try:
            opened = Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"])
        except Image.DecompressionBombError:
            return None
        with opened as image:
            w, h = image.size
            _require(64 <= min(w, h) and max(w, h) <= 8192 and w*h <= 5_000_000)
            _require(max(w, h) <= 56*min(w, h))
            _require(not getattr(image, "is_animated", False))
            _require(image.getexif().get(274, 1) == 1)
            base = Image.new("RGBA", image.size, "white")
            base.alpha_composite(image.convert("RGBA"))
            ink = np.asarray(base.convert("L")) < 180
            rgb = np.asarray(base.convert("RGB"))
        _require(not (ink[[0, -1]].any() or ink[:, [0, -1]].any()))
        _require(ink.sum() <= 500_000)
        nodes, wires = _nodes(rgb, ink, executable, time.monotonic() + 15)
        links = _links(nodes, wires, rgb)
        return dict(schema="apparatus-map-v1", sha256=hashlib.sha256(raw).hexdigest(),
                    width=w, height=h, nodes=nodes, links=links)
    except (ImportError, OSError, ValueError, subprocess.SubprocessError):
        return None
