# SPDX-License-Identifier: MIT
"""Place an Origin legend against actual curve ink, including symbols and error bars."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image


def best_position(mask, width, height):
    h, w = mask.shape
    pad = max(2, round(min(w, h) * 0.016))
    if width <= 0 or height <= 0 or width + 4 * pad > w or height + 4 * pad > h:
        return None
    integral = np.pad(mask.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def score(x, y):
        a, b = x - pad, y - pad
        c, d = x + width + pad, y + height + pad
        hits = integral[d, c] - integral[d, a] - integral[b, c] + integral[b, a]
        # Prefer top corners, then the remaining edges, when ink counts tie.
        dx = min(x, w - width - x) / w
        dy = min(y, h - height - y) / h
        return int(hits), dx + dy + 0.02 * y / h - 0.001 * x / w, x, y

    hits, _, left, top = min(
        score(int(x), int(y))
        for x in np.linspace(2 * pad, w - width - 2 * pad, 21)
        for y in np.linspace(2 * pad, h - height - 2 * pad, 21)
    )
    return left, top, hits


def arrange(op, graph, item, folder):
    graph.activate()
    layer = graph[0]
    layer.activate()
    n = op.lt_float
    if not layer.label("Legend") or n("legend.show") != 1:
        return
    old = int(n("layer.unit"))
    try:
        op.lt_exec("layer.unit=1;doc -uw;")
        x, y, w, h = [n("layer." + k) / 100 for k in ("left", "top", "width", "height")]
        pw, ph = n("page.width"), n("page.height")
        lw, lh = n("legend.width"), n("legend.height")
        if min(w, h, pw, ph, lw, lh) <= 0:
            raise ValueError("Invalid legend geometry")
        with TemporaryDirectory(dir=folder) as d:
            probe = Path(d) / "mask.png"
            op.lt_exec("legend.show=0;doc -uw;")
            graph.save_fig(str(probe), width=1000)
            with Image.open(probe) as im:
                sx, sy = im.width / pw, im.height / ph
                left, top, right, bottom = [
                    round(v)
                    for v in (
                        im.width * x,
                        im.height * y,
                        im.width * (x + w),
                        im.height * (y + h),
                    )
                ]
                mask = (
                    np.asarray(im.convert("RGB").crop((left, top, right, bottom))).min(
                        axis=2
                    )
                    < 236
                )
    finally:
        op.lt_exec(f"layer.unit={old};legend.show=1;doc -uw;")
    pos = best_position(mask, round(lw * sx), round(lh * sy))
    if pos is None:
        item["legend_check"] = {"status": "oversize, inspect manually"}
        return
    a, b, hits = pos
    px, py = round((left + a) / sx), round((top + b) / sy)
    op.lt_exec(f"legend.left={px};legend.top={py};doc -uw;")
    if abs(n("legend.left") - px) > 3 or abs(n("legend.top") - py) > 3:
        raise ValueError("Origin refused legend position")
    item["legend_check"] = {
        "status": "review" if hits else "clear",
        "ink_pixels": hits,
        "left": px,
        "top": py,
    }
