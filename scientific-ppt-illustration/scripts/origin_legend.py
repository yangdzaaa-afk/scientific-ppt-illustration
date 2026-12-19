# SPDX-License-Identifier: MIT
"""Place an Origin legend against actual curve ink, including symbols and error bars."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image


def policy(spec):
    if not isinstance(spec, dict) or spec.keys() - {"corner", "regions", "edge_only"}:
        raise ValueError("Invalid legend_policy")
    corner = spec.get("corner", "top-right")
    if corner not in ("top-left", "top-right", "bottom-left", "bottom-right"):
        raise ValueError("Specify a legend corner")
    if type(spec.get("edge_only", True)) is not bool:
        raise ValueError("edge_only must be boolean")
    regions = spec.get("regions", [])
    if not isinstance(regions, list):
        raise TypeError("Specify a list of reserved legend regions")
    for region in regions:
        if (
            not isinstance(region, dict)
            or set(region) != {"role", "box"}
            or region["role"]
            not in ("peak", "event", "label", "inset", "scale", "reaction", "sample")
        ):
            raise ValueError("Indicate why the region must stay clear")
        box = region["box"]
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(n) in (int, float) and 0 <= n <= 1 for n in box)
            or box[0] >= box[2]
            or box[1] >= box[3]
        ):
            raise ValueError("Supply normalized left, top, right, bottom")
    return spec


def best_position(mask, width, height, *, rules=None):
    h, w = mask.shape
    pad = max(2, round(min(w, h) * 0.016))
    if width <= 0 or height <= 0 or width + 4 * pad > w or height + 4 * pad > h:
        return None
    spec = policy(rules) if rules is not None else {}
    avoid = [
        (r["box"][0] * w, r["box"][1] * h, r["box"][2] * w, r["box"][3] * h)
        for r in spec.get("regions", [])
    ]
    corner = spec.get("corner", "top-right")
    edge_only = spec.get("edge_only", rules is not None)
    integral = np.pad(mask.astype(np.int64).cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def score(x, y):
        a, b = x - pad, y - pad
        c, d = x + width + pad, y + height + pad
        if any(
            a < r and l < c and b < bottom and top < d for l, top, r, bottom in avoid
        ):
            return None
        hits = integral[d, c] - integral[d, a] - integral[b, c] + integral[b, a]
        # Prefer top corners, then the remaining edges, when ink counts tie.
        dx = min(x, w - width - x) / w
        dy = min(y, h - height - y) / h
        if edge_only and min(dx, dy) > 0.10:
            return None
        bias_x = (w - x - width if corner.endswith("right") else x) / w
        bias_y = (h - y - height if corner.startswith("bottom") else y) / h
        return int(hits), dx + dy + 0.02 * bias_y + 0.001 * bias_x, x, y

    candidates = (
        score(int(x), int(y))
        for x in np.linspace(2 * pad, w - width - 2 * pad, 21)
        for y in np.linspace(2 * pad, h - height - 2 * pad, 21)
    )
    choice = min((s for s in candidates if s is not None), default=None)
    if choice is None:
        return None
    hits, _, left, top = choice
    return left, top, hits


def arrange(op, graph, item, project):
    """Place the native legend on the final axes without saving expGraph history."""
    from origin_native import reopen

    graph.activate()
    layer = graph[0]
    layer.activate()
    n = op.lt_float
    if not layer.label("Legend") or n("legend.show") != 1:
        return graph
    name = graph.name
    # expGraph stores the export path in project history even for a disposable
    # duplicate graph. Measure on the working copy, then resume from disk.
    if not op.save(str(project)):
        raise ValueError("Cannot save graph before legend measurement")
    old = int(n("layer.unit"))
    try:
        op.lt_exec("layer.unit=1;doc -uw;")
        x, y, w, h = [n("layer." + k) / 100 for k in ("left", "top", "width", "height")]
        pw, ph = n("page.width"), n("page.height")
        lw, lh = n("legend.width"), n("legend.height")
        if min(w, h, pw, ph, lw, lh) <= 0:
            raise ValueError("Invalid legend geometry")
        with TemporaryDirectory(dir=project.parent) as d:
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
    graph = reopen(op, project, name)
    layer = graph[0]
    rules = item.get("legend_policy")
    pos = best_position(mask, round(lw * sx), round(lh * sy), rules=rules)
    # Wrap only newly generated, unmodified sample rows. Keep native legend
    # tokens so Origin still tracks colour, symbols and worksheet renames.
    if (pos is None or pos[2]) and not item.get("template") and "curves" in item:
        legend = layer.label("Legend")
        original = legend.text
        lines = original.splitlines()
        if len(lines) == len(item["curves"]) and len(lines) >= 4 and all(
            r"\l(" in s.lower() for s in lines
        ):
            winner = (pos, original, 1)
            for count in range(2, min(4, len(lines)) + 1):
                text = "\n".join(
                    "    ".join(lines[i : i + count])
                    for i in range(0, len(lines), count)
                )
                legend.text = text
                op.lt_exec("doc -uw;")
                trial = best_position(
                    mask,
                    round(n("legend.width") * sx),
                    round(n("legend.height") * sy),
                    rules=rules,
                )
                if trial and (winner[0] is None or trial[2] < winner[0][2]):
                    winner = (trial, text, count)
                    if not trial[2]:
                        break
            pos, legend.text, item["legend_columns"] = winner
            op.lt_exec("doc -uw;")
    if pos is None or (rules is not None and pos[2]):
        item["legend_check"] = {
            "status": "no clear position, original retained for review"
        }
        return graph
    a, b, hits = pos
    px, py = round((left + a) / sx), round((top + b) / sy)
    # The first move detaches Origin's auto-positioned corner anchor.
    op.lt_exec(f"legend.left={px};legend.top={py};doc -uw;")
    if abs(n("legend.left") - px) > 3 or abs(n("legend.top") - py) > 3:
        op.lt_exec(f"legend.left={px};legend.top={py};doc -uw;")
    if abs(n("legend.left") - px) > 3 or abs(n("legend.top") - py) > 3:
        raise ValueError("Origin refused legend position")
    item["legend_check"] = {
        "status": "review" if hits else "clear",
        "ink_pixels": hits,
        "left": px,
        "top": py,
    }
    return graph
